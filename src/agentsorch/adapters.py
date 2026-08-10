"""Coder CLI adapter contracts and the reference Codex implementation."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from agentsorch.models import CoderDefinition, PlanStep


class CoderAdapterError(ValueError):
    pass


@dataclass(frozen=True)
class CoderInvocation:
    coder: str
    adapter: str
    argv: tuple[str, ...]
    stdin: str
    workspace: Path
    timeout_seconds: int
    expected_outputs: tuple[str, ...] = ()
    environment: dict[str, str] = field(default_factory=dict)
    cancel_file: Path | None = None

    def preview(self) -> dict[str, object]:
        return {
            "coder": self.coder,
            "adapter": self.adapter,
            "argv": list(self.argv),
            "command": shlex.join(self.argv),
            "workspace": str(self.workspace),
            "timeout_seconds": self.timeout_seconds,
            "expected_outputs": list(self.expected_outputs),
            "cancel_file": str(self.cancel_file) if self.cancel_file else None,
        }


@dataclass(frozen=True)
class CoderResult:
    status: str
    returncode: int | None
    stdout: str
    stderr: str
    final_message: str
    timed_out: bool = False
    usage: dict[str, int] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        return {
            "status": self.status,
            "returncode": self.returncode,
            "timed_out": self.timed_out,
            "final_message": self.final_message,
            "usage": self.usage,
        }


class CoderAdapter(Protocol):
    adapter_id: str

    def doctor(self, definition: CoderDefinition) -> dict[str, object]: ...

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation: ...

    def run(self, invocation: CoderInvocation) -> CoderResult: ...


class BaseProcessAdapter:
    adapter_id = "generic-cli"

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        executable = shutil.which(definition.command)
        result: dict[str, object] = {
            "coder": definition.id,
            "adapter": definition.adapter,
            "command": definition.command,
            "available": executable is not None,
            "path": executable,
        }
        if executable:
            version = subprocess.run(
                [executable, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            result["version"] = (version.stdout or version.stderr).strip()
            result["version_returncode"] = version.returncode
        return result

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        raw_args = definition.defaults.get("args", [])
        if not isinstance(raw_args, list):
            raise CoderAdapterError(f"coder {definition.id!r} defaults.args must be a list")
        values = {
            "model": step.model or "",
            "reasoning_effort": step.reasoning_effort or "",
            "sandbox": step.sandbox,
            "workspace": str(workspace.resolve()),
        }
        argv = [definition.command]
        for raw_arg in raw_args:
            rendered = str(raw_arg).format_map(values)
            if rendered:
                argv.append(rendered)
        for option, value in (
            ("model", step.model),
            ("reasoning_effort", step.reasoning_effort),
            ("sandbox", step.sandbox),
        ):
            if value and raw_args and not any(f"{{{option}}}" in str(arg) for arg in raw_args):
                raise CoderAdapterError(f"coder_option_not_supported:{definition.id}:{option}")
        return CoderInvocation(
            coder=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        executable = shutil.which(invocation.argv[0])
        if executable is None:
            raise CoderAdapterError(f"coder_cli_command_not_found:{invocation.argv[0]}")
        try:
            process = subprocess.Popen(
                [executable, *invocation.argv[1:]],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=invocation.workspace,
                env={**os.environ, **invocation.environment},
                start_new_session=True,
            )
        except OSError as exc:
            raise CoderAdapterError(f"coder_cli_start_failed:{invocation.argv[0]}:{exc}") from exc
        deadline = time.monotonic() + invocation.timeout_seconds
        pending_input: str | None = invocation.stdin
        while True:
            if invocation.cancel_file and invocation.cancel_file.exists():
                os.killpg(process.pid, signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=5)
                return CoderResult(
                    status="cancelled",
                    returncode=process.returncode,
                    stdout=stdout,
                    stderr=stderr,
                    final_message="Coder CLI execution cancelled.",
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                os.killpg(process.pid, signal.SIGKILL)
                stdout, stderr = process.communicate()
                return CoderResult(
                    status="failed",
                    returncode=None,
                    stdout=stdout,
                    stderr=stderr,
                    final_message="Coder CLI timed out.",
                    timed_out=True,
                )
            try:
                stdout, stderr = process.communicate(
                    input=pending_input, timeout=min(0.5, remaining)
                )
                break
            except subprocess.TimeoutExpired:
                pending_input = None
                continue
        completed = subprocess.CompletedProcess(
            args=list(invocation.argv),
            returncode=process.returncode,
            stdout=stdout,
            stderr=stderr,
        )
        return self._normalize(completed)

    def _normalize(self, completed: subprocess.CompletedProcess[str]) -> CoderResult:
        return CoderResult(
            status="succeeded" if completed.returncode == 0 else "failed",
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            final_message=completed.stdout.strip(),
        )


class StructuredJsonAdapter(BaseProcessAdapter):
    response_keys: tuple[str, ...] = ("result", "response", "message")

    def _normalize(self, completed: subprocess.CompletedProcess[str]) -> CoderResult:
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError:
            return super()._normalize(completed)
        if not isinstance(payload, dict):
            return super()._normalize(completed)
        final_message = next(
            (str(payload[key]) for key in self.response_keys if payload.get(key) is not None),
            completed.stdout.strip(),
        )
        usage = _extract_usage(payload)
        return CoderResult(
            status="succeeded" if completed.returncode == 0 else "failed",
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            final_message=final_message,
            usage=usage,
        )


class ClaudeCliAdapter(StructuredJsonAdapter):
    adapter_id = "claude-cli"
    response_keys = ("result", "response", "message")

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        if step.reasoning_effort:
            raise CoderAdapterError(f"coder_option_not_supported:{definition.id}:reasoning_effort")
        if step.sandbox not in {"read-only", "workspace-write"}:
            raise CoderAdapterError(f"coder_option_not_supported:{definition.id}:sandbox")
        argv = [definition.command, "--print", "--output-format", "json"]
        if step.model:
            argv.extend(["--model", step.model])
        permission_mode = "plan" if step.sandbox == "read-only" else "acceptEdits"
        argv.extend(["--permission-mode", permission_mode])
        return CoderInvocation(
            coder=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )


class GeminiCliAdapter(StructuredJsonAdapter):
    adapter_id = "gemini-cli"
    response_keys = ("response", "result", "message")

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        if step.reasoning_effort:
            raise CoderAdapterError(f"coder_option_not_supported:{definition.id}:reasoning_effort")
        if step.sandbox not in {"read-only", "workspace-write"}:
            raise CoderAdapterError(f"coder_option_not_supported:{definition.id}:sandbox")
        approval_mode = "plan" if step.sandbox == "read-only" else "auto_edit"
        argv = [
            definition.command,
            "--output-format",
            "json",
            "--approval-mode",
            approval_mode,
        ]
        if step.sandbox == "workspace-write":
            argv.append("--sandbox")
        if step.model:
            argv.extend(["--model", step.model])
        return CoderInvocation(
            coder=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )


class CodexCliAdapter(BaseProcessAdapter):
    adapter_id = "codex-cli"

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        argv = [
            definition.command,
            "exec",
            "--json",
            "--ephemeral",
            "--color",
            "never",
            "--sandbox",
            step.sandbox,
            "-C",
            str(workspace.resolve()),
        ]
        if step.model:
            argv.extend(["--model", step.model])
        if step.reasoning_effort:
            argv.extend(["-c", f'model_reasoning_effort="{step.reasoning_effort}"'])
        argv.append("-")
        return CoderInvocation(
            coder=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )

    def _normalize(self, completed: subprocess.CompletedProcess[str]) -> CoderResult:
        final_message = ""
        usage: dict[str, int] = {}
        for line in completed.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                text = item.get("text")
                if isinstance(text, str):
                    final_message = text
            raw_usage = event.get("usage")
            if isinstance(raw_usage, dict):
                for key, value in raw_usage.items():
                    if isinstance(value, int):
                        usage[str(key)] = value
        if not final_message:
            final_message = completed.stdout.strip()
        if "input_tokens" in usage:
            usage["uncached_input_tokens"] = max(
                0, usage["input_tokens"] - usage.get("cached_input_tokens", 0)
            )
        return CoderResult(
            status="succeeded" if completed.returncode == 0 else "failed",
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            final_message=final_message,
            usage=usage,
        )


_ADAPTERS: dict[str, CoderAdapter] = {
    CodexCliAdapter.adapter_id: CodexCliAdapter(),
    ClaudeCliAdapter.adapter_id: ClaudeCliAdapter(),
    GeminiCliAdapter.adapter_id: GeminiCliAdapter(),
    BaseProcessAdapter.adapter_id: BaseProcessAdapter(),
}


def get_coder_adapter(adapter_id: str) -> CoderAdapter:
    try:
        return _ADAPTERS[adapter_id]
    except KeyError as exc:
        raise CoderAdapterError(f"coder_adapter_not_supported:{adapter_id}") from exc


def register_coder_adapter(adapter: CoderAdapter, *, replace: bool = False) -> None:
    if adapter.adapter_id in _ADAPTERS and not replace:
        raise CoderAdapterError(f"coder_adapter_already_registered:{adapter.adapter_id}")
    _ADAPTERS[adapter.adapter_id] = adapter


def _timeout_text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    return value.decode(errors="replace") if isinstance(value, bytes) else value


def _extract_usage(payload: dict[str, object]) -> dict[str, int]:
    usage: dict[str, int] = {}

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = str(key).lower()
                if isinstance(item, int) and "token" in normalized:
                    usage[normalized] = usage.get(normalized, 0) + item
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    raw_usage = payload.get("usage", payload.get("stats", {}))
    visit(raw_usage)
    return usage
