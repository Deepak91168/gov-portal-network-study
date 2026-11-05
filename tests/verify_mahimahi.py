"""Opt-in real namespace checks: python -m tests.verify_mahimahi.

Uses only a local TCP/UDP server, plus an about:blank Firefox for forced cleanup.
Requires working Mahimahi outside the sandbox; writes diagnostics to /tmp.
"""
import argparse
import json
import os
import socket
import socketserver
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

from framework.controlled import supervise, write_json
from framework.mahimahi import Scenario, check_installation, child_environment, command, detect_link_format, prepare_network


ROOT = Path(__file__).resolve().parents[1]


class Transfer(socketserver.BaseRequestHandler):
    def handle(self):
        connection = self.request
        connection.settimeout(15)
        mode = connection.recv(1)
        try:
            if mode == b"D":
                for _ in range(1024):
                    connection.sendall(b"x" * 16384)
            else:
                received = 0
                while received < 320_000:
                    data = connection.recv(65536)
                    if not data:
                        return
                    received += len(data)
                connection.sendall(b"!")
        except OSError:
            pass


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        sock.sendto(data, self.client_address)


def client(job):
    base = os.environ["MAHIMAHI_BASE"]
    if job["mode"] == "hang":
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.firefox.launch(headless=True)
            browser.new_page().goto("about:blank")
            write_json(Path(job["checkpoint"]), {"workflow_started_monotonic": time.monotonic(),
                                                "browser_launched": True})
            time.sleep(60)
        return
    if job["mode"] == "rates":
        result = {}
        for mode in ("D", "U"):
            with socket.create_connection((base, job["tcp_port"]), timeout=15) as sock:
                sock.sendall(mode.encode())
                total = 0
                started = time.monotonic()
                if mode == "D":
                    while time.monotonic() - started < 4:
                        total += len(sock.recv(65536))
                else:
                    # Wait for receiver confirmation; send() completion alone
                    # measures local buffering rather than delivered throughput.
                    total = 320_000
                    sock.sendall(b"x" * total)
                    assert sock.recv(1) == b"!"
                result[mode] = total * 8 / (time.monotonic() - started) / 1e6
    else:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.02)
            rtts = []
            count = 400
            sent = {}
            def send():
                for number in range(count):
                    data = number.to_bytes(4, "big") + b"x" * 96
                    sent[number] = time.monotonic()
                    sock.sendto(data, (base, job["udp_port"]))
                    time.sleep(0.005)
            sender = threading.Thread(target=send)
            sender.start()
            until = time.monotonic() + 4
            while time.monotonic() < until:
                try:
                    data = sock.recv(2048)
                    rtts.append((time.monotonic() - sent[int.from_bytes(data[:4], "big")]) * 1000)
                except socket.timeout:
                    pass
            sender.join()
            result = {"loss": 1 - len(rtts) / count, "median_rtt_ms": statistics.median(rtts),
                      "sent_packets": count, "received_packets": len(rtts)}
    write_json(Path(job["checkpoint"]), {"result": result})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.job:
        client(json.loads(args.job.read_text()))
        return
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    binaries = check_installation()
    link_format = detect_link_format(binaries)
    directory = args.output_dir
    if directory:
        directory = directory.resolve()
        directory.mkdir(parents=True, exist_ok=False)
    else:
        directory = Path(tempfile.mkdtemp(prefix="gov-mahimahi-verification-"))
    print(f"Diagnostics: {directory}", flush=True)
    with socketserver.ThreadingTCPServer(("0.0.0.0", 0), Transfer) as tcp, \
            socketserver.ThreadingUDPServer(("0.0.0.0", 0), Echo) as udp:
        tcp.daemon_threads = True
        udp.daemon_threads = True
        for server in (tcp, udp):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        results = {"passed": False, "link_format": link_format, "runs": []}
        cases = [(number, mode, rtt, loss) for number in range(1, args.repetitions + 1)
                 for mode, rtt, loss in (("rates", 0, 0), ("reference", 0, 0),
                                         ("delay_loss", 100, 20), ("hang", 20, 0))]
        for number, mode, rtt, loss in cases:
            case = directory / f"run_{number:03d}" / mode
            case.mkdir(parents=True)
            network = prepare_network(Scenario(mode, "test", "test", 1.2, 0.6, rtt, loss), case, None,
                                      delivery_bytes=link_format["delivery_opportunity_bytes"])
            checkpoint = case / "checkpoint.json"
            job = case / "job.json"
            write_json(job, {"mode": mode, "checkpoint": str(checkpoint),
                             "tcp_port": tcp.server_address[1], "udp_port": udp.server_address[1]})
            argv = command(network, binaries, [sys.executable, "-m", "tests.verify_mahimahi", "--job", str(job)], case / "link")
            state, reason, code = supervise(argv, checkpoint, case / "process.log", cwd=ROOT,
                                            env=child_environment(), limit_seconds=1 if mode == "hang" else 600)
            if mode == "hang":
                assert reason == "WorkflowTimeout" and state.get("browser_launched"), (state, reason, code)
                result = {"cleanup_passed": True, "termination_reason": reason}
            else:
                assert code == 0 and reason is None, (state, reason, code)
                result = state["result"]
                if mode == "rates":
                    assert 0.90 < state["result"]["D"] < 1.30, state
                    assert 0.45 < state["result"]["U"] < 0.70, state
                elif mode == "delay_loss":
                    assert 0.10 < state["result"]["loss"] < 0.30, state
                    assert 95 < state["result"]["median_rtt_ms"] < 145, state
                    reference = next(r["result"] for r in results["runs"]
                                     if r["run"] == number and r["case"] == "reference")
                    result["added_median_rtt_ms"] = result["median_rtt_ms"] - reference["median_rtt_ms"]
                    assert 85 < result["added_median_rtt_ms"] < 115, result
                else:
                    assert result["loss"] < 0.02 and result["median_rtt_ms"] < 45, result
            results["runs"].append({"run": number, "case": mode, "result": result})
            write_json(directory / "verification.json", results)
            print(f"run {number} {mode}: {result}", flush=True)
        tcp.shutdown()
        udp.shutdown()
    rates = [r["result"] for r in results["runs"] if r["case"] == "rates"]
    losses = [r["result"] for r in results["runs"] if r["case"] == "delay_loss"]
    results["summary"] = {
        "repetitions_per_case": args.repetitions,
        "mean_downlink_tcp_mbps": statistics.mean(r["D"] for r in rates),
        "mean_uplink_tcp_mbps": statistics.mean(r["U"] for r in rates),
        "mean_added_median_rtt_ms": statistics.mean(r["added_median_rtt_ms"] for r in losses),
        "observed_loss_fraction": 1 - sum(r["received_packets"] for r in losses) / sum(r["sent_packets"] for r in losses),
        "loss_probe_packets_sent": sum(r["sent_packets"] for r in losses),
        "cleanup_checks_passed": args.repetitions,
    }
    results["passed"] = True
    write_json(directory / "verification.json", results)
    print(json.dumps(results["summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
