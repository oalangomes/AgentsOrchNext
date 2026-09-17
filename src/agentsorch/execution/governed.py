"""Shared governed Execution boundary for lifecycle and Internal Inference."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, cast

from jsonschema import Draft202012Validator

from agentsorch.contracts import ExecutionResult, content_checksum, stable_id
from agentsorch.execution.adapters import CoderResult, MechanicalInvocation
from agentsorch.execution.inference import (
    INFERENCE_PERMISSIONS,
    InferenceAuditFacts,
    InferenceFallbackStatus,
    InferencePermission,
    InferenceRequest,
    InferenceResult,
    InferenceTerminalStatus,
    InferenceValidationOutcome,
    ValidationStatus,
)
from agentsorch.lifecycle.definitions import (
    CapabilityBinding,
    ExecutionContextEnvelope,
)
from agentsorch.models import CoderDefinition


INTERNAL_INFERENCE_CAPABILITY = "internal_inference"


class GovernedExecutionError(ValueError):
    """Fail-closed selection, compatibility, or invocation error."""


class ExecutionSelectionPolicy(Protocol):
    """Structural view of the existing organization-owned selection policy."""

    id: str
    selection: str
    eligible_binding_refs: tuple[str, ...]
    required_capabilities: tuple[str, ...]


class LifecycleExecutionTarget(Protocol):
    """Existing lifecycle executor boundary, kept separate from inference."""

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult: ...


class InferenceAuditStore(Protocol):
    """Demand-owned execution/audit persistence used as the commit boundary."""

    def write_inference_execution_audit(
        self,
        *,
        run_id: str,
        execution_id: str,
        request_facts: Mapping[str, object],
        execution_facts: Mapping[str, object],
        result: Mapping[str, object],
        validation: Mapping[str, object],
        inference_audit: Mapping[str, object],
        accepted_proposal_ref: str,
        accepted_proposal: Mapping[str, object] | None,
        fallback_plan_ref: str,
        fallback_plan_digest: str,
        fallback_plan: Mapping[str, object] | None,
    ) -> None: ...

    def read_inference_execution_audit(
        self,
        *,
        run_id: str,
        execution_id: str,
    ) -> dict[str, object]: ...

@dataclass(frozen=True)
class InferenceAcceptancePolicy:
    """Caller-owned schema and semantic policy; never executor authority."""

    id: str
    policy_version: int
    policy_fingerprint: str
    output_schema_id: str
    output_schema_version: int
    json_schema: Mapping[str, object]
    policy_validator: Callable[[Mapping[str, object]], tuple[str, ...]]

    def __post_init__(self) -> None:
        if any(
            not value.strip()
            for value in (
                self.id,
                self.policy_fingerprint,
                self.output_schema_id,
            )
        ):
            raise ValueError("Inference acceptance policy identity is required")
        if self.policy_version < 1:
            raise ValueError("Inference acceptance policy version must be positive")
        if self.output_schema_version < 1:
            raise ValueError("Inference acceptance schema version must be positive")
        schema = json.loads(json.dumps(dict(self.json_schema)))
        if not isinstance(schema, dict):
            raise ValueError("Inference acceptance JSON schema must be an object")
        Draft202012Validator.check_schema(schema)
        object.__setattr__(self, "json_schema", MappingProxyType(schema))


@dataclass(frozen=True)
class GovernedInferenceOutcome:
    """Persisted validation boundary; only its proposal is downstream-eligible."""

    result: InferenceResult
    validation: InferenceValidationOutcome
    audit: InferenceAuditFacts
    accepted_proposal: Mapping[str, object] | None
    persisted: bool = True

    def __post_init__(self) -> None:
        if self.validation.accepted != (self.accepted_proposal is not None):
            raise ValueError("Inference outcome proposal must match validation acceptance")
        if not self.persisted:
            raise ValueError("GovernedInferenceOutcome cannot represent transient acceptance")
        if self.accepted_proposal is not None:
            mapped_payload = self.result.to_mapping()["payload"]
            if (
                self.result.payload is None
                or not isinstance(mapped_payload, dict)
                or content_checksum(mapped_payload)
                != content_checksum(self.accepted_proposal)
            ):
                raise ValueError("Accepted proposal must match immutable InferenceResult payload")
            object.__setattr__(self, "accepted_proposal", self.result.payload)

    def to_mapping(self) -> dict[str, object]:
        mapped_result = self.result.to_mapping()
        return {
            "result": mapped_result,
            "validation": self.validation.to_mapping(),
            "audit": self.audit.to_mapping(),
            "accepted_proposal": (
                mapped_result["payload"] if self.accepted_proposal is not None else None
            ),
            "persisted": self.persisted,
        }


@dataclass(frozen=True)
class ConditionalInferenceFallback:
    """Caller-owned durable fallback facts selected by normalized failure cause."""

    cause: str
    plan_ref: str
    plan_digest: str
    plan: Mapping[str, object]

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (self.cause, self.plan_ref, self.plan_digest)):
            raise ValueError("conditional inference fallback facts are incomplete")
        if content_checksum(self.plan) != self.plan_digest:
            raise ValueError("conditional inference fallback plan digest mismatch")


@dataclass(frozen=True)
class _ExecutedInferenceFacts:
    """Runtime-owned proof for one allocated and normalized Execution result."""

    request_digest: str
    execution_digest: str
    result_digest: str
    runtime_config_digest: str


@dataclass(frozen=True)
class InferenceExecutionPolicy:
    """Runtime-owned Internal Inference compatibility and permission policy."""

    id: str
    executor_ref: str
    model: str
    compatibility_profile: str
    allowed_permissions: tuple[InferencePermission, ...] = ()
    allow_model_provider_transport: bool = False
    allowed_environment_variables: tuple[str, ...] = ()
    allowed_workspace_scopes: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        if any(
            not value.strip()
            for value in (
                self.id,
                self.executor_ref,
                self.model,
                self.compatibility_profile,
            )
        ):
            raise ValueError("Inference execution policy identity must not be empty")
        if len(self.allowed_permissions) != len(set(self.allowed_permissions)):
            raise ValueError("Inference execution policy permissions must be unique")
        if not set(self.allowed_permissions) <= set(INFERENCE_PERMISSIONS):
            raise ValueError("Inference execution policy permission is unknown")
        if len(self.allowed_environment_variables) != len(
            set(self.allowed_environment_variables)
        ):
            raise ValueError(
                "Inference execution policy environment variables must be unique"
            )
        if any(not name.strip() for name in self.allowed_environment_variables):
            raise ValueError(
                "Inference execution policy environment variable must not be empty"
            )
        resolved_scopes = tuple(scope.resolve() for scope in self.allowed_workspace_scopes)
        if len(resolved_scopes) != len(set(resolved_scopes)):
            raise ValueError(
                "Inference execution policy workspace scopes must be unique"
            )
        if any(not scope.is_absolute() for scope in self.allowed_workspace_scopes):
            raise ValueError(
                "Inference execution policy workspace scopes must be absolute"
            )
        object.__setattr__(self, "allowed_workspace_scopes", resolved_scopes)


@dataclass(frozen=True)
class ResolvedInferencePermissions:
    """Effective permissions resolved by runtime policy, never by the request."""

    policy_ref: str
    granted: tuple[InferencePermission, ...]
    denied: tuple[InferencePermission, ...]
    model_provider_transport: bool

    def __post_init__(self) -> None:
        known = set(INFERENCE_PERMISSIONS)
        granted = set(self.granted)
        denied = set(self.denied)
        if not self.policy_ref.strip():
            raise ValueError("Resolved inference permission policy_ref is required")
        if len(self.granted) != len(granted) or len(self.denied) != len(denied):
            raise ValueError("Resolved inference permissions must be unique")
        if not granted <= known or not denied <= known:
            raise ValueError("Resolved inference permission is unknown")
        if granted & denied or granted | denied != known:
            raise ValueError("Resolved inference permissions must partition all permissions")


@dataclass(frozen=True)
class InferenceAdapterCompatibility:
    """Explicit adapter proof for one restricted inference profile."""

    profile: str
    supported_permission_grants: tuple[InferencePermission, ...] = ()
    enforced_permission_denials: tuple[InferencePermission, ...] = ()
    requires_model_provider_transport: bool = False
    structured_output: bool = True

    def __post_init__(self) -> None:
        if not self.profile.strip():
            raise ValueError("Inference adapter compatibility profile is required")
        for field_name, values in (
            ("supported grants", self.supported_permission_grants),
            ("enforced denials", self.enforced_permission_denials),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"Inference adapter {field_name} must be unique")
            if not set(values) <= set(INFERENCE_PERMISSIONS):
                raise ValueError(f"Inference adapter {field_name} contain unknown values")


@dataclass(frozen=True)
class InferenceInvocation:
    """Least-privilege invocation that implements the mechanical process seam."""

    execution_id: str
    executor: str
    adapter: str
    model: str
    argv: tuple[str, ...]
    stdin: str
    workspace: Path
    timeout_seconds: int
    effective_permissions: ResolvedInferencePermissions
    environment: dict[str, str] = field(default_factory=dict)
    cancel_file: Path | None = None
    inherit_ambient_environment: bool = False

    def __post_init__(self) -> None:
        required = (self.execution_id, self.executor, self.adapter, self.model)
        if any(not value.strip() for value in required):
            raise ValueError("Inference invocation identity fields must not be empty")
        if not self.argv or not self.argv[0].strip():
            raise ValueError("Inference invocation requires an executable")
        if self.timeout_seconds < 1:
            raise ValueError("Inference invocation timeout must be positive")
        object.__setattr__(self, "workspace", self.workspace.resolve())
        object.__setattr__(self, "environment", dict(self.environment))
        if self.cancel_file is not None:
            object.__setattr__(self, "cancel_file", self.cancel_file.resolve())


class InferenceCompatibleAdapter(Protocol):
    """Adapter capability layered on the existing mechanical invocation seam."""

    adapter_id: str
    inference_compatibility: InferenceAdapterCompatibility

    def build_inference_invocation(
        self,
        *,
        execution_id: str,
        executor_id: str,
        command: str,
        model: str,
        prompt: str,
        workspace: Path,
        timeout_seconds: int,
        permissions: ResolvedInferencePermissions,
        environment: dict[str, str],
        cancel_file: Path | None,
    ) -> InferenceInvocation: ...

    def run(self, invocation: InferenceInvocation) -> CoderResult: ...


class GovernedExecutionRuntime:
    """One Execution boundary shared by lifecycle and Internal Inference callers."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self._issued_inference_facts: dict[str, _ExecutedInferenceFacts] = {}

    def allocate(
        self,
        *,
        scope: dict[str, object],
        binding: CapabilityBinding,
    ) -> dict[str, object]:
        return allocate_execution(scope=scope, binding=binding)

    def execute_lifecycle(
        self,
        *,
        execution: dict[str, object],
        envelope: ExecutionContextEnvelope,
        executor: LifecycleExecutionTarget,
    ) -> ExecutionResult:
        if str(execution.get("id", "")) != envelope.execution_id:
            raise GovernedExecutionError("lifecycle_execution_identity_mismatch")
        return executor.execute(envelope)

    def execute_inference(
        self,
        *,
        request: InferenceRequest,
        selection_policy: ExecutionSelectionPolicy,
        binding: CapabilityBinding,
        binding_available: bool,
        executor: CoderDefinition,
        adapter: object,
        inference_policy: InferenceExecutionPolicy,
        workspace_scope: Path | None = None,
        cancel_file: Path | None = None,
    ) -> InferenceResult:
        adapter_id = _resolve_selection(
            request=request,
            selection_policy=selection_policy,
            binding=binding,
            binding_available=binding_available,
            executor=executor,
            adapter=adapter,
            inference_policy=inference_policy,
        )
        permissions = _resolve_permissions(request, inference_policy)
        compatible = _require_compatible_adapter(
            adapter,
            adapter_id=adapter_id,
            policy=inference_policy,
            permissions=permissions,
        )
        environment = _resolve_inference_environment(executor, inference_policy)
        resolved_cancel_file = _resolve_inference_cancel_file(
            cancel_file,
            runtime_workspace=self.workspace,
        )
        execution = self.allocate(
            scope=_inference_execution_scope(
                request=request,
                executor=executor,
                adapter_id=adapter_id,
                inference_policy=inference_policy,
                permissions=permissions,
                workspace_scope=workspace_scope,
                environment=environment,
                cancellation_configured=resolved_cancel_file is not None,
            ),
            binding=binding,
        )
        prompt = _inference_prompt(request)
        with _inference_workspace(
            runtime_workspace=self.workspace,
            permissions=permissions,
            workspace_scope=workspace_scope,
            allowed_workspace_scopes=inference_policy.allowed_workspace_scopes,
        ) as invocation_workspace:
            invocation = compatible.build_inference_invocation(
                execution_id=str(execution["id"]),
                executor_id=executor.id,
                command=executor.command,
                model=request.model,
                prompt=prompt,
                workspace=invocation_workspace,
                timeout_seconds=request.timeout_seconds,
                permissions=permissions,
                environment=environment,
                cancel_file=resolved_cancel_file,
            )
            _validate_inference_invocation(
                invocation,
                execution_id=str(execution["id"]),
                executor=executor,
                adapter_id=adapter_id,
                request=request,
                prompt=prompt,
                workspace=invocation_workspace,
                permissions=permissions,
                environment=environment,
                cancel_file=resolved_cancel_file,
            )
            raw_result = compatible.run(invocation)
            result = _normalize_inference_result(
                request=request,
                execution_id=str(execution["id"]),
                binding=binding,
                executor=executor,
                adapter_id=adapter_id,
                compatibility=compatible.inference_compatibility,
                raw_result=raw_result,
            )
        self._issued_inference_facts[result.execution_id] = _ExecutedInferenceFacts(
            request_digest=content_checksum(request.to_mapping()),
            execution_digest=content_checksum(execution),
            result_digest=result.result_digest,
            runtime_config_digest=_runtime_inference_config_digest(
                selection_policy=selection_policy,
                binding=binding,
                executor=executor,
                adapter_id=adapter_id,
                inference_policy=inference_policy,
                compatibility=compatible.inference_compatibility,
                permissions=permissions,
            ),
        )
        return result

    def execute_inference_and_persist(
        self,
        *,
        request: InferenceRequest,
        selection_policy: ExecutionSelectionPolicy,
        binding: CapabilityBinding,
        binding_available: bool,
        executor: CoderDefinition,
        adapter: object,
        inference_policy: InferenceExecutionPolicy,
        acceptance_policy: InferenceAcceptancePolicy,
        audit_store: InferenceAuditStore,
        fallback: InferenceFallbackStatus = "not_used",
        fallback_plan_ref: str = "",
        fallback_plan_digest: str = "",
        fallback_plan: Mapping[str, object] | None = None,
        workspace_scope: Path | None = None,
        cancel_file: Path | None = None,
    ) -> GovernedInferenceOutcome:
        """Execute, validate and durably commit before exposing a proposal."""

        result = self.execute_inference(
            request=request,
            selection_policy=selection_policy,
            binding=binding,
            binding_available=binding_available,
            executor=executor,
            adapter=adapter,
            inference_policy=inference_policy,
            workspace_scope=workspace_scope,
            cancel_file=cancel_file,
        )
        compatibility = getattr(adapter, "inference_compatibility", None)
        if not isinstance(compatibility, InferenceAdapterCompatibility):
            raise GovernedExecutionError("inference_compatibility_missing_after_execution")
        return self.persist_inference_result(
            request=request,
            result=result,
            selection_policy=selection_policy,
            binding=binding,
            executor=executor,
            adapter_id=str(getattr(adapter, "adapter_id", "")),
            inference_policy=inference_policy,
            compatibility=compatibility,
            acceptance_policy=acceptance_policy,
            audit_store=audit_store,
            fallback=fallback,
            fallback_plan_ref=fallback_plan_ref,
            fallback_plan_digest=fallback_plan_digest,
            fallback_plan=fallback_plan,
        )

    def persist_inference_result(
        self,
        *,
        request: InferenceRequest,
        result: InferenceResult,
        selection_policy: ExecutionSelectionPolicy,
        binding: CapabilityBinding,
        executor: CoderDefinition,
        adapter_id: str,
        inference_policy: InferenceExecutionPolicy,
        compatibility: InferenceAdapterCompatibility,
        acceptance_policy: InferenceAcceptancePolicy,
        audit_store: InferenceAuditStore,
        fallback: InferenceFallbackStatus = "not_used",
        fallback_plan_ref: str = "",
        fallback_plan_digest: str = "",
        fallback_plan: Mapping[str, object] | None = None,
        conditional_fallbacks: tuple[ConditionalInferenceFallback, ...] = (),
    ) -> GovernedInferenceOutcome:
        """Validate one normalized result and use Receipt persistence as commit."""

        issued_facts = self._require_runtime_execution_facts(
            request=request,
            result=result,
            selection_policy=selection_policy,
            binding=binding,
            executor=executor,
            adapter_id=adapter_id,
            inference_policy=inference_policy,
            compatibility=compatibility,
        )
        if conditional_fallbacks and (
            fallback != "not_used"
            or fallback_plan_ref
            or fallback_plan_digest
            or fallback_plan is not None
        ):
            raise GovernedExecutionError("conditional_fallback_modes_conflict")
        conditional_causes = tuple(item.cause for item in conditional_fallbacks)
        if len(conditional_causes) != len(set(conditional_causes)):
            raise GovernedExecutionError("conditional_fallback_causes_must_be_unique")
        fallback_facts_supplied = (
            bool(fallback_plan_ref.strip())
            and bool(fallback_plan_digest.strip())
            and fallback_plan is not None
        )
        if fallback == "deterministic" and not fallback_facts_supplied:
            raise GovernedExecutionError("deterministic_fallback_plan_ref_required")
        if fallback != "deterministic" and (
            fallback_plan_ref or fallback_plan_digest or fallback_plan is not None
        ):
            raise GovernedExecutionError("unexpected_fallback_plan_ref")
        if fallback_plan is not None and (
            content_checksum(fallback_plan) != fallback_plan_digest
        ):
            raise GovernedExecutionError("deterministic_fallback_plan_digest_mismatch")

        validation = _validate_inference_result(
            request=request,
            result=result,
            binding=binding,
            executor=executor,
            adapter_id=adapter_id,
            acceptance_policy=acceptance_policy,
        )
        mapped_payload = result.to_mapping()["payload"]
        accepted_proposal = (
            cast(dict[str, object], mapped_payload)
            if validation.accepted and isinstance(mapped_payload, dict)
            else None
        )
        rejection_cause = inference_failure_cause(result, validation)
        selected_conditional_fallback = next(
            (
                item
                for item in conditional_fallbacks
                if item.cause == rejection_cause
            ),
            None,
        )
        effective_fallback: InferenceFallbackStatus = (
            "deterministic"
            if (
                accepted_proposal is None
                and selected_conditional_fallback is not None
            )
            else fallback
        )
        if accepted_proposal is not None and effective_fallback == "deterministic":
            raise GovernedExecutionError(
                "accepted_inference_cannot_use_deterministic_fallback"
            )
        effective_fallback_plan_ref = (
            (
                selected_conditional_fallback.plan_ref
                if selected_conditional_fallback is not None
                else fallback_plan_ref
            )
            if effective_fallback == "deterministic"
            else ""
        )
        effective_fallback_plan_digest = (
            (
                selected_conditional_fallback.plan_digest
                if selected_conditional_fallback is not None
                else fallback_plan_digest
            )
            if effective_fallback == "deterministic"
            else ""
        )
        effective_fallback_plan = (
            (
                selected_conditional_fallback.plan
                if selected_conditional_fallback is not None
                else fallback_plan
            )
            if effective_fallback == "deterministic"
            else None
        )
        accepted_proposal_ref = (
            stable_id(
                "inference-proposal",
                {
                    "request_id": request.id,
                    "execution_id": result.execution_id,
                    "result_digest": result.result_digest,
                    "payload_digest": content_checksum(accepted_proposal),
                },
            )
            if accepted_proposal is not None
            else ""
        )
        effective_config_digest = _effective_inference_config_digest(
            selection_policy=selection_policy,
            binding=binding,
            executor=executor,
            inference_policy=inference_policy,
            compatibility=compatibility,
            acceptance_policy=acceptance_policy,
        )
        receipt_ref = stable_id(
            "execution-receipt",
            {
                "execution_id": result.execution_id,
                "result_digest": result.result_digest,
                "validation": validation.to_mapping(),
                "fallback": effective_fallback,
                "fallback_plan_ref": effective_fallback_plan_ref,
                "effective_config_digest": effective_config_digest,
            },
        )
        audit = InferenceAuditFacts(
            request_id=request.id,
            execution_id=result.execution_id,
            receipt_ref=receipt_ref,
            request_digest=content_checksum(request.to_mapping()),
            effective_config_digest=effective_config_digest,
            result_digest=result.result_digest,
            validation=validation,
            accepted_proposal_ref=accepted_proposal_ref,
            attempt=1,
            fallback=effective_fallback,
            binding_ref=binding.id,
            executor_ref=executor.id,
            model=request.model,
            causation_ref=request.causation_ref,
            correlation_ref=request.correlation_ref,
            execution_digest=issued_facts.execution_digest,
            acceptance_policy_ref=acceptance_policy.id,
            acceptance_policy_version=acceptance_policy.policy_version,
            acceptance_policy_fingerprint=acceptance_policy.policy_fingerprint,
            fallback_plan_ref=effective_fallback_plan_ref,
            schema_version=2,
        )
        permissions = _resolve_permissions(request, inference_policy)
        audit_store.write_inference_execution_audit(
            run_id=request.run_ref,
            execution_id=result.execution_id,
            request_facts=_safe_inference_request_facts(request),
            execution_facts=_safe_inference_execution_facts(
                result=result,
                binding=binding,
                executor=executor,
                adapter_id=adapter_id,
                inference_policy=inference_policy,
                permissions=permissions,
                effective_config_digest=effective_config_digest,
                execution_digest=issued_facts.execution_digest,
                acceptance_policy=acceptance_policy,
            ),
            result=result.to_mapping(),
            validation=validation.to_mapping(),
            inference_audit=audit.to_mapping(),
            accepted_proposal_ref=accepted_proposal_ref,
            accepted_proposal=accepted_proposal,
            fallback_plan_ref=effective_fallback_plan_ref,
            fallback_plan_digest=effective_fallback_plan_digest,
            fallback_plan=effective_fallback_plan,
        )
        self._issued_inference_facts.pop(result.execution_id, None)
        return GovernedInferenceOutcome(
            result=result,
            validation=validation,
            audit=audit,
            accepted_proposal=accepted_proposal,
        )

    def _require_runtime_execution_facts(
        self,
        *,
        request: InferenceRequest,
        result: InferenceResult,
        selection_policy: ExecutionSelectionPolicy,
        binding: CapabilityBinding,
        executor: CoderDefinition,
        adapter_id: str,
        inference_policy: InferenceExecutionPolicy,
        compatibility: InferenceAdapterCompatibility,
    ) -> _ExecutedInferenceFacts:
        issued = self._issued_inference_facts.get(result.execution_id)
        if issued is None:
            raise GovernedExecutionError("inference_result_not_issued_by_runtime")
        permissions = _resolve_permissions(request, inference_policy)
        expected_runtime_config_digest = _runtime_inference_config_digest(
            selection_policy=selection_policy,
            binding=binding,
            executor=executor,
            adapter_id=adapter_id,
            inference_policy=inference_policy,
            compatibility=compatibility,
            permissions=permissions,
        )
        if (
            issued.request_digest != content_checksum(request.to_mapping())
            or issued.result_digest != result.result_digest
            or issued.runtime_config_digest != expected_runtime_config_digest
            or result.result_digest != _inference_result_digest(result)
        ):
            raise GovernedExecutionError("runtime_execution_result_mismatch")
        return issued

    def record_skipped_inference(
        self,
        *,
        request: InferenceRequest,
        selection_policy: ExecutionSelectionPolicy,
        binding: CapabilityBinding,
        executor: CoderDefinition,
        adapter_id: str,
        inference_policy: InferenceExecutionPolicy,
        compatibility: InferenceAdapterCompatibility,
        acceptance_policy: InferenceAcceptancePolicy,
        audit_store: InferenceAuditStore,
    ) -> GovernedInferenceOutcome:
        """Persist an explicitly decided skip without adapter/model execution."""

        permissions = _resolve_permissions(request, inference_policy)
        environment = _resolve_inference_environment(executor, inference_policy)
        execution = self.allocate(
            scope={
                **_inference_execution_scope(
                    request=request,
                    executor=executor,
                    adapter_id=adapter_id,
                    inference_policy=inference_policy,
                    permissions=permissions,
                    workspace_scope=None,
                    environment=environment,
                    cancellation_configured=False,
                ),
                "execution_status": "skipped",
            },
            binding=binding,
        )
        normalization_metadata = {
            "raw_contract": "not_invoked",
            "compatibility_profile": compatibility.profile,
            "structured_output": compatibility.structured_output,
            "raw_output_bytes": 0,
        }
        provenance = {
            "request_ref": request.id,
            "binding_ref": binding.id,
            "executor_ref": executor.id,
            "adapter_ref": adapter_id,
            "run_ref": request.run_ref,
            "context_need_ref": request.context_need_ref,
            "causation_ref": request.causation_ref,
            "correlation_ref": request.correlation_ref,
        }
        provisional = InferenceResult(
            request_id=request.id,
            execution_id=str(execution["id"]),
            status="failed",
            output_schema_id=request.output_schema_id,
            output_schema_version=request.output_schema_version,
            executor_ref=executor.id,
            model=request.model,
            diagnostics=("inference_skipped",),
            normalization_metadata=normalization_metadata,
            provenance=provenance,
            result_digest="pending",
        )
        result = InferenceResult.from_mapping(
            {
                **provisional.to_mapping(),
                "result_digest": _inference_result_digest(provisional),
            }
        )
        self._issued_inference_facts[result.execution_id] = _ExecutedInferenceFacts(
            request_digest=content_checksum(request.to_mapping()),
            execution_digest=content_checksum(execution),
            result_digest=result.result_digest,
            runtime_config_digest=_runtime_inference_config_digest(
                selection_policy=selection_policy,
                binding=binding,
                executor=executor,
                adapter_id=adapter_id,
                inference_policy=inference_policy,
                compatibility=compatibility,
                permissions=permissions,
            ),
        )
        return self.persist_inference_result(
            request=request,
            result=result,
            selection_policy=selection_policy,
            binding=binding,
            executor=executor,
            adapter_id=adapter_id,
            inference_policy=inference_policy,
            compatibility=compatibility,
            acceptance_policy=acceptance_policy,
            audit_store=audit_store,
            fallback="skipped",
        )

    def replay_inference(
        self,
        *,
        audit_store: InferenceAuditStore,
        run_id: str,
        execution_id: str,
    ) -> GovernedInferenceOutcome:
        """Reconstruct only committed facts; never reselect or re-execute."""

        record = audit_store.read_inference_execution_audit(
            run_id=run_id,
            execution_id=execution_id,
        )
        result = InferenceResult.from_mapping(
            _object_mapping(record.get("result"), "persisted inference result")
        )
        validation = InferenceValidationOutcome.from_mapping(
            _object_mapping(
                record.get("validation"),
                "persisted inference validation",
            )
        )
        audit = InferenceAuditFacts.from_mapping(
            _object_mapping(record.get("inference_audit"), "persisted inference audit")
        )
        proposal_value = record.get("accepted_proposal")
        accepted_proposal = (
            _object_mapping(proposal_value, "persisted accepted proposal")
            if proposal_value is not None
            else None
        )
        fallback_plan = None
        if audit.fallback == "deterministic":
            fallback_plan = _object_mapping(
                record.get("fallback_plan"),
                "persisted inference fallback plan",
            )
        _validate_replayed_inference(
            run_id=run_id,
            execution_id=execution_id,
            result=result,
            validation=validation,
            audit=audit,
            accepted_proposal=accepted_proposal,
            fallback_plan=fallback_plan,
        )
        return GovernedInferenceOutcome(
            result=result,
            validation=validation,
            audit=audit,
            accepted_proposal=accepted_proposal,
        )


def allocate_execution(
    *,
    scope: dict[str, object],
    binding: CapabilityBinding,
) -> dict[str, object]:
    """Allocate the existing stable Execution identity from governed inputs."""

    reserved = {
        "id",
        "binding_id",
        "binding_capabilities",
        "binding_implementation_kind",
    }
    if reserved & set(scope):
        raise GovernedExecutionError("execution_scope_contains_reserved_fields")
    canonical = {
        **scope,
        "binding_id": binding.id,
        "binding_capabilities": list(binding.capabilities),
        "binding_implementation_kind": binding.implementation_kind,
    }
    return {"id": stable_id("execution", canonical), **canonical}


def _resolve_selection(
    *,
    request: InferenceRequest,
    selection_policy: ExecutionSelectionPolicy,
    binding: CapabilityBinding,
    binding_available: bool,
    executor: CoderDefinition,
    adapter: object,
    inference_policy: InferenceExecutionPolicy,
) -> str:
    if selection_policy.selection != "required":
        raise GovernedExecutionError("inference_selection_must_be_explicit")
    if request.binding_ref != binding.id:
        raise GovernedExecutionError("inference_binding_mismatch")
    if binding.id not in selection_policy.eligible_binding_refs:
        raise GovernedExecutionError("inference_binding_not_eligible")
    if not binding_available:
        raise GovernedExecutionError("inference_binding_unavailable")
    required = set(selection_policy.required_capabilities)
    if INTERNAL_INFERENCE_CAPABILITY not in required:
        raise GovernedExecutionError("inference_policy_capability_missing")
    if not required <= set(binding.capabilities):
        raise GovernedExecutionError("inference_binding_capability_missing")
    if request.executor_ref != executor.id:
        raise GovernedExecutionError("inference_executor_mismatch")
    if executor.id != inference_policy.executor_ref:
        raise GovernedExecutionError("inference_executor_not_selected_by_policy")
    if not request.model.strip():
        raise GovernedExecutionError("inference_model_must_be_explicit")
    if request.model != inference_policy.model:
        raise GovernedExecutionError("inference_model_not_selected_by_policy")
    executor.validate_option("model", request.model)
    adapter_id = str(getattr(adapter, "adapter_id", ""))
    if not adapter_id or executor.adapter != adapter_id:
        raise GovernedExecutionError("inference_adapter_mismatch")
    return adapter_id


def _resolve_permissions(
    request: InferenceRequest,
    policy: InferenceExecutionPolicy,
) -> ResolvedInferencePermissions:
    requested = set(request.permissions.requested)
    allowed = set(policy.allowed_permissions)
    unavailable = requested - allowed
    if unavailable:
        denied_names = ",".join(
            item for item in INFERENCE_PERMISSIONS if item in unavailable
        )
        raise GovernedExecutionError(
            f"inference_permission_denied:{denied_names}"
        )
    granted = tuple(item for item in INFERENCE_PERMISSIONS if item in requested)
    denied = tuple(item for item in INFERENCE_PERMISSIONS if item not in requested)
    return ResolvedInferencePermissions(
        policy_ref=policy.id,
        granted=granted,
        denied=denied,
        model_provider_transport=policy.allow_model_provider_transport,
    )


def _require_compatible_adapter(
    adapter: object,
    *,
    adapter_id: str,
    policy: InferenceExecutionPolicy,
    permissions: ResolvedInferencePermissions,
) -> InferenceCompatibleAdapter:
    compatibility = getattr(adapter, "inference_compatibility", None)
    builder = getattr(adapter, "build_inference_invocation", None)
    runner = getattr(adapter, "run", None)
    if (
        not isinstance(compatibility, InferenceAdapterCompatibility)
        or not callable(builder)
        or not callable(runner)
    ):
        raise GovernedExecutionError(
            f"adapter_not_inference_compatible:{adapter_id}"
        )
    if compatibility.profile != policy.compatibility_profile:
        raise GovernedExecutionError("inference_compatibility_profile_mismatch")
    if not compatibility.structured_output:
        raise GovernedExecutionError("inference_structured_output_not_supported")
    if not set(permissions.granted) <= set(
        compatibility.supported_permission_grants
    ):
        raise GovernedExecutionError("inference_permission_grant_not_supported")
    if not set(permissions.denied) <= set(
        compatibility.enforced_permission_denials
    ):
        raise GovernedExecutionError("inference_permission_denial_not_enforceable")
    if (
        compatibility.requires_model_provider_transport
        and not permissions.model_provider_transport
    ):
        raise GovernedExecutionError("model_provider_transport_denied")
    return cast(InferenceCompatibleAdapter, adapter)


def _inference_execution_scope(
    *,
    request: InferenceRequest,
    executor: CoderDefinition,
    adapter_id: str,
    inference_policy: InferenceExecutionPolicy,
    permissions: ResolvedInferencePermissions,
    workspace_scope: Path | None,
    environment: dict[str, str],
    cancellation_configured: bool,
) -> dict[str, object]:
    return {
        "demand_id": request.demand_ref,
        "run_id": request.run_ref,
        "request_kind": "internal_inference",
        "request_id": request.id,
        "request_digest": content_checksum(request.to_mapping()),
        "caller": request.caller,
        "stage_ref": request.stage_ref,
        "context_need_ref": request.context_need_ref,
        "causation_ref": request.causation_ref,
        "correlation_ref": request.correlation_ref,
        "executor_id": executor.id,
        "adapter_id": adapter_id,
        "model": request.model,
        "inference_policy_id": inference_policy.id,
        "effective_permissions": list(permissions.granted),
        "model_provider_transport": permissions.model_provider_transport,
        "workspace_scope": (
            str(workspace_scope.resolve()) if workspace_scope is not None else None
        ),
        "environment_variables": sorted(environment),
        "cancellation_configured": cancellation_configured,
    }


def _resolve_inference_environment(
    executor: CoderDefinition,
    policy: InferenceExecutionPolicy,
) -> dict[str, str]:
    environment: dict[str, str] = {}
    for name in policy.allowed_environment_variables:
        if name not in executor.environment:
            raise GovernedExecutionError(
                f"inference_environment_variable_not_configured:{name}"
            )
        environment[name] = executor.environment[name]
    return environment


def _resolve_inference_cancel_file(
    cancel_file: Path | None,
    *,
    runtime_workspace: Path,
) -> Path | None:
    if cancel_file is None:
        return None
    resolved = cancel_file.resolve()
    if resolved == runtime_workspace or runtime_workspace in resolved.parents:
        raise GovernedExecutionError(
            "inference_cancellation_control_must_be_outside_workspace"
        )
    if not resolved.parent.is_dir():
        raise GovernedExecutionError(
            "inference_cancellation_control_parent_missing"
        )
    return resolved


@contextmanager
def _inference_workspace(
    *,
    runtime_workspace: Path,
    permissions: ResolvedInferencePermissions,
    workspace_scope: Path | None,
    allowed_workspace_scopes: tuple[Path, ...],
) -> Iterator[Path]:
    if "workspace_read" in permissions.granted:
        if workspace_scope is None:
            raise GovernedExecutionError("inference_workspace_scope_required")
        resolved_scope = workspace_scope.resolve()
        if any(
            scope != runtime_workspace and runtime_workspace not in scope.parents
            for scope in allowed_workspace_scopes
        ):
            raise GovernedExecutionError("inference_workspace_policy_scope_invalid")
        if resolved_scope not in allowed_workspace_scopes:
            raise GovernedExecutionError("inference_workspace_scope_not_authorized")
        if not resolved_scope.is_dir():
            raise GovernedExecutionError("inference_workspace_scope_missing")
        yield resolved_scope
        return
    if workspace_scope is not None:
        raise GovernedExecutionError("inference_workspace_scope_not_allowed")
    with tempfile.TemporaryDirectory(prefix="agentsorch-inference-") as scratch:
        resolved_scratch = Path(scratch).resolve()
        if resolved_scratch == runtime_workspace or runtime_workspace in resolved_scratch.parents:
            raise GovernedExecutionError("inference_scratch_exposes_workspace")
        yield resolved_scratch


def _inference_prompt(request: InferenceRequest) -> str:
    return json.dumps(
        {
            "request_id": request.id,
            "purpose": request.purpose,
            "caller": request.caller,
            "input_refs": list(request.input_refs),
            "bounded_inputs": request.to_mapping()["bounded_inputs"],
            "required_output": {
                "schema_id": request.output_schema_id,
                "schema_version": request.output_schema_version,
            },
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _validate_inference_invocation(
    invocation: InferenceInvocation,
    *,
    execution_id: str,
    executor: CoderDefinition,
    adapter_id: str,
    request: InferenceRequest,
    prompt: str,
    workspace: Path,
    permissions: ResolvedInferencePermissions,
    environment: dict[str, str],
    cancel_file: Path | None,
) -> None:
    if not isinstance(invocation, MechanicalInvocation):
        raise GovernedExecutionError("inference_invocation_not_mechanical")
    if invocation.execution_id != execution_id:
        raise GovernedExecutionError("inference_invocation_execution_mismatch")
    if invocation.executor != executor.id or invocation.adapter != adapter_id:
        raise GovernedExecutionError("inference_invocation_selection_mismatch")
    if invocation.model != request.model:
        raise GovernedExecutionError("inference_invocation_model_mismatch")
    if invocation.argv[0] != executor.command:
        raise GovernedExecutionError("inference_invocation_command_mismatch")
    if invocation.stdin != prompt:
        raise GovernedExecutionError("inference_invocation_prompt_mismatch")
    if invocation.workspace != workspace or invocation.timeout_seconds != request.timeout_seconds:
        raise GovernedExecutionError("inference_invocation_bounds_mismatch")
    if invocation.effective_permissions != permissions:
        raise GovernedExecutionError("inference_invocation_permission_mismatch")
    if invocation.environment != environment:
        raise GovernedExecutionError("inference_invocation_environment_mismatch")
    if invocation.inherit_ambient_environment:
        raise GovernedExecutionError("inference_invocation_ambient_environment_enabled")
    if invocation.cancel_file != cancel_file:
        raise GovernedExecutionError("inference_invocation_cancellation_mismatch")


def _validation_outcome(
    *,
    result: InferenceResult,
    bounded_output: ValidationStatus,
    declaration: ValidationStatus,
    parse: ValidationStatus,
    schema: ValidationStatus,
    policy: ValidationStatus,
    provenance: ValidationStatus,
    rejection_reasons: tuple[str, ...] = (),
) -> InferenceValidationOutcome:
    return InferenceValidationOutcome(
        request_id=result.request_id,
        execution_id=result.execution_id,
        result_digest=result.result_digest,
        bounded_output=bounded_output,
        declaration=declaration,
        parse=parse,
        schema=schema,
        policy=policy,
        provenance=provenance,
        accepted=not rejection_reasons,
        rejection_reasons=rejection_reasons,
        schema_version=2,
    )


def _validate_inference_result(
    *,
    request: InferenceRequest,
    result: InferenceResult,
    binding: CapabilityBinding,
    executor: CoderDefinition,
    adapter_id: str,
    acceptance_policy: InferenceAcceptancePolicy,
) -> InferenceValidationOutcome:
    raw_output_bytes = result.normalization_metadata.get("raw_output_bytes")
    if type(raw_output_bytes) is not int:
        return _validation_outcome(
            result=result,
            bounded_output="failed",
            declaration="not_run",
            parse="not_run",
            schema="not_run",
            policy="not_run",
            provenance="not_run",
            rejection_reasons=("bounded_output_size_unavailable",),
        )
    if raw_output_bytes > request.max_output_bytes:
        return _validation_outcome(
            result=result,
            bounded_output="failed",
            declaration="not_run",
            parse="not_run",
            schema="not_run",
            policy="not_run",
            provenance="not_run",
            rejection_reasons=("bounded_output_exceeded",),
        )
    declaration_matches = (
        request.output_schema_id == acceptance_policy.output_schema_id
        and request.output_schema_version == acceptance_policy.output_schema_version
        and result.output_schema_id == request.output_schema_id
        and result.output_schema_version == request.output_schema_version
    )
    if not declaration_matches:
        return _validation_outcome(
            result=result,
            bounded_output="passed",
            declaration="failed",
            parse="not_run",
            schema="not_run",
            policy="not_run",
            provenance="not_run",
            rejection_reasons=("output_schema_unsupported",),
        )
    if result.status != "succeeded" or result.payload is None:
        reason = (
            "structured_parse_failed"
            if "structured_payload_parse_failed" in result.diagnostics
            else "inference_result_not_succeeded"
        )
        return _validation_outcome(
            result=result,
            bounded_output="passed",
            declaration="passed",
            parse="failed",
            schema="not_run",
            policy="not_run",
            provenance="not_run",
            rejection_reasons=(reason,),
        )
    raw_payload = result.to_mapping()["payload"]
    if not isinstance(raw_payload, dict):
        raise GovernedExecutionError("normalized inference payload must be an object")
    payload = raw_payload
    if any(Draft202012Validator(acceptance_policy.json_schema).iter_errors(payload)):
        return _validation_outcome(
            result=result,
            bounded_output="passed",
            declaration="passed",
            parse="passed",
            schema="failed",
            policy="not_run",
            provenance="not_run",
            rejection_reasons=("json_schema_invalid",),
        )
    try:
        policy_reasons = acceptance_policy.policy_validator(payload)
    except Exception:  # noqa: BLE001 - caller policy failures are typed and persisted
        policy_reasons = ("caller_policy_validation_failed",)
    if policy_reasons:
        if any(not reason.strip() for reason in policy_reasons):
            policy_reasons = ("caller_policy_validation_failed",)
        return _validation_outcome(
            result=result,
            bounded_output="passed",
            declaration="passed",
            parse="passed",
            schema="passed",
            policy="failed",
            provenance="not_run",
            rejection_reasons=tuple(policy_reasons),
        )
    expected_provenance = {
        "request_ref": request.id,
        "binding_ref": binding.id,
        "executor_ref": executor.id,
        "adapter_ref": adapter_id,
        "run_ref": request.run_ref,
        "context_need_ref": request.context_need_ref,
        "causation_ref": request.causation_ref,
        "correlation_ref": request.correlation_ref,
    }
    provenance_valid = (
        result.request_id == request.id
        and result.executor_ref == executor.id
        and result.model == request.model
        and dict(result.provenance) == expected_provenance
        and result.result_digest == _inference_result_digest(result)
    )
    if not provenance_valid:
        return _validation_outcome(
            result=result,
            bounded_output="passed",
            declaration="passed",
            parse="passed",
            schema="passed",
            policy="passed",
            provenance="failed",
            rejection_reasons=("provenance_mismatch",),
        )
    return _validation_outcome(
        result=result,
        bounded_output="passed",
        declaration="passed",
        parse="passed",
        schema="passed",
        policy="passed",
        provenance="passed",
    )


def inference_failure_cause(
    result: InferenceResult,
    validation: InferenceValidationOutcome,
) -> str | None:
    """Normalize an executed inference failure without losing terminal status."""

    if validation.accepted:
        return None
    if result.status == "timed_out":
        return "timed_out"
    if result.status == "cancelled":
        return "cancelled"
    if (
        "bounded_output_exceeded" in result.diagnostics
        or validation.bounded_output == "failed"
    ):
        return "bounded_output_invalid"
    if "structured_payload_parse_failed" in result.diagnostics:
        return "parse_invalid"
    if result.status == "failed" and "adapter_execution_unsuccessful" in result.diagnostics:
        return "execution_failed"
    for name in ("declaration", "parse", "schema", "policy", "provenance"):
        if getattr(validation, name) == "failed":
            return f"{name}_invalid"
    return "execution_failed"


def _effective_inference_config_digest(
    *,
    selection_policy: ExecutionSelectionPolicy,
    binding: CapabilityBinding,
    executor: CoderDefinition,
    inference_policy: InferenceExecutionPolicy,
    compatibility: InferenceAdapterCompatibility,
    acceptance_policy: InferenceAcceptancePolicy,
) -> str:
    return content_checksum(
        {
            "selection": {
                "id": selection_policy.id,
                "selection": selection_policy.selection,
                "eligible_binding_refs": list(selection_policy.eligible_binding_refs),
                "required_capabilities": list(selection_policy.required_capabilities),
            },
            "binding": binding.to_mapping(),
            "executor": {
                "id": executor.id,
                "adapter": executor.adapter,
                "command": executor.command,
                "allowed_options": {
                    key: list(values)
                    for key, values in sorted(executor.allowed_options.items())
                },
                "environment_variable_names": sorted(executor.environment),
            },
            "inference_policy": {
                "id": inference_policy.id,
                "executor_ref": inference_policy.executor_ref,
                "model": inference_policy.model,
                "compatibility_profile": inference_policy.compatibility_profile,
                "allowed_permissions": list(inference_policy.allowed_permissions),
                "model_provider_transport": (
                    inference_policy.allow_model_provider_transport
                ),
                "allowed_environment_variables": list(
                    inference_policy.allowed_environment_variables
                ),
                "allowed_workspace_scopes": [
                    str(scope) for scope in inference_policy.allowed_workspace_scopes
                ],
            },
            "adapter_compatibility": {
                "profile": compatibility.profile,
                "supported_permission_grants": list(
                    compatibility.supported_permission_grants
                ),
                "enforced_permission_denials": list(
                    compatibility.enforced_permission_denials
                ),
                "requires_model_provider_transport": (
                    compatibility.requires_model_provider_transport
                ),
                "structured_output": compatibility.structured_output,
            },
            "acceptance_policy": {
                "id": acceptance_policy.id,
                "policy_version": acceptance_policy.policy_version,
                "policy_fingerprint": acceptance_policy.policy_fingerprint,
                "output_schema_id": acceptance_policy.output_schema_id,
                "output_schema_version": acceptance_policy.output_schema_version,
                "json_schema_digest": content_checksum(acceptance_policy.json_schema),
            },
        }
    )


def _safe_inference_request_facts(request: InferenceRequest) -> dict[str, object]:
    return {
        "schema_version": request.schema_version,
        "request_id": request.id,
        "request_digest": content_checksum(request.to_mapping()),
        "purpose": request.purpose,
        "caller": request.caller,
        "input_refs": list(request.input_refs),
        "output_schema_id": request.output_schema_id,
        "output_schema_version": request.output_schema_version,
        "max_output_bytes": request.max_output_bytes,
        "timeout_seconds": request.timeout_seconds,
        "max_attempts": request.max_attempts,
        "demand_ref": request.demand_ref,
        "run_ref": request.run_ref,
        "stage_ref": request.stage_ref,
        "context_need_ref": request.context_need_ref,
        "causation_ref": request.causation_ref,
        "correlation_ref": request.correlation_ref,
        "binding_ref": request.binding_ref,
        "executor_ref": request.executor_ref,
        "model": request.model,
    }


def _safe_inference_execution_facts(
    *,
    result: InferenceResult,
    binding: CapabilityBinding,
    executor: CoderDefinition,
    adapter_id: str,
    inference_policy: InferenceExecutionPolicy,
    permissions: ResolvedInferencePermissions,
    effective_config_digest: str,
    execution_digest: str,
    acceptance_policy: InferenceAcceptancePolicy,
) -> dict[str, object]:
    return {
        "kind": "internal_inference",
        "execution_id": result.execution_id,
        "binding": binding.to_mapping(),
        "executor_ref": executor.id,
        "adapter_ref": adapter_id,
        "model": result.model,
        "inference_policy_ref": inference_policy.id,
        "effective_config_digest": effective_config_digest,
        "execution_digest": execution_digest,
        "acceptance_policy": {
            "id": acceptance_policy.id,
            "version": acceptance_policy.policy_version,
            "fingerprint": acceptance_policy.policy_fingerprint,
        },
        "effective_permissions": {
            "policy_ref": permissions.policy_ref,
            "granted": list(permissions.granted),
            "denied": list(permissions.denied),
            "model_provider_transport": permissions.model_provider_transport,
        },
        "environment_variable_names": list(
            inference_policy.allowed_environment_variables
        ),
    }


def _inference_result_digest(result: InferenceResult) -> str:
    mapping = result.to_mapping()
    mapping.pop("schema_version", None)
    mapping.pop("result_digest", None)
    return content_checksum(mapping)


def _runtime_inference_config_digest(
    *,
    selection_policy: ExecutionSelectionPolicy,
    binding: CapabilityBinding,
    executor: CoderDefinition,
    adapter_id: str,
    inference_policy: InferenceExecutionPolicy,
    compatibility: InferenceAdapterCompatibility,
    permissions: ResolvedInferencePermissions,
) -> str:
    """Fingerprint runtime-issued selection facts without caller acceptance policy."""

    return content_checksum(
        {
            "selection": {
                "id": selection_policy.id,
                "selection": selection_policy.selection,
                "eligible_binding_refs": list(selection_policy.eligible_binding_refs),
                "required_capabilities": list(selection_policy.required_capabilities),
            },
            "binding": binding.to_mapping(),
            "executor": {
                "id": executor.id,
                "adapter": executor.adapter,
                "command": executor.command,
                "allowed_options": {
                    key: list(values)
                    for key, values in sorted(executor.allowed_options.items())
                },
                "environment_variable_names": sorted(executor.environment),
            },
            "adapter_id": adapter_id,
            "inference_policy": {
                "id": inference_policy.id,
                "executor_ref": inference_policy.executor_ref,
                "model": inference_policy.model,
                "compatibility_profile": inference_policy.compatibility_profile,
                "allowed_permissions": list(inference_policy.allowed_permissions),
                "model_provider_transport": (
                    inference_policy.allow_model_provider_transport
                ),
                "allowed_environment_variables": list(
                    inference_policy.allowed_environment_variables
                ),
                "allowed_workspace_scopes": [
                    str(scope) for scope in inference_policy.allowed_workspace_scopes
                ],
            },
            "adapter_compatibility": {
                "profile": compatibility.profile,
                "supported_permission_grants": list(
                    compatibility.supported_permission_grants
                ),
                "enforced_permission_denials": list(
                    compatibility.enforced_permission_denials
                ),
                "requires_model_provider_transport": (
                    compatibility.requires_model_provider_transport
                ),
                "structured_output": compatibility.structured_output,
            },
            "effective_permissions": {
                "policy_ref": permissions.policy_ref,
                "granted": list(permissions.granted),
                "denied": list(permissions.denied),
                "model_provider_transport": permissions.model_provider_transport,
            },
        }
    )


def _object_mapping(value: object, field_name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise GovernedExecutionError(f"{field_name} must be an object")
    return {str(key): item for key, item in value.items()}


def _validate_replayed_inference(
    *,
    run_id: str,
    execution_id: str,
    result: InferenceResult,
    validation: InferenceValidationOutcome,
    audit: InferenceAuditFacts,
    accepted_proposal: Mapping[str, object] | None,
    fallback_plan: Mapping[str, object] | None,
) -> None:
    if result.execution_id != execution_id or audit.execution_id != execution_id:
        raise GovernedExecutionError("replayed_inference_execution_mismatch")
    if (
        validation.execution_id != execution_id
        or validation.request_id != result.request_id
        or audit.request_id != result.request_id
    ):
        raise GovernedExecutionError("replayed_inference_correlation_mismatch")
    if result.result_digest != _inference_result_digest(result):
        raise GovernedExecutionError("replayed_inference_result_digest_mismatch")
    if (
        validation.result_digest != result.result_digest
        or audit.result_digest != result.result_digest
        or audit.validation != validation
    ):
        raise GovernedExecutionError("replayed_inference_validation_mismatch")
    if validation.accepted != (accepted_proposal is not None):
        raise GovernedExecutionError("replayed_inference_acceptance_mismatch")
    if accepted_proposal is not None:
        expected_ref = stable_id(
            "inference-proposal",
            {
                "request_id": result.request_id,
                "execution_id": execution_id,
                "result_digest": result.result_digest,
                "payload_digest": content_checksum(accepted_proposal),
            },
        )
        if audit.accepted_proposal_ref != expected_ref:
            raise GovernedExecutionError("replayed_inference_proposal_digest_mismatch")
    elif audit.accepted_proposal_ref:
        raise GovernedExecutionError("replayed_inference_unexpected_proposal_ref")
    if audit.fallback == "deterministic":
        if fallback_plan is None:
            raise GovernedExecutionError("replayed_inference_fallback_plan_missing")
        provenance = fallback_plan.get("provenance")
        if not isinstance(provenance, dict) or (
            provenance.get("source") != "deterministic_fallback"
            or provenance.get("inference_request_ref") != audit.request_id
            or provenance.get("inference_result_ref") != audit.execution_id
            or provenance.get("validation_ref") != audit.execution_id
        ):
            raise GovernedExecutionError(
                "replayed_inference_fallback_provenance_mismatch"
            )
    elif fallback_plan is not None or audit.fallback_plan_ref:
        raise GovernedExecutionError("replayed_inference_unexpected_fallback_plan")
    if not run_id.strip():
        raise GovernedExecutionError("replayed_inference_run_ref_missing")


def _normalize_inference_result(
    *,
    request: InferenceRequest,
    execution_id: str,
    binding: CapabilityBinding,
    executor: CoderDefinition,
    adapter_id: str,
    compatibility: InferenceAdapterCompatibility,
    raw_result: CoderResult,
) -> InferenceResult:
    status = _inference_status(raw_result)
    payload: dict[str, object] | None = None
    diagnostics: tuple[str, ...] = ()
    raw_output_bytes = len(raw_result.final_message.encode("utf-8"))
    if raw_output_bytes > request.max_output_bytes:
        status = "failed"
        diagnostics = ("bounded_output_exceeded",)
    elif status == "succeeded":
        try:
            parsed = json.loads(raw_result.final_message)
        except json.JSONDecodeError:
            status = "failed"
            diagnostics = ("structured_payload_parse_failed",)
        else:
            if isinstance(parsed, dict):
                payload = {str(key): item for key, item in parsed.items()}
            else:
                status = "failed"
                diagnostics = ("structured_payload_must_be_object",)
    elif raw_result.timed_out:
        diagnostics = ("adapter_timed_out",)
    else:
        diagnostics = ("adapter_execution_unsuccessful",)

    normalization_metadata = {
        "raw_contract": "CoderResult",
        "compatibility_profile": compatibility.profile,
        "structured_output": compatibility.structured_output,
        "raw_output_bytes": raw_output_bytes,
    }
    provenance = {
        "request_ref": request.id,
        "binding_ref": binding.id,
        "executor_ref": executor.id,
        "adapter_ref": adapter_id,
        "run_ref": request.run_ref,
        "context_need_ref": request.context_need_ref,
        "causation_ref": request.causation_ref,
        "correlation_ref": request.correlation_ref,
    }
    provisional = InferenceResult(
        request_id=request.id,
        execution_id=execution_id,
        status=status,
        output_schema_id=request.output_schema_id,
        output_schema_version=request.output_schema_version,
        payload=payload,
        executor_ref=executor.id,
        model=request.model,
        diagnostics=diagnostics,
        usage=raw_result.usage,
        normalization_metadata=normalization_metadata,
        provenance=provenance,
        result_digest="pending",
    )
    return InferenceResult.from_mapping(
        {
            **provisional.to_mapping(),
            "result_digest": _inference_result_digest(provisional),
        }
    )


def _inference_status(raw_result: CoderResult) -> InferenceTerminalStatus:
    if raw_result.timed_out:
        return "timed_out"
    if raw_result.status in {"succeeded", "failed", "cancelled"}:
        return cast(InferenceTerminalStatus, raw_result.status)
    return "failed"
