# Product definition

## Status

Current product overview aligned with the normative
[Product Thesis](product-thesis.md). ADR 0001 preserves the earlier local-first,
agent/flow-oriented thesis as history.

## Problem

Engineering work spans requirements, decisions, source systems, technical
context, implementation, validation and delivery handoffs. When that history
is held only in prompts, transcripts or one coding agent, it is difficult to
resume, audit, govern or execute consistently with another model/tool.

Organizations also already own scripts, agents, CI pipelines, repositories and
knowledge systems. A useful orchestrator must govern and reuse those
capabilities without replacing them or making one vendor the source of process
semantics.

## Product

> AgentsOrch is a governed runtime for configurable engineering lifecycles. It
> maintains state, evidence, decisions, context, artifacts, gates and handoffs
> throughout a Demand lifecycle independently of the model or executor used.

```text
Demand
  -> configured LifecycleInstance
  -> governed StageInstances
  -> need-driven context
  -> replaceable executions/capabilities
  -> validated artifacts and evidence
  -> gates and explicit transitions
  -> replayable CanonicalDemandState
```

The Demand is the persistent aggregate root. Agents, models, scripts and coder
CLIs perform work inside this evolution; they do not own lifecycle state or
policy.

## Desired experience

A user or external system provides a Demand and governed SourceArtifacts.
AgentsOrch should select or validate an applicable lifecycle, identify missing
knowledge, project bounded context, authorize concrete work, validate proposed
results and explain exactly why the Demand progressed, blocked or returned to
an earlier responsibility.

Host-specific UX integrations may make this conversational or IDE-native, but
the same lifecycle and state remain valid when the host or executor changes.

## Principles

- **Demand over agent**: process state belongs to the governed Demand.
- **State over transcript**: durable knowledge and decisions survive a session.
- **Lifecycle as configuration**: organizations define their process; the core
  provides typed mechanics.
- **Context is need-driven**: already sufficient knowledge is reused and
  required gaps remain visible.
- **Sources remain authoritative**: indexes, summaries and rendered views are
  projections with provenance.
- **Artifacts are first-class**: relevant outputs are immutable, versioned,
  validatable and reusable.
- **Policies and gates are runtime-owned**: executors do not decide their own
  transition or canonical truth.
- **Executors are replaceable**: adapters translate one governed contract to
  different tools.
- **Capabilities are reusable**: scripts, skills, agents, CI and external
  services can be bound without becoming core primitives.
- **Governance is observable**: state, events, receipts and causality explain
  what happened.

## Core versus organization configuration

The core owns generic mechanics: Demand state/events/replay, lifecycle/stage
interpretation, Artifact mechanics, ContextNeed/View, execution envelopes,
gates/transitions and policy enforcement.

Organizations own concrete LifecycleDefinitions, RoleProfiles,
ArtifactContracts, GateDefinitions, ExecutionPolicies, CapabilityBindings,
render profiles and approval/validation requirements.

The `new-project-v1` reference organization pack demonstrates this boundary;
its artifact types are examples, not universal Python domain classes.

## Non-goals

AgentsOrch is not a coding model, agent framework, multi-agent chat system,
generic DAG scheduler, CI/CD replacement, deployment engine, graph database,
RAG product or system of record for source code/issues/docs.

It can integrate these systems through governed providers and capabilities.

## Success criterion

The architecture is validated when a configured lifecycle can advance a Demand
through deterministic state, context, artifacts, gates and transitions; replay
reproduces the same canonical state; and different eligible executors can
perform the same contract without changing lifecycle semantics.

The current repository has not yet implemented the full lifecycle engine. See
[Current status](current-status.md) for shipped behavior and
[new-project-v1](lifecycles/new-project-v1.md) for the frozen implementation
contract.
