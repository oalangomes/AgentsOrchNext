# ADR 0013: ArtifactContract as a versioned governed engineering contract

## Status

Accepted.

## Context

The governed lifecycle requires outputs that survive individual executors, can be validated deterministically, can be versioned and superseded, and can be reused by later stages without relying on transcripts or prose-only handoffs.

Artifacts must therefore be treated as first-class domain objects with explicit contracts rather than as arbitrary text emitted by an agent or model.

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
- rendering to Markdown/HTML/DOCX is a separate projection concern;
- GateResult, Approval, ValidationReport and ExecutionResult remain separate entities;
- ArtifactContract may contribute semantic requirements to ContextNeed derivation;
- ArtifactContract does not define producer role, executor/model, transition or retry policy;
- field-level provenance is supported selectively rather than universally required.

`BddSpecification` is explicitly treated as a first-class Artifact. It can be referenced by `RepositoryImplementationContext`, consumed by Developer to drive automated tests and consumed by QA to validate implementation behavior and test evidence.

## Consequences

The runtime can validate outputs by schema/script/policy instead of accepting prose on trust.

Artifacts can be independently audited, rendered, reused and compared across lifecycle stages and executor choices.

The system gains end-to-end traceability chains such as requirement -> functional rule -> BDD scenario -> automated test -> QA evidence without embedding all lifecycle knowledge into one context blob.

The implementation must keep Artifact metadata/governance separate from type-specific payloads and must not make model/agent origin an assumption of the Artifact model.

## Non-goals

This ADR does not define concrete JSON schemas for each Artifact type, a general RDF/graph model, an arbitrary renderer/template language, or a universal qualitative evaluator.

Those may be introduced only when required by concrete lifecycle implementations.
