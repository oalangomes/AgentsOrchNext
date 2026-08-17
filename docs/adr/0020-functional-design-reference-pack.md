# ADR 0020 — Functional Design and BDD belong to the reference organization pack

## Status

Accepted

## Context

The `new-project-v1` reference lifecycle needs a Functional Design slice before Technical Discovery. The slice must prove functional specification, BDD, traceability, correction behavior and an upstream lifecycle loop without turning those artifacts into universal AgentsOrch domain classes.

## Decision

`FunctionalSpecification` and `BddSpecification` are ArtifactContracts owned by the reference organization pack used to prove `new-project-v1`.

Their schemas, field taxonomy, traceability IDs and presentation conventions are organization configuration, not core runtime semantics.

The reference lifecycle uses a `functional-design` Stage with RoleProfile `functional`, organization-owned `ExecutionPolicy`, configurable input/output ArtifactContract refs and a composite `functional-ready` Gate.

BDD remains a separate Artifact in this reference pack because it is independently useful to downstream Developer and QA work. The core does not require Gherkin or `.feature` files; BDD representation remains configurable.

Functional Design must not silently invent missing behavior. Missing existing knowledge is represented through `ContextNeed`; a new organizational choice is represented through `Decision`/PendingAction; gaps remain explicit.

Artifact correction is a bounded local loop. An `architecture_gap` may produce a lifecycle transition back to Solution Definition, creating new Artifact and StageInstance versions rather than rolling state back.

## Consequences

- organizations may replace, reshape or omit FunctionalSpecification/BddSpecification;
- the core remains artifact-type agnostic;
- the reference pack proves traceability from upstream requirements/breakdown to functional rules and BDD scenarios;
- one StageInstance may produce multiple Artifacts;
- Stage-per-Artifact is not a runtime requirement;
- correction loops and lifecycle loops remain distinct;
- the Engineering Harness must prove happy path, invalid artifact correction, unresolved ContextNeed blocking, behavior ambiguity handling, upstream architecture loop, traceability validation and deterministic replay.

## Rejected alternatives

### Hardcode FunctionalSpecification/BddSpecification in the core

Rejected because artifact vocabulary and schemas belong to the organization.

### Treat BDD as mandatory Gherkin

Rejected because Gherkin is one valid representation, not the universal semantic contract.

### Split FunctionalSpecification and BDD into mandatory separate stages

Rejected because a Stage may legitimately produce multiple Artifacts; organizations remain free to configure separate stages/executions if desired.

### Let the executor invent undefined edge-case behavior

Rejected because this destroys provenance and governance. Missing knowledge or choices must remain explicit.
