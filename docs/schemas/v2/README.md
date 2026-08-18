# Public contract successors v2

Version 2 is an independent successor for each public contract that needs a
Slice 01 meaning which does not fit its frozen v1 shape. It is not a global
format generation. Readers keep v1 payloads readable and no v2 reader
manufactures a value that the v1 payload omitted.

Slice 01 adds these v2 contracts:

- `lifecycle-definition`: explicit entry source requirements;
- `stage-definition`: exact output cardinalities and bounded correction policy;
- `role-profile`: exact organizational role version and discovery default;
- `context-need`: lossless canonical status, derivation and provenance;
- `artifact-contract`: typed traceability rules;
- `gate-evaluation`: child evaluation and aggregate diagnostic provenance.

`canonical-demand-state.schema.json` remains the historical v2 state
projection. It is not the native lossless runtime state: Slice 0 uses v3 and
Slice 01 uses [v4](../v4/README.md). The v2
`execution-context-envelope.schema.json` remains the frozen one-output
envelope successor; Slice 01 multiple-output envelopes use
[v3](../v3/README.md).
