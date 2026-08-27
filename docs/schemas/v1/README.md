# Frozen v1 contract schemas

These JSON Schema 2020-12 files freeze the minimum interoperable shape for Slice 0. They are implementation contracts, not runtime code and not organization policy.

Core/meta contracts:

- `LifecycleDefinition`, `StageDefinition`, `RoleProfile`, `ArtifactContract`, `GateDefinition`, `ExecutionPolicy`, `CapabilityBinding`;
- `CanonicalDemandState`, `ContextNeed`, `ExecutionContextEnvelope`, `GateEvaluation`.

Issue #3 P1 contracts introduced at v1:

- `QueryPlanningInput` and `ContextQueryPlan` keep pass-specific planning state
  and typed signal grounding outside canonical `ContextNeed`;
- `InferenceRequest`, `InferenceResult`, `InferenceValidationOutcome` and
  `InferenceAuditFacts` define Internal Inference boundaries without
  implementing execution, persistence or replay behavior.

`ContextNeed` v3 is indexed separately in
[`../v3/README.md`](../v3/README.md); its v1 and v2 historical shapes remain
frozen.

Concrete artifact payload schemas remain in the organization-owned [new-project-v1 reference pack](../../reference-packs/new-project-v1/README.md). Adding an organization artifact type must not require a new core class.

Compatibility rules: `schema_version` is required and equals `1`; breaking shape or semantic changes require a new schema version; identifiers referenced across files are resolved and checked by the architecture-contract tests.
