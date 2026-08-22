# Slice 03 CanonicalDemandState v6

CanonicalDemandState v6 is the explicit native successor required to persist
first-class ImplementationUnits without weakening or reinterpreting v5.

It preserves every v5 field and nested contract and adds:

- an immutable `implementation_unit_sets` activation registry for every set that
  has ever become canonical in the Demand;
- a deterministic current `implementation_unit_set_ref` and exact member set;
- canonical ImplementationUnit mappings with Demand identity, semantic scope,
  optional repository location, informational relationships, approved
  TechnicalDiscovery/set provenance, and checksum.

Identification and activation are separate facts. Identification may materialize
a complete or partial future set without changing current applicability. The
`implementation-unit-set.activated` event is accepted only after exact member,
provenance, relationship, and checksum validation; its immutable activation
record is then added to `implementation_unit_sets` and the current pointer/member
fields switch together.

The activation registry is canonical state, not an event-store side lookup. The
pure reducer can therefore reject late membership or semantic mutation for both
current and historical activated sets from `state N + event` alone. Historical
activation records remain replayable even after a later set becomes current.

These semantics complete the v6 contract introduced by Slice 03; they do not
require a v7 shape because v6 has not been released independently of this Slice.
Versions 1–5 remain frozen and readable. A v5 Demand is promoted only by an
explicit persisted migration event; replay never infers v6 from fan-out
configuration or runtime objects.
