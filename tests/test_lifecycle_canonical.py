"""Contract-fidelity tests for lossless, versioned Slice 0 projections."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError
import agentsorch.lifecycle.runtime as lifecycle_runtime_module

from agentsorch.lifecycle import ExecutionContextEnvelope, SourceArtifact, StageDefinition
from agentsorch.lifecycle.canonical import (
    from_canonical_artifact_contract,
    from_canonical_capability_binding,
    from_canonical_demand_state,
    from_canonical_execution_context_envelope,
    from_canonical_gate_definition,
    from_canonical_stage_definition,
    read_canonical_execution_context_envelope,
    read_canonical_stage_definition,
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
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository
from agentsorch.state import StateConflictError
from tests.harness.builders import (
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
    synthetic_resolution_registry,
)


FIXTURES = Path(__file__).parent / "fixtures"


def _envelope() -> ExecutionContextEnvelope:
    lifecycle = synthetic_lifecycle()
    return ExecutionContextEnvelope.create(
        execution_id="execution-associated-1",
        demand_id=synthetic_demand().id,
        lifecycle_instance_id="lifecycle-instance-1",
        stage_instance_id="stage-instance-1",
        run_id="run-1",
        base_state_version=3,
        base_state_checksum="state-checksum",
        objective="produce a synthetic artifact",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=synthetic_resolution_registry().resolve(
            lifecycle.stages[0]
        ).artifact_contract,
        source_artifact_refs=("source-1",),
    )


def _completed_state(tmp_path: Path) -> tuple[DemandRepository, CanonicalDemandState]:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(
        tmp_path, resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(),
        run_id="run-1",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    return DemandRepository(tmp_path, demand.id), state


def test_artifact_contract_v1_is_resolvable_lossless_and_contract_checked() -> None:
    contract = synthetic_resolution_registry().resolve(
        synthetic_lifecycle().stages[0]
    ).artifact_contract
    canonical = to_canonical_artifact_contract(contract)

    validate_canonical_contract("artifact-contract.schema.json", canonical)
    assert (Path(__file__).parents[1] / str(canonical["payload_schema"])).is_file()
    assert to_canonical_artifact_contract(from_canonical_artifact_contract(canonical)) == canonical
    canonical.pop("provenance_required")
    with pytest.raises(ValidationError):
        validate_canonical_contract("artifact-contract.schema.json", canonical)


def test_gate_definition_v1_is_lossless_and_contract_checked() -> None:
    gate = synthetic_resolution_registry().resolve(
        synthetic_lifecycle().stages[0]
    ).gate
    canonical = to_canonical_gate_definition(gate)

    validate_canonical_contract("gate-definition.schema.json", canonical)
    assert canonical["input_refs"] == ["artifact", "validation-report"]
    assert to_canonical_gate_definition(from_canonical_gate_definition(canonical)) == canonical
    canonical.pop("aggregation")
    with pytest.raises(ValidationError):
        validate_canonical_contract("gate-definition.schema.json", canonical)


def test_capability_binding_v1_is_lossless_and_contract_checked() -> None:
    binding = synthetic_binding()
    canonical = to_canonical_capability_binding(binding)

    validate_canonical_contract("capability-binding.schema.json", canonical)
    assert canonical["availability_probe"] == binding.availability_probe
    assert to_canonical_capability_binding(from_canonical_capability_binding(canonical)) == canonical
    canonical.pop("availability_probe")
    with pytest.raises(ValidationError):
        validate_canonical_contract("capability-binding.schema.json", canonical)


def test_stage_definition_v1_is_collection_shaped_and_contract_checked() -> None:
    stage = synthetic_lifecycle().stages[0]
    canonical = to_canonical_stage_definition(stage)

    validate_canonical_contract("stage-definition.schema.json", canonical)
    assert isinstance(canonical["outputs"], list)
    assert isinstance(canonical["completion_gate_refs"], list)
    assert to_canonical_stage_definition(from_canonical_stage_definition(canonical)) == canonical
    canonical.pop("outputs")
    with pytest.raises(ValidationError):
        validate_canonical_contract("stage-definition.schema.json", canonical)


def test_stage_definition_v1_round_trip_preserves_fan_out_declarations() -> None:
    mapping = {
        "schema_version": 1,
        "id": "generic-fan-out-stage",
        "role_profile_ref": "technical-lead",
        "execution_policy_ref": "technical-lead-default",
        "required_inputs": ["technical-discovery@1"],
        "optional_inputs": ["bdd-specification@1"],
        "outputs": ["implementation-unit-context@1"],
        "completion_gate_refs": ["implementation-unit-ready"],
        "allowed_outcomes": ["completed", "functional_gap", "architecture_gap"],
        "fan_out_by": "implementation_units",
        "join": "all",
    }

    stage = StageDefinition.from_mapping(mapping)

    assert stage.fan_out_by == "implementation_units"
    assert stage.join == "all"
    assert stage.to_mapping()["fan_out_by"] == "implementation_units"
    assert stage.to_mapping()["join"] == "all"
    assert to_canonical_stage_definition(stage) == mapping
    assert from_canonical_stage_definition(mapping) == stage


def test_stage_definition_v1_without_fan_out_does_not_invent_declarations() -> None:
    mapping = {
        "schema_version": 1,
        "id": "historical-stage",
        "role_profile_ref": "historical-role",
        "execution_policy_ref": "historical-policy",
        "outputs": ["historical-output"],
        "completion_gate_refs": ["historical-gate"],
        "allowed_outcomes": ["completed"],
    }

    stage = StageDefinition.from_mapping(mapping)

    assert stage.fan_out_by is None
    assert stage.join is None
    assert "fan_out_by" not in stage.to_mapping()
    assert "join" not in stage.to_mapping()
    canonical = to_canonical_stage_definition(stage)
    assert "fan_out_by" not in canonical
    assert "join" not in canonical


def test_stage_definition_v1_fan_out_changes_lifecycle_checksum() -> None:
    baseline = synthetic_lifecycle()
    with_fan_out = replace(
        baseline,
        stages=(
            replace(
                baseline.stages[0],
                fan_out_by="implementation_units",
                join="all",
            ),
        ),
    )

    assert baseline.to_mapping() != with_fan_out.to_mapping()
    assert baseline.checksum != with_fan_out.checksum


def _stage_v5(**overrides: object) -> StageDefinition:
    values: dict[str, object] = {
        "schema_version": 5,
        "id": "generic-future-design",
        "role_profile_ref": "technical-lead@1",
        "execution_policy_ref": "technical-lead-default",
        "required_inputs": ["technical-discovery@1"],
        "optional_inputs": ["bdd-specification@1"],
        "outputs": ["implementation-unit-context@1"],
        "output_contracts": [
            {"contract_ref": "implementation-unit-context@1", "cardinality": "singleton"}
        ],
        "completion_gate_refs": ["implementation-unit-ready"],
        "outcome_gate_refs": {
            "functional_gap": ["functional-gap-valid"],
            "architecture_gap": ["architecture-gap-valid"],
        },
        "allowed_outcomes": ["completed", "functional_gap", "architecture_gap"],
        "max_correction_attempts": 2,
        "context_need_kinds": ["architecture", "source", "dependencies"],
    }
    values.update(overrides)
    return StageDefinition.from_mapping(values)


def test_stage_definition_v5_modern_shape_round_trips_with_optional_fan_out() -> None:
    without_fan_out = _stage_v5()
    with_fan_out = _stage_v5(fan_out_by="implementation_units", join="all")

    for stage in (without_fan_out, with_fan_out):
        mapping = to_canonical_stage_definition(stage)
        validate_canonical_contract("stage-definition.schema.json", mapping, version=5)
        assert from_canonical_stage_definition(mapping).to_mapping() == mapping
        assert read_canonical_stage_definition(mapping) == mapping
        assert mapping["role_profile_ref"] == "technical-lead@1"
        assert mapping["output_contracts"] == [
            {"contract_ref": "implementation-unit-context@1", "cardinality": "singleton"}
        ]
        assert mapping["outcome_gate_refs"] == {
            "functional_gap": ["functional-gap-valid"],
            "architecture_gap": ["architecture-gap-valid"],
        }
        assert mapping["max_correction_attempts"] == 2
        assert mapping["context_need_kinds"] == ["architecture", "source", "dependencies"]

    assert "fan_out_by" not in without_fan_out.to_mapping()
    assert "join" not in without_fan_out.to_mapping()
    assert with_fan_out.fan_out_by == "implementation_units"
    assert with_fan_out.join == "all"


def test_stage_definition_v5_fan_out_and_join_each_change_lifecycle_checksum() -> None:
    original = synthetic_lifecycle()
    stage = replace(
        _stage_v5(),
        id=original.stages[0].id,
        allowed_outcomes=original.stages[0].allowed_outcomes,
        outcome_gate_refs={},
    )
    baseline = replace(original, stages=(stage,))
    fan_out = replace(baseline, stages=(replace(stage, fan_out_by="implementation_units"),))
    joined = replace(baseline, stages=(replace(stage, join="all"),))

    assert len({baseline.checksum, fan_out.checksum, joined.checksum}) == 3


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"role_profile_ref": "technical-lead"}, "versioned role_profile_ref"),
        ({"fan_out_by": "artifacts"}, "fan_out_by"),
        ({"join": "any"}, "join"),
        (
            {"allowed_outcomes": ["completed", "needs_revision"], "outcome_gate_refs": {}},
            "not StageOutcomes",
        ),
        (
            {"allowed_outcomes": ["completed", "blocked"], "outcome_gate_refs": {}},
            "not StageOutcomes",
        ),
    ],
)
def test_stage_definition_v5_rejects_invalid_modern_or_fan_out_semantics(
    override: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _stage_v5(**override)


@pytest.mark.parametrize("schema_version", [1, 2, 3, 4])
def test_stage_definition_prior_versions_remain_lossless(schema_version: int) -> None:
    if schema_version == 1:
        stage = synthetic_lifecycle().stages[0]
    else:
        stage = _stage_v5()
        stage = replace(
            stage,
            schema_version=schema_version,
            fan_out_by=None,
            join=None,
            context_need_kinds=() if schema_version == 2 else stage.context_need_kinds,
            outcome_gate_refs={} if schema_version < 4 else stage.outcome_gate_refs,
        )

    mapping = to_canonical_stage_definition(stage)
    assert to_canonical_stage_definition(from_canonical_stage_definition(mapping)) == mapping
    assert read_canonical_stage_definition(mapping) == mapping


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [("fan_out_by", "artifacts"), ("join", "any")],
)
def test_stage_definition_v1_rejects_values_outside_frozen_schema_enums(
    field: str, invalid_value: str
) -> None:
    mapping = {
        "schema_version": 1,
        "id": "invalid-fan-out-stage",
        "role_profile_ref": "role",
        "execution_policy_ref": "policy",
        "outputs": ["output"],
        "completion_gate_refs": ["gate"],
        "allowed_outcomes": ["completed"],
        field: invalid_value,
    }

    with pytest.raises(ValueError, match=field):
        StageDefinition.from_mapping(mapping)
    with pytest.raises(ValidationError):
        validate_canonical_contract("stage-definition.schema.json", mapping)


@pytest.mark.parametrize("schema_version", [2, 3, 4])
def test_later_stage_definition_versions_reject_v1_fan_out_declarations(
    schema_version: int,
) -> None:
    mapping: dict[str, object] = {
        "schema_version": schema_version,
        "id": "later-stage",
        "role_profile_ref": "later-role@1",
        "execution_policy_ref": "later-policy",
        "outputs": ["later-output@1"],
        "output_contracts": [
            {"contract_ref": "later-output@1", "cardinality": "singleton"}
        ],
        "completion_gate_refs": ["later-gate"],
        "allowed_outcomes": ["completed"],
        "max_correction_attempts": 1,
        "fan_out_by": "implementation_units",
        "join": "all",
    }
    if schema_version >= 3:
        mapping["context_need_kinds"] = []
    if schema_version == 4:
        mapping["outcome_gate_refs"] = {}

    with pytest.raises(ValueError, match="unknown StageDefinition fields"):
        StageDefinition.from_mapping(mapping)
    native_stage = StageDefinition.from_mapping(
        {key: value for key, value in mapping.items() if key not in {"fan_out_by", "join"}}
    )
    with pytest.raises(ValueError, match="v1 fan-out declarations"):
        replace(native_stage, fan_out_by="implementation_units", join="all")
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "stage-definition.schema.json", mapping, version=schema_version
        )


def test_stage_definition_keeps_slice0_resolution_out_of_canonical_contract() -> None:
    stage = synthetic_lifecycle().stages[0]
    canonical = to_canonical_stage_definition(stage)

    assert set(canonical) == {
        "schema_version",
        "id",
        "role_profile_ref",
        "execution_policy_ref",
        "required_inputs",
        "optional_inputs",
        "outputs",
        "completion_gate_refs",
        "allowed_outcomes",
    }
    assert not {
        "purpose",
        "required_capability",
        "artifact_contract",
        "gate",
        "successful_outcome",
    } & canonical.keys()
    assert synthetic_resolution_registry().resolve(stage).stage_ref == stage.id


def test_stage_definition_requires_explicit_foundation_references() -> None:
    with pytest.raises(ValueError, match="requires role and policy refs"):
        StageDefinition(
            id="stage-without-foundations",
            outputs=("artifact@1",),
            completion_gate_refs=("gate",),
            allowed_outcomes=("completed",),
        )


def test_frozen_v1_stage_is_read_without_fabricating_later_foundations() -> None:
    frozen_v1 = {
        "schema_version": 1,
        "id": "legacy-stage",
        "role_profile_ref": "role-profile-legacy",
        "execution_policy_ref": "policy-legacy",
        "outputs": ["artifact-contract-legacy"],
        "completion_gate_refs": ["gate-legacy"],
        "allowed_outcomes": ["completed"],
    }

    assert read_canonical_stage_definition(frozen_v1) == frozen_v1


def test_envelope_v2_round_trips_and_v1_is_read_losslessly() -> None:
    canonical = to_canonical_execution_context_envelope(_envelope())

    validate_canonical_contract("execution-context-envelope.schema.json", canonical, version=2)
    assert "context_view_ref" not in canonical
    assert from_canonical_execution_context_envelope(canonical) == _envelope()
    canonical.pop("execution_id")
    with pytest.raises(ValidationError):
        validate_canonical_contract("execution-context-envelope.schema.json", canonical, version=2)

    frozen_v1 = {
        "schema_version": 1,
        "demand_id": "demand-legacy",
        "run_id": "run-legacy",
        "execution_id": "execution-legacy",
        "stage_instance_id": "stage-legacy",
        "state_version": 4,
        "context_view_ref": "context-legacy",
        "input_artifact_refs": ["artifact-legacy"],
        "capability_requirements": ["inspect"],
        "checksum": "sha256:legacy-envelope",
    }
    upcast = read_canonical_execution_context_envelope(frozen_v1)
    validate_canonical_contract("execution-context-envelope.schema.json", upcast, version=2)
    assert upcast["legacy_v1"] == frozen_v1


def test_demand_state_v3_round_trips_all_slice0_references_and_requires_them(
    tmp_path: Path,
) -> None:
    repository, state = _completed_state(tmp_path)
    canonical = to_canonical_demand_state(
        state, last_event_sequence=repository.events.read_all()[-1].sequence
    )

    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=3)
    restored = from_canonical_demand_state(canonical)
    assert restored.to_mapping() == state.to_mapping()
    assert canonical["execution_refs"] == list(state.execution_refs)
    assert canonical["artifact_refs"] == list(state.artifact_refs)
    assert canonical["validation_refs"] == list(state.validation_refs)
    assert canonical["gate_evaluations"] == [item.to_mapping() for item in state.gate_evaluations]
    assert canonical["transitions"] == [item.to_mapping() for item in state.transitions]
    canonical.pop("execution_refs")
    with pytest.raises(ValidationError):
        validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=3)


def test_demand_state_v3_uses_the_exact_canonical_status_sets(tmp_path: Path) -> None:
    repository, state = _completed_state(tmp_path)
    canonical = to_canonical_demand_state(
        state, last_event_sequence=repository.events.read_all()[-1].sequence
    )
    failed = {
        **canonical,
        "status": "failed",
        "stage_instances": [
            {**canonical["stage_instances"][0], "status": "running"}
        ],
    }

    validate_canonical_contract("canonical-demand-state.schema.json", failed, version=3)
    assert failed["status"] == "failed"
    assert failed["stage_instances"][0]["status"] == "running"
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "canonical-demand-state.schema.json", {**failed, "status": "blocked"}, version=3
        )
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "canonical-demand-state.schema.json",
            {
                **failed,
                "stage_instances": [
                    {**failed["stage_instances"][0], "status": "active"}
                ],
            },
            version=3,
        )


def test_frozen_v1_demand_fixture_upcasts_without_changing_its_semantics() -> None:
    frozen_v1 = json.loads(
        (FIXTURES / "canonical-demand-state-v1.json").read_text(encoding="utf-8")
    )
    original = json.dumps(frozen_v1, sort_keys=True)

    validate_canonical_contract("canonical-demand-state.schema.json", frozen_v1)
    upcast = upcast_canonical_demand_state_v1(frozen_v1)

    validate_canonical_contract("canonical-demand-state.schema.json", upcast, version=3)
    assert upcast["compatibility_origin"] == "v1"
    assert upcast["legacy_projection"] == frozen_v1
    assert json.dumps(frozen_v1, sort_keys=True) == original


def test_failed_terminal_state_remains_lossless_in_v3_and_replayable(tmp_path: Path) -> None:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(
        tmp_path, resolution_registry=synthetic_resolution_registry()
    ).advance(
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

    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=3)
    assert canonical["status"] == "failed"
    assert repository.replay().demand_status == "failed"


def test_lifecycle_and_gate_evaluation_v1_contracts_remain_checked(tmp_path: Path) -> None:
    lifecycle = synthetic_lifecycle()
    canonical_lifecycle = to_canonical_lifecycle_definition(lifecycle)
    validate_canonical_contract("lifecycle-definition.schema.json", canonical_lifecycle)
    canonical_lifecycle.pop("entry_stage")
    with pytest.raises(ValidationError):
        validate_canonical_contract("lifecycle-definition.schema.json", canonical_lifecycle)

    repository, state = _completed_state(tmp_path)
    gate_event = next(event for event in repository.events.read_all() if event.type == "gate.evaluated")
    canonical_gate = to_canonical_gate_evaluation(
        state.gate_evaluations[0], demand_id=state.demand_id, state_version=gate_event.state_version
    )
    validate_canonical_contract("gate-evaluation.schema.json", canonical_gate)
    canonical_gate.pop("reason_codes")
    with pytest.raises(ValidationError):
        validate_canonical_contract("gate-evaluation.schema.json", canonical_gate)


def test_canonical_adapters_reject_unrepresentable_slice0_data(tmp_path: Path) -> None:
    repository, state = _completed_state(tmp_path)
    last_event_sequence = repository.events.read_all()[-1].sequence

    with pytest.raises(ValueError, match="resolvable payload schema"):
        to_canonical_artifact_contract(
            replace(
                synthetic_resolution_registry().resolve(synthetic_lifecycle().stages[0]).artifact_contract,
                payload_schema="",
            )
        )
    with pytest.raises(ValueError, match="demand status"):
        to_canonical_demand_state(
            replace(state, demand_status="planned"), last_event_sequence=last_event_sequence
        )
    with pytest.raises(ValueError, match="stage status"):
        to_canonical_demand_state(
            replace(state, stage_instances=(replace(state.stage_instances[0], status="active"),)),
            last_event_sequence=last_event_sequence,
        )
    with pytest.raises(ValueError, match="unknown canonical schema"):
        validate_canonical_contract("not-a-schema.json", {})


def test_slice0_runtime_has_no_reference_pack_hardcoding() -> None:
    root = Path(__file__).parents[1]
    lifecycle_root = root / "src" / "agentsorch" / "lifecycle"
    runtime_files = tuple(
        lifecycle_root / name
        for name in ("definitions.py", "runtime.py", "state.py", "canonical.py")
    )
    prohibited_terms = ("solution-definition", "productbreakdown", "developer", "sap", "solr")
    runtime_text = "\n".join(path.read_text(encoding="utf-8").lower() for path in runtime_files)

    assert all(term not in runtime_text for term in prohibited_terms)


def test_stage_definition_collections_and_explicit_entry_stage() -> None:
    lifecycle = synthetic_lifecycle()
    stage = lifecycle.stages[0]
    canonical = to_canonical_stage_definition(stage)
    assert canonical["outputs"] == ["test-artifact@1"]
    assert canonical["completion_gate_refs"] == ["synthetic-gate"]
    assert canonical["allowed_outcomes"] == ["completed"]
    assert lifecycle.entry_stage == "stage-a"


def test_payload_schema_type_and_enum_violations_are_structured(tmp_path: Path) -> None:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(
        tmp_path, resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(),
        run_id="run-invalid",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result(artifact={"value": 123})),
    )
    assert state.demand_status == "active"
    assert not state.validation_refs[0]["valid"]
    assert state.approved_artifact_ids == ()
    assert state.stage_outcomes == ()
    assert state.transitions == ()
    details = state.validation_refs[0]["violation_details"]
    assert isinstance(details, list) and details
    assert {"code", "path", "message"}.issubset(details[0])


def test_runtime_envelopes_are_independent_of_run_metadata(tmp_path: Path) -> None:
    class CapturingExecutor(DeterministicFakeExecutor):
        def __init__(self) -> None:
            super().__init__(execution_result())
            self.envelopes: list[ExecutionContextEnvelope] = []

        def execute(self, envelope: ExecutionContextEnvelope):
            self.envelopes.append(envelope)
            return super().execute(envelope)

    captures: list[ExecutionContextEnvelope] = []
    for suffix in ("r1", "r2"):
        executor = CapturingExecutor()
        GovernedLifecycleRuntime(
            tmp_path / suffix, resolution_registry=synthetic_resolution_registry()
        ).advance(
            demand=synthetic_demand(),
            lifecycle=synthetic_lifecycle(),
            source_artifact=source_artifact(),
            run_id=f"run-{suffix}",
            binding=synthetic_binding(),
            executor=executor,
        )
        captures.extend(executor.envelopes)
    assert len(captures) == 2
    assert captures[0].checksum == captures[1].checksum
    assert captures[0].run_id != captures[1].run_id


def test_runtime_envelope_changes_when_governed_source_changes(tmp_path: Path) -> None:
    class CapturingExecutor(DeterministicFakeExecutor):
        def __init__(self) -> None:
            super().__init__(execution_result())
            self.envelope: ExecutionContextEnvelope | None = None

        def execute(self, envelope: ExecutionContextEnvelope):
            self.envelope = envelope
            return super().execute(envelope)

    first = CapturingExecutor()
    second = CapturingExecutor()
    GovernedLifecycleRuntime(
        tmp_path / "first", resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=synthetic_demand(), lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(), run_id="run-1",
        binding=synthetic_binding(), executor=first,
    )
    changed = SourceArtifact(
        id="source-2", type="synthetic-source", content={"requirement": "changed"},
        source="fixture", revision="fixture-r2", provenance={"origin": "harness"},
    )
    GovernedLifecycleRuntime(
        tmp_path / "second", resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=synthetic_demand(), lifecycle=synthetic_lifecycle(),
        source_artifact=changed, run_id="run-2",
        binding=synthetic_binding(), executor=second,
    )
    assert first.envelope is not None and second.envelope is not None
    assert first.envelope.checksum != second.envelope.checksum


def test_same_demand_run_audit_does_not_stale_execution(tmp_path: Path) -> None:
    demand = synthetic_demand()
    repository = DemandRepository(tmp_path, demand.id)

    class AuditDuringExecution(DeterministicFakeExecutor):
        def __init__(self) -> None:
            super().__init__(execution_result())
            self.envelope: ExecutionContextEnvelope | None = None
            self.semantic_before_audit = ""
            self.semantic_after_audit = ""

        def execute(self, envelope: ExecutionContextEnvelope):
            self.envelope = envelope
            self.semantic_before_audit = repository.current().semantic_checksum
            repository.append(
                event_type="run.resumed",
                payload={},
                run_id="run-2",
                expected_event_sequence=repository.current().event_sequence,
            )
            self.semantic_after_audit = repository.current().semantic_checksum
            return super().execute(envelope)

    executor = AuditDuringExecution()
    state = GovernedLifecycleRuntime(
        tmp_path, resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(),
        run_id="run-1",
        binding=synthetic_binding(),
        executor=executor,
    )
    assert executor.envelope is not None
    assert executor.semantic_before_audit == executor.envelope.base_state_checksum
    assert executor.semantic_after_audit == executor.semantic_before_audit
    assert state.run_ids == ("run-1", "run-2")
    assert state.event_sequence > state.state_version
    assert {event.type for event in repository.events.read_all()} >= {
        "run.started",
        "run.resumed",
    }
    replayed = repository.replay()
    assert replayed.event_sequence == state.event_sequence
    assert replayed.state_version == state.state_version
    assert replayed.semantic_checksum == state.semantic_checksum


def test_same_demand_semantic_change_stales_execution(tmp_path: Path) -> None:
    demand = synthetic_demand()
    repository = DemandRepository(tmp_path, demand.id)

    class SemanticChangeDuringExecution(DeterministicFakeExecutor):
        def execute(self, envelope: ExecutionContextEnvelope):
            self.semantic_before = envelope.base_state_checksum
            repository.append(
                event_type="run.resumed",
                payload={},
                run_id="run-2",
                expected_event_sequence=repository.current().event_sequence,
            )
            repository.record_source(
                SourceArtifact(
                    id="source-2",
                    type="synthetic-source",
                    content={"requirement": "changed during execution"},
                    source="fixture",
                    revision="fixture-r2",
                    provenance={"origin": "harness"},
                ),
                run_id="run-2",
            )
            return super().execute(envelope)

    executor = SemanticChangeDuringExecution(execution_result())
    with pytest.raises(StateConflictError, match="stale"):
        GovernedLifecycleRuntime(
            tmp_path, resolution_registry=synthetic_resolution_registry()
        ).advance(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            source_artifact=source_artifact(),
            run_id="run-1",
            binding=synthetic_binding(),
            executor=executor,
        )
    assert repository.current().semantic_checksum != executor.semantic_before
    events = repository.events.read_all()
    assert "source.artifact.recorded" in {event.type for event in events}
    assert "execution.recorded" not in {event.type for event in events}
    state = repository.current()
    assert not state.execution_refs
    assert not state.artifact_refs
    assert not state.validation_refs
    assert not state.gate_evaluations
    assert not state.stage_outcomes
    assert not state.transitions


def test_semantic_change_after_executor_return_is_rejected_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class InterferingRepository(DemandRepository):
        def write_execution_result_audit(self, *, run_id, envelope, execution, result):
            super().write_execution_result_audit(
                run_id=run_id,
                envelope=envelope,
                execution=execution,
                result=result,
            )
            self.record_source(
                SourceArtifact(
                    id="source-after-return",
                    type="synthetic-source",
                    content={"requirement": "changed after executor return"},
                    source="fixture",
                    revision="fixture-r3",
                    provenance={"origin": "harness"},
                ),
                run_id="run-interferer",
            )

    monkeypatch.setattr(lifecycle_runtime_module, "DemandRepository", InterferingRepository)
    with pytest.raises(StateConflictError, match="stale"):
        GovernedLifecycleRuntime(
            tmp_path, resolution_registry=synthetic_resolution_registry()
        ).advance(
            demand=synthetic_demand(),
            lifecycle=synthetic_lifecycle(),
            source_artifact=source_artifact(),
            run_id="run-1",
            binding=synthetic_binding(),
            executor=DeterministicFakeExecutor(execution_result()),
        )

    repository = DemandRepository(tmp_path, synthetic_demand().id)
    events = repository.events.read_all()
    assert "execution.recorded" not in {event.type for event in events}
    state = repository.current()
    assert not state.execution_refs
    assert not state.artifact_refs
    assert not state.validation_refs
    assert not state.gate_evaluations
    assert not state.stage_outcomes
    assert not state.transitions


@pytest.mark.parametrize("terminal_status", ["completed", "failed", "cancelled"])
def test_terminal_event_is_neutral_and_replay_preserves_status(
    tmp_path: Path, terminal_status: str
) -> None:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(
        tmp_path, resolution_registry=synthetic_resolution_registry()
    ).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(terminal_status=terminal_status),
        source_artifact=source_artifact(),
        run_id=f"run-{terminal_status}",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    repository = DemandRepository(tmp_path, demand.id)
    events = repository.events.read_all()
    assert any(event.type == "lifecycle.terminated" for event in events)
    assert not any(event.type == "lifecycle.completed" for event in events)
    assert state.demand_status == terminal_status
    assert repository.replay().demand_status == terminal_status


def test_demand_lock_has_no_posix_only_import_boundary(tmp_path: Path) -> None:
    source = (Path(__file__).parents[1] / "src/agentsorch/lifecycle/state.py").read_text(
        encoding="utf-8"
    )
    assert "import fcntl" not in source
    from agentsorch.lifecycle.state import DemandMutationLock

    with DemandMutationLock(tmp_path):
        assert (tmp_path / ".mutation.lock").is_file()
