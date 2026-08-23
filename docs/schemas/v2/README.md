# Public contract successors v2

Version 2 is an independent successor for each public contract that needs a
Slice 01/03 meaning which does not fit its frozen v1 shape. It is not a global
format generation. Readers keep v1 payloads readable and no v2 reader
manufactures a value that the v1 payload omitted.

The current v2 contract successors are:

- `lifecycle-definition`: explicit entry source requirements;
- `stage-definition`: exact output cardinalities and bounded correction policy;
- `role-profile`: exact organizational role version and discovery default;
- `context-need`: lossless canonical status, derivation and provenance;
- `artifact-contract`: typed traceability rules;
- `gate-evaluation`: child evaluation and aggregate diagnostic provenance;
- `execution-policy`: explicit bounded external-execution attempt policy
  (`lease_seconds`, `heartbeat_seconds`, `max_attempts`, `abandoned_action`).

ExecutionPolicy v2 does not make wall-clock lease/heartbeat state part of the
CanonicalDemandState. It only declares how the runtime coordinates uncertain
external execution. The operational attempt store is deliberately outside CDS
so deterministic replay remains independent of time and process liveness.

`canonical-demand-state.schema.json` remains the historical v2 state
projection. It is not the native lossless runtime state: Slice 0 uses v3 and
Slice 01 uses [v4](../v4/README.md). The v2
`execution-context-envelope.schema.json` remains the frozen one-output
envelope successor; Slice 01 multiple-output envelopes use
[v3](../v3/README.md).
