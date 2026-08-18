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
