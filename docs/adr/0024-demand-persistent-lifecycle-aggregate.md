# ADR 0024: Demand is the persistent lifecycle aggregate

## Status

Accepted.

## Context

The context-first bootstrap persists `CanonicalContextState`, events and plans
inside one run directory. That layout proved versioning, snapshots, optimistic
locking, checksums and deterministic replay, but the governed lifecycle can
pause for human input and resume through later Runs while remaining the same
Demand and LifecycleInstance.

A run-scoped aggregate would fragment lifecycle history and make stage loops,
pending actions, fan-out and long-lived auditability ambiguous.

## Decision

`Demand` is the persistent aggregate root. Its canonical state and governed
event stream belong to the Demand/LifecycleInstance, not to an individual Run.

By default one Demand has one active governing LifecycleInstance. The instance
is bound to an exact LifecycleDefinition version. Changing that definition or
version requires an explicit, validated and evented migration.

The relationship is:

```text
Demand
  `-- LifecycleInstance
        |-- StageInstance[]
        |-- Run R1
        |     |-- Execution E1
        |     `-- Execution E2
        |-- blocked / PendingAction
        `-- Run R2 resumes the same LifecycleInstance
              `-- Execution E3
```

- **Demand** is the long-lived governed entity.
- **LifecycleInstance** is the concrete execution of one versioned
  LifecycleDefinition for that Demand.
- **Run** is a governed attempt/session to advance the Demand. It may perform
  zero, one or multiple StageInstances/Executions. A new Run does not create a
  new Demand aggregate.
- **Execution** is one concrete call to an Executor or CapabilityBinding and
  owns its ExecutionContextEnvelope, ExecutionResult and Receipt references.

## Event stream and state

The aggregate/event-stream key is `demand_id`. `run_id` remains mandatory for
correlation and audit when an event occurs inside a Run, but it does not own
Demand state.

A domain event envelope supports, when applicable:

```text
event_id
event_schema_version
aggregate_id / demand_id
lifecycle_instance_id
run_id
stage_instance_id
execution_id
causation_id
correlation_id
timestamp
type
payload
```

Not every event requires every optional scope identifier. Event type and schema
version determine the required fields.

`CanonicalDemandState` is the materialized projection of the Demand event
history. `state_version` is monotonic per Demand.
`state_schema_version != state_version`. Snapshots are performance and recovery
optimizations; event semantics plus deterministic reducers remain the basis of
reconstruction. Replay never reruns providers, executors, validators or other
external effects.

## Incremental migration

The current structures remain transitional compatibility surfaces:

- `CanonicalContextState.run_id` and `plan_id`;
- run-local `events.jsonl` and state snapshots;
- `ExecutionPlan` and `PlanStep`;
- `plan-vN.json` persistence;
- existing Invocation, Result and Receipt files.

Migration is additive:

1. assign explicit schema versions to new Demand events and state;
2. keep readers for current run-scoped artifacts;
3. adapt legacy histories into a synthetic Demand stream without changing the
   original files or receipts;
4. introduce deterministic upcasters for supported historical event/schema
   versions;
5. preserve legacy checksums as recorded evidence and compute new aggregate
   checksums over the upcast canonical representation;
6. move new writes gradually to Demand-scoped storage while allowing Run audit
   records to remain separately addressable;
7. remove legacy write paths only through a later explicit compatibility
   decision.

Upcasting is pure and side-effect free. Replay of an old history must not invoke
providers, network, tools, executors or validators. Unsupported or corrupt
history fails explicitly rather than being guessed.

The target persistence shape is conceptual and may be refined without changing
ownership:

```text
.agentsorch/
  demands/<demand-id>/
    demand.json
    lifecycle.json
    events.jsonl
    state/
    runs/<run-id>/
      executions/
      invocations/
      results/
      receipts/
```

## Consequences

- human blocking and later resumption continue the same aggregate;
- lifecycle loops and fan-out share one monotonic state history;
- Run remains useful for operational correlation without fragmenting truth;
- existing context-first persistence can evolve instead of being rewritten;
- schema evolution and historical replay become explicit implementation work;
- ExecutionPlan remains a transitional execution structure, not the normative
  lifecycle definition.

## Required regression proof

Implementation must prove legacy history reading, pure upcasting, replay
checksum stability, resume across two Runs, optimistic concurrency per Demand
and preservation of Invocation/Receipt provenance.
