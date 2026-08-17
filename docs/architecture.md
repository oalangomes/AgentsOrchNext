# Consolidated architecture

## Status

Current architectural overview. Canonical contract details live in the
documents listed by [document authority](document-authority.md). Shipped
capabilities remain listed separately in [current status](current-status.md).

## Overview

```text
User / UXIntegration
        |
        v
Demand (persistent aggregate root)
        |
        v
LifecycleInstance -> StageInstance[]
        |
        v
ContextNeed[]
        |
        v
Context Providers -> EvidenceCandidate[] -> Context Resolver
        |
        v
CanonicalDemandState -> ContextProjector -> bounded ContextView
        |
        +-----------------------------+
        |                             |
        v                             v
ExecutionPolicy                Artifact / policy inputs
        |
        v
eligible CapabilityBindings
        |
        v
ExecutionContextEnvelope
        |
        v
Execution -> Adapter -> Executor / CapabilityBinding
        |
        v
ExecutionResult -> Artifact/Evidence/Gap proposals
        |
        v
Validation -> GateEvaluation -> StageOutcome -> TransitionResolver
        |
        v
Domain Events -> StateReducer -> CanonicalDemandState vN+1
```

## Runtime center

The runtime governs evolution of a Demand. It owns lifecycle interpretation,
state/event semantics, policy resolution, artifact canonicalization, gates,
transitions and auditability. It does not delegate those responsibilities to an
agent, model, provider or host integration.

`Demand` is long-lived. A `Run` is one attempt/session to advance the same
Demand and LifecycleInstance. An `Execution` is one concrete call and owns its
Envelope, Result and Receipt references. ADR 0024 defines persistence and the
incremental migration from current run-scoped storage.

## Lifecycle and stages

`LifecycleDefinition` is organization-owned, versioned configuration.
`LifecycleInstance` binds a Demand to one exact definition version.
`StageDefinition` describes governed work; `StageInstance` is a concrete,
possibly scoped occurrence. A stage may perform multiple Executions and may
produce multiple Artifacts.

Transitions, fan-out, joins, bounded loops and terminal outcomes are runtime
semantics. They are not agent-to-agent conversation or an implicit generic DAG
engine.

## State and artifacts

`CanonicalDemandState` is the materialized projection of the Demand event
history. It contains operational state and references, not complete source
systems, artifact payloads, transcripts or executor logs.

Artifacts are immutable per revision and validated through versioned
ArtifactContracts. Original SourceArtifacts remain authoritative. Derived
extractions, ContextViews, indexes and rendered representations preserve
provenance and do not gain authority through convenience.

## Context

`ContextNeed` describes the provider-independent knowledge delta for concrete
work. Providers retrieve and normalize candidates; the Resolver applies global
authority, trust, relevance, conflict and limit policy. The Projector creates a
bounded ContextView and makes loss visible.

Required unresolved or projection-lost needs do not silently reach an executor.
RoleProfile contributes stable preferences/defaults, but it is not an agent
persona and does not own concrete provider queries, lifecycle transitions or
executor binding.

## Execution boundary

`ExecutionPolicy` determines eligible bindings. The immutable
`ExecutionContextEnvelope` contains the effective objective, scope, governed
inputs, ContextView, permissions, capability grants, expected outputs,
completion criteria, gap protocol and provenance for one Execution.

The semantic envelope is executor-independent. Adapter-specific model names,
reasoning controls, flags and transport remain in binding/invocation/receipt
concerns.

Executor output is a proposal:

```text
ExecutionResult
  -> proposed Artifact / Evidence / Gap
  -> validation and policy
  -> GateEvaluation when configured
  -> domain event
  -> CanonicalDemandState
```

## Capabilities and external systems

`Capability` describes a semantic function. `CapabilityBinding` connects it to
a script, CLI, skill, agent, service, CI job or other implementation.
`Capability != CapabilityBinding != Executor`.

Solr, LocalSemantic, GitHub, Jira, Confluence, CI/CD and coder CLIs may be used
through providers or bindings. They do not define lifecycle semantics. Agents
may be reused as bindings, but no Agent Registry is required by the core path.

## UXIntegration

UXIntegration is a thin host-specific interface. It may interpret intent,
suggest a lifecycle, collect parameters, present plans and invoke governed
capabilities.

```text
UXIntegration != Runtime
UXIntegration != lifecycle owner
UXIntegration != state owner
UXIntegration != policy owner
```

Codex skills, Copilot agents, CLI commands and IDE integrations may provide the
experience without becoming canonical state or policy.

## Safety and replay

- policies can restrict but lower layers cannot silently expand permissions;
- external and cross-repository access is explicit and observable;
- mutable executions bind source/workspace and base revision;
- conflicting writes require isolation or serialization;
- stale result compatibility is checked before canonicalization;
- replay consumes persisted events/artifacts and never repeats effects;
- secrets are referenced through governed handles and are not persisted in
  envelopes or receipts.

## Transitional implementation

The current runtime still uses `ExecutionPlan`, `PlanStep`,
`CanonicalContextState`, `ContextProfileDefinition` and run-scoped persistence.
These are proven compatibility surfaces that will be decomposed and evolved
incrementally. They are not a second normative architecture.

The first implementation vertical is Slice 0. With deterministic fakes and no
functional Solution Definition behavior, it proves:

```text
SourceArtifact -> Demand -> LifecycleInstance -> StageInstance
-> Fake Execution -> ExecutionResult -> Artifact candidate
-> Artifact validation -> GateEvaluation -> StageOutcome
-> TransitionResolver -> Domain Event -> CanonicalDemandState -> Replay
```

Replay reconstructs state without repeating the fake execution or other
effects. Slice 01 remains the first functional slice; Slice 0 is already the
first executable proof of the lifecycle semantics.
