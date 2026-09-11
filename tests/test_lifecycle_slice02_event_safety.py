"""Event-sourcing safety, migration recovery and lineage proofs for Slice 02."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import agentsorch.lifecycle.state as lifecycle_state_module
from agentsorch.lifecycle import (
    ArtifactCandidate,
    Gap,
    GateDefinition,
    LifecycleDefinition,
    StageDefinition,
    StageInstance,
    TransitionDefinition,
)
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime, _aggregate_gate
from agentsorch.lifecycle.state import DemandEvent, DemandRepository
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    AVAILABILITY,
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _catalog,
    _migration_catalog,
    _decision_result,
    _demand,
    _functional_result,
    _resolver,
    _solution_result,
    _source,
)


def _legacy_catalog():
    current = _migration_catalog()
    old_functional = StageDefinition.from_mapping(
        {
            "schema_version": 1,
            "id": "functional-design",
            "role_profile_ref": "functional",
            "execution_policy_ref": "functional-default",
            "required_inputs": ["product-breakdown@1", "high-level-solution@1"],
            "outputs": ["functional-specification@1", "bdd-specification@1"],
            "completion_gate_refs": ["functional-ready"],
            "allowed_outcomes": ["completed", "architecture_gap"],
        }
    )
    old_stages = tuple(
        old_functional if item.id == "functional-design" else item
        for item in current.lifecycle.stages
    )
    old_transitions = tuple(
        TransitionDefinition(
            from_stage_id=item.from_stage_id,
            outcome=item.outcome,
            target_stage_id=item.target_stage_id,
            terminal_status=item.terminal_status,
            preserve_scope=item.preserve_scope,
        )
        if item.from_stage_id == "functional-design" and item.outcome == "architecture_gap"
        else item
        for item in current.lifecycle.transitions
    )
    legacy_lifecycle = LifecycleDefinition(
        id=current.lifecycle.id,
        version=current.lifecycle.version,
        stages=old_stages,
        transitions=old_transitions,
        entry_stage=current.lifecycle.entry_stage,
        schema_version=2,
        entry_requirements=current.lifecycle.entry_requirements,
    )
    return replace(current, lifecycle=legacy_lifecycle, executable_stage_refs=())


def _persist_legacy_slice01(tmp_path: Path):
    runtime = ConfiguredLifecycleRuntime(tmp_path, _legacy_catalog())
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    result = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-event-safety-legacy",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert result.state is not None
    assert result.state.state_schema_version == 4
    return DemandRepository(tmp_path, _demand().id), _migration_catalog().lifecycle


def _pb_ref(state):
    solution = state.current_applicable_stage_instance("solution-definition", "")
    return next(
        item
        for item in state.artifact_refs
        if item.get("stage_instance_id") == solution.id
        and item.get("contract_id") == "product-breakdown"
    )


def test_reducer_rejection_does_not_append_or_poison_event_stream(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    before_events = repository.events.read_all()
    rogue = StageInstance.create(
        before.lifecycle_instance,
        "functional-design",
        visit=99,
        scope_ref="",
        schema_version=2,
    )

    with pytest.raises(StateConflictError, match="lineage head"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-event-safety-invalid-stage",
            lifecycle_instance_id=before.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=before.state_version,
            expected_event_sequence=before.event_sequence,
        )

    assert repository.events.read_all() == before_events
    replayed = repository.replay()
    assert replayed.semantic_checksum == before.semantic_checksum
    assert replayed.event_sequence == before.event_sequence


def test_prebuilt_event_store_rejects_wrong_sequence_without_mutation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    before_events = repository.events.read_all()
    event = DemandEvent.create(
        sequence=state.event_sequence + 2,
        demand_id=state.demand_id,
        state_version=state.state_version + 1,
        event_type="stage.blocked",
        payload={"stage_instance_id": "not-used", "reason": "synthetic"},
        run_id="run-prebuilt-sequence-conflict",
        lifecycle_instance_id=state.lifecycle_instance.id,
    )
    with pytest.raises(StateConflictError, match="sequence conflict"):
        repository.events.append_prebuilt(event)
    assert repository.events.read_all() == before_events


def test_prebuilt_event_store_rejects_wrong_aggregate_without_mutation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    before_events = repository.events.read_all()
    event = DemandEvent.create(
        sequence=state.event_sequence + 1,
        demand_id="another-demand",
        state_version=state.state_version + 1,
        event_type="stage.blocked",
        payload={"stage_instance_id": "not-used", "reason": "synthetic"},
        run_id="run-prebuilt-aggregate-conflict",
        lifecycle_instance_id=state.lifecycle_instance.id,
    )
    with pytest.raises(StateConflictError, match="aggregate mismatch"):
        repository.events.append_prebuilt(event)
    assert repository.events.read_all() == before_events


def test_artifact_cannot_supersede_same_contract_from_unrelated_stage(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    predecessor = _pb_ref(state)
    functional = state.current_applicable_stage_instance("functional-design", "")
    contract = _catalog().contract("product-breakdown@1")
    rogue = ArtifactCandidate.create(
        execution_id="rogue-execution",
        contract=contract,
        payload={"items": []},
        provenance={"producer": "event-safety-test"},
        stage_instance_id=functional.id,
        artifact_revision=2,
        supersedes_artifact_ref=str(predecessor["id"]),
    )
    before_events = repository.events.read_all()

    with pytest.raises(StateConflictError, match="artifact proposal contract is not a configured Stage output"):
        repository.append(
            event_type="artifact.proposed",
            payload={"artifact": rogue.to_mapping()},
            run_id="run-artifact-unrelated-predecessor",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=functional.id,
        )

    assert repository.events.read_all() == before_events
    assert repository.replay().semantic_checksum == state.semantic_checksum


def test_artifact_revision_must_increment_predecessor_without_poisoning_stream(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    predecessor = _pb_ref(state)
    solution = state.current_applicable_stage_instance("solution-definition", "")
    contract = _catalog().contract("product-breakdown@1")
    rogue = ArtifactCandidate.create(
        execution_id="rogue-execution",
        contract=contract,
        payload={"items": []},
        provenance={"producer": "event-safety-test"},
        stage_instance_id=solution.id,
        artifact_revision=3,
        supersedes_artifact_ref=str(predecessor["id"]),
    )
    before_events = repository.events.read_all()
    with pytest.raises(StateConflictError, match="revision must increment"):
        repository.append(
            event_type="artifact.proposed",
            payload={"artifact": rogue.to_mapping()},
            run_id="run-artifact-revision-gap",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=solution.id,
        )
    assert repository.events.read_all() == before_events


def test_artifact_superseded_event_requires_causal_replacement(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    predecessor = _pb_ref(state)
    before_events = repository.events.read_all()
    with pytest.raises(StateConflictError, match="causal replacement"):
        repository.append(
            event_type="artifact.superseded",
            payload={"artifact_id": predecessor["id"]},
            run_id="run-artifact-fake-supersession",
            lifecycle_instance_id=state.lifecycle_instance.id,
            causation_id="invented-replacement",
        )
    assert repository.events.read_all() == before_events
    assert next(item for item in repository.current().artifact_refs if item["id"] == predecessor["id"])["status"] == "approved"


def test_migration_recovers_after_event_before_pinned_definition_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository, target = _persist_legacy_slice01(tmp_path)
    original_write_json = lifecycle_state_module._write_json

    def fail_pinned_write(path: Path, data) -> None:
        if path.name == "lifecycle-definition.json":
            raise OSError("simulated crash after migration event")
        original_write_json(path, data)

    monkeypatch.setattr(lifecycle_state_module, "_write_json", fail_pinned_write)
    with pytest.raises(OSError, match="simulated crash"):
        repository.migrate_lifecycle_definition(
            lifecycle=target,
            run_id="run-migration-crash",
            target_state_schema_version=5,
        )

    mid = repository.current()
    assert mid.state_schema_version == 5
    assert mid.lifecycle_instance.definition_checksum == target.checksum
    assert sum(
        event.type == "lifecycle.definition.migrated"
        for event in repository.events.read_all()
    ) == 1

    monkeypatch.setattr(lifecycle_state_module, "_write_json", original_write_json)
    recovered = repository.migrate_lifecycle_definition(
        lifecycle=target,
        run_id="run-migration-recovery",
        target_state_schema_version=5,
    )
    assert recovered.semantic_checksum == mid.semantic_checksum
    assert repository.pinned_lifecycle().checksum == target.checksum
    assert sum(
        event.type == "lifecycle.definition.migrated"
        for event in repository.events.read_all()
    ) == 1


def test_migration_rejects_route_rewrite_without_mutation(tmp_path: Path) -> None:
    repository, target = _persist_legacy_slice01(tmp_path)
    rewritten_transitions = tuple(
        replace(item, target_stage_id="technical-discovery")
        if item.from_stage_id == "functional-design" and item.outcome == "architecture_gap"
        else item
        for item in target.transitions
    )
    rewritten = replace(target, transitions=rewritten_transitions)
    before = repository.current()
    before_events = repository.events.read_all()
    with pytest.raises(ValueError, match="routing destinations"):
        repository.migrate_lifecycle_definition(
            lifecycle=rewritten,
            run_id="run-migration-route-rewrite",
            target_state_schema_version=5,
        )
    assert repository.events.read_all() == before_events
    assert repository.current().semantic_checksum == before.semantic_checksum


def test_migration_rejects_changed_executed_stage_contract(tmp_path: Path) -> None:
    repository, target = _persist_legacy_slice01(tmp_path)
    changed_stages = tuple(
        replace(item, context_need_kinds=item.context_need_kinds + ("new-required-kind",))
        if item.id == "solution-definition"
        else item
        for item in target.stages
    )
    changed = replace(target, stages=changed_stages)
    before_events = repository.events.read_all()
    with pytest.raises(ValueError, match="already executed stage contract"):
        repository.migrate_lifecycle_definition(
            lifecycle=changed,
            run_id="run-migration-executed-stage",
            target_state_schema_version=5,
        )
    assert repository.events.read_all() == before_events


@pytest.mark.parametrize(
    ("affected", "evidence", "message"),
    [
        (("scope-a", "scope-a"), ("evidence",), "affected scope refs must be unique"),
        ((), ("evidence", "evidence"), "evidence refs must be unique"),
    ],
)
def test_gap_runtime_invariants_match_unique_items_schema(
    affected: tuple[str, ...], evidence: tuple[str, ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Gap.create(
            type="architecture_gap",
            origin_stage_instance_ref="stage-1",
            affected_scope_refs=affected,
            evidence_refs=evidence,
            provenance={"test": True},
            causation_ref="execution-1",
        )


def test_duplicate_decision_evidence_is_rejected_without_state_mutation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-decision-duplicate-evidence")
    assert blocked.state is not None
    action = next(item for item in blocked.state.pending_actions if item.get("type") == "human_decision")
    before = blocked.state
    with pytest.raises(ValueError, match="evidence refs must be unique"):
        runtime.record_decision(
            demand_id=_demand().id,
            run_id="run-decision-duplicate-evidence-human",
            pending_action_id=str(action["id"]),
            statement="Choose once",
            made_by="product-owner",
            evidence_refs=("same", "same"),
        )
    after = DemandRepository(tmp_path, _demand().id).current()
    assert after.event_sequence == before.event_sequence
    assert after.decision_refs == before.decision_refs


@pytest.mark.parametrize(
    ("aggregation", "threshold", "outcomes", "expected"),
    [
        ("any", None, ("FAIL", "PASS"), "PASS"),
        ("any", None, ("FAIL", "NEEDS_REVISION"), "NEEDS_REVISION"),
        ("any", None, ("FAIL", "BLOCKED"), "BLOCKED"),
        ("at_least", 2, ("PASS", "PASS", "FAIL"), "PASS"),
        ("at_least", 2, ("PASS", "NEEDS_REVISION", "FAIL"), "NEEDS_REVISION"),
        ("at_least", 2, ("PASS", "BLOCKED", "FAIL"), "BLOCKED"),
        ("at_least", 2, ("PASS", "FAIL", "FAIL"), "FAIL"),
    ],
)
def test_generic_composite_gate_aggregation_is_not_hardcoded_to_all(
    aggregation: str,
    threshold: int | None,
    outcomes: tuple[str, ...],
    expected: str,
) -> None:
    gate = GateDefinition(
        id=f"gate-{aggregation}-{threshold}",
        kind="composite",
        aggregation=aggregation,
        threshold=threshold,
        input_refs=("a", "b"),
    )
    assert _aggregate_gate(gate, outcomes) == expected


def test_gate_definition_v3_requires_explicit_evidence_sufficiency_policy() -> None:
    with pytest.raises(ValueError, match="requires governed evidence need kinds"):
        GateDefinition(
            id="gap-gate",
            kind="gap",
            schema_version=3,
            gap_type="architecture_gap",
            input_refs=("gap-evidence",),
        )
    with pytest.raises(ValueError, match="v2 GateDefinition cannot carry"):
        GateDefinition(
            id="gap-gate-v2",
            kind="gap",
            schema_version=2,
            gap_type="architecture_gap",
            evidence_need_kinds=("domain-rules",),
            input_refs=("gap-evidence",),
        )
