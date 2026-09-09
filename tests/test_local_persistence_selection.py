"""Contracts for selectable local persistence and SQLite adoption."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from click.testing import CliRunner

from agentsorch.cli import main
from agentsorch.configuration import LocalPersistenceConfig, load_config
from agentsorch.lifecycle.persistence_selection import (
    LocalDemandRepositoryProvider,
    local_persistence_report,
)
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.persistence import SQLITE_STORE_SCHEMA_VERSION
from tests.harness.builders import (
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
    synthetic_resolution_registry,
)


def test_builtin_configuration_selects_sqlite_without_repository_override(
    tmp_path: Path,
) -> None:
    """Product defaults select SQLite even when no repository config exists."""

    config = load_config(tmp_path, include_global=False)

    assert config.persistence.backend == "sqlite"
    assert config.persistence.sqlite_path == (tmp_path / ".agentsorch/runtime.db").resolve()


def test_init_materializes_sqlite_default_for_new_workspaces(tmp_path: Path) -> None:
    """Initialized workspaces make the product SQLite default visible."""

    result = CliRunner().invoke(main, ["--workspace", str(tmp_path), "init"])

    assert result.exit_code == 0, result.output
    config = load_config(tmp_path, include_global=False)
    rendered = (tmp_path / ".agentsorch/config.yaml").read_text(encoding="utf-8")
    assert config.persistence.backend == "sqlite"
    assert config.persistence.sqlite_path == (tmp_path / ".agentsorch/runtime.db").resolve()
    assert "persistence:" in rendered
    assert "backend: sqlite" in rendered
    assert "sqlite_path: .agentsorch/runtime.db" in rendered


def test_unknown_or_secret_persistence_configuration_fails_closed(tmp_path: Path) -> None:
    """Unknown backends and undeclared persistence fields must not be ignored."""

    directory = tmp_path / ".agentsorch"
    directory.mkdir()
    config_path = directory / "config.yaml"
    config_path.write_text(
        "persistence:\n  backend: postgres\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown local persistence backend"):
        load_config(tmp_path, include_global=False)

    config_path.write_text(
        "persistence:\n  backend: sqlite\n  token: must-not-be-accepted\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown persistence configuration key"):
        load_config(tmp_path, include_global=False)


def test_explicit_file_backend_remains_available_as_an_alternative(tmp_path: Path) -> None:
    """File persistence remains available only when explicitly selected."""

    directory = tmp_path / ".agentsorch"
    directory.mkdir()
    (directory / "config.yaml").write_text(
        "persistence:\n  backend: file\n",
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    demand = synthetic_demand()

    assert config.persistence.backend == "file"
    with LocalDemandRepositoryProvider(tmp_path, config.persistence) as provider:
        repository = provider.repository(demand.id)
        repository.ensure(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            run_id="run-file",
        )

    assert (tmp_path / ".agentsorch/demands" / demand.id / "demand.json").is_file()
    assert not (tmp_path / ".agentsorch/runtime.db").exists()


def test_configured_sqlite_lifecycle_reopens_with_equivalent_replay(tmp_path: Path) -> None:
    """SQLite selection must preserve governed lifecycle semantics across reopen."""

    persistence = LocalPersistenceConfig(
        backend="sqlite",
        sqlite_path=(tmp_path / ".agentsorch/runtime.db").resolve(),
    )
    demand = synthetic_demand()

    with GovernedLifecycleRuntime(
        tmp_path,
        resolution_registry=synthetic_resolution_registry(),
        persistence=persistence,
    ) as runtime:
        committed = runtime.advance(
            demand=demand,
            lifecycle=synthetic_lifecycle(),
            source_artifact=source_artifact(),
            run_id="run-sqlite",
            binding=synthetic_binding(),
            executor=DeterministicFakeExecutor(execution_result()),
        )

    assert persistence.sqlite_path.is_file()
    aggregate = tmp_path / ".agentsorch/demands" / demand.id
    assert not (aggregate / "demand.json").exists()
    assert not (aggregate / "events.jsonl").exists()

    with LocalDemandRepositoryProvider(tmp_path, persistence) as provider:
        reopened = provider.repository(demand.id)
        assert reopened.current() == committed
        assert reopened.replay() == committed


def test_persistence_doctor_reports_sqlite_without_creating_database(
    tmp_path: Path,
) -> None:
    """Doctor inspection must be read-only when the configured DB does not exist."""

    database = tmp_path / ".agentsorch/runtime.db"
    assert not database.exists()

    result = CliRunner().invoke(
        main,
        ["--workspace", str(tmp_path), "doctor", "persistence"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload == {
        "available": True,
        "backend": "sqlite",
        "location": str(database.resolve()),
        "schema": f"sqlite-store-v{SQLITE_STORE_SCHEMA_VERSION}",
    }
    assert not database.exists()


def test_configured_sqlite_failure_never_falls_back_to_file(tmp_path: Path) -> None:
    """An unavailable configured SQLite target must fail instead of selecting file."""

    blocking_file = tmp_path / "blocked"
    blocking_file.write_text("not-a-directory", encoding="utf-8")
    persistence = LocalPersistenceConfig(
        backend="sqlite",
        sqlite_path=blocking_file / "runtime.db",
    )
    demand = synthetic_demand()

    with pytest.raises(OSError), LocalDemandRepositoryProvider(
        tmp_path, persistence
    ) as provider:
        provider.repository(demand.id)

    assert not (tmp_path / ".agentsorch/demands" / demand.id / "demand.json").exists()


def test_persistence_report_marks_future_sqlite_schema_unavailable(
    tmp_path: Path,
) -> None:
    """Doctor/report must diagnose unsupported newer stores without downgrading them."""

    database = tmp_path / ".agentsorch/runtime.db"
    database.parent.mkdir(parents=True)
    with sqlite3.connect(database) as connection:
        connection.execute(f"PRAGMA user_version = {SQLITE_STORE_SCHEMA_VERSION + 1}")

    config = LocalPersistenceConfig(
        backend="sqlite",
        sqlite_path=database.resolve(),
    )
    report = local_persistence_report(tmp_path, config)

    assert report.available is False
    assert report.schema == f"sqlite-store-v{SQLITE_STORE_SCHEMA_VERSION + 1}"
    assert report.error is not None
    assert "newer than supported" in report.error
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == (
            SQLITE_STORE_SCHEMA_VERSION + 1
        )


def test_file_doctor_reports_explicit_alternative_backend(tmp_path: Path) -> None:
    """Doctor/report describes the explicitly selected file backend."""

    config = LocalPersistenceConfig(
        backend="file",
        sqlite_path=(tmp_path / ".agentsorch/runtime.db").resolve(),
    )

    report = local_persistence_report(tmp_path, config)

    assert report.backend == "file"
    assert report.schema == "legacy-json-jsonl"
    assert report.available is True
