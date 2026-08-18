# Frozen v1 contract schemas

These JSON Schema 2020-12 files freeze the minimum interoperable shape for Slice 0. They are implementation contracts, not runtime code and not organization policy.

Core/meta contracts:

- `LifecycleDefinition`, `StageDefinition`, `RoleProfile`, `ArtifactContract`, `GateDefinition`, `ExecutionPolicy`, `CapabilityBinding`;
- `CanonicalDemandState`, `ContextNeed`, `ExecutionContextEnvelope`, `GateEvaluation`.

Concrete artifact payload schemas remain in the organization-owned [new-project-v1 reference pack](../../reference-packs/new-project-v1/README.md). Adding an organization artifact type must not require a new core class.

Compatibility rules: `schema_version` is required and equals `1`; breaking shape or semantic changes require a new schema version; identifiers referenced across files are resolved and checked by the architecture-contract tests.

`CanonicalDemandState v1` remains frozen. Its reader preserves the original
projection; the current lossless successor is documented in
[v3](../v3/README.md). The historical [v2](../v2/README.md) remains readable
but is also frozen.
