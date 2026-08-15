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
7. Gates and loops belong to lifecycle and runtime policy, not to executor discretion.
8. Engineering harnesses must validate lifecycle behavior, state transitions, gates, replay, provenance and policy enforcement.
9. Models and executors remain replaceable.
10. UX integrations may exist per host/coder as agents, skills, commands or equivalent interfaces, but they remain thin interfaces to the runtime and must not own parallel lifecycle state or policy.
11. Existing organizational capabilities such as agents, skills, scripts, MCP tools and automations should be reusable through governed bindings instead of being reimplemented by AgentsOrch.
12. Original sources remain authoritative; indexes, summaries, ContextViews and rendered artifacts are governed projections.

## Product Breakdown clarification

`Product Breakdown` is an organizational artifact when applicable. It is not a canonical profile or mandatory lifecycle stage of the runtime.

A conceptual handoff chain may therefore be represented as:

```text
Demand
  -> HighLevelSolution
    -> Functional
      -> FunctionalSpecification
        -> Technical Lead
          -> RepositoryImplementationContext
            -> Developer
```

The exact lifecycle, role names and required artifacts remain organization-configurable.

## Consequences

- The validated context-first core remains the architectural foundation.
- The next work focuses on canonical vocabulary, lifecycle contracts, role profiles, artifact contracts, governed demand state evolution, ContextNeed, execution envelopes, gates/loops and harness validation.
- Expansion of providers, graphs, additional coders and other lateral capabilities may be revalidated after the lifecycle foundation is established.
- Agent registries, UX agents, pipelines or automation frameworks are not required to define the core architecture; when used, they are replaceable capabilities behind runtime contracts.
- Documentation that still presents the previous agent/flow-centric architecture as canonical must be revalidated against this ADR.

## Non-goals

This ADR does not define the final schema for:

- `LifecycleDefinition`;
- `StageDefinition`;
- `RoleProfile`;
- `ArtifactContract`;
- `CanonicalDemandState`;
- `ContextNeed`;
- `ExecutionContextEnvelope`;
- gates and transition contracts.

Those contracts are the next refinement steps and must be derived from this thesis rather than invented independently.
