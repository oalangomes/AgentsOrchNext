# ADR 0013: ArtifactContract as a versioned governed engineering contract

## Status

Accepted.

## Context

The governed lifecycle requires outputs that survive individual executors, can be validated deterministically, can be versioned and superseded, and can be reused by later stages without relying on transcripts or prose-only handoffs.

Artifacts must therefore be treated as first-class domain objects with explicit contracts rather than as arbitrary text emitted by an agent or model.

The artifact model also needs to separate semantic content from human presentation. Organizational documents may require tables, lists, wiki conventions, headings, diagrams, Gherkin blocks or other layout rules without making those presentation decisions part of canonical domain content.

The technical handoff abstraction also cannot assume that one repository always equals one implementation boundary.

## Decision

AgentsOrch adopts `ArtifactContract` as the versioned, declarative and executor-independent definition of what makes an Artifact structurally and semantically valid, traceable and reusable.

Key decisions:

- ArtifactContract is distinct from Artifact instance;
- contract version is distinct from Artifact revision/version;
- Artifact revisions are immutable and use `supersedes`;
- `validated` is distinct from `approved`;
- validation is layered and deterministic whenever possible;
- `ValidationReport` is first-class and drives bounded correction;
- correction limits belong to Stage/Runtime policy, not the ArtifactContract;
- typed Artifact relations are supported;
- ProducedArtifacts carry structured provenance;
- SourceArtifacts preserve their original authoritative source;
- derived extraction never silently replaces a SourceArtifact;
- GateEvaluation, Approval, ValidationReport and ExecutionResult remain separate entities;
- ArtifactContract may contribute semantic requirements to ContextNeed derivation;
- ArtifactContract does not define producer role, executor/model, transition or retry policy;
- field-level provenance is supported selectively rather than universally required.

`BddSpecification` is explicitly treated as a first-class Artifact. It can be referenced by `ImplementationUnitContext`, consumed by Developer to drive automated tests and consumed by QA to validate implementation behavior and test evidence.

`ImplementationUnitContext` replaces `RepositoryImplementationContext` as the canonical technical handoff Artifact. A repository may still be referenced when applicable, but the implementation boundary may instead be a service, frontend, library, integration, BFF, API, job, infrastructure component or another explicitly identified `ImplementationUnit`.

AgentsOrch also adopts a separate presentation model:

- `ArtifactRenderProfile` is a declarative, versioned organizational definition of how canonical Artifact content is presented for a format/audience;
- `ArtifactRenderer` is the capability that renders an Artifact according to a RenderProfile;
- `ArtifactPublication` records publication/distribution of a rendered representation to an external destination.

Formatting concerns such as section order, tables, lists, wiki conventions, headings, code blocks, callouts and presentation-only diagrams belong to `ArtifactRenderProfile`, not to Artifact semantic payloads.

Semantic visual/model content such as OpenAPI, BPMN models, C4 models, Gherkin or governed Mermaid/PlantUML source may remain part of an Artifact when it carries domain meaning rather than merely presentation.

Rendering the same Artifact to Markdown, HTML, DOCX, Confluence/wiki or other formats does not create a new Artifact revision. Publication also does not mutate canonical Artifact content.

Artifact configuration is treated as a governed capability. A host-specific `UXIntegration` may expose creation/refinement of ArtifactContracts, RenderProfiles, previews and publication through a Codex skill, Copilot agent, Gemini integration, CLI or similar interface. The UXIntegration remains thin and does not own this configuration.

A specialized Artifact Configuration agent/skill may exist as a reusable `CapabilityBinding`; it is not introduced as a new core architectural primitive.

## Consequences

The runtime can validate outputs by schema/script/policy instead of accepting prose on trust.

Artifacts can be independently audited, rendered, reused and compared across lifecycle stages and executor choices.

The system gains end-to-end traceability chains such as requirement -> functional rule -> BDD scenario -> automated test -> QA evidence without embedding all lifecycle knowledge into one context blob.

One canonical Artifact can support multiple human representations for different audiences while preserving a single semantic source.

Organizational documentation standards can evolve independently from Artifact schema/version and executor choice.

Technical discovery and implementation fan-out can use `ImplementationUnit` boundaries instead of assuming repository boundaries.

The implementation must keep Artifact metadata/governance, semantic payload, rendering rules and publication metadata separate.

## Non-goals

This ADR does not define concrete JSON schemas for each Artifact type, a general RDF/graph model, a mandatory template engine, a universal visual-document DSL, or a universal qualitative evaluator.

It also does not make the UX agent the owner of artifact configuration. UX surfaces may invoke governed configuration capabilities, but canonical contracts/profiles remain versioned AgentsOrch configuration.

Those implementation details may be introduced only when required by concrete lifecycle implementations.
