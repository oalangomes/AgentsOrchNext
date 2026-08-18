"""Contract-fidelity tests for explicit Slice 0 versioned adapters."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.lifecycle import ExecutionContextEnvelope
from agentsorch.lifecycle_canonical import (
    to_canonical_artifact_contract,
    to_canonical_capability_binding,
    to_canonical_demand_state,
    to_canonical_execution_context_envelope,
    to_canonical_gate_definition,
    to_canonical_gate_evaluation,
    to_canonical_lifecycle_definition,
    to_canonical_stage_definition,
    upcast_canonical_demand_state_v1,
    validate_canonical_contract,
)
from agentsorch.lifecycle_runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.lifecycle_state import CanonicalDemandState, DemandRepository
from tests.harness.builders import (
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
)


def _envelope() -> ExecutionContextEnvelope:
    lifecycle = synthetic_lifecycle()
    return ExecutionContextEnvelope.create(
        demand_id=synthetic_demand().id,
        lifecycle_instance_id="lifecycle-instance-1",
        stage_instance_id="stage-instance-1",
        run_id="run-1",
        base_state_version=3,
        base_state_checksum="state-checksum",
        objective="produce a synthetic artifact",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=lifecycle.stages[0].artifact_contract,
        source_artifact_refs=("source-1",),
    )


def _completed_state(tmp_path: Path) -> tuple[DemandRepository, CanonicalDemandState]:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(tmp_path).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(),
        run_id="run-1",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    return DemandRepository(tmp_path, demand.id), state


def test_execution_context_envelope_adapter_validates_and_requires_execution_id() -> None:
    canonical = to_canonical_execution_context_envelope(
        _envelope(), execution_id="execution-associated-1"
    )

    validate_canonical_contract("execution-context-envelope.schema.json", canonical)
    assert canonical["context_view_ref"].startswith("slice0-context-view://not-materialized/")
    assert canonical["checksum"] == _envelope().checksum
    canonical.pop("execution_id")
    with pytest.raises(ValidationError):
        validate_canonical_contract("execution-context-envelope.schema.json", canonical)


def test_canonical_demand_state_v2_adapter_validates_and_requires_lifecycle_ref(
    tmp_path: Path,
) -> None:
    repository, state = _completed_state(tmp_path)
    events = repository.events.read_all()
    canonical = to_canonical_demand_state(state, last_event_sequence=events[-1].sequence)

    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=2)
    assert canonical["schema_version"] == 2
    assert canonical["artifact_refs"] == [state.artifact_refs[0]["id"]]
    canonical.pop("lifecycle_ref")
    with pytest.raises(ValidationError):
        validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=2)


def test_canonical_demand_state_v1_reader_upcasts_without_changing_v1_meaning(
    tmp_path: Path,
) -> None:
    repository, state = _completed_state(tmp_path)
    v2 = to_canonical_demand_state(
        state, last_event_sequence=repository.events.read_all()[-1].sequence
    )
    v1 = {**v2, "schema_version": 1}

    validate_canonical_contract("canonical-demand-state.schema.json", v1)
    upcast = upcast_canonical_demand_state_v1(v1)

    validate_canonical_contract("canonical-demand-state.schema.json", upcast, version=2)
    assert upcast == v2


def test_failed_terminal_state_is_lossless_in_v2_and_replayable(tmp_path: Path) -> None:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(tmp_path).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(terminal_status="failed"),
        source_artifact=source_artifact(),
        run_id="run-failed",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    repository = DemandRepository(tmp_path, demand.id)
    canonical = to_canonical_demand_state(
        state, last_event_sequence=repository.events.read_all()[-1].sequence
    )

    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=2)
    assert canonical["status"] == "failed"
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "canonical-demand-state.schema.json", {**canonical, "schema_version": 1}
        )
    assert repository.current().demand_status == "failed"
    assert repository.replay().demand_status == "failed"
    assert upcast_canonical_demand_state_v1(canonical) == canonical


def test_running_stage_status_is_lossless_in_v2(tmp_path: Path) -> None:
    repository, state = _completed_state(tmp_path)
    running = replace(
        state,
        demand_status="active",
        stage_instances=(replace(state.stage_instances[0], status="running"),),
    )
    canonical = to_canonical_demand_state(
        running, last_event_sequence=repository.events.read_all()[-1].sequence
    )

    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=2)
    assert canonical["stage_instances"][0]["status"] == "running"
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "canonical-demand-state.schema.json", {**canonical, "schema_version": 1}
        )


def test_artifact_contract_adapter_validates_and_requires_provenance() -> None:
    contract = synthetic_lifecycle().stages[0].artifact_contract
    canonical = to_canonical_artifact_contract(contract)

    validate_canonical_contract("artifact-contract.schema.json", canonical)
    assert str(canonical["payload_schema"]).startswith("artifact-contract://slice0/")
    canonical.pop("provenance_required")
    with pytest.raises(ValidationError):
        validate_canonical_contract("artifact-contract.schema.json", canonical)


def test_gate_evaluation_adapter_validates_and_requires_reason_codes(tmp_path: Path) -> None:
    repository, state = _completed_state(tmp_path)
    gate_event = next(
        event for event in repository.events.read_all() if event.type == "gate.evaluated"
    )
    canonical = to_canonical_gate_evaluation(
        state.gate_evaluations[0],
        demand_id=state.demand_id,
        state_version=gate_event.state_version,
    )

    validate_canonical_contract("gate-evaluation.schema.json", canonical)
    assert canonical["evaluated_input_refs"] == [
        state.gate_evaluations[0].artifact_id,
        state.gate_evaluations[0].validation_report_id,
    ]
    canonical.pop("reason_codes")
    with pytest.raises(ValidationError):
        validate_canonical_contract("gate-evaluation.schema.json", canonical)


def test_lifecycle_definition_adapter_validates_and_requires_entry_stage() -> None:
    lifecycle = synthetic_lifecycle()
    canonical = to_canonical_lifecycle_definition(lifecycle)

    validate_canonical_contract("lifecycle-definition.schema.json", canonical)
    assert canonical["entry_stage"] == lifecycle.stages[0].id
    canonical.pop("entry_stage")
    with pytest.raises(ValidationError):
        validate_canonical_contract("lifecycle-definition.schema.json", canonical)


def test_stage_definition_adapter_validates_and_requires_role_profile_ref() -> None:
    stage = synthetic_lifecycle().stages[0]
    canonical = to_canonical_stage_definition(stage)

    validate_canonical_contract("stage-definition.schema.json", canonical)
    assert str(canonical["role_profile_ref"]).startswith("slice0-role-profile://not-materialized/")
    assert str(canonical["execution_policy_ref"]).startswith(
        "slice0-execution-policy://not-materialized/"
    )
    canonical.pop("role_profile_ref")
    with pytest.raises(ValidationError):
        validate_canonical_contract("stage-definition.schema.json", canonical)


def test_gate_definition_adapter_validates_and_requires_aggregation() -> None:
    gate = synthetic_lifecycle().stages[0].gate
    canonical = to_canonical_gate_definition(gate)

    validate_canonical_contract("gate-definition.schema.json", canonical)
    assert str(canonical["input_refs"][0]).startswith(
        "slice0-validation-report://not-materialized/"
    )
    canonical.pop("aggregation")
    with pytest.raises(ValidationError):
        validate_canonical_contract("gate-definition.schema.json", canonical)


def test_capability_binding_adapter_validates_and_requires_availability_probe() -> None:
    binding = synthetic_binding()
    canonical = to_canonical_capability_binding(binding)

    validate_canonical_contract("capability-binding.schema.json", canonical)
    assert canonical["implementation_kind"] == "fake_executor"
    assert canonical["availability_probe"] == "slice0://deterministic-fake-executor"
    canonical.pop("availability_probe")
    with pytest.raises(ValidationError):
        validate_canonical_contract("capability-binding.schema.json", canonical)


def test_slice0_runtime_has_no_reference_pack_hardcoding() -> None:
    root = Path(__file__).parents[1]
    runtime_files = (
        root / "src" / "agentsorch" / "lifecycle.py",
        root / "src" / "agentsorch" / "lifecycle_runtime.py",
        root / "src" / "agentsorch" / "lifecycle_state.py",
        root / "src" / "agentsorch" / "lifecycle_canonical.py",
    )
    prohibited_terms = (
        "solution-definition",
        "productbreakdown",
        "developer",
        "sap",
        "solr",
    )

    runtime_text = "\n".join(path.read_text(encoding="utf-8").lower() for path in runtime_files)

    assert all(term not in runtime_text for term in prohibited_terms)


def test_canonical_adapters_reject_missing_context_and_unsupported_runtime_statuses(
    tmp_path: Path,
) -> None:
    envelope = _envelope()
    repository, state = _completed_state(tmp_path)
    last_event_sequence = repository.events.read_all()[-1].sequence

    with pytest.raises(ValueError, match="unknown canonical schema"):
        validate_canonical_contract("not-a-schema.json", {})
    with pytest.raises(ValueError, match="execution id"):
        to_canonical_execution_context_envelope(envelope, execution_id="")
    with pytest.raises(ValueError, match="last event sequence"):
        to_canonical_demand_state(state, last_event_sequence=-1)
    with pytest.raises(ValueError, match="state version"):
        to_canonical_gate_evaluation(
            state.gate_evaluations[0],
            demand_id=state.demand_id,
            state_version=-1,
        )
    with pytest.raises(ValueError, match="stage status"):
        to_canonical_demand_state(
            replace(
                state,
                stage_instances=(replace(state.stage_instances[0], status="planned"),),
            ),
            last_event_sequence=last_event_sequence,
        )
