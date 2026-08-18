# Gates, Loops and Engineering Harness

## Definition

AgentsOrch separates gate configuration, gate evaluation, stage outcome, transition resolution and lifecycle testing.

```text
GateDefinition
      -> GateEvaluation
      -> StageOutcome
      -> TransitionResolver
      -> Transition
```

The Engineering Harness proves deterministically that these semantics preserve lifecycle, state, context, artifacts, causality and policy.

## GateDefinition

`GateDefinition` is a declarative, versioned definition of a governed condition that must be evaluated before work or a transition can be accepted.

Gate mechanisms may include:

- schema validation;
- artifact validation;
- context satisfaction;
- policy evaluation;
- tests;
- scripts;
- human approval;
- model-assisted evaluation;
- composite evaluation.

Mechanism names are generic runtime capabilities. Organization-specific gate identities remain configuration.

## GateEvaluation

`GateEvaluation` is the audit-ready runtime result of evaluating one `GateDefinition` against explicit governed inputs.

An evaluation must identify the versions/references it evaluated, such as:

- CanonicalDemandState version/checksum;
- StageInstance;
- Artifact refs and revisions;
- ValidationReport refs;
- ContextNeed/RequirementSatisfaction refs;
- ExecutionResult refs;
- Approval refs;
- test or CI evidence.

A GateEvaluation must preserve structured reasons, evaluator provenance, evaluator version/configuration where applicable, and a checksum over its canonical payload.

Re-evaluation creates a new GateEvaluation. Previous evaluations remain auditable.

## Normalized outcomes

GateEvaluation uses four normalized outcomes:

- `PASS` — the gate criteria are satisfied;
- `NEEDS_REVISION` — current work is correctable within the current responsibility/stage;
- `BLOCKED` — evaluation cannot complete successfully yet because a required action/input/approval/dependency is pending;
- `FAIL` — the gate cannot be treated as a normal local correction and lifecycle/policy must handle the failure/escalation.

A missing human approval is normally `BLOCKED`, not `FAIL`.

Slice 0 preserves `FAIL` as the GateEvaluation outcome. In the absence of a
configured failure policy, it places the StageInstance in operational
`blocked` as a safe fallback; it does not turn `FAIL` into `BLOCKED`, approve
the Artifact, create a StageOutcome or create a Transition.

## Local correction loop

`NEEDS_REVISION` may schedule a correction Execution inside the same StageInstance.

```text
Artifact v1
  -> Validation / GateEvaluation NEEDS_REVISION
  -> correction Execution
  -> Artifact v2
  -> validation / gate again
```

Correction attempts are bounded by Stage/Runtime policy. ArtifactContract and GateDefinition define validity/evaluation semantics but do not own retry limits.

Exceeding the configured correction bound never creates an unbounded model loop. The configured lifecycle/policy decides whether to fail, block, escalate, request human intervention or transition elsewhere.

## Human gates

Human approval is represented as a first-class `Approval` entity consumed by an approval Gate.

```text
Approval absent
  -> GateEvaluation BLOCKED
  -> PendingAction human_approval

ApprovalRecorded
  -> gate re-evaluation
  -> PASS when policy is satisfied
```

`Approval` is not embedded as an informal field inside GateEvaluation.

## Deterministic and model-assisted evaluation

Deterministic rules are preferred whenever a known rule can be evaluated mechanically.

Model-assisted gate evaluation is valid where qualitative judgement is actually required, but must not replace deterministic checks such as schema validity, explicit test results or known policy rules.

## Composite Gate

A Composite Gate combines child gates using a small deterministic aggregation model rather than an arbitrary boolean expression language.

Initial aggregation modes:

- `all`
- `any`
- `at_least(N)`

Composite gates may reference other composite gates, forming an acyclic composition graph.

Configuration validation must reject:

- missing child references;
- cycles;
- invalid aggregation parameters;
- impossible static thresholds when they can be detected before runtime.

### `all`

All applicable children must pass.

Aggregation:

- any `FAIL` -> `FAIL`;
- otherwise any `BLOCKED` -> `BLOCKED`;
- otherwise any `NEEDS_REVISION` -> `NEEDS_REVISION`;
- otherwise -> `PASS`.

Child details remain preserved even when the aggregate status is determined by a higher-severity condition.

### `any`

At least one applicable child must pass.

- any `PASS` -> `PASS`;
- if no child can still satisfy the condition -> `FAIL`;
- otherwise pending alternatives may produce `BLOCKED` or `NEEDS_REVISION` according to the remaining recoverable child states.

An `any` gate represents explicitly configured alternative valid routes. It must not be used to bypass a mandatory gate that belongs in a higher-level `all` composite.

### `at_least(N)`

At least N applicable child gates must pass.

The runtime tracks:

- current passes;
- failures;
- blocked evaluations;
- evaluations needing revision;
- maximum number of passes still attainable.

If the threshold has already been reached -> `PASS`.

If the threshold can no longer mathematically be reached -> `FAIL` with reason such as `composite_unsatisfiable`.

Otherwise the aggregate remains recoverable and resolves to `BLOCKED` or `NEEDS_REVISION` based on the outstanding child actions.

This supports quorum/independent-review scenarios without introducing weighted scoring or arbitrary expressions.

### Applicability

Named conditions/policies decide whether a child gate is applicable before aggregation.

A non-applicable gate is excluded from the aggregation calculation rather than being recorded as a fake `PASS`.

The four gate outcomes remain reserved for gates that were actually evaluated. Applicability is separate metadata/policy.

### Nested composition

Nested composition allows mandatory and quorum requirements to coexist without special-case concepts.

Example:

```text
ALL
├── security-approved
└── AT_LEAST(2)
    ├── architecture-review-a
    ├── architecture-review-b
    └── architecture-review-c
```

### Diagnostics

A Composite GateEvaluation must retain child evaluations and aggregation metadata such as mode, required threshold, counts and outstanding actions/reasons.

Aggregation must not erase information. A composite may be `BLOCKED` while also exposing a child that needs revision so the runtime/UX can explain both actions.

### Explicit non-goals for v1

Composite Gate v1 does not include:

- weighted scoring;
- arbitrary boolean/expression languages;
- embedded scripting;
- universal voting semantics beyond `at_least(N)`;
- mixing aggregation policy with evaluation scheduling strategy.

`parallel`, `sequential` or short-circuit execution are evaluation-strategy concerns and are not part of the aggregation enum.

Checks that do not influence progression should not be modeled as Gates merely to reuse composite logic; advisory diagnostics/evaluations remain separate concerns.

## StageOutcome

`StageOutcome` is the semantic result of a completed StageInstance used as input to transition resolution.

Examples may include:

- `completed`;
- `functional_gap`;
- `architecture_gap`;
- `context_gap`;
- `rejected`;
- `failed`;
- `cancelled`.

GateEvaluation and StageOutcome are different concepts.

A Technical Design stage may correctly produce a valid `functional_gap`; its GateEvaluation may be `PASS` while its StageOutcome is `functional_gap`.

## TransitionResolver

`TransitionResolver` is runtime responsibility, not necessarily a first-class persisted entity in v1.

It receives the configured LifecycleDefinition, current StageInstance, StageOutcome, relevant GateEvaluations and CanonicalDemandState and resolves an explicitly allowed Transition.

GateEvaluation does not choose the target stage.

## Lifecycle loops

Lifecycle loops are explicit configured transitions to prior work/stages and never rollback history.

```text
Technical Design
  -> functional_gap
  -> Functional Design
  -> FunctionalSpecification v2
  -> Technical Design new StageInstance
```

New StageInstances preserve causation references to the gap/transition/artifact/state that caused the revisit.

Lifecycle loops are bounded by explicit lifecycle/stage/transition policy such as maximum stage visits or maximum uses of a loop transition. Schema details may evolve, but unbounded loops are not allowed.

When a lifecycle loop limit is exceeded, policy may block, fail or require manual intervention; it never forces a false PASS.

## Fan-out and join

Fan-out creates multiple StageInstances from a StageDefinition/scope such as ImplementationUnits.

A join policy is a lifecycle mechanic. Initial join semantics remain `all`: downstream work is released only when all required child StageInstances satisfy the configured terminal outcome.

Join does not require a separate first-class `JoinEvaluation` entity in v1.

## Runtime safety invariants

Some rules are non-configurable runtime safety invariants, not organization Gates.

Examples:

- executors cannot mutate CanonicalDemandState directly;
- state optimistic concurrency/version checks cannot be disabled by a lifecycle gate;
- immutable Artifact revisions cannot be overwritten;
- lifecycle definition version cannot silently change for a running Demand;
- stale ExecutionResult application must be checked against the Envelope base state.

Organization configuration may govern how an invariant violation is handled, but cannot redefine the invariant as optional.

## Stale-result protection

Before canonicalizing an ExecutionResult, the runtime compares its ExecutionContextEnvelope base state with the current CanonicalDemandState.

A compatibility check may classify a result as:

- compatible;
- requiring revalidation;
- stale/inapplicable.

This is runtime safety behavior rather than an ordinary organization Gate.

## Engineering Harness

`Engineering Harness` is the deterministic scenario/assertion infrastructure used to prove that AgentsOrch preserves governed lifecycle invariants.

It is distinct from a model benchmark.

A model benchmark asks how well an executor/model performed a task. The Engineering Harness asks whether the runtime behaved correctly.

The Harness should validate properties including:

- state transitions and checksums;
- artifact versioning/supersession;
- validation and bounded correction;
- ContextNeed satisfaction and projection coverage;
- ExecutionContextEnvelope permissions/context access;
- structured gaps/blockers/pending actions;
- GateEvaluation and StageOutcome separation;
- lifecycle loops and loop limits;
- fan-out/join behavior;
- human approval blocking/resumption;
- stale-result/optimistic-concurrency behavior;
- executor independence;
- event replay;
- provenance and causation;
- policy enforcement.

## Fake executors

Harness scenarios should use fake/stub executors whenever real model intelligence is not needed for the invariant under test.

This keeps lifecycle tests fast, deterministic, free and repeatable.

Real model/executor benchmarks remain separate gates of product validation.

## Scenario examples

### Functional gap loop

Given Technical Design with an approved FunctionalSpecification, when a valid Technical Lead result reports `functional_gap`, then the Gap is persisted, prior artifacts remain auditable, the StageInstance completes with StageOutcome `functional_gap`, the configured transition returns to Functional Design, causation is preserved and CanonicalDemandState advances.

### Artifact correction

Given an ArtifactContract requiring acceptance criteria, when an artifact omits them, then ValidationReport is invalid, GateEvaluation is `NEEDS_REVISION`, no lifecycle transition occurs and correction count advances. A corrected immutable artifact revision supersedes the prior proposal.

### Context projection loss

Given a required ContextNeed satisfied after resolution, when projection removes the critical evidence needed to preserve satisfaction, then projection satisfaction fails and no runnable ExecutionContextEnvelope is produced.

### Human approval

Given an approval gate with no Approval, GateEvaluation is `BLOCKED` and a PendingAction is created. When Approval is recorded, the gate is re-evaluated and may pass without restarting the Demand.

### Parallel state application

Given two Executions based on State v20, when one result advances state to v21, applying the other result must not silently overwrite v21; compatibility/revalidation/stale rules apply.

### Fan-out/join

Given three ImplementationUnits, Technical Design/Implementation fan-out creates three scoped StageInstances. With join `all`, QA is not released while any required instance remains blocked. Completing the final instance satisfies the join and permits downstream stage creation.

## Harness implementation guidance

Harness v1 does not require a new DSL.

Prefer existing test tooling such as pytest, fixtures, builders, fake executors and semantic assertions. Declarative YAML/JSON scenario syntax may be introduced later only if repeated use proves that it improves clarity.

Harness assertions should test domain/architecture semantics rather than internal implementation layout so that safe refactors do not invalidate the specification unnecessarily.

## Evolution rule

Any new significant lifecycle semantic — for example a new join mode, new aggregation mode or new transition mechanic — must be accompanied by Engineering Harness scenarios that prove its invariants before it is considered supported.

## Invariants

1. GateDefinition is configuration; GateEvaluation is runtime result.
2. GateEvaluation evaluates explicit versioned/referenced inputs.
3. Gate outcomes are `PASS`, `FAIL`, `NEEDS_REVISION`, `BLOCKED`.
4. `NEEDS_REVISION` represents bounded local correction, not an automatic lifecycle transition.
5. Missing human approval is normally `BLOCKED`.
6. Approval and GateEvaluation are distinct entities.
7. Deterministic evaluation is preferred where the rule is known.
8. Composite Gate v1 supports `all`, `any` and `at_least(N)`.
9. Composite gates may nest but must form an acyclic composition graph.
10. Non-applicable children are excluded, not recorded as fake PASS outcomes.
11. Composite aggregation retains all child diagnostics and outstanding actions.
12. `at_least(N)` detects when the threshold is mathematically unreachable.
13. Weighted aggregation and arbitrary expression DSLs are outside v1.
14. Aggregation semantics and evaluation scheduling strategy are separate concerns.
15. GateEvaluation does not select the next Stage.
16. GateEvaluation and StageOutcome are distinct.
17. StageOutcome provides semantic input to TransitionResolver.
18. TransitionResolver applies explicit LifecycleDefinition rules.
19. Lifecycle loops preserve history and causation and are bounded.
20. Fan-out/join behavior is deterministic and Harness-testable.
21. Runtime safety invariants are not configurable organization Gates.
22. Engineering Harness is distinct from model benchmark/evaluation.
23. Harness uses fake executors where real intelligence is unnecessary.
24. Harness covers state, artifacts, context, gates, loops, transitions, concurrency, replay, provenance and policies.
25. New significant lifecycle semantics require Harness scenarios.
26. Harness v1 does not require a new testing DSL.
27. Gate re-evaluation creates new auditable results rather than overwriting history.
28. Applied Transitions preserve causation and relevant authorizing GateEvaluation references.

## Short definition

Gates determine whether governed results are fit to contribute to progression; StageOutcome expresses the semantic meaning of completed work; LifecycleDefinition determines the consequence; and Engineering Harness proves deterministically that these rules preserve state, context, causality and governance.
