# ADR 0019 — Reference organization owns lifecycle artifact contracts

## Status

Accepted.

## Context

The first concrete `new-project-v1` slice uses realistic engineering artifacts such as RequirementGathering, ProductBreakdown, and HighLevelSolution. During refinement, it became necessary to distinguish between using those artifacts to prove the runtime and accidentally making them universal built-in schemas of the AgentsOrch core.

AgentsOrch is intended to govern configurable engineering lifecycles across organizations. Different organizations may use different source artifacts, decomposition models, architecture artifacts, naming conventions, schemas, approval requirements, and publication formats.

Hardcoding ProductBreakdown, HighLevelSolution, FunctionalSpecification, BddSpecification, TechnicalDiscovery, ImplementationUnitContext, QAAssessment, or DeliveryReadiness as universal runtime domain classes would reintroduce organization-specific process into the core.

## Decision

Artifact mechanics belong to the AgentsOrch core. Concrete artifact vocabulary, schemas, semantic rules, and lifecycle usage belong to organization configuration.

Conceptually:

```text
AgentsOrch Runtime
        +
Organization Configuration
        =
Executable engineering process
```

Organization Configuration may contain:

- LifecycleDefinitions;
- RoleProfiles;
- ArtifactContracts;
- ArtifactRenderProfiles;
- GateDefinitions;
- ExecutionPolicies;
- CapabilityBindings;
- organization/lifecycle/stage policies.

The `new-project-v1` artifacts are part of a **reference organization pack** used to prove a realistic lifecycle. They are not mandatory universal AgentsOrch artifacts.

## Consequences

### Core responsibilities

The core understands generic concepts and mechanics such as:

- Artifact and SourceArtifact envelopes;
- ArtifactContract resolution and versioning;
- schema and semantic validation;
- provenance and ArtifactRelations;
- immutable artifact versions;
- ArtifactRenderProfile/Renderer/Publication mechanics;
- ContextNeed derivation from configured requirements;
- lifecycle input/output references to ArtifactContracts.

The core does not require hardcoded classes or schemas for ProductBreakdown, HighLevelSolution, FunctionalSpecification, BddSpecification, TechnicalDiscovery, ImplementationUnitContext, QAAssessment, or similar organization artifacts.

### Organization responsibilities

The organization decides:

- which artifact types exist;
- artifact IDs and versions;
- schemas and required fields;
- deterministic semantic rules;
- required provenance/relations;
- which stages consume/produce which contracts;
- which render profiles present them;
- which approvals/gates apply.

### Reference pack

The first reference pack may initially define:

- `requirement-gathering@1`;
- `product-breakdown@1`;
- `high-level-solution@1`;
- later functional/technical/implementation/QA artifacts.

These contracts exist to prove the runtime and provide a usable starting configuration. They remain replaceable/customizable.

### Entry configuration

Lifecycle admission requirements are configurable. `new-project-v1` may require `requirement-gathering@1`, while other lifecycles may require JiraEpic, RFC, BusinessCase, BugReport, IncidentRecord, or multiple SourceArtifacts.

### Structured source extraction

A structured extraction such as `RequirementGatheringExtract` is a derivative ArtifactContract owned by organization configuration. It preserves provenance to the original SourceArtifact and never silently becomes a replacement authority.

### Technical artifacts

`ImplementationUnit` remains a runtime operational entity because fan-out and scoped transitions require a concrete operational scope.

`ImplementationUnitContext`, however, is an organization-owned ArtifactContract associated with an ImplementationUnit. The name may remain part of the canonical/reference vocabulary because it is useful in the reference lifecycle, but its payload schema is not universal core schema.

## Invariants

1. `ArtifactContract` mechanics are core; concrete ArtifactContracts are configuration.
2. Stage inputs/outputs reference ArtifactContract IDs/versions rather than hardcoded artifact classes.
3. `new-project-v1` is reference organization configuration, not a universal built-in SDLC.
4. RequirementGathering, ProductBreakdown, and HighLevelSolution are reference-pack artifacts.
5. Another organization may replace, rename, add, or remove those artifacts without changing runtime semantics.
6. Artifact schemas and organization-specific assessment concepts such as DAS/C1/C2 are not core-hardcoded.
7. SourceArtifact originals remain authoritative; derivative extractions preserve provenance.
8. Engineering Harness proves configured mechanics rather than universality of the reference artifact vocabulary.
