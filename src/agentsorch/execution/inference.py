"""Versioned contracts for governed Internal Inference.

This module defines caller-owned request/result and audit shapes only.  It does
not select an executor, invoke an adapter, persist events, or apply lifecycle
semantics.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal, cast


InferencePermission = Literal[
    "workspace_read",
    "workspace_write",
    "shell",
    "direct_web_tools",
    "external_directories",
    "plugins",
    "mcp",
    "persistent_sessions",
    "subagents",
]
InferenceTerminalStatus = Literal["succeeded", "failed", "cancelled", "timed_out"]
ValidationStatus = Literal["passed", "failed", "not_run"]
InferenceFallbackStatus = Literal["not_used", "deterministic", "failed", "skipped"]

INFERENCE_PERMISSIONS: tuple[InferencePermission, ...] = (
    "workspace_read",
    "workspace_write",
    "shell",
    "direct_web_tools",
    "external_directories",
    "plugins",
    "mcp",
    "persistent_sessions",
    "subagents",
)


def _strings(value: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list")
    return tuple(str(item) for item in value)


def _mapping(value: object, field_name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be an object")
    return {str(key): item for key, item in value.items()}


def _freeze_json(value: object, field_name: str) -> object:
    if isinstance(value, Mapping):
        return MappingProxyType(
            {
                str(key): _freeze_json(item, field_name)
                for key, item in value.items()
            }
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item, field_name) for item in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError(f"{field_name} must contain only JSON-compatible values")


def _freeze_mapping(value: object, field_name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field_name} must be an object")
    frozen = _freeze_json(value, field_name)
    return cast(Mapping[str, object], frozen)


def _thaw_json(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _thaw_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(item) for item in value]
    return value


def _thaw_mapping(value: Mapping[str, object]) -> dict[str, object]:
    return cast(dict[str, object], _thaw_json(value))


def _require_version(data: dict[str, object], contract: str) -> None:
    if "schema_version" not in data or int(str(data["schema_version"])) != 1:
        raise ValueError(f"unsupported {contract} schema_version")


@dataclass(frozen=True)
class InferencePermissionBounds:
    """Caller-declared bounds; effective permissions remain runtime-owned."""

    requested: tuple[InferencePermission, ...] = ()
    denied: tuple[InferencePermission, ...] = INFERENCE_PERMISSIONS

    def __post_init__(self) -> None:
        known = set(INFERENCE_PERMISSIONS)
        if not set(self.requested) <= known or not set(self.denied) <= known:
            raise ValueError("Inference permission bound is unknown")
        if len(self.requested) != len(set(self.requested)):
            raise ValueError("Inference requested permissions must be unique")
        if len(self.denied) != len(set(self.denied)):
            raise ValueError("Inference denied permissions must be unique")
        if set(self.requested) & set(self.denied):
            raise ValueError("Inference permission cannot be requested and denied")

    @classmethod
    def from_mapping(cls, data: object) -> InferencePermissionBounds:
        raw = _mapping(data, "InferencePermissionBounds")
        if "requested" not in raw or "denied" not in raw:
            raise ValueError("InferencePermissionBounds requires requested and denied")
        return cls(
            requested=_strings(raw["requested"], "permissions.requested"),  # type: ignore[arg-type]
            denied=_strings(raw["denied"], "permissions.denied"),  # type: ignore[arg-type]
        )

    def to_mapping(self) -> dict[str, object]:
        return {"requested": list(self.requested), "denied": list(self.denied)}


@dataclass(frozen=True)
class InferenceRequest:
    """Immutable provider-neutral input to the existing Execution runtime."""

    id: str
    purpose: str
    caller: str
    output_schema_id: str
    output_schema_version: int
    max_output_bytes: int
    timeout_seconds: int
    max_attempts: int
    input_refs: tuple[str, ...] = ()
    bounded_inputs: Mapping[str, object] = field(default_factory=dict)
    demand_ref: str = ""
    run_ref: str = ""
    stage_ref: str = ""
    context_need_ref: str = ""
    causation_ref: str = ""
    correlation_ref: str = ""
    binding_ref: str = ""
    executor_ref: str = ""
    model: str = ""
    permissions: InferencePermissionBounds = field(
        default_factory=InferencePermissionBounds
    )
    audit_metadata: Mapping[str, object] = field(default_factory=dict)
    schema_version: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "bounded_inputs",
            _freeze_mapping(self.bounded_inputs, "bounded_inputs"),
        )
        object.__setattr__(
            self,
            "audit_metadata",
            _freeze_mapping(self.audit_metadata, "audit_metadata"),
        )
        if self.schema_version != 1:
            raise ValueError("unsupported InferenceRequest schema_version")
        required = (
            self.id,
            self.purpose,
            self.caller,
            self.output_schema_id,
        )
        if any(not value.strip() for value in required):
            raise ValueError("InferenceRequest identity and purpose fields must not be empty")
        if self.output_schema_version < 1:
            raise ValueError("InferenceRequest output_schema_version must be positive")
        if self.max_output_bytes < 1 or self.timeout_seconds < 1:
            raise ValueError("InferenceRequest output and timeout bounds must be positive")
        if self.max_attempts < 1:
            raise ValueError("InferenceRequest max_attempts must be positive")
        if any(not item.strip() for item in self.input_refs):
            raise ValueError("InferenceRequest input_refs must not be empty")
        if len(self.input_refs) != len(set(self.input_refs)):
            raise ValueError("InferenceRequest input_refs must be unique")

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> InferenceRequest:
        _require_version(data, "InferenceRequest")
        return cls(
            id=str(data.get("id", "")),
            purpose=str(data.get("purpose", "")),
            caller=str(data.get("caller", "")),
            output_schema_id=str(data.get("output_schema_id", "")),
            output_schema_version=int(str(data.get("output_schema_version", 0))),
            max_output_bytes=int(str(data.get("max_output_bytes", 0))),
            timeout_seconds=int(str(data.get("timeout_seconds", 0))),
            max_attempts=int(str(data.get("max_attempts", 0))),
            input_refs=_strings(data.get("input_refs", []), "input_refs"),
            bounded_inputs=_mapping(data.get("bounded_inputs", {}), "bounded_inputs"),
            demand_ref=str(data.get("demand_ref", "")),
            run_ref=str(data.get("run_ref", "")),
            stage_ref=str(data.get("stage_ref", "")),
            context_need_ref=str(data.get("context_need_ref", "")),
            causation_ref=str(data.get("causation_ref", "")),
            correlation_ref=str(data.get("correlation_ref", "")),
            binding_ref=str(data.get("binding_ref", "")),
            executor_ref=str(data.get("executor_ref", "")),
            model=str(data.get("model", "")),
            permissions=InferencePermissionBounds.from_mapping(
                data.get("permissions", {})
            ),
            audit_metadata=_mapping(
                data.get("audit_metadata", {}), "audit_metadata"
            ),
            schema_version=int(str(data.get("schema_version", 1))),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "purpose": self.purpose,
            "caller": self.caller,
            "output_schema_id": self.output_schema_id,
            "output_schema_version": self.output_schema_version,
            "max_output_bytes": self.max_output_bytes,
            "timeout_seconds": self.timeout_seconds,
            "max_attempts": self.max_attempts,
            "input_refs": list(self.input_refs),
            "bounded_inputs": _thaw_mapping(self.bounded_inputs),
            "demand_ref": self.demand_ref,
            "run_ref": self.run_ref,
            "stage_ref": self.stage_ref,
            "context_need_ref": self.context_need_ref,
            "causation_ref": self.causation_ref,
            "correlation_ref": self.correlation_ref,
            "binding_ref": self.binding_ref,
            "executor_ref": self.executor_ref,
            "model": self.model,
            "permissions": self.permissions.to_mapping(),
            "audit_metadata": _thaw_mapping(self.audit_metadata),
        }


@dataclass(frozen=True)
class InferenceResult:
    """Normalized structured result, distinct from raw adapter output."""

    request_id: str
    execution_id: str
    status: InferenceTerminalStatus
    output_schema_id: str
    output_schema_version: int
    payload: Mapping[str, object] | None = None
    payload_ref: str = ""
    executor_ref: str = ""
    model: str = ""
    diagnostics: tuple[str, ...] = ()
    usage: Mapping[str, int] = field(default_factory=dict)
    normalization_metadata: Mapping[str, object] = field(default_factory=dict)
    provenance: Mapping[str, object] = field(default_factory=dict)
    result_digest: str = ""
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.payload is not None:
            object.__setattr__(
                self,
                "payload",
                _freeze_mapping(self.payload, "payload"),
            )
        frozen_usage = _freeze_mapping(self.usage, "usage")
        if any(type(value) is not int for value in frozen_usage.values()):
            raise ValueError("InferenceResult usage values must be integers")
        object.__setattr__(
            self,
            "usage",
            cast(Mapping[str, int], frozen_usage),
        )
        object.__setattr__(
            self,
            "normalization_metadata",
            _freeze_mapping(
                self.normalization_metadata, "normalization_metadata"
            ),
        )
        object.__setattr__(
            self,
            "provenance",
            _freeze_mapping(self.provenance, "provenance"),
        )
        if self.schema_version != 1:
            raise ValueError("unsupported InferenceResult schema_version")
        if any(
            not value.strip()
            for value in (
                self.request_id,
                self.execution_id,
                self.output_schema_id,
                self.result_digest,
            )
        ):
            raise ValueError("InferenceResult identity fields must not be empty")
        if self.status not in {"succeeded", "failed", "cancelled", "timed_out"}:
            raise ValueError("InferenceResult status is invalid")
        if self.output_schema_version < 1:
            raise ValueError("InferenceResult output_schema_version must be positive")
        if self.status == "succeeded" and self.payload is None and not self.payload_ref:
            raise ValueError("succeeded InferenceResult requires payload or payload_ref")
        if any(value < 0 for value in self.usage.values()):
            raise ValueError("InferenceResult usage values must not be negative")

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> InferenceResult:
        _require_version(data, "InferenceResult")
        raw_payload = data.get("payload")
        return cls(
            request_id=str(data.get("request_id", "")),
            execution_id=str(data.get("execution_id", "")),
            status=str(data.get("status", "")),  # type: ignore[arg-type]
            output_schema_id=str(data.get("output_schema_id", "")),
            output_schema_version=int(str(data.get("output_schema_version", 0))),
            payload=(
                _mapping(raw_payload, "payload") if raw_payload is not None else None
            ),
            payload_ref=str(data.get("payload_ref", "")),
            executor_ref=str(data.get("executor_ref", "")),
            model=str(data.get("model", "")),
            diagnostics=_strings(data.get("diagnostics", []), "diagnostics"),
            usage={
                str(key): int(str(value))
                for key, value in _mapping(data.get("usage", {}), "usage").items()
            },
            normalization_metadata=_mapping(
                data.get("normalization_metadata", {}), "normalization_metadata"
            ),
            provenance=_mapping(data.get("provenance", {}), "provenance"),
            result_digest=str(data.get("result_digest", "")),
            schema_version=int(str(data.get("schema_version", 1))),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "execution_id": self.execution_id,
            "status": self.status,
            "output_schema_id": self.output_schema_id,
            "output_schema_version": self.output_schema_version,
            "payload": (
                _thaw_mapping(self.payload) if self.payload is not None else None
            ),
            "payload_ref": self.payload_ref,
            "executor_ref": self.executor_ref,
            "model": self.model,
            "diagnostics": list(self.diagnostics),
            "usage": dict(self.usage),
            "normalization_metadata": _thaw_mapping(
                self.normalization_metadata
            ),
            "provenance": _thaw_mapping(self.provenance),
            "result_digest": self.result_digest,
        }


@dataclass(frozen=True)
class InferenceValidationOutcome:
    """Ordered validation facts; acceptance is fail-closed and caller-owned."""

    request_id: str
    execution_id: str
    result_digest: str
    parse: ValidationStatus
    schema: ValidationStatus
    policy: ValidationStatus
    provenance: ValidationStatus
    accepted: bool
    rejection_reasons: tuple[str, ...] = ()
    bounded_output: ValidationStatus = "not_run"
    declaration: ValidationStatus = "not_run"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("unsupported InferenceValidationOutcome schema_version")
        if any(
            not value.strip()
            for value in (self.request_id, self.execution_id, self.result_digest)
        ):
            raise ValueError("InferenceValidationOutcome identity fields must not be empty")
        legacy_statuses = (self.parse, self.schema, self.policy, self.provenance)
        statuses = (
            (self.bounded_output, self.declaration, *legacy_statuses)
            if self.schema_version == 2
            else legacy_statuses
        )
        if any(item not in {"passed", "failed", "not_run"} for item in statuses):
            raise ValueError("Inference validation status is invalid")
        if self.schema_version == 1 and (
            self.bounded_output != "not_run" or self.declaration != "not_run"
        ):
            raise ValueError("v1 InferenceValidationOutcome cannot express P4 checks")
        if len(self.rejection_reasons) != len(set(self.rejection_reasons)) or any(
            not reason.strip() for reason in self.rejection_reasons
        ):
            raise ValueError("Inference validation rejection reasons must be unique and non-empty")
        all_passed = all(item == "passed" for item in statuses)
        if self.accepted != all_passed:
            raise ValueError("Inference accepted requires every validation to pass")
        if self.schema_version == 2 and self.accepted == bool(self.rejection_reasons):
            raise ValueError("v2 Inference validation rejection reasons must match acceptance")

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> InferenceValidationOutcome:
        version = int(str(data.get("schema_version", 0)))
        if version not in {1, 2}:
            raise ValueError("unsupported InferenceValidationOutcome schema_version")
        return cls(
            request_id=str(data.get("request_id", "")),
            execution_id=str(data.get("execution_id", "")),
            result_digest=str(data.get("result_digest", "")),
            parse=str(data.get("parse", "")),  # type: ignore[arg-type]
            schema=str(data.get("schema", "")),  # type: ignore[arg-type]
            policy=str(data.get("policy", "")),  # type: ignore[arg-type]
            provenance=str(data.get("provenance", "")),  # type: ignore[arg-type]
            accepted=bool(data.get("accepted", False)),
            rejection_reasons=_strings(
                data.get("rejection_reasons", []), "rejection_reasons"
            ),
            bounded_output=str(data.get("bounded_output", "not_run")),  # type: ignore[arg-type]
            declaration=str(data.get("declaration", "not_run")),  # type: ignore[arg-type]
            schema_version=version,
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "execution_id": self.execution_id,
            "result_digest": self.result_digest,
            "parse": self.parse,
            "schema": self.schema,
            "policy": self.policy,
            "provenance": self.provenance,
            "accepted": self.accepted,
            "rejection_reasons": list(self.rejection_reasons),
        }
        if self.schema_version == 2:
            mapping.update(
                {
                    "bounded_output": self.bounded_output,
                    "declaration": self.declaration,
                }
            )
        return mapping


@dataclass(frozen=True)
class InferenceAuditFacts:
    """Persistence payload shape; no event stream or persistence implementation."""

    request_id: str
    execution_id: str
    receipt_ref: str
    request_digest: str
    effective_config_digest: str
    result_digest: str
    validation: InferenceValidationOutcome
    accepted_proposal_ref: str
    attempt: int
    fallback: InferenceFallbackStatus
    binding_ref: str = ""
    executor_ref: str = ""
    model: str = ""
    causation_ref: str = ""
    correlation_ref: str = ""
    execution_digest: str = ""
    acceptance_policy_ref: str = ""
    acceptance_policy_version: int = 0
    acceptance_policy_fingerprint: str = ""
    fallback_plan_ref: str = ""
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("unsupported InferenceAuditFacts schema_version")
        required = (
            self.request_id,
            self.execution_id,
            self.receipt_ref,
            self.request_digest,
            self.effective_config_digest,
            self.result_digest,
        )
        if any(not value.strip() for value in required):
            raise ValueError("InferenceAuditFacts identity and digest fields must not be empty")
        if self.schema_version == 1 and (
            any(
                (
                    self.binding_ref,
                    self.executor_ref,
                    self.model,
                    self.causation_ref,
                    self.correlation_ref,
                    self.execution_digest,
                    self.acceptance_policy_ref,
                    self.acceptance_policy_fingerprint,
                    self.fallback_plan_ref,
                )
            )
            or self.acceptance_policy_version != 0
        ):
            raise ValueError("v1 InferenceAuditFacts cannot express P4 safe refs")
        if self.schema_version == 2 and any(
            not value.strip()
            for value in (
                self.binding_ref,
                self.executor_ref,
                self.model,
                self.causation_ref,
                self.correlation_ref,
                self.execution_digest,
                self.acceptance_policy_ref,
                self.acceptance_policy_fingerprint,
            )
        ):
            raise ValueError("v2 InferenceAuditFacts requires safe selection and correlation refs")
        if self.schema_version == 2 and self.acceptance_policy_version < 1:
            raise ValueError("v2 InferenceAuditFacts requires acceptance policy version")
        if self.schema_version == 2 and self.validation.schema_version != 2:
            raise ValueError("v2 InferenceAuditFacts requires v2 validation")
        if self.attempt < 1:
            raise ValueError("InferenceAuditFacts attempt must be positive")
        if self.fallback not in {"not_used", "deterministic", "failed", "skipped"}:
            raise ValueError("InferenceAuditFacts fallback status is invalid")
        if self.validation.accepted and self.fallback == "deterministic":
            raise ValueError("accepted inference cannot use deterministic fallback")
        if self.fallback == "deterministic" and not self.fallback_plan_ref.strip():
            raise ValueError("deterministic fallback requires fallback plan ref")
        if self.fallback != "deterministic" and self.fallback_plan_ref:
            raise ValueError("non-deterministic fallback cannot claim fallback plan ref")
        if (
            self.validation.request_id != self.request_id
            or self.validation.execution_id != self.execution_id
            or self.validation.result_digest != self.result_digest
        ):
            raise ValueError("InferenceAuditFacts validation correlation is invalid")
        if self.validation.accepted != bool(self.accepted_proposal_ref):
            raise ValueError("InferenceAuditFacts accepted proposal correlation is invalid")

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> InferenceAuditFacts:
        version = int(str(data.get("schema_version", 0)))
        if version not in {1, 2}:
            raise ValueError("unsupported InferenceAuditFacts schema_version")
        validation = _mapping(data.get("validation", {}), "validation")
        return cls(
            request_id=str(data.get("request_id", "")),
            execution_id=str(data.get("execution_id", "")),
            receipt_ref=str(data.get("receipt_ref", "")),
            request_digest=str(data.get("request_digest", "")),
            effective_config_digest=str(data.get("effective_config_digest", "")),
            result_digest=str(data.get("result_digest", "")),
            validation=InferenceValidationOutcome.from_mapping(validation),
            accepted_proposal_ref=str(data.get("accepted_proposal_ref", "")),
            attempt=int(str(data.get("attempt", 0))),
            fallback=str(data.get("fallback", "")),  # type: ignore[arg-type]
            binding_ref=str(data.get("binding_ref", "")),
            executor_ref=str(data.get("executor_ref", "")),
            model=str(data.get("model", "")),
            causation_ref=str(data.get("causation_ref", "")),
            correlation_ref=str(data.get("correlation_ref", "")),
            execution_digest=str(data.get("execution_digest", "")),
            acceptance_policy_ref=str(data.get("acceptance_policy_ref", "")),
            acceptance_policy_version=int(
                str(data.get("acceptance_policy_version", 0))
            ),
            acceptance_policy_fingerprint=str(
                data.get("acceptance_policy_fingerprint", "")
            ),
            fallback_plan_ref=str(data.get("fallback_plan_ref", "")),
            schema_version=version,
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "execution_id": self.execution_id,
            "receipt_ref": self.receipt_ref,
            "request_digest": self.request_digest,
            "effective_config_digest": self.effective_config_digest,
            "result_digest": self.result_digest,
            "validation": self.validation.to_mapping(),
            "accepted_proposal_ref": self.accepted_proposal_ref,
            "attempt": self.attempt,
            "fallback": self.fallback,
        }
        if self.schema_version == 2:
            mapping.update(
                {
                    "binding_ref": self.binding_ref,
                    "executor_ref": self.executor_ref,
                    "model": self.model,
                    "causation_ref": self.causation_ref,
                    "correlation_ref": self.correlation_ref,
                    "execution_digest": self.execution_digest,
                    "acceptance_policy_ref": self.acceptance_policy_ref,
                    "acceptance_policy_version": self.acceptance_policy_version,
                    "acceptance_policy_fingerprint": (
                        self.acceptance_policy_fingerprint
                    ),
                    "fallback_plan_ref": self.fallback_plan_ref,
                }
            )
        return mapping
