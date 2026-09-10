"""Backend-neutral contract for small durable runtime records."""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol


class UnsupportedStoreSchemaError(RuntimeError):
    """Raised when a persisted store uses a schema newer than this runtime understands."""


@dataclass(frozen=True)
class DurableRecord:
    """One backend-neutral durable record.

    The record is intentionally generic. Domain concepts such as Demand, LifecycleInstance,
    Artifact, Approval or Execution must own their semantics before using this persistence
    boundary.
    """

    namespace: str
    key: str
    schema_version: int
    payload: dict[str, object]
    created_at: str
    updated_at: str


class DurableRecordStore(Protocol):
    """Small persistence boundary with deterministic namespace/key addressing."""

    def save(
        self,
        namespace: str,
        key: str,
        payload: Mapping[str, object],
        *,
        schema_version: int = 1,
    ) -> DurableRecord:
        """Create or replace one record and return its persisted representation."""
        ...

    def load(self, namespace: str, key: str) -> DurableRecord | None:
        """Load one record, or None when the addressed record does not exist."""
        ...

    def delete(self, namespace: str, key: str) -> bool:
        """Delete exactly one addressed record and report whether it existed."""
        ...

    def list(self, namespace: str) -> tuple[DurableRecord, ...]:
        """List one namespace ordered lexicographically by record key."""
        ...

    def transaction(self) -> AbstractContextManager[DurableRecordStore]:
        """Commit all enclosed operations together, or roll them all back."""
        ...


class InMemoryDurableRecordStore:
    """In-memory implementation of the durable-record contract for tests and composition."""

    def __init__(self) -> None:
        """Initialize an empty in-memory durable record store."""

        self._records: dict[tuple[str, str], DurableRecord] = {}
        self._lock = threading.RLock()
        self._transaction_active = False

    def save(
        self,
        namespace: str,
        key: str,
        payload: Mapping[str, object],
        *,
        schema_version: int = 1,
    ) -> DurableRecord:
        """Create or replace one durable record."""

        _validate_identity(namespace, key)
        _validate_record_schema_version(schema_version)
        normalized, _ = canonicalize_payload(payload)
        now = _utc_timestamp()

        with self._lock:
            identity = (namespace, key)
            current = self._records.get(identity)
            record = DurableRecord(
                namespace=namespace,
                key=key,
                schema_version=schema_version,
                payload=normalized,
                created_at=current.created_at if current is not None else now,
                updated_at=now,
            )
            self._records[identity] = record
            return _clone_record(record)

    def load(self, namespace: str, key: str) -> DurableRecord | None:
        """Load one addressed durable record when present."""

        _validate_identity(namespace, key)
        with self._lock:
            record = self._records.get((namespace, key))
            return _clone_record(record) if record is not None else None

    def delete(self, namespace: str, key: str) -> bool:
        """Delete one addressed record and report whether it existed."""

        _validate_identity(namespace, key)
        with self._lock:
            return self._records.pop((namespace, key), None) is not None

    def list(self, namespace: str) -> tuple[DurableRecord, ...]:
        """List records in one namespace using deterministic key order."""

        _validate_namespace(namespace)
        with self._lock:
            records = [
                record
                for (record_namespace, _), record in self._records.items()
                if record_namespace == namespace
            ]
            return tuple(_clone_record(record) for record in sorted(records, key=lambda r: r.key))

    @contextmanager
    def transaction(self) -> Iterator[DurableRecordStore]:
        """Commit enclosed operations atomically or roll them all back."""

        with self._lock:
            if self._transaction_active:
                raise RuntimeError("nested durable-record transactions are not supported")
            snapshot = dict(self._records)
            self._transaction_active = True
            try:
                yield self
            except BaseException:
                self._records = snapshot
                raise
            finally:
                self._transaction_active = False


def canonicalize_payload(payload: Mapping[str, object]) -> tuple[dict[str, object], str]:
    """Return a JSON-safe deep copy plus its deterministic compact representation."""

    normalized_value = _normalize_json_value(payload)
    if not isinstance(normalized_value, dict):
        raise ValueError("durable record payload must be a JSON object")
    rendered = json.dumps(
        normalized_value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    decoded = json.loads(rendered)
    if not isinstance(decoded, dict):
        raise ValueError("durable record payload must decode to a JSON object")
    return {str(key): value for key, value in decoded.items()}, rendered


def decode_payload(rendered: str) -> dict[str, object]:
    """Decode one persisted canonical JSON object."""

    raw = json.loads(rendered)
    if not isinstance(raw, dict):
        raise ValueError("persisted durable record payload must be a JSON object")
    return {str(key): value for key, value in raw.items()}


def _normalize_json_value(value: object) -> object:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("durable record payload cannot contain non-finite numbers")
        return value
    if isinstance(value, Mapping):
        normalized: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("durable record payload object keys must be strings")
            normalized[key] = _normalize_json_value(item)
        return normalized
    if isinstance(value, list):
        return [_normalize_json_value(item) for item in value]
    raise ValueError(
        "durable record payload must contain only JSON-compatible values"
    )


def _validate_identity(namespace: str, key: str) -> None:
    _validate_namespace(namespace)
    if not isinstance(key, str) or not key.strip():
        raise ValueError("durable record key must be a non-empty string")


def _validate_namespace(namespace: str) -> None:
    if not isinstance(namespace, str) or not namespace.strip():
        raise ValueError("durable record namespace must be a non-empty string")


def _validate_record_schema_version(schema_version: int) -> None:
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version < 1:
        raise ValueError("durable record schema_version must be a positive integer")


def _utc_timestamp() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _clone_record(record: DurableRecord) -> DurableRecord:
    normalized, _ = canonicalize_payload(record.payload)
    return replace(record, payload=normalized)
