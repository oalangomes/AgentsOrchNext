# Canonical schemas v5

Version 5 is introduced by New Project Slice 02 only where Slice 01 contracts
cannot represent the required semantics losslessly.

## CanonicalDemandState v5

`canonical-demand-state.schema.json` preserves the governed semantics of v4 and
adds the operational facts required by the Functional Design upstream-loop
slice:

- first-class Gap refs with open/resolved status and canonical checksums;
- governed Decision refs distinct from HumanInput and PendingAction;
- transition-use counters for bounded lifecycle loops;
- StageInstance v2 lineage/current-applicability facts;
- Artifact revision/supersession/current-applicability facts.

The state schema version is an explicit Demand event fact. Replay must not infer
CanonicalDemandState version from LifecycleDefinition version.

## Related per-contract versions

`execution-context-envelope.schema.json` v5 adds the explicit mutable source,
workspace, revision, scope and isolation fields required by Slice 04A. It also
defines the new semantic checksum projection documented in
`../../execution-context-envelope.md`. Envelope v1-v4 meanings and readers are
unchanged. This per-contract evolution does not advance CanonicalDemandState.

Slice 02 also introduces independent versions for the contracts whose semantics
changed:

- StageDefinition v4: outcome-specific gate refs;
- GateDefinition v2: generic Gap evaluation;
- TransitionDefinition v2: bounded-loop policy and scope strategy;
- LifecycleDefinition v3: transitions capable of carrying the v2 loop policy;
- StageInstance v2: explicit scope and revisit lineage;
- Gap v1: first-class governed gap.

These are per-contract versions, not a requirement that every canonical schema
advance to v5. Existing v1-v4 readers remain supported according to their
individual compatibility contracts.

## Replay validation

The Slice 02 Engineering Harness verifies deterministic replay of StageInstance
lineage, Artifact revisions/supersession, transition and correction counters,
Gap open/resolved state and Decision/PendingAction refs. Gap status changes
recompute their canonical checksum, and replay performs no executor/provider or
human-action side effects.

## Slice boundary

Slice 02 may execute/revisit Solution Definition and Functional Design. It stops
when a successful Functional Design transition releases Technical Discovery as
`READY`; Technical Discovery execution belongs to the next slice.

## LifecycleDefinition v5

`lifecycle-definition.schema.json` v5 retains all v4 reference configuration
fields and accepts TransitionDefinition v4 `affected_scopes` routes alongside
legacy transition versions. This is independent of CanonicalDemandState v7,
which already represents Gap scopes, transition use counters, stage lineage,
configured validation results and artifact revisions without new state fields.
