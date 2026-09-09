"""SQLite-specific recovery and concurrency proofs for durable Demand persistence."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import pytest

from agentsorch.lifecycle.durable_persistence import DurableDemandAggregatePersistence
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.persistence import DurableRecord, DurableRecordStore, SQLiteDurableRecordStore
from agentsorch.state import StateConflictError
from tests.harness.builders import synthetic_demand, synthetic_lifecycle


class FailureInjectingDurableStore:
    """Delegate durable store that can fail one canonical-state publication."""

    def __init__(self, delegate: DurableRecordStore) -> None:
        self.delegate = delegate
        self.fail_next_state_current = False
        self.save_calls = 0

    def save(
        self,
        namespace: str,
        key: str,
        payload: Mapping[str, object],
        *,
        schema_version: int = 1,
    ) -> DurableRecord:
        self.save_calls += 1
        if (
            self.fail_next_state_current
            and namespace.endswith(":state")
            and key == "current"
        ):
            self.fail_next_state_current = False
            raise RuntimeError("injected canonical state publication failure")
        return self.delegate.save(
            namespace,
            key,
            payload,
            schema_version=schema_version,
        )

    def load(self, namespace: str, key: str) -> DurableRecord | None:
        return self.delegate.load(namespace, key)

    def delete(self, namespace: str, key: str) -> bool:
        return self.delegate.delete(namespace, key)

    def list(self, namespace: str) -> tuple[DurableRecord, ...]:
        return self.delegate.list(namespace)

    @contextmanager
    def transaction(self) -> Iterator[DurableRecordStore]:
        with self.delegate.transaction():
            yield self


def _repository(
    workspace: Path,
    store: DurableRecordStore,
) -> DemandRepository:
    demand = synthetic_demand()
    return DemandRepository(
        workspace,
        demand.id,
        persistence=DurableDemandAggregatePersistence(store, demand.id),
    )


def test_sqlite_lock_contention_is_bounded_and_reports_path_and_timeout(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    first = SQLiteDurableRecordStore(database, busy_timeout_ms=20)
    second = SQLiteDurableRecordStore(database, busy_timeout_ms=20)
    try:
        with first.transaction():
            first.save("lock-proof", "holder", {"status": "open"})
            started = time.monotonic()
            with (
                pytest.raises(
                    RuntimeError,
                    match=r"durable SQLite store is busy after 20 ms: .*runtime\.db",
                ),
                second.transaction(),
            ):
                pytest.fail("SQLite lock unexpectedly acquired")
            elapsed = time.monotonic() - started

        assert elapsed < 1.0
        second.save("lock-proof", "after-release", {"status": "committed"})
        assert second.load("lock-proof", "after-release") is not None
    finally:
        first.close()
        second.close()


def test_sqlite_restart_between_governed_writes_converges_to_replay(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()

    first_store = SQLiteDurableRecordStore(database)
    try:
        first_repository = _repository(workspace, first_store)
        initial = first_repository.ensure(
            demand=demand,
            lifecycle=lifecycle,
            run_id="run-initial",
        )
    finally:
        first_store.close()

    second_store = SQLiteDurableRecordStore(database)
    try:
        second_repository = _repository(workspace, second_store)
        resumed = second_repository.append(
            event_type="run.resumed",
            payload={},
            run_id="run-after-restart",
            expected_state_version=initial.state_version,
            expected_event_sequence=initial.event_sequence,
        )
    finally:
        second_store.close()

    third_store = SQLiteDurableRecordStore(database)
    try:
        reopened = _repository(workspace, third_store)
        assert reopened.current() == resumed
        assert reopened.replay() == resumed
        assert reopened.events.read_all()[-1].sequence == resumed.event_sequence
        assert "run-after-restart" in resumed.run_ids
    finally:
        third_store.close()


def test_two_sqlite_writers_with_one_precondition_have_exactly_one_winner(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"
    demand = synthetic_demand()

    bootstrap_store = SQLiteDurableRecordStore(database)
    try:
        bootstrap = _repository(workspace, bootstrap_store)
        base = bootstrap.ensure(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            run_id="run-base",
        )
        events_before = bootstrap.events.read_all()
    finally:
        bootstrap_store.close()

    barrier = threading.Barrier(2)

    def write(run_id: str) -> tuple[str, str]:
        store = SQLiteDurableRecordStore(database)
        try:
            repository = _repository(workspace, store)
            barrier.wait(timeout=5)
            try:
                repository.append(
                    event_type="run.resumed",
                    payload={},
                    run_id=run_id,
                    expected_state_version=base.state_version,
                    expected_event_sequence=base.event_sequence,
                )
            except StateConflictError:
                return ("lost", run_id)
            return ("won", run_id)
        finally:
            store.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = tuple(executor.map(write, ("run-a", "run-b")))

    winners = tuple(run_id for status, run_id in results if status == "won")
    losers = tuple(run_id for status, run_id in results if status == "lost")
    assert len(winners) == 1
    assert len(losers) == 1

    reopened_store = SQLiteDurableRecordStore(database)
    try:
        reopened = _repository(workspace, reopened_store)
        committed_events = reopened.events.read_all()
        current = reopened.current()
        assert len(committed_events) == len(events_before) + 1
        assert current == reopened.replay()
        assert winners[0] in current.run_ids
        assert losers[0] not in current.run_ids
        assert committed_events[-1].run_id == winners[0]
    finally:
        reopened_store.close()


def test_interrupted_event_state_publication_rolls_back_after_sqlite_reopen(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"
    delegate = SQLiteDurableRecordStore(database)
    observed = FailureInjectingDurableStore(delegate)
    repository = _repository(workspace, observed)
    demand = synthetic_demand()

    committed = repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-base",
    )
    events_before = repository.events.read_all()
    observed.fail_next_state_current = True

    with pytest.raises(
        RuntimeError,
        match="injected canonical state publication failure",
    ):
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id="run-interrupted",
            expected_state_version=committed.state_version,
            expected_event_sequence=committed.event_sequence,
        )

    delegate.close()

    reopened_store = SQLiteDurableRecordStore(database)
    try:
        reopened = _repository(workspace, reopened_store)
        assert reopened.events.read_all() == events_before
        assert reopened.current() == committed
        assert reopened.replay() == committed
        assert "run-interrupted" not in reopened.current().run_ids
    finally:
        reopened_store.close()


def test_repeated_sqlite_replay_after_restart_performs_no_persistence_writes(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"
    demand = synthetic_demand()

    first_store = SQLiteDurableRecordStore(database)
    try:
        repository = _repository(workspace, first_store)
        committed = repository.ensure(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            run_id="run-base",
        )
    finally:
        first_store.close()

    delegate = SQLiteDurableRecordStore(database)
    observed = FailureInjectingDurableStore(delegate)
    try:
        reopened = _repository(workspace, observed)
        writes_before = observed.save_calls
        first = reopened.replay()
        second = reopened.replay()
        third = reopened.replay()

        assert first == second == third == committed
        assert observed.save_calls == writes_before
    finally:
        delegate.close()


def test_corrupted_sqlite_event_payload_fails_replay_instead_of_repairing_history(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"
    demand = synthetic_demand()

    store = SQLiteDurableRecordStore(database)
    try:
        repository = _repository(workspace, store)
        repository.ensure(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            run_id="run-base",
        )
    finally:
        store.close()

    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            UPDATE durable_records
            SET payload_json = ?
            WHERE namespace = ? AND record_key = ?
            """,
            (
                "{not-json",
                f"demand:{demand.id}:events",
                "00000000000000000001",
            ),
        )

    reopened_store = SQLiteDurableRecordStore(database)
    try:
        reopened = _repository(workspace, reopened_store)
        with pytest.raises(json.JSONDecodeError):
            reopened.replay()
    finally:
        reopened_store.close()
