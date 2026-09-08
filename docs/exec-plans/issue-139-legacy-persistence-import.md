# Exec plan — legacy Demand persistence import and compatibility

status: active
issue: #139
parent_epic: #136
branch: feat/issue-139-legacy-persistence-import
pr: pending
owner: ChatGPT / Alan

## Goal

Provide an explicit, lossless and side-effect-free path to promote an existing
file-backed Demand aggregate (JSON/JSONL) into the configured durable persistence
behind `DemandRepository`, while keeping the legacy files readable and unchanged.

## Authority and required reading

- `docs/document-authority.md`
- ADR 0024 — Demand persistent lifecycle aggregate
- ADR 0031 — local durable runtime persistence and SQLite backend
- root/runtime/test `AGENTS.md`

## Boundary

### Starts with

#138 has integrated `DemandRepository` with a backend-neutral
`DemandAggregatePersistence` boundary. File persistence remains the default and
`DurableDemandAggregatePersistence` is an explicit opt-in.

### Ends with

An explicitly invoked `DemandRepository` import operation can:

- read one existing file-backed Demand aggregate without mutating it;
- validate supported contract versions and internal replay/state consistency;
- atomically promote metadata, pinned lifecycle, lifecycle instance, original
  event identities/order/timestamps and canonical current state;
- return idempotently when the target already contains the exact same aggregate;
- fail closed when target contents differ or source contracts are unsupported;
- leave both the legacy reader and the durable reader usable after promotion.

## Non-goals / forbidden expansion

- no automatic startup migration;
- no deletion or rewriting of legacy JSON/JSONL;
- no SQLite/default backend selection (#141);
- no multi-process/concurrency hardening beyond existing transaction semantics (#140);
- no new lifecycle events or semantic upcast;
- no migration of separately addressed audit/source artifacts outside the
  Demand aggregate persistence boundary established by #138;
- no retrieval/provider changes;
- no #44 mutable execution changes.

## Frozen decisions

- Demand remains the aggregate mutation boundary (ADR 0024).
- Durable persistence is physical mechanism only (ADR 0031).
- Legacy files remain valid/readable during compatibility.
- Unsupported/corrupt source state fails explicitly rather than being guessed.
- Import preserves existing event identity and does not synthesize lifecycle work.

## Affected contracts / files

- `src/agentsorch/lifecycle/state.py`
- `tests/test_legacy_demand_persistence_import.py`

## Risks and failure modes

- source replay accidentally repairs/rewrites legacy state;
- import generates new event identities/timestamps instead of preserving history;
- partial durable records remain after an interrupted promotion;
- a second import duplicates events or writes;
- an existing different target is silently overwritten;
- future/unknown domain schema is accepted through permissive readers;
- persisted current state disagrees with replayed event truth.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | realistic legacy aggregate imports deterministically | full file-to-durable promotion | `tests/test_legacy_demand_persistence_import.py` | pending |
| AC-02 | replay after import reproduces expected checksum/state | source/target replay equivalence | same | pending |
| AC-03 | import is idempotent | second import performs zero durable writes | same | pending |
| AC-04 | intermediate failure rolls back | injected target save failure leaves no promoted aggregate | same | pending |
| AC-05 | legacy source is unchanged | byte-for-byte source tree comparison | same | pending |
| AC-06 | no runtime executor/provider effect | import uses persistence/reducer path only; tripwire regression | same | pending |
| AC-07 | unsupported version fails closed | future Demand schema rejected before target writes | same | pending |
| AC-08 | legacy and durable readers coexist | both replay same checksum after import | same | pending |

## Negative assertions

- no source file changes;
- no synthesized Demand events;
- no duplicate target events;
- no partial target metadata/state/event after rollback;
- no overwrite of a different initialized target;
- no executor/provider/workspace execution path;
- no silent schema downgrade.

## Open questions

none

## Implementation notes

Historical file snapshots are derived materializations. The promoted semantic
contract is the Demand metadata, pinned lifecycle definition, lifecycle instance,
ordered immutable event stream and validated canonical current state. Legacy
snapshot files remain untouched and available in the compatibility source.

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

- final status: pending
- merged PR: pending
- residual risks: #140 concurrency/recovery hardening; #141 backend adoption
