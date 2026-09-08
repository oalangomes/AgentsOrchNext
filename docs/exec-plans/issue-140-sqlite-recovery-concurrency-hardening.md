# Exec plan — SQLite replay, recovery and concurrency hardening

status: active
issue: #140
parent_epic: #136
branch: feat/issue-140-sqlite-recovery-concurrency-hardening
pr: pending
owner: ChatGPT / Alan

## Goal

Prove and harden the existing SQLite durable persistence path under restart,
replay, same-Demand concurrency, interrupted publication, corruption and database
lock contention without moving SQLite semantics into lifecycle/domain contracts.

## Authority and required reading

- `docs/document-authority.md`
- ADR 0024 — Demand persistent lifecycle aggregate
- ADR 0031 — local durable runtime persistence and SQLite backend
- root/runtime/test `AGENTS.md`

## Boundary

### Starts with

#126 provides `DurableRecordStore` + SQLite.
#138 integrates durable persistence behind `DemandRepository`.
#139 provides lossless legacy import and compatibility.

### Ends with

The SQLite adapter and DemandRepository composition have executable proof that:

- restart/reopen preserves canonical progression;
- replay is deterministic and side-effect free after restart;
- concurrent writers with the same governed preconditions have exactly one winner;
- the losing writer leaves no orphan event/state;
- an interruption between event and state publication rolls back and remains clean after reopen;
- corrupted SQLite event data is detected rather than silently repaired;
- future SQLite store schema still fails closed;
- lock/busy contention is bounded and reports the database path + configured timeout.

## Non-goals / forbidden expansion

- no backend selection/default change (#141);
- no distributed/multi-host coordination;
- no Postgres/Redis;
- no lifecycle semantic changes;
- no replacement of Demand optimistic concurrency with SQLite locking;
- no #44 mutable execution integration;
- no retrieval/provider changes;
- no performance tuning beyond bounded busy handling.

## Frozen decisions

- DemandRepository remains aggregate mutation authority.
- SQLite transaction/locking is physical mechanism only.
- Event replay remains source of canonical recovery truth.
- Snapshot corruption may be repaired from valid event truth; event-stream corruption fails.
- Existing default busy timeout remains 5000 ms; tests may select a shorter adapter-local timeout.

## Affected contracts / files

- `src/agentsorch/persistence/sqlite.py`
- `tests/test_durable_record_persistence.py`
- `tests/test_durable_demand_aggregate_persistence.py`

## Risks and failure modes

- two repository instances both commit from the same expected event sequence;
- losing writer leaves an event without matching canonical state;
- rollback looks correct in-process but partial data appears after reopen;
- replay accidentally writes snapshots/events;
- SQLite busy waits indefinitely or surfaces an opaque driver error;
- corruption is mistaken for recoverable snapshot drift;
- adapter mechanics leak into Demand/lifecycle APIs.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | exactly one same-Demand writer wins | two SQLite connections + barrier, same optimistic preconditions | pending |
| AC-02 | loser leaves no orphan event/state | event count/current/replay assertions after concurrent race | pending |
| AC-03 | interrupted event/state publication rolls back across reopen | injected state-current failure over SQLite, close/reopen | pending |
| AC-04 | restart converges to canonical state | ensure -> close -> reopen -> append -> reopen/replay | pending |
| AC-05 | replay repeated and side-effect free | observed SQLite store, repeated replay after reopen | pending |
| AC-06 | future DB schema fails closed | existing `test_sqlite_rejects_unknown_future_store_schema_without_downgrade` | existing |
| AC-07 | corruption/inconsistency detected | corrupt durable event payload then replay fails | pending |
| AC-08 | close/reopen durable | existing + restart progression tests | existing + pending |
| AC-09 | lock/busy bounded and diagnosable | two connections, short configured busy timeout, no sleep | pending |
| AC-10 | backend-neutral domain boundary preserved | production change limited to SQLite adapter; Demand tests use existing persistence port | pending |

## Negative assertions

- no second successful writer from one precondition;
- no orphan event from loser;
- no partial aggregate after rollback/reopen;
- no replay save calls;
- no automatic recovery from corrupted event truth;
- no raw SQLite object/SQL dependency added to DemandRepository;
- no default backend change.

## Open questions

none

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q tests/test_durable_record_persistence.py tests/test_durable_demand_aggregate_persistence.py
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: pending
- merged PR: pending
- residual risk: #141 explicit backend selection/adoption
