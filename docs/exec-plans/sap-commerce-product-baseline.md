# Exec plan — SAP Commerce Product Baseline

status: deferred; research retained
branch: feat/sap-commerce-knowledge-pack
owner: architecture / future implementation

## Goal

Represent an installed or otherwise authorized SAP Commerce product distribution as a shared, versioned knowledge source that can participate in canonical context resolution without being copied into each project repository.

Product Baseline remains useful, but it is **not part of the active SAP Commerce knowledge-pack runtime in S0-S5**.

## Current decision

The experimental provider was removed from `src/agentsorch/**` during S5 validation because it depended on source-identity fields that are not part of the current generic `MaterializedRepository` contract.

The reusable research is preserved under:

```text
research/sap-commerce/product-baseline/README.md
```

Historical implementation remains recoverable from Git history; the last active provider blob is recorded in that research note.

This is a deliberate architectural defer, not a rejection of Product Baseline.

## Why it is deferred

The current repository source contract models a materialized source with generic acquisition identity:

```text
workspace
repository
branch
revision
provider
source_ref
```

The experimental Product Baseline implementation attempted to add additional source identity directly around that contract, including product-version revision schemes and distribution checksums.

Those concerns are potentially reusable beyond SAP Commerce. Promoting them only to support SAP would leak a domain-specific need into a generic source-acquisition boundary before the broader authority model is designed.

The future capability should therefore start from a backend/domain-neutral source-authority contract rather than a SAP-specific extension to `MaterializedRepository`.

## Preserved architectural intent

A future Product Baseline should retain these principles:

- acquisition is a source-provider responsibility, not an indexer responsibility;
- the distribution is read-only from the AgentsOrch point of view;
- product/version identity must be explicit and auditable;
- version text alone is insufficient if the underlying admitted source corpus can differ;
- `hybris/bin/custom/**` is not part of the shared SAP product baseline;
- source scope and symlink/traversal boundaries fail closed;
- Product Baseline is a separate authority/source corpus, not metadata injected into project documents;
- project custom sources and product sources keep independent provenance;
- missing targets are not classified as SAP product merely because they are absent from the project corpus;
- the existing canonical SAP semantic extractors should be reused where their source shapes apply;
- exact cross-source resolution remains governed by canonical evidence and exact-unique rules;
- Projection v3 and search backends remain domain-neutral;
- no extension-pack membership is inferred from path/name alone.

## Relationship to S5

S5 resolves only against canonical sources actually present in the resolver input.

Therefore:

```text
project corpus only
        -> custom declaration present      -> exact-unique may resolve
        -> target absent                    -> unresolved
        -> multiple declarations            -> ambiguous / unresolved
```

The resolver must **not** reinterpret an absent target as proof that the target belongs to SAP product code.

When a governed Product Baseline source exists in the future, its canonical documents may become an additional trusted corpus available to a higher-level resolver/context flow. That future composition must preserve authority and provenance rather than flattening product and custom sources together implicitly.

## Reusable research

The quarantined prototype demonstrated useful implementation ideas that may be ported behind a generic source-authority contract:

- explicit SAP Commerce version as provider input;
- local/read-only materialization;
- exclusion of `hybris/bin/custom/**` from product authority;
- checksum over admitted product source files;
- fail-closed symlink and source-scope checks;
- deterministic product source references.

These are research findings, not current runtime contracts.

## Not current product state

The active branch does **not** currently claim:

- a builtin `sap-commerce-product` runtime provider;
- `revision_scheme` or `source_checksum` fields on `MaterializedRepository`;
- a SAP Product Baseline repository indexer;
- SAP-specific product-baseline metadata on `KnowledgeDocument`;
- a Product Baseline Solr schema/projection;
- Product Baseline orchestration through the multi-repository registry;
- Product Baseline acceptance tests as passing product evidence.

Historical documents or commits that contain those shapes should be treated as research, not canonical architecture.

## Future prerequisite

Before Product Baseline returns to runtime, define and validate a generic authority/source identity capability that can answer, without SAP-specific leakage:

```text
What source was materialized?
How is its revision/snapshot identity established?
What authoritative scope does it cover?
What corpus checksum or immutable identity proves currentness?
How does provenance survive into canonical knowledge?
How can multiple authoritative corpora participate in resolution without flattening trust boundaries?
```

Only after that contract is stable should the SAP provider be reintroduced as an adapter/provider implementation.

## Future validation

A Product Baseline implementation should eventually prove at least:

- explicit version/snapshot identity;
- read-only and bounded materialization;
- exclusion of project custom code;
- source checksum/currentness behavior;
- symlink/traversal safety;
- canonical evidence reuse for items/Spring/Java/ImpEx;
- exact resolution without origin guessing;
- authority/provenance preservation when project and product corpora are combined;
- backend-neutral Projection v3 compatibility;
- sanitized synthetic fixtures or an explicitly governed private corpus, never copied customer source.

## Completion record

- current status: **DEFERRED**
- active runtime implementation: **none**
- research preserved: **yes**
- blocker: generic source-authority/snapshot identity contract is not yet productized
- relationship to S5: absent product targets intentionally remain unresolved
- recommended timing: after the canonical SAP layer is stable and when cross-authority resolution becomes a concrete product need
