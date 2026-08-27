"""Shared governed Execution boundary for lifecycle and Internal Inference."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, cast

from agentsorch.contracts import ExecutionResult, content_checksum, stable_id
from agentsorch.execution.adapters import CoderResult, MechanicalInvocation
from agentsorch.execution.inference import (
    INFERENCE_PERMISSIONS,
    InferencePermission,
    InferenceRequest,
    InferenceResult,
    InferenceTerminalStatus,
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
            return _normalize_inference_result(
                request=request,
                execution_id=str(execution["id"]),
                binding=binding,
                executor=executor,
                adapter_id=adapter_id,
                compatibility=compatible.inference_compatibility,
                raw_result=raw_result,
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
    if status == "succeeded":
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
    }
    provenance = {
        "request_ref": request.id,
        "binding_ref": binding.id,
        "executor_ref": executor.id,
        "adapter_ref": adapter_id,
    }
    digest_payload = {
        "request_id": request.id,
        "execution_id": execution_id,
        "status": status,
        "output_schema_id": request.output_schema_id,
        "output_schema_version": request.output_schema_version,
        "payload": payload,
        "executor_ref": executor.id,
        "model": request.model,
        "diagnostics": list(diagnostics),
        "usage": raw_result.usage,
        "normalization_metadata": normalization_metadata,
        "provenance": provenance,
    }
    return InferenceResult(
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
        result_digest=content_checksum(digest_payload),
    )


def _inference_status(raw_result: CoderResult) -> InferenceTerminalStatus:
    if raw_result.timed_out:
        return "timed_out"
    if raw_result.status in {"succeeded", "failed", "cancelled"}:
        return cast(InferenceTerminalStatus, raw_result.status)
    return "failed"
