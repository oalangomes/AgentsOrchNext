"""Provider-neutral process execution for immutable lifecycle envelopes."""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from agentsorch.contracts import ExecutionResult
from agentsorch.execution.adapters import (
    CoderInvocation,
    CoderResult,
    LifecycleProcessAdapter,
    LifecycleProcessOptions,
    LifecycleAdapterCompatibility,
    ResolvedLifecyclePermissions,
    require_lifecycle_adapter_compatibility,
    resolve_mutable_lifecycle_permissions,
    resolve_non_mutable_lifecycle_permissions,
)
from agentsorch.lifecycle.definitions import ExecutionContextEnvelope
from agentsorch.models import CoderDefinition


_MAX_DIAGNOSTIC_CHARS = 4_000
_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)(token[=:]\s*)[^\s]+"),
)
_LIFECYCLE_RESULT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "summary", "outputs"],
    "properties": {
        "status": {"const": "succeeded"},
        "summary": {"type": "string", "maxLength": 8_000},
        "outputs": {"type": "object"},
        "evidence": {"type": "array", "items": {"type": "object"}},
        "decisions": {"type": "array", "items": {"type": "object"}},
        "replan_requested": {"type": ["object", "null"]},
        "usage": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 0},
        },
    },
}
_RESULT_KEYS = frozenset(
    {"status", "summary", "outputs", "evidence", "decisions", "replan_requested", "usage"}
)


@dataclass(frozen=True)
class ProcessBackedLifecycleExecutor:
    """Run one non-mutable Envelope through a configured mechanical adapter.

    This class only creates a prompt projection, starts a bounded process, and
    normalizes operational output.  The configured lifecycle runtime remains
    responsible for proposal validation, gates, outcomes, transitions, and all
    governed-state mutations.
    """

    definition: CoderDefinition
    adapter: LifecycleProcessAdapter
    workspace: Path
    options: LifecycleProcessOptions

    def __post_init__(self) -> None:
        """Freeze the explicit workspace and reject adapter/configuration mismatch."""

        if self.definition.adapter != self.adapter.adapter_id:
            raise ValueError("lifecycle adapter does not match configured coder definition")
        if not self.workspace.is_absolute():
            raise ValueError("lifecycle process workspace must be absolute")
        object.__setattr__(self, "workspace", self.workspace.resolve())

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        """Return one normalized process result without mutating lifecycle state."""

        if self.options.sandbox != "read-only":
            return _failure_result(
                summary="Lifecycle process options cannot enforce a read-only workspace.",
                reason="governed_execution_unsupported",
                adapter_id=self.adapter.adapter_id,
                executor_id=self.definition.id,
                diagnostic="non_mutable_lifecycle_requires_read_only_sandbox",
            )
        return self._execute(envelope, workspace=self.workspace, mutable=False)

    def execute_in_workspace(
        self,
        envelope: ExecutionContextEnvelope,
        workspace: Path,
    ) -> ExecutionResult:
        """Execute a mutable Envelope only in the runtime-provided staging workspace."""

        if self.options.sandbox != "workspace-write":
            return _failure_result(
                summary="Lifecycle process options cannot enforce staging workspace writes.",
                reason="governed_execution_unsupported",
                adapter_id=self.adapter.adapter_id,
                executor_id=self.definition.id,
                diagnostic="mutable_lifecycle_requires_workspace_write_sandbox",
            )
        if not workspace.is_absolute():
            return _failure_result(
                summary="Lifecycle staging workspace is invalid.",
                reason="governed_execution_unsupported",
                adapter_id=self.adapter.adapter_id,
                executor_id=self.definition.id,
                diagnostic="mutable_lifecycle_workspace_not_absolute",
            )
        return self._execute(envelope, workspace=workspace.resolve(), mutable=True)

    def _execute(
        self,
        envelope: ExecutionContextEnvelope,
        *,
        workspace: Path,
        mutable: bool,
    ) -> ExecutionResult:
        """Run the shared provider-neutral process boundary for one workspace mode."""

        prompt = _lifecycle_prompt(envelope, mutable=mutable)
        try:
            permissions = (
                resolve_mutable_lifecycle_permissions(envelope)
                if mutable
                else resolve_non_mutable_lifecycle_permissions(envelope)
            )
            require_lifecycle_adapter_compatibility(self.adapter, permissions)
        except Exception as exc:  # noqa: BLE001 - unsupported adapters fail as audit-safe results
            return _failure_result(
                summary="Lifecycle process adapter cannot enforce governed execution.",
                reason="governed_execution_unsupported",
                adapter_id=self.adapter.adapter_id,
                executor_id=self.definition.id,
                diagnostic=str(exc),
            )
        with tempfile.TemporaryDirectory(prefix="agentsorch-lifecycle-result-") as directory:
            schema_path = Path(directory) / "result.schema.json"
            schema_path.write_text(
                json.dumps(_LIFECYCLE_RESULT_SCHEMA, sort_keys=True), encoding="utf-8"
            )
            options = replace(self.options, result_schema_path=schema_path.resolve())
            try:
                invocation = self.adapter.build_lifecycle_invocation(
                    self.definition,
                    envelope,
                    prompt=prompt,
                    workspace=workspace,
                    options=options,
                )
                _validate_invocation(
                    invocation,
                    definition=self.definition,
                    workspace=workspace,
                    prompt=prompt,
                    options=options,
                    permissions=permissions,
                    adapter=self.adapter,
                )
                raw_result = self.adapter.run(invocation)
            except Exception as exc:  # noqa: BLE001 - adapter errors become audit-safe results
                return _failure_result(
                    summary="Lifecycle process adapter failed.",
                    reason="adapter_failure",
                    adapter_id=self.adapter.adapter_id,
                    executor_id=self.definition.id,
                    diagnostic=str(exc),
                )
        return _normalize_result(
            raw_result,
            adapter_id=self.adapter.adapter_id,
            executor_id=self.definition.id,
        )


def _lifecycle_prompt(
    envelope: ExecutionContextEnvelope,
    *,
    mutable: bool = False,
) -> str:
    """Project only the immutable governed contract into a process prompt."""

    boundary = (
        (
            "You are executing one governed mutable lifecycle stage in an isolated staging workspace.",
            "Edit only paths authorized by write_scope inside the current workspace. The runtime ",
            "will observe and verify actual filesystem changes; your changed-file claims are not ",
            "authoritative.",
        )
        if mutable
        else (
            "You are executing one governed, non-mutable lifecycle stage.",
            "Do not edit files.",
        )
    )
    return "\n".join(
        (
            *boundary,
            "Use only the capability grants and effective permissions in this envelope.",
            "Do not invoke ungranted tools or claim approval, gates, outcomes,",
            "transitions, or state changes. Return only the required structured result.",
            "Required result JSON Schema:",
            json.dumps(_LIFECYCLE_RESULT_SCHEMA, sort_keys=True, separators=(",", ":")),
            "ExecutionContextEnvelope:",
            json.dumps(envelope.to_mapping(), sort_keys=True, separators=(",", ":")),
        )
    )


def _validate_invocation(
    invocation: CoderInvocation,
    *,
    definition: CoderDefinition,
    workspace: Path,
    prompt: str,
    options: LifecycleProcessOptions,
    permissions: ResolvedLifecyclePermissions,
    adapter: LifecycleProcessAdapter,
) -> None:
    """Reject an adapter invocation that expands the resolved process contract."""

    if not invocation.argv or invocation.argv[0] != definition.command:
        raise ValueError("lifecycle invocation command does not match configured definition")
    if invocation.workspace.resolve() != workspace:
        raise ValueError("lifecycle invocation workspace escaped governed workspace")
    if invocation.stdin != prompt:
        raise ValueError("lifecycle invocation prompt transport was altered")
    if invocation.timeout_seconds != options.timeout_seconds:
        raise ValueError("lifecycle invocation timeout differs from resolved options")
    if invocation.inherit_ambient_environment:
        raise ValueError("lifecycle invocation environment is not explicitly isolated")
    configured_environment = options.environment
    if any(
        key not in invocation.environment or invocation.environment[key] != value
        for key, value in configured_environment.items()
    ):
        raise ValueError("lifecycle invocation changed configured environment")
    compatibility = getattr(adapter, "lifecycle_compatibility", None)
    allowed_extra_environment = (
        set(compatibility.adapter_owned_environment_keys)
        if isinstance(compatibility, LifecycleAdapterCompatibility)
        else set()
    )
    extra_environment = set(invocation.environment) - set(configured_environment)
    if not extra_environment <= allowed_extra_environment:
        raise ValueError("lifecycle invocation added undeclared environment")
    if invocation.cancel_file != options.cancel_file:
        raise ValueError("lifecycle invocation cancellation path differs from resolved options")
    if invocation.effective_permissions != permissions:
        raise ValueError("lifecycle invocation permissions differ from Envelope policy")


def _normalize_result(
    raw: CoderResult,
    *,
    adapter_id: str,
    executor_id: str,
) -> ExecutionResult:
    """Normalize process terminal facts and accept only strict structured success."""

    process = _process_facts(raw, adapter_id=adapter_id, executor_id=executor_id)
    if raw.status != "succeeded" or raw.returncode != 0 or raw.timed_out:
        reason = "timeout" if raw.timed_out else "process_unsuccessful"
        return _failure_result(
            summary=raw.final_message or "Lifecycle process did not succeed.",
            reason=reason,
            adapter_id=adapter_id,
            executor_id=executor_id,
            diagnostic=raw.stderr,
            process=process,
            usage=raw.usage,
        )
    try:
        payload = json.loads(raw.final_message)
    except json.JSONDecodeError:
        payload = None
    if not _valid_structured_result(payload):
        return _failure_result(
            summary="Lifecycle process returned malformed structured output.",
            reason="malformed_structured_output",
            adapter_id=adapter_id,
            executor_id=executor_id,
            diagnostic=raw.stderr,
            process=process,
            usage=raw.usage,
        )
    assert isinstance(payload, dict)
    payload_usage = payload.get("usage", {})
    assert isinstance(payload_usage, dict)
    outputs = dict(payload["outputs"])
    outputs["process"] = process
    try:
        return ExecutionResult(
            status="succeeded",
            summary=str(payload["summary"]),
            outputs=outputs,
            evidence=tuple(dict(item) for item in payload.get("evidence", [])),
            decisions=tuple(dict(item) for item in payload.get("decisions", [])),
            replan_requested=(
                dict(payload["replan_requested"])
                if payload.get("replan_requested") is not None
                else None
            ),
            usage={
                str(key): int(value)
                for key, value in {**raw.usage, **payload_usage}.items()
            },
        )
    except (TypeError, ValueError) as exc:
        return _failure_result(
            summary="Lifecycle process returned malformed structured output.",
            reason="malformed_structured_output",
            adapter_id=adapter_id,
            executor_id=executor_id,
            diagnostic=str(exc),
            process=process,
            usage=raw.usage,
        )


def _valid_structured_result(value: object) -> bool:
    """Check the small result contract without accepting unknown top-level authority."""

    if not isinstance(value, dict) or set(value) - _RESULT_KEYS:
        return False
    if value.get("status") != "succeeded" or not isinstance(value.get("summary"), str):
        return False
    if len(value["summary"]) > 8_000 or not isinstance(value.get("outputs"), dict):
        return False
    for field_name in ("evidence", "decisions"):
        field = value.get(field_name, [])
        if not isinstance(field, list) or not all(isinstance(item, dict) for item in field):
            return False
    replan = value.get("replan_requested")
    if replan is not None and not isinstance(replan, dict):
        return False
    usage = value.get("usage", {})
    return isinstance(usage, dict) and all(
        isinstance(key, str) and isinstance(item, int) and item >= 0
        for key, item in usage.items()
    )


def _process_facts(
    raw: CoderResult,
    *,
    adapter_id: str,
    executor_id: str,
) -> dict[str, object]:
    """Return bounded, safe operational facts that cannot govern lifecycle state."""

    return {
        "terminal_status": raw.status,
        "exit_code": raw.returncode,
        "timed_out": raw.timed_out,
        "adapter_ref": adapter_id,
        "executor_ref": executor_id,
        "stderr": _bounded_diagnostic(raw.stderr),
    }


def _failure_result(
    *,
    summary: str,
    reason: str,
    adapter_id: str,
    executor_id: str,
    diagnostic: str,
    process: Mapping[str, object] | None = None,
    usage: Mapping[str, int] | None = None,
) -> ExecutionResult:
    """Produce an auditable failure that contains no lifecycle proposal."""

    facts = dict(process or {})
    facts.setdefault("adapter_ref", adapter_id)
    facts.setdefault("executor_ref", executor_id)
    facts["failure_reason"] = reason
    facts["diagnostic"] = _bounded_diagnostic(diagnostic)
    return ExecutionResult(
        status="failed",
        summary=_bounded_diagnostic(summary),
        outputs={"process": facts},
        usage=dict(usage or {}),
    )


def _bounded_diagnostic(value: str) -> str:
    """Bound and redact diagnostics before they become ExecutionResult metadata."""

    redacted = value
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]", redacted)
    return redacted[:_MAX_DIAGNOSTIC_CHARS]
