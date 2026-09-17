# Document authority

This document defines how architectural sources are interpreted when they use
different terminology or describe different product generations.

## Authority order

1. **ADRs** record accepted decisions and their rationale. A newer ADR may
   supersede all or part of an older decision.
2. **Canonical contract documents** define the current normative semantics of
   runtime primitives such as Demand, LifecycleDefinition, ArtifactContract,
   ContextNeed and ExecutionContextEnvelope.
3. **`new-project-v1`** defines the normative reference lifecycle configuration.
4. **Reference organization pack schemas and configuration** make that
   lifecycle structurally executable and freeze its v1 implementation contract.
5. **Slice documents** provide implementation and Engineering Harness guidance
   derived from the normative contracts and lifecycle. They do not redefine
   them.
6. **Historical or superseded documents** preserve context and lessons, but do
   not override current decisions.

When sources at the same level conflict, the conflict must be resolved through
an explicit documentation or ADR change. File recency, formatting detail or
implementation convenience does not create authority.

## Current normative architecture

The current product thesis and contracts are:

1. `product-thesis.md`;
2. `canonical-vocabulary.md`;
3. `lifecycle-definition.md`;
4. `role-profile-v2.md`;
5. `artifact-contract.md`;
6. `canonical-demand-state.md`;
7. `context-need.md`;
8. `execution-context-envelope.md`;
9. `gates-loops-engineering-harness.md`;
10. `lifecycles/new-project-v1.md`.

Versioned implementation meta-schemas are indexed by the READMEs under
`docs/schemas/v1/` through `docs/schemas/v5/`. The organization-owned executable
reference configuration lives under `docs/reference-packs/new-project-v1/`.

## Current implementation versus target contracts

`current-status.md` is authoritative for what the repository implements today.
The canonical contract documents describe the approved target semantics. A
documented contract is not a shipped runtime capability until implementation,
tests and current-status explicitly say so.

`ExecutionPlan`, `PlanStep`, run-scoped persistence and
`ContextProfileDefinition` remain supported transitional implementation
structures. They do not override the lifecycle-first target contracts.

## Historical terminology

Terms such as `UX Agent`, `Agent Registry`, `FlowDefinition`,
`ProfileContextPack` and agent-to-agent handoff may appear in historical
documents or compatibility code. Their continued existence does not make them
core lifecycle primitives.

The current boundaries remain:

```text
StageDefinition != RoleProfile != Agent != Executor
ContextNeed != ContextView != ExecutionContextEnvelope
Capability != CapabilityBinding != Executor
Demand != Run != Execution
```
