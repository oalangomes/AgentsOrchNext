"""Durable-record adapter for the Demand aggregate persistence boundary."""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from agentsorch.contracts import Demand
from agentsorch.lifecycle import LifecycleDefinition, LifecycleInstance
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    DemandEvent,
    DemandEventPersistence,
    DemandStatePersistence,
)
from agentsorch.persistence import DurableRecordStore
from agentsorch.state import StateConflictError


def _mapping_schema_version(value: Mapping[str, object]) -> int:
    raw = value.get("schema_version", 1)
    version = int(str(raw))
    if version < 1:
        raise ValueError("persisted Demand metadata schema_version must be positive")
    return version


class DurableDemandEventStore:
    """Ordered Demand event stream persisted through DurableRecordStore."""

    def __init__(self, store: DurableRecordStore, demand_id: str) -> None:
        self._store = store
        self.demand_id = demand_id
        self._namespace = f"demand:{demand_id}:events"

    @staticmethod
    def _event_key(sequence: int) -> str:
        if sequence < 1:
            raise ValueError("Demand event sequence must be positive")
        return f"{sequence:020d}"

    def append_prebuilt(self, event: DemandEvent) -> DemandEvent:
        events = self.read_all()
        expected_sequence = len(events) + 1
        if event.demand_id != self.demand_id:
            raise StateConflictError("prebuilt event aggregate mismatch")
        if event.sequence != expected_sequence:
            raise StateConflictError(
                f"prebuilt event sequence conflict: expected {expected_sequence}, "
                f"got {event.sequence}"
            )
        self._store.save(
            self._namespace,
            self._event_key(event.sequence),
            event.to_mapping(),
            schema_version=event.event_schema_version,
        )
        return event

    def read_all(self) -> tuple[DemandEvent, ...]:
        records = self._store.list(self._namespace)
        events: list[DemandEvent] = []
        for expected_sequence, record in enumerate(records, 1):
            event = DemandEvent.from_mapping(record.payload)
            if record.key != self._event_key(expected_sequence):
                raise ValueError(
                    "durable Demand event sequence gap: "
                    f"expected {expected_sequence}, got {record.key!r}"
                )
            if event.sequence != expected_sequence:
                raise ValueError(
                    "durable Demand event payload sequence mismatch: "
                    f"expected {expected_sequence}, got {event.sequence}"
                )
            if event.demand_id != self.demand_id:
                raise ValueError(
                    f"durable Demand event aggregate mismatch: {event.demand_id!r}"
                )
            if event.event_schema_version != record.schema_version:
                raise ValueError("durable Demand event schema metadata mismatch")
            events.append(event)
        return tuple(events)


class DurableDemandStateStore:
    """Canonical Demand projection persisted through DurableRecordStore."""

    def __init__(self, store: DurableRecordStore, demand_id: str) -> None:
        self._store = store
        self.demand_id = demand_id
        self._namespace = f"demand:{demand_id}:state"

    def load(self) -> CanonicalDemandState:
        record = self._store.load(self._namespace, "current")
        if record is None:
            raise ValueError("canonical demand state has not been initialized")
        state = CanonicalDemandState.from_mapping(record.payload)
        if state.demand_id != self.demand_id:
            raise ValueError("durable canonical demand state aggregate mismatch")
        if state.state_schema_version != record.schema_version:
            raise ValueError("durable canonical demand state schema metadata mismatch")
        if state.checksum != state.with_checksum().checksum:
            raise ValueError("canonical demand state checksum mismatch")
        return state

    def state_schema_version_hint(self) -> int | None:
        record = self._store.load(self._namespace, "current")
        if record is None:
            return None
        raw = record.payload.get("state_schema_version", 3)
        version = int(str(raw))
        if version != record.schema_version:
            raise ValueError("durable canonical demand state schema metadata mismatch")
        return version

    def save(
        self,
        state: CanonicalDemandState,
        *,
        expected_state_version: int | None = None,
        expected_event_sequence: int | None = None,
    ) -> object:
        if state.demand_id != self.demand_id:
            raise StateConflictError("canonical demand state aggregate mismatch")
        current_record = self._store.load(self._namespace, "current")
        if current_record is not None and (
            expected_state_version is not None or expected_event_sequence is not None
        ):
            current = self.load()
            if (
                expected_state_version is not None
                and current.state_version != expected_state_version
            ):
                raise StateConflictError(
                    "demand state version conflict: "
                    f"expected {expected_state_version}, got {current.state_version}"
                )
            if (
                expected_event_sequence is not None
                and current.event_sequence != expected_event_sequence
            ):
                raise StateConflictError(
                    "demand event sequence conflict: "
                    f"expected {expected_event_sequence}, got {current.event_sequence}"
                )

        checked = state.with_checksum()
        payload = checked.to_mapping()
        snapshot_key = f"state-v{checked.state_version:020d}"
        self._store.save(
            self._namespace,
            snapshot_key,
            payload,
            schema_version=checked.state_schema_version,
        )
        return self._store.save(
            self._namespace,
            "current",
            payload,
            schema_version=checked.state_schema_version,
        )


class DurableDemandAggregatePersistence:
    """Persist one Demand aggregate through the backend-neutral durable store."""

    def __init__(self, store: DurableRecordStore, demand_id: str) -> None:
        self._store = store
        self.demand_id = demand_id
        self._metadata_namespace = f"demand:{demand_id}:metadata"
        self.events: DemandEventPersistence = DurableDemandEventStore(store, demand_id)
        self.states: DemandStatePersistence = DurableDemandStateStore(store, demand_id)
        self._transaction_lock = threading.RLock()
        self._transaction_depth = 0

    def exists(self) -> bool:
        return self._store.load(self._metadata_namespace, "demand") is not None

    def initialize(
        self,
        *,
        demand: Demand,
        lifecycle: LifecycleDefinition,
        lifecycle_instance: LifecycleInstance,
        initial_state: CanonicalDemandState,
    ) -> None:
        if demand.id != self.demand_id or initial_state.demand_id != self.demand_id:
            raise ValueError("Demand persistence id does not match initialization aggregate")
        with self.transaction():
            if self.exists():
                raise StateConflictError("Demand aggregate is already initialized")
            self._save_metadata("demand", demand.to_mapping())
            self._save_metadata("lifecycle-definition", lifecycle.to_mapping())
            self._save_metadata("lifecycle-instance", lifecycle_instance.to_mapping())
            self.states.save(initial_state)

    def load_demand(self) -> Demand:
        return Demand.from_mapping(self._load_metadata("demand"))

    def load_lifecycle(self) -> LifecycleDefinition:
        return LifecycleDefinition.from_mapping(
            self._load_metadata("lifecycle-definition")
        )

    def save_lifecycle(self, lifecycle: LifecycleDefinition) -> None:
        self._save_metadata("lifecycle-definition", lifecycle.to_mapping())

    def load_lifecycle_instance(self) -> LifecycleInstance:
        return LifecycleInstance.from_mapping(
            self._load_metadata("lifecycle-instance")
        )

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._transaction_lock:
            if self._transaction_depth > 0:
                self._transaction_depth += 1
                try:
                    yield
                finally:
                    self._transaction_depth -= 1
                return

            self._transaction_depth = 1
            try:
                with self._store.transaction():
                    yield
            finally:
                self._transaction_depth = 0

    def _save_metadata(self, key: str, payload: Mapping[str, object]) -> None:
        self._store.save(
            self._metadata_namespace,
            key,
            payload,
            schema_version=_mapping_schema_version(payload),
        )

    def _load_metadata(self, key: str) -> dict[str, object]:
        record = self._store.load(self._metadata_namespace, key)
        if record is None:
            raise ValueError(f"Demand aggregate metadata is missing: {key}")
        expected_schema = _mapping_schema_version(record.payload)
        if record.schema_version != expected_schema:
            raise ValueError(f"Demand aggregate metadata schema mismatch: {key}")
        return record.payload


__all__ = [
    "DurableDemandAggregatePersistence",
    "DurableDemandEventStore",
    "DurableDemandStateStore",
]
