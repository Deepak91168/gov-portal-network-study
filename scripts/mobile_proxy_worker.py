"""HTTP CONNECT proxy whose outbound sockets are created inside Mahimahi.

The controller creates the listening socket in the host network namespace and
passes its file descriptor through Mahimahi. Accepting that inherited socket
keeps it reachable by the Android emulator, while new upstream sockets inherit
the worker's shaped network namespace.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import selectors
import socket
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit


BUFFER_SIZE = 64 * 1024
HEADER_LIMIT = 64 * 1024


class EventWriter:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def write(self, payload: dict) -> None:
        line = json.dumps(payload, allow_nan=False)
        with self.lock, self.path.open("a") as destination:
            destination.write(line + "\n")


def proxy_configuration() -> tuple[str, int, str | None] | None:
    value = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not value:
        return None
    parsed = urlsplit(value if "://" in value else f"http://{value}")
    if not parsed.hostname:
        raise RuntimeError("Invalid HTTPS_PROXY value")
    authorization = None
    if parsed.username is not None:
        credentials = f"{unquote(parsed.username)}:{unquote(parsed.password or '')}"
        authorization = "Basic " + base64.b64encode(credentials.encode()).decode()
    return parsed.hostname, parsed.port or 8080, authorization


def receive_headers(connection: socket.socket) -> bytes:
    content = b""
    while b"\r\n\r\n" not in content:
        block = connection.recv(4096)
        if not block:
            break
        content += block
        if len(content) > HEADER_LIMIT:
            raise ValueError("Proxy request headers exceed the safety limit")
    return content


def connect_target(request: bytes) -> tuple[str, int]:
    line = request.split(b"\r\n", 1)[0].decode("latin-1")
    method, target, _ = line.split(" ", 2)
    if method.upper() == "CONNECT":
        host, separator, port = target.rpartition(":")
        if not separator:
            return target, 443
        return host, int(port)
    parsed = urlsplit(target)
    if not parsed.hostname:
        raise ValueError("Direct proxy requests must use an absolute URL")
    return parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


def with_proxy_authorization(request: bytes, authorization: str | None) -> bytes:
    if not authorization or b"\r\nProxy-Authorization:" in request:
        return request
    head, separator, tail = request.partition(b"\r\n\r\n")
    return head + f"\r\nProxy-Authorization: {authorization}".encode() + separator + tail


def relay(left: socket.socket, right: socket.socket) -> tuple[int, int]:
    selector = selectors.DefaultSelector()
    left.setblocking(False)
    right.setblocking(False)
    selector.register(left, selectors.EVENT_READ, (right, "upload"))
    selector.register(right, selectors.EVENT_READ, (left, "download"))
    totals = {"upload": 0, "download": 0}
    while True:
        events = selector.select(120)
        if not events:
            break
        for key, _ in events:
            destination, direction = key.data
            try:
                content = key.fileobj.recv(BUFFER_SIZE)
            except BlockingIOError:
                continue
            if not content:
                return totals["upload"], totals["download"]
            view = memoryview(content)
            while view:
                try:
                    sent = destination.send(view)
                    view = view[sent:]
                except BlockingIOError:
                    continue
            totals[direction] += len(content)
    return totals["upload"], totals["download"]


def handle(client: socket.socket, peer, events: EventWriter, upstream) -> None:
    started = time.monotonic()
    remote = None
    upload_bytes = download_bytes = 0
    error = None
    try:
        request = receive_headers(client)
        if not request:
            return
        method = request.split(b" ", 1)[0].decode("ascii", errors="replace").upper()
        if upstream:
            host, port, authorization = upstream
            remote = socket.create_connection((host, port), timeout=30)
            remote.sendall(with_proxy_authorization(request, authorization))
            upload_bytes += len(request)
            if method == "CONNECT":
                response = receive_headers(remote)
                client.sendall(response)
                download_bytes += len(response)
                status = response.split(b"\r\n", 1)[0]
                if b" 200 " not in status:
                    raise ConnectionError(status.decode("latin-1", errors="replace"))
        else:
            host, port = connect_target(request)
            remote = socket.create_connection((host, port), timeout=30)
            if method == "CONNECT":
                response = b"HTTP/1.0 200 Connection established\r\n\r\n"
                client.sendall(response)
                download_bytes += len(response)
            else:
                remote.sendall(request)
                upload_bytes += len(request)
        uploaded, downloaded = relay(client, remote)
        upload_bytes += uploaded
        download_bytes += downloaded
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        client.close()
        if remote is not None:
            remote.close()
        events.write({
            "peer": peer[0] if peer else None,
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "upload_bytes": upload_bytes,
            "download_bytes": download_bytes,
            "error": error,
        })


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen-fd", type=int, required=True)
    parser.add_argument("--events", type=Path, required=True)
    args = parser.parse_args()
    listener = socket.socket(fileno=args.listen_fd)
    events = EventWriter(args.events)
    upstream = proxy_configuration()
    events.write({
        "event": "proxy_started",
        "namespace": os.readlink("/proc/self/ns/net"),
        "mahimahi_base": os.environ.get("MAHIMAHI_BASE"),
        "upstream_proxy": bool(upstream),
    })
    while True:
        client, peer = listener.accept()
        thread = threading.Thread(
            target=handle, args=(client, peer, events, upstream), daemon=True
        )
        thread.start()


if __name__ == "__main__":
    main()
