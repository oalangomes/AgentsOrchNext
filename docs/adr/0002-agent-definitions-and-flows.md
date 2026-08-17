# ADR 0002: Agent Definitions And Flows

## Status

Partially superseded by ADR 0009 and ADRs 0010-0018.

The reusable decisions are declarative identity, provenance, checksum, trust
and governed binding for external/repository-owned capabilities. The decision
that `AgentDefinition` and `FlowDefinition` are central process primitives is
superseded. Current semantics are:

```text
StageDefinition != RoleProfile != Agent != Executor
LifecycleDefinition != FlowDefinition
```

## Implementation

Historical implementation record. Compatibility models may remain in the
repository, but the context-first bootstrap and lifecycle target do not require
an Agent Registry or Flow Registry. Existing agents/flows may be reused through
CapabilityBinding or transitional adapters.

## Context

The previous roadmap issues #275 and #446 identified the right foundation:

- a canonical federated `AgentDefinition`;
- execution of repo-owned and adopted agents without reimplementing them as
  internal Python classes.

The new AgentsOrch should use those ideas from the start, but in a smaller
shape.

## Decision

Agents are typed contracts, not implementation classes.

Minimum `AgentDefinition`:

```yaml
id: engineering-delivery
type: developer
source_type: builtin | repo-owned | adopted | external
source_ref: .agentsorch/agents/engineering-delivery.md
capabilities:
  - implementation
accepts_context_profiles:
  - developer
produces:
  - patch_summary
  - tests_run
compatible_coders:
  - codex
trust_level: trusted
```

Flows are declarative multi-agent templates:

```yaml
flows:
  feature_delivery:
    trigger:
      intents:
        - feature
    steps:
      - id: functional
        agent: functional-analyst
        context_profile: functional
      - id: implementation
        agent: engineering-delivery
        context_profile: developer
        coder: codex
        needs:
          - functional
      - id: qa
        agent: qa-spec
        context_profile: qa
        needs:
          - implementation
```

The planner validates that each step's agent accepts the requested context
profile.

## Consequences

- A flow can use one or many agents.
- User configuration lives in files, not hidden inside the UX Agent.
- The UX Agent chooses a flow and fills parameters.
- The planner turns the flow into an execution plan.
- The runtime executes the plan.

## Current interpretation

Agent definitions may describe reusable implementations, but they do not own
stages, transitions, canonical state or artifact semantics. `ExecutionPlan` and
legacy flows remain transitional execution structures during incremental
migration; `LifecycleDefinition` is the normative process contract.
