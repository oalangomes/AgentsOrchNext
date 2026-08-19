"""Regression proofs for the final Slice 02 architecture review."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.contracts import ExecutionResult
from agentsorch.lifecycle import StageInstance
from agentsorch.lifecycle_canonical import (
    to_canonical_demand_state,
    validate_canonical_contract,
)
from agentsorch.lifecycle_state import (
    CurrentApplicabilityConflictError,
    DemandRepository,
)
from tests.test_lifecycle_slice02 import (
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _demand,
    _decision_result,
    _functional_result,
    _gap_result,
    _solution_result,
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


def test_runtime_does_not_swallow_current_applicability_conflict(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    runtime, resolver, _, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=99,
        scope_ref="",
        schema_version=2,
    )
    repository.append(
        event_type="stage.created",
        payload={"stage_instance": rogue.to_mapping()},
        run_id="run-review-lineage-conflict-injection",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=rogue.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )

    with pytest.raises(CurrentApplicabilityConflictError):
        _advance(runtime, resolver, executor, run_id="run-review-lineage-conflict")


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
