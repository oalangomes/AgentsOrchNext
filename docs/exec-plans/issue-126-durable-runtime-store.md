# Exec plan — #126 durable runtime store foundation

status: active
issue: #126
parent_epic: #136
pr: pending
owner: ChatGPT / Alan

## Goal

Introduce a backend-neutral local durable-record boundary with in-memory and SQLite
implementations, explicit schema migration, deterministic JSON payloads and atomic
transactions, without changing existing Demand/Lifecycle persistence semantics.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `src/agentsorch/AGENTS.md`
- `tests/AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/adr/0031-local-durable-runtime-persistence-sqlite.md`

Relevant review invariants: AG-05, AG-13, AG-18, AG-20.

## Boundary

### Starts with

Existing JSON/event-stream persistence remains authoritative for current
`StateStore`, `DemandRepository`, lifecycle replay and the in-flight #44 implementation.

### Ends with

A reusable `DurableRecordStore` contract exists with in-memory and SQLite adapters.
The SQLite adapter owns schema bootstrap/migration and durable transactions, but no
existing domain repository consumes it yet.

## Non-goals / forbidden expansion

- do not migrate `StateStore`, `DemandRepository` or lifecycle replay;
- do not persist #44 scoped mutable execution;
- do not introduce Demand/Lifecycle/Artifact/Approval/Execution tables;
- do not change YAML/JSON declarative configuration;
- do not change retrieval or provider behavior;
- do not add ORM, Postgres, Redis, distributed locks or replication.

## Frozen decisions

- SQLite is an adapter, not domain semantics.
- The generic boundary is named `DurableRecordStore` to avoid colliding with existing
  canonical/transitional state repositories.
- Payloads remain deterministic JSON objects in this foundation.
- Store schema version uses SQLite `PRAGMA user_version` and fails closed for unknown
  future versions.
- Listing order is lexicographic by record key.
- Nested transactions are not part of the v1 boundary.

## Affected contracts / files

- new: `src/agentsorch/persistence/store.py`
- new: `src/agentsorch/persistence/sqlite.py`
- new: `src/agentsorch/persistence/__init__.py`
- new: `tests/test_durable_record_persistence.py`
- hygiene only: `.gitignore`

No canonical lifecycle contract is changed.

## Risks and failure modes

- accidentally creating a second canonical state model instead of a persistence adapter;
- SQLite-specific types leaking through the public boundary;
- partial writes surviving a failed transaction;
- implicit downgrade of a database created by a newer runtime;
- nondeterministic JSON encoding making persisted payload identity unstable;
- callers treating the generic store as permission to bypass Demand-owned mutation/replay rules.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | backend-neutral behavior | common backend contract tests | `tests/test_durable_record_persistence.py` | implemented; validation pending |
| AC-02 | durable reopen | `test_sqlite_reopen_preserves_records_and_bootstrap_is_idempotent` | same | implemented; validation pending |
| AC-03 | deterministic serialization | `test_sqlite_persists_equivalent_payloads_with_identical_canonical_json` | same | implemented; validation pending |
| AC-04 | namespace isolation | `test_backends_preserve_namespace_isolation_and_support_upsert` | same | implemented; validation pending |
| AC-05 | deterministic listing | `test_backends_list_namespace_records_in_stable_key_order` | same | implemented; validation pending |
| AC-06 | transaction commit | `test_backends_commit_all_operations_in_one_transaction` | same | implemented; validation pending |
| AC-07 | transaction rollback | `test_backends_roll_back_every_operation_when_transaction_fails` | same | implemented; validation pending |
| AC-08 | isolated delete | `test_backends_delete_only_the_addressed_record` | same | implemented; validation pending |
| AC-09 | schema version/fail-closed | reopen + future-schema tests | same | implemented; validation pending |
| AC-10 | no domain semantic change | diff scope + regression suite | persistence package only | pending full validation |
| AC-11 | local DB hygiene | ignore rules | `.gitignore` | implemented; validation pending |

## Negative assertions

- failed transaction leaves no partial record;
- unsupported future SQLite schema remains unchanged after rejection;
- invalid JSON payload is not persisted;
- delete cannot remove the same key from another namespace;
- existing Demand/Lifecycle stores and replay code remain untouched.

## Open questions

none

## Implementation notes

The first migration intentionally contains only a generic `durable_records` table.
Domain-specific relational modeling is deferred until a later issue owns the migration
of a concrete repository.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Connector-side implementation cannot execute the repository suite locally; GitHub CI
is the executable validation source for this branch.

## Completion record

- final status: pending CI and Architecture Guardian REVIEW
- merged PR: pending
- residual risks: integration with existing JSON stores intentionally deferred
