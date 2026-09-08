# Exec plan — durable Demand aggregate persistence

status: completed
issue: #138
parent_epic: #136
branch: feat/issue-138-demandrepository-durable-backend
pr: #149
owner: ChatGPT / Alan

## Goal

Allow `DemandRepository` to persist the same governed Demand aggregate through a
backend-neutral aggregate-persistence boundary, with the existing file backend as
the unchanged default and a durable-record implementation as an explicit opt-in.

The integration must preserve ADR 0024 aggregate ownership and ADR 0031 storage
neutrality. It must not integrate the still-open #44 mutable-execution path.

## Authority

- `docs/document-authority.md`
- ADR 0024 — Demand persistent lifecycle aggregate
- ADR 0031 — local durable runtime persistence and SQLite backend
- root/runtime/test `AGENTS.md`
- Architecture Guardian invariants AG-05, AG-13, AG-20

## Boundary

### Starts with

`DemandRepository` directly owns file-backed Demand metadata, `DemandEventStore`
and `DemandStateStore`.

### Ends with

`DemandRepository` owns the same domain semantics but delegates physical aggregate
persistence to a typed `DemandAggregatePersistence` boundary.

- legacy/file persistence remains the default;
- durable persistence is explicit and backend-neutral;
- SQLite is supplied only through the already-neutral `DurableRecordStore`;
- event + canonical-state writes are one durable storage transaction;
- replay still reduces persisted events and invokes no executor/provider/workspace effect.

## Non-goals

- no automatic JSON/JSONL import;
- no deletion of legacy files;
- no SQLite default selection;
- no #44 mutable-execution integration;
- no new lifecycle events or reducer semantics;
- no retrieval/provider changes;
- no distributed locking or WAL/concurrency hardening beyond preserving current domain guards.

## Acceptance evidence

| AC | Proof |
|---|---|
| same Demand progression | file vs durable semantic state/checksum equivalence |
| event ordering | identical event-type ordering with validated monotonic sequences |
| optimistic concurrency | stale expected state/event version rejected without orphan event/state |
| currentness atomicity | existing Demand mutation lock + durable transaction encloses governed append |
| replay checksum | durable reopen/replay equals committed canonical state |
| replay side effects | no executor/provider introduced; pure repository replay test |
| backend neutrality | durable adapter accepts `DurableRecordStore`, never `sqlite3` |
| #44 isolation | diff does not change mutable execution/recovery contracts |

## Risks

- generic durable store bypassing DemandRepository;
- event persisted without matching canonical state;
- physical backend changing event identity/order;
- replay depending on file-only paths;
- legacy default behavior changing accidentally.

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

## Completion record

Completed on PR #149.

Validated on exact head `8bb41bd74527f608cb2ab36eb066bc780d592464`:

- Fast feedback gate: PASS;
- Solr integration: PASS;
- Full tests and package: PASS;
- route-runner: PASS;
- Architecture Guardian final verdict: PASS for #138 scope.

The following remain planned follow-up slices, not unresolved findings in #138:

- #139 — legacy JSON/JSONL import and compatibility;
- #140 — SQLite replay, recovery and concurrency hardening;
- #141 — selectable local persistence backend and SQLite adoption.

#44 mutable-execution/recovery semantics remain intentionally untouched.
