"""Behavioral contract for backend-neutral durable runtime records."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from agentsorch.persistence import (
    SQLITE_STORE_SCHEMA_VERSION,
    DurableRecordStore,
    InMemoryDurableRecordStore,
    SQLiteDurableRecordStore,
    UnsupportedStoreSchemaError,
)


@pytest.fixture(params=("memory", "sqlite"))
def record_store(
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


def test_backends_preserve_namespace_isolation_and_support_upsert(
    record_store: DurableRecordStore,
) -> None:
    first = record_store.save("execution", "same-key", {"status": "created"})
    record_store.save("approval", "same-key", {"status": "pending"})
    updated = record_store.save(
        "execution",
        "same-key",
        {"status": "running", "details": {"attempt": 2}},
        schema_version=2,
    )

    assert first.created_at == updated.created_at
    assert updated.schema_version == 2
    assert updated.payload == {"details": {"attempt": 2}, "status": "running"}
    assert record_store.load("approval", "same-key") is not None
    assert record_store.load("approval", "same-key").payload == {"status": "pending"}


def test_backends_list_namespace_records_in_stable_key_order(
    record_store: DurableRecordStore,
) -> None:
    for key in ("z-last", "a-first", "m-middle"):
        record_store.save("execution", key, {"key": key})
    record_store.save("other", "0-unrelated", {"ignored": True})

    assert tuple(record.key for record in record_store.list("execution")) == (
        "a-first",
        "m-middle",
        "z-last",
    )


def test_backends_delete_only_the_addressed_record(
    record_store: DurableRecordStore,
) -> None:
    record_store.save("execution", "shared", {"status": "running"})
    record_store.save("other", "shared", {"status": "kept"})

    assert record_store.delete("execution", "shared") is True
    assert record_store.delete("execution", "shared") is False
    assert record_store.load("execution", "shared") is None
    assert record_store.load("other", "shared") is not None


def test_backends_commit_all_operations_in_one_transaction(
    record_store: DurableRecordStore,
) -> None:
    with record_store.transaction():
        record_store.save("execution", "one", {"value": 1})
        record_store.save("execution", "two", {"value": 2})

    assert tuple(record.key for record in record_store.list("execution")) == ("one", "two")


def test_backends_roll_back_every_operation_when_transaction_fails(
    record_store: DurableRecordStore,
) -> None:
    record_store.save("execution", "existing", {"value": "before"})

    with pytest.raises(RuntimeError, match="force rollback"):
        with record_store.transaction():
            record_store.save("execution", "existing", {"value": "after"})
            record_store.save("execution", "partial", {"value": "must disappear"})
            raise RuntimeError("force rollback")

    assert record_store.load("execution", "existing").payload == {"value": "before"}
    assert record_store.load("execution", "partial") is None


def test_sqlite_reopen_preserves_records_and_bootstrap_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "runtime.db"

    first = SQLiteDurableRecordStore(path)
    first.save("execution", "exec-1", {"status": "running"}, schema_version=3)
    first.close()

    reopened = SQLiteDurableRecordStore(path)
    try:
        record = reopened.load("execution", "exec-1")
        assert record is not None
        assert record.schema_version == 3
        assert record.payload == {"status": "running"}
    finally:
        reopened.close()

    assert path.is_file()
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == (
            SQLITE_STORE_SCHEMA_VERSION
        )


def test_sqlite_persists_equivalent_payloads_with_identical_canonical_json(
    tmp_path: Path,
) -> None:
    path = tmp_path / "runtime.db"
    store = SQLiteDurableRecordStore(path)
    try:
        store.save("execution", "first", {"b": 2, "a": {"y": 2, "x": 1}})
        store.save("execution", "second", {"a": {"x": 1, "y": 2}, "b": 2})
    finally:
        store.close()

    with sqlite3.connect(path) as connection:
        rows = connection.execute(
            """
            SELECT payload_json
            FROM durable_records
            WHERE namespace = 'execution'
            ORDER BY record_key
            """
        ).fetchall()

    assert rows == [
        ('{"a":{"x":1,"y":2},"b":2}',),
        ('{"a":{"x":1,"y":2},"b":2}',),
    ]


def test_sqlite_rejects_unknown_future_store_schema_without_downgrade(
    tmp_path: Path,
) -> None:
    path = tmp_path / "runtime.db"
    path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA user_version = {SQLITE_STORE_SCHEMA_VERSION + 1}")

    with pytest.raises(UnsupportedStoreSchemaError, match="newer than supported"):
        SQLiteDurableRecordStore(path)

    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == (
            SQLITE_STORE_SCHEMA_VERSION + 1
        )


def test_sqlite_creates_parent_directory_only_when_adapter_is_constructed(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "missing" / "runtime"
    path = parent / "runtime.db"
    assert not parent.exists()

    store = SQLiteDurableRecordStore(path)
    store.close()

    assert parent.is_dir()
    assert path.is_file()


def test_payload_rejects_values_that_cannot_round_trip_through_json(
    record_store: DurableRecordStore,
) -> None:
    with pytest.raises(ValueError, match="JSON-compatible"):
        record_store.save("execution", "bad", {"path": Path("not-json")})

    assert record_store.load("execution", "bad") is None


def test_payload_rejects_tuple_instead_of_silently_changing_its_type(
    record_store: DurableRecordStore,
) -> None:
    with pytest.raises(ValueError, match="JSON-compatible"):
        record_store.save("execution", "tuple", {"values": (1, 2)})

    assert record_store.load("execution", "tuple") is None


def test_backends_roll_back_when_transaction_is_interrupted_by_base_exception(
    record_store: DurableRecordStore,
) -> None:
    record_store.save("execution", "existing", {"value": "before"})

    with pytest.raises(KeyboardInterrupt):
        with record_store.transaction():
            record_store.save("execution", "existing", {"value": "after"})
            record_store.save("execution", "partial", {"value": "must disappear"})
            raise KeyboardInterrupt()

    existing = record_store.load("execution", "existing")
    assert existing is not None
    assert existing.payload == {"value": "before"}
    assert record_store.load("execution", "partial") is None


def test_sqlite_v0_database_with_conflicting_table_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "runtime.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE durable_records (unexpected TEXT)")

    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        SQLiteDurableRecordStore(path)

    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        columns = connection.execute("PRAGMA table_info(durable_records)").fetchall()

    assert [column[1] for column in columns] == ["unexpected"]
