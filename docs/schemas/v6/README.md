# Slice 03 CanonicalDemandState v6

CanonicalDemandState v6 is the explicit native successor required to persist
first-class ImplementationUnits without weakening or reinterpreting v5.

It preserves every v5 field and nested contract and adds:

- a deterministic current `implementation_unit_set_ref` and exact member set;
- canonical ImplementationUnit mappings with Demand identity, semantic scope,
  optional repository location, informational relationships, approved
  TechnicalDiscovery/set provenance, and checksum.

Versions 1–5 remain frozen and readable. A v5 Demand is promoted only by an
explicit persisted migration event; replay never infers v6 from the presence of
fan-out configuration or runtime objects.
