"""Compatibility proof for explicit legacy Demand persistence import."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import pytest

from agentsorch.lifecycle import StageResolutionRegistry
from agentsorch.lifecycle.durable_persistence import DurableDemandAggregatePersistence
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.persistence import (
    DurableRecord,
    DurableRecordStore,
    InMemoryDurableRecordStore,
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


class ImportObservedDurableStore:
    """Count target writes and inject one deterministic event-save failure."""

    def __init__(self, delegate: DurableRecordStore) -> None:
        self.delegate = delegate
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
        if (
            self.fail_event_key is not None
            and namespace.endswith(":events")
            and key == self.fail_event_key
        ):
            self.fail_event_key = None
            raise RuntimeError("injected legacy import event persistence failure")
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


def _legacy_repository(workspace: Path) -> tuple[DemandRepository, object]:
    demand = synthetic_demand()
    committed = GovernedLifecycleRuntime(
        workspace,
        resolution_registry=synthetic_resolution_registry(),
    ).advance(
        demand=demand,
        lifecycle=synthetic_lifecycle(),
        source_artifact=source_artifact(),
        run_id="legacy-run",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )
    return DemandRepository(workspace, demand.id), committed


def _durable_repository(
    workspace: Path,
    store: DurableRecordStore,
) -> tuple[DemandRepository, DurableDemandAggregatePersistence]:
    demand = synthetic_demand()
    persistence = DurableDemandAggregatePersistence(store, demand.id)
    return (
        DemandRepository(workspace, demand.id, persistence=persistence),
        persistence,
    )


def _file_tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_legacy_file_aggregate_import_preserves_history_and_replay_without_source_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_repository, source_state = _legacy_repository(tmp_path / "legacy")
    source_before = _file_tree_bytes(source_repository.directory)
    target_repository, _ = _durable_repository(
        tmp_path / "durable",
        InMemoryDurableRecordStore(),
    )

    def forbidden_runtime_effect(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("legacy persistence import invoked runtime execution")

    monkeypatch.setattr(
        DeterministicFakeExecutor,
        "execute",
        forbidden_runtime_effect,
    )
    monkeypatch.setattr(
        StageResolutionRegistry,
        "resolve",
        forbidden_runtime_effect,
    )

    imported = target_repository.import_legacy_persistence(
        source_repository.directory
    )

    assert _file_tree_bytes(source_repository.directory) == source_before
    assert target_repository.events.read_all() == source_repository.events.read_all()
    assert imported == source_state
    assert target_repository.replay() == source_repository.replay()
    assert target_repository.replay().checksum == source_state.checksum


def test_repeated_legacy_import_is_a_zero_write_idempotent_read(
    tmp_path: Path,
) -> None:
    source_repository, source_state = _legacy_repository(tmp_path / "legacy")
    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    target_repository, _ = _durable_repository(tmp_path / "durable", observed)

    first = target_repository.import_legacy_persistence(source_repository.directory)
    writes_after_first = observed.save_calls
    events_after_first = target_repository.events.read_all()

    second = target_repository.import_legacy_persistence(source_repository.directory)

    assert first == second == source_state
    assert observed.save_calls == writes_after_first
    assert target_repository.events.read_all() == events_after_first


def test_interrupted_legacy_import_rolls_back_the_entire_target_aggregate(
    tmp_path: Path,
) -> None:
    source_repository, _ = _legacy_repository(tmp_path / "legacy")
    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    observed.fail_event_key = "00000000000000000002"
    target_repository, persistence = _durable_repository(
        tmp_path / "durable",
        observed,
    )

    with pytest.raises(
        RuntimeError,
        match="injected legacy import event persistence failure",
    ):
        target_repository.import_legacy_persistence(source_repository.directory)

    assert persistence.exists() is False
    assert target_repository.events.read_all() == ()
    with pytest.raises(ValueError, match="has not been initialized"):
        target_repository.states.load()


def test_future_legacy_demand_schema_fails_closed_before_target_write(
    tmp_path: Path,
) -> None:
    source_repository, _ = _legacy_repository(tmp_path / "legacy")
    demand_path = source_repository.directory / "demand.json"
    demand_mapping = json.loads(demand_path.read_text(encoding="utf-8"))
    demand_mapping["schema_version"] = 2
    demand_path.write_text(
        json.dumps(demand_mapping, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    source_before = _file_tree_bytes(source_repository.directory)

    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    target_repository, persistence = _durable_repository(
        tmp_path / "durable",
        observed,
    )

    with pytest.raises(ValueError, match="unsupported legacy Demand schema version: 2"):
        target_repository.import_legacy_persistence(source_repository.directory)

    assert observed.save_calls == 0
    assert persistence.exists() is False
    assert _file_tree_bytes(source_repository.directory) == source_before


def test_future_legacy_event_schema_fails_closed_before_target_write(
    tmp_path: Path,
) -> None:
    source_repository, _ = _legacy_repository(tmp_path / "legacy")
    events_path = source_repository.directory / "events.jsonl"
    lines = events_path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["event_schema_version"] = 2
    lines[0] = json.dumps(first, ensure_ascii=False)
    events_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    source_before = _file_tree_bytes(source_repository.directory)

    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    target_repository, persistence = _durable_repository(
        tmp_path / "durable",
        observed,
    )

    with pytest.raises(
        ValueError,
        match="unsupported legacy Demand event schema version",
    ):
        target_repository.import_legacy_persistence(source_repository.directory)

    assert observed.save_calls == 0
    assert persistence.exists() is False
    assert _file_tree_bytes(source_repository.directory) == source_before


def test_stale_legacy_current_state_is_not_promoted_over_event_truth(
    tmp_path: Path,
) -> None:
    source_repository, _ = _legacy_repository(tmp_path / "legacy")
    initial_snapshot = source_repository.directory / "state" / "state-v0.json"
    current_snapshot = source_repository.directory / "state" / "current.json"
    current_snapshot.write_bytes(initial_snapshot.read_bytes())
    source_before = _file_tree_bytes(source_repository.directory)

    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    target_repository, persistence = _durable_repository(
        tmp_path / "durable",
        observed,
    )

    with pytest.raises(
        ValueError,
        match="legacy canonical state does not match deterministic event replay",
    ):
        target_repository.import_legacy_persistence(source_repository.directory)

    assert observed.save_calls == 0
    assert persistence.exists() is False
    assert _file_tree_bytes(source_repository.directory) == source_before


def test_import_does_not_overwrite_a_different_initialized_target(
    tmp_path: Path,
) -> None:
    source_repository, _ = _legacy_repository(tmp_path / "legacy")
    observed = ImportObservedDurableStore(InMemoryDurableRecordStore())
    target_repository, _ = _durable_repository(tmp_path / "durable", observed)
    target_repository.ensure(
        demand=synthetic_demand(),
        lifecycle=synthetic_lifecycle(),
        run_id="different-target-run",
    )
    target_before = target_repository.replay()
    events_before = target_repository.events.read_all()
    writes_before = observed.save_calls

    with pytest.raises(
        StateConflictError,
        match="differs from legacy import source",
    ):
        target_repository.import_legacy_persistence(source_repository.directory)

    assert observed.save_calls == writes_before
    assert target_repository.events.read_all() == events_before
    assert target_repository.replay() == target_before
