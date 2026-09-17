"""Durable operational leases for configured lifecycle execution.

Execution attempts deliberately live outside CanonicalDemandState. Lease expiry
and heartbeat depend on wall-clock time, so making them canonical Domain events
would make deterministic replay depend on operational liveness. The attempt
store owns only external-execution coordination. Semantic consequences of
abandonment enter the Demand stream as normal ``stage.ready``/``stage.blocked``
events, while an accepted executor result enters as ``execution.recorded``.

An attempt has two operational phases while it is active:

``reserved``
    The runtime owns a local reservation but has not crossed the external
    executor boundary. Losing this lease is safe to release and never consumes
    the configured ambiguous-execution retry budget.

``executing``
    The runtime has synchronously fenced the reservation immediately before the
    executor call. External execution may have started; losing this lease is
    therefore governed by the configured retry/block policy.

``max_attempts`` is evaluated inside one logical execution/correction cycle.
A physical retry caused by an abandoned lease therefore does not consume a new
lifecycle correction, while a later governed correction starts a fresh attempt
budget.

The local fence deliberately does not claim distributed exactly-once execution:
a process can still be suspended after a successful local fence and before the
external system observes the request. Provider-level idempotency/fencing is a
separate executor concern. This module guarantees that a lease already known to
be stale never crosses the executor boundary and that reserved-only failures are
not treated as ambiguous external executions.

A successfully returned executor result is staged in this operational store
before control leaves the heartbeat boundary. Canonical acceptance then persists
that exact staged payload inside ``execution.recorded``. The staged payload is
proposal/evidence only: it gives recovery durable input for deterministic
post-execution governance but never grants Artifact, Gate, StageOutcome, or
transition authority.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from typing import Self

from agentsorch.contracts import ExecutionResult, content_checksum, stable_id, utc_now
from agentsorch.file_lock import ProcessFileLock
from agentsorch.lifecycle.definitions import StageInstance
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository
from agentsorch.state import StateConflictError


ATTEMPT_STATUSES = frozenset({"active", "completed", "abandoned"})
ATTEMPT_PHASES = frozenset({"reserved", "executing"})
ABANDONED_ACTIONS = frozenset({"retry", "block"})
ATTEMPT_DISPOSITIONS = frozenset({"retry", "block"})

_ATTEMPT_LOCKS: dict[Path, threading.RLock] = {}
_ATTEMPT_LOCKS_GUARD = threading.Lock()


def _attempt_lock(path: Path) -> threading.RLock:
    key = path.resolve()
    with _ATTEMPT_LOCKS_GUARD:
        lock = _ATTEMPT_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _ATTEMPT_LOCKS[key] = lock
        return lock


def _timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise StateConflictError(
            f"invalid execution-attempt timestamp: {value!r}"
        ) from exc
    if parsed.tzinfo is None:
        raise StateConflictError(
            "execution-attempt timestamps must be timezone-aware"
        )
    return parsed


def _future_timestamp(base: str, seconds: int) -> str:
    return (_timestamp(base) + timedelta(seconds=seconds)).isoformat()


def _write_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(
        payload, ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n"
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(rendered, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class ExecutionAttemptPolicy:
    """Configured recovery policy for ambiguous external execution."""

    lease_seconds: int
    heartbeat_seconds: int
    max_attempts: int
    abandoned_action: str

    def __post_init__(self) -> None:
        if self.lease_seconds < 2:
            raise ValueError("execution attempt lease_seconds must be >= 2")
        if self.heartbeat_seconds < 1:
            raise ValueError(
                "execution attempt heartbeat_seconds must be positive"
            )
        if self.heartbeat_seconds >= self.lease_seconds:
            raise ValueError(
                "execution attempt heartbeat must be shorter than its lease"
            )
        if self.max_attempts < 1:
            raise ValueError(
                "execution attempt max_attempts must be positive"
            )
        if self.abandoned_action not in ABANDONED_ACTIONS:
            raise ValueError(
                "execution attempt abandoned_action is invalid"
            )

    @classmethod
    def from_mapping(cls, data: object) -> ExecutionAttemptPolicy:
        """Create an instance from a mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("execution attempt policy must be an object")
        allowed = {
            "lease_seconds",
            "heartbeat_seconds",
            "max_attempts",
            "abandoned_action",
        }
        unknown = set(data) - allowed
        missing = allowed - set(data)
        if unknown:
            raise ValueError(
                f"unknown execution attempt policy fields: {sorted(unknown)!r}"
            )
        if missing:
            raise ValueError(
                f"execution attempt policy missing fields: {sorted(missing)!r}"
            )

        def strict_integer(value: object) -> int:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(
                    "execution attempt policy integer fields must be integers"
                )
            return value

        return cls(
            lease_seconds=strict_integer(data["lease_seconds"]),
            heartbeat_seconds=strict_integer(data["heartbeat_seconds"]),
            max_attempts=strict_integer(data["max_attempts"]),
            abandoned_action=str(data["abandoned_action"]),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {
            "lease_seconds": self.lease_seconds,
            "heartbeat_seconds": self.heartbeat_seconds,
            "max_attempts": self.max_attempts,
            "abandoned_action": self.abandoned_action,
        }


@dataclass(frozen=True)
class ExecutionAttempt:
    """One reservation/execution ownership record for a StageInstance."""

    id: str
    stage_instance_id: str
    attempt_number: int
    owner_run_id: str
    status: str
    started_at: str
    heartbeat_at: str
    lease_expires_at: str
    policy: ExecutionAttemptPolicy
    cycle_number: int = 0
    reservation_number: int = 1
    phase: str = "executing"
    execution_started_at: str = ""
    execution_id: str = ""
    abandoned_at: str = ""
    abandoned_reason: str = ""
    abandoned_disposition: str = ""
    completed_at: str = ""
    accepted_result: dict[str, object] | None = None

    def __post_init__(self) -> None:
        if not self.id or not self.stage_instance_id or not self.owner_run_id:
            raise ValueError("ExecutionAttempt identity is incomplete")
        if self.attempt_number < 1:
            raise ValueError(
                "ExecutionAttempt attempt_number must be positive"
            )
        if self.reservation_number < 1:
            raise ValueError(
                "ExecutionAttempt reservation_number must be positive"
            )
        if self.cycle_number < 0:
            raise ValueError("ExecutionAttempt cycle_number must not be negative")
        if self.status not in ATTEMPT_STATUSES:
            raise ValueError("ExecutionAttempt status is invalid")
        if self.phase not in ATTEMPT_PHASES:
            raise ValueError("ExecutionAttempt phase is invalid")
        started = _timestamp(self.started_at)
        heartbeat = _timestamp(self.heartbeat_at)
        expires = _timestamp(self.lease_expires_at)
        if heartbeat < started or expires <= heartbeat:
            raise ValueError(
                "ExecutionAttempt lease timestamps are inconsistent"
            )
        if self.phase == "reserved" and self.execution_started_at:
            raise ValueError(
                "reserved ExecutionAttempt cannot have execution_started_at"
            )
        if self.phase == "executing" and not self.execution_started_at:
            raise ValueError(
                "executing ExecutionAttempt requires execution_started_at"
            )
        if self.execution_started_at and _timestamp(self.execution_started_at) < started:
            raise ValueError(
                "ExecutionAttempt execution_started_at precedes reservation"
            )
        if self.accepted_result is not None:
            if self.phase != "executing":
                raise ValueError(
                    "only an executing ExecutionAttempt can stage an accepted result"
                )
            if not isinstance(self.accepted_result, dict):
                raise ValueError("ExecutionAttempt accepted_result must be an object")
            ExecutionResult.from_mapping(self.accepted_result)
        if self.status == "active" and (
            self.abandoned_at
            or self.abandoned_disposition
            or self.completed_at
            or self.execution_id
        ):
            raise ValueError(
                "active ExecutionAttempt cannot be terminal"
            )
        if self.status == "abandoned":
            if (
                not self.abandoned_at
                or self.abandoned_disposition not in ATTEMPT_DISPOSITIONS
            ):
                raise ValueError(
                    "abandoned ExecutionAttempt requires a disposition"
                )
            if self.completed_at or self.execution_id:
                raise ValueError(
                    "abandoned ExecutionAttempt cannot be completed"
                )
        if self.status == "completed":
            if self.phase != "executing":
                raise ValueError(
                    "completed ExecutionAttempt must have crossed executor boundary"
                )
            if not self.completed_at or not self.execution_id:
                raise ValueError(
                    "completed ExecutionAttempt requires execution identity"
                )
            if self.accepted_result is None:
                # Historical store-v1 records may predate accepted-result staging.
                # New completed records always retain the exact accepted payload.
                return

    @classmethod
    def create(
        cls,
        *,
        stage_instance_id: str,
        attempt_number: int,
        owner_run_id: str,
        policy: ExecutionAttemptPolicy,
        now: str | None = None,
        cycle_number: int = 0,
        reservation_number: int = 1,
    ) -> ExecutionAttempt:
        """Create a validated instance."""
        started_at = now or utc_now()
        identity = {
            "stage_instance_id": stage_instance_id,
            "cycle_number": cycle_number,
            "attempt_number": attempt_number,
            "reservation_number": reservation_number,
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
            lease_expires_at=_future_timestamp(
                started_at, policy.lease_seconds
            ),
            policy=policy,
            cycle_number=cycle_number,
            reservation_number=reservation_number,
            phase="reserved",
        )

    @classmethod
    def from_mapping(cls, data: object) -> ExecutionAttempt:
        """Create an instance from a mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("ExecutionAttempt must be an object")
        status = str(data["status"])
        started_at = str(data["started_at"])
        # Store v1 initially had no explicit reservation/execution phase. Such
        # records are conservatively interpreted as executions that may have
        # crossed the external boundary.
        phase = str(data.get("phase", "executing"))
        attempt_number = int(str(data["attempt_number"]))
        execution_started_at = str(data.get("execution_started_at", ""))
        if phase == "executing" and not execution_started_at:
            execution_started_at = started_at
        raw_result = data.get("accepted_result")
        accepted_result = (
            {str(key): value for key, value in raw_result.items()}
            if isinstance(raw_result, Mapping)
            else None
        )
        return cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            attempt_number=attempt_number,
            owner_run_id=str(data["owner_run_id"]),
            status=status,
            started_at=started_at,
            heartbeat_at=str(data["heartbeat_at"]),
            lease_expires_at=str(data["lease_expires_at"]),
            policy=ExecutionAttemptPolicy.from_mapping(data["policy"]),
            cycle_number=int(str(data.get("cycle_number", 0))),
            reservation_number=int(
                str(data.get("reservation_number", attempt_number))
            ),
            phase=phase,
            execution_started_at=execution_started_at,
            execution_id=str(data.get("execution_id", "")),
            abandoned_at=str(data.get("abandoned_at", "")),
            abandoned_reason=str(data.get("abandoned_reason", "")),
            abandoned_disposition=str(
                data.get("abandoned_disposition", "")
            ),
            completed_at=str(data.get("completed_at", "")),
            accepted_result=accepted_result,
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        result: dict[str, object] = {
            "id": self.id,
            "stage_instance_id": self.stage_instance_id,
            "attempt_number": self.attempt_number,
            "reservation_number": self.reservation_number,
            "cycle_number": self.cycle_number,
            "owner_run_id": self.owner_run_id,
            "status": self.status,
            "phase": self.phase,
            "started_at": self.started_at,
            "heartbeat_at": self.heartbeat_at,
            "lease_expires_at": self.lease_expires_at,
            "policy": self.policy.to_mapping(),
        }
        for key, value in (
            ("execution_started_at", self.execution_started_at),
            ("execution_id", self.execution_id),
            ("abandoned_at", self.abandoned_at),
            ("abandoned_reason", self.abandoned_reason),
            ("abandoned_disposition", self.abandoned_disposition),
            ("completed_at", self.completed_at),
        ):
            if value:
                result[key] = value
        if self.accepted_result is not None:
            result["accepted_result"] = self.accepted_result
        return result

    def expired(self, *, now: str | None = None) -> bool:
        """Return whether the execution-attempt lease has expired."""
        return _timestamp(now or utc_now()) >= _timestamp(
            self.lease_expires_at
        )


class ExecutionAttemptStore:
    """Atomic operational store for execution ownership and lease state."""

    schema_version = 1

    def __init__(self, demand_directory: Path) -> None:
        """Initialize the ExecutionAttemptStore."""
        self.directory = demand_directory.resolve()
        self.path = self.directory / "execution-attempts.json"
        self._thread_lock = _attempt_lock(self.path)
        self._process_lock = ProcessFileLock(
            self.directory / ".execution-attempts.lock"
        )

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._thread_lock.acquire()
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._process_lock.__enter__()
            try:
                yield
            finally:
                self._process_lock.__exit__(None, None, None)
        finally:
            self._thread_lock.release()

    def _read_locked(self) -> tuple[ExecutionAttempt, ...]:
        if not self.path.is_file():
            return ()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if (
            not isinstance(raw, dict)
            or raw.get("schema_version") != self.schema_version
        ):
            raise ValueError("unsupported execution-attempt store")
        values = raw.get("attempts", [])
        if not isinstance(values, list):
            raise ValueError(
                "execution-attempt store attempts must be an array"
            )
        attempts = tuple(
            ExecutionAttempt.from_mapping(item) for item in values
        )
        ids = tuple(item.id for item in attempts)
        if len(ids) != len(set(ids)):
            raise StateConflictError(
                "execution-attempt ids must be unique"
            )
        reservation_sequences: dict[str, int] = {}
        executing_sequences: dict[tuple[str, int], int] = {}
        active: set[str] = set()
        for attempt in attempts:
            expected_reservation = (
                reservation_sequences.get(attempt.stage_instance_id, 0) + 1
            )
            if attempt.reservation_number != expected_reservation:
                raise StateConflictError(
                    "execution-attempt reservation sequence is not contiguous"
                )
            reservation_sequences[attempt.stage_instance_id] = expected_reservation
            if attempt.phase == "executing":
                key = (attempt.stage_instance_id, attempt.cycle_number)
                expected_attempt = executing_sequences.get(key, 0) + 1
                if attempt.attempt_number != expected_attempt:
                    raise StateConflictError(
                        "execution-attempt execution sequence is not contiguous per cycle"
                    )
                executing_sequences[key] = expected_attempt
            else:
                key = (attempt.stage_instance_id, attempt.cycle_number)
                expected_attempt = executing_sequences.get(key, 0) + 1
                if attempt.attempt_number != expected_attempt:
                    raise StateConflictError(
                        "reserved ExecutionAttempt must target the next execution number"
                    )
            if attempt.status == "active":
                if attempt.stage_instance_id in active:
                    raise StateConflictError(
                        "a StageInstance cannot have multiple active execution attempts"
                    )
                active.add(attempt.stage_instance_id)
        return attempts

    def _write_locked(
        self, attempts: tuple[ExecutionAttempt, ...]
    ) -> None:
        _write_atomic(
            self.path,
            {
                "schema_version": self.schema_version,
                "attempts": [item.to_mapping() for item in attempts],
            },
        )

    def read_all(self) -> tuple[ExecutionAttempt, ...]:
        """Return all persisted records in deterministic order."""
        with self._locked():
            return self._read_locked()

    def attempts_for_stage(
        self, stage_instance_id: str
    ) -> tuple[ExecutionAttempt, ...]:
        """Return attempts associated with a StageInstance."""
        return tuple(
            item
            for item in self.read_all()
            if item.stage_instance_id == stage_instance_id
        )

    def latest(
        self, stage_instance_id: str
    ) -> ExecutionAttempt | None:
        """Return the latest execution attempt when present."""
        values = self.attempts_for_stage(stage_instance_id)
        return values[-1] if values else None

    def active_stage_ids(
        self, *, now: str | None = None
    ) -> frozenset[str]:
        """Return StageInstance identifiers with active attempts."""
        current_time = now or utc_now()
        return frozenset(
            item.stage_instance_id
            for item in self.read_all()
            if item.status == "active"
            and not item.expired(now=current_time)
        )

    @staticmethod
    def _correction_cycle(
        state: CanonicalDemandState, stage_instance_id: str
    ) -> int:
        item = next(
            (
                value
                for value in state.correction_attempts
                if value.get("stage_instance_id") == stage_instance_id
            ),
            None,
        )
        return int(str(item.get("count", 0))) if item is not None else 0

    @staticmethod
    def _next_execution_number(
        values: tuple[ExecutionAttempt, ...],
        *,
        stage_instance_id: str,
        cycle_number: int,
    ) -> int:
        return 1 + max(
            (
                item.attempt_number
                for item in values
                if item.stage_instance_id == stage_instance_id
                and item.cycle_number == cycle_number
                and item.phase == "executing"
            ),
            default=0,
        )

    def start(
        self,
        *,
        stage_instance_id: str,
        cycle_number: int,
        owner_run_id: str,
        policy: ExecutionAttemptPolicy,
        now: str | None = None,
    ) -> ExecutionAttempt:
        """Start a governed execution attempt."""
        if cycle_number < 0:
            raise ValueError("execution attempt cycle_number must not be negative")
        with self._locked():
            values = self._read_locked()
            stage_values = tuple(
                item
                for item in values
                if item.stage_instance_id == stage_instance_id
            )
            if stage_values and stage_values[-1].status == "active":
                raise StateConflictError(
                    "StageInstance already has an active execution attempt"
                )
            attempt_number = self._next_execution_number(
                values,
                stage_instance_id=stage_instance_id,
                cycle_number=cycle_number,
            )
            if attempt_number > policy.max_attempts:
                raise StateConflictError(
                    "execution attempt limit exceeded before reservation"
                )
            attempt = ExecutionAttempt.create(
                stage_instance_id=stage_instance_id,
                attempt_number=attempt_number,
                reservation_number=len(stage_values) + 1,
                cycle_number=cycle_number,
                owner_run_id=owner_run_id,
                policy=policy,
                now=now,
            )
            self._write_locked((*values, attempt))
            return attempt

    def begin_execution(
        self,
        attempt_id: str,
        *,
        owner_run_id: str,
        now: str | None = None,
    ) -> ExecutionAttempt:
        """Synchronously fence one reservation before the executor boundary."""

        requested_execution_started_at = now
        with self._locked():
            values = self._read_locked()
            current = next(
                (item for item in values if item.id == attempt_id), None
            )
            if current is None:
                raise StateConflictError("unknown ExecutionAttempt")
            execution_started_at = requested_execution_started_at or utc_now()
            if requested_execution_started_at is None:
                floor = (
                    current.heartbeat_at
                    if current.phase == "executing"
                    else current.started_at
                )
                if _timestamp(execution_started_at) < _timestamp(floor):
                    execution_started_at = floor
            if current.owner_run_id != owner_run_id:
                raise StateConflictError("ExecutionAttempt owner changed")
            if current.status != "active":
                raise StateConflictError(
                    "only an active ExecutionAttempt can begin execution"
                )
            if current.expired(now=execution_started_at):
                raise StateConflictError(
                    "expired ExecutionAttempt cannot cross executor boundary"
                )
            if current.attempt_number > current.policy.max_attempts:
                raise StateConflictError(
                    "execution attempt limit exceeded before executor call"
                )
            if current.phase == "reserved":
                expected = self._next_execution_number(
                    values,
                    stage_instance_id=current.stage_instance_id,
                    cycle_number=current.cycle_number,
                )
                if current.attempt_number != expected:
                    raise StateConflictError(
                        "ExecutionAttempt reservation lost its execution slot"
                    )
                updated = replace(
                    current,
                    phase="executing",
                    execution_started_at=execution_started_at,
                    heartbeat_at=execution_started_at,
                    lease_expires_at=_future_timestamp(
                        execution_started_at, current.policy.lease_seconds
                    ),
                )
            else:
                if _timestamp(execution_started_at) < _timestamp(
                    current.heartbeat_at
                ):
                    raise StateConflictError(
                        "ExecutionAttempt fence cannot move backwards"
                    )
                updated = replace(
                    current,
                    heartbeat_at=execution_started_at,
                    lease_expires_at=_future_timestamp(
                        execution_started_at, current.policy.lease_seconds
                    ),
                )
            self._write_locked(
                tuple(
                    updated if item.id == attempt_id else item
                    for item in values
                )
            )
            return updated

    def heartbeat(
        self, attempt_id: str, *, now: str | None = None
    ) -> ExecutionAttempt:
        """Refresh the active execution-attempt lease."""
        requested_heartbeat_at = now
        with self._locked():
            values = self._read_locked()
            current = next(
                (item for item in values if item.id == attempt_id), None
            )
            if current is None:
                raise StateConflictError("unknown ExecutionAttempt")
            heartbeat_at = requested_heartbeat_at or utc_now()
            if (
                requested_heartbeat_at is None
                and _timestamp(heartbeat_at) < _timestamp(current.heartbeat_at)
            ):
                heartbeat_at = current.heartbeat_at
            if current.status != "active" or current.phase != "executing":
                raise StateConflictError(
                    "only an executing active ExecutionAttempt can heartbeat"
                )
            if current.expired(now=heartbeat_at):
                raise StateConflictError(
                    "expired ExecutionAttempt cannot heartbeat"
                )
            if _timestamp(heartbeat_at) < _timestamp(current.heartbeat_at):
                raise StateConflictError(
                    "ExecutionAttempt heartbeat cannot move backwards"
                )
            updated = replace(
                current,
                heartbeat_at=heartbeat_at,
                lease_expires_at=_future_timestamp(
                    heartbeat_at, current.policy.lease_seconds
                ),
            )
            self._write_locked(
                tuple(
                    updated if item.id == attempt_id else item
                    for item in values
                )
            )
            return updated

    def stage_result(
        self,
        attempt_id: str,
        result: ExecutionResult,
        *,
        now: str | None = None,
    ) -> ExecutionAttempt:
        """Durably stage one returned result while the executor lease is live."""

        result_mapping = result.to_mapping()
        requested_result_at = now
        with self._locked():
            values = self._read_locked()
            current = next(
                (item for item in values if item.id == attempt_id), None
            )
            if current is None:
                raise StateConflictError("unknown ExecutionAttempt")
            result_at = requested_result_at or utc_now()
            if (
                requested_result_at is None
                and _timestamp(result_at) < _timestamp(current.heartbeat_at)
            ):
                result_at = current.heartbeat_at
            if current.status != "active" or current.phase != "executing":
                raise StateConflictError(
                    "only an executing active ExecutionAttempt can stage a result"
                )
            if current.expired(now=result_at):
                raise StateConflictError(
                    "expired ExecutionAttempt cannot stage an execution result"
                )
            if current.accepted_result is not None:
                if content_checksum(current.accepted_result) != content_checksum(
                    result_mapping
                ):
                    raise StateConflictError(
                        "ExecutionAttempt returned a different staged result"
                    )
                return current
            if _timestamp(result_at) < _timestamp(current.heartbeat_at):
                raise StateConflictError(
                    "ExecutionAttempt result timestamp cannot move backwards"
                )
            updated = replace(
                current,
                accepted_result=result_mapping,
                heartbeat_at=result_at,
                lease_expires_at=_future_timestamp(
                    result_at, current.policy.lease_seconds
                ),
            )
            self._write_locked(
                tuple(
                    updated if item.id == attempt_id else item
                    for item in values
                )
            )
            return updated

    def _publish_abandoned_effect_locked(
        self,
        *,
        repository: DemandRepository,
        stage: StageInstance,
        attempt: ExecutionAttempt,
        run_id: str,
    ) -> CanonicalDemandState:
        state = repository.current()
        current_stage = state.stage(stage.id)
        if attempt.phase == "reserved":
            if current_stage.status == "running":
                return repository.append(
                    event_type="stage.ready",
                    payload={
                        "stage_instance_id": stage.id,
                        "reason": attempt.abandoned_reason,
                        "execution_attempt_id": attempt.id,
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=attempt.id,
                    correlation_id=attempt.id,
                )
            return state
        if attempt.abandoned_disposition == "retry":
            if current_stage.status == "running":
                return repository.append(
                    event_type="stage.ready",
                    payload={
                        "stage_instance_id": stage.id,
                        "reason": attempt.abandoned_reason,
                        "execution_attempt_id": attempt.id,
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=attempt.id,
                    correlation_id=attempt.id,
                )
            return state
        if current_stage.status in {"running", "ready"}:
            return repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": attempt.abandoned_reason,
                    "execution_attempt_id": attempt.id,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=attempt.id,
                correlation_id=attempt.id,
            )
        return state

    def _repair_missing_correction_reservation_locked(
        self,
        *,
        repository: DemandRepository,
        stage: StageInstance,
        values: tuple[ExecutionAttempt, ...],
        current_time: str,
    ) -> tuple[tuple[ExecutionAttempt, ...], ExecutionAttempt | None]:
        """Bridge correction-recorded -> reservation crash without CDS rewrites."""

        state = repository.current()
        correction_cycle = self._correction_cycle(state, stage.id)
        stage_values = tuple(
            item for item in values if item.stage_instance_id == stage.id
        )
        max_cycle = max((item.cycle_number for item in stage_values), default=0)
        if correction_cycle <= max_cycle:
            return values, None
        if correction_cycle != max_cycle + 1:
            raise StateConflictError(
                "correction history advanced beyond recoverable execution-attempt cycle"
            )
        if state.stage(stage.id).status != "ready":
            raise StateConflictError(
                "missing correction reservation requires READY StageInstance"
            )
        policy = (
            stage_values[-1].policy
            if stage_values
            else None
        )
        if policy is None:
            return values, None
        attempt_number = self._next_execution_number(
            values,
            stage_instance_id=stage.id,
            cycle_number=correction_cycle,
        )
        recovered = ExecutionAttempt.create(
            stage_instance_id=stage.id,
            attempt_number=attempt_number,
            reservation_number=len(stage_values) + 1,
            cycle_number=correction_cycle,
            owner_run_id="recovery-reservation",
            policy=policy,
            now=current_time,
        )
        recovered = replace(
            recovered,
            status="abandoned",
            abandoned_at=current_time,
            abandoned_reason="execution_attempt_reservation_missing",
            abandoned_disposition="retry",
        )
        updated = (*values, recovered)
        self._write_locked(updated)
        return updated, recovered

    def abandon_if_expired(
        self,
        *,
        repository: DemandRepository,
        stage: StageInstance,
        run_id: str,
        now: str | None = None,
    ) -> tuple[CanonicalDemandState, ExecutionAttempt | None]:
        """Reconcile expired ownership and publish its semantic disposition.

        Reserved-only ownership is safe to release and therefore always returns
        the Stage to READY (when it had already been claimed). Only an attempt
        that crossed ``begin_execution`` is subject to ``abandoned_action`` and
        ``max_attempts``.

        A returned/staged result is never retried blindly: the external call is
        known to have completed even if canonical ``execution.recorded`` was not
        persisted. Such a split fails closed instead of issuing a second call.

        The operational terminal record is written before the canonical stage
        effect. Re-entry repairs a crash in that split by republishing the
        missing ``stage.ready``/``stage.blocked`` effect idempotently.
        """

        current_time = now or utc_now()
        with self._locked():
            values = self._read_locked()
            values, recovered = self._repair_missing_correction_reservation_locked(
                repository=repository,
                stage=stage,
                values=values,
                current_time=current_time,
            )
            stage_values = tuple(
                item
                for item in values
                if item.stage_instance_id == stage.id
            )
            if not stage_values:
                return repository.current(), None
            attempt = recovered or stage_values[-1]

            state = repository.current()
            recorded_event = next(
                (
                    event
                    for event in reversed(repository.events.read_all())
                    if event.type == "execution.recorded"
                    and event.stage_instance_id == stage.id
                    and event.correlation_id == attempt.id
                ),
                None,
            )
            if recorded_event is not None:
                raw_execution = recorded_event.payload.get("execution", {})
                if not isinstance(raw_execution, Mapping):
                    raise StateConflictError(
                        "recorded execution payload is invalid"
                    )
                recorded = {
                    str(key): value for key, value in raw_execution.items()
                }
                if attempt.phase != "executing":
                    raise StateConflictError(
                        "reserved ExecutionAttempt has a recorded execution"
                    )
                if attempt.status == "abandoned":
                    raise StateConflictError(
                        "an abandoned ExecutionAttempt has a recorded execution"
                    )
                if attempt.status != "completed":
                    attempt = replace(
                        attempt,
                        status="completed",
                        execution_id=str(recorded.get("id", "")),
                        completed_at=state.updated_at or current_time,
                    )
                    self._write_locked(
                        tuple(
                            attempt if item.id == attempt.id else item
                            for item in values
                        )
                    )
                return state, attempt

            if attempt.status == "abandoned":
                return (
                    self._publish_abandoned_effect_locked(
                        repository=repository,
                        stage=stage,
                        attempt=attempt,
                        run_id=run_id,
                    ),
                    attempt,
                )
            if (
                attempt.status != "active"
                or not attempt.expired(now=current_time)
            ):
                return state, attempt

            if attempt.phase == "reserved":
                disposition = "retry"
                reason = "execution_attempt_reservation_expired"
            elif attempt.accepted_result is not None:
                disposition = "block"
                reason = "execution_attempt_abandoned"
            else:
                retry_allowed = (
                    attempt.policy.abandoned_action == "retry"
                    and attempt.attempt_number < attempt.policy.max_attempts
                )
                disposition = "retry" if retry_allowed else "block"
                reason = (
                    "execution_attempt_abandoned"
                    if retry_allowed
                    or attempt.policy.abandoned_action == "block"
                    else "execution_attempt_limit_exceeded"
                )
            abandoned = replace(
                attempt,
                status="abandoned",
                abandoned_at=current_time,
                abandoned_reason=reason,
                abandoned_disposition=disposition,
            )
            self._write_locked(
                tuple(
                    abandoned if item.id == attempt.id else item
                    for item in values
                )
            )
            return (
                self._publish_abandoned_effect_locked(
                    repository=repository,
                    stage=stage,
                    attempt=abandoned,
                    run_id=run_id,
                ),
                abandoned,
            )

    def record_result_if_active(
        self,
        *,
        repository: DemandRepository,
        attempt: ExecutionAttempt,
        execution: dict[str, object],
        expected_semantic_checksum: str,
        run_id: str,
        lifecycle_instance_id: str,
        stage_instance_id: str,
        causation_id: str,
        current_guard: Callable[[CanonicalDemandState], None] | None = None,
        before_record: Callable[[], None] | None = None,
    ) -> CanonicalDemandState:
        """Accept a staged result and fenced effect while its live lease owns completion."""

        completed_at = utc_now()
        with self._locked():
            values = self._read_locked()
            current = next(
                (item for item in values if item.id == attempt.id), None
            )
            if current is None:
                raise StateConflictError("unknown ExecutionAttempt")
            if current.status != "active" or current.phase != "executing":
                raise StateConflictError(
                    "execution result belongs to a non-executing ExecutionAttempt"
                )
            if current.expired(now=completed_at):
                raise StateConflictError(
                    "execution result belongs to an expired ExecutionAttempt"
                )
            if current.stage_instance_id != stage_instance_id:
                raise StateConflictError(
                    "ExecutionAttempt StageInstance changed"
                )
            if current.accepted_result is None:
                raise StateConflictError(
                    "ExecutionAttempt result was not durably staged"
                )
            expected_result_checksum = str(execution.get("result_checksum", ""))
            if (
                not expected_result_checksum
                or content_checksum(current.accepted_result) != expected_result_checksum
            ):
                raise StateConflictError(
                    "staged ExecutionAttempt result checksum does not match execution"
                )
            accepted = ExecutionResult.from_mapping(current.accepted_result)
            if accepted.status != str(execution.get("status", "")):
                raise StateConflictError(
                    "staged ExecutionAttempt result status does not match execution"
                )
            execution_id = str(execution.get("id", ""))
            if not execution_id:
                raise StateConflictError(
                    "accepted execution identity is incomplete"
                )
            state = repository.append_if_semantic_checksum(
                expected_semantic_checksum=expected_semantic_checksum,
                event_type="execution.recorded",
                payload={
                    "execution": execution,
                    "accepted_result": current.accepted_result,
                },
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id,
                stage_instance_id=stage_instance_id,
                execution_id=execution_id,
                causation_id=causation_id,
                correlation_id=current.id,
                current_guard=current_guard,
                before_append=before_record,
            )
            completed = replace(
                current,
                status="completed",
                execution_id=execution_id,
                completed_at=state.updated_at or completed_at,
            )
            self._write_locked(
                tuple(
                    completed if item.id == current.id else item
                    for item in values
                )
            )
            return state

    def recover_staged_result(
        self,
        *,
        repository: DemandRepository,
        attempt: ExecutionAttempt,
        execution: dict[str, object],
        expected_semantic_checksum: str,
        run_id: str,
        lifecycle_instance_id: str,
        stage_instance_id: str,
        causation_id: str,
        current_guard: Callable[[CanonicalDemandState], None],
        before_record: Callable[[], None] | None = None,
    ) -> CanonicalDemandState:
        """Recover one durably returned result without rerunning its executor.

        Unlike live completion, recovery may accept an expired lease because the
        immutable accepted result proves the call returned. Attempt ownership and
        the Demand append remain locked so concurrent recoverers cannot publish or
        promote twice.
        """

        completed_at = utc_now()
        with self._locked():
            values = self._read_locked()
            current = next((item for item in values if item.id == attempt.id), None)
            if current is None:
                raise StateConflictError("unknown ExecutionAttempt")
            execution_id = str(execution.get("id", ""))
            recorded = next(
                (
                    event
                    for event in reversed(repository.events.read_all())
                    if event.type == "execution.recorded"
                    and event.correlation_id == current.id
                ),
                None,
            )
            if recorded is not None:
                if (
                    recorded.execution_id != execution_id
                    or recorded.payload.get("execution") != execution
                    or recorded.payload.get("accepted_result") != current.accepted_result
                ):
                    raise StateConflictError(
                        "recorded execution does not match staged recovery facts"
                    )
                if current.status != "completed":
                    completed = replace(
                        current,
                        status="completed",
                        execution_id=execution_id,
                        completed_at=repository.current().updated_at or completed_at,
                    )
                    self._write_locked(
                        tuple(
                            completed if item.id == current.id else item
                            for item in values
                        )
                    )
                return repository.current()
            if current.status != "active" or current.phase != "executing":
                raise StateConflictError(
                    "staged recovery belongs to a non-executing ExecutionAttempt"
                )
            if current.stage_instance_id != stage_instance_id:
                raise StateConflictError("ExecutionAttempt StageInstance changed")
            if current.accepted_result is None:
                raise StateConflictError("ExecutionAttempt result was not durably staged")
            expected_result_checksum = str(execution.get("result_checksum", ""))
            if (
                not execution_id
                or not expected_result_checksum
                or content_checksum(current.accepted_result) != expected_result_checksum
            ):
                raise StateConflictError(
                    "staged ExecutionAttempt result checksum does not match execution"
                )
            accepted = ExecutionResult.from_mapping(current.accepted_result)
            if accepted.status != str(execution.get("status", "")):
                raise StateConflictError(
                    "staged ExecutionAttempt result status does not match execution"
                )
            state = repository.append_if_semantic_checksum(
                expected_semantic_checksum=expected_semantic_checksum,
                event_type="execution.recorded",
                payload={
                    "execution": execution,
                    "accepted_result": current.accepted_result,
                },
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id,
                stage_instance_id=stage_instance_id,
                execution_id=execution_id,
                causation_id=causation_id,
                correlation_id=current.id,
                current_guard=current_guard,
                before_append=before_record,
            )
            completed = replace(
                current,
                status="completed",
                execution_id=execution_id,
                completed_at=state.updated_at or completed_at,
            )
            self._write_locked(
                tuple(
                    completed if item.id == current.id else item for item in values
                )
            )
            return state


class ExecutionAttemptHeartbeat:
    """Fence then renew one lease while this process owns the executor call."""

    def __init__(
        self,
        *,
        store: ExecutionAttemptStore,
        attempt: ExecutionAttempt,
    ) -> None:
        """Initialize the ExecutionAttemptHeartbeat."""
        self.store = store
        self.attempt = attempt
        self._stop = Event()
        self._thread = Thread(
            target=self._loop,
            name=f"agentsorch-heartbeat-{attempt.id}",
            daemon=True,
        )

    def __enter__(self) -> Self:
        self.attempt = self.store.begin_execution(
            self.attempt.id,
            owner_run_id=self.attempt.owner_run_id,
        )
        self._thread.start()
        return self

    def __exit__(
        self, exc_type: object, exc: object, traceback: object
    ) -> None:
        del exc_type, exc, traceback
        self._stop.set()
        self._thread.join(
            timeout=max(
                1.0,
                float(self.attempt.policy.heartbeat_seconds) * 2,
            )
        )

    def _loop(self) -> None:
        interval = float(self.attempt.policy.heartbeat_seconds)
        while not self._stop.wait(interval):
            try:
                self.store.heartbeat(self.attempt.id)
            except (StateConflictError, ValueError):
                return


def execute_with_heartbeat(
    *,
    store: ExecutionAttemptStore,
    attempt: ExecutionAttempt,
    invoke: Callable[[], ExecutionResult],
) -> ExecutionResult:
    """Execute a callable while maintaining its attempt heartbeat."""
    with ExecutionAttemptHeartbeat(store=store, attempt=attempt):
        result = invoke()
        store.stage_result(attempt.id, result)
        return result
