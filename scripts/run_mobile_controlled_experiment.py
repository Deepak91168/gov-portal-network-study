"""Run Android application workflows through auditable Mahimahi profiles."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import shutil
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime
from dataclasses import replace
from pathlib import Path

import uiautomator2 as u2

from framework.controlled import stop_processes, write_json
from framework.mahimahi import (
    Scenario,
    check_installation,
    child_environment,
    command,
    detect_link_format,
    load_scenarios,
    prepare_network,
)
from mobile_apps.registry import MOBILE_APPS


ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ROOT / "config/threshold_network_profiles.csv"
FAMILIES = ROOT / "config/threshold_scenarios.csv"
DEFAULT_RESULTS = ROOT / "results_mobile_threshold_profiles"
PROFILE_ORDER = ("P50", "P25", "P20", "P10", "P5", "P1")
FAMILY = {"download": "D-THRESH", "upload": "U-THRESH"}
DEFAULT_SERIAL = "emulator-5554"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def configure_logger(path: Path) -> logging.Logger:
    logger = logging.getLogger(f"mobile-controlled-{path.parent.name}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-5s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    for handler in (logging.FileHandler(path), logging.StreamHandler()):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def scenario_for(scenarios, profile: str, direction: str):
    expected = f"{profile.lower()}-{FAMILY[direction]}"
    matches = [scenario for scenario in scenarios if expected in scenario.aliases]
    if len(matches) != 1:
        raise ValueError(f"Expected one {profile}/{direction} scenario, found {len(matches)}")
    return matches[0]


def refinement_scenario(reference, direction: str, throughput: float, label: str) -> Scenario:
    changes = {
        "name": f"{label.lower()}-{FAMILY[direction]}",
        "condition": label,
        "family": FAMILY[direction],
        "aliases": [f"{label.lower()}-{FAMILY[direction]}"],
    }
    changes["download_mbps" if direction == "download" else "upload_mbps"] = throughput
    return replace(reference, **changes)


def geometric_midpoint(lower: float, upper: float) -> float:
    if not 0 < lower < upper:
        raise ValueError(f"Invalid refinement interval: {lower}, {upper}")
    return (lower * upper) ** 0.5


def count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(errors="replace") as source:
        return sum(1 for _ in source)


def wait_for_file(path: Path, process: subprocess.Popen, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.stat().st_size:
            return
        if process.poll() is not None:
            raise RuntimeError(f"Proxy exited with status {process.returncode}")
        time.sleep(0.1)
    raise TimeoutError(f"Proxy did not become ready: {path}")


def proxy_listener(port: int) -> socket.socket:
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(100)
    return listener


def launch_proxy(
    listener: socket.socket,
    directory: Path,
    *,
    network: dict | None,
    binaries: dict | None,
) -> subprocess.Popen:
    events = directory / "proxy_events.jsonl"
    child = [
        sys.executable,
        "-m",
        "scripts.mobile_proxy_worker",
        "--listen-fd",
        str(listener.fileno()),
        "--events",
        str(events),
    ]
    argv = child if network is None else command(
        network, binaries, child, directory / "mahimahi"
    )
    write_json(directory / "proxy_command.json", {
        "argv": argv,
        "mode": "unshaped_bootstrap" if network is None else "mahimahi",
    })
    output = (directory / "proxy_process.log").open("w")
    process = subprocess.Popen(
        argv,
        cwd=ROOT,
        env=child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        pass_fds=(listener.fileno(),),
    )
    listener.close()
    wait_for_file(events, process)
    return process


def adb(*args: str, serial: str = DEFAULT_SERIAL, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["adb", "-s", serial, *args],
        text=True,
        capture_output=True,
        check=check,
    )


def device_online(serial: str) -> bool:
    result = subprocess.run(["adb", "devices"], text=True, capture_output=True, check=True)
    return any(line.startswith(f"{serial}\tdevice") for line in result.stdout.splitlines())


def stop_emulator(serial: str) -> None:
    if device_online(serial):
        adb("emu", "kill", serial=serial, check=False)
    deadline = time.monotonic() + 30
    while device_online(serial) and time.monotonic() < deadline:
        time.sleep(0.5)
    if device_online(serial):
        raise RuntimeError(f"Emulator {serial} did not stop")


def emulator_binary() -> str:
    configured = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    candidates = []
    if configured:
        candidates.append(Path(configured) / "emulator/emulator")
    candidates.append(Path.home() / "Android/Sdk/emulator/emulator")
    binary = shutil.which("emulator")
    if binary:
        candidates.append(Path(binary))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Android emulator binary was not found")


def launch_emulator(
    avd: str,
    serial: str,
    proxy_port: int,
    output_path: Path,
    *,
    headed: bool,
) -> subprocess.Popen:
    if serial != DEFAULT_SERIAL:
        raise ValueError("This runner currently reserves the default emulator-5554 instance")
    argv = [
        emulator_binary(), "-avd", avd, "-gpu", "swiftshader",
        "-no-snapshot-load", "-http-proxy", f"http://127.0.0.1:{proxy_port}",
    ]
    if not headed:
        argv.extend(["-no-window", "-no-audio", "-no-boot-anim"])
    output = output_path.open("w")
    process = subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Emulator exited during startup with {process.returncode}")
        if device_online(serial):
            completed = adb("shell", "getprop", "sys.boot_completed", serial=serial).stdout.strip()
            if completed == "1":
                adb("shell", "input", "keyevent", "82", serial=serial, check=False)
                return process
        time.sleep(1)
    raise TimeoutError("Android emulator did not finish booting within 180 seconds")


def restore_emulator(avd: str) -> None:
    environment = dict(os.environ)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        environment.pop(name, None)
    subprocess.Popen(
        [emulator_binary(), "-avd", avd, "-gpu", "swiftshader", "-no-snapshot-load"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=environment,
        start_new_session=True,
    )


def capture_failure(device, run_directory: Path, serial: str) -> None:
    try:
        device.screenshot(str(run_directory / "failure.png"))
    except Exception:
        pass
    try:
        (run_directory / "hierarchy.xml").write_text(device.dump_hierarchy())
    except Exception:
        pass


def apply_app_permissions(app, serial: str) -> None:
    """Make permission state a precondition, outside the timed workflow."""
    for permission in app.permissions:
        adb("shell", "pm", "grant", app.package, permission, serial=serial, check=False)
    try:
        logcat = subprocess.run(
            ["adb", "-s", serial, "logcat", "-d", "-v", "threadtime"],
            text=True, capture_output=True, timeout=20, check=False,
        )
        (run_directory / "logcat.txt").write_text(logcat.stdout + logcat.stderr)
    except Exception:
        pass


def stats(values: list[float]) -> dict:
    if not values:
        return {"mean": None, "median": None, "min": None, "max": None}
    return {
        "mean": round(statistics.mean(values), 2),
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
    }


def save_summaries(study: Path, manifest: dict, results: list[dict]) -> None:
    rows = []
    if manifest.get("study_design") == "mobile_adaptive_threshold":
        identities = list(dict.fromkeys(
            (result["app"], result["direction"], result["profile"])
            for result in results
        ))
    else:
        identities = [
            (app, direction, profile)
            for app in manifest["apps"]
            for direction in manifest["directions"]
            for profile in manifest["profiles"]
        ]
    for app, direction, profile in identities:
        selected = [
            result for result in results
            if result["app"] == app and result["direction"] == direction
            and result["profile"] == profile
        ]
        successful = [r for r in selected if r["success"]]
        durations = [r["duration_ms"] for r in successful]
        row = {
            "app": app,
            "direction": direction,
            "profile": profile,
            "layer": selected[0].get("layer") if selected else None,
            "download_mbps": selected[0]["network"]["download_mbps"] if selected else None,
            "upload_mbps": selected[0]["network"]["upload_mbps"] if selected else None,
            "download_loss_pct": selected[0]["network"]["download_loss_pct"] if selected else None,
            "requested_runs": 1 if manifest.get("study_design") == "mobile_adaptive_threshold" else manifest["runs"],
            "completed_runs": len(selected),
            "successful_runs": len(successful),
            "failed_runs": len(selected) - len(successful),
            "success_rate": round(len(successful) / len(selected), 4) if selected else None,
            "mean_duration_ms": stats(durations)["mean"],
            "median_duration_ms": stats(durations)["median"],
            "min_duration_ms": stats(durations)["min"],
            "max_duration_ms": stats(durations)["max"],
            "mahimahi_downlink_events": sum(r["mahimahi"]["downlink_events"] for r in selected),
            "mahimahi_uplink_events": sum(r["mahimahi"]["uplink_events"] for r in selected),
        }
        rows.append(row)
        summary_path = study / "apps" / app / direction / profile / "summary.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(summary_path, {**row, "runs": selected})
    write_json(study / "consolidated_summary.json", {
        "study_id": manifest["study_id"],
        "status": manifest["status"],
        "rows": rows,
    })
    columns = list(rows[0]) if rows else []
    temporary = study / "consolidated_summary.csv.tmp"
    with temporary.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(study / "consolidated_summary.csv")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", action="append", choices=sorted(MOBILE_APPS))
    parser.add_argument("--all-apps", action="store_true")
    parser.add_argument("--direction", action="append", choices=("download", "upload"))
    parser.add_argument("--workflow-timeout-seconds", type=float, default=120)
    parser.add_argument("--inter-run-delay-seconds", type=float, default=2)
    parser.add_argument("--avd", default="Pixel_6a")
    parser.add_argument("--serial", default=DEFAULT_SERIAL)
    parser.add_argument("--headed", action="store_true", help="Show the emulator window")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--no-restore-emulator", action="store_true")
    args = parser.parse_args()
    if args.workflow_timeout_seconds <= 0:
        parser.error("--workflow-timeout-seconds must be positive")
    if args.inter_run_delay_seconds < 0:
        parser.error("--inter-run-delay-seconds cannot be negative")
    args.apps = sorted(MOBILE_APPS) if args.all_apps else list(dict.fromkeys(args.app or []))
    if not args.apps:
        parser.error("select --all-apps or at least one --app")
    args.profiles = list(PROFILE_ORDER)
    args.runs = 1
    args.directions = list(dict.fromkeys(args.direction or ("download", "upload")))
    return args


def main() -> None:
    args = parse_args()
    started = datetime.now().astimezone()
    study_id = (
        f"mobile-adaptive-threshold__{'-'.join(args.apps)}__n001__"
        f"{started.strftime('%Y-%m-%d_%H-%M-%S')}"
    )
    study = (args.results_dir / study_id).resolve()
    study.mkdir(parents=True)
    logger = configure_logger(study / "experiment.log")
    scenarios = load_scenarios(CONDITIONS, FAMILIES)
    binaries = check_installation()
    link_format = detect_link_format(binaries)
    existing_emulator = device_online(args.serial)
    manifest = {
        "study_id": study_id,
        "study_design": "mobile_adaptive_threshold",
        "status": "running",
        "started_at": started.isoformat(timespec="seconds"),
        "ended_at": None,
        "apps": args.apps,
        "runs": args.runs,
        "profiles": args.profiles,
        "directions": args.directions,
        "workflow_timeout_seconds": args.workflow_timeout_seconds,
        "inter_run_delay_seconds": args.inter_run_delay_seconds,
        "avd": args.avd,
        "serial": args.serial,
        "headed": args.headed,
        "refinement_profiles": ["R1", "R2", "R3"],
        "decision_rule": "one workflow: success=pass, failure=fail",
        "execution": "one emulator launch; sequential profiles; stop coarse scan at first failure",
        "app_state_policy": "preserved; application data and caches are not cleared between runs",
        "traffic_scope": (
            "Mahimahi event deltas include all emulator TCP traffic during each workflow window; "
            "workflow timings and success states are application-specific"
        ),
        "network_path": (
            "Android emulator built-in all-TCP HTTP proxy -> host inherited socket -> "
            "proxy worker inside Mahimahi -> live/upstream network"
        ),
        "emulator_was_running": existing_emulator,
        "link_format": link_format,
    }
    write_json(study / "study_manifest.json", manifest)
    results: list[dict] = []
    emulator = None
    active_proxy = None
    try:
        if existing_emulator:
            logger.info("Stopping existing emulator before controlled launch")
            stop_emulator(args.serial)
        reserved = proxy_listener(0)
        proxy_port = reserved.getsockname()[1]
        bootstrap = study / "bootstrap"
        bootstrap.mkdir()
        active_proxy = launch_proxy(reserved, bootstrap, network=None, binaries=None)
        logger.info("Launching %s through controlled proxy port %d", args.avd, proxy_port)
        emulator = launch_emulator(
            args.avd, args.serial, proxy_port, study / "emulator.log", headed=args.headed
        )
        device = u2.connect(args.serial)
        for app_name in args.apps:
            app = MOBILE_APPS[app_name]
            package = app.package
            installed = adb("shell", "pm", "path", package, serial=args.serial, check=False)
            if installed.returncode != 0 or not installed.stdout.strip():
                raise RuntimeError(f"{app_name} package is not installed: {package}")
            # Permissions are experimental preconditions, not timed UI steps.
            # Re-applying them also makes cold emulator boots reproducible.
            apply_app_permissions(app, args.serial)
        stop_processes(active_proxy)
        active_proxy = None
        bounds_rows = []

        def execute_profile(app_name: str, direction: str, profile: str, scenario, layer: str):
            nonlocal active_proxy
            network_directory = study / "networks" / app_name / direction / profile
            network_directory.mkdir(parents=True)
            network = prepare_network(
                scenario, network_directory, None,
                delivery_bytes=link_format["delivery_opportunity_bytes"],
            )
            network.update({
                "requested_profile": profile,
                "requested_direction": direction,
                "app": app_name,
                "layer": layer,
                "link_format": link_format,
            })
            write_json(network_directory / "network.json", network)
            listener = proxy_listener(proxy_port)
            active_proxy = launch_proxy(
                listener, network_directory, network=network, binaries=binaries
            )
            logger.info(
                "PROFILE %s | %s/%s | DL %.6f | UL %.6f Mbps | starting",
                app_name, direction, profile,
                network["download_mbps"], network["upload_mbps"],
            )
            downlink_log = network_directory / "mahimahi.downlink.log"
            uplink_log = network_directory / "mahimahi.uplink.log"
            run_directory = study / "apps" / app_name / direction / profile / "runs/run_001"
            run_directory.mkdir(parents=True)
            app = MOBILE_APPS[app_name]
            result = None
            for attempt in range(1, 3):
                apply_app_permissions(app, args.serial)
                before_down = count_lines(downlink_log)
                before_up = count_lines(uplink_log)
                adb("logcat", "-c", serial=args.serial, check=False)
                candidate = app.workflow(device, args.workflow_timeout_seconds)
                time.sleep(0.5)
                permission_interruption = (
                    not candidate["success"]
                    and "com.google.android.permissioncontroller" in (candidate.get("error") or "")
                )
                if permission_interruption:
                    invalid = (
                        study / "apps" / app_name / direction / profile
                        / "invalid_attempts" / f"attempt_{attempt:03d}"
                    )
                    invalid.mkdir(parents=True)
                    candidate["invalid_reason"] = "android_permission_controller_interruption"
                    capture_failure(device, invalid, args.serial)
                    write_json(invalid / "measurement.json", candidate)
                    logger.warning(
                        "PROFILE %s | %s/%s | invalid permission interruption %d/2",
                        app_name, direction, profile, attempt,
                    )
                    if attempt == 2:
                        raise RuntimeError(
                            f"Repeated Android permission interruption for {app_name}/{direction}/{profile}"
                        )
                    continue
                result = candidate
                break
            if result is None:
                raise RuntimeError(f"No valid workflow result for {app_name}/{direction}/{profile}")
            result.update({
                "run": 1,
                "layer": layer,
                "direction": direction,
                "profile": profile,
                "network": {
                    "download_mbps": network["download_mbps"],
                    "upload_mbps": network["upload_mbps"],
                    "download_loss_pct": network["download_loss_pct"],
                    "rtt_mode": network["rtt_mode"],
                    "added_rtt_ms": network["added_rtt_ms"],
                },
                "mahimahi": {
                    "downlink_events": max(0, count_lines(downlink_log) - before_down),
                    "uplink_events": max(0, count_lines(uplink_log) - before_up),
                    "scope": "all emulator TCP traffic during workflow window",
                },
                "relative_directory": str(run_directory.relative_to(study)),
            })
            if not result["success"]:
                capture_failure(device, run_directory, args.serial)
            write_json(run_directory / "measurement.json", result)
            results.append(result)
            logger.info(
                "PROFILE %s | %s/%s | %s | %.2f s | MM %d/%d",
                app_name, direction, profile,
                "PASS" if result["success"] else "FAIL",
                result["duration_ms"] / 1000,
                result["mahimahi"]["downlink_events"],
                result["mahimahi"]["uplink_events"],
            )
            stop_processes(active_proxy)
            active_proxy = None
            save_summaries(study, manifest, results)
            if args.inter_run_delay_seconds:
                time.sleep(args.inter_run_delay_seconds)
            return result

        for app_name in args.apps:
            for direction in args.directions:
                throughput_key = "download_mbps" if direction == "download" else "upload_mbps"
                reference = scenario_for(scenarios, "P50", direction)
                last_pass = None
                first_fail = None
                tested = []
                for profile in PROFILE_ORDER:
                    scenario = scenario_for(scenarios, profile, direction)
                    result = execute_profile(app_name, direction, profile, scenario, "coarse")
                    tested.append(profile)
                    point = {
                        "profile": profile,
                        "throughput_mbps": getattr(scenario, throughput_key),
                    }
                    if result["success"]:
                        last_pass = point
                        continue
                    first_fail = point
                    break

                refinements = []
                if first_fail is None:
                    status = "below_tested_range"
                elif last_pass is None:
                    status = "reference_failed"
                else:
                    status = "refined"
                    lower = dict(first_fail)
                    upper = dict(last_pass)
                    for index in range(1, 4):
                        label = f"R{index}"
                        throughput = geometric_midpoint(
                            lower["throughput_mbps"], upper["throughput_mbps"]
                        )
                        scenario = refinement_scenario(reference, direction, throughput, label)
                        result = execute_profile(
                            app_name, direction, label, scenario, "refinement"
                        )
                        point = {"profile": label, "throughput_mbps": throughput}
                        refinements.append({**point, "outcome": "pass" if result["success"] else "fail"})
                        if result["success"]:
                            upper = point
                        else:
                            lower = point
                    last_pass, first_fail = upper, lower

                bounds = {
                    "app": app_name,
                    "direction": direction,
                    "status": status,
                    "coarse_profiles_tested": tested,
                    "refinements": refinements,
                    "failure_profile": first_fail.get("profile") if first_fail else None,
                    "failure_throughput_mbps": first_fail.get("throughput_mbps") if first_fail else None,
                    "success_profile": last_pass.get("profile") if last_pass else None,
                    "success_throughput_mbps": last_pass.get("throughput_mbps") if last_pass else None,
                }
                bounds_rows.append(bounds)
                bound_path = study / "apps" / app_name / direction / "threshold_bounds.json"
                write_json(bound_path, bounds)
                logger.info(
                    "BOUND %s/%s | %s | fail=%s | pass=%s",
                    app_name, direction, status,
                    bounds["failure_throughput_mbps"],
                    bounds["success_throughput_mbps"],
                )
        write_json(study / "threshold_bounds.json", {"bounds": bounds_rows})
        bound_columns = (
            "app", "direction", "status", "failure_profile",
            "failure_throughput_mbps", "success_profile", "success_throughput_mbps",
            "coarse_profiles_tested", "refinements",
        )
        with (study / "threshold_bounds.csv").open("w", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=bound_columns)
            writer.writeheader()
            for row in bounds_rows:
                writer.writerow({key: row.get(key) for key in bound_columns})
        manifest["status"] = "completed"
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        logger.warning("Experiment interrupted")
    except Exception as exc:
        manifest["status"] = "failed"
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        logger.exception("Experiment failed")
        raise
    finally:
        if active_proxy is not None:
            stop_processes(active_proxy)
        if device_online(args.serial):
            stop_emulator(args.serial)
        elif emulator is not None and emulator.poll() is None:
            stop_processes(emulator)
        manifest["ended_at"] = now()
        write_json(study / "study_manifest.json", manifest)
        save_summaries(study, manifest, results)
        if existing_emulator and not args.no_restore_emulator:
            logger.info("Restoring ordinary unproxied emulator")
            restore_emulator(args.avd)
    if manifest["status"] == "completed":
        from scripts.analyze_mobile_controlled_experiment import analyze, generate_analysis

        verification = analyze(study)
        generate_analysis(study, manifest, verification["results"], verification)
        logger.info("ANALYSIS | %s", study / "analysis")
    logger.info("DONE | %s", study)


if __name__ == "__main__":
    main()
