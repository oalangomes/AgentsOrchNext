# ExecutionContextEnvelope

## Definition

`ExecutionContextEnvelope` is the immutable, executor-independent and auditable
contract for one concrete lifecycle-native `Execution`. It describes the
authorized work, governed inputs, effective context, effective permissions,
allowed capabilities, expected outputs, completion criteria, gap protocol and
provenance required for that execution.

ADR 0028 partially refines this boundary only for non-lifecycle Internal
Inference:

```text
Lifecycle-native:
ExecutionContextEnvelope
  -> Execution
  -> ExecutionResult

Internal inference:
InferenceRequest
  -> Execution
  -> InferenceResult
```

Both paths reuse the same Execution identity, runtime and Receipt mechanics.
`InferenceRequest` never replaces `ExecutionContextEnvelope` for
lifecycle-native work. `InferenceResult` never replaces `ExecutionResult` for
lifecycle-native work.

`ContextView` and `ExecutionContextEnvelope` are intentionally distinct:

```text
ContextView
= what the execution needs to know

ExecutionContextEnvelope
= what it needs to know
+ what it must do
+ on what scope
+ under which effective permissions and constraints
+ what it may request
+ what it must produce
```

## Scope and cardinality

The envelope belongs to one `Execution`, not to the whole Demand or Stage.

A `StageInstance` may create multiple executions, each with its own envelope:

```text
StageInstance
  -> Execution A -> Envelope A
  -> Execution B -> Envelope B
  -> Execution C -> Envelope C
```

`StageDefinition` describes what a governed phase must achieve.
`ExecutionContextEnvelope` describes the concrete work authorized for one
lifecycle-native execution that contributes to that phase.

## Composition

Conceptually, an envelope is composed from:

```text
Demand identity
+ LifecycleInstance
+ StageInstance
+ RoleProfile
+ Work objective
+ ImplementationUnit, when applicable
+ Input Artifact refs
+ ContextView
+ Effective permissions
+ Effective execution constraints
+ Capability grants
+ Expected output contracts
+ Completion criteria
+ Gap protocol
+ Provenance
= ExecutionContextEnvelope
```

A conceptual representation may include:

```json
{
  "schema_version": 1,
  "id": "env-123",
  "demand_ref": "DEM-123",
  "lifecycle_instance_ref": "new-project:DEM-123",
  "stage_instance_ref": "implementation/backend",
  "role_profile_ref": "developer@2",
  "base_state": {
    "version": 42,
    "checksum": "..."
  },
  "work": {
    "objective": "...",
    "implementation_unit_ref": "checkout-api",
    "scope": {}
  },
  "inputs": {
    "artifact_refs": [
      "implementation-unit-context@3",
      "bdd-specification@2"
    ]
  },
  "context": {
    "view_ref": "context-view-88",
    "checksum": "...",
    "source_state_version": 42
  },
  "permissions": {},
  "context_access": {},
  "capability_grants": [],
  "expected_outputs": [],
  "completion_criteria": [],
  "gap_protocol": {},
  "provenance": {},
  "checksum": "..."
}
```

This is a semantic model, not the final schema.

## Context readiness before execution

An executable envelope is created only after context requirements are governed:

```text
ContextNeed[]
  -> durable query plans
  -> resolution
  -> durable report + read-back verification
  -> required needs satisfied or explicitly waived
  -> projection
  -> post-projection satisfaction and required coverage preserved
  -> valid ContextView
  -> ExecutionContextEnvelope
```

Required unresolved ContextNeeds must not be silently delegated to an executor with the expectation that it will rediscover missing context outside policy.

## Immutability

Once an Execution starts, its envelope is immutable.

If relevant context, input artifacts, human input, permissions, scope or objectives change, a new Execution receives a new envelope.

A pure infrastructure retry may reuse the same envelope when nothing semantically changed. A correction execution after a ValidationReport is not a pure retry and should normally receive a new envelope because its objective and governed inputs changed.

Envelope identity uses `schema_version`, stable identity and checksum. The architecture does not require mutable envelope revisions for one Execution.

## Base state binding and concurrency

Every envelope binds to the CanonicalDemandState version and checksum from which it was composed.

An ExecutionResult therefore carries enough provenance to be validated against the base state used by the execution.

If the Demand has advanced concurrently, runtime policy determines whether the result is still compatible, requires revalidation or is stale. Results are never applied blindly merely because the executor succeeded.

## Work objective

The concrete objective belongs to the envelope, not to RoleProfile or ContextView.

Examples:

```text
Implement retention-policy support in checkout-api using the approved ImplementationUnitContext.
```

RoleProfile provides stable function behavior. StageDefinition provides lifecycle expectations. The envelope specializes them for one execution.

## Scope and ImplementationUnit

When implementation work is scoped to an `ImplementationUnit`, the envelope references that unit and its approved technical handoff artifacts.

The envelope may carry effective execution scope such as target repository/revision and allowed change boundaries without duplicating the complete `ImplementationUnitContext` payload.

## Governed inputs

Input artifacts are referenced by exact identity/version so execution provenance remains reproducible.

Examples:

- `ImplementationUnitContext@3`;
- `BddSpecification@2`;
- `FunctionalSpecification@4`.

The envelope may serialize required data for transport, but canonical identity remains the governed Artifact reference.

## ContextView transport

Semantically, the envelope references the `ContextView` used by the execution.

Adapters or host integrations may materialize the ContextView inline for transport to a concrete executor. Inline transport does not make ContextView lifecycle policy or canonical Demand state.

## Effective permissions

Executors should receive resolved permissions rather than the full policy hierarchy.

```text
Organization Policy
  -> Lifecycle Policy
  -> Stage Policy
  -> RoleProfile defaults
  -> Policy resolution
  -> Effective permissions
  -> Envelope
```

Examples of effective permissions include:

- workspace write allowed/denied;
- allowed write paths;
- network allowed/denied;
- command/tool categories allowed;
- repository/source access boundaries.

The envelope contains the effective decision. Audit/Receipt data may preserve the policy provenance that explains why a permission was resolved that way.

Lifecycle routing, transition rules, global loop limits and other runtime-owned policies are not dumped into the envelope unless an executor must know an effective constraint derived from them.

## Context access mode

The envelope carries the effective context-discovery mode for that execution, derived from RoleProfile defaults and higher-level restrictions.

Initial semantic modes remain:

```text
none
restricted
guided
exploratory
```

An executor should not receive unrestricted direct access to infrastructure merely because discovery is allowed. Additional discovery should preferably remain governed through AgentsOrch capabilities so ContextNeed, query provenance, authority, trust, coverage and policy remain observable.

## Capability grants

The envelope may grant semantic capabilities such as:

```text
inspect-targeted-source
request-context
run-tests
build-project
code-editing
```

A capability grant does not necessarily expose the concrete implementation.

```text
Envelope -> Capability grant
Runtime/Adapter -> CapabilityBinding
```

This preserves executor/tool independence.

## Expected outputs

The envelope distinguishes governed Artifact outputs from operational ExecutionResult data.

An Artifact output references an `ArtifactContract`, for example:

```text
functional-specification@2
implementation-unit-context@1
```

Operational data such as files changed, commands executed, tests, usage, errors and executor metadata belongs to `ExecutionResult`/Receipt unless explicitly modeled as a governed Artifact.

When an Artifact is expected, the envelope asks for canonical semantic content. Markdown, tables, wiki layout or other presentation conventions remain governed by `ArtifactRenderProfile` and `ArtifactRenderer`.

## Completion criteria

Completion criteria tell the executor what must be delivered for its work to be considered complete from the execution contract perspective.

Examples:

- required Artifact candidate produced;
- required tests executed;
- no known gap hidden in free-form prose;
- required structured result fields present.

`CompletionCriteria != Gate`.

The executor may report that it completed its contract, but only validation, Gates and lifecycle policy determine Stage completion and Transition.

## Gap protocol

The envelope tells the executor which structured gaps/blockers it may raise and what data must accompany them.

Example:

```json
{
  "gap": {
    "type": "context_gap",
    "subject": "mapper-selection",
    "reason": "...",
    "needed": "..."
  }
}
```

The executor reports the gap. It does not decide the lifecycle destination. `LifecycleDefinition` and runtime policy route the consequence.

## Known context limitations and waivers

Optional unresolved ContextNeeds and explicitly waived required ContextNeeds remain visible to the execution.

A waiver must preserve the Decision/Approval/assumption that authorized continuation and must never be represented as if the missing information had been discovered.

## Human input

Governed `HumanInput` normally enters context through state/evidence/artifact resolution and is projected into ContextView as appropriate. The envelope does not contain an unstructured conversation transcript merely because a human contributed information.

## Secrets and credentials

Secrets must not be embedded in plaintext envelope content.

The envelope may reference credential handles, secret identifiers or environment bindings that the execution runtime resolves securely.

## Executor independence

The semantic envelope does not bind to a concrete executor, model or provider-specific option.

It may require semantic capabilities, but executor selection, model selection, reasoning effort and CLI-specific options belong to execution selection/binding/invocation.

```text
ExecutionContextEnvelope
  -> execution selection/binding
  -> Adapter
  -> Codex | Copilot | Gemini | other executor
```

Adapters translate the same semantic contract into executor-specific prompts, stdin, argv, environment, flags and tool permissions.

## UX integrations

A host-specific `UXIntegration` or governed skill/agent may provide a native representation of the envelope to the host, but it must not redefine lifecycle semantics, canonical state or policy.

## Result application

The result is not automatically canonical merely because it matches an envelope.

```text
ExecutionContextEnvelope
  -> Executor
  -> ExecutionResult
  -> proposed Artifact/Gap/Evidence/etc.
  -> validation/policy/gates
  -> Domain Events
  -> CanonicalDemandState vN+1
```

## Envelope and Receipt

The envelope is the pre-execution contract. The Receipt is post-execution proof.

```text
Envelope
  checksum: ABC

Execution

Receipt
  envelope_checksum: ABC
  executor/model/options
  timestamps
  result metadata
  state/context provenance
```

This allows audit of what was authorized versus what actually happened.

The concrete `Execution` identity is allocated before Envelope creation. The
immutable Envelope is bound to that identity and persisted before executor
invocation; the post-execution Receipt and ExecutionResult references use the
same identity. Result content never retroactively determines the identity.

Slice 0 serializes only the Envelope semantics it actually materializes. It
does not claim a RoleProfile, ContextView or execution policy exists when those
foundations have not been implemented.

## Persistence boundary

The complete envelope does not need to be embedded inside every CanonicalDemandState snapshot. State may hold operational references while envelope/receipt records remain separately addressable.

## Determinism and checksum

Given the same governed semantic inputs, the canonical envelope payload should be reproducible.

Checksum computation should exclude non-semantic volatile metadata such as generation timestamps or random identifiers when those would prevent meaningful comparison. Identity metadata and canonical payload can therefore be separated for hashing/audit purposes.

`run_id` is correlation/audit metadata. A different Run may have a different
operational envelope identity, but it must not alone change the semantic
checksum when the governed work inputs are unchanged.

In the Slice 0 aggregate, `base_state_version` is the governed semantic state
version. The append-only event stream has an independent `event_sequence`; a
`run.started` or `run.resumed` event advances that sequence and audit refs but
does not make an unchanged Envelope stale. Stale detection compares the
current semantic checksum with `base_state_checksum`.

### Mutable execution: Envelope v5

The v4 schema does not represent mutable source coordinates losslessly. Native
mutable executions use the next per-contract version, v5, adding required
`scope_ref`, `source_ref`, `workspace_ref`, `base_revision`, `read_scope` and
`write_scope`, plus nullable `isolation_ref`. They are canonical fields, not
an unversioned extension in provenance. No universal ExecutionWorkspace is
introduced. ImplementationUnit and organization Artifact payloads are unchanged.

The runtime resolves source/workspace identity and revision before composing the
envelope, under an adapter-owned resource lock. A string supplied by an executor
does not establish resource identity or isolation. Read/write scope is enforced
by the mutable capability boundary, in addition to effective permissions and
capability grants. The local deterministic adapter supports exact relative paths
and explicit recursive `directory/**` scopes; `**` explicitly denotes the whole
read scope. Empty scopes grant nothing. It refuses symlinks, hardlinked files,
special files and traversal; descriptor-relative no-follow IO pins the actual
resource through each write. Other source adapters must provide equivalent proofs.

v5 hashes StageInstance/scope, exact governed input refs, ContextView checksum,
source/workspace/base/isolation, effective permissions, read/write scopes,
grants, objective, role/version, expected contracts, constraints, completion
criteria and effective policy provenance. Set-valued grants/scopes are sorted
for hashing without changing their lossless serialized representation.

Run/Execution/Envelope IDs, generated timestamps, attempt refs and other arbitrary
correlation metadata do not participate. The base aggregate state version/checksum
and ContextView locator remain audit bindings; the governed execution inputs and
ContextView content checksum determine v5 semantic identity. Relevant current
stage/input/context checks fence source operations and result recording. This
does not introduce 04B acceptance classifications or validation policy.

Only governed `role_profile_ref`, `policy_ref`, `decision_refs` and
`effective_policy_checksum` provenance fields participate in the v5 hash.
Concrete binding selection and model/CLI options remain outside the envelope.
The v5 canonical reader verifies the semantic checksum. Its permission/provenance
objects are deeply immutable, and transport serialization produces detached JSON.
v1 compatibility projection and native v2/v3/v4 readers retain their historical
payloads and checksums; they are never assigned invented mutable coordinates.

The first mutable runtime boundary (Slice 04A) persists operational result facts
and a schema-valid Artifact **proposal**, then stops. Schema admission does not
emit an Artifact validation/approval lifecycle event. Execution metadata records
the envelope version so recovery observes the same proposal-only boundary using
the accepted result, without opening source or invoking an executor. Pure replay
only reconstructs persisted facts.

## Migration from current ContextView

The bootstrap `ContextView` currently carries execution-oriented fields such as objective, repository, instructions, constraints and expected outputs in addition to projected knowledge.

Evolution is incremental:

```text
Current ContextView
  objective
  repository
  instructions
  constraints
  expected_outputs
  knowledge/evidence

        -> evolve ->

ContextView
  knowledge/evidence
  state projection
  context limitations
  provenance

ExecutionContextEnvelope
  objective
  scope
  RoleProfile guidance
  permissions
  effective constraints
  expected outputs
  completion criteria
  gap protocol
  ContextView ref
```

Compatibility duplication may exist temporarily during migration, but the new semantic ownership belongs to the envelope.

## Invariants

1. ExecutionContextEnvelope belongs to one lifecycle-native Execution.
2. A StageInstance may create multiple envelopes through multiple
   lifecycle-native Executions.
3. Envelope is immutable once execution starts.
4. Semantic changes create a new lifecycle-native Execution/envelope; pure
   infrastructure retry may reuse the same envelope.
5. ContextView and Envelope are distinct contracts.
6. Required ContextNeeds must be satisfied or explicitly waived before runnable execution.
7. Envelope binds to exact CanonicalDemandState version/checksum.
8. Governed input Artifacts are referenced by exact version.
9. Effective permissions are resolved before reaching the executor.
10. Policy hierarchy remains runtime-owned; executor receives only relevant effective constraints.
11. Context access mode is explicit and governed.
12. Capability grant is distinct from CapabilityBinding.
13. Expected Artifact outputs reference ArtifactContracts and canonical semantic content.
14. Artifact presentation remains outside the envelope output contract unless presentation itself is the explicit execution objective.
15. CompletionCriteria is distinct from Gate.
16. Gap protocol permits structured reporting but not lifecycle routing by executor.
17. Optional context limitations and required waivers remain visible.
18. HumanInput does not require transcript injection.
19. Secrets are referenced through secure handles/bindings, not plaintext.
20. Executor/model/provider-specific options are outside the semantic envelope.
21. Adapter translates the envelope to concrete invocation semantics.
22. ExecutionResult does not automatically mutate CanonicalDemandState.
23. Envelope checksum is recorded by Receipt.
24. Complete envelopes need not be embedded in CanonicalDemandState snapshots.
25. Canonical envelope payload should be reproducible from the same governed inputs.
26. Current ContextView execution-oriented fields migrate incrementally to the envelope instead of through a big-bang rewrite.
27. Non-lifecycle Internal Inference uses
    `InferenceRequest -> Execution -> InferenceResult` under ADR 0028 while
    reusing the same Execution identity/runtime/Receipt mechanics.
28. `InferenceRequest` and `InferenceResult` never replace
    `ExecutionContextEnvelope` and `ExecutionResult` for lifecycle-native work.

## Short definition

> `ExecutionContextEnvelope` is the immutable, executor-independent snapshot of one lifecycle-native Execution contract, combining objective, scope, governed inputs, ContextView, effective permissions, authorized capabilities, expected outputs, completion criteria, gap protocol and provenance without transferring lifecycle or canonical-state authority to the executor.
