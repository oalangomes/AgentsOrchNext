"""Executable contract for backend-neutral durable Demand aggregate persistence."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import pytest

from agentsorch.lifecycle import runtime as lifecycle_runtime_module
from agentsorch.lifecycle.durable_persistence import DurableDemandAggregatePersistence
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.persistence import (
    DurableRecord,
    DurableRecordStore,
    InMemoryDurableRecordStore,
    SQLiteDurableRecordStore,
)
from agentsorch.state import StateConflictError
from tests.harness.builders import (
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
    synthetic_resolution_registry,
)


class ObservedDurableStore:
    """Delegate store that can inject one state-current failure and count writes."""

    def __init__(self, delegate: DurableRecordStore) -> None:
        self.delegate = delegate
        self.fail_next_state_current = False
        self.fail_event_key: str | None = None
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
        if self.fail_next_state_current and namespace.endswith(":state") and key == "current":
            self.fail_next_state_current = False
            raise RuntimeError("injected canonical state persistence failure")
        if (
            self.fail_event_key is not None
            and namespace.endswith(":events")
            and key == self.fail_event_key
        ):
            self.fail_event_key = None
            raise RuntimeError("injected Demand event persistence failure")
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


@pytest.fixture(params=("memory", "sqlite"))
def durable_store(
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> Iterator[DurableRecordStore]:
    if request.param == "memory":
        yield InMemoryDurableRecordStore()
        return

    store = SQLiteDurableRecordStore(tmp_path / "runtime.db")
    try:
        yield store
    finally:
        store.close()


def _durable_repository(
    workspace: Path,
    store: DurableRecordStore,
) -> DemandRepository:
    demand = synthetic_demand()
    return DemandRepository(
        workspace,
        demand.id,
        persistence=DurableDemandAggregatePersistence(store, demand.id),
    )


def test_file_and_durable_backends_preserve_full_lifecycle_progression(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()
    file_workspace = tmp_path / "file"
    durable_workspace = tmp_path / "durable"

    file_state = GovernedLifecycleRuntime(
        file_workspace,
        resolution_registry=synthetic_resolution_registry(),
    ).advance(
        demand=demand,
        lifecycle=lifecycle,
        source_artifact=source_artifact(),
        run_id="run-1",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    file_repository = DemandRepository(file_workspace, demand.id)

    store = InMemoryDurableRecordStore()
    original_repository = DemandRepository

    def durable_repository_factory(workspace: Path, demand_id: str) -> DemandRepository:
        return original_repository(
            workspace,
            demand_id,
            persistence=DurableDemandAggregatePersistence(store, demand_id),
        )

    monkeypatch.setattr(
        lifecycle_runtime_module,
        "DemandRepository",
        durable_repository_factory,
    )
    durable_state = GovernedLifecycleRuntime(
        durable_workspace,
        resolution_registry=synthetic_resolution_registry(),
    ).advance(
        demand=demand,
        lifecycle=lifecycle,
        source_artifact=source_artifact(),
        run_id="run-1",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    durable_repository = durable_repository_factory(durable_workspace, demand.id)

    assert [event.type for event in file_repository.events.read_all()] == [
        event.type for event in durable_repository.events.read_all()
    ]
    assert durable_state.demand_status == file_state.demand_status == "completed"
    assert [stage.status for stage in durable_state.stage_instances] == [
        stage.status for stage in file_state.stage_instances
    ]
    assert durable_state.approved_artifact_ids == file_state.approved_artifact_ids
    assert [gate.outcome for gate in durable_state.gate_evaluations] == [
        gate.outcome for gate in file_state.gate_evaluations
    ]
    assert [outcome.outcome for outcome in durable_state.stage_outcomes] == [
        outcome.outcome for outcome in file_state.stage_outcomes
    ]
    assert [transition.terminal_status for transition in durable_state.transitions] == [
        transition.terminal_status for transition in file_state.transitions
    ]
    assert durable_state.semantic_checksum == file_state.semantic_checksum

    durable_events = durable_repository.events.read_all()
    file_events = file_repository.events.read_all()
    assert [event.sequence for event in durable_events] == list(
        range(1, len(durable_events) + 1)
    )
    assert [event.sequence for event in file_events] == list(
        range(1, len(file_events) + 1)
    )
    assert durable_repository.replay().checksum == durable_state.checksum
    assert file_repository.replay().checksum == file_state.checksum


def test_durable_repository_reopens_without_file_backed_aggregate_state(
    tmp_path: Path,
) -> None:
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()
    database = tmp_path / "runtime.db"
    workspace = tmp_path / "workspace"

    first_store = SQLiteDurableRecordStore(database)
    try:
        first_repository = DemandRepository(
            workspace,
            demand.id,
            persistence=DurableDemandAggregatePersistence(first_store, demand.id),
        )
        committed = first_repository.ensure(
            demand=demand,
            lifecycle=lifecycle,
            run_id="run-1",
        )
    finally:
        first_store.close()

    second_store = SQLiteDurableRecordStore(database)
    try:
        reopened = DemandRepository(
            workspace,
            demand.id,
            persistence=DurableDemandAggregatePersistence(second_store, demand.id),
        )
        assert reopened.current().checksum == committed.checksum
        assert reopened.replay().checksum == committed.checksum
        assert reopened.events.read_all()[-1].sequence == committed.event_sequence
    finally:
        second_store.close()

    aggregate_directory = workspace / ".agentsorch" / "demands" / demand.id
    assert not (aggregate_directory / "demand.json").exists()
    assert not (aggregate_directory / "lifecycle-definition.json").exists()
    assert not (aggregate_directory / "lifecycle-instance.json").exists()
    assert not (aggregate_directory / "events.jsonl").exists()
    assert not (aggregate_directory / "state" / "current.json").exists()


def test_stale_durable_writer_leaves_no_orphan_event_or_state(
    tmp_path: Path,
    durable_store: DurableRecordStore,
) -> None:
    demand = synthetic_demand()
    repository = _durable_repository(tmp_path, durable_store)
    state = repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-1",
    )
    before_events = repository.events.read_all()
    before_checksum = state.checksum

    with pytest.raises(StateConflictError, match="event sequence conflict"):
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id="stale-run",
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence - 1,
        )

    assert repository.events.read_all() == before_events
    assert repository.current().checksum == before_checksum


def test_durable_event_and_state_write_roll_back_as_one_transaction(
    tmp_path: Path,
) -> None:
    delegate = InMemoryDurableRecordStore()
    observed = ObservedDurableStore(delegate)
    repository = _durable_repository(tmp_path, observed)
    demand = synthetic_demand()
    state = repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-1",
    )
    before_events = repository.events.read_all()
    before_checksum = state.checksum
    observed.fail_next_state_current = True

    with pytest.raises(RuntimeError, match="injected canonical state persistence failure"):
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id="run-rollback",
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )

    assert repository.events.read_all() == before_events
    assert repository.current().checksum == before_checksum
    assert "run-rollback" not in repository.current().run_ids


def test_durable_replay_is_read_only_against_the_persistence_backend(
    tmp_path: Path,
) -> None:
    observed = ObservedDurableStore(InMemoryDurableRecordStore())
    repository = _durable_repository(tmp_path, observed)
    demand = synthetic_demand()
    committed = repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-1",
    )
    writes_before_replay = observed.save_calls

    replayed = repository.replay()

    assert replayed.checksum == committed.checksum
    assert observed.save_calls == writes_before_replay


def test_repository_rejects_persistence_for_another_demand(
    tmp_path: Path,
) -> None:
    demand = synthetic_demand()
    persistence = DurableDemandAggregatePersistence(
        InMemoryDurableRecordStore(),
        "different-demand",
    )

    with pytest.raises(ValueError, match="persistence id"):
        DemandRepository(tmp_path, demand.id, persistence=persistence)


def test_durable_initialization_rolls_back_metadata_state_and_events_together(
    tmp_path: Path,
) -> None:
    observed = ObservedDurableStore(InMemoryDurableRecordStore())
    observed.fail_event_key = "00000000000000000002"
    demand = synthetic_demand()
    persistence = DurableDemandAggregatePersistence(observed, demand.id)
    repository = DemandRepository(tmp_path, demand.id, persistence=persistence)

    with pytest.raises(RuntimeError, match="injected Demand event persistence failure"):
        repository.ensure(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            run_id="run-initialization",
        )

    assert persistence.exists() is False
    assert repository.events.read_all() == ()
    with pytest.raises(ValueError, match="has not been initialized"):
        repository.states.load()


def test_file_backend_replay_repairs_a_corrupt_snapshot_from_event_truth(
    tmp_path: Path,
) -> None:
    demand = synthetic_demand()
    repository = DemandRepository(tmp_path, demand.id)
    committed = repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-1",
    )
    repository.states.current_path.write_text("{not-json", encoding="utf-8")

    assert repository.replay().checksum == committed.checksum
    assert repository.current().checksum == committed.checksum
    repaired = json.loads(repository.states.current_path.read_text(encoding="utf-8"))
    assert repaired["checksum"] == committed.checksum



def test_repository_existence_is_backend_neutral_for_durable_aggregate(
    tmp_path: Path,
) -> None:
    demand = synthetic_demand()
    repository = _durable_repository(
        tmp_path,
        InMemoryDurableRecordStore(),
    )

    assert repository.exists() is False

    repository.ensure(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        run_id="run-1",
    )

    assert repository.exists() is True
    assert not (repository.directory / "demand.json").exists()



def test_demand_mapping_is_json_compatible_for_durable_persistence() -> None:
    demand = synthetic_demand()

    mapping = demand.to_mapping()

    assert mapping["constraints"] == []
    assert isinstance(mapping["constraints"], list)
