"""Executor adapter contracts for the context-first runtime."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from agentsorch.lifecycle.definitions import ExecutionContextEnvelope
from agentsorch.models import CoderDefinition, PlanStep


class CoderAdapterError(ValueError):
    """Report an unsupported or unavailable mechanical coder adapter."""


@runtime_checkable
class MechanicalInvocation(Protocol):
    """Internal process seam shared without lifecycle or caller authority."""

    @property
    def argv(self) -> tuple[str, ...]:
        """Return the executable and argument vector."""

        ...

    @property
    def stdin(self) -> str:
        """Return stdin content for the child process."""

        ...

    @property
    def workspace(self) -> Path:
        """Return the explicit process working directory."""

        ...

    @property
    def timeout_seconds(self) -> int:
        """Return the bounded process timeout."""

        ...

    @property
    def environment(self) -> dict[str, str]:
        """Return the explicit process environment."""

        ...

    @property
    def cancel_file(self) -> Path | None:
        """Return the optional cancellation signal path."""

        ...


@runtime_checkable
class ProcessEnvironmentIsolation(Protocol):
    """Optional process policy that preserves legacy ambient inheritance."""

    @property
    def inherit_ambient_environment(self) -> bool:
        """Return whether the mechanical process may inherit ambient variables."""

        ...


@dataclass(frozen=True)
class CoderInvocation:
    """One adapter-owned command invocation with bounded process settings."""

    executor: str
    adapter: str
    argv: tuple[str, ...]
    stdin: str
    workspace: Path
    timeout_seconds: int
    expected_outputs: tuple[str, ...] = ()
    environment: dict[str, str] = field(default_factory=dict)
    cancel_file: Path | None = None
    inherit_ambient_environment: bool = True

    @property
    def coder(self) -> str:
        """Return the legacy coder name for compatibility callers."""

        return self.executor

    def preview(self) -> dict[str, object]:
        """Return non-sensitive invocation facts suitable for a preview."""

        return {
            "executor": self.executor,
            "adapter": self.adapter,
            "argv": list(self.argv),
            "workspace": str(self.workspace),
            "timeout_seconds": self.timeout_seconds,
            "expected_outputs": list(self.expected_outputs),
        }


@dataclass(frozen=True)
class LifecycleProcessOptions:
    """Effective operational options for one non-mutable lifecycle process."""

    model: str | None
    reasoning_effort: str | None
    sandbox: str
    timeout_seconds: int
    environment: dict[str, str] = field(default_factory=dict)
    cancel_file: Path | None = None
    result_schema_path: Path | None = None

    def __post_init__(self) -> None:
        """Reject unresolved or unsafe process configuration."""

        if self.sandbox != "read-only":
            raise ValueError("non-mutable lifecycle process requires read-only sandbox")
        if self.timeout_seconds < 1:
            raise ValueError("lifecycle process timeout must be positive")
        if self.result_schema_path is not None and not self.result_schema_path.is_absolute():
            raise ValueError("lifecycle result schema path must be absolute")


@dataclass(frozen=True)
class CoderResult:
    """Normalized mechanical process facts returned by a coder adapter."""

    status: str
    returncode: int | None
    stdout: str
    stderr: str
    final_message: str
    timed_out: bool = False
    usage: dict[str, int] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        """Serialize safe process facts for higher-level normalization."""

        return {
            "status": self.status,
            "returncode": self.returncode,
            "timed_out": self.timed_out,
            "final_message": self.final_message,
            "usage": self.usage,
        }


class CoderAdapter(Protocol):
    """Legacy PlanStep-to-process adapter contract."""

    adapter_id: str

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        """Report local executable availability and safe adapter metadata."""

        ...

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        """Translate a legacy planner step into one mechanical invocation."""

        ...

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run one previously built mechanical invocation."""

        ...


class LifecycleProcessAdapter(Protocol):
    """Mechanical Envelope-to-process boundary with no lifecycle authority."""

    adapter_id: str

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        """Translate an immutable envelope and resolved options to one process."""

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run one bounded mechanical process invocation."""


class CodexCliAdapter:
    """Mechanical adapter for the external Codex CLI."""

    adapter_id = "codex-cli"

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        """Report executable availability for one Codex configuration."""

        return _doctor(definition)

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        """Build a legacy PlanStep-based Codex invocation."""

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
            executor=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run Codex and normalize its JSONL terminal facts."""

        return _run_process(invocation, _normalize_codex)

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        """Build an isolated, stdin-prompted structured Codex lifecycle invocation."""

        del envelope
        if options.result_schema_path is None:
            raise CoderAdapterError("lifecycle_result_schema_path_missing")
        argv = [
            definition.command,
            "exec",
            "--json",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--color",
            "never",
            "--sandbox",
            options.sandbox,
            "-C",
            str(workspace.resolve()),
            "--output-schema",
            str(options.result_schema_path),
        ]
        if options.model:
            argv.extend(["--model", options.model])
        if options.reasoning_effort:
            argv.extend(["-c", f'model_reasoning_effort="{options.reasoning_effort}"'])
        argv.append("-")
        return CoderInvocation(
            executor=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=options.timeout_seconds,
            environment=dict(options.environment),
            cancel_file=options.cancel_file,
            inherit_ambient_environment=False,
        )


class GitHubCopilotCliAdapter:
    """Programmatic GitHub Copilot CLI executor with bounded tool permissions."""

    adapter_id = "github-copilot-cli"

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        """Report executable availability for one Copilot configuration."""

        return _doctor(definition)

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        """Build a legacy PlanStep-based Copilot invocation."""

        permissions = "read" if step.sandbox == "read-only" else "read,write,shell"
        argv = [
            definition.command,
            "-C",
            str(workspace.resolve()),
            "--silent",
            "--no-color",
            "--no-ask-user",
            "--no-auto-update",
            "--no-remote",
            "--no-remote-export",
            f"--allow-tool={permissions}",
        ]
        if step.model:
            argv.extend(["--model", step.model])
        if step.reasoning_effort:
            argv.append(f"--effort={step.reasoning_effort}")
        return CoderInvocation(
            executor=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
            environment=definition.environment,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run Copilot and normalize its terminal facts."""

        return _run_process(invocation, _normalize_copilot)

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        """Reject lifecycle execution until this adapter supports strict results."""

        del definition, envelope, prompt, workspace, options
        raise CoderAdapterError("lifecycle_structured_output_not_supported:github-copilot-cli")


_ADAPTERS: dict[str, CoderAdapter] = {
    CodexCliAdapter.adapter_id: CodexCliAdapter(),
    GitHubCopilotCliAdapter.adapter_id: GitHubCopilotCliAdapter(),
}


def get_coder_adapter(adapter_id: str) -> CoderAdapter:
    """Return a registered mechanical coder adapter by stable identifier."""

    try:
        return _ADAPTERS[adapter_id]
    except KeyError as exc:
        raise CoderAdapterError(f"executor_adapter_not_supported:{adapter_id}") from exc


def register_coder_adapter(adapter: CoderAdapter, *, replace: bool = False) -> None:
    """Register one mechanical adapter, optionally replacing a test double."""

    if adapter.adapter_id in _ADAPTERS and not replace:
        raise CoderAdapterError(f"executor_adapter_already_registered:{adapter.adapter_id}")
    _ADAPTERS[adapter.adapter_id] = adapter


def _doctor(definition: CoderDefinition) -> dict[str, object]:
    executable = shutil.which(definition.command)
    result: dict[str, object] = {
        "executor": definition.id,
        "adapter": definition.adapter,
        "command": definition.command,
        "available": executable is not None,
        "path": executable,
    }
    if executable:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        result["version"] = (completed.stdout or completed.stderr).strip()
    return result


def _run_process(
    invocation: MechanicalInvocation,
    normalize: Callable[[int | None, str, str], CoderResult],
) -> CoderResult:
    executable = shutil.which(invocation.argv[0])
    if executable is None:
        raise CoderAdapterError(f"executor_cli_command_not_found:{invocation.argv[0]}")
    environment = dict(invocation.environment)
    if (
        not isinstance(invocation, ProcessEnvironmentIsolation)
        or invocation.inherit_ambient_environment
    ):
        environment = {**os.environ, **environment}
    process = subprocess.Popen(
        [executable, *invocation.argv[1:]],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=invocation.workspace,
        env=environment,
        start_new_session=True,
    )
    deadline = time.monotonic() + invocation.timeout_seconds
    pending_input: str | None = invocation.stdin
    while True:
        if invocation.cancel_file and invocation.cancel_file.exists():
            os.killpg(process.pid, signal.SIGTERM)  # type: ignore[attr-defined,unused-ignore]
            stdout, stderr = process.communicate(timeout=5)
            return CoderResult(
                status="cancelled",
                returncode=process.returncode,
                stdout=stdout,
                stderr=stderr,
                final_message="Executor cancelled.",
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            os.killpg(process.pid, signal.SIGKILL)  # type: ignore[attr-defined,unused-ignore]
            stdout, stderr = process.communicate()
            return CoderResult(
                status="failed",
                returncode=None,
                stdout=stdout,
                stderr=stderr,
                final_message="Executor timed out.",
                timed_out=True,
            )
        try:
            stdout, stderr = process.communicate(
                input=pending_input,
                timeout=min(0.5, remaining),
            )
            break
        except subprocess.TimeoutExpired:
            pending_input = None
            continue
    return normalize(process.returncode, stdout, stderr)


def _normalize_codex(returncode: int | None, stdout: str, stderr: str) -> CoderResult:
    final_message = ""
    usage: dict[str, int] = {}
    for line in stdout.splitlines():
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
        final_message = stdout.strip()
    if "input_tokens" in usage:
        usage["uncached_input_tokens"] = max(
            0, usage["input_tokens"] - usage.get("cached_input_tokens", 0)
        )
    return CoderResult(
        status="succeeded" if returncode == 0 else "failed",
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        final_message=final_message,
        usage=usage,
    )


def _normalize_copilot(returncode: int | None, stdout: str, stderr: str) -> CoderResult:
    return CoderResult(
        status="succeeded" if returncode == 0 else "failed",
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        final_message=stdout.strip(),
    )
