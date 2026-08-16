# ArtifactContract

## Definition

`ArtifactContract` is the declarative, versioned and executor-independent definition of the structure, semantics, provenance, relations and validity criteria of an Artifact type.

`ArtifactContract` is a definition. `Artifact` is an instance.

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
  "from": "repository-context-A@2",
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

`RepositoryImplementationContext` may reference a BddSpecification, but does not own or embed it as its canonical representation.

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

The original source is preserved with source, revision and checksum metadata.

If AgentsOrch produces a structured extraction from a SourceArtifact, the extraction is a derived Artifact and must reference the original. The extraction never silently replaces the authoritative source.

## Renderers

Rendering is separate from ArtifactContract.

```text
ArtifactContract
      -> Artifact
          -> ArtifactRenderer
              -> Markdown
              -> HTML
              -> DOCX
              -> other representations
```

A rendered Markdown document is a projection, not canonical state.

Manual edits to a rendered representation must not silently mutate the canonical Artifact. Future round-trip support, if introduced, must be an explicit import followed by validation and a new Artifact version.

## Partial artifacts

An Artifact may exist in `proposed` state while incomplete during execution.

Incomplete/proposed Artifacts cannot become `approved` without satisfying the applicable contract, validation and gates.

## Separation from other concepts

The following remain separate entities:

- GateResult
- ValidationReport
- Approval
- ExecutionResult

An Approval may reference an Artifact, but is not embedded as a simple `approved_by` field because approval has its own actor, time, scope, policy and audit lifecycle.

An ExecutionResult may produce Artifact candidates, but is not itself an Artifact by default.

## ArtifactContract and ContextNeed

ArtifactContract may declare semantic requirements that contribute to ContextNeed derivation.

For example, a `RepositoryImplementationContext` may require knowledge about:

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

ArtifactContract does not define:

- executor;
- model;
- agent;
- stage transition;
- producing role;
- retry/correction limit.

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
15. Renderer is separate from ArtifactContract.
16. Markdown/HTML/DOCX representations are not canonical state.
17. Proposed Artifacts may be partial; approved Artifacts may not violate their contract.
18. Gate, Approval, ValidationReport and ExecutionResult remain separate from Artifact.
19. ArtifactContract defines validity, not producer identity.
20. StageDefinition defines when/by whom an Artifact is expected.
21. LifecycleDefinition defines transition consequences.
22. ArtifactContract is independent of model/executor.
23. ArtifactContract may contribute to ContextNeed derivation.
24. Field-level provenance is supported selectively rather than universally required.
