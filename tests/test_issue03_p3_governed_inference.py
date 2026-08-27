from __future__ import annotations

import inspect
import json
import subprocess
from dataclasses import fields, replace
from pathlib import Path

import pytest

from agentsorch.context import resolution as resolution_module
from agentsorch.execution import adapters as adapter_module
from agentsorch.execution import governed as governed_execution
from agentsorch.execution.adapters import (
    CoderInvocation,
    CoderResult,
    CodexCliAdapter,
    MechanicalInvocation,
    _run_process,
)
from agentsorch.execution.governed import (
    GovernedExecutionRuntime,
    InferenceAdapterCompatibility,
    InferenceExecutionPolicy,
    InferenceInvocation,
    ResolvedInferencePermissions,
)
from agentsorch.execution.inference import (
    INFERENCE_PERMISSIONS,
    InferencePermissionBounds,
    InferenceRequest,
    InferenceResult,
)
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ExecutionPolicy,
)
from agentsorch.lifecycle.definitions import CapabilityBinding
from agentsorch.lifecycle.runtime import GovernedLifecycleRuntime
from agentsorch.models import CoderDefinition, PlanStep


def _request(
    *, permissions: InferencePermissionBounds | None = None
) -> InferenceRequest:
    return InferenceRequest(
        id="inference-request-query-plan-1",
        purpose="query_planning",
        caller="context-query-planner",
        output_schema_id="context-query-proposal",
        output_schema_version=1,
        max_output_bytes=8_192,
        timeout_seconds=30,
        max_attempts=1,
        input_refs=("context-need:checkout-authorization",),
        bounded_inputs={
            "need": {
                "subject": "checkout authorization",
                "question": "Identify authorization enforcement for checkout commands",
            }
        },
        demand_ref="demand-1",
        run_ref="run-1",
        stage_ref="stage-instance-1",
        context_need_ref="context-need:checkout-authorization",
        causation_ref="context-need:checkout-authorization",
        correlation_ref="resolution-1",
        binding_ref="binding-inference",
        executor_ref="executor-inference",
        model="model-explicit",
        permissions=permissions or InferencePermissionBounds(),
    )


def _binding() -> CapabilityBinding:
    return CapabilityBinding(
        id="binding-inference",
        capabilities=("internal_inference",),
        implementation_kind="fake_executor",
        availability_probe="deterministic-fake",
    )


def _selection_policy() -> ExecutionPolicy:
    return ExecutionPolicy(
        id="execution-policy-inference",
        selection="required",
        eligible_binding_refs=("binding-inference",),
        required_capabilities=("internal_inference",),
    )


def _permission_policy(
    *,
    allowed: tuple[str, ...] = (),
    allow_model_provider_transport: bool = True,
    allowed_environment_variables: tuple[str, ...] = (),
    allowed_workspace_scopes: tuple[Path, ...] = (),
) -> InferenceExecutionPolicy:
    return InferenceExecutionPolicy(
        id="inference-policy",
        executor_ref="executor-inference",
        model="model-explicit",
        compatibility_profile="restricted-inference-v1",
        allowed_permissions=allowed,  # type: ignore[arg-type]
        allow_model_provider_transport=allow_model_provider_transport,
        allowed_environment_variables=allowed_environment_variables,
        allowed_workspace_scopes=allowed_workspace_scopes,
    )


class _CompatibleFakeAdapter:
    def __init__(
        self,
        adapter_id: str,
        *,
        payload: dict[str, object],
        supports_grants: tuple[str, ...] = (),
        requires_transport: bool = False,
    ) -> None:
        self.adapter_id = adapter_id
        self.inference_compatibility = InferenceAdapterCompatibility(
            profile="restricted-inference-v1",
            supported_permission_grants=supports_grants,  # type: ignore[arg-type]
            enforced_permission_denials=INFERENCE_PERMISSIONS,
            requires_model_provider_transport=requires_transport,
        )
        self.payload = payload
        self.build_calls = 0
        self.run_calls = 0
        self.last_invocation: InferenceInvocation | None = None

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
    ) -> InferenceInvocation:
        self.build_calls += 1
        invocation = InferenceInvocation(
            execution_id=execution_id,
            executor=executor_id,
            adapter=self.adapter_id,
            model=model,
            argv=(command, "--model", model, "--structured"),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=timeout_seconds,
            environment=environment,
            effective_permissions=permissions,
            cancel_file=cancel_file,
        )
        self.last_invocation = invocation
        return invocation

    def run(self, invocation: InferenceInvocation) -> CoderResult:
        self.run_calls += 1
        rendered = json.dumps(self.payload, indent=2 if self.adapter_id.endswith("b") else None)
        return CoderResult(
            status="succeeded",
            returncode=0,
            stdout=f"raw:{self.adapter_id}",
            stderr="",
            final_message=rendered,
            usage={"input_tokens": 11, "output_tokens": 7},
        )


class _IncompatibleAdapter:
    adapter_id = "fake-incompatible"

    def __init__(self) -> None:
        self.build_calls = 0
        self.run_calls = 0

    def build_inference_invocation(self, **kwargs: object) -> InferenceInvocation:
        self.build_calls += 1
        raise AssertionError("incompatible adapter must not build an invocation")

    def run(self, invocation: InferenceInvocation) -> CoderResult:
        self.run_calls += 1
        raise AssertionError("incompatible adapter must not run")


def _executor(adapter_id: str) -> CoderDefinition:
    return CoderDefinition(
        id="executor-inference",
        adapter=adapter_id,
        command=f"{adapter_id}-binary",
        default_model="must-not-be-inherited",
        defaults={
            "sandbox": "workspace-write",
            "tools": ["shell", "web"],
        },
        allowed_options={"model": ("model-explicit",)},
        environment={"MUST_NOT_BE_INHERITED": "1"},
    )


def _execute(
    tmp_path: Path,
    adapter: _CompatibleFakeAdapter | _IncompatibleAdapter,
    *,
    request: InferenceRequest | None = None,
    permission_policy: InferenceExecutionPolicy | None = None,
    binding_available: bool = True,
    workspace_scope: Path | None = None,
    cancel_file: Path | None = None,
) -> InferenceResult:
    return GovernedExecutionRuntime(tmp_path).execute_inference(
        request=request or _request(),
        selection_policy=_selection_policy(),
        binding=_binding(),
        binding_available=binding_available,
        executor=_executor(adapter.adapter_id),
        adapter=adapter,
        inference_policy=permission_policy or _permission_policy(),
        workspace_scope=workspace_scope,
        cancel_file=cancel_file,
    )


def test_compatible_adapter_swap_preserves_structured_inference_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_calls = 0

    def forbidden_provider(*args: object, **kwargs: object) -> object:
        nonlocal provider_calls
        provider_calls += 1
        raise AssertionError("P3 must not call a ContextProvider")

    monkeypatch.setattr(
        resolution_module,
        "get_context_provider_adapter",
        forbidden_provider,
    )
    proposal = {
        "signals": [
            {
                "value": "checkout authorization",
                "type": "semantic",
                "knowledge_kind": "planner_inferred_alias",
            }
        ]
    }
    first_adapter = _CompatibleFakeAdapter("fake-compatible-a", payload=proposal)
    second_adapter = _CompatibleFakeAdapter(
        "fake-compatible-b",
        payload=proposal,
        requires_transport=True,
    )

    first = _execute(tmp_path, first_adapter)
    second = _execute(tmp_path, second_adapter)

    assert first.status == second.status == "succeeded"
    assert first.to_mapping()["payload"] == second.to_mapping()["payload"] == proposal
    assert first.output_schema_id == second.output_schema_id
    assert first.output_schema_version == second.output_schema_version == 1
    assert first.request_id == second.request_id == _request().id
    assert first.execution_id != second.execution_id
    assert first.result_digest != second.result_digest
    assert first_adapter.build_calls == first_adapter.run_calls == 1
    assert second_adapter.build_calls == second_adapter.run_calls == 1
    assert provider_calls == 0
    for result in (first, second):
        assert "raw:" not in json.dumps(result.to_mapping(), sort_keys=True)
        validate_canonical_contract(
            "inference-result.schema.json",
            result.to_mapping(),
            version=1,
        )


def test_incompatible_adapter_fails_before_invocation_or_process_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _IncompatibleAdapter()
    process_calls = 0

    def forbidden_process(*args: object, **kwargs: object) -> object:
        nonlocal process_calls
        process_calls += 1
        raise AssertionError("incompatible adapter must not start a process")

    monkeypatch.setattr(subprocess, "Popen", forbidden_process)

    with pytest.raises(ValueError, match="adapter_not_inference_compatible"):
        _execute(tmp_path, adapter)

    assert adapter.build_calls == 0
    assert adapter.run_calls == 0
    assert process_calls == 0


def test_existing_lifecycle_adapter_is_not_implicitly_inference_compatible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = CodexCliAdapter()
    calls = {"build": 0, "run": 0, "process": 0}

    def forbidden(kind: str):
        def invoke(*args: object, **kwargs: object) -> object:
            calls[kind] += 1
            raise AssertionError(f"uncertified adapter side effect: {kind}")

        return invoke

    monkeypatch.setattr(CodexCliAdapter, "build_invocation", forbidden("build"))
    monkeypatch.setattr(CodexCliAdapter, "run", forbidden("run"))
    monkeypatch.setattr(subprocess, "Popen", forbidden("process"))

    with pytest.raises(ValueError, match="adapter_not_inference_compatible"):
        GovernedExecutionRuntime(tmp_path).execute_inference(
            request=_request(),
            selection_policy=_selection_policy(),
            binding=_binding(),
            binding_available=True,
            executor=_executor(adapter.adapter_id),
            adapter=adapter,
            inference_policy=_permission_policy(),
        )

    assert calls == {"build": 0, "run": 0, "process": 0}


def test_compatibility_profile_must_enforce_every_effective_denial(
    tmp_path: Path,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )
    adapter.inference_compatibility = replace(
        adapter.inference_compatibility,
        enforced_permission_denials=("workspace_read",),
    )

    with pytest.raises(
        ValueError,
        match="inference_permission_denial_not_enforceable",
    ):
        _execute(tmp_path, adapter)

    assert adapter.build_calls == adapter.run_calls == 0


def test_permissions_are_runtime_resolved_default_deny_and_not_inherited(
    tmp_path: Path,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
        requires_transport=True,
    )

    _execute(tmp_path, adapter)

    invocation = adapter.last_invocation
    assert invocation is not None
    assert invocation.effective_permissions.granted == ()
    assert invocation.effective_permissions.denied == INFERENCE_PERMISSIONS
    assert invocation.effective_permissions.model_provider_transport is True
    assert invocation.environment == {}
    assert invocation.inherit_ambient_environment is False
    assert invocation.workspace != tmp_path.resolve()
    assert not invocation.workspace.exists()
    assert "workspace-write" not in invocation.argv
    assert "shell" not in invocation.argv
    assert "web" not in invocation.argv
    assert "must-not-be-inherited" not in invocation.stdin.casefold()


def test_workspace_read_requires_request_policy_and_adapter_support(
    tmp_path: Path,
) -> None:
    denied = tuple(
        item for item in INFERENCE_PERMISSIONS if item != "workspace_read"
    )
    request = _request(
        permissions=InferencePermissionBounds(
            requested=("workspace_read",),
            denied=denied,
        )
    )
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-read",
        payload={"signals": []},
        supports_grants=("workspace_read",),
    )
    authorized_scope = tmp_path / "authorized-scope"
    authorized_scope.mkdir()

    with pytest.raises(ValueError, match="inference_workspace_scope_required"):
        _execute(
            tmp_path,
            adapter,
            request=request,
            permission_policy=_permission_policy(
                allowed=("workspace_read",),
                allow_model_provider_transport=False,
                allowed_workspace_scopes=(authorized_scope,),
            ),
        )
    assert adapter.build_calls == adapter.run_calls == 0

    outside_scope = tmp_path.parent / f"{tmp_path.name}-outside-scope"
    outside_scope.mkdir()
    with pytest.raises(ValueError, match="inference_workspace_scope_not_authorized"):
        _execute(
            tmp_path,
            adapter,
            request=request,
            permission_policy=_permission_policy(
                allowed=("workspace_read",),
                allow_model_provider_transport=False,
                allowed_workspace_scopes=(authorized_scope,),
            ),
            workspace_scope=outside_scope,
        )
    assert adapter.build_calls == adapter.run_calls == 0

    _execute(
        tmp_path,
        adapter,
        request=request,
        permission_policy=_permission_policy(
            allowed=("workspace_read",),
            allow_model_provider_transport=False,
            allowed_workspace_scopes=(authorized_scope,),
        ),
        workspace_scope=authorized_scope,
    )

    invocation = adapter.last_invocation
    assert invocation is not None
    assert invocation.effective_permissions.granted == ("workspace_read",)
    assert set(invocation.effective_permissions.denied) == set(denied)
    assert invocation.effective_permissions.model_provider_transport is False
    assert invocation.workspace == authorized_scope.resolve()


def test_internal_inference_process_environment_is_explicit_and_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )
    _execute(
        tmp_path,
        adapter,
        permission_policy=_permission_policy(
            allowed_environment_variables=("MUST_NOT_BE_INHERITED",),
        ),
    )
    invocation = adapter.last_invocation
    assert invocation is not None
    assert invocation.environment == {"MUST_NOT_BE_INHERITED": "1"}
    assert invocation.inherit_ambient_environment is False

    captured_environment: dict[str, str] = {}

    class CompletedProcess:
        pid = 7103
        returncode = 0

        def communicate(
            self,
            input: str | None = None,
            timeout: float | None = None,
        ) -> tuple[str, str]:
            del input, timeout
            return '{"signals":[]}', ""

    def fake_popen(*args: object, **kwargs: object) -> CompletedProcess:
        del args
        captured_environment.update(kwargs["env"])  # type: ignore[arg-type]
        return CompletedProcess()

    monkeypatch.setenv("AMBIENT_API_TOKEN", "must-not-leak")
    monkeypatch.setenv("HOME", "/ambient/home")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/ambient/xdg")
    monkeypatch.setattr(adapter_module.shutil, "which", lambda command: command)
    monkeypatch.setattr(adapter_module.subprocess, "Popen", fake_popen)

    result = _run_process(
        replace(invocation, workspace=tmp_path),
        lambda returncode, stdout, stderr: CoderResult(
            status="succeeded",
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            final_message=stdout,
        ),
    )

    assert result.status == "succeeded"
    assert captured_environment == {"MUST_NOT_BE_INHERITED": "1"}
    assert "AMBIENT_API_TOKEN" not in captured_environment
    assert "HOME" not in captured_environment
    assert "XDG_CONFIG_HOME" not in captured_environment


def test_runtime_owned_cancellation_uses_mechanical_seam_without_authority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )
    runtime_cancel_file = tmp_path.parent / f"{tmp_path.name}-inference.cancel"
    runtime_cancel_file.unlink(missing_ok=True)
    request = replace(_request(), timeout_seconds=7)

    with pytest.raises(
        ValueError,
        match="inference_cancellation_control_must_be_outside_workspace",
    ):
        _execute(
            tmp_path,
            adapter,
            request=request,
            cancel_file=tmp_path / "inference.cancel",
        )
    assert adapter.build_calls == adapter.run_calls == 0

    _execute(
        tmp_path,
        adapter,
        request=request,
        cancel_file=runtime_cancel_file,
    )
    invocation = adapter.last_invocation
    assert invocation is not None
    assert invocation.cancel_file == runtime_cancel_file.resolve()
    assert invocation.timeout_seconds == 7
    assert invocation.workspace != tmp_path.resolve()
    assert invocation.effective_permissions.granted == ()
    assert invocation.effective_permissions.denied == INFERENCE_PERMISSIONS
    assert "PlanStep" not in inspect.getsource(
        GovernedExecutionRuntime.execute_inference
    )

    runtime_cancel_file.touch()
    signals: list[int] = []

    class WaitingProcess:
        pid = 7104
        returncode = -15

        def communicate(
            self,
            input: str | None = None,
            timeout: float | None = None,
        ) -> tuple[str, str]:
            del input, timeout
            return "", ""

    monkeypatch.setattr(adapter_module.shutil, "which", lambda command: command)
    monkeypatch.setattr(
        adapter_module.subprocess,
        "Popen",
        lambda *args, **kwargs: WaitingProcess(),
    )
    monkeypatch.setattr(
        adapter_module.os,
        "killpg",
        lambda pid, sig: signals.append(sig),
    )

    cancelled = _run_process(
        replace(invocation, workspace=tmp_path),
        lambda returncode, stdout, stderr: CoderResult(
            status="succeeded",
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            final_message=stdout,
        ),
    )

    assert cancelled.status == "cancelled"
    assert signals == [adapter_module.signal.SIGTERM]
    runtime_cancel_file.unlink()


def test_missing_cancellation_configuration_remains_valid(tmp_path: Path) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )

    _execute(tmp_path, adapter)

    invocation = adapter.last_invocation
    assert invocation is not None
    assert invocation.cancel_file is None


def test_permission_or_transport_denial_fails_before_adapter_call(
    tmp_path: Path,
) -> None:
    denied = tuple(
        item for item in INFERENCE_PERMISSIONS if item != "workspace_read"
    )
    request = _request(
        permissions=InferencePermissionBounds(
            requested=("workspace_read",),
            denied=denied,
        )
    )
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-read",
        payload={"signals": []},
        supports_grants=("workspace_read",),
        requires_transport=True,
    )

    with pytest.raises(ValueError, match="inference_permission_denied:workspace_read"):
        _execute(tmp_path, adapter, request=request)
    assert adapter.build_calls == adapter.run_calls == 0

    with pytest.raises(ValueError, match="model_provider_transport_denied"):
        _execute(
            tmp_path,
            adapter,
            request=request,
            permission_policy=_permission_policy(
                allowed=("workspace_read",),
                allow_model_provider_transport=False,
            ),
        )
    assert adapter.build_calls == adapter.run_calls == 0


def test_binding_executor_model_and_adapter_are_explicit_and_distinct(
    tmp_path: Path,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )

    with pytest.raises(ValueError, match="inference_binding_mismatch"):
        _execute(tmp_path, adapter, request=replace(_request(), binding_ref="other"))
    with pytest.raises(ValueError, match="inference_executor_mismatch"):
        _execute(tmp_path, adapter, request=replace(_request(), executor_ref="other"))
    with pytest.raises(ValueError, match="inference_model_must_be_explicit"):
        _execute(tmp_path, adapter, request=replace(_request(), model=""))
    with pytest.raises(ValueError, match="inference_binding_unavailable"):
        _execute(tmp_path, adapter, binding_available=False)
    with pytest.raises(ValueError, match="inference_executor_not_selected_by_policy"):
        _execute(
            tmp_path,
            adapter,
            permission_policy=replace(
                _permission_policy(),
                executor_ref="other-executor",
            ),
        )
    with pytest.raises(ValueError, match="inference_model_not_selected_by_policy"):
        _execute(
            tmp_path,
            adapter,
            permission_policy=replace(
                _permission_policy(),
                model="other-model",
            ),
        )

    assert adapter.build_calls == adapter.run_calls == 0


def test_inference_uses_shared_execution_identity_without_plan_step_authority(
    tmp_path: Path,
) -> None:
    adapter = _CompatibleFakeAdapter(
        "fake-compatible-a",
        payload={"signals": []},
    )
    result = _execute(tmp_path, adapter)
    invocation = adapter.last_invocation

    assert invocation is not None
    assert result.execution_id == invocation.execution_id
    assert result.execution_id.startswith("execution_")
    assert isinstance(invocation, MechanicalInvocation)
    assert {item.name for item in fields(InferenceInvocation)}.isdisjoint(
        {
            "plan_step",
            "stage",
            "gate",
            "stage_outcome",
            "transition",
            "artifact_approval",
        }
    )
    module_source = inspect.getsource(governed_execution)
    assert "PlanStep" not in module_source
    assert "ContextProvider" not in module_source
    assert "EventStore" not in module_source


def test_lifecycle_plan_step_adapter_and_execution_boundary_remain_intact(
    tmp_path: Path,
) -> None:
    definition = CoderDefinition(
        id="codex",
        adapter="codex-cli",
        command="codex",
    )
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1_000,
        sandbox="read-only",
        timeout_seconds=30,
    )

    invocation = CodexCliAdapter().build_invocation(
        definition,
        step,
        prompt="bounded lifecycle prompt",
        workspace=tmp_path,
    )

    assert isinstance(invocation, CoderInvocation)
    assert invocation.executor == step.executor
    assert invocation.timeout_seconds == step.timeout_seconds
    assert invocation.inherit_ambient_environment is True
    assert "execution_runtime.execute_lifecycle" in inspect.getsource(
        GovernedLifecycleRuntime.advance
    )
    assert "execution_runtime.execute_lifecycle" in inspect.getsource(
        ConfiguredLifecycleRuntime.advance
    )
