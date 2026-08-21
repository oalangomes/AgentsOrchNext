# Slice 03 CanonicalDemandState v6

CanonicalDemandState v6 is the explicit native successor required to persist
first-class ImplementationUnits without weakening or reinterpreting v5.

It preserves every v5 field and nested contract and adds:

- a deterministic current `implementation_unit_set_ref` and exact member set;
- canonical ImplementationUnit mappings with Demand identity, semantic scope,
  optional repository location, informational relationships, approved
  TechnicalDiscovery/set provenance, and checksum.

The two current-set fields represent only an activated set. Identification
events may materialize a complete or partial future set without changing them;
`implementation-unit-set.activated` switches both fields only after exact
member, provenance, relationship, and checksum validation. This is a semantic
clarification within the v6 contract introduced by Slice 03, not a v7 shape.

Versions 1–5 remain frozen and readable. A v5 Demand is promoted only by an
explicit persisted migration event; replay never infers v6 from the presence of
fan-out configuration or runtime objects.
