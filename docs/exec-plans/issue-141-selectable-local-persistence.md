# Exec plan — Selectable local persistence backend and SQLite adoption

status: active
issue: #141
parent_epic: #136
branch: feat/issue-141-selectable-local-persistence
base: main
pr: #160

## Goal

Conclude the local persistence initiative by making SQLite the product default
behind a typed backend-selection boundary, without changing lifecycle semantics.

AgentsOrch has not been released. This slice therefore does not design a public
migration or rollback journey for historical workspaces.

## Adoption decision

- builtin product default -> `sqlite`;
- default path -> `.agentsorch/runtime.db`;
- absence of a repository override still resolves to SQLite through builtin config;
- `agentsorch init` materializes the SQLite selection explicitly;
- `file` remains available as an explicit alternative/test backend;
- unknown backend fails closed;
- configured SQLite failure never silently falls back to file.

Direct programmatic construction of the legacy Slice 0 runtime without a composed
persistence config retains its existing file-backed behavior as a test/API seam.
Product configuration is authoritative for the adopted default.

## Boundary

```text
builtin + human config
        |
        v
LocalPersistenceConfig
        |
        v
LocalDemandRepositoryProvider
        |
        +--> explicit file backend
        |
        +--> DurableDemandAggregatePersistence
                  |
                  v
           SQLiteDurableRecordStore
```

DemandRepository and lifecycle domain contracts do not parse configuration and do
not gain SQL/SQLite semantics.

## Required proof

- typed `file|sqlite` configuration;
- builtin config resolves to SQLite without repository override;
- new config template explicitly materializes SQLite;
- SQLite path resolves relative to workspace;
- explicit file override remains selectable;
- unknown backend fails before execution;
- configured SQLite can drive governed lifecycle without semantic change;
- configured SQLite failure does not fall back to file;
- doctor/report exposes backend, location and schema without mutating storage;
- no secret/token fields are accepted by persistence configuration.

## Not required

- migration CLI;
- automatic startup migration;
- reverse migration SQLite -> JSON/JSONL;
- operational rollback between backends;
- compatibility guarantees for unreleased pre-#141 configurations;
- removal of the file backend.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q tests/test_local_persistence_selection.py tests/test_lifecycle_slice0.py
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

pending
