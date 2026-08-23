"""Durable execution-attempt leases for configured lifecycle execution.

ExecutionAttempt is operational control state, not executor authority. Attempts
never decide lifecycle outcomes. They only prevent ambiguous duplicate external
execution and provide bounded recovery when the runtime process disappears.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Event, Thread
from typing import Protocol

from agentsorch.contracts import ExecutionResult, stable_id, utc_now
from agentsorch.lifecycle.definitions import ExecutionContextEnvelope
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository
from agentsorch.state import StateConflictError


ATTEMPT_STATUSES = frozenset({"active", "completed", "abandoned"})
ABANDONED_ACTIONS = frozenset({"retry", "block"})


def _timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise StateConflictError(f"invalid execution-attempt timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise StateConflictError("execution-attempt timestamps must be timezone-aware")
    return parsed


def _future_timestamp(base: str, seconds: int) -> str:
    return (_timestamp(base) + timedelta(seconds=seconds)).isoformat()


@dataclass(frozen=True)
class ExecutionAttemptPolicy:
    """Configured ownership/recovery policy for one external execution attempt."""

    lease_seconds: int
    heartbeat_seconds: int
    max_attempts: int
    abandoned_action: str

    def __post_init__(self) -> None:
        if self.lease_seconds < 2:
            raise ValueError("execution attempt lease_seconds must be >= 2")
        if self.heartbeat_seconds < 1:
            raise ValueError("execution attempt heartbeat_seconds must be positive")
        if self.heartbeat_seconds >= self.lease_seconds:
            raise ValueError("execution attempt heartbeat must be shorter than its lease")
        if self.max_attempts < 1:
            raise ValueError("execution attempt max_attempts must be positive")
        if self.abandoned_action not in ABANDONED_ACTIONS:
            raise ValueError("execution attempt abandoned_action is invalid")

    @classmethod
    def from_mapping(cls, data: object) -> ExecutionAttemptPolicy:
        if not isinstance(data, dict):
            raise ValueError("execution attempt policy must be an object")
        allowed = {
            "lease_seconds",
            "heartbeat_seconds",
            "max_attempts",
            "abandoned_action",
        }
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(
                f"unknown execution attempt policy fields: {sorted(unknown)!r}"
            )
        return cls(
            lease_seconds=int(str(data["lease_seconds"])),
            heartbeat_seconds=int(str(data["heartbeat_seconds"])),
            max_attempts=int(str(data["max_attempts"])),
            abandoned_action=str(data["abandoned_action"]),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "lease_seconds": self.lease_seconds,
            "heartbeat_seconds": self.heartbeat_seconds,
            "max_attempts": self.max_attempts,
            "abandoned_action": self.abandoned_action,
        }


@dataclass(frozen=True)
class ExecutionAttempt:
    """One physical attempt to obtain a result for a StageInstance."""

    id: str
    stage_instance_id: str
    attempt_number: int
    owner_run_id: str
    status: str
    started_at: str
    heartbeat_at: str
    lease_expires_at: str
    policy: ExecutionAttemptPolicy
    execution_id: str = ""
    abandoned_at: str = ""
    abandoned_reason: str = ""
    completed_at: str = ""

    def __post_init__(self) -> None:
        if not self.id or not self.stage_instance_id or not self.owner_run_id:
            raise ValueError("ExecutionAttempt identity is incomplete")
        if self.attempt_number < 1:
            raise ValueError("ExecutionAttempt attempt_number must be positive")
        if self.status not in ATTEMPT_STATUSES:
            raise ValueError("ExecutionAttempt status is invalid")
        started = _timestamp(self.started_at)
        heartbeat = _timestamp(self.heartbeat_at)
        expires = _timestamp(self.lease_expires_at)
        if heartbeat < started or expires <= heartbeat:
            raise ValueError("ExecutionAttempt lease timestamps are inconsistent")
        if self.status == "active" and (self.abandoned_at or self.completed_at):
            raise ValueError("active ExecutionAttempt cannot be terminal")
        if self.status == "abandoned" and not self.abandoned_at:
            raise ValueError("abandoned ExecutionAttempt requires abandoned_at")
        if self.status == "completed" and (not self.completed_at or not self.execution_id):
            raise ValueError("completed ExecutionAttempt requires execution identity")

    @classmethod
    def create(
        cls,
        *,
        stage_instance_id: str,
        attempt_number: int,
        owner_run_id: str,
        policy: ExecutionAttemptPolicy,
        now: str | None = None,
    ) -> ExecutionAttempt:
        started_at = now or utc_now()
        identity = {
            "stage_instance_id": stage_instance_id,
            "attempt_number": attempt_number,
            "owner_run_id": owner_run_id,
            "started_at": started_at,
        }
        return cls(
            id=stable_id("execution-attempt", identity),
            stage_instance_id=stage_instance_id,
            attempt_number=attempt_number,
            owner_run_id=owner_run_id,
            status="active",
            started_at=started_at,
            heartbeat_at=started_at,
            lease_expires_at=_future_timestamp(started_at, policy.lease_seconds),
            policy=policy,
        )

    @classmethod
    def from_mapping(cls, data: object) -> ExecutionAttempt:
        if not isinstance(data, dict):
            raise ValueError("ExecutionAttempt must be an object")
        return cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            attempt_number=int(str(data["attempt_number"])),
            owner_run_id=str(data["owner_run_id"]),
            status=str(data["status"]),
            started_at=str(data["started_at"]),
            heartbeat_at=str(data["heartbeat_at"]),
            lease_expires_at=str(data["lease_expires_at"]),
            policy=ExecutionAttemptPolicy.from_mapping(data["policy"]),
            execution_id=str(data.get("execution_id", "")),
            abandoned_at=str(data.get("abandoned_at", "")),
            abandoned_reason=str(data.get("abandoned_reason", "")),
            completed_at=str(data.get("completed_at", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "stage_instance_id": self.stage_instance_id,
            "attempt_number": self.attempt_number,
            "owner_run_id": self.owner_run_id,
            "status": self.status,
            "started_at": self.started_at,
            "heartbeat_at": self.heartbeat_at,
            "lease_expires_at": self.lease_expires_at,
            "policy": self.policy.to_mapping(),
        }
        if self.execution_id:
            result["execution_id"] = self.execution_id
        if self.abandoned_at:
            result["abandoned_at"] = self.abandoned_at
        if self.abandoned_reason:
            result["abandoned_reason"] = self.abandoned_reason
        if self.completed_at:
            result["completed_at"] = self.completed_at
        return result

    def expired(self, *, now: str | None = None) -> bool:
        return _timestamp(now or utc_now()) >= _timestamp(self.lease_expires_at)


class _LifecycleExecutor(Protocol):
    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult: ...


def attempts_for_stage(
    state: CanonicalDemandState, stage_instance_id: str
) -> tuple[ExecutionAttempt, ...]:
    attempts = tuple(
        ExecutionAttempt.from_mapping(item)
        for item in state.execution_attempt_refs
        if item.get("stage_instance_id") == stage_instance_id
    )
    return tuple(sorted(attempts, key=lambda item: item.attempt_number))


def latest_attempt(
    state: CanonicalDemandState, stage_instance_id: str
) -> ExecutionAttempt | None:
    attempts = attempts_for_stage(state, stage_instance_id)
    return attempts[-1] if attempts else None


def next_attempt_number(state: CanonicalDemandState, stage_instance_id: str) -> int:
    current = attempts_for_stage(state, stage_instance_id)
    return (current[-1].attempt_number + 1) if current else 1


class ExecutionAttemptHeartbeat:
    """Renew an active lease while the owning runtime is alive.

    The heartbeat proves ownership/liveness of the runtime process. It is not an
    executor progress signal and does not change the Demand semantic checksum.
    """

    def __init__(
        self,
        *,
        repository: DemandRepository,
        attempt: ExecutionAttempt,
        run_id: str,
    ) -> None:
        self.repository = repository
        self.attempt = attempt
        self.run_id = run_id
        self._stop = Event()
        self._thread = Thread(
            target=self._loop,
            name=f"agentsorch-heartbeat-{attempt.id}",
            daemon=True,
        )

    def __enter__(self) -> ExecutionAttemptHeartbeat:
        self._thread.start()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        del exc_type, exc, traceback
        self._stop.set()
        self._thread.join(timeout=max(1.0, float(self.attempt.policy.heartbeat_seconds) * 2))

    def _loop(self) -> None:
        interval = float(self.attempt.policy.heartbeat_seconds)
        while not self._stop.wait(interval):
            try:
                state = self.repository.current()
                current = next(
                    (
                        ExecutionAttempt.from_mapping(item)
                        for item in state.execution_attempt_refs
                        if item.get("id") == self.attempt.id
                    ),
                    None,
                )
                if current is None or current.status != "active":
                    return
                heartbeat_at = utc_now()
                self.repository.append(
                    event_type="execution.attempt.heartbeat",
                    payload={
                        "attempt_id": current.id,
                        "heartbeat_at": heartbeat_at,
                        "lease_expires_at": _future_timestamp(
                            heartbeat_at, current.policy.lease_seconds
                        ),
                    },
                    run_id=self.run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=current.stage_instance_id,
                    causation_id=current.id,
                    correlation_id=current.id,
                    expected_state_version=state.state_version,
                    expected_event_sequence=state.event_sequence,
                )
            except (StateConflictError, ValueError):
                # A concurrent completion/abandon wins. A subsequent loop will
                # observe the canonical attempt status and stop if terminal.
                continue


def execute_with_heartbeat(
    *,
    repository: DemandRepository,
    attempt: ExecutionAttempt,
    run_id: str,
    executor: _LifecycleExecutor,
    envelope: ExecutionContextEnvelope,
) -> ExecutionResult:
    with ExecutionAttemptHeartbeat(
        repository=repository,
        attempt=attempt,
        run_id=run_id,
    ):
        return executor.execute(envelope)
