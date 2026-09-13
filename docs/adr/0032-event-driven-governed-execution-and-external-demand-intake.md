# ADR 0033 — Event-driven governed execution and external demand intake

## Status

Proposed

## Context

AgentsOrch already treats `Demand` as a durable lifecycle aggregate and `Execution` as a concrete, bounded attempt to perform work. The current governed lifecycle runtime, however, still advances synchronously through preparation, executor invocation, result consumption, validation, gates, and transition in one process path.

That synchronous path is useful for local execution and current harnesses, but it couples lifecycle progress to the lifetime of an executor invocation. It also makes several desired capabilities harder to model correctly:

- external CI or validation results that arrive later;
- execution on remote or self-hosted workers;
- repository-neutral GitHub Actions integration;
- specialized follow-up work, such as CI repair, without keeping the original developer execution alive;
- process restart between execution preparation and completion;
- optional executor-session resumption without making session continuity a correctness requirement;
- demands spanning one or more target repositories.

The platform therefore needs a durable boundary between deciding that work must happen and receiving the evidence that the work happened.

This decision extends, and does not replace, the existing canonical lifecycle, governed execution, validation, persistence, artifact, and Demand-state decisions.

## Decision

AgentsOrch will support an **event-driven governed execution model** in which a durable `Demand` can progress across multiple executions separated in time, process, worker, provider, repository, or executor session.

The lifecycle authority remains inside AgentsOrch. External systems may execute work or report facts, but they do not directly transition lifecycle state.

The canonical flow is:

```text
Demand
  ↓
Lifecycle policy
  ↓
prepare governed Execution
  ↓
persist execution intent / envelope
  ↓
dispatch
  ↓
external or local worker
  ↓
completion / external evidence
  ↓
reconcile
  ↓
validation / gate / policy
  ↓
next governed state
```

The existing synchronous path remains supported as a compatibility and convenience composition of the same boundaries:

```text
prepare
→ execute immediately
→ complete/reconcile
```

It must not remain the only execution model.

## Architectural invariants

### 1. Demand remains the durable lifecycle aggregate

`Demand` remains the authoritative lifecycle aggregate. A process, worker, executor, workflow run, or model session is not the lifecycle owner.

Conceptually:

```text
Demand
 ├─ StageInstance
 ├─ Execution
 ├─ Artifact / ArtifactCandidate
 ├─ Validation evidence
 ├─ GateEvaluation
 ├─ Decision
 └─ Transition / outcome
```

No new `AgentSession`, `WorkflowRun`, `GitHubRun`, or worker aggregate becomes a parallel source of lifecycle truth.

### 2. Execution is bounded and independently reconcilable

An `Execution` represents one concrete attempt to perform governed work.

Execution preparation and execution completion are separate operations. The platform must be able to persist enough information after preparation to terminate the current process and later reconcile a completion safely.

A prepared execution must identify, directly or by stable references:

- `demand_id`;
- lifecycle/stage identity;
- `execution_id`;
- immutable governed execution context/envelope identity and checksum;
- selected capability/binding/executor metadata required for dispatch;
- exact source and workspace/repository target information when mutable work is involved;
- relevant revision/base/currentness data;
- dispatch/reconciliation state needed for recovery.

Preparation performs no executor side effect by itself.

Completion is accepted only when it can be correlated with the prepared execution and when currentness, identity, revision, policy, and checksum constraints still hold.

### 3. Executor session continuity is optional

An executor session is operational metadata owned by the executor adapter, not lifecycle authority.

AgentsOrch may persist an opaque session reference such as:

```text
ExecutorSessionRef
- executor_ref
- adapter_ref
- session_ref
- resume_supported
```

The platform must not depend on transcripts, prompt history, private model reasoning, or provider-specific session state for correctness.

If an adapter supports resume, policy may prefer resuming the prior session. If resume is unavailable, expired, unsupported, or rejected, AgentsOrch must remain correct by creating a new governed execution from canonical state and a governed `ContextView`.

Therefore:

```text
session continuity = optimization
Demand continuity = correctness
```

### 4. External events are normalized and provider-neutral

External systems enter AgentsOrch through an adapter boundary that normalizes source-specific events into a provider-neutral contract.

A conceptual `ExternalEvent` contains at least:

```text
ExternalEvent
- source
- external_event_id
- event_type
- subject_ref
- occurred_at
- payload_ref or bounded payload
- payload_checksum
- provenance / trust metadata
```

Examples of source adapters include GitHub, Azure DevOps, generic webhooks, schedulers, and future event providers.

Provider-specific payloads must not leak into lifecycle policy as the canonical domain contract.

### 5. External events are facts, not authority

An external event cannot directly create a lifecycle transition, mark a stage complete, approve an artifact, or start an arbitrary agent merely because the provider says so.

The correct semantic path is:

```text
external event
→ validated/correlated fact or evidence
→ canonical Demand state
→ lifecycle/policy evaluation
→ governed next action
```

For example, a CI failure does not directly launch a CI-fixing executor. It becomes validation evidence. Existing governance can then produce `NEEDS_REVISION`, after which execution policy may select a correction capability such as `ci-repair`.

### 6. External validation is a first-class asynchronous execution mode

Lifecycle validation requirements may be satisfied by work performed outside the current AgentsOrch process.

A conceptual asynchronous validation flow is:

```text
ConfiguredValidationRequirement
  ↓
ExternalValidationRequest
  ↓
provider executes validation
  ↓
ExternalEvent / completion evidence
  ↓
ConfiguredValidationResult
  ↓
GateEvaluation
```

GitHub CI is a reference integration for this pattern, not a special lifecycle primitive.

A CI provider result is evidence. The existing validation and gate semantics remain responsible for deciding whether implementation is acceptable, requires revision, is blocked, or needs escalation.

### 7. Cross-repository execution is part of the architecture

The execution model must not assume:

```text
runtime repository == target repository
```

A `Demand` may target one repository or multiple repositories. Mutable work must always be associated with an explicit repository/source target, exact revision/base, workspace, read scope, write scope, and isolation/currentness rules already established by the governed implementation model.

Conceptually:

```text
Demand
 ├─ RepositoryTarget A
 │   └─ ImplementationUnit A1
 └─ RepositoryTarget B
     └─ ImplementationUnit B1
```

A reusable integration hosted by AgentsOrch may therefore receive demand from another authorized repository and dispatch governed work against that repository without installing an independent AgentsOrch runtime inside every target repository.

The AgentsOrch repository itself is a valid dogfood target, but it must not become an implicit architectural default.

### 8. Dispatch is an adapter boundary

Lifecycle policy decides that governed work is required. A dispatch adapter decides how a prepared execution reaches a worker.

Conceptually:

```text
PreparedExecution
      ↓
DispatchAdapter
      ├─ local process
      ├─ GitHub Actions
      ├─ self-hosted worker
      └─ future remote execution provider
```

The core lifecycle must not depend on GitHub Actions syntax, runner labels, RunnerOps commands, or provider-specific queue semantics.

A capacity manager may observe or satisfy infrastructure demand, but capacity management does not become lifecycle authority.

### 9. Reconciliation is idempotent and fail-closed

External delivery is at-least-once in practice. AgentsOrch therefore requires explicit idempotency and conflict rules.

At minimum:

```text
same (source, external_event_id)
→ at most one semantic application
```

```text
same execution_id + same completion checksum
→ idempotent replay / no-op
```

```text
same execution_id + different completion checksum
→ conflict / fail closed
```

A completion or CI result tied to an obsolete source revision, PR head, stage instance, execution, or superseded work item must not mutate current work blindly. It may be recorded as stale evidence when useful, but it cannot govern the current revision without explicit revalidation.

### 10. Replay never re-emits side effects

Demand replay reconstructs canonical state only.

Replay must never:

- invoke an executor;
- resume an executor session;
- dispatch a GitHub Actions job;
- start a self-hosted runner;
- call a webhook;
- rerun CI;
- mutate a target repository;
- duplicate an external command.

Side effects require a live command/dispatch path and idempotent operational coordination outside pure replay.

### 11. External inputs are untrusted until validated

Issue text, pull-request metadata, CI logs, job outputs, webhook bodies, comments, labels, and provider payloads are untrusted external inputs.

Adapters and policy must preserve provenance, apply trust/authorization rules, bound or reference large payloads, avoid persisting secrets, and reject ambiguous correlation.

Mutable execution against untrusted fork code or an unauthorized actor must fail closed unless an explicit policy permits it.

## Reference integration: GitHub

GitHub is the first reference provider for cross-repository demand intake and asynchronous validation, but it is not part of the canonical lifecycle model.

A reusable GitHub workflow may provide a thin transport boundary similar to:

```text
repository issue / PR / workflow event
  ↓
reusable AgentsOrch workflow
  ↓
normalized demand/event intake
  ↓
AgentsOrch lifecycle
```

The caller repository should only need to communicate target identity, revision, source event, demand intent, and other governed input required by policy. It must not need to understand AgentsOrch executor internals.

The integration must support an authorized repository different from the AgentsOrch source repository.

## Reference scenario: asynchronous CI repair

A representative end-to-end scenario is:

```text
Demand exists
  ↓
Developer Execution
  ↓
implementation / PR
  ↓
developer execution ends or checkpoints
  ↓
GitHub CI runs independently
  ↓
CI FAIL event
  ↓
AgentsOrch records governed validation evidence
  ↓
GateEvaluation = NEEDS_REVISION
  ↓
policy chooses correction capability
  ↓
new Execution (for example role/capability = ci-repair)
  ↓
patch + push
  ↓
CI runs again
  ↓
CI PASS evidence
  ↓
validation/gate succeeds
  ↓
lifecycle continues
```

The original developer execution does not need to remain alive while CI runs.

If the failure is classified as architectural, semantic, or otherwise outside the correction capability's allowed scope, policy may escalate to a developer-capable execution. Where supported, session affinity may prefer the original executor session, but a fresh execution remains correct.

## Compatibility

The existing synchronous lifecycle API remains valid initially.

The target refactoring is conceptually:

```text
advance(...):
    prepared = prepare_execution(...)
    result = execute_now(prepared)
    return complete_execution(prepared, result)
```

Exact API names are implementation details and are not fixed by this ADR.

Existing harnesses should continue to observe equivalent lifecycle semantics while asynchronous dispatch is introduced incrementally.

## Consequences

### Positive

- AgentsOrch can progress a Demand without keeping an LLM process or agent session alive.
- CI, remote workers, self-hosted runners, and future providers become integrations rather than core assumptions.
- Specialized correction executions can replace idle/waiting developer agents.
- Cross-repository demand intake becomes an explicit platform capability.
- Executor-session resume can be added where useful without contaminating lifecycle correctness.
- Process restarts can occur between preparation and completion when durable dispatch/recovery is implemented.
- Existing validation, correction, gate, artifact, and Demand semantics remain authoritative.

### Costs and risks

- Durable dispatch state and recovery become necessary.
- Completion and external-event correlation require stricter identity/currentness checks.
- Duplicate, stale, conflicting, and out-of-order events must be handled explicitly.
- Mutable self-hosted execution increases the importance of repository, actor, revision, and trust policies.
- Operational observability must distinguish prepared, dispatched, running, completed, reconciled, stale, conflicted, and failed work.

## Rejected alternatives

### Keep executor processes alive while waiting for external validation

Rejected because lifecycle duration should not be tied to process, context-window, compute, provider, or session lifetime.

### Make GitHub Actions the lifecycle engine

Rejected because workflow YAML and provider state would become lifecycle authority and would make the core provider-specific.

### Let CI failure directly launch a fixer agent

Rejected because external events are evidence, not governance decisions. The lifecycle and execution policy must decide whether correction is allowed and which capability may perform it.

### Make executor sessions first-class lifecycle aggregates

Rejected because session persistence is provider-specific and optional. Canonical Demand state and governed context must be sufficient to continue work with a fresh executor.

### Require AgentsOrch installation/runtime inside every target repository

Rejected as a platform requirement. A repository may carry declarative project configuration, but the runtime can remain centralized and operate against explicit repository targets.

### Couple AgentsOrch directly to a capacity manager

Rejected. Capacity provisioning and runner activation are infrastructure concerns. A capacity manager may independently make compute available for dispatched work without becoming part of canonical lifecycle semantics.

## Follow-up implementation slices

This ADR intentionally does not fix concrete CLI commands, workflow filenames, GitHub labels, session-id formats, runner labels, retry counts, provider-specific payload schemas, or correction prompts.

Expected implementation slices include:

1. split governed execution preparation from completion while preserving the synchronous wrapper;
2. durable dispatch, recovery, leasing/currentness, and idempotent completion;
3. provider-neutral external-event ingestion and correlation;
4. reusable cross-repository GitHub demand workflow as a reference adapter;
5. asynchronous GitHub CI validation evidence;
6. governed CI-repair correction capability using the existing revision loop;
7. optional executor-session affinity/resume support;
8. end-to-end dogfood using AgentsOrch plus at least one different target repository.

## Relationship to existing ADRs

This ADR extends the existing architecture, especially:

- ADR 0014 — Canonical Demand State;
- ADR 0016 — Execution Context Envelope;
- ADR 0018 — New Project V1 and Execution Policy;
- ADR 0022 — Governed Implementation and Validation Policy;
- ADR 0024 — Demand Persistent Lifecycle Aggregate;
- ADR 0028 — Governed Internal Inference in the Existing Execution Runtime;
- ADR 0029 — Lifecycle Validation Requirements, Tools, and Evidence;
- ADR 0031 — Local Durable Runtime Persistence with SQLite.

If a future ADR changes the authority model, execution correlation, external-event trust boundary, or Demand aggregate semantics, it must explicitly supersede the corresponding sections of this decision.

## Summary

AgentsOrch treats the Demand as durable and executions as disposable, governed workers.

The platform may stop between executions, receive evidence later, select a different executor, resume a provider session when useful, work against another repository, or run work on another machine without losing lifecycle authority.

The governing rule is:

> **Agents and sessions come and go. The Demand continues.**

And, for external integration:

> **External systems report facts and perform work. AgentsOrch decides what those facts mean for the lifecycle.**
