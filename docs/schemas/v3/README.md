# CanonicalDemandState v3

Version 3 is the first lossless Slice 0 projection. It preserves Demand,
LifecycleInstance, StageInstance, Run, Execution, Artifact, validation, Gate,
Outcome, Transition and source-store references already represented by the
runtime. Demand statuses are exactly `active`, `completed`, `failed` and
`cancelled`; StageInstance statuses are exactly `pending`, `ready`, `running`,
`blocked`, `completed`, `failed` and `cancelled`.

Versions 1 and 2 remain frozen. Their readers validate the historical payload
and preserve it byte-for-byte as an explicit compatibility projection rather
than guessing a modern meaning for omitted or ambiguous fields.

The same directory also contains `execution-context-envelope.schema.json` v3:
the Slice 01 immutable envelope that carries exact RoleProfile version,
projected ContextView references, effective policy and all expected output
contracts without leaking provider or invocation details into its semantic
checksum.

The directory also freezes `context-need.schema.json` v3. It adds required,
lifecycle-owned `semantics` (`subject`, question/objective, governed scope and
satisfaction requirements) while excluding pass-specific observed evidence and
planner-inferred signals. Those dynamic inputs belong to `QueryPlanningInput`
v1. ContextNeed v2 remains readable losslessly and is never upcast by inferring
v3 semantics from opaque metadata.

`context-query-plan.schema.json` v3 preserves a narrow, lifecycle-owned
`context_need_semantic` signal provenance for deterministic
`ContextNeed.semantics.subject` anchors. It remains ungrounded and can only
participate in candidate-specific alignment; v1 and v2 plans remain readable
with their historical provenance semantics.

`execution-policy.schema.json` v3 adds a required `mutable_execution` declaration
to the complete v2 attempt/selection contract. It identifies the organization
handoff contract, its scope/change-target fields, the result change-ref field,
explicit permission for isolated parallel execution and the `proposal` result
boundary. This small addition does not configure an operational repository
profile, approval-required authority, test applicability or acceptance. Policy
v1 and v2 remain readable without inventing mutable authority.
