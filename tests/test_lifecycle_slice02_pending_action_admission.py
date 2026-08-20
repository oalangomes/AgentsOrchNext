"""PendingAction admission invariants for CanonicalDemandState v5."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.lifecycle.state import DemandEvent, DemandRepository, DemandStateReducer
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    SequenceExecutor,
    _advance_happy_solution,
    _demand,
    _solution_result,
)


def _ready_v5_repository(tmp_path: Path) -> tuple[DemandRepository, object]:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    return repository, repository.current()


@pytest.mark.parametrize(
    ("action", "message"),
    [
        (
            {
                "id": "decision-missing-statement",
                "type": "human_decision",
                "status": "open",
                "stage_instance_id": "stage",
                "evidence_refs": [],
            },
            "missing required fields",
        ),
        (
            {
                "id": "decision-blank-statement",
                "type": "human_decision",
                "status": "open",
                "stage_instance_id": "stage",
                "candidate_statement": "   ",
                "evidence_refs": [],
            },
            "candidate_statement must not be empty",
        ),
        (
            {
                "id": "decision-duplicate-evidence",
                "type": "human_decision",
                "status": "open",
                "stage_instance_id": "stage",
                "candidate_statement": "Choose governed behavior",
                "evidence_refs": ["same", "same"],
            },
            "evidence refs must be unique",
        ),
        (
            {
                "id": "decision-extra-field",
                "type": "human_decision",
                "status": "open",
                "stage_instance_id": "stage",
                "candidate_statement": "Choose governed behavior",
                "evidence_refs": [],
                "surprise": True,
            },
            "unexpected fields",
        ),
        (
            {
                "id": "input-missing-need",
                "type": "human_input",
                "status": "open",
                "stage_instance_id": "stage",
            },
            "missing required fields",
        ),
        (
            {
                "id": "unknown-action",
                "type": "invented",
                "status": "open",
                "stage_instance_id": "stage",
            },
            "unsupported PendingAction type",
        ),
        (
            {
                "id": "already-resolved",
                "type": "human_decision",
                "status": "resolved",
                "stage_instance_id": "stage",
                "candidate_statement": "Choose governed behavior",
                "evidence_refs": [],
                "resolved_by": "decision-x",
            },
            "pending.action.created requires open status",
        ),
    ],
)
def test_v5_pending_action_rejection_is_fail_closed_without_stream_mutation(
    tmp_path: Path,
    action: dict[str, object],
    message: str,
) -> None:
    repository, raw_state = _ready_v5_repository(tmp_path)
    state = raw_state
    functional = state.current_applicable_stage_instance("functional-design", "")
    action = {**action, "stage_instance_id": functional.id}
    before_events = repository.events.read_all()
    before_checksum = state.semantic_checksum

    with pytest.raises(StateConflictError, match=message):
        repository.append(
            event_type="pending.action.created",
            payload={"pending_action": action},
            run_id="run-pending-action-admission-negative",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=functional.id,
        )

    assert repository.events.read_all() == before_events
    assert repository.current().semantic_checksum == before_checksum


def test_v5_human_decision_pending_action_accepts_canonical_shape(tmp_path: Path) -> None:
    repository, raw_state = _ready_v5_repository(tmp_path)
    state = raw_state
    functional = state.current_applicable_stage_instance("functional-design", "")
    action = {
        "id": "decision-canonical",
        "type": "human_decision",
        "status": "open",
        "stage_instance_id": functional.id,
        "candidate_statement": "Choose governed behavior",
        "evidence_refs": [],
    }

    updated = repository.append(
        event_type="pending.action.created",
        payload={"pending_action": action},
        run_id="run-pending-action-admission-positive",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=functional.id,
    )

    assert next(item for item in updated.pending_actions if item["id"] == action["id"]) == action


@pytest.mark.parametrize(
    ("action_type", "field", "bad_value"),
    [
        ("human_decision", "id", 123),
        ("human_decision", "stage_instance_id", 123),
        ("human_decision", "candidate_statement", 123),
        ("human_decision", "evidence_refs", [123]),
        ("human_decision", "evidence_refs", ("evidence",)),
        ("human_input", "context_need_id", 123),
    ],
)
def test_v5_pending_action_rejects_non_json_types_without_stream_mutation(
    tmp_path: Path,
    action_type: str,
    field: str,
    bad_value: object,
) -> None:
    repository, raw_state = _ready_v5_repository(tmp_path)
    state = raw_state
    functional = state.current_applicable_stage_instance("functional-design", "")
    if action_type == "human_decision":
        action: dict[str, object] = {
            "id": "decision-type-parity",
            "type": "human_decision",
            "status": "open",
            "stage_instance_id": functional.id,
            "candidate_statement": "Choose governed behavior",
            "evidence_refs": [],
        }
    else:
        action = {
            "id": "input-type-parity",
            "type": "human_input",
            "status": "open",
            "stage_instance_id": functional.id,
            "context_need_id": "need-type-parity",
        }
    action[field] = bad_value
    before_events = repository.events.read_all()
    before_checksum = state.semantic_checksum

    with pytest.raises(StateConflictError, match="PendingAction"):
        repository.append(
            event_type="pending.action.created",
            payload={"pending_action": action},
            run_id="run-pending-action-type-parity-negative",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=functional.id,
        )

    assert repository.events.read_all() == before_events
    assert repository.current().semantic_checksum == before_checksum


def test_v5_pending_action_acceptance_is_cds_schema_valid(tmp_path: Path) -> None:
    repository, raw_state = _ready_v5_repository(tmp_path)
    state = raw_state
    functional = state.current_applicable_stage_instance("functional-design", "")
    action = {
        "id": "decision-schema-parity",
        "type": "human_decision",
        "status": "open",
        "stage_instance_id": functional.id,
        "candidate_statement": "Choose governed behavior",
        "evidence_refs": [],
    }
    updated = repository.append(
        event_type="pending.action.created",
        payload={"pending_action": action},
        run_id="run-pending-action-schema-parity-positive",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=functional.id,
    )

    from agentsorch.lifecycle.canonical import to_canonical_demand_state, validate_canonical_contract

    mapping = to_canonical_demand_state(updated, last_event_sequence=updated.event_sequence)
    validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)


def test_v4_pending_action_admission_remains_backward_compatible(tmp_path: Path) -> None:
    _, raw_state = _ready_v5_repository(tmp_path)
    state = replace(raw_state, state_schema_version=4).with_checksum()
    legacy_action = {
        "id": "legacy-action",
        "type": "legacy_action_shape",
        "status": "open",
        "stage_instance_id": "legacy-stage",
        "legacy_field": "preserved",
    }
    event = DemandEvent.create(
        sequence=state.event_sequence + 1,
        demand_id=state.demand_id,
        state_version=state.state_version + 1,
        event_type="pending.action.created",
        payload={"pending_action": legacy_action},
        run_id="run-v4-pending-action-compat",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id="legacy-stage",
    )

    reduced = DemandStateReducer().reduce(state, event)

    assert reduced.pending_actions[-1] == legacy_action
