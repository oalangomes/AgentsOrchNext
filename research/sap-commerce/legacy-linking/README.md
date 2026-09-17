# Legacy SAP Commerce cross-source linker

The pre-canonical SAP Commerce linker was removed from the active
`src/agentsorch` runtime when S5 introduced the governed corpus resolver seam.

Historical implementation:

- former path: `src/agentsorch/knowledge/repository/sap_commerce_linking.py`
- preserved Git blob: `019df10bd4e1f5bc4c2e5f8c1fdfa830e62f3e6e`
- role: research/reference only

## What remains useful

- exact-unique resolution as the only successful resolution mode;
- exact indexes for Spring bean/alias identity, SAP type identity, Java FQCN,
  extension identity and exact paths;
- the observation that ImpEx provider references can be compared without
  persisting their raw values;
- corpus calibration counts and unresolved/ambiguous behavior.

## What is intentionally not reused

- `sap_commerce_*` semantic metadata as canonical state;
- `SapCommerceResolvedLink` as a second relation model;
- `sap_commerce_links` / `sap_commerce_prelink` metadata;
- mutation of operational metadata to represent derived knowledge;
- chunk-count-based uniqueness.

The active S5 implementation uses the backend-neutral
`KnowledgeCorpusResolver` extension point and writes exact-unique results into
`SemanticRelationEvidence`, preserving target document/source/path provenance.

ImpEx provider references that exist only in data rows remain deferred until a
bounded transient-observation contract is justified. They are not restored as
persisted hash metadata merely to preserve the historical implementation.
