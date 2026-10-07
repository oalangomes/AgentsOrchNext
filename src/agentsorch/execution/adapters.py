"""Executor adapter contracts for the context-first runtime."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from agentsorch.lifecycle.definitions import ExecutionContextEnvelope
from agentsorch.models import CoderDefinition, PlanStep


class CoderAdapterError(ValueError):
    """Report an unsupported or unavailable mechanical coder adapter."""


LifecycleExecutionPermission = Literal[
    "workspace_read",
    "workspace_write",
    "shell",
    "network",
    "direct_web_tools",
    "external_directories",
    "plugins",
    "mcp",
    "persistent_sessions",
    "subagents",
]

LIFECYCLE_EXECUTION_PERMISSIONS: tuple[LifecycleExecutionPermission, ...] = (
    "workspace_read",
    "workspace_write",
    "shell",
    "network",
    "direct_web_tools",
    "external_directories",
    "plugins",
    "mcp",
    "persistent_sessions",
    "subagents",
)
_RUNTIME_OWNED_PERMISSION_FACTS = frozenset(
    {"allow_isolated_parallel", "secret_environment"}
)


@dataclass(frozen=True)
class ResolvedLifecyclePermissions:
    """Exact lifecycle execution permissions derived from an Envelope."""

    granted: tuple[LifecycleExecutionPermission, ...]
    denied: tuple[LifecycleExecutionPermission, ...]

    def __post_init__(self) -> None:
        """Require one explicit grant-or-denial decision for every known permission."""

        known = set(LIFECYCLE_EXECUTION_PERMISSIONS)
        granted = set(self.granted)
        denied = set(self.denied)
        if len(self.granted) != len(granted) or len(self.denied) != len(denied):
            raise ValueError("lifecycle permissions must be unique")
        if not granted <= known or not denied <= known or granted & denied or granted | denied != known:
            raise ValueError("lifecycle permissions must partition known permissions")
@dataclass(frozen=True)
class LifecycleAdapterCompatibility:
    """Adapter-owned proof that a governed lifecycle invocation is enforceable."""

    profile: str
    governed_execution_supported: bool
    project_configuration_isolated: bool
    supported_permission_grants: tuple[LifecycleExecutionPermission, ...] = ()
    enforced_permission_denials: tuple[LifecycleExecutionPermission, ...] = ()
    adapter_owned_environment_keys: tuple[str, ...] = ()
    structured_output: bool = True

    def __post_init__(self) -> None:
        """Reject incomplete compatibility claims before an adapter can use them."""

        if not self.profile.strip():
            raise ValueError("lifecycle adapter compatibility profile is required")
        known = set(LIFECYCLE_EXECUTION_PERMISSIONS)
        for field_name, values in (
            ("supported grants", self.supported_permission_grants),
            ("enforced denials", self.enforced_permission_denials),
        ):
            if len(values) != len(set(values)) or not set(values) <= known:
                raise ValueError(f"lifecycle adapter {field_name} are invalid")
        if (
            len(self.adapter_owned_environment_keys)
            != len(set(self.adapter_owned_environment_keys))
            or any(not key.strip() for key in self.adapter_owned_environment_keys)
        ):
            raise ValueError("lifecycle adapter environment keys are invalid")


def resolve_non_mutable_lifecycle_permissions(
    envelope: ExecutionContextEnvelope,
) -> ResolvedLifecyclePermissions:
    """Resolve Envelope policy facts without inferring permissions from capabilities."""

    permissions = _resolve_lifecycle_permissions(envelope, boundary="non_mutable_lifecycle")
    if "workspace_write" in permissions.granted:
        raise CoderAdapterError("non_mutable_lifecycle_workspace_write_granted")
    return permissions


def resolve_mutable_lifecycle_permissions(
    envelope: ExecutionContextEnvelope,
) -> ResolvedLifecyclePermissions:
    """Resolve a mutable Envelope while requiring an explicit staging write grant."""

    if envelope.schema_version != 5 or not all(
        (
            envelope.source_ref,
            envelope.workspace_ref,
            envelope.base_revision,
            envelope.read_scope,
            envelope.write_scope,
            envelope.isolation_ref,
        )
    ):
        raise CoderAdapterError("mutable_lifecycle_coordinates_incomplete")
    permissions = _resolve_lifecycle_permissions(envelope, boundary="mutable_lifecycle")
    if "workspace_read" not in permissions.granted:
        raise CoderAdapterError("mutable_lifecycle_workspace_read_denied")
    if "workspace_write" not in permissions.granted:
        raise CoderAdapterError("mutable_lifecycle_workspace_write_denied")
    return permissions


def _resolve_lifecycle_permissions(
    envelope: ExecutionContextEnvelope,
    *,
    boundary: str,
) -> ResolvedLifecyclePermissions:
    """Resolve the known permission partition for one lifecycle boundary."""

    declared = envelope.effective_permissions
    unknown_enabled = sorted(
        key
        for key, value in declared.items()
        if key not in LIFECYCLE_EXECUTION_PERMISSIONS
        and key not in _RUNTIME_OWNED_PERMISSION_FACTS
        and value is True
    )
    if unknown_enabled:
        raise CoderAdapterError(
            f"{boundary}_unknown_permission_granted:" + ",".join(unknown_enabled)
        )
    non_boolean = sorted(
        key
        for key, value in declared.items()
        if key in LIFECYCLE_EXECUTION_PERMISSIONS and not isinstance(value, bool)
    )
    if non_boolean:
        raise CoderAdapterError(
            f"{boundary}_permission_not_boolean:" + ",".join(non_boolean)
        )
    granted = tuple(
        permission
        for permission in LIFECYCLE_EXECUTION_PERMISSIONS
        if declared.get(permission, False) is True
    )
    try:
        return ResolvedLifecyclePermissions(
            granted=granted,
            denied=tuple(
                permission
                for permission in LIFECYCLE_EXECUTION_PERMISSIONS
                if permission not in granted
            ),
        )
    except ValueError as exc:
        raise CoderAdapterError(f"{boundary}_permission_invalid:{exc}") from exc


def require_lifecycle_adapter_compatibility(
    adapter: object,
    permissions: ResolvedLifecyclePermissions,
) -> LifecycleAdapterCompatibility:
    """Fail closed unless one adapter proves policy and project-config enforcement."""

    adapter_id = str(getattr(adapter, "adapter_id", "unknown"))
    compatibility = getattr(adapter, "lifecycle_compatibility", None)
    if not isinstance(compatibility, LifecycleAdapterCompatibility):
        raise CoderAdapterError(f"lifecycle_adapter_compatibility_missing:{adapter_id}")
    if not compatibility.governed_execution_supported:
        raise CoderAdapterError(f"governed_execution_unsupported:{adapter_id}")
    if not compatibility.project_configuration_isolated:
        raise CoderAdapterError(f"lifecycle_project_configuration_not_isolated:{adapter_id}")
    if not compatibility.structured_output:
        raise CoderAdapterError(f"lifecycle_structured_output_not_supported:{adapter_id}")
    if not set(permissions.granted) <= set(compatibility.supported_permission_grants):
        raise CoderAdapterError(f"lifecycle_permission_grant_not_supported:{adapter_id}")
    if not set(permissions.denied) <= set(compatibility.enforced_permission_denials):
        raise CoderAdapterError(f"lifecycle_permission_denial_not_enforceable:{adapter_id}")
    return compatibility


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
    effective_permissions: ResolvedLifecyclePermissions | None = None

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
    """Effective operational options for one lifecycle process."""

    model: str | None
    reasoning_effort: str | None
    sandbox: str
    timeout_seconds: int
    environment: dict[str, str] = field(default_factory=dict)
    cancel_file: Path | None = None
    result_schema_path: Path | None = None

    def __post_init__(self) -> None:
        """Reject unresolved or unsafe process configuration."""

        if self.sandbox not in {"read-only", "workspace-write"}:
            raise ValueError("lifecycle process sandbox must be read-only or workspace-write")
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
    # codex-cli 0.153.2 exposes user-config/rules suppression but no project
    # configuration isolation flag.  It must therefore remain unavailable for
    # governed lifecycle execution until a certified CLI surface exists.
    lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile="codex-cli-project-config-isolation-unavailable",
        governed_execution_supported=False,
        project_configuration_isolated=False,
        structured_output=True,
    )

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        """Report executable availability for one Codex configuration."""

        report = _doctor(definition)
        report["governed_execution_supported"] = (
            self.lifecycle_compatibility.governed_execution_supported
        )
        report["project_configuration_isolated"] = (
            self.lifecycle_compatibility.project_configuration_isolated
        )
        return report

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

        permissions = resolve_non_mutable_lifecycle_permissions(envelope)
        require_lifecycle_adapter_compatibility(self, permissions)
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
            effective_permissions=permissions,
        )


_OPENCODE_CERTIFIED_VERSION = "1.18.35"
_OPENCODE_COMPATIBILITY_PROFILE = "opencode-cli-1.18.35-governed-v1"
_OPENCODE_RESERVED_ENVIRONMENT = frozenset(
    {
        "HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
    }
)


class OpenCodeCliAdapter:
    """Governed lifecycle adapter for one explicitly certified OpenCode CLI surface."""

    adapter_id = "opencode-cli"
    lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile=_OPENCODE_COMPATIBILITY_PROFILE,
        governed_execution_supported=True,
        project_configuration_isolated=True,
        supported_permission_grants=("workspace_read", "workspace_write"),
        enforced_permission_denials=LIFECYCLE_EXECUTION_PERMISSIONS,
        adapter_owned_environment_keys=(
            "HOME",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "XDG_CACHE_HOME",
            "XDG_STATE_HOME",
            "OPENCODE_DISABLE_PROJECT_CONFIG",
            "OPENCODE_DISABLE_CLAUDE_CODE",
            "OPENCODE_DISABLE_DEFAULT_PLUGINS",
            "OPENCODE_DISABLE_EXTERNAL_SKILLS",
            "OPENCODE_DISABLE_LSP_DOWNLOAD",
            "OPENCODE_DISABLE_MODELS_FETCH",
            "OPENCODE_DISABLE_AUTOUPDATE",
            "OPENCODE_AUTO_SHARE",
            "OPENCODE_ENABLE_EXA",
            "OPENCODE_ENABLE_PARALLEL",
            "OPENCODE_PERMISSION",
        ),
        structured_output=True,
    )

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        """Report installation separately from the currently certified governed surface."""

        report = _doctor(definition)
        installed_version = _normalize_opencode_version(str(report.get("version", "")))
        certified = bool(report.get("available")) and installed_version == _OPENCODE_CERTIFIED_VERSION
        report.update(
            {
                "compatibility_profile": _OPENCODE_COMPATIBILITY_PROFILE,
                "certified_version": _OPENCODE_CERTIFIED_VERSION,
                "installed_version": installed_version,
                "governed_execution_supported": certified,
                "project_configuration_isolated": certified,
                "safe_prompt_transport": "stdin" if certified else "unverified",
                "structured_output": "json-events" if certified else "unverified",
            }
        )
        if report.get("available") and not certified:
            report["reason"] = "uncertified_opencode_version"
        return report

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        """Keep the transitional PlanStep path out of the governed OpenCode integration."""

        del definition, step, prompt, workspace, expected_outputs
        raise CoderAdapterError("legacy_plan_step_not_supported:opencode-cli")

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        """Translate one immutable Envelope to an isolated OpenCode run."""

        permissions = (
            resolve_mutable_lifecycle_permissions(envelope)
            if options.sandbox == "workspace-write"
            else resolve_non_mutable_lifecycle_permissions(envelope)
        )
        require_lifecycle_adapter_compatibility(self, permissions)

        doctor = self.doctor(definition)
        if not bool(doctor.get("governed_execution_supported")):
            reason = str(doctor.get("reason", "governed_execution_unsupported"))
            raise CoderAdapterError(f"{reason}:opencode-cli")
        if options.reasoning_effort is not None:
            raise CoderAdapterError("opencode_reasoning_effort_requires_explicit_variant_contract")
        if options.result_schema_path is None:
            raise CoderAdapterError("lifecycle_result_schema_path_missing")

        environment = _isolated_opencode_environment(
            options.environment,
            permissions=permissions,
            isolation_root=options.result_schema_path.parent / "opencode-runtime",
        )
        argv = [
            definition.command,
            "--pure",
            "run",
            "--format",
            "json",
            "--dir",
            str(workspace.resolve()),
        ]
        if options.model:
            argv.extend(["--model", options.model])

        return CoderInvocation(
            executor=definition.id,
            adapter=definition.adapter,
            argv=tuple(argv),
            stdin=prompt,
            workspace=workspace.resolve(),
            timeout_seconds=options.timeout_seconds,
            environment=environment,
            cancel_file=options.cancel_file,
            inherit_ambient_environment=False,
            effective_permissions=permissions,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run OpenCode and normalize only executor-visible text JSON output."""

        return _run_process(invocation, _normalize_opencode)


def _normalize_opencode_version(value: str) -> str:
    """Extract a conservative semver identity from OpenCode version output."""

    match = re.search(r"(?<!\\d)(\\d+\\.\\d+\\.\\d+)(?!\\d)", value)
    return match.group(1) if match else ""


def _isolated_opencode_environment(
    configured: dict[str, str],
    *,
    permissions: ResolvedLifecyclePermissions,
    isolation_root: Path,
) -> dict[str, str]:
    """Build an explicit environment that cannot inherit OpenCode policy/config sources."""

    reserved = sorted(
        key
        for key in configured
        if key in _OPENCODE_RESERVED_ENVIRONMENT or key.startswith("OPENCODE_")
    )
    if reserved:
        raise CoderAdapterError(
            "opencode_reserved_environment_not_allowed:" + ",".join(reserved)
        )

    root = isolation_root.resolve()
    home = root / "home"
    xdg_config = root / "xdg-config"
    xdg_data = root / "xdg-data"
    xdg_cache = root / "xdg-cache"
    xdg_state = root / "xdg-state"
    for directory in (home, xdg_config, xdg_data, xdg_cache, xdg_state):
        directory.mkdir(parents=True, exist_ok=True)

    # OpenCode prepares plugin-development dependencies for config directories even
    # when plugins are disabled. Seed a deterministic no-op npm shape so the
    # isolated config roots never need a package download.
    for config_dir in (xdg_config / "opencode", home / ".opencode"):
        _seed_opencode_config_directory(config_dir)

    permission = {
        "*": "deny",
        "read": "allow" if "workspace_read" in permissions.granted else "deny",
        "glob": "allow" if "workspace_read" in permissions.granted else "deny",
        "grep": "allow" if "workspace_read" in permissions.granted else "deny",
        "edit": "allow" if "workspace_write" in permissions.granted else "deny",
        "bash": "deny",
        "webfetch": "deny",
        "websearch": "deny",
        "external_directory": "deny",
        "task": "deny",
        "skill": "deny",
        "lsp": "deny",
        "question": "deny",
    }

    return {
        **configured,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(xdg_config),
        "XDG_DATA_HOME": str(xdg_data),
        "XDG_CACHE_HOME": str(xdg_cache),
        "XDG_STATE_HOME": str(xdg_state),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
        "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
        "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_AUTO_SHARE": "0",
        "OPENCODE_ENABLE_EXA": "0",
        "OPENCODE_ENABLE_PARALLEL": "0",
        "OPENCODE_PERMISSION": json.dumps(permission, sort_keys=True, separators=(",", ":")),
    }


def _seed_opencode_config_directory(directory: Path) -> None:
    """Prevent OpenCode config bootstrap from needing npm/network side effects."""

    directory.mkdir(parents=True, exist_ok=True)
    (directory / "node_modules").mkdir(exist_ok=True)
    dependency = {"@opencode-ai/plugin": _OPENCODE_CERTIFIED_VERSION}
    (directory / "package.json").write_text(
        json.dumps({"dependencies": dependency}, sort_keys=True),
        encoding="utf-8",
    )
    (directory / "package-lock.json").write_text(
        json.dumps({"packages": {"": {"dependencies": dependency}}}, sort_keys=True),
        encoding="utf-8",
    )


def _normalize_opencode(returncode: int | None, stdout: str, stderr: str) -> CoderResult:
    """Normalize OpenCode JSONL while discarding reasoning and unknown event types."""

    final_message = ""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "text":
            continue
        part = event.get("part")
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            final_message = str(part["text"])
    return CoderResult(
        status="succeeded" if returncode == 0 else "failed",
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        final_message=final_message,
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

        del definition, prompt, workspace, options
        raise CoderAdapterError("lifecycle_structured_output_not_supported:github-copilot-cli")


_ADAPTERS: dict[str, CoderAdapter] = {
    CodexCliAdapter.adapter_id: CodexCliAdapter(),
    OpenCodeCliAdapter.adapter_id: OpenCodeCliAdapter(),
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
