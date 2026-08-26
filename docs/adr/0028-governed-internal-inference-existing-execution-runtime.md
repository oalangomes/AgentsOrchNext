# ADR 0028 — Governed Internal Inference via the Existing Execution Runtime

## Status

Accepted.

The decision is approved for implementation through issue #3. It does not claim
that internal inference is already implemented or that every existing executor
adapter is already compatible with this contract.

## Context

Context Resolution V2 introduces an optional LLM-assisted Query Planning
strategy. Its first use is to turn governed, provider-independent
`ContextNeed` inputs and allowed evidence into a structured query-plan proposal
when deterministic planning alone is insufficient.

That model call is not a lifecycle Stage and must not be represented as a fake
`PlanStep`. It is nevertheless a concrete call to an Executor and therefore
needs the same governed execution identity, selection, permission, invocation,
receipt, audit, retry and replay boundaries as other Executions.

The repository already has four relevant architectural foundations:

- ADR 0004 established interchangeable coder/executor adapters with normalized
  invocation, explicit unsupported-option handling, doctor behavior, bounded
  timeout/cancellation and result normalization;
- ADR 0016 established `ExecutionContextEnvelope` as the immutable
  pre-execution contract for lifecycle-native work and `ExecutionResult` as the
  normalized post-execution result that still requires validation and policy
  before affecting canonical state;
- ADR 0024 established `Demand` as the persistent lifecycle aggregate, with
  `Run` as a governed attempt/session and `Execution` as one concrete call to
  an Executor or CapabilityBinding under the same Demand/Lifecycle audit model;
- ADR 0026 established the canonical lifecycle execution boundary, preserved
  `CapabilityBinding != Executor != Adapter`, and required configuration
  isolation, fail-closed permission projection, safe prompt transport and
  normalized results for governed executor integrations.

Creating a separate inference runtime beside those foundations would duplicate
selection, process control, receipts, retries, persistence and replay behavior.
Reusing lifecycle semantics, on the other hand, would falsely turn a bounded
internal model call into governed lifecycle progress.

This ADR resolves that tension by making internal inference a governed consumer
of the existing Execution runtime while preserving a distinct request/result
contract and caller-owned semantics.

The motivating evidence is issue #3 and the red Benchmark 006/P8 result from
issue #77. That evidence explains why LLM-assisted Query Planning is useful; it
does not authorize benchmark-specific prompts, aliases, routing or acceptance
rules.

## Decision

AgentsOrch adopts governed Internal Inference as a cross-cutting runtime use of
the existing Execution runtime.

The central distinction is:

```text
InferenceRequest != PlanStep
```

Both may originate an `Execution` through the same governed Execution runtime,
but they do not carry the same semantics:

- `PlanStep` is a transitional execution-planning structure associated with the
  bootstrap/lifecycle-compatible path;
- `InferenceRequest` is an immutable, bounded request for internal structured
  inference on behalf of a runtime caller;
- lifecycle-native execution remains governed by
  `ExecutionContextEnvelope -> ExecutionResult` under ADR 0016 and ADR 0026;
- Internal Inference does not replace `ExecutionContextEnvelope` and must not be
  used as the semantic source for lifecycle execution.

The shared runtime owns execution mechanics and audit. The caller owns the
meaning and acceptance of the structured proposal.

For the first consumer:

```text
LLM-assisted Query Planner
  -> InferenceRequest
  -> governed Execution
  -> validated proposal
  -> caller-owned ContextQueryPlan
```

The Executor or Adapter does not decide ContextNeed semantics, query grounding,
provider syntax, authority, RequirementSatisfaction or lifecycle consequences.

Internal Inference has no:

- separate aggregate;
- separate scheduler;
- separate lifecycle;
- Stage;
- GateEvaluation;
- StageOutcome;
- Transition;
- Artifact approval;
- direct CanonicalDemandState mutation;
- parallel event stream.

It may retain existing Demand, Run, Stage, ContextNeed, caller, causation and
correlation references when applicable. Those references provide provenance and
audit only; they do not grant lifecycle progression authority.

Retry and fallback remain bounded and policy/caller-owned. They use the same
Execution runtime and do not create an inference scheduler, lifecycle or
aggregate.

## Canonical execution boundary

The normative Internal Inference path is:

```text
InferenceRequest
      ↓
governed configured binding / selection policy
      ↓
existing Execution runtime
      ↓
Execution / Receipt
      ↓
approved Executor
      ↓
inference-compatible Adapter
      ↓
invocation
      ↓
normalized InferenceResult
      ↓
parse + schema validation + policy validation
      ↓
provenance validation
      ↓
accepted proposal
      ↓
caller-owned semantic result
```

The corresponding transitional lifecycle-compatible path remains:

```text
PlanStep
      ↓
existing Execution runtime
      ↓
Execution / Receipt
```

The canonical lifecycle-native path remains unchanged:

```text
ExecutionContextEnvelope
      ↓
existing Execution runtime
      ↓
Execution / Receipt
      ↓
ExecutionResult
      ↓
Artifact/Gap/Evidence proposals
      ↓
validation / gates / lifecycle policy
```

Sharing the Execution runtime means sharing governed selection, identity,
invocation mechanics, permission enforcement, timeout/cancellation, Receipt,
audit and replay-safe persistence. It does not mean sharing lifecycle contracts,
completion semantics, artifact approval or transition behavior.

The following distinction remains normative:

```text
CapabilityBinding != Executor != Adapter
```

Internal Inference uses an existing governed binding/configuration/policy path,
or the smallest compatible evolution of that path needed to select an
explicitly configured inference-capable implementation. This ADR does not
introduce a universal `Executor Registry` or a new executor taxonomy.

An explicitly configured executor and model/model profile are sufficient for
the first version. Selection must still validate binding eligibility, policy and
adapter compatibility before any model call.

## Internal inference request/result contracts

### InferenceRequest

`InferenceRequest` is provider/vendor-neutral and immutable once its Execution
starts. Its semantic content may include:

```text
request identity and purpose
caller identity
causation/correlation references
governed input references or bounded input content
required output schema identity/version
maximum output size
configured binding/executor/model selection inputs
declared permission requirements and restrictions
timeout and bounded attempt policy
safe audit metadata
```

It does not carry lifecycle transition, StageOutcome, Artifact approval,
RequirementSatisfaction, caller semantic-decision authority or authority to set
the effective permission profile. Effective permissions are resolved by the
runtime's governed policy/binding path before invocation.

Prompts are a transport projection of the request, not an additional source of
policy or authority. Sensitive prompt content is not persisted merely to make
an invocation reproducible; request and input digests/references are preferred.

### InferenceResult

`InferenceResult` is the normalized result of an Internal Inference Execution.
It is distinct from:

- raw stdout/stderr;
- an adapter event stream;
- a transitional `final_message`;
- `ExecutionResult` lifecycle semantics;
- the caller-owned accepted semantic result.

A conceptual result may retain:

```text
request/execution correlation
terminal status
bounded structured payload or safe payload reference
declared schema identity/version
safe executor/model metadata
bounded diagnostics
usage metadata when reliable
normalization/provenance metadata
result digest
```

Raw adapter success does not imply an accepted proposal. A normalized
`InferenceResult` becomes usable only after the validation boundary defined by
this ADR.

For Query Planning, the accepted proposal is still not the canonical
`ContextQueryPlan` until the Query Planning strategy applies caller-owned policy
and constructs the plan with correct signal provenance and grounding semantics.

## Adapter compatibility

Existing adapter mechanics may be reused only when the adapter explicitly
declares and satisfies a capability/profile compatible with restricted Internal
Inference.

An inference-compatible Adapter must support, for the selected profile:

- governed non-interactive invocation;
- safe prompt/input transport;
- configuration-source isolation applicable to that Executor;
- fail-closed effective permission projection;
- bounded timeout and cancellation;
- bounded structured-result normalization;
- safe receipt/audit metadata;
- no implicit session continuation;
- explicit model pass-through only when configured and supported.

An incompatible Adapter must either:

1. fail closed before model execution; or
2. allow an explicitly configured deterministic fallback to be selected by the
   caller/policy without calling the incompatible model.

Calling an incompatible model and falling back only after the call is not a
valid compatibility strategy.

Internal consumers such as Query Planning must not invoke subprocesses, CLIs or
vendor SDKs directly. They submit `InferenceRequest` to the governed execution
boundary.

The implementation must not:

- create a synthetic `PlanStep` for Internal Inference;
- create `CodexInferenceAdapter`, `GeminiInferenceAdapter`,
  `OpenCodeInferenceAdapter` or equivalent vendor-parallel adapters when shared
  adapter mechanics can satisfy the contract;
- turn transitional `CoderInvocation` into a universal canonical execution
  contract;
- assume every lifecycle-capable Adapter is inference-compatible.

If an existing Adapter is too tightly coupled to `PlanStep`, implementation may
extract the smallest generic invocation/process/result-normalization mechanics
below `PlanStep` and `InferenceRequest`. That extraction must not move lifecycle
semantics into the shared layer.

## Permission model

Internal Inference uses a dedicated default-deny effective permission profile.

```text
workspace write       deny
shell                 deny
direct web/tool access deny
external directories  deny
plugins               deny
MCP                   deny
persistent sessions   deny
subagents             deny
workspace read        deny unless explicitly required
```

Workspace read may be granted only when the governed inference purpose requires
it, the scope is explicit and the selected Adapter can enforce that scope. The
preferred Query Planning path supplies bounded governed inputs in the
`InferenceRequest` instead of allowing workspace rediscovery.

`InferenceRequest` may declare permission requirements and restrictions needed
to express the caller's intended safe operating bounds. It does not own or set
the effective permission profile.

The effective Internal Inference permission profile is produced by governed
policy/binding resolution in the Execution runtime before invocation. Missing,
unknown or untranslatable permission semantics fail closed. Prompt instructions
are not sufficient enforcement.

The resolved effective profile, together with enough policy/binding provenance
to audit the decision, is recorded through the Execution/Receipt audit
mechanics before the Adapter invocation can affect downstream behavior.

Model-provider transport is distinct from direct model/tool network authority:

```text
model-provider transport
!= direct web/search/tool capability
!= arbitrary network capability
!= governed external ContextProvider access
```

A remote model may therefore be used while direct web/search tools, MCP and
arbitrary network access remain denied.

Repository/user executor configuration, agents, skills, plugins, MCP servers,
commands and sessions must not silently widen the effective inference profile.
Executor-specific isolation requirements, including those established by ADR
0026, remain applicable.

## Validation and provenance

The normalization and acceptance path is:

```text
raw adapter result
      ↓
bounded normalization
      ↓
InferenceResult
      ↓
output-size check
      ↓
schema identity/version parsing
      ↓
structured parse validation
      ↓
schema validation
      ↓
caller policy validation
      ↓
provenance/correlation validation
      ↓
accepted proposal or typed rejection
```

An accepted proposal must satisfy all of the following:

- output size is within the configured bound;
- schema identity and version are present and supported;
- structured parsing succeeds without extracting unbounded surrounding text;
- schema validation succeeds;
- caller-owned policy validation succeeds;
- request, Execution and result provenance/correlation are consistent.

Malformed, oversized, unsupported-version, schema-invalid, policy-invalid or
provenance-invalid output produces a typed rejection and no downstream semantic
result.

Structured output remains a proposal. It does not become canonical truth merely
because it is valid JSON, matches a schema or came from an approved Executor.

The caller owns the final semantic transformation. For issue #3, Query Planning
owns conversion to a provider-independent `ContextQueryPlan`; Context Resolver
continues to own evidence evaluation and RequirementSatisfaction; providers
continue to own backend query compilation only.

## Persistence and replay

Before any accepted proposal influences downstream retrieval, satisfaction,
projection or another governed decision, the existing execution/audit
persistence boundary records facts equivalent to:

- request digest;
- effective config/binding digest;
- safe executor/model identity;
- Execution reference;
- Receipt reference;
- normalized result digest;
- parse/schema/policy/provenance validation outcome;
- accepted proposal or accepted-proposal reference;
- attempt, failure, skip and deterministic-fallback facts when applicable;
- causation/correlation references required to explain the caller-owned result.

Persistence occurs before downstream consumption. The implementation must not
allow a proposal to affect provider calls or governed evaluation and only then
attempt to record the inference facts.

Secrets, credentials, authentication material, unnecessary raw prompts,
unnecessary raw provider payloads and private chain-of-thought are not persisted.
Internal reasoning is not required for replay or audit.

Replay consumes only the persisted accepted proposal/result and audit facts. It
must not:

- resolve a binding;
- select an Executor or model;
- call an Adapter;
- execute a CLI or vendor SDK;
- call a model;
- execute deterministic fallback;
- create a new attempt or Receipt;
- produce provider, network, tool, workspace or lifecycle side effects.

When the original execution skipped, failed or used deterministic fallback,
replay reconstructs that persisted fact and accepted result, if any. It does not
re-evaluate whether a different model, Adapter or fallback is now available.

No parallel inference event stream is introduced. Domain-relevant facts may use
the existing Demand event stream when the owning runtime contract requires it;
detailed invocation/Receipt/audit records remain in existing execution/audit
storage.

## Relationship with ADR 0004

ADR 0004 remains accepted and is not superseded by this ADR.

This ADR reuses the still-valid adapter principles established by ADR 0004:

- executor-specific translation behind a common boundary;
- explicit unsupported-option behavior;
- executable discovery and doctor diagnostics;
- bounded timeout/cancellation;
- normalized results;
- shared adapter contract tests.

ADR 0004 does not itself define Internal Inference ownership, restricted
permissions, structured acceptance, persistence or replay. This ADR supplies
those missing semantics without changing ADR 0004's adapter responsibility.

ADR 0026 already supersedes ADR 0004 only for the canonical lifecycle execution
boundary. This ADR does not reopen or weaken that relationship.

## Relationship with ADR 0016

ADR 0016 remains accepted and is not superseded by this ADR.

This ADR partially refines ADR 0016 only for non-lifecycle Internal Inference
pre/post-execution contracts:

```text
Lifecycle-native:
ExecutionContextEnvelope
  -> Execution
  -> ExecutionResult

Internal inference:
InferenceRequest
  -> Execution
  -> InferenceResult
```

Both paths reuse the same Execution identity, runtime and Receipt mechanics.
The refinement is contract ownership, not a second runtime and not a lifecycle
shortcut.

`InferenceRequest` never replaces `ExecutionContextEnvelope` for
lifecycle-native work. `InferenceResult` never replaces `ExecutionResult` for
lifecycle-native work. Lifecycle-native result application, artifact proposals,
gap handling, validation, gates and transitions continue to require the
ADR 0016/ADR 0026 boundary.

## Relationship with ADR 0024

ADR 0024 remains accepted and is not superseded by this ADR.

This ADR partially refines ADR 0024 only by clarifying that a non-lifecycle
Internal Inference call may be represented as an `Execution` under the existing
Demand/Run/Execution audit model when it occurs on behalf of governed runtime
work.

Internal Inference does not create a new aggregate, event stream, scheduler,
lifecycle, Stage or state mutation path. Any Demand, LifecycleInstance, Run,
StageInstance, causation or correlation references attached to an
`InferenceRequest` are audit/provenance references only. They do not grant the
inference call authority to advance lifecycle state or mutate
`CanonicalDemandState`.

## Relationship with ADR 0026

ADR 0026 remains accepted and is not superseded by this ADR.

ADR 0026 owns the governed executor integration and canonical lifecycle
execution boundary, including:

- `ExecutionContextEnvelope -> ExecutionResult` for lifecycle-native work;
- `CapabilityBinding != Executor != Adapter`;
- provider/model neutrality;
- configuration-source isolation;
- fail-closed permission projection;
- safe non-argv prompt transport where required;
- separation of model-provider transport from direct web/tool access;
- stateless execution by default;
- normalized results and safe receipts;
- replay without executor/provider side effects.

This ADR applies those compatible executor-safety principles to a different
request contract, `InferenceRequest`, while using the same Execution runtime.
It does not convert Internal Inference into lifecycle execution, does not route
an `InferenceRequest` through a synthetic `ExecutionContextEnvelope`, and does
not allow lifecycle execution to bypass its Envelope through the inference
path.

OpenCode or any other Executor is usable for Internal Inference only after its
Adapter is explicitly certified for the restricted inference profile. Being
installed, lifecycle-capable or interactive is not sufficient.

## Alternatives considered

### Create a dedicated Internal Inference runtime

Rejected. It would duplicate selection, execution identity, timeout,
cancellation, retry, Receipt, persistence and replay mechanics and would create
a second runtime with divergent governance.

### Represent inference as a synthetic PlanStep

Rejected. `PlanStep` carries transitional planning/lifecycle-compatible
semantics that do not belong to a bounded internal inference request. The fake
step would also risk inheriting workspace permissions, gates and handoff
behavior.

### Use ExecutionContextEnvelope for every inference request

Rejected. The Envelope remains the immutable contract for lifecycle-native
Execution and carries Stage/work/output semantics that are not intrinsic to
Internal Inference. The shared boundary is Execution runtime mechanics, not a
fabricated lifecycle Envelope.

### Let internal callers invoke model CLIs or SDKs directly

Rejected. Direct invocation bypasses governed selection, permission projection,
adapter compatibility, Receipt, persistence, cancellation and replay safety.

### Create vendor-specific inference adapters

Rejected when the existing executor Adapter can expose a compatible inference
profile through shared invocation mechanics. Vendor duplication would cause
command construction, isolation, permission and result normalization to drift.

### Treat inference output as the caller's final semantic result

Rejected. Valid structured output remains a proposal. Caller-owned policy and
semantic validation must construct the final result.

### Disable LLM-assisted internal inference entirely

Rejected as a general rule. Deterministic strategies remain available and are
preferred when sufficient, but a bounded optional inference boundary is useful
for semantic grounding and future cross-cutting cases.

## Consequences

Positive consequences:

- Internal Inference gains governed identity, selection, permissions, receipts,
  bounded attempts, audit and replay without a second runtime;
- lifecycle and internal-inference semantics remain distinct;
- executor/model choice remains replaceable and explicitly configured;
- adapter command construction, isolation and normalization can be reused;
- invalid model output cannot silently become caller semantics;
- replay remains deterministic and effect-free;
- future internal consumers can reuse the same cross-cutting contract.

Costs and constraints:

- adapters require an explicit inference-compatibility profile rather than being
  assumed compatible;
- current PlanStep-coupled adapter code may require a small mechanical
  extraction below the semantic request types;
- request/result/validation/audit contracts and persistence ordering add
  implementation work;
- restrictive permissions may make some executors unavailable for Internal
  Inference until their isolation and enforcement are proven;
- callers must own schema and semantic validation instead of delegating meaning
  to the Adapter.

Implementation derived from this ADR must prove at least:

1. `InferenceRequest` and `PlanStep` remain distinct inputs while both can use
   the existing Execution/Receipt mechanics;
2. Internal Inference creates no aggregate, scheduler, lifecycle, Stage,
   GateEvaluation, StageOutcome, Transition, Artifact approval, direct state
   mutation or parallel event stream;
3. no internal consumer directly invokes a CLI/subprocess/vendor SDK;
4. no synthetic `PlanStep` is created;
5. incompatible adapters fail closed or trigger configured deterministic
   fallback without a model call;
6. the restricted default-deny permission profile is enforced, including no
   implicit workspace read;
7. equivalent compatible adapters preserve caller-owned structured semantics;
8. oversized, malformed, unsupported-version, schema-invalid, policy-invalid
   and provenance-invalid results produce no accepted proposal or downstream
   provider call;
9. accepted inference and validation facts are persisted before downstream
   consumption;
10. retry/fallback stops at configured bounds;
11. replay performs zero binding, executor/model, Adapter, CLI, model or fallback
    work and reconstructs the same accepted result;
12. lifecycle-native execution continues to require its
    `ExecutionContextEnvelope` and does not regress;
13. fixtures remain generic and contain no Benchmark 006/NeuroTrack-specific
    routing, aliases or acceptance rules.

## Non-goals

This ADR does not:

- implement issue #3 or its Query Planning strategies;
- define final Python/JSON class names or schemas;
- introduce an Internal Inference aggregate, scheduler, lifecycle or event
  stream;
- define a universal Executor Registry or new executor taxonomy;
- select a default Executor, model or vendor;
- make any existing Adapter inference-compatible by declaration alone;
- enable workspace, shell, web, plugins, MCP, sessions or subagents;
- authorize private chain-of-thought persistence;
- define ContextNeed derivation, RequirementSatisfaction or lifecycle routing;
- change provider query-compilation ownership;
- supersede ADR 0016 or ADR 0024 beyond the explicit non-lifecycle Internal
  Inference pre/post-execution refinement defined here;
- define automatic model discovery;
- define cheapest-model routing;
- define quota-aware or economic routing;
- define a model marketplace/catalog;
- tune Benchmark 006 or introduce benchmark-specific prompts, aliases or rules;
- supersede ADR 0004 or ADR 0026.

## Future evolution

Future internal consumers may reuse this boundary for other bounded structured
inference tasks, provided each caller owns its schema, policy, provenance and
semantic acceptance and does not acquire lifecycle or canonical-state authority.

Potential future work includes:

- versioned public schemas for `InferenceRequest`, `InferenceResult` and
  inference receipts;
- capability-based selection among explicitly allowed inference bindings;
- cost/quota-aware routing through a separate governed decision;
- certified direct model API executors behind the same Adapter boundary;
- additional isolation profiles for explicitly governed read-only workspace
  inspection;
- richer usage/cost telemetry when executor contracts expose reliable data;
- governed session reuse only through a separate architectural decision.

Any future routing, marketplace, persistent-session or expanded-permission
capability must preserve the default-deny, caller-owned semantics and replay
invariants established here.
