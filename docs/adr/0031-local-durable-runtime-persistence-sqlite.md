# ADR 0031: Local durable runtime persistence and SQLite backend

## Status

Accepted.

Tracking epic: #136.

Initial implementation slice: #126.

## Context

AgentsOrch is lifecycle-first. ADR 0024 establishes `Demand` as the persistent
lifecycle aggregate and defines a governed event stream, materialized
`CanonicalDemandState`, deterministic replay, optimistic concurrency and
Run/Execution correlation.

The current implementation persists operational runtime information primarily as
JSON/JSONL files under local AgentsOrch state directories. That representation
was valuable during the bootstrap because it is transparent, inspectable and easy
to version while contracts are still evolving. It has also already proved
important invariants including snapshots, checksums, append-only events, replay
and compatibility readers.

As the lifecycle expands, the operational state is becoming more relational and
more frequently updated:

```text
Demand
  -> LifecycleInstance
      -> StageInstance[]
      -> Run[]
          -> Execution[]
      -> Artifacts
      -> GateEvaluations
      -> StageOutcomes
      -> Transitions
      -> PendingActions
      -> approvals / evidence / receipts
```

Continuing to coordinate all mutable operational state as independent JSON/JSONL
files increases the cost of atomic multi-record updates, concurrency control,
schema migrations, crash recovery, deterministic querying and lifecycle
inspection. It also risks recreating database semantics manually with file locks,
temporary files and directory conventions.

At the same time, moving all configuration and runtime information into a
database would remove important product properties. Organization-owned lifecycle,
policy, executor and provider configuration benefits from being human-readable,
reviewable in pull requests, diffable in Git and portable across environments.

The architecture therefore needs an explicit distinction between:

```text
declarative desired behavior
        !=
operational runtime state
```

This ADR decides the persistence direction without changing the semantic
ownership decisions already established by lifecycle ADRs.

## Decision

AgentsOrch will introduce a **backend-neutral durable runtime persistence
boundary**, with **SQLite as the first supported local durable backend**.

SQLite is an implementation adapter. It does not become a lifecycle primitive,
source of truth for configuration, authority model, or semantic dependency of
Demand, Resolver, Projector or Executor.

The target shape is:

```text
Organization-owned declarative configuration
YAML / JSON / reference packs
              |
              v
       AgentsOrch runtime
              |
       domain repositories
              |
              v
   durable persistence boundary
          /          \
         /            \
    in-memory        SQLite
     tests          local runtime
```

Future persistence implementations may be added behind the same architectural
boundary when justified. No future backend is implied or required by this ADR.

## Declarative configuration remains outside the operational database

The following continue to be represented as versionable declarative artifacts
unless another explicit architectural decision changes their ownership:

- lifecycle definitions;
- role/context profiles;
- execution policies;
- capability bindings and executor definitions;
- provider configuration;
- organization/reference-pack policy;
- other organization-owned desired configuration.

SQLite may store **resolved/effective operational facts** derived during a run
when a domain contract requires them, but it does not replace the declarative
source from which those facts were resolved.

In short:

```text
YAML/JSON answers:
"How should this organization/runtime behave?"

Operational persistence answers:
"What governed state exists or existed for this execution/lifecycle?"
```

## Domain ownership remains above persistence

ADR 0024 remains authoritative for aggregate ownership.

`DemandRepository`, or another explicitly domain-owned repository introduced by
a later contract, owns lifecycle persistence semantics. A generic persistence
adapter must not become a shortcut that allows arbitrary runtime code to bypass
Demand-owned mutation, currentness checks, optimistic concurrency, event
ordering, provenance or replay rules.

Forbidden shape:

```text
Lifecycle code
   -> sqlite3
   -> UPDATE whatever
```

Also forbidden:

```text
Lifecycle code
   -> generic DurableRecordStore
   -> mutation that bypasses DemandRepository invariants
```

Required shape:

```text
Lifecycle semantics
       |
       v
domain repository / aggregate boundary
       |
       v
durable persistence port
       |
       v
SQLite adapter
```

The first foundation slice may expose a generic `DurableRecordStore` to prove
backend neutrality and storage mechanics, but no existing lifecycle repository
is migrated merely by that contract existing.

## SQLite is local-first, not universal semantics

SQLite is selected as the initial durable backend because AgentsOrch is currently
local-first and Python already provides `sqlite3` in the standard library.

Relevant properties are:

- single-file local deployment;
- transactional writes and rollback;
- durable reopen after process restart;
- mature locking and crash-recovery behavior;
- indexes/queryability when relational modeling becomes justified;
- explicit schema migration support;
- no external service requirement;
- no new mandatory package dependency for the initial adapter.

These are implementation advantages. They must not leak into canonical contracts
as assumptions such as SQLite row IDs, SQL syntax, table names, journal mode or
connection objects.

## Persistence schema and domain schema are different versions

The runtime must distinguish:

```text
store schema version
    !=
record/domain schema version
    !=
CanonicalDemandState.state_version
    !=
event_sequence
```

The SQLite backend owns a store schema version and explicit migrations.

Individual persisted payloads may retain their own contract/schema version as
required by their owning domain contracts.

A database created by a newer unsupported runtime must fail closed. The current
runtime must not silently downgrade or reinterpret it.

## Initial storage model

The foundation may begin with a deliberately small generic table:

```text
durable_records
---------------
namespace
record_key
schema_version
payload_json
created_at
updated_at

PRIMARY KEY(namespace, record_key)
```

Canonical deterministic JSON payloads are acceptable at this stage. This allows
the persistence mechanics to stabilize before the lifecycle domain model is
prematurely decomposed into many relational tables.

This generic representation is not the final relational model for every domain
concept. Fields should be promoted to typed tables/indexes only when a concrete
domain query, integrity rule or performance requirement justifies that evolution.

## Transactions and concurrency

SQLite transactions provide atomic storage mechanics, but **database locking does
not replace governed concurrency semantics**.

The runtime must still enforce, at the Demand/domain repository boundary:

- expected state version;
- current StageInstance applicability;
- check-and-write atomicity when a write depends on a governed check;
- no orphan event/state from losing writers;
- ordering between governed event/state updates required by the domain;
- mutable resource isolation/serialization rules defined by lifecycle execution.

This is particularly important for #44. The persistence epic may run in parallel
with #44 at the foundation level, but integration with scoped mutable execution
must wait for that contract to stabilize.

## Replay and recovery

Changing the physical storage backend must not change replay semantics.

Replay:

- reconstructs governed state from persisted facts;
- does not invoke executors;
- does not call providers or network;
- does not mutate source/workspaces;
- does not create new domain events merely because replay occurred.

SQLite recovery/crash behavior is a mechanism used by the repository; it is not a
license to invent new semantic state during startup.

## Existing JSON/JSONL compatibility

Existing JSON/JSONL persisted state is not invalidated by adopting this ADR.

Migration is incremental:

1. establish the persistence port and SQLite adapter;
2. integrate concrete domain repositories only after their semantics are stable;
3. implement lossless legacy import/read compatibility;
4. prove replay/state equivalence and idempotent migration;
5. harden restart/concurrency/failure behavior;
6. only then decide whether SQLite becomes the default local backend;
7. remove older write paths only through a later explicit compatibility
   decision.

Legacy files must not be rewritten merely to make migration easier. Unsupported
or corrupt state fails explicitly rather than being guessed.

## Security

Persistence must preserve the existing rule that secrets, tokens and credentials
are not written in plaintext to runtime state, audit, envelopes or receipts.

A database being local does not make secret persistence acceptable. Domain
contracts should persist handles/references when credentials are required.

## Alternatives considered

### Continue only with JSON/JSONL files

Rejected as the long-term operational persistence direction. Files remain useful
for declarative configuration, exported evidence and compatibility, but using
them as the only mutable runtime database increasingly requires custom
transaction, locking, indexing and migration machinery.

### Put all configuration in SQLite

Rejected. It would weaken Git diff/review, portability and organization-as-code
properties while conflating desired configuration with runtime state.

### Make SQLite a direct lifecycle dependency

Rejected. That would couple domain semantics to one storage engine and violate
the existing lifecycle/repository boundaries.

### Introduce an ORM immediately

Rejected for the foundation. The initial problem can be solved with the Python
standard library and a small explicit adapter. An ORM may be reconsidered only if
later relational complexity demonstrates a concrete need.

### Start with Postgres or another server database

Rejected for the current local-first scope. A server database adds operational
cost without a proven need for remote/distributed coordination. This ADR does not
forbid a future adapter.

### Replace event/replay semantics with database state

Rejected. Persistence mechanism does not supersede the governed event/state model
defined by the lifecycle architecture.

## Consequences

Positive:

- operational state gains a path to atomic local transactions and durable
  recovery;
- schema migrations become explicit;
- future state inspection/querying becomes easier;
- the runtime remains local-first with no external database service;
- storage stays replaceable behind a neutral boundary;
- declarative configuration remains reviewable and versionable.

Costs and risks:

- a second persistence path exists temporarily during migration;
- compatibility/import logic must be maintained until old state is retired;
- SQLite concurrency behavior must be tested rather than assumed;
- a generic durable store could become an architectural bypass if domain callers
  use it directly;
- schema evolution now exists at both storage and domain-contract levels and must
  remain explicitly distinguished.

## Implementation roadmap

Tracked by epic #136:

1. #126 — backend-neutral durable record foundation + SQLite adapter;
2. #138 — integrate durable storage behind the Demand repository boundary;
3. #139 — legacy JSON/JSONL import and compatibility;
4. #140 — replay/recovery/concurrency hardening;
5. #141 — selectable backend and explicit SQLite adoption/default decision.

## Adoption outcome after recovery hardening

Issue #141 completes the adoption decision after #139/#140:

- SQLite is the builtin local persistence default;
- the default database path is `.agentsorch/runtime.db`;
- absence of a repository-level override still resolves to SQLite through builtin
  product configuration;
- `agentsorch init` materializes the SQLite selection explicitly;
- `file` remains available as an explicitly selected alternative/test backend;
- unknown backends fail configuration validation;
- configured SQLite failure never falls back silently to file persistence;
- persistence diagnostics report the effective backend, location and store schema
  without creating a new database merely to inspect configuration.

AgentsOrch has not been released at the time of this adoption. The product does
not therefore require a public migration command, reverse migration, or an
operational rollback journey between file and SQLite backends. The compatibility
and import mechanisms proved by #139 remain valid engineering evidence and may
support development-state recovery, but they are not a required user-facing
migration workflow.

The file backend is not removed by this decision. It remains useful as an explicit
alternative and test backend behind the same domain-owned persistence boundary.

## Required regression proof

Before SQLite can become the default local runtime backend, the implementation
must prove at minimum:

- semantic equivalence for the supported Demand lifecycle path;
- deterministic serialization and replay;
- restart/reopen durability;
- transactional commit and rollback;
- optimistic concurrency and exactly-one-winner behavior where required;
- no orphan domain event/state from losing writers;
- idempotent legacy migration/import;
- fail-closed handling of unsupported future store schemas;
- no replay executor/provider/source side effects;
- no plaintext secret persistence;
- unchanged behavior when lifecycle/retrieval semantics are outside the
  persistence change.

## Relationship to earlier ADRs

- ADR 0006 remains compatible with the local-first direction.
- ADR 0008 remains authoritative for governed state/context semantics.
- ADR 0024 remains authoritative for Demand aggregate ownership, event history
  and replay semantics.
- ADR 0025 remains separate: retrieval cache/provider concerns must not be
  collapsed into lifecycle persistence.
- ADR 0031 decides the physical persistence direction and abstraction boundary;
  it does not redefine the canonical lifecycle vocabulary or aggregate model.
