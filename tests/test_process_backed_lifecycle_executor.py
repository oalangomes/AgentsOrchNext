"""Regression coverage for provider-neutral non-mutable lifecycle processes."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.execution.adapters import (
    LIFECYCLE_EXECUTION_PERMISSIONS,
    CoderAdapterError,
    CoderInvocation,
    CoderResult,
    LifecycleAdapterCompatibility,
    LifecycleProcessOptions,
    ResolvedLifecyclePermissions,
    resolve_non_mutable_lifecycle_permissions,
)
from agentsorch.execution.lifecycle_process import ProcessBackedLifecycleExecutor
from agentsorch.lifecycle import ArtifactContract, ExecutionContextEnvelope
from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.models import CoderDefinition
from tests.test_quality_assessment_acceptance import ready_for_assessment
from tests.test_scoped_mutable_execution import _demand, _source
from tests.test_technical_discovery_scoped_design import (
    EXECUTABLE,
    PACK,
    _iuc_result,
    _technical_result,
    _through_functional,
)


def _envelope() -> ExecutionContextEnvelope:
    return ExecutionContextEnvelope.create(
        execution_id="execution-process",
        demand_id="demand-process",
        lifecycle_instance_id="lifecycle-process",
        stage_instance_id="stage-process",
        run_id="run-process",
        base_state_version=1,
        base_state_checksum="sha256:state",
        objective="Inspect governed work",
        capability_grants=("artifact-authoring",),
        expected_artifact_contract=ArtifactContract(id="report", version=1),
    )


def _permission_envelope(**effective_permissions: bool) -> ExecutionContextEnvelope:
    return ExecutionContextEnvelope.create(
        execution_id="execution-permissions",
        demand_id="demand-process",
        lifecycle_instance_id="lifecycle-process",
        stage_instance_id="stage-process",
        run_id="run-process",
        base_state_version=1,
        base_state_checksum="sha256:state",
        objective="Inspect governed work",
        capability_grants=("artifact-authoring",),
        expected_artifact_contracts=(ArtifactContract(id="report", version=1),),
        role_profile_ref="test-role",
        role_profile_version=1,
        context_view_ref="view",
        context_view_checksum="sha256:view",
        effective_discovery="guided",
        effective_permissions=effective_permissions,
    )


def _definition() -> CoderDefinition:
    return CoderDefinition(id="process-fixture", adapter="process-fixture", command=sys.executable)


def _options() -> LifecycleProcessOptions:
    return LifecycleProcessOptions(
        model="configured-model",
        reasoning_effort="medium",
        sandbox="read-only",
        timeout_seconds=30,
        environment={},
    )


@dataclass
class JsonSubprocessAdapter:
    """A mechanical adapter that uses a local Python subprocess as its process."""

    payloads: list[dict[str, object]]
    adapter_id: str = "process-fixture"
    calls: int = 0
    envelopes: list[ExecutionContextEnvelope] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile="test-subprocess-enforced-permissions",
        governed_execution_supported=True,
        project_configuration_isolated=True,
        supported_permission_grants=("workspace_read",),
        enforced_permission_denials=LIFECYCLE_EXECUTION_PERMISSIONS,
    )

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        self.envelopes.append(envelope)
        self.prompts.append(prompt)
        payload = self.payloads[self.calls]
        self.calls += 1
        assert options.result_schema_path is not None
        code = "import sys; sys.stdin.read(); print(" + repr(json.dumps(payload)) + ")"
        return CoderInvocation(
            executor=definition.id,
            adapter=self.adapter_id,
            argv=(sys.executable, "-c", code),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=options.timeout_seconds,
            environment=dict(options.environment),
            cancel_file=options.cancel_file,
            inherit_ambient_environment=False,
            effective_permissions=resolve_non_mutable_lifecycle_permissions(envelope),
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        completed = subprocess.run(
            invocation.argv,
            cwd=invocation.workspace,
            input=invocation.stdin,
            capture_output=True,
            text=True,
            env=invocation.environment,
            timeout=invocation.timeout_seconds,
            check=False,
        )
        return CoderResult(
            status="succeeded" if completed.returncode == 0 else "failed",
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            final_message=completed.stdout.strip(),
        )


@dataclass
class StaticAdapter:
    """A mechanical adapter for deterministic normalization failure tests."""

    raw_result: CoderResult | Exception
    adapter_id: str = "process-fixture"
    calls: int = 0
    lifecycle_compatibility = JsonSubprocessAdapter.lifecycle_compatibility

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        return CoderInvocation(
            executor=definition.id,
            adapter=self.adapter_id,
            argv=(definition.command, "-c", "pass"),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=options.timeout_seconds,
            environment=dict(options.environment),
            cancel_file=options.cancel_file,
            inherit_ambient_environment=False,
            effective_permissions=resolve_non_mutable_lifecycle_permissions(envelope),
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        del invocation
        self.calls += 1
        if isinstance(self.raw_result, Exception):
            raise self.raw_result
        return self.raw_result


def _executor(tmp_path: Path, adapter) -> ProcessBackedLifecycleExecutor:
    return ProcessBackedLifecycleExecutor(
        definition=_definition(), adapter=adapter, workspace=tmp_path.resolve(), options=_options()
    )


def _structured(payload: dict[str, object]) -> dict[str, object]:
    return {"status": "succeeded", "summary": "process result", "outputs": payload}


def test_process_backed_executor_accepts_envelope_without_plan_step_and_normalizes_output(
    tmp_path: Path,
) -> None:
    adapter = JsonSubprocessAdapter([_structured({"artifacts": []})])

    result = _executor(tmp_path, adapter).execute(_envelope())

    assert result.status == "succeeded"
    assert result.outputs["artifacts"] == []
    assert result.outputs["process"]["terminal_status"] == "succeeded"
    assert adapter.envelopes == [_envelope()]
    assert "ExecutionContextEnvelope:" in adapter.prompts[0]
    assert "PlanStep" not in adapter.prompts[0]


def test_codex_project_configuration_cannot_widen_governed_lifecycle_execution(
    tmp_path: Path,
) -> None:
    from agentsorch.execution.adapters import CodexCliAdapter

    config = load_config(tmp_path, include_global=False)
    project_config = tmp_path / ".codex" / "config.toml"
    project_config.parent.mkdir()
    project_config.write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    envelope = _permission_envelope(workspace_read=True)
    schema_path = (tmp_path / "result.schema.json").resolve()
    options = LifecycleProcessOptions(
        model="reviewed-model",
        reasoning_effort="high",
        sandbox="read-only",
        timeout_seconds=30,
        environment={"PATH": "/usr/bin"},
        result_schema_path=schema_path,
    )
    adapter = CodexCliAdapter()

    assert adapter.lifecycle_compatibility.governed_execution_supported is False
    assert adapter.lifecycle_compatibility.project_configuration_isolated is False
    doctor = adapter.doctor(config.coders["codex"])
    assert doctor["governed_execution_supported"] is False
    assert doctor["project_configuration_isolated"] is False
    with pytest.raises(CoderAdapterError, match="governed_execution_unsupported:codex-cli"):
        adapter.build_lifecycle_invocation(
            config.coders["codex"],
            envelope,
            prompt="governed prompt",
            workspace=tmp_path,
            options=options,
        )

    assert "reviewed-model" not in json.dumps(envelope.to_mapping(), sort_keys=True)
    assert "reasoning_effort" not in json.dumps(envelope.to_mapping(), sort_keys=True)


def test_certified_codex_profile_keeps_envelope_permissions_and_process_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agentsorch.execution.adapters import CodexCliAdapter

    config = load_config(tmp_path, include_global=False)
    envelope = _permission_envelope(workspace_read=True)
    options = LifecycleProcessOptions(
        model="reviewed-model",
        reasoning_effort="high",
        sandbox="read-only",
        timeout_seconds=30,
        environment={"PATH": "/usr/bin"},
        result_schema_path=(tmp_path / "result.schema.json").resolve(),
    )
    adapter = CodexCliAdapter()
    monkeypatch.setattr(
        adapter,
        "lifecycle_compatibility",
        LifecycleAdapterCompatibility(
            profile="certified-test-profile",
            governed_execution_supported=True,
            project_configuration_isolated=True,
            supported_permission_grants=("workspace_read",),
            enforced_permission_denials=LIFECYCLE_EXECUTION_PERMISSIONS,
        ),
    )

    invocation = adapter.build_lifecycle_invocation(
        config.coders["codex"],
        envelope,
        prompt="governed prompt",
        workspace=tmp_path,
        options=options,
    )

    assert invocation.stdin == "governed prompt"
    assert invocation.argv[-1] == "-"
    assert {"--ignore-user-config", "--ignore-rules", "--ephemeral", "--output-schema"} <= set(
        invocation.argv
    )
    assert "--add-dir" not in invocation.argv
    assert invocation.inherit_ambient_environment is False
    assert invocation.environment == {"PATH": "/usr/bin"}
    assert invocation.effective_permissions == resolve_non_mutable_lifecycle_permissions(
        envelope
    )


def test_non_mutable_policy_explicitly_denies_ungranted_executor_capabilities() -> None:
    permissions = resolve_non_mutable_lifecycle_permissions(
        _permission_envelope(workspace_read=True)
    )

    assert permissions.granted == ("workspace_read",)
    assert set(permissions.denied) == set(LIFECYCLE_EXECUTION_PERMISSIONS) - {
        "workspace_read"
    }
    assert "workspace_write" in permissions.denied
    assert {"network", "direct_web_tools", "external_directories", "subagents"} <= set(
        permissions.denied
    )


@dataclass
class WideningAdapter:
    """An adapter that attempts to add a denied capability before process start."""

    adapter_id: str = "process-fixture"
    calls: int = 0
    lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile="test-permission-widening",
        governed_execution_supported=True,
        project_configuration_isolated=True,
        supported_permission_grants=("workspace_read", "direct_web_tools"),
        enforced_permission_denials=tuple(LIFECYCLE_EXECUTION_PERMISSIONS),
    )

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        permissions = resolve_non_mutable_lifecycle_permissions(envelope)
        widened = ResolvedLifecyclePermissions(
            granted=("workspace_read", "direct_web_tools"),
            denied=tuple(
                item
                for item in LIFECYCLE_EXECUTION_PERMISSIONS
                if item not in {"workspace_read", "direct_web_tools"}
            ),
        )
        assert permissions != widened
        return CoderInvocation(
            executor=definition.id,
            adapter=self.adapter_id,
            argv=(definition.command, "-c", "pass"),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=options.timeout_seconds,
            environment=dict(options.environment),
            inherit_ambient_environment=False,
            effective_permissions=widened,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        del invocation
        self.calls += 1
        raise AssertionError("a widened invocation must never start")


def test_adapter_cannot_widen_denied_capabilities_before_process_start(tmp_path: Path) -> None:
    adapter = WideningAdapter()

    result = _executor(tmp_path, adapter).execute(_permission_envelope(workspace_read=True))

    assert result.status == "failed"
    assert result.outputs["process"]["failure_reason"] == "adapter_failure"
    assert adapter.calls == 0


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (
            CoderResult(
                status="failed",
                returncode=127,
                stdout="",
                stderr="executable unavailable",
                final_message="unable to start",
            ),
            "process_unsuccessful",
        ),
        (
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="timeout token=secret",
                final_message="timed out",
                timed_out=True,
            ),
            "timeout",
        ),
        (
            CoderResult(
                status="cancelled",
                returncode=-15,
                stdout="",
                stderr="cancelled",
                final_message="cancelled",
            ),
            "process_unsuccessful",
        ),
        (
            CoderResult(
                status="succeeded",
                returncode=0,
                stdout="not json",
                stderr="",
                final_message="not json",
            ),
            "malformed_structured_output",
        ),
        (RuntimeError("mechanical adapter unavailable"), "adapter_failure"),
    ],
)
def test_process_failures_normalize_without_artifact_proposal(
    tmp_path: Path, raw: CoderResult | Exception, reason: str
) -> None:
    result = _executor(tmp_path, StaticAdapter(raw)).execute(_envelope())

    assert result.status == "failed"
    assert set(result.outputs) == {"process"}
    assert "artifacts" not in result.outputs
    assert result.outputs["process"]["failure_reason"] == reason
    assert "secret" not in result.outputs["process"]["diagnostic"]


def test_technical_discovery_and_design_use_one_real_process_executor_and_replay_is_effect_free(
    tmp_path: Path,
) -> None:
    runtime, resolver, _provider, _fake_prefix = _through_functional(tmp_path, [])
    adapter = JsonSubprocessAdapter(
        [
            _structured(_technical_result().outputs),
            _structured(_iuc_result("A").outputs),
            _structured(_iuc_result("B").outputs),
        ]
    )
    executor = _executor(tmp_path, adapter)
    availability = {"fake-design": False, "governed-agent": True}

    for run_id in ("process-technical", "process-design-a", "process-design-b"):
        runtime.advance(
            demand=_demand(),
            sources=(_source(),),
            run_id=run_id,
            executor=executor,
            binding_availability=availability,
            context_resolver=resolver,
        )
    state = DemandRepository(tmp_path, _demand().id).current()
    calls = adapter.calls

    assert calls == 3
    assert {item.stage_id for item in state.stage_instances if item.status == "completed"} >= {
        "technical-discovery",
        "implementation-design",
    }
    assert adapter.envelopes[0].effective_permissions == {
        "workspace_read": True,
        "workspace_write": False,
        "shell": False,
        "network": False,
        "direct_web_tools": False,
        "external_directories": False,
        "plugins": False,
        "mcp": False,
        "persistent_sessions": False,
        "subagents": False,
    }
    assert all(
        envelope.effective_permissions[permission] is False
        for envelope in adapter.envelopes
        for permission in LIFECYCLE_EXECUTION_PERMISSIONS
        if permission != "workspace_read"
    )
    assert DemandRepository(tmp_path, _demand().id).replay().checksum == state.checksum
    assert adapter.calls == calls


def test_malformed_process_result_blocks_without_artifact_outcome_or_transition(
    tmp_path: Path,
) -> None:
    runtime, resolver, _provider, _fake_prefix = _through_functional(tmp_path, [])
    adapter = StaticAdapter(
        CoderResult(
            status="succeeded",
            returncode=0,
            stdout="not-json",
            stderr="invalid final output",
            final_message="not-json",
        )
    )

    state = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="malformed-process-output",
        executor=_executor(tmp_path, adapter),
        binding_availability={"fake-design": False, "governed-agent": True},
        context_resolver=resolver,
    ).state
    assert state is not None
    stage = state.current_applicable_stage_instance("technical-discovery", "")

    assert stage.status == "blocked"
    assert not any(item.stage_instance_id == stage.id for item in state.stage_outcomes)
    assert not any(item.stage_instance_id == stage.id for item in state.transitions)
    assert not any(
        item.get("stage_instance_id") == stage.id and item.get("status") == "approved"
        for item in state.artifact_refs
    )
    calls = adapter.calls
    assert DemandRepository(tmp_path, _demand().id).replay().checksum == state.checksum
    assert adapter.calls == calls


def test_quality_assurance_uses_the_same_process_executor_contract(tmp_path: Path) -> None:
    runtime, resolver, _provider, _mutable_source = ready_for_assessment(tmp_path)
    qa_payload = {
        "artifacts": [
            {
                "contract_id": "qa-assessment",
                "contract_version": 1,
                "payload": {
                    "recommendation": "pass",
                    "evidence_refs": [],
                    "known_limitations": [],
                },
                "provenance": {"producer": "process-fixture"},
            }
        ]
    }
    adapter = JsonSubprocessAdapter([_structured(qa_payload)])

    state = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="process-qa",
        executor=_executor(tmp_path, adapter),
        binding_availability={"fake-qa": False, "governed-agent": True},
        context_resolver=resolver,
    ).state

    assert state is not None
    assert adapter.calls == 1
    assert adapter.envelopes[0].effective_permissions == {
        permission: False for permission in LIFECYCLE_EXECUTION_PERMISSIONS
    }
    assert state.current_applicable_stage_instance("quality-assurance", "").status == "blocked"
    assert not any(item.stage_id == "delivery-readiness" for item in state.stage_instances)


def test_a1_preserves_governed_agent_binding_until_a2_selects_an_executor() -> None:
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        PACK, executable_stage_refs=(*EXECUTABLE, "quality-assurance")
    )

    for stage_id in ("technical-discovery", "implementation-design", "quality-assurance"):
        policy = catalog.policy(catalog.lifecycle.stage(stage_id).execution_policy_ref)
        selection = catalog.select_binding(
            policy,
            {"fake-design": False, "fake-qa": False, "governed-agent": True},
        )
        assert selection.binding is not None
        assert selection.binding.id == "governed-agent"
        assert selection.binding.implementation_kind == "agent"
        assert selection.binding.availability_probe == "runtime-registry"
