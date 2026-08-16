# ADR 0009: Governed Engineering Lifecycle Product Thesis

## Status

Accepted.

Supersedes ADR 0001 as the current product thesis.

## Context

The context-first bootstrap proved the core mechanics required by AgentsOrch:

```text
Demand
  -> ExecutionPlan
  -> CanonicalContextState
  -> ContextProfile
  -> ContextView
  -> Executor
  -> Result
  -> Events + StateReducer
  -> next state
```

The initial `developer` vertical intentionally narrowed the product to validate governed state, context projection, evidence resolution, interchangeable executors, persistence, receipts and replay before expanding again to multiple engineering roles and configurable flows.

The next product phase is not a new core. It is the completion of the engineering lifecycle around the validated context-first runtime.

## Decision

The current product thesis is:

> **AgentsOrch é um runtime governado para executar ciclos de engenharia configuráveis, mantendo estado, evidências, decisões, contexto, artefatos, gates e handoffs ao longo do ciclo de vida de uma demanda, independentemente do modelo ou executor utilizado.**

The canonical detailed thesis is maintained in `docs/product-thesis.md`.

The following principles are normative:

1. The primary unit is the demand and its governed state, not an agent.
2. Lifecycles are declarative and configurable; the runtime must not impose a universal SDLC.
3. Profiles specialize responsibilities and context needs; profiles are not agents.
4. Context is projected from governed state and evidence according to the current need.
5. Handoffs should preserve and reuse approved knowledge instead of forcing rediscovery.
6. Artifacts are first-class, versioned and independent from the executor that produced them.
7. Artifact semantics are separate from human presentation and publication. Organization-specific rendering conventions are versioned configuration rather than canonical artifact content.
8. Gates and loops belong to lifecycle and runtime policy, not to executor discretion.
9. Engineering harnesses must validate lifecycle behavior, state transitions, gates, replay, provenance and policy enforcement.
10. Models and executors remain replaceable.
11. UX integrations may exist per host/coder as agents, skills, commands or equivalent interfaces, but they remain thin interfaces to the runtime and must not own parallel lifecycle state, policy or canonical configuration.
12. Existing organizational capabilities such as agents, skills, scripts, MCP tools and automations should be reusable through governed bindings instead of being reimplemented by AgentsOrch.
13. Original sources remain authoritative; indexes, summaries, ContextViews and rendered artifacts are governed projections.

## Product Breakdown clarification

`Product Breakdown` is an organizational Artifact when applicable. It is not a canonical profile or mandatory lifecycle stage of the runtime.

A conceptual handoff chain may therefore be represented as:

```text
Demand
  -> HighLevelSolution
    -> Functional
      -> FunctionalSpecification
        -> Technical Lead
          -> ImplementationUnitContext[]
            -> Developer
```

`ImplementationUnitContext` is the canonical technical handoff per identified `ImplementationUnit`; it does not assume that a repository is always the implementation boundary.

The exact lifecycle, role names and required artifacts remain organization-configurable.

## Artifact configuration and UX

A host-specific UXIntegration may help users configure AgentsOrch itself, including ArtifactContracts and ArtifactRenderProfiles, but it does so through governed, versioned runtime capabilities.

A specialized artifact-configuration agent or skill may be reused as a `CapabilityBinding`. It is not the owner of artifact configuration and does not become a new core primitive.

## Consequences

- The validated context-first core remains the architectural foundation.
- The next work focuses on canonical vocabulary, lifecycle contracts, role profiles, artifact contracts, governed demand state evolution, ContextNeed, execution envelopes, gates/loops and harness validation.
- Expansion of providers, graphs, additional coders and other lateral capabilities may be revalidated after the lifecycle foundation is established.
- Agent registries, UX agents, pipelines or automation frameworks are not required to define the core architecture; when used, they are replaceable capabilities behind runtime contracts.
- Artifact presentation standards can evolve independently from Artifact semantics, lifecycle state and executor choice.
- Documentation that still presents the previous agent/flow-centric architecture as canonical must be revalidated against this ADR.

## Non-goals

This ADR does not define the final schema for:

- `LifecycleDefinition`;
- `StageDefinition`;
- `RoleProfile`;
- `ArtifactContract`;
- `ArtifactRenderProfile`;
- `CanonicalDemandState`;
- `ContextNeed`;
- `ExecutionContextEnvelope`;
- gates and transition contracts.

Those contracts are refinement steps derived from this thesis rather than invented independently.
