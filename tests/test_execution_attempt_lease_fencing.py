"""Execution ownership regressions for configured lifecycle attempts."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import cast

import pytest

from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.lifecycle import ExecutionContextEnvelope
from agentsorch.lifecycle.execution_attempts import (
    ExecutionAttempt,
    ExecutionAttemptPolicy,
    ExecutionAttemptStore,
    execute_with_heartbeat,
)
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.state import StateConflictError


_HARNESS_NAME = "_agentsorch_technical_discovery_execution_attempt_harness"
_HARNESS_PATH = Path(__file__).with_name("test_technical_discovery_scoped_design.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)


class CountingExecutor:
    def __init__(self) -> None:
        self.calls = 0

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        del envelope
        self.calls += 1
        return ExecutionResult(status="succeeded", summary="unused", outputs={})


def _technical_stage(tmp_path: Path):
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._technical_result()],
    )
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    stage = state.current_applicable_stage_instance("technical-discovery", "")
    policy = runtime.catalog.policy(
        runtime.catalog.lifecycle.stage(stage.stage_id).execution_policy_ref
    ).attempt_policy
    assert policy is not None
    return runtime, resolver, executor, repository, stage, policy


def test_expired_reservation_is_fenced_before_executor_call(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)
    attempt = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="stale-owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    executor = CountingExecutor()

    with pytest.raises(
        StateConflictError, match="expired ExecutionAttempt cannot cross executor boundary"
    ):
        execute_with_heartbeat(
            store=store,
            attempt=attempt,
            invoke=lambda: executor.execute(
                cast(ExecutionContextEnvelope, object())
            ),
        )

    assert executor.calls == 0
    assert store.latest(stage.id) == attempt
    assert attempt.phase == "reserved"


def test_reserved_expiry_does_not_consume_attempt_budget(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, _ = _technical_stage(tmp_path)
    policy = ExecutionAttemptPolicy(
        lease_seconds=2,
        heartbeat_seconds=1,
        max_attempts=1,
        abandoned_action="block",
    )
    store = ExecutionAttemptStore(repository.directory)
    first = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="reservation-one",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )

    state, abandoned = store.abandon_if_expired(
        repository=repository,
        stage=stage,
        run_id="reconcile-reservation",
        now="2000-01-01T00:00:03+00:00",
    )

    assert abandoned is not None
    assert abandoned.id == first.id
    assert abandoned.status == "abandoned"
    assert abandoned.phase == "reserved"
    assert abandoned.abandoned_disposition == "retry"
    assert abandoned.abandoned_reason == "execution_attempt_reservation_expired"
    assert state.stage(stage.id).status == "ready"

    second = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="reservation-two",
        policy=policy,
        now="2000-01-01T00:00:04+00:00",
    )
    assert second.reservation_number == first.reservation_number + 1
    assert second.cycle_number == first.cycle_number == 0
    assert second.attempt_number == first.attempt_number == 1


def test_max_attempts_counts_only_executions_after_executor_boundary(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, _ = _technical_stage(tmp_path)
    policy = ExecutionAttemptPolicy(
        lease_seconds=2,
        heartbeat_seconds=1,
        max_attempts=2,
        abandoned_action="retry",
    )
    store = ExecutionAttemptStore(repository.directory)

    first = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner-one",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    first = store.begin_execution(
        first.id,
        owner_run_id="owner-one",
        now="2000-01-01T00:00:01+00:00",
    )
    _, first_abandoned = store.abandon_if_expired(
        repository=repository,
        stage=stage,
        run_id="abandon-one",
        now="2000-01-01T00:00:04+00:00",
    )
    assert first_abandoned is not None
    assert first_abandoned.phase == "executing"
    assert first_abandoned.attempt_number == 1
    assert first_abandoned.abandoned_disposition == "retry"

    second = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner-two",
        policy=policy,
        now="2000-01-01T00:00:05+00:00",
    )
    second = store.begin_execution(
        second.id,
        owner_run_id="owner-two",
        now="2000-01-01T00:00:06+00:00",
    )
    assert second.attempt_number == 2
    _, second_abandoned = store.abandon_if_expired(
        repository=repository,
        stage=stage,
        run_id="abandon-two",
        now="2000-01-01T00:00:09+00:00",
    )
    assert second_abandoned is not None
    assert second_abandoned.abandoned_disposition == "block"
    assert second_abandoned.abandoned_reason == "execution_attempt_limit_exceeded"

    with pytest.raises(
        StateConflictError, match="execution attempt limit exceeded before reservation"
    ):
        store.start(
            stage_instance_id=stage.id,
            cycle_number=0,
            owner_run_id="owner-three",
            policy=policy,
            now="2000-01-01T00:00:10+00:00",
        )


def test_negative_logical_cycle_is_rejected_by_operational_store(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)
    with pytest.raises(
        ValueError, match="execution attempt cycle_number must not be negative"
    ):
        store.start(
            stage_instance_id=stage.id,
            cycle_number=-1,
            owner_run_id="invalid-cycle-owner",
            policy=policy,
        )


def test_execution_attempt_invokes_executor_once_through_governed_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, resolver, executor, repository, stage, _ = _technical_stage(tmp_path)
    governed_calls = 0
    original_execute_lifecycle = runtime.execution_runtime.execute_lifecycle

    def recorded_execute_lifecycle(**kwargs: object) -> ExecutionResult:
        nonlocal governed_calls
        governed_calls += 1
        return original_execute_lifecycle(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        runtime.execution_runtime,
        "execute_lifecycle",
        recorded_execute_lifecycle,
    )
    concrete_calls_before = executor.calls

    result = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-governed-attempt-once",
    )

    assert result.state is not None
    assert governed_calls == 1
    assert executor.calls == concrete_calls_before + 1
    attempt = ExecutionAttemptStore(repository.directory).latest(stage.id)
    assert attempt is not None
    assert attempt.status == "completed"


def test_correction_event_crash_does_not_consume_second_correction(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(valid_shape=False), _HARNESS._technical_result()],
    )
    first = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-technical-needs-revision",
    )
    assert first.state is not None
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    stage = first.state.current_applicable_stage_instance("technical-discovery", "")
    assert stage.status == "ready"
    assert runtime._correction_count(first.state, stage.id) == 0

    interrupted = repository.append(
        event_type="stage.correction.recorded",
        payload={
            "correction": {
                "stage_instance_id": stage.id,
                "count": 1,
            }
        },
        run_id="run-correction-crash-window",
        lifecycle_instance_id=first.state.lifecycle_instance.id,
        stage_instance_id=stage.id,
    )
    assert runtime._correction_count(interrupted, stage.id) == 1

    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-correction-resume",
    )
    assert resumed.state is not None
    assert runtime._correction_count(resumed.state, stage.id) == 1

    attempts = ExecutionAttemptStore(repository.directory).attempts_for_stage(stage.id)
    correction_attempts = tuple(item for item in attempts if item.cycle_number == 1)
    assert len(correction_attempts) == 2
    assert correction_attempts[0].phase == "reserved"
    assert correction_attempts[0].status == "abandoned"
    assert correction_attempts[0].abandoned_reason == "execution_attempt_reservation_missing"
    assert correction_attempts[1].phase == "executing"
    assert correction_attempts[1].status == "completed"
    assert correction_attempts[1].attempt_number == 1


def test_physical_retry_inside_correction_cycle_does_not_increment_correction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(valid_shape=False), _HARNESS._technical_result()],
    )
    first = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-technical-needs-revision",
    )
    assert first.state is not None
    stage = first.state.current_applicable_stage_instance("technical-discovery", "")

    original_execute = executor.execute

    def crash_executor(envelope: ExecutionContextEnvelope) -> ExecutionResult:
        del envelope
        raise RuntimeError("simulated crash inside executor")

    monkeypatch.setattr(executor, "execute", crash_executor)
    with pytest.raises(RuntimeError, match="simulated crash inside executor"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            "run-correction-executor-crash",
        )

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    after_crash = repository.current()
    assert runtime._correction_count(after_crash, stage.id) == 1
    store = ExecutionAttemptStore(repository.directory)
    active = store.latest(stage.id)
    assert active is not None
    assert active.status == "active"
    assert active.phase == "executing"
    assert active.cycle_number == 1
    assert active.attempt_number == 1

    recovered_stage = after_crash.stage(stage.id)
    recovered_state, abandoned = store.abandon_if_expired(
        repository=repository,
        stage=recovered_stage,
        run_id="run-correction-executor-abandoned",
        now="2100-01-01T00:00:00+00:00",
    )
    assert recovered_stage.id == stage.id
    assert abandoned is not None
    assert abandoned.abandoned_disposition == "retry"
    assert recovered_state.stage(stage.id).status == "ready"

    monkeypatch.setattr(executor, "execute", original_execute)
    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-correction-physical-retry",
    )
    assert resumed.state is not None
    assert runtime._correction_count(resumed.state, stage.id) == 1

    attempts = store.attempts_for_stage(stage.id)
    executing_cycle_one = tuple(
        item
        for item in attempts
        if item.cycle_number == 1 and item.phase == "executing"
    )
    assert tuple(item.attempt_number for item in executing_cycle_one) == (1, 2)
    assert executing_cycle_one[0].status == "abandoned"
    assert executing_cycle_one[1].status == "completed"


def test_live_attempt_heartbeat_and_staged_result_are_idempotent(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, _ = _technical_stage(tmp_path)
    policy = ExecutionAttemptPolicy(
        lease_seconds=10,
        heartbeat_seconds=2,
        max_attempts=2,
        abandoned_action="retry",
    )
    store = ExecutionAttemptStore(repository.directory)
    attempt = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    executing = store.begin_execution(
        attempt.id,
        owner_run_id="owner",
        now="2000-01-01T00:00:01+00:00",
    )
    heartbeat = store.heartbeat(
        attempt.id,
        now="2000-01-01T00:00:02+00:00",
    )
    assert heartbeat.phase == "executing"
    assert heartbeat.heartbeat_at == "2000-01-01T00:00:02+00:00"
    assert heartbeat.lease_expires_at != executing.lease_expires_at

    result = ExecutionResult(status="succeeded", summary="ok", outputs={"x": 1})
    staged = store.stage_result(
        attempt.id,
        result,
        now="2000-01-01T00:00:03+00:00",
    )
    assert staged.accepted_result == result.to_mapping()
    restaged = store.stage_result(
        attempt.id,
        result,
        now="2000-01-01T00:00:04+00:00",
    )
    assert restaged.id == staged.id
    assert restaged.heartbeat_at == staged.heartbeat_at
    assert content_checksum(restaged.accepted_result) == content_checksum(
        staged.accepted_result
    )

    with pytest.raises(
        StateConflictError,
        match="different staged result",
    ):
        store.stage_result(
            attempt.id,
            ExecutionResult(
                status="succeeded",
                summary="different",
                outputs={"x": 2},
            ),
            now="2000-01-01T00:00:04+00:00",
        )


def test_heartbeat_rejects_unknown_reserved_expired_and_backward_attempts(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, _ = _technical_stage(tmp_path)
    policy = ExecutionAttemptPolicy(
        lease_seconds=2,
        heartbeat_seconds=1,
        max_attempts=2,
        abandoned_action="retry",
    )
    store = ExecutionAttemptStore(repository.directory)

    with pytest.raises(StateConflictError, match="unknown ExecutionAttempt"):
        store.heartbeat("missing", now="2000-01-01T00:00:00+00:00")

    reserved = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    with pytest.raises(
        StateConflictError,
        match="only an executing active ExecutionAttempt can heartbeat",
    ):
        store.heartbeat(reserved.id, now="2000-01-01T00:00:01+00:00")

    store.begin_execution(
        reserved.id,
        owner_run_id="owner",
        now="2000-01-01T00:00:01+00:00",
    )
    with pytest.raises(StateConflictError, match="heartbeat cannot move backwards"):
        store.heartbeat(reserved.id, now="2000-01-01T00:00:00+00:00")
    with pytest.raises(StateConflictError, match="expired ExecutionAttempt cannot heartbeat"):
        store.heartbeat(reserved.id, now="2000-01-01T00:00:04+00:00")


def test_stage_result_rejects_invalid_attempt_state_and_lease(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, _ = _technical_stage(tmp_path)
    policy = ExecutionAttemptPolicy(
        lease_seconds=2,
        heartbeat_seconds=1,
        max_attempts=3,
        abandoned_action="retry",
    )
    store = ExecutionAttemptStore(repository.directory)
    result = ExecutionResult(status="succeeded", summary="ok", outputs={})

    with pytest.raises(StateConflictError, match="unknown ExecutionAttempt"):
        store.stage_result(
            "missing",
            result,
            now="2000-01-01T00:00:00+00:00",
        )

    reserved = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="reserved-owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    with pytest.raises(
        StateConflictError,
        match="only an executing active ExecutionAttempt can stage a result",
    ):
        store.stage_result(
            reserved.id,
            result,
            now="2000-01-01T00:00:01+00:00",
        )

    executing = store.begin_execution(
        reserved.id,
        owner_run_id="reserved-owner",
        now="2000-01-01T00:00:01+00:00",
    )
    with pytest.raises(StateConflictError, match="result timestamp cannot move backwards"):
        store.stage_result(
            executing.id,
            result,
            now="2000-01-01T00:00:00+00:00",
        )
    with pytest.raises(
        StateConflictError,
        match="expired ExecutionAttempt cannot stage an execution result",
    ):
        store.stage_result(
            executing.id,
            result,
            now="2000-01-01T00:00:04+00:00",
        )


def test_begin_execution_rejects_unknown_owner_and_backward_fence(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)

    with pytest.raises(StateConflictError, match="unknown ExecutionAttempt"):
        store.begin_execution(
            "missing",
            owner_run_id="owner",
            now="2000-01-01T00:00:00+00:00",
        )

    attempt = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    with pytest.raises(StateConflictError, match="ExecutionAttempt owner changed"):
        store.begin_execution(
            attempt.id,
            owner_run_id="other-owner",
            now="2000-01-01T00:00:01+00:00",
        )

    store.begin_execution(
        attempt.id,
        owner_run_id="owner",
        now="2000-01-01T00:00:02+00:00",
    )
    with pytest.raises(StateConflictError, match="fence cannot move backwards"):
        store.begin_execution(
            attempt.id,
            owner_run_id="owner",
            now="2000-01-01T00:00:01+00:00",
        )


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (None, "policy must be an object"),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 2,
                "max_attempts": 2,
                "abandoned_action": "retry",
                "extra": True,
            },
            "unknown execution attempt policy fields",
        ),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 2,
                "max_attempts": 2,
            },
            "execution attempt policy missing fields",
        ),
        (
            {
                "lease_seconds": 1,
                "heartbeat_seconds": 1,
                "max_attempts": 2,
                "abandoned_action": "retry",
            },
            "lease_seconds must be >= 2",
        ),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 0,
                "max_attempts": 2,
                "abandoned_action": "retry",
            },
            "heartbeat_seconds must be positive",
        ),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 10,
                "max_attempts": 2,
                "abandoned_action": "retry",
            },
            "heartbeat must be shorter",
        ),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 2,
                "max_attempts": 0,
                "abandoned_action": "retry",
            },
            "max_attempts must be positive",
        ),
        (
            {
                "lease_seconds": 10,
                "heartbeat_seconds": 2,
                "max_attempts": 2,
                "abandoned_action": "ignore",
            },
            "abandoned_action is invalid",
        ),
    ],
)
def test_attempt_policy_rejects_invalid_contracts(
    payload: object,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        ExecutionAttemptPolicy.from_mapping(payload)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"id": ""}, "identity is incomplete"),
        ({"attempt_number": 0}, "attempt_number must be positive"),
        ({"reservation_number": 0}, "reservation_number must be positive"),
        ({"cycle_number": -1}, "cycle_number must not be negative"),
        ({"status": "mystery"}, "status is invalid"),
        ({"phase": "mystery"}, "phase is invalid"),
        (
            {
                "heartbeat_at": "1999-12-31T23:59:59+00:00",
            },
            "lease timestamps are inconsistent",
        ),
        (
            {
                "lease_expires_at": "2000-01-01T00:00:00+00:00",
            },
            "lease timestamps are inconsistent",
        ),
        (
            {
                "phase": "reserved",
                "execution_started_at": "2000-01-01T00:00:01+00:00",
            },
            "reserved ExecutionAttempt cannot have execution_started_at",
        ),
        (
            {
                "phase": "executing",
                "execution_started_at": "1999-12-31T23:59:59+00:00",
            },
            "execution_started_at precedes reservation",
        ),
        (
            {
                "accepted_result": {
                    "status": "succeeded",
                    "summary": "staged",
                    "outputs": {},
                },
            },
            "only an executing ExecutionAttempt can stage an accepted result",
        ),
        (
            {
                "completed_at": "2000-01-01T00:00:01+00:00",
            },
            "active ExecutionAttempt cannot be terminal",
        ),
        (
            {
                "status": "abandoned",
                "abandoned_at": "2000-01-01T00:00:01+00:00",
            },
            "abandoned ExecutionAttempt requires a disposition",
        ),
        (
            {
                "status": "completed",
                "phase": "reserved",
                "completed_at": "2000-01-01T00:00:01+00:00",
                "execution_id": "execution-1",
            },
            "completed ExecutionAttempt must have crossed executor boundary",
        ),
    ],
)
def test_attempt_model_rejects_inconsistent_operational_state(
    tmp_path: Path,
    changes: dict[str, object],
    message: str,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    attempt = ExecutionAttemptStore(repository.directory).start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    payload = attempt.to_mapping()
    payload.update(changes)
    with pytest.raises(ValueError, match=message):
        ExecutionAttempt.from_mapping(payload)


def test_record_result_rejects_unowned_unstaged_or_mismatched_execution(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)
    state = repository.current()
    base_execution = {
        "id": "execution-1",
        "status": "succeeded",
        "result_checksum": "",
    }

    with pytest.raises(StateConflictError, match="unknown ExecutionAttempt"):
        store.record_result_if_active(
            repository=repository,
            attempt=ExecutionAttempt.create(
                stage_instance_id=stage.id,
                attempt_number=1,
                owner_run_id="missing",
                policy=policy,
            ),
            execution=base_execution,
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-missing",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )

    reserved = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
    )
    with pytest.raises(
        StateConflictError,
        match="non-executing ExecutionAttempt",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=reserved,
            execution=base_execution,
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-reserved",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )

    executing = store.begin_execution(
        reserved.id,
        owner_run_id="owner",
    )
    with pytest.raises(
        StateConflictError,
        match="StageInstance changed",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=executing,
            execution=base_execution,
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-wrong-stage",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id="other-stage",
            causation_id="cause",
        )

    with pytest.raises(
        StateConflictError,
        match="result was not durably staged",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=executing,
            execution=base_execution,
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-unstaged",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )

    result = ExecutionResult(
        status="succeeded",
        summary="accepted",
        outputs={"artifact": "x"},
    )
    store.stage_result(executing.id, result)

    with pytest.raises(
        StateConflictError,
        match="checksum does not match execution",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=executing,
            execution={
                **base_execution,
                "result_checksum": "sha256:not-the-result",
            },
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-bad-checksum",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )

    result_checksum = content_checksum(result.to_mapping())
    with pytest.raises(
        StateConflictError,
        match="status does not match execution",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=executing,
            execution={
                **base_execution,
                "status": "failed",
                "result_checksum": result_checksum,
            },
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-bad-status",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )

    with pytest.raises(
        StateConflictError,
        match="accepted execution identity is incomplete",
    ):
        store.record_result_if_active(
            repository=repository,
            attempt=executing,
            execution={
                "id": "",
                "status": "succeeded",
                "result_checksum": result_checksum,
            },
            expected_semantic_checksum=state.semantic_checksum,
            run_id="record-missing-id",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id="cause",
        )


def test_attempt_store_rejects_corrupt_persisted_sequences(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)

    def write_raw(payload: object) -> None:
        store.path.parent.mkdir(parents=True, exist_ok=True)
        store.path.write_text(json.dumps(payload), encoding="utf-8")

    write_raw({"schema_version": 999, "attempts": []})
    with pytest.raises(ValueError, match="unsupported execution-attempt store"):
        store.read_all()

    write_raw({"schema_version": 1, "attempts": {}})
    with pytest.raises(
        ValueError,
        match="execution-attempt store attempts must be an array",
    ):
        store.read_all()

    first = ExecutionAttempt.create(
        stage_instance_id=stage.id,
        attempt_number=1,
        reservation_number=1,
        cycle_number=0,
        owner_run_id="owner-one",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    write_raw(
        {
            "schema_version": 1,
            "attempts": [first.to_mapping(), first.to_mapping()],
        }
    )
    with pytest.raises(
        StateConflictError,
        match="execution-attempt ids must be unique",
    ):
        store.read_all()

    non_contiguous_reservation = ExecutionAttempt.create(
        stage_instance_id=stage.id,
        attempt_number=1,
        reservation_number=2,
        cycle_number=0,
        owner_run_id="owner-two",
        policy=policy,
        now="2000-01-01T00:00:01+00:00",
    )
    write_raw(
        {
            "schema_version": 1,
            "attempts": [non_contiguous_reservation.to_mapping()],
        }
    )
    with pytest.raises(
        StateConflictError,
        match="reservation sequence is not contiguous",
    ):
        store.read_all()

    executing_number_two = {
        **first.to_mapping(),
        "id": "execution-attempt-non-contiguous",
        "attempt_number": 2,
        "phase": "executing",
        "execution_started_at": "2000-01-01T00:00:00+00:00",
    }
    write_raw(
        {
            "schema_version": 1,
            "attempts": [executing_number_two],
        }
    )
    with pytest.raises(
        StateConflictError,
        match="execution sequence is not contiguous per cycle",
    ):
        store.read_all()

    second_active = ExecutionAttempt.create(
        stage_instance_id=stage.id,
        attempt_number=1,
        reservation_number=2,
        cycle_number=0,
        owner_run_id="owner-two",
        policy=policy,
        now="2000-01-01T00:00:01+00:00",
    )
    write_raw(
        {
            "schema_version": 1,
            "attempts": [first.to_mapping(), second_active.to_mapping()],
        }
    )
    with pytest.raises(
        StateConflictError,
        match="multiple active execution attempts",
    ):
        store.read_all()


def test_attempt_store_queries_only_live_active_leases(
    tmp_path: Path,
) -> None:
    _, _, _, repository, stage, policy = _technical_stage(tmp_path)
    store = ExecutionAttemptStore(repository.directory)
    assert store.latest(stage.id) is None
    assert store.active_stage_ids(now="2000-01-01T00:00:00+00:00") == frozenset()

    attempt = store.start(
        stage_instance_id=stage.id,
        cycle_number=0,
        owner_run_id="owner",
        policy=policy,
        now="2000-01-01T00:00:00+00:00",
    )
    assert store.latest(stage.id) == attempt
    assert store.active_stage_ids(now="2000-01-01T00:00:01+00:00") == frozenset(
        {stage.id}
    )
    assert store.active_stage_ids(now="2100-01-01T00:00:00+00:00") == frozenset()


def test_attempt_policy_reader_rejects_integer_type_coercion() -> None:
    with pytest.raises(
        ValueError, match="execution attempt policy integer fields must be integers"
    ):
        ExecutionAttemptPolicy.from_mapping(
            {
                "lease_seconds": "300",
                "heartbeat_seconds": 30,
                "max_attempts": 2,
                "abandoned_action": "retry",
            }
        )
