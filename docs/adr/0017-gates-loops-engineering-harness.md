# ADR 0017: Gates, lifecycle loops and Engineering Harness

## Status

Accepted.

## Context

The governed lifecycle foundation requires a precise separation between configurable gate semantics, runtime gate evaluations, semantic stage outcomes, transition resolution, bounded correction/lifecycle loops and deterministic verification of runtime behavior.

Without this separation, executor success, artifact validity, stage completion and lifecycle transition can collapse into one ambiguous concept. That would allow models/executors to advance process state without independent validation and would make loops, human approvals, fan-out and replay difficult to reason about or test.

Composite gates also need enough expressive power for realistic organizational governance without becoming an arbitrary workflow/expression language.

## Decision

AgentsOrch adopts the following normative separation:

```text
GateDefinition
      -> GateEvaluation
      -> StageOutcome
      -> TransitionResolver
      -> Transition
```

`GateDefinition` is configuration. `GateEvaluation` is an immutable/auditable runtime result against explicit versioned inputs.

Gate outcomes are normalized to:

- `PASS`;
- `FAIL`;
- `NEEDS_REVISION`;
- `BLOCKED`.

`NEEDS_REVISION` represents bounded correction within the current StageInstance. Missing human approval is normally `BLOCKED`, not `FAIL`.

Approval remains a separate first-class entity consumed by human-approval gates. Re-evaluation creates a new GateEvaluation and never overwrites prior history.

Deterministic gate mechanisms are preferred whenever a known rule can be checked mechanically. Model-assisted evaluation remains available for qualitative judgement but does not replace deterministic schema/test/policy checks.

### Composite gates

Composite Gate v1 supports:

- `all`;
- `any`;
- `at_least(N)`.

Composite gates may reference other composite gates but must form an acyclic composition graph.

Named applicability conditions/policies are resolved before aggregation. Non-applicable child gates are excluded rather than recorded as artificial PASS outcomes.

Composite results preserve every child GateEvaluation and aggregation diagnostics. Aggregation must not erase required actions or reasons.

`at_least(N)` must detect when the configured threshold has become mathematically unreachable and return an explicit failure/diagnostic such as `composite_unsatisfiable`.

Weighted scoring, arbitrary boolean/expression DSLs and embedded scripting are explicitly out of scope for v1. Aggregation semantics are distinct from evaluation scheduling strategies such as parallel, sequential or short-circuit execution.

### StageOutcome and transition resolution

`StageOutcome` is the semantic result of a StageInstance. GateEvaluation and StageOutcome are intentionally distinct: a Technical Design stage can correctly pass its gates while producing a semantic `functional_gap` outcome.

GateEvaluation never selects the next stage. `TransitionResolver` applies explicit LifecycleDefinition rules using current StageInstance, StageOutcome, relevant GateEvaluations and CanonicalDemandState.

### Bounded loops

Artifact correction loops and lifecycle loops remain distinct.

Local correction is bounded by Stage/Runtime policy. Lifecycle loops revisit configured stages over evolved state, preserve all historical artifacts/events/causation and are also bounded by explicit policy such as maximum stage visits or transition uses.

Exceeding a loop/correction bound never forces PASS or schedules an unbounded model loop; configured policy handles escalation, blocking, failure or human intervention.

### Fan-out and join

Fan-out creates scoped StageInstances. Initial join semantics remain `all`: downstream work is released only when all required child instances satisfy configured terminal outcomes.

A separate first-class JoinEvaluation entity is not required in v1.

### Runtime safety invariants

Non-negotiable runtime safety properties are not organization Gates. Examples include state optimistic concurrency, immutable Artifact revisions, prohibition of direct executor state mutation, lifecycle-version pinning and stale ExecutionResult protection.

Organization policy may govern how violations are handled but cannot disable the invariant.

### Engineering Harness

AgentsOrch adopts an Engineering Harness as deterministic infrastructure for proving lifecycle/runtime invariants.

The Harness is distinct from model benchmarks. It validates runtime behavior such as:

- state transitions/checksums;
- artifact validation/versioning/supersession;
- bounded correction;
- ContextNeed satisfaction and projection coverage;
- ExecutionContextEnvelope permission/context enforcement;
- gaps/blockers/pending actions;
- GateEvaluation/StageOutcome separation;
- lifecycle loops/limits;
- fan-out/join;
- human approval blocking/resumption;
- stale-result/optimistic concurrency handling;
- executor independence;
- event replay;
- provenance/causation;
- policy enforcement.

Harness scenarios should use fake executors whenever real model intelligence is unnecessary. Harness v1 does not require a custom DSL; existing test tooling such as pytest, fixtures, builders and semantic assertions is preferred.

Any new significant lifecycle semantic must include Engineering Harness scenarios proving its invariants before being considered supported.

## Consequences

Lifecycle progression no longer depends on executor success or free-form model judgement alone.

Gate behavior is explainable, reproducible and independently auditable.

Real organizational governance can express mandatory checks, alternative valid routes and quorum-based reviews through `all`, `any` and `at_least(N)` without introducing a generic workflow-expression engine.

Loops become explicit, bounded and causally traceable instead of prompt-level retries.

Human approval becomes a resumable blocked condition rather than failure/restart semantics.

The runtime can be validated deterministically using fake executors before expensive/model-dependent benchmarks are introduced.

## Non-goals

This ADR does not define final JSON schemas, weighted gate scoring, arbitrary boolean/expression syntax, a generic workflow scheduler, a custom test DSL, compensation/transaction semantics, distributed rollback, or additional join modes beyond the initial `all` contract.
