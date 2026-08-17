# ADR 0014: CanonicalDemandState as the governed operational state of a Demand

## Status

Accepted.

## Context

AgentsOrch already has a proven `CanonicalContextState` foundation with versioning, events, reducer/replay, evidence and relationship handling. The governed engineering lifecycle now requires that this state model expand beyond one execution/context slice to represent the operational progress of an entire `Demand` across configurable lifecycle stages, artifacts, technical implementation units, gaps, blockers, human interactions and parallel work.

The state model must preserve auditability and replay without becoming a giant document store, transcript store, retrieval index or graph database. It must also support fan-out and concurrent stage progress without assuming one global current stage.

## Decision

AgentsOrch adopts `CanonicalDemandState` as the operational, versioned, replayable and concurrency-safe materialized projection of governed Demand progress and knowledge.

The state is derived from domain events through a reducer. The Event Log records what happened; CanonicalDemandState represents the current operational result.

The following rules are normative:

- `state_schema_version` and concrete Demand `state_version` are distinct;
- a single canonical `current_stage` is not required because multiple StageInstances may be active concurrently;
- Demand lifecycle status and StageInstance status are distinct;
- `ImplementationUnit` is first-class operational state;
- `ImplementationUnitContext` is a governed Artifact referenced by an ImplementationUnit, not mutable context embedded directly into it;
- Artifacts are referenced rather than copied wholesale into state;
- Artifact presentation/rendering is outside canonical Demand state;
- ArtifactPublication remains a separate record and may be referenced only when process-relevant;
- `PendingAction` is first-class for human input, human decision, human approval or external actions required before continuation;
- HumanInput, Decision and Approval remain semantically distinct;
- Gap and Blocker remain distinct, and resolved Gaps remain auditable;
- only selected/governed Evidence is referenced by state; retrieval candidate dumps remain outside;
- ContextView, transcripts, executor stdout/stderr and detailed logs remain external and are referenced through execution/audit records when needed;
- executors never mutate canonical state directly; normalized results become proposals that pass through validation/policy/gates before domain events update state;
- domain-relevant events produce state mutations, while telemetry does not need to increment state version;
- optimistic concurrency prevents stale parallel work from silently overwriting a newer state version;
- checksums/provenance support replay and audit;
- relationships remain scoped to lifecycle governance rather than turning state into a general Graph DB;
- snapshots are persistence/performance optimizations rather than replacements for event/reducer semantics;
- lifecycle definition versions never change silently and future migration must be explicit, governed and evented.

## Incremental evolution requirement

`CanonicalDemandState` must evolve from the existing `CanonicalContextState` incrementally.

The current versioning, events, reducer, replay, evidence and relationship mechanisms are preserved and extended with lifecycle semantics such as LifecycleInstance, StageInstance[], Artifact refs, ImplementationUnit[], Gap/Blocker, PendingAction and Decision/Approval refs.

A big-bang rewrite or rename-first migration is explicitly rejected. Renaming implementation classes/files is secondary to preserving proven behavior and compatibility.

## Consequences

- lifecycle progress can be represented correctly under fan-out and parallel stages;
- artifacts and technical handoffs stay independently versioned and reusable;
- the runtime can explain what was known and approved at any state version without embedding every external object into state;
- human intervention becomes auditable domain state instead of transcript-only behavior;
- concurrent executions can be governed safely through optimistic version checks;
- existing state/replay work remains an asset rather than being discarded for the lifecycle expansion;
- future ContextNeed and ExecutionContextEnvelope contracts can target a specific reproducible Demand state version.

## Non-goals

This ADR does not freeze the final JSON/Python schema, event class names, storage engine, snapshot cadence, distributed transaction mechanism or Graph representation.

It also does not migrate or rename the existing `CanonicalContextState` implementation immediately. That evolution must be incremental and validated through the Engineering Harness.

## Reference

Normative semantic details and examples are maintained in `docs/canonical-demand-state.md`.
