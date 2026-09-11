# CanonicalDemandState

## Definition

`CanonicalDemandState` is the operational, versioned, replayable and concurrency-safe materialized projection of the governed knowledge and progress required to continue a `Demand`.

It is derived from domain events and primarily contains identities, operational state and references to other canonical entities. It does not replace original sources, Artifact contents, ContextViews, transcripts or execution logs.

Conceptually:

```text
Domain Events
    -> StateReducer
        -> CanonicalDemandState vN
```

`Event Log` records what happened. `CanonicalDemandState` represents the current operational result of that history.

## Evolution from CanonicalContextState

The current `CanonicalContextState` already proves important mechanisms such as versioning, events, reducer, replay, evidence and relationships. `CanonicalDemandState` must evolve that foundation incrementally rather than replace it through a big-bang rewrite.

```text
CanonicalContextState
    |-- versioning
    |-- events
    |-- reducer
    |-- replay
    |-- evidence
    `-- relationships
          |
          v
add lifecycle semantics
add StageInstance[]
add Artifact refs
add ImplementationUnit[]
add Gap / Blocker
add PendingAction
add Decision / Approval refs
          |
          v
CanonicalDemandState
```

A class/file rename is secondary to preserving the proven semantics and compatibility of the existing runtime.

## Schema version vs state version

Two different versions must be represented:

- `state_schema_version`: version of the CanonicalDemandState contract/shape;
- `state_version`: monotonic version of one concrete Demand state.

```text
CanonicalDemandState schema @2

DEM-123
  State v17
  State v18
  State v19
```

`state_schema_version != state_version`.

This distinction allows AgentsOrch to evolve its own state contract while preserving replay and interpretation of older Demand histories.

## Demand status vs StageInstance status

Demand lifecycle status remains deliberately small. Initial values are conceptually:

```text
active
completed
failed
cancelled
```

A `StageInstance` has its own operational status, such as:

```text
pending
ready
running
blocked
completed
failed
cancelled
```

A Demand may remain `active` while one StageInstance is `blocked`.

## No mandatory single current stage

A canonical `current_stage` is insufficient when the lifecycle uses fan-out or parallel work.

For example:

```text
implementation/backend   running
implementation/frontend  completed
implementation/bff       blocked
```

The canonical model therefore tracks `StageInstance[]`. A user-facing projection may summarize the Demand as being in `implementation`, but the state must retain the concrete parallel stage instances.

## ImplementationUnit

`ImplementationUnit` is a first-class operational entity in CanonicalDemandState. It identifies a concrete implementation boundary discovered during governed technical work.

In v1, `ImplementationUnit.depends_on` records traceability and engineering knowledge only. The runtime must not infer execution order, scheduling edges, readiness or automatic blocking from it. Any future ordering semantics require an explicit versioned lifecycle policy.

An ImplementationUnit may represent, for example:

- backend service;
- frontend;
- library;
- integration;
- BFF;
- API;
- job;
- infrastructure component;
- an entire repository when that is the appropriate boundary.

A conceptual unit may carry identity and operational metadata such as type, repository/location reference, component, stack, ownership and dependency references.

`ImplementationUnit` does not embed its canonical technical handoff content.

Identification and current-set activation are distinct governed facts. An
`ImplementationUnitIdentified` event materializes a unit for one deterministic
set without changing which set is current. After every declared member is
materialized and validated, one `ImplementationUnitSetActivated` event records
an immutable activation in `implementation_unit_sets` and switches
`implementation_unit_set_ref` plus `implementation_unit_set_members` atomically.
Partial materialization therefore remains replayable while the previous set (or
no set) stays current.

The activation registry is canonical state, not an event-store side lookup. It
preserves every set that has ever become canonical, including exact membership,
governing TechnicalDiscovery/producer provenance and checksum. Consequently the
pure StateReducer can reject late membership or semantic mutation for both the
current set and any historical activated set from `state N + event` alone.
Historical units and activation records remain in state after a later set becomes
current.

## ImplementationUnitContext

`ImplementationUnitContext` is a governed Artifact, not mutable content embedded directly in `ImplementationUnit`.

```text
ImplementationUnit
      |
      `-- typed relation/reference --> ImplementationUnitContext vN
```

A new technical discovery may create a new Artifact revision:

```text
ImplementationUnitContext v1
      -> context gap
      -> ImplementationUnitContext v2
```

without redefining the identity of the ImplementationUnit itself.

## Artifact references

CanonicalDemandState references Artifacts rather than embedding full Artifact payloads.

Conceptually:

```json
{
  "artifact_refs": [
    {
      "ref": "functional-specification:DEM-123@3",
      "type": "functional-specification",
      "status": "approved"
    }
  ]
}
```

The runtime must be able to determine the governing/current Artifact revision while preserving historical refs and supersession history.

Artifact content belongs to the Artifact store/domain, not to the state snapshot.

## Artifact presentation and publication

Artifact presentation remains outside canonical Demand state.

The state does not embed:

- Markdown layouts;
- tables/headings configuration;
- wiki markup;
- templates;
- rendered HTML/DOCX;
- Confluence bodies;
- other rendered representations.

`ArtifactRenderProfile` and `ArtifactRenderer` remain separate concerns.

`ArtifactPublication` is also a separate entity. CanonicalDemandState may reference a publication when it is operationally relevant to a lifecycle/gate, but it does not embed the published representation.

For example:

```text
CanonicalDemandState
      -> ArtifactPublication ref
          -> external wiki/Confluence/repository destination
```

## PendingAction

`PendingAction` is first-class state for work that must be completed before a StageInstance can continue.

Initial semantic types may include:

```text
human_input
human_decision
human_approval
external_action
```

A typical blocked flow is:

```text
StageInstance: blocked
Blocker: human_decision_required
PendingAction: PA-42
```

When the pending action is resolved, the result is recorded through its proper domain entity/event rather than as an untyped text field.

## HumanInput, Decision and Approval

`HumanInput`, `Decision` and `Approval` remain distinct canonical concepts.

The state may reference them through operational refs/indexes, but must not collapse them into a generic `human_answer` field.

A response path is event-driven:

```text
Human response
    -> HumanInputRecorded / DecisionRecorded / ApprovalGranted
    -> BlockerResolved when applicable
    -> StateReducer
    -> CanonicalDemandState vN+1
```

## Gap and Blocker

`Gap` and `Blocker` remain distinct.

- `Gap`: identifies missing or insufficient knowledge/contract/context/decision.
- `Blocker`: explains why progress cannot continue at this moment.

A Gap may create a Blocker, but not every Gap must block the lifecycle.

Resolved Gaps remain auditable and may reference the Artifact, Decision, HumanInput or other resolution that closed them.

```text
Gap #17: functional_gap
    -> FunctionalSpecification v4
    -> Gap #17 resolved
```

The Gap is not deleted after resolution.

## Evidence

CanonicalDemandState stores only evidence references that are relevant to governed/canonical knowledge or process state.

It must not become another retrieval index containing every EvidenceCandidate ever discovered.

```text
Retrieval
  -> EvidenceCandidate[]
  -> Resolver
  -> selected/used Evidence
  -> Artifact / Decision / Context / governed state refs
```

Full retrieval diagnostics remain outside canonical state.

## Execution references

Execution stdout, stderr, prompts, model responses, token streams and detailed logs are not embedded in CanonicalDemandState.

The state may hold `execution_refs[]` when executions are operationally relevant. Detailed information remains in `ExecutionRecord`, `Receipt` and audit/log storage.

## ContextView

`ContextView` is not embedded into the state.

A ContextView is projected from a specific state version and records that provenance:

```text
CanonicalDemandState v18
    -> ContextNeed
    -> ContextView
       source_state_version: 18
```

An Execution/Receipt can then record the ContextView ref/checksum and source state version, allowing the runtime to explain exactly what context an executor received.

## Executor isolation

Executors never mutate CanonicalDemandState directly.

```text
Executor
   -> ExecutionResult
   -> proposals
      |-- Artifact
      |-- Gap
      |-- Evidence
      `-- Decision candidate
   -> validation / policy / gate
   -> Domain Events
   -> StateReducer
   -> CanonicalDemandState
```

Model or executor output is not canonical merely because execution completed successfully.

## Domain events

All domain-relevant mutations are represented through events before being reduced into state.

Conceptual events include:

```text
DemandLifecycleStarted
StageInstanceCreated
StageStarted
StageBlocked
StageCompleted
ImplementationUnitIdentified
ImplementationUnitSetActivated
ArtifactProposed
ArtifactValidated
ArtifactApproved
ArtifactSuperseded
GapDetected
GapResolved
BlockerCreated
BlockerResolved
HumanInputRecorded
DecisionRecorded
ApprovalGranted
TransitionApplied
LifecycleCompleted
```

Exact event names and schemas are an implementation concern to refine later.

Telemetry such as stdout chunks, token emissions, heartbeats or progress messages does not need to create a new canonical `state_version`.

## Optimistic concurrency

CanonicalDemandState supports optimistic concurrency.

A domain mutation may be evaluated against an expected state version:

```text
expected_state_version: 42
```

If another concurrent operation already produced state version 43, the stale mutation must not silently overwrite it. The operation must be rejected/re-evaluated according to runtime policy.

This is necessary for fan-out, parallel stages, human actions and multiple simultaneous executions without requiring a general distributed transaction engine.

## Checksums and provenance

Each canonical state version may preserve:

- `state_schema_version`;
- `state_version`;
- checksum;
- previous state checksum/ref;
- last relevant event ref;
- timestamps/provenance as needed.

This supports replay, audit, corruption detection, receipt verification and ContextView provenance.

## Relationships

CanonicalDemandState may retain relationships required to govern the Demand, for example:

```text
ImplementationUnit B depends_on ImplementationUnit A
ImplementationUnitContext v3 implements FunctionalSpecification v5
```

The state is not a general Graph Database. Relationships remain bounded to operational lifecycle needs. A future Graph capability may project or enrich those relationships without moving graph semantics into the canonical state model.

## Snapshots

State snapshots are a persistence/performance optimization, not a replacement for event semantics.

For example:

```text
snapshot v80
+ events 81..100
    -> CanonicalDemandState v100
```

The event/reducer model remains the basis for reproducibility.

## Lifecycle migration

A Demand never changes lifecycle definition version silently.

If explicit lifecycle migration is introduced, it must be governed and evented, preserving at least source version, target version, actor/reason and migration/policy metadata.

```text
LifecycleMigrationRequested
    -> validation/policy
    -> LifecycleMigrated
    -> CanonicalDemandState vN+1
```

## Versioned native state contracts

Readers validate a state according to its declared schema version. Native v3
payloads remain readable through the v3 reader and schemas; v4 adds the
Slice-01 context records, and v5 adds governed Gap/Decision/transition-loop
state plus explicit StageInstance and Artifact currentness. Native v6 is the
Slice-03 successor: it persists complete first-class ImplementationUnits, every
immutable activated unit-set record, the current deterministic unit-set
reference/member identity, and scoped LifecycleContextView v2 records. Native
v7 adds configured-validation results and relevant-input compatibility
decisions as separate facts; neither is collapsed into structural
`ValidationReport.valid`. Executed validation results reference a governed
Execution, its accepted-result checksum and content-addressed evidence refs;
the reducer rejects cross-stage, cross-binding, cross-capability or checksum
correlation mismatches. Versions v1-v6 remain readable and are not
reinterpreted. Promotion is an explicit persisted lifecycle migration event;
no lossy coercion exists.

## Conceptual shape

This is illustrative and not a frozen schema:

```json
{
  "state_schema_version": 1,
  "state_version": 42,
  "checksum": "...",
  "demand_ref": "DEM-123",
  "lifecycle": {
    "definition_ref": "new-project@1",
    "instance_ref": "lifecycle-DEM-123",
    "status": "active"
  },
  "stage_instances": [],
  "implementation_units": [],
  "artifact_refs": [],
  "decision_refs": [],
  "approval_refs": [],
  "gaps": [],
  "blockers": [],
  "pending_actions": [],
  "relationships": [],
  "evidence_refs": [],
  "execution_refs": [],
  "last_event_ref": "..."
}
```

The canonical state explicitly does not embed Artifact payloads, rendered representations, RenderProfiles, transcripts, retrieval candidate dumps or executor logs.

## Invariants

1. CanonicalDemandState is an operational materialized projection derived from domain events.
2. Event Log is history; State is the current situation.
3. `state_schema_version` and `state_version` are distinct.
4. A single `current_stage` is not required.
5. StageInstances represent concrete progress and enable fan-out.
6. Demand lifecycle status and StageInstance status are distinct.
7. ImplementationUnit is first-class state.
8. ImplementationUnitContext is an Artifact, not embedded mutable unit content.
9. Artifacts are held by reference rather than duplicated in state.
10. Artifact presentation/rendering does not belong to canonical state.
11. ArtifactPublication is separate; state may reference it only when process-relevant.
12. PendingAction is first-class.
13. HumanInput, Decision and Approval remain distinct.
14. Gap and Blocker remain distinct.
15. Resolved Gaps remain auditable.
16. Evidence represented in state is selective, not a retrieval dump.
17. ContextView, transcript and detailed execution logs remain outside state.
18. Executors never mutate canonical state directly.
19. Executor outputs are proposals before canonicalization.
20. Domain mutations pass through Events + StateReducer.
21. Telemetry does not need to increment canonical state version.
22. CanonicalDemandState supports optimistic concurrency.
23. State versions preserve checksum/provenance sufficient for audit/replay.
24. Relationships remain scoped to lifecycle governance; state is not a Graph DB.
25. Snapshots are optimizations rather than replacements for Event Log semantics.
26. Lifecycle definition version never changes silently.
27. Evolution from the existing CanonicalContextState is incremental, preserving proven runtime mechanisms rather than performing a big-bang rewrite.
28. Activated ImplementationUnit-set membership and governing provenance are immutable for current and historical sets and are enforceable by the pure reducer without an event-store lookup.

## Short definition

> `CanonicalDemandState` is the operational, versioned, replayable and concurrency-safe projection of the governed knowledge and progress required to continue a Demand, derived from events and composed primarily of identities, state and references to external canonical entities.
