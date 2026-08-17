# ADR 0023 — `new-project-v1` closes with configurable QA and Delivery Readiness

## Status
Accepted.

## Context
The first four approved slices of `new-project-v1` cover admission/Solution Definition, Functional Design, Technical Discovery/Implementation Design and Developer/Implementation. The lifecycle still required a governed closure for quality assessment, scoped/upstream gap routing, delivery prerequisites and the terminal state.

Concrete Artifact schemas and organizational validations belong to configuration/reference packs; the core provides lifecycle, state, context, artifact, gate, execution and audit semantics.

## Decision
`new-project-v1` adds two final stages:

```text
Implementation[]
      ↓ join all
Quality Assurance
      ↓
QAAssessment
      ↓
qa-ready
      ↓
Delivery Readiness
      ↓
DeliveryReadiness
      ↓
delivery-ready
      ↓
completed
```

### Organization-owned artifacts
`QAAssessment` and `DeliveryReadiness` are `ArtifactContract`s of the reference organization pack. Their schemas, required fields, relationships, render profiles and validation rules are not universal core contracts.

### QA semantics
QA evaluates implementations against configured behavior, evidence, limitations, risks and validation policies. QA is not equivalent to running a fixed universal test suite.

The runtime never universally requires unit, integration, contract or end-to-end tests. Validation policy is organization-owned and may express required, optional or required-when-available behavior.

Validation states remain distinct:

```text
PASS
FAIL
UNAVAILABLE
NOT_APPLICABLE
```

`UNAVAILABLE` under `required_when_available` is recorded and remains visible downstream without blocking solely because the capability is absent. A validation explicitly configured as required may block when its required evidence/capability is unavailable. A waiver never rewrites missing evidence as `PASS`.

### QA routing
QA may identify scoped `implementation_gap` affecting one or more `ImplementationUnit`s, `functional_gap` requiring Functional Design revision, or `architecture_gap` requiring Solution Definition revision.

Scoped implementation gaps only reopen/recreate affected implementation work. Other completed units remain intact unless an upstream revision changes relevant inputs and impact analysis determines revalidation is required.

### QA assessment versus gate
`QAAssessment.recommendation` is not lifecycle authority. `qa-ready` remains a governed Gate; `StageOutcome` and `TransitionResolver` determine lifecycle progression.

### Delivery Readiness
`delivery-readiness` determines whether organization-configured prerequisites for lifecycle completion are satisfied. It is deliberately distinct from deployment.

Delivery Readiness may consume/check approved QA assessment, required ArtifactContracts, required approvals, required ArtifactPublications, delivery evidence, known limitations/waivers and active blockers.

Deployment, post-deployment validation and environment-specific operations may be optional capabilities or additional stages in other lifecycle configurations. They are not mandatory semantics of `new-project-v1` or AgentsOrch core.

### Publication and approval
Artifact publication may be required by organization policy, while concrete destinations remain `CapabilityBinding`s/infrastructure concerns.

Human Approval only blocks when explicitly configured. Missing approval creates `BLOCKED`/`PendingAction`; recording the approval enables gate reevaluation. `HumanInput != Approval` remains invariant.

### Terminal meaning
For the reference `new-project-v1`:

```text
completed = delivery readiness satisfied
```

`completed` means the configured lifecycle terminal was reached. It does not universally mean production deployment occurred.

### Audit and replay
Prior `QAAssessment`, `DeliveryReadiness`, GateEvaluation, waiver, approval and ArtifactPublication records remain auditable across revisions.

The end-to-end Harness must prove deterministic replay and provide causal explanation from SourceArtifact through artifacts, implementation, evidence, QA, Delivery gates and terminal transition.

## Consequences
Positive:
- first reference lifecycle is normatively complete end-to-end;
- QA can route defects to the actual responsibility level instead of always returning to Developer;
- unavailable optional validations stay visible without artificial blockers;
- organizations retain control over test/approval/publication requirements;
- lifecycle completion remains independent of vendor-specific deployment infrastructure;
- full causal/audit history is preserved through completion.

Trade-offs:
- QA and Delivery may require multiple executions/capabilities per StageInstance;
- scoped and upstream gaps require impact-aware revalidation downstream;
- organizations must explicitly define validation, approval and publication policies instead of relying on hidden defaults.

## Harness requirements
At minimum prove:
1. complete happy path reaches `completed`;
2. replay yields the same canonical state checksum;
3. single-unit and multi-unit implementation gaps route only affected units;
4. functional/architecture gaps route upstream with causal history;
5. `required_when_available` validation may remain `UNAVAILABLE` without blocking by itself;
6. required unavailable validation blocks;
7. waiver preserves original validation state;
8. required publication blocks until recorded;
9. required human approval blocks until recorded;
10. QA/Delivery revisions preserve prior records;
11. final completion can be explained from source through artifacts/evidence/gates/transitions.

## Final boundary
This ADR closes the normative design of the first end-to-end reference lifecycle. Further work should shift from adding abstractions to incremental implementation issues and Engineering Harness scenarios for the five approved slices.
