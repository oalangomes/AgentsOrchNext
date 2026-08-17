# new-project-v1 — Slice 01: Entry + Solution Definition

> **Status:** implementation/Harness guidance derived from the canonical lifecycle and frozen v1 contracts; not an independent normative source.

## Purpose

This slice is the first incrementally executable cut of the `new-project-v1` reference lifecycle. It proves admission, source-artifact governance, organization-owned artifact contracts, context resolution, execution policy, artifact validation, composite gates, transition resolution, state evolution, and replay before adding Functional Design.

This slice is **reference organization configuration**, not a universal AgentsOrch domain model.

## Core vs organization configuration

The AgentsOrch core owns artifact mechanics, lifecycle mechanics, context mechanics, state evolution, gate evaluation, execution policy semantics, and replay.

The organization configuration owns which artifacts exist, their schemas and semantic rules, which roles/stages consume or produce them, how they render, and which bindings/capabilities are permitted.

Therefore:

```text
RequirementGathering
ProductBreakdown
HighLevelSolution
```

are ArtifactContracts in the reference organization pack. They are not hardcoded universal classes or mandatory built-in artifacts of the AgentsOrch core.

Another organization may replace them with artifacts such as BusinessCase, RFC, CapabilityMap, EpicBreakdown, SolutionProposal, JiraEpic, IncidentRecord, or other contracts.

## Organization Configuration

Conceptually:

```text
AgentsOrch Runtime
        +
Organization Configuration
        =
Executable engineering process
```

The organization configuration may contain:

- LifecycleDefinitions;
- RoleProfiles;
- ArtifactContracts;
- ArtifactRenderProfiles;
- GateDefinitions;
- ExecutionPolicies;
- CapabilityBindings;
- organization/lifecycle/stage policies.

`new-project-v1` is the first reference lifecycle used to prove these mechanics against a realistic engineering process.

## Entry is not a Stage

Entry validation is lifecycle admission, not an engineering StageInstance.

Conceptually:

```text
Demand
+
new-project-v1
+
configured required SourceArtifacts
        ↓
Entry validation
        ↓
LifecycleInstance
        ↓
solution-definition StageInstance
```

The reference pack initially requires a `requirement-gathering@1` SourceArtifact, but this is organization configuration rather than a core invariant.

Other lifecycles may require different or multiple SourceArtifacts.

## Reference SourceArtifact: RequirementGathering

The original source is preserved with resolvable identity and provenance. At minimum the reference configuration expects source reference, media type, revision when available, checksum, origin, and content reference.

The original source remains authoritative. Large source content is not duplicated into CanonicalDemandState.

### Structured extraction

Structured extraction is optional and derivative:

```text
RequirementGathering SourceArtifact
        ↓
extract-source-artifact Capability
        ↓
RequirementGatheringExtract Artifact
```

The extract must preserve `derived_from` and source-level provenance. It never silently replaces the original SourceArtifact.

The exact schema of `RequirementGatheringExtract`, if used, belongs to the reference organization pack.

## Entry validation

The admission contract should validate only prerequisites required to govern the source and instantiate the lifecycle, for example:

- configured required SourceArtifact exists;
- its source reference is resolvable;
- checksum exists;
- media type is supported/configured;
- provenance is known;
- referenced lifecycle version exists.

Entry does not attempt to prove that the business requirement is complete or semantically perfect. Missing or ambiguous knowledge belongs to ContextNeed resolution inside governed work.

## Stage: solution-definition

Reference RoleProfile:

```text
solution-architect
```

Reference ExecutionPolicy:

```text
solution-definition-default
```

Reference outputs:

```text
product-breakdown@1
high-level-solution@1
```

These identifiers point to organization-owned ArtifactContracts.

The Stage objective is to transform the governed source demand and available organizational knowledge into a sufficiently grounded product/scope decomposition and high-level solution for the next Stage.

## ExecutionPolicy

The organization decides how the Stage may execute. Supported policy semantics include:

### Required binding

A specific approved agent/skill/executor binding is mandatory. If unavailable, work is BLOCKED.

### Preferred with explicit fallback

The organization declares preferred bindings and allowed fallbacks.

### Capability-based selection

The organization declares required capabilities plus a bounded set of permitted bindings. Runtime/UX may choose only within that governed set.

`ExecutionPolicy != ExecutionContextEnvelope != CapabilityBinding != Executor`.

## Reference ArtifactContract: ProductBreakdown

The reference pack may initially model product/scope decomposition using concepts such as:

- problem statement;
- objectives;
- included/excluded scope;
- stable breakdown-item identities;
- impacted capabilities;
- constraints;
- assumptions;
- open questions;
- requirement/source references.

These are **reference-contract candidates**, not core schema fields.

Stable identities for decomposition items are strongly preferred because they enable later traceability from source requirement through Functional Design, BDD, technical discovery, implementation units, and QA.

The reference ProductBreakdown should remain above implementation detail. Repository paths, classes, methods, tables, or concrete code targets belong to later technical work unless the organization explicitly configures otherwise.

## Reference ArtifactContract: HighLevelSolution

The reference pack may initially model high-level solution knowledge such as:

- solution summary;
- architecture scope;
- impacted systems;
- high-level components;
- integrations;
- high-level flows;
- constraints;
- non-functional considerations;
- assumptions;
- decisions;
- risks;
- open questions;
- assessment references;
- evidence references.

Again, these are organization-owned schema choices, not universal AgentsOrch fields.

Organization-specific assessments such as DAS, C1, C2, or equivalents are configured through ArtifactContracts, required assessments, policies, ContextNeeds, relationships, or separate artifacts as appropriate. The core must not hardcode their semantics.

## Traceability

The reference pack should preserve traceability from source requirements into ProductBreakdown and HighLevelSolution.

The exact fields/relations are organization-defined, but the core mechanics must support typed ArtifactRelations, provenance, evidence references, and field/section-level provenance where configured.

## ContextNeed derivation

ContextNeeds are derived from:

```text
StageDefinition
+ RoleProfile
+ configured ArtifactContracts
+ CanonicalDemandState
+ existing approved artifacts/evidence
+ known gaps
- already sufficient knowledge
```

Possible reference-pack needs include business objective, scope ambiguity, architecture constraints, system landscape, organizational standards, assessment criteria, integrations, and relevant previous decisions.

These are not a fixed universal list.

### HumanInput scenario

If a required ContextNeed remains unresolved after governed resolution, the runtime may create a PendingAction for HumanInput according to policy.

The executor must not silently infer missing required business information.

Example:

```text
ContextNeed(required): checkout-business-scope
        ↓ unresolved
PendingAction: human_input
        ↓
HumanInput recorded
        ↓
ContextNeed satisfied
        ↓
new ContextView
        ↓
new ExecutionContextEnvelope
        ↓
execution continues
```

## ExecutionContextEnvelope

Once required ContextNeeds are satisfied or explicitly waived and projection preserves coverage, the runtime creates an immutable Envelope for the concrete execution.

It includes the work objective, governed input references, ContextView, effective permissions/constraints, authorized capabilities, expected ArtifactContracts, completion criteria, gap protocol, state version/checksum provenance, and known context limitations.

Executor/model-specific binding details remain outside the semantic envelope.

## Result canonicalization

Executor output does not directly mutate CanonicalDemandState.

```text
ExecutionResult
    ↓
proposed Artifact instances
    ↓
Artifact validation
    ↓
GateEvaluation
    ↓
StageOutcome
    ↓
TransitionResolver
    ↓
Domain Events
    ↓
CanonicalDemandState vN+1
```

## Solution-definition gate

The reference pack defines a composite gate similar in intent to:

```text
solution-definition-ready
          ALL
   ┌──────┼─────────┬───────────┐
   ▼      ▼         ▼           ▼
 PB      HLS     Required     Traceability
valid   valid    Context      valid
                 satisfied
```

Exact child GateDefinitions belong to the reference configuration.

Human approval is added only when configured by the organization; it is not an implicit enterprise default.

### NEEDS_REVISION vs BLOCKED

- correctable Artifact contract/semantic violations produce `NEEDS_REVISION` and bounded correction;
- unresolved required ContextNeed, required unavailable binding, missing human action, or other unavailable prerequisite produces `BLOCKED`;
- the executor is never asked to compensate for missing governed information by guessing.

## Golden Engineering Harness scenarios

The first slice should prove, with fake executors whenever intelligence is not required:

1. valid configured SourceArtifact admits the Demand and creates `solution-definition`;
2. missing required SourceArtifact prevents execution and records the governed prerequisite/blocker;
3. happy path produces valid configured artifacts, Gate PASS, StageOutcome completed, and makes the next Stage ready;
4. invalid Artifact produces NEEDS_REVISION with no lifecycle transition;
5. unresolved required ContextNeed produces BLOCKED plus PendingAction when policy supports human resolution;
6. HumanInput satisfies the Need, produces new context/envelope, and allows continuation;
7. replay of the same domain events produces the same canonical state checksum;
8. required ExecutionPolicy binding unavailable produces BLOCKED;
9. preferred binding unavailable with an explicitly allowed fallback selects that fallback and records the selection/provenance.

The Harness proves the configured mechanics, not that ProductBreakdown or HighLevelSolution are universal artifacts.

## Slice completion criterion

The first implementation slice is considered complete when a configured fixture can execute conceptually as:

```text
configured SourceArtifact
        ↓
new-project-v1 admission
        ↓
Fake Solution Definition execution
        ↓
configured Artifact A + Artifact B
        ↓
validation
        ↓
composite Gate PASS
        ↓
CanonicalDemandState vN
        ↓
next configured Stage READY
```

and replay produces the same state checksum.

For the reference pack, Artifact A/B are initially ProductBreakdown and HighLevelSolution and the next Stage is Functional Design. Those choices remain replaceable organization configuration.

## Frozen decisions

1. Entry validation is lifecycle admission, not a Stage.
2. Required SourceArtifacts are organization-configurable.
3. SourceArtifact originals remain authoritative and are not duplicated into state.
4. Structured extraction is optional, derivative, provenance-preserving, and organization-configured.
5. Stage outputs reference ArtifactContracts rather than hardcoded artifact classes.
6. Artifact schemas and semantic rules belong to organization configuration.
7. ProductBreakdown and HighLevelSolution are reference-pack artifacts, not core universal primitives.
8. Organization-specific assessments such as DAS/C1/C2 are configured, never core-hardcoded.
9. Traceability/provenance mechanics are core capabilities; exact fields/relations are configured.
10. ExecutionPolicy governs permitted/preferred/required execution bindings.
11. Required unresolved ContextNeed produces BLOCKED rather than silent executor guessing.
12. Correctable Artifact invalidity produces NEEDS_REVISION.
13. Human approval exists only when configured.
14. Fake executors prove lifecycle semantics before real-model benchmarks.
15. Slice success is defined by governed state/transition/replay behavior, not by a specific artifact vocabulary.
