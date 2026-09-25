"""Minimal Codebase Memory MCP stdio client for Benchmark 007."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class CodebaseMemoryError(RuntimeError):
    """Raised when the benchmark-local MCP bridge cannot complete a request."""


@dataclass(frozen=True)
class McpObservation:
    tool: str
    duration_ms: int
    is_error: bool
    arguments: dict[str, object]

    def to_mapping(self) -> dict[str, object]:
        return {
            "tool": self.tool,
            "duration_ms": self.duration_ms,
            "is_error": self.is_error,
            "arguments": self.arguments,
        }


class CodebaseMemoryMcpClient:
    """Small synchronous MCP stdio client with deterministic per-call telemetry."""

    def __init__(
        self,
        binary: str,
        *,
        environment: dict[str, str] | None = None,
        response_timeout_seconds: float = 120.0,
    ) -> None:
        self.binary = binary
        self.environment = dict(environment or os.environ)
        self.response_timeout_seconds = response_timeout_seconds
        self._process: subprocess.Popen[str] | None = None
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None
        self._stderr_tail: list[str] = []
        self._request_id = 0
        self._observations: list[McpObservation] = []

    @property
    def observations(self) -> tuple[McpObservation, ...]:
        return tuple(self._observations)

    @property
    def stderr_tail(self) -> tuple[str, ...]:
        return tuple(self._stderr_tail)

    def version(self) -> str:
        completed = subprocess.run(
            [self.binary, "--version"],
            check=True,
            text=True,
            capture_output=True,
            env=self.environment,
            timeout=15,
        )
        return completed.stdout.strip() or completed.stderr.strip()

    def start(self) -> None:
        if self._process is not None:
            return
        self._process = subprocess.Popen(
            [self.binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=self.environment,
        )
        if (
            self._process.stdin is None
            or self._process.stdout is None
            or self._process.stderr is None
        ):
            raise CodebaseMemoryError("failed to open Codebase Memory MCP stdio pipes")
        self._reader = threading.Thread(target=self._read_responses, daemon=True)
        self._stderr_reader = threading.Thread(target=self._read_stderr, daemon=True)
        self._reader.start()
        self._stderr_reader.start()
        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "agentsorch-benchmark-007", "version": "1"},
            },
        )
        self._notify("notifications/initialized", {})

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    def __enter__(self) -> CodebaseMemoryMcpClient:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def index_repository(self, repository: Path) -> dict[str, object]:
        return self.call_tool(
            "index_repository",
            {"repo_path": str(repository.resolve()), "mode": "full"},
            timeout_seconds=300.0,
        )

    def call_tool(
        self,
        tool: str,
        arguments: dict[str, object],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, object]:
        self.start()
        started = time.monotonic()
        is_error = False
        try:
            reply = self._request(
                "tools/call",
                {"name": tool, "arguments": arguments},
                timeout_seconds=timeout_seconds,
            )
            if "error" in reply:
                raise CodebaseMemoryError(
                    f"Codebase Memory MCP {tool} JSON-RPC error: {reply['error']!r}"
                )
            result = reply.get("result")
            if not isinstance(result, dict):
                raise CodebaseMemoryError(
                    f"Codebase Memory MCP {tool} returned no result object"
                )
            if bool(result.get("isError")):
                raise CodebaseMemoryError(
                    f"Codebase Memory MCP {tool} reported isError: {result!r}"
                )
            return _tool_payload(result)
        except Exception:
            is_error = True
            raise
        finally:
            self._observations.append(
                McpObservation(
                    tool=tool,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    is_error=is_error,
                    arguments=dict(arguments),
                )
            )

    def _read_responses(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for raw in process.stdout:
            line = raw.strip()
            if not line.startswith("{"):
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict):
                self._responses.put(message)

    def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        for raw in process.stderr:
            line = raw.rstrip()
            if not line:
                continue
            self._stderr_tail.append(line)
            if len(self._stderr_tail) > 100:
                del self._stderr_tail[:-100]

    def _request(
        self,
        method: str,
        params: dict[str, object],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        process = self._process
        if process is None or process.stdin is None:
            raise CodebaseMemoryError("Codebase Memory MCP process is not running")
        self._request_id += 1
        request_id = self._request_id
        process.stdin.write(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": params,
                },
                separators=(",", ":"),
            )
            + "\n"
        )
        process.stdin.flush()
        deadline = time.monotonic() + (
            timeout_seconds or self.response_timeout_seconds
        )
        pending: list[dict[str, Any]] = []
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CodebaseMemoryError(self._timeout_message(method))
                try:
                    message = self._responses.get(timeout=remaining)
                except queue.Empty as exc:
                    raise CodebaseMemoryError(self._timeout_message(method)) from exc
                if message.get("id") == request_id:
                    return message
                pending.append(message)
        finally:
            for message in pending:
                self._responses.put(message)

    def _timeout_message(self, method: str) -> str:
        process = self._process
        status = process.poll() if process is not None else None
        tail = " | ".join(self._stderr_tail[-5:])
        detail = f"; process_status={status}"
        if tail:
            detail += f"; stderr_tail={tail}"
        return f"timed out waiting for Codebase Memory MCP method {method!r}{detail}"

    def _notify(self, method: str, params: dict[str, object]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise CodebaseMemoryError("Codebase Memory MCP process is not running")
        process.stdin.write(
            json.dumps(
                {"jsonrpc": "2.0", "method": method, "params": params},
                separators=(",", ":"),
            )
            + "\n"
        )
        process.stdin.flush()


def _tool_payload(result: dict[str, Any]) -> dict[str, object]:
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and structured:
        return {str(key): value for key, value in structured.items()}
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return {str(key): value for key, value in parsed.items()}
    raise CodebaseMemoryError("Codebase Memory MCP tool returned no structured JSON payload")
