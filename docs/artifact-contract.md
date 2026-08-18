# ArtifactContract

## Definition

`ArtifactContract` is the declarative, versioned and executor-independent definition of the structure, semantics, provenance, relations and validity criteria of an Artifact type.

`ArtifactContract` is a definition. `Artifact` is an instance.

Presentation is intentionally separate from semantic validity. The artifact domain is composed of distinct responsibilities:

```text
ArtifactContract
      -> defines semantics and validity

Artifact
      -> canonical governed content

ArtifactRenderProfile
      -> defines presentation for format/audience

ArtifactRenderer
      -> performs deterministic rendering

ArtifactPublication
      -> records publication to an external destination
```

## Envelope and payload

Artifacts separate governed metadata from type-specific content.

Conceptually:

```json
{
  "artifact": {
    "id": "functional-spec-123",
    "type": "functional-specification",
    "contract_version": 1,
    "artifact_version": 3,
    "status": "approved",
    "demand_ref": "DEM-123",
    "lifecycle_instance_ref": "...",
    "stage_instance_ref": "...",
    "origin": {},
    "source_state_version": 8,
    "evidence_refs": [],
    "decision_refs": [],
    "relations": [],
    "supersedes": "functional-spec-123@2",
    "checksum": "...",
    "payload": {}
  }
}
```

The universal envelope remains small. The `payload` is defined by the ArtifactContract.

## Versioning

Contract version and Artifact version are distinct:

- `functional-specification@2` identifies the contract version;
- `FunctionalSpecification` v1, v2, v3 identify revisions of one concrete artifact in a Demand.

Artifacts are immutable per version. A revision creates a new version and references the previous one through `supersedes`.

A Demand may continue using an older ArtifactContract version when its lifecycle/stage is bound to that version.

## Status

Initial Artifact statuses:

- `proposed`
- `validated`
- `approved`
- `rejected`
- `superseded`

`validated` means the Artifact adheres to its contract and configured validations.

`approved` means the Artifact is authorized for canonical/process use according to required policies or gates.

Validation does not imply approval.

## Validation

Artifact validation is layered:

1. Structural validation
2. Deterministic semantic validation
3. Evidence validation
4. Policy validation
5. Optional qualitative evaluation

Deterministic validation should be preferred whenever possible.

### Structural validation

Examples:

- missing required field;
- invalid type;
- invalid enum;
- malformed identifier.

### Deterministic semantic validation

Examples:

- every business rule has a stable id;
- every acceptance criterion traces to a requirement;
- every BDD scenario has expected behavior.

### Evidence validation

Examples:

- a critical rule requires an evidence reference;
- a technical claim requires source-code or architecture evidence under policy.

### Policy validation

Examples:

- a PII impact requires a security section;
- a given artifact type requires human approval before becoming approved.

### Qualitative evaluation

A model evaluator may be used where deterministic checks cannot adequately evaluate quality. Model evaluation is complementary and must not replace deterministic validation by default.

## ValidationReport

`ValidationReport` is first-class and separate from the Artifact.

Conceptually:

```json
{
  "status": "invalid",
  "artifact_ref": "...",
  "contract": "functional-specification@1",
  "violations": [
    {
      "code": "missing_acceptance_criteria",
      "severity": "error",
      "path": "payload.acceptance_criteria",
      "message": "At least one criterion is required."
    }
  ]
}
```

A ValidationReport enables directed correction rather than an unstructured retry.

## Bounded correction

Correction attempts belong to Stage/Runtime policy, not to ArtifactContract.

The contract defines what valid means. Policy defines:

- maximum correction attempts;
- who or what performs correction;
- what occurs when the limit is exceeded.

A correction creates a new Artifact version instead of mutating the previous version.

## Artifact relations

Artifacts may hold typed relations. Generic references alone are insufficient when the relationship has domain meaning.

Initial relation vocabulary may include:

- `derived_from`
- `satisfies`
- `implements`
- `validates`
- `tests`
- `depends_on`
- `supersedes`

The initial vocabulary should remain deliberately small and expand only with demonstrated need.

Conceptually:

```json
{
  "from": "implementation-unit-context-A@2",
  "relation": "implements",
  "to": "functional-specification@3"
}
```

## BddSpecification

`BddSpecification` is a first-class Artifact and may be shared by Developer and QA.

A conceptual payload may contain:

- feature;
- scenarios;
- stable scenario ids;
- `given` conditions;
- `when` actions;
- `then` expected behaviors;
- requirement references;
- business-rule references;
- tags.

The contract may require traceability from BDD scenarios to functional requirements/business rules.

This enables a governed chain such as:

```text
Requirement
  -> Functional Rule
    -> BDD Scenario
      -> Automated Test
        -> QA Evidence
```

`ImplementationUnitContext` may reference one or more `BddSpecification` Artifacts, but does not own or embed their canonical representation.

BDD and DDD remain distinct concerns. DDD may provide domain language, bounded contexts, aggregates, entities, value objects and invariants; BDD describes observable behavior. They may be used together.

## ImplementationUnitContext

`ImplementationUnitContext` is the canonical Artifact that carries the governed technical context required to implement one identified `ImplementationUnit`.

It replaces `RepositoryImplementationContext` as the canonical term. A repository remains an important locator when applicable, but it is no longer assumed to be the unit of implementation.

An `ImplementationUnit` may represent a backend service, frontend, library, integration, BFF, API, job, infrastructure component or an entire repository when that is the appropriate boundary.

A conceptual `ImplementationUnitContext` may contain:

- `implementation_unit_ref`;
- repository/location and target revision when applicable;
- ownership;
- objective;
- change targets with path/symbol/component/reason/expected change;
- contracts;
- domain rules;
- patterns to follow;
- dependencies;
- BDD specification refs;
- tests to create/update and required validation levels;
- constraints;
- risks;
- open questions;
- evidence references.

This allows Technical Design fan-out by implementation unit rather than by repository assumption.

## Provenance

ProducedArtifacts must be able to answer:

- what produced the Artifact;
- under which StageInstance;
- under which RoleProfile version;
- through which Execution;
- from which CanonicalDemandState version;
- from which evidence and decisions.

Provenance must be structured rather than text-only.

Artifacts may be produced by:

- humans;
- external systems;
- imports;
- scripts;
- agents;
- executors.

The Artifact model must not assume an LLM origin.

## SourceArtifact

A SourceArtifact originates outside AgentsOrch and is used as governed input.

Examples include an RG document imported from DOCX/PDF.

The original source is preserved with source, revision, checksum and structured
provenance metadata. Canonical Demand state and source-record events keep only
the governed reference/store locator; the source content remains in the
separately addressable source store.

Source checksum interpretation is versioned. Historical SourceArtifact mappings
without a checksum version use canonicalization of the historical source shape;
newly written sources use checksum version 2, which includes contract version,
media type and content reference. Readers preserve an accepted historical
checksum and reject an unknown checksum version or a mismatch; they never
silently rewrite a persisted checksum during admission or replay.

If AgentsOrch produces a structured extraction from a SourceArtifact, the extraction is a derived Artifact and must reference the original. The extraction never silently replaces the authoritative source.

## ArtifactRenderProfile

`ArtifactRenderProfile` is a declarative, versioned definition of how a canonical Artifact is presented for a specific format, audience or organizational convention.

It owns presentation decisions such as:

- section ordering and headings;
- prose vs list vs ordered steps;
- tables and their columns;
- code blocks;
- callouts;
- BDD/Gherkin presentation;
- wiki conventions;
- Mermaid/diagram embedding when presentation-only;
- links and reference formatting;
- format-specific conventions for Markdown, HTML, DOCX, Confluence/wiki or other targets.

Presentation metadata must not leak into the canonical Artifact payload when it is not semantically meaningful.

For example, the Artifact should model:

```json
{
  "system_impacts": [
    {
      "system": "...",
      "impact": "...",
      "change": "..."
    }
  ]
}
```

rather than model a `table`. A RenderProfile may choose to render `system_impacts` as a table.

Conceptually:

```yaml
id: functional-specification-markdown
version: 1
artifact_type: functional-specification
target_format: markdown

layout:
  sections:
    - field: scope
      heading: Escopo
      presentation: prose
    - field: business_rules
      heading: Regras de Negócio
      presentation: table
    - field: journeys
      heading: Jornadas
      presentation: ordered-list
    - field: acceptance_criteria
      heading: Critérios de Aceite
      presentation: bdd-blocks
```

The organization owns its RenderProfiles. AgentsOrch provides the contract and runtime support rather than hardcoding one corporate document style.

RenderProfiles are versioned independently from ArtifactContracts and Artifact revisions.

## ArtifactRenderer

`ArtifactRenderer` is the capability that transforms an Artifact according to an `ArtifactRenderProfile` into a concrete representation.

A renderer may be implemented as deterministic code, template-based rendering or another governed CapabilityBinding.

Possible strategies include:

- declarative layout rendering;
- templates;
- custom renderer capability.

The architecture does not require a single template engine.

Rendering the same Artifact to multiple formats does not create a new Artifact version:

```text
Artifact v3
  -> Markdown representation
  -> HTML representation
  -> DOCX representation
  -> Confluence/wiki representation
```

The Artifact remains v3 unless canonical content changes.

## Semantic visual content vs presentation

Some visual or textual structures are themselves semantic artifacts or semantic fields rather than presentation instructions.

Examples include:

- Mermaid/PlantUML source used as a governed architecture model;
- BPMN XML/model;
- C4 model;
- OpenAPI;
- Gherkin scenarios.

In these cases the semantic model belongs to the ArtifactContract/payload and the renderer may produce SVG, PNG, Markdown embed or another human representation.

The distinction is: presentation answers how canonical content is shown; semantic model answers what the governed artifact means.

## ArtifactPublication

`ArtifactPublication` records publication of a rendered Artifact representation to an external destination.

Publication is separate from both ArtifactContract and rendering.

Conceptually it may preserve:

- artifact ref/version;
- render profile ref/version;
- renderer/capability binding ref;
- target format;
- destination type;
- destination location/ref;
- publication timestamp;
- actor/execution;
- checksum of rendered representation;
- publication result/status.

Examples:

```text
Artifact
  -> RenderProfile: technical-spec-markdown@2
  -> ArtifactRenderer
  -> technical-spec.md
  -> ArtifactPublication: repository docs/
```

or:

```text
Artifact
  -> RenderProfile: functional-spec-confluence@3
  -> ArtifactRenderer
  -> Confluence representation
  -> ArtifactPublication: target space/page
```

Publication does not mutate canonical Artifact content.

## Multiple views of one Artifact

One canonical Artifact may be rendered differently for different audiences without duplicating its semantics.

```text
FunctionalSpecification
        |
        +-> Product/PO view
        +-> Technical view
        +-> QA view
```

This is presentation/projection, not creation of three independent canonical specifications.

## Artifact configuration capability and UX Integration

Artifact configuration is a domain capability, not a responsibility that must be hardcoded into a UX agent.

AgentsOrch may expose capabilities such as:

- `configure-artifact-contract`;
- `configure-artifact-render-profile`;
- `preview-artifact-rendering`;
- `validate-artifact-configuration`;
- `publish-artifact`.

A host-specific `UXIntegration` may expose these capabilities through a Codex skill, Copilot agent, Gemini integration, CLI or another UX surface. For example, a user may ask the AgentsOrch UX Integration to create or refine the organization's `FunctionalSpecification` layout, tables and wiki conventions.

The separation is:

```text
UXIntegration
  -> interprets user configuration intent
  -> invokes governed artifact-configuration capability

Artifact configuration capability
  -> reads/writes versioned AgentsOrch configuration
  -> validates contracts/render profiles
  -> previews or tests rendering
```

The UX Integration remains thin. It does not become the owner of ArtifactContracts, RenderProfiles or organizational policy.

A specialized Artifact Configuration agent/skill may exist, but it is a reusable CapabilityBinding invoked through the UX layer/runtime rather than a new core architectural primitive.

## Renderers and round-trip behavior

A rendered Markdown/HTML/DOCX/wiki document is a projection, not canonical state.

Manual edits to a rendered representation must not silently mutate the canonical Artifact.

Future round-trip support, if introduced, must be an explicit import followed by validation and creation of a new Artifact version.

## Partial artifacts

An Artifact may exist in `proposed` state while incomplete during execution.

Incomplete/proposed Artifacts cannot become `approved` without satisfying the applicable contract, validation and gates.

## Separation from other concepts

The following remain separate entities:

- GateEvaluation
- ValidationReport
- Approval
- ExecutionResult
- ArtifactRenderProfile
- ArtifactPublication

An Approval may reference an Artifact, but is not embedded as a simple `approved_by` field because approval has its own actor, time, scope, policy and audit lifecycle.

An ExecutionResult may produce Artifact candidates, but is not itself an Artifact by default.

## ArtifactContract and ContextNeed

ArtifactContract may declare semantic requirements that contribute to ContextNeed derivation.

For example, an `ImplementationUnitContext` may require knowledge about:

- affected contracts;
- existing patterns;
- tests;
- dependencies.

At runtime, if dependencies are not sufficiently known, ContextNeed may be derived for that missing knowledge.

ArtifactContract declares what valid knowledge/products require. ContextNeed determines what is still missing in the concrete execution.

## Ownership boundaries

ArtifactContract defines what a valid Artifact is.

StageDefinition defines when, why and under which role an Artifact is expected.

LifecycleDefinition defines the consequences and transitions after validation/gates.

ArtifactRenderProfile defines how canonical Artifact content is presented.

ArtifactRenderer performs the transformation into a concrete representation.

ArtifactPublication records distribution/publication to an external destination.

UXIntegration may help users configure these concerns but does not own them.

ArtifactContract does not define:

- executor;
- model;
- agent;
- stage transition;
- producing role;
- retry/correction limit;
- presentation layout;
- publication destination.

## Field-level provenance

Field-level provenance may be supported where individual fields or claims require their own evidence traceability.

It is not mandatory for every field in every Artifact in v1. This avoids turning the model into a general graph/RDF system before the need is demonstrated.

## Invariants

1. ArtifactContract is definition; Artifact is instance.
2. Contract version and Artifact version are independent.
3. Artifacts are immutable per version.
4. Revision creates a new version and `supersedes` the previous one.
5. `validated` is distinct from `approved`.
6. ValidationReport is first-class.
7. Validation is deterministic whenever possible.
8. Model evaluation is complementary, not a universal validator.
9. Correction-attempt policy is not owned by ArtifactContract.
10. Artifact relations are typed.
11. ProducedArtifacts require structured provenance.
12. Human, script, external system, agent or executor may produce an Artifact.
13. SourceArtifact preserves original source and provenance.
14. Derived extraction never silently replaces its SourceArtifact.
15. `ImplementationUnitContext` is the canonical technical handoff artifact; repository is a locator/boundary when applicable, not the universal unit assumption.
16. `BddSpecification` is first-class and may be referenced by `ImplementationUnitContext`, Developer and QA.
17. Artifact presentation is separate from Artifact semantics.
18. ArtifactRenderProfile is versioned and organization-configurable.
19. ArtifactRenderer is a capability and may use declarative, template or custom strategies.
20. Rendering does not change Artifact version.
21. ArtifactPublication is separate from rendering and canonical Artifact state.
22. Markdown/HTML/DOCX/wiki representations are not canonical state.
23. Proposed Artifacts may be partial; approved Artifacts may not violate their contract.
24. Gate, Approval, ValidationReport and ExecutionResult remain separate from Artifact.
25. ArtifactContract defines validity, not producer identity.
26. StageDefinition defines when/by whom an Artifact is expected.
27. LifecycleDefinition defines transition consequences.
28. ArtifactContract is independent of model/executor.
29. ArtifactContract may contribute to ContextNeed derivation.
30. Field-level provenance is supported selectively rather than universally required.
31. Artifact configuration may be exposed through UXIntegration, but ownership remains in versioned governed configuration/capabilities.
32. A specialized artifact-configuration agent/skill is a CapabilityBinding, not a new core primitive.
