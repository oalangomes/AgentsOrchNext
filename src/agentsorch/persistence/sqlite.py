"""SQLite adapter for backend-neutral durable runtime records."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Self

from agentsorch.persistence.store import (
    DurableRecord,
    DurableRecordStore,
    UnsupportedStoreSchemaError,
    _utc_timestamp,
    _validate_identity,
    _validate_namespace,
    _validate_record_schema_version,
    canonicalize_payload,
    decode_payload,
)

SQLITE_STORE_SCHEMA_VERSION = 1
DEFAULT_SQLITE_BUSY_TIMEOUT_MS = 5000

_MIGRATIONS: dict[int, tuple[str, ...]] = {
    1: (
        """
        CREATE TABLE durable_records (
            namespace TEXT NOT NULL,
            record_key TEXT NOT NULL,
            schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (namespace, record_key)
        )
        """,
    ),
}


class SQLiteDurableRecordStore:
    """SQLite implementation with explicit schema migration and transaction boundaries."""

    def __init__(
        self,
        path: Path,
        *,
        busy_timeout_ms: int = DEFAULT_SQLITE_BUSY_TIMEOUT_MS,
    ) -> None:
        """Initialize one SQLite store with bounded lock contention handling."""

        if (
            isinstance(busy_timeout_ms, bool)
            or not isinstance(busy_timeout_ms, int)
            or busy_timeout_ms < 0
        ):
            raise ValueError("SQLite busy_timeout_ms must be a non-negative integer")
        self.path = Path(path)
        self.busy_timeout_ms = busy_timeout_ms
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._transaction_active = False
        self._closed = False
        self._connection = sqlite3.connect(
            self.path,
            isolation_level=None,
            check_same_thread=False,
            timeout=busy_timeout_ms / 1000,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
        try:
            self._migrate()
        except BaseException:
            self._connection.close()
            self._closed = True
            raise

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
        _, rendered = canonicalize_payload(payload)
        now = _utc_timestamp()

        with self._lock:
            self._ensure_open()
            self._execute(
                """
                INSERT INTO durable_records (
                    namespace,
                    record_key,
                    schema_version,
                    payload_json,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(namespace, record_key) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (namespace, key, schema_version, rendered, now, now),
            )
            record = self._load_locked(namespace, key)
            if record is None:
                raise RuntimeError("durable record disappeared after save")
            return record

    def load(self, namespace: str, key: str) -> DurableRecord | None:
        """Load one addressed durable record when it exists."""

        _validate_identity(namespace, key)
        with self._lock:
            self._ensure_open()
            return self._load_locked(namespace, key)

    def delete(self, namespace: str, key: str) -> bool:
        """Delete one addressed durable record and report whether it existed."""

        _validate_identity(namespace, key)
        with self._lock:
            self._ensure_open()
            cursor = self._execute(
                "DELETE FROM durable_records WHERE namespace = ? AND record_key = ?",
                (namespace, key),
            )
            return cursor.rowcount > 0

    def list(self, namespace: str) -> tuple[DurableRecord, ...]:
        """List one namespace in deterministic record-key order."""

        _validate_namespace(namespace)
        with self._lock:
            self._ensure_open()
            rows = self._execute(
                """
                SELECT namespace, record_key, schema_version, payload_json, created_at, updated_at
                FROM durable_records
                WHERE namespace = ?
                ORDER BY record_key ASC
                """,
                (namespace,),
            ).fetchall()
            return tuple(self._record_from_row(row) for row in rows)

    @contextmanager
    def transaction(self) -> Iterator[DurableRecordStore]:
        """Commit enclosed operations atomically or roll them all back."""

        with self._lock:
            self._ensure_open()
            if self._transaction_active:
                raise RuntimeError("nested durable-record transactions are not supported")
            self._execute("BEGIN IMMEDIATE")
            self._transaction_active = True
            try:
                yield self
            except BaseException:
                self._execute("ROLLBACK")
                raise
            else:
                self._execute("COMMIT")
            finally:
                self._transaction_active = False

    def close(self) -> None:
        """Close the SQLite connection when no transaction is active."""

        with self._lock:
            if self._closed:
                return
            if self._transaction_active:
                raise RuntimeError(
                    "cannot close durable record store during an active transaction"
                )
            self._connection.close()
            self._closed = True

    def __enter__(self) -> Self:
        """Return this open store for context-manager use."""

        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close this store when leaving a context-manager scope."""

        del exc_type, exc, traceback
        self.close()

    def _migrate(self) -> None:
        with self._lock:
            current = self._schema_version()
            if current > SQLITE_STORE_SCHEMA_VERSION:
                raise UnsupportedStoreSchemaError(
                    "durable SQLite store schema "
                    f"{current} is newer than supported {SQLITE_STORE_SCHEMA_VERSION}"
                )

            for target in range(current + 1, SQLITE_STORE_SCHEMA_VERSION + 1):
                statements = _MIGRATIONS.get(target)
                if statements is None:
                    raise UnsupportedStoreSchemaError(
                        f"missing durable SQLite store migration for schema {target}"
                    )
                self._execute("BEGIN IMMEDIATE")
                try:
                    for statement in statements:
                        self._execute(statement)
                    self._execute(f"PRAGMA user_version = {target}")
                except BaseException:
                    self._execute("ROLLBACK")
                    raise
                else:
                    self._execute("COMMIT")

    def _schema_version(self) -> int:
        row = self._execute("PRAGMA user_version").fetchone()
        if row is None:
            raise RuntimeError("could not read durable SQLite store schema version")
        return int(row[0])

    def _load_locked(self, namespace: str, key: str) -> DurableRecord | None:
        row = self._execute(
            """
            SELECT namespace, record_key, schema_version, payload_json, created_at, updated_at
            FROM durable_records
            WHERE namespace = ? AND record_key = ?
            """,
            (namespace, key),
        ).fetchone()
        return self._record_from_row(row) if row is not None else None

    @staticmethod
    def _record_from_row(row: sqlite3.Row) -> DurableRecord:
        return DurableRecord(
            namespace=str(row["namespace"]),
            key=str(row["record_key"]),
            schema_version=int(row["schema_version"]),
            payload=decode_payload(str(row["payload_json"])),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def _execute(
        self,
        statement: str,
        parameters: tuple[object, ...] = (),
    ) -> sqlite3.Cursor:
        try:
            return self._connection.execute(statement, parameters)
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) in {
                sqlite3.SQLITE_BUSY,
                sqlite3.SQLITE_LOCKED,
            }:
                raise RuntimeError(
                    "durable SQLite store is busy after "
                    f"{self.busy_timeout_ms} ms: {self.path}"
                ) from exc
            raise

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("durable record store is closed")
