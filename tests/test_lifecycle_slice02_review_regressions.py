"""Regression proofs for the final Slice 02 architecture review."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.contracts import ExecutionResult
from agentsorch.lifecycle import LifecycleDefinition, StageDefinition, StageInstance, TransitionDefinition
from agentsorch.lifecycle.canonical import (
    to_canonical_demand_state,
    validate_canonical_contract,
)
from agentsorch.lifecycle.state import (
    CurrentApplicabilityConflictError,
    DemandRepository,
)
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _demand,
    _decision_result,
    _functional_result,
    _gap_result,
    _solution_result,
    _catalog,
    _source,
)


def _scoped_gap_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="scoped architecture gap is outside the unscoped Slice 02 contract",
        outputs={
            "gap_candidates": [
                {
                    "type": "architecture_gap",
                    "affected_scope_refs": ["backend-checkout"],
                    "evidence_refs": ["evidence-domain-rules"],
                    "provenance": {"producer": "slice02-review-regression"},
                }
            ]
        },
    )


def _validate_v5(state) -> None:
    mapping = to_canonical_demand_state(
        state, last_event_sequence=state.event_sequence
    )
    validate_canonical_contract(
        "canonical-demand-state.schema.json", mapping, version=5
    )


def test_human_decision_pending_and_resolved_states_are_native_cds_v5(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision")
    assert blocked.state is not None
    action = next(
        item
        for item in blocked.state.pending_actions
        if item.get("type") == "human_decision"
    )
    assert action["status"] == "open"
    _validate_v5(blocked.state)

    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-review-decision-human",
        pending_action_id=str(action["id"]),
        statement="Use the governed fallback behavior",
        made_by="product-owner",
    )
    _validate_v5(decided)
    resolved = next(item for item in decided.pending_actions if item["id"] == action["id"])
    assert resolved["status"] == "resolved"


def test_decision_is_materialized_as_effective_constraint_before_resume(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor(
        [_solution_result(), _decision_result(), _functional_result()]
    )
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision-block")
    assert blocked.state is not None
    action = next(
        item
        for item in blocked.state.pending_actions
        if item.get("type") == "human_decision" and item.get("status") == "open"
    )

    with pytest.raises(ValueError, match="non-empty"):
        runtime.record_decision(
            demand_id=_demand().id,
            run_id="run-review-empty-decision",
            pending_action_id=str(action["id"]),
            statement="   ",
            made_by="product-owner",
        )
    unchanged = DemandRepository(tmp_path, _demand().id).current()
    assert unchanged.decision_refs == ()
    assert next(
        item for item in unchanged.pending_actions if item["id"] == action["id"]
    )["status"] == "open"

    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-review-valid-decision",
        pending_action_id=str(action["id"]),
        statement="Use the governed fallback behavior",
        made_by="product-owner",
    )
    decision = decided.decision_refs[0]
    resumed = _advance(runtime, resolver, executor, run_id="run-review-decision-resume")
    assert resumed.state is not None
    envelope = executor.envelopes[-1]
    expected = f"governed-decision:{decision['id']}:{decision['statement']}"
    assert expected in envelope.effective_constraints
    assert envelope.provenance["decision_refs"] == [decision["id"]]
    assert resumed.state.current_applicable_stage_instance(
        "technical-discovery", ""
    ).status == "ready"


def test_empty_decision_actor_is_rejected_without_state_mutation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision-actor")
    assert blocked.state is not None
    action = next(
        item
        for item in blocked.state.pending_actions
        if item.get("type") == "human_decision" and item.get("status") == "open"
    )
    before = DemandRepository(tmp_path, _demand().id).current()

    with pytest.raises(ValueError, match="non-empty"):
        runtime.record_decision(
            demand_id=_demand().id,
            run_id="run-review-empty-decision-actor",
            pending_action_id=str(action["id"]),
            statement="Use the governed fallback behavior",
            made_by="   ",
        )

    after = DemandRepository(tmp_path, _demand().id).current()
    assert after.state_version == before.state_version
    assert after.event_sequence == before.event_sequence
    assert after.decision_refs == before.decision_refs == ()
    assert after.pending_actions == before.pending_actions


def test_scoped_gap_is_rejected_when_transition_scope_strategy_is_unscoped(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _scoped_gap_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    result = _advance(runtime, resolver, executor, run_id="run-review-scoped-gap")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance(
        "functional-design", ""
    )
    assert result.state.gap_refs == ()
    assert not any(
        outcome.stage_instance_id == functional.id
        and outcome.outcome == "architecture_gap"
        for outcome in result.state.stage_outcomes
    )
    assert result.state.transition_uses == ()
    rejected = [
        event
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
        if event.type == "execution.output.rejected"
        and event.stage_instance_id == functional.id
    ]
    assert any(
        event.payload.get("diagnostic") == "gap_scope_not_allowed:unscoped"
        for event in rejected
    )


def test_gap_state_with_schema_version_is_native_cds_v5(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _gap_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    result = _advance(runtime, resolver, executor, run_id="run-review-gap-schema")
    assert result.state is not None
    assert result.state.gap_refs[0]["schema_version"] == 1
    _validate_v5(result.state)


@pytest.mark.parametrize(
    "missing",
    ["stage_instance_id", "artifact_revision", "supersedes_artifact_ref"],
)
def test_cds_v5_artifact_ref_requires_lineage_and_revision_fields(
    tmp_path: Path, missing: str
) -> None:
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    result = _advance(runtime, resolver, executor, run_id="run-review-artifact-schema")
    assert result.state is not None
    mapping = deepcopy(
        to_canonical_demand_state(
            result.state, last_event_sequence=result.state.event_sequence
        )
    )
    assert mapping["artifact_refs"]
    del mapping["artifact_refs"][0][missing]
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "canonical-demand-state.schema.json", mapping, version=5
        )


def test_stage_current_applicability_conflict_fails_closed(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    state = DemandRepository(tmp_path, _demand().id).current()
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=99,
        scope_ref="",
        schema_version=2,
    )
    corrupt = replace(state, stage_instances=state.stage_instances + (rogue,))
    with pytest.raises(CurrentApplicabilityConflictError):
        corrupt.current_applicable_stage_instance("functional-design", "")


def test_stage_lineage_fork_is_rejected_at_event_admission(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=99,
        scope_ref="",
        schema_version=2,
    )
    with pytest.raises(StateConflictError, match="lineage head"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-review-lineage-conflict-injection",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )



def test_gap_resolution_requires_governed_causation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _gap_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    gap_state = _advance(runtime, resolver, executor, run_id="run-review-gap-resolution")
    assert gap_state.state is not None
    gap_id = str(gap_state.state.gap_refs[0]["id"])

    with pytest.raises(ValueError, match="causation is not governed"):
        runtime.resolve_gap(
            demand_id=_demand().id,
            run_id="run-review-gap-invalid-resolution",
            gap_id=gap_id,
            resolved_by_ref="invented-resolution-ref",
        )
    still_open = DemandRepository(tmp_path, _demand().id).current()
    assert still_open.gap_refs[0]["status"] == "open"

    resolved = runtime.resolve_gap(
        demand_id=_demand().id,
        run_id="run-review-gap-valid-resolution",
        gap_id=gap_id,
        resolved_by_ref=str(gap_state.state.gap_refs[0]["evidence_refs"][0]),
    )
    assert resolved.gap_refs[0]["status"] == "resolved"



def test_persisted_slice01_demand_migrates_explicitly_to_slice02_v5(tmp_path: Path) -> None:
    current = _catalog()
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
    legacy_catalog = replace(current, lifecycle=legacy_lifecycle, executable_stage_refs=())
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
    from tests.test_lifecycle_slice02 import _resolver, AVAILABILITY

    legacy_runtime = ConfiguredLifecycleRuntime(tmp_path, legacy_catalog)
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    first = legacy_runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-review-legacy-slice01",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None
    assert first.state.state_schema_version == 4
    assert first.state.current_applicable_stage_instance("functional-design", "").status == "ready"

    from tests.test_lifecycle_slice02 import _runtime
    upgraded_runtime = _runtime(tmp_path)
    upgraded = upgraded_runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-review-upgrade-slice02",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert upgraded.state is not None
    assert upgraded.state.state_schema_version == 5
    assert upgraded.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"
    _validate_v5(upgraded.state)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert sum(event.type == "lifecycle.definition.migrated" for event in events) == 1
    assert DemandRepository(tmp_path, _demand().id).replay().semantic_checksum == upgraded.state.semantic_checksum


def test_competing_human_decisions_are_optimistically_serialized(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision-race")
    assert blocked.state is not None
    action = next(item for item in blocked.state.pending_actions if item.get("type") == "human_decision")
    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-review-decision-winner",
        pending_action_id=str(action["id"]),
        statement="Winner",
        made_by="owner-a",
    )
    with pytest.raises(ValueError, match="unknown open"):
        runtime.record_decision(
            demand_id=_demand().id,
            run_id="run-review-decision-loser",
            pending_action_id=str(action["id"]),
            statement="Loser",
            made_by="owner-b",
        )
    assert len(decided.decision_refs) == 1
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert sum(event.type == "pending.decision.resolved" for event in events) == 1


def test_duplicate_gap_evidence_is_rejected_before_canonical_state(tmp_path: Path) -> None:
    duplicate = ExecutionResult(
        status="succeeded",
        summary="duplicate gap evidence",
        outputs={
            "gap_candidates": [
                {
                    "type": "architecture_gap",
                    "affected_scope_refs": [],
                    "evidence_refs": ["evidence-domain-rules", "evidence-domain-rules"],
                    "provenance": {"producer": "review3"},
                }
            ]
        },
    )
    executor = SequenceExecutor([_solution_result(), duplicate])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-duplicate-gap")
    assert result.state is not None
    assert result.state.gap_refs == ()
    _validate_v5(result.state)


def test_gap_outcome_requires_evidence_from_configured_satisfied_context_need(tmp_path: Path) -> None:
    wrong_evidence = _gap_result(evidence_ref="evidence-architecture")
    executor = SequenceExecutor([_solution_result(), wrong_evidence])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-insufficient-gap-evidence")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert not any(
        item.stage_instance_id == functional.id and item.outcome == "architecture_gap"
        for item in result.state.stage_outcomes
    )
    assert functional.status == "ready"
    assert any(
        item.stage_instance_id == functional.id and item.outcome == "NEEDS_REVISION"
        for item in result.state.gate_evaluations
    )


def test_simultaneous_completion_and_gap_outcomes_block_as_ambiguous(tmp_path: Path) -> None:
    both = _functional_result()
    both.outputs["gap_candidates"] = _gap_result().outputs["gap_candidates"]
    executor = SequenceExecutor([_solution_result(), both])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-ambiguous-outcome")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "blocked"
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert events[-1].payload.get("reason") == "ambiguous_stage_outcome"


def test_transition_scope_strategy_and_unknown_lifecycle_fields_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported v2 transition scope strategy"):
        TransitionDefinition(
            from_stage_id="a",
            outcome="gap",
            target_stage_id="b",
            schema_version=2,
            max_uses=2,
            scope_strategy="typo",
        )

    from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog
    pack = tmp_path / "pack"
    import shutil
    shutil.copytree(Path(__file__).parents[1] / "docs" / "reference-packs" / "new-project-v1", pack)
    lifecycle_path = pack / "lifecycle.yaml"
    lifecycle_text = lifecycle_path.read_text(encoding="utf-8").replace("max_uses: 2", "max_use: 2")
    lifecycle_path.write_text(lifecycle_text, encoding="utf-8")
    with pytest.raises(ValidationError):
        LifecycleConfigurationCatalog.from_reference_pack(
            pack, executable_stage_refs=("solution-definition", "functional-design")
        )
