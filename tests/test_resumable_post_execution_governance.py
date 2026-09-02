"""Crash regressions for resumable governance after accepted execution results."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.contracts import content_checksum
from agentsorch.lifecycle.execution_attempts import ExecutionAttemptStore
from agentsorch.lifecycle.governance_recovery import accepted_result_for_execution
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.state import StateConflictError


_HARNESS_NAME = "_agentsorch_resumable_governance_harness"
_HARNESS_PATH = Path(__file__).with_name("test_technical_discovery_scoped_design.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)


def _technical_execution_event(repository: DemandRepository, stage_id: str):
    return next(
        event
        for event in repository.events.read_all()
        if event.type == "execution.recorded" and event.stage_instance_id == stage_id
    )


def _technical_execution_count(state, stage_id: str) -> int:
    return sum(
        item.get("stage_instance_id") == stage_id
        for item in state.execution_refs
    )


def test_execution_recorded_persists_checksum_bound_accepted_result(
    tmp_path: Path,
) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    stage = state.current_applicable_stage_instance("technical-discovery", "")
    event = _technical_execution_event(repository, stage.id)
    execution = event.payload["execution"]
    accepted = event.payload["accepted_result"]

    assert isinstance(execution, dict)
    assert isinstance(accepted, dict)
    assert content_checksum(accepted) == execution["result_checksum"]
    parsed = accepted_result_for_execution(event)
    assert parsed is not None
    assert content_checksum(parsed.to_mapping()) == content_checksum(accepted)
    assert parsed.status == execution["status"]


def test_accepted_result_checksum_tampering_fails_closed(tmp_path: Path) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    stage = state.current_applicable_stage_instance("technical-discovery", "")
    event = _technical_execution_event(repository, stage.id)
    payload = dict(event.payload)
    accepted = dict(payload["accepted_result"])
    accepted["summary"] = "tampered after canonical acceptance"
    payload["accepted_result"] = accepted
    tampered = replace(event, payload=payload)

    with pytest.raises(
        StateConflictError, match="accepted execution result checksum is invalid"
    ):
        accepted_result_for_execution(tampered)


@pytest.mark.parametrize(
    ("event_type", "persist_before_crash"),
    [
        ("artifact.proposed", False),
        ("artifact.proposed", True),
        ("artifact.validated", True),
        ("gate.evaluated", True),
    ],
)
def test_partial_governance_resumes_without_second_producer_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    event_type: str,
    persist_before_crash: bool,
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    before = repository.current()
    technical = before.current_applicable_stage_instance("technical-discovery", "")
    original_append = DemandRepository.append
    crashed = False

    def crash_in_governance(self: DemandRepository, **kwargs: object):
        nonlocal crashed
        if not crashed and kwargs.get("event_type") == event_type:
            crashed = True
            if persist_before_crash:
                original_append(self, **kwargs)
            raise RuntimeError(f"simulated crash at {event_type}")
        return original_append(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_in_governance)
    with pytest.raises(RuntimeError, match="simulated crash"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            f"run-crash-{event_type}-{persist_before_crash}",
        )
    monkeypatch.setattr(DemandRepository, "append", original_append)

    interrupted = repository.current()
    assert interrupted.stage(technical.id).status == "running"
    assert _technical_execution_count(interrupted, technical.id) == 1
    execution_event = _technical_execution_event(repository, technical.id)
    assert accepted_result_for_execution(execution_event) is not None
    producer_envelopes_before = sum(
        envelope.stage_instance_id == technical.id for envelope in executor.envelopes
    )
    assert producer_envelopes_before == 1

    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        f"run-resume-{event_type}-{persist_before_crash}",
    )
    assert resumed.state is not None
    assert _technical_execution_count(resumed.state, technical.id) == 1
    assert sum(
        envelope.stage_instance_id == technical.id for envelope in executor.envelopes
    ) == producer_envelopes_before
    assert {
        unit.id for unit in resumed.state.current_applicable_implementation_units()
    } == {"A", "B"}
    assert resumed.state.stage(technical.id).status == "completed"

    stage_events = tuple(
        event
        for event in repository.events.read_all()
        if event.stage_instance_id == technical.id
    )
    proposed_ids = [
        event.payload["artifact"]["id"]
        for event in stage_events
        if event.type == "artifact.proposed"
    ]
    validation_ids = [
        event.payload["validation"]["id"]
        for event in stage_events
        if event.type == "artifact.validated"
    ]
    gate_ids = [
        event.payload["gate_evaluation"]["id"]
        for event in stage_events
        if event.type == "gate.evaluated"
    ]
    assert len(proposed_ids) == len(set(proposed_ids)) == 1
    assert len(validation_ids) == len(set(validation_ids)) == 1
    assert len(gate_ids) == len(set(gate_ids))


def test_staged_but_unrecorded_result_blocks_instead_of_blind_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result()],
    )
    original_record = ExecutionAttemptStore.record_result_if_active

    def crash_before_canonical_acceptance(
        self: ExecutionAttemptStore, **kwargs: object
    ):
        del self, kwargs
        raise RuntimeError("simulated crash before execution.recorded")

    monkeypatch.setattr(
        ExecutionAttemptStore,
        "record_result_if_active",
        crash_before_canonical_acceptance,
    )
    with pytest.raises(RuntimeError, match="before execution.recorded"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            "run-result-staged-not-recorded",
        )
    monkeypatch.setattr(
        ExecutionAttemptStore,
        "record_result_if_active",
        original_record,
    )

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    stage = state.current_applicable_stage_instance("technical-discovery", "")
    store = ExecutionAttemptStore(repository.directory)
    attempt = store.latest(stage.id)
    assert attempt is not None
    assert attempt.status == "active"
    assert attempt.phase == "executing"
    assert attempt.accepted_result is not None
    assert _technical_execution_count(state, stage.id) == 0

    reconciled, abandoned = store.abandon_if_expired(
        repository=repository,
        stage=stage,
        run_id="run-staged-result-expired",
        now="2100-01-01T00:00:00+00:00",
    )
    assert abandoned is not None
    assert abandoned.status == "abandoned"
    assert abandoned.abandoned_disposition == "block"
    assert abandoned.abandoned_reason == "execution_attempt_abandoned"
    assert reconciled.stage(stage.id).status == "blocked"
    assert sum(
        envelope.stage_instance_id == stage.id for envelope in executor.envelopes
    ) == 1
