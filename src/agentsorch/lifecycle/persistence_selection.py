"""Composition boundary for selectable local Demand persistence."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

from agentsorch.configuration import LocalPersistenceConfig
from agentsorch.lifecycle.durable_persistence import DurableDemandAggregatePersistence
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.persistence import SQLITE_STORE_SCHEMA_VERSION, SQLiteDurableRecordStore


@dataclass(frozen=True)
class LocalPersistenceReport:
    """Diagnostic view of the effective local persistence selection."""

    backend: str
    location: Path
    schema: str
    available: bool
    error: str | None = None

    def to_mapping(self) -> dict[str, object]:
        """Serialize this diagnostic report without operational state."""

        payload: dict[str, object] = {
            "backend": self.backend,
            "location": str(self.location),
            "schema": self.schema,
            "available": self.available,
        }
        if self.error is not None:
            payload["error"] = self.error
        return payload


class LocalDemandRepositoryProvider:
    """Compose DemandRepository with the selected local persistence backend."""

    def __init__(
        self,
        workspace: Path,
        config: LocalPersistenceConfig,
        *,
        repository_type: type[DemandRepository] = DemandRepository,
    ) -> None:
        """Initialize one provider without opening storage until first use."""

        self.workspace = workspace.resolve()
        self.config = config
        self._repository_type = repository_type
        self._sqlite_store: SQLiteDurableRecordStore | None = None

    def repository(self, demand_id: str) -> DemandRepository:
        """Return one DemandRepository backed by the configured local mechanism."""

        if self.config.backend == "file":
            return self._repository_type(self.workspace, demand_id)
        if self.config.backend == "sqlite":
            store = self._sqlite_store
            if store is None:
                store = SQLiteDurableRecordStore(self.config.sqlite_path)
                self._sqlite_store = store
            return self._repository_type(
                self.workspace,
                demand_id,
                persistence=DurableDemandAggregatePersistence(store, demand_id),
            )
        raise ValueError(f"unknown local persistence backend {self.config.backend!r}")

    def close(self) -> None:
        """Close any lazily opened durable backend resources."""

        if self._sqlite_store is None:
            return
        self._sqlite_store.close()
        self._sqlite_store = None

    def __enter__(self) -> Self:
        """Return this provider for context-manager use."""

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close backend resources when leaving a context-manager scope."""

        del exc_type, exc, traceback
        self.close()


def local_persistence_report(
    workspace: Path,
    config: LocalPersistenceConfig,
) -> LocalPersistenceReport:
    """Inspect effective local persistence without creating or mutating storage."""

    workspace = workspace.resolve()
    if config.backend == "file":
        return LocalPersistenceReport(
            backend="file",
            location=workspace / ".agentsorch" / "demands",
            schema="legacy-json-jsonl",
            available=True,
        )
    if config.backend != "sqlite":
        return LocalPersistenceReport(
            backend=config.backend,
            location=config.sqlite_path,
            schema="unknown",
            available=False,
            error=f"unknown local persistence backend {config.backend!r}",
        )

    path = config.sqlite_path
    if not path.exists():
        return LocalPersistenceReport(
            backend="sqlite",
            location=path,
            schema=f"sqlite-store-v{SQLITE_STORE_SCHEMA_VERSION}",
            available=True,
        )
    if not path.is_file():
        return LocalPersistenceReport(
            backend="sqlite",
            location=path,
            schema=f"sqlite-store-v{SQLITE_STORE_SCHEMA_VERSION}",
            available=False,
            error="configured SQLite path is not a file",
        )

    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        row = connection.execute("PRAGMA user_version").fetchone()
        if row is None:
            return LocalPersistenceReport(
                backend="sqlite",
                    location=path,
                schema="sqlite-store-unknown",
                available=False,
                error="could not read durable SQLite store schema version",
            )
        version = int(row[0])
    except sqlite3.Error as exc:
        return LocalPersistenceReport(
            backend="sqlite",
            location=path,
            schema="sqlite-store-unreadable",
            available=False,
            error=str(exc),
        )
    finally:
        if connection is not None:
            connection.close()

    if version > SQLITE_STORE_SCHEMA_VERSION:
        return LocalPersistenceReport(
            backend="sqlite",
            location=path,
            schema=f"sqlite-store-v{version}",
            available=False,
            error=(
                f"durable SQLite store schema {version} is newer than supported "
                f"{SQLITE_STORE_SCHEMA_VERSION}"
            ),
        )
    return LocalPersistenceReport(
        backend="sqlite",
        explicitly_configured=config.explicitly_configured,
        location=path,
        schema=f"sqlite-store-v{version}",
        available=True,
    )


__all__ = [
    "LocalDemandRepositoryProvider",
    "LocalPersistenceReport",
    "local_persistence_report",
]
