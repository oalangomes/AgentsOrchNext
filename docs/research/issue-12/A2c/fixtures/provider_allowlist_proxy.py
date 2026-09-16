"""Research-only CONNECT proxy that permits an explicit provider allowlist.

This fixture is intentionally tiny: it accepts only HTTP CONNECT requests to
configured TLS destinations, records only the destination authority and
decision, and relays bytes without decrypting content.  It is not a production
proxy or a reusable sandbox component.
"""

from __future__ import annotations

import os
import select
import socket
import threading
from pathlib import Path


ALLOWED = frozenset(
    host.strip().lower()
    for host in os.environ["A2C_ALLOWED_HOSTS"].split(",")
    if host.strip()
)
LOG_PATH = Path(os.environ.get("A2C_PROXY_LOG", "/tmp/a2c-proxy.log"))


def record(authority: str, decision: str) -> None:
    """Append only destination and allow/deny result for the experiment."""

    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(f"{decision} {authority}\n")


def tunnel(client: socket.socket, upstream: socket.socket) -> None:
    """Relay opaque TLS bytes until either endpoint closes."""

    sockets = [client, upstream]
    while True:
        readable, _, _ = select.select(sockets, [], [], 30)
        if not readable:
            return
        for source in readable:
            payload = source.recv(65_536)
            if not payload:
                return
            (upstream if source is client else client).sendall(payload)


def handle(client: socket.socket) -> None:
    """Allow one constrained CONNECT tunnel or reject the request."""

    with client:
        request = b""
        while b"\r\n\r\n" not in request and len(request) < 16_384:
            block = client.recv(4_096)
            if not block:
                return
            request += block
        first_line = request.split(b"\r\n", 1)[0].decode("ascii", "replace")
        fields = first_line.split()
        if len(fields) != 3 or fields[0] != "CONNECT" or ":" not in fields[1]:
            record("invalid", "DENY")
            client.sendall(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            return
        host, raw_port = fields[1].rsplit(":", 1)
        host = host.rstrip(".").lower()
        try:
            port = int(raw_port)
        except ValueError:
            record(fields[1], "DENY")
            client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        authority = f"{host}:{port}"
        if host not in ALLOWED or port != 443:
            record(authority, "DENY")
            client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        try:
            upstream = socket.create_connection((host, port), timeout=15)
        except OSError:
            record(authority, "UPSTREAM_FAILURE")
            client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            return
        record(authority, "ALLOW")
        with upstream:
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            tunnel(client, upstream)


def main() -> None:
    """Listen for the Docker-internal workload network."""

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("0.0.0.0", 3128))
    listener.listen()
    while True:
        client, _ = listener.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
