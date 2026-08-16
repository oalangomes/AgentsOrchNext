# ADR 0012: RoleProfile v2

## Status

Accepted.

## Context

The current context profile concept proved useful for context projection and Developer execution, but accumulated concerns that belong to different layers: knowledge preferences, permissions, concrete inputs/outputs, provider choices, evidence requirements, paths, and execution-specific instructions.

As AgentsOrch evolves from a Developer-focused proof slice toward configurable governed engineering lifecycles, profile semantics must remain stable and independent from a specific demand, stage, model, or executor.

## Decision

Adopt `RoleProfile` as the canonical, versioned definition of how an organizational function participates in AgentsOrch.

A RoleProfile owns stable semantics such as:

- purpose and responsibilities;
- knowledge and authority preferences;
- default discovery behavior;
- default permissions and context budget;
- context projection preferences;
- compatible/preferred semantic capabilities;
- allowed human interaction behavior;
- gap types the role may report;
- stable executor-independent guidance.

A RoleProfile does not own:

- concrete stage inputs or outputs;
- ArtifactContracts;
- demand-specific EvidenceRequirements;
- concrete provider bindings;
- repository-specific paths;
- executor/model selection;
- lifecycle transitions.

The effective execution contract is composed from RoleProfile, StageDefinition, CanonicalDemandState, ContextNeed, ArtifactContract, and runtime policies, then rendered into an ExecutionContextEnvelope.

Policy precedence is restrictive:

```text
Organization Policy
  -> Lifecycle Policy
    -> Stage Policy
      -> RoleProfile defaults
```

A lower layer cannot expand permissions restricted by a higher layer.

RoleProfile is not a prompt, Agent, Executor, or StageDefinition.

No `RoleProfileInstance` or profile inheritance mechanism is introduced in v1. Actor/executor information belongs to Execution/Receipt; inheritance is deferred until concrete duplication proves a need.

## Consequences

- Existing `developer` profile concerns will be decomposed instead of copied wholesale into RoleProfile v2.
- RoleProfile becomes reusable across multiple lifecycle stages and lifecycle types.
- Provider infrastructure such as Solr remains replaceable; profiles express knowledge semantics rather than infrastructure dependencies whenever possible.
- LifecycleDefinition remains the sole owner of transition semantics.
- StageDefinition + ArtifactContract remain the owners of concrete work products.
- ContextNeed remains the owner of demand-specific missing knowledge requirements.

## Normative reference

See `docs/role-profile-v2.md`.
