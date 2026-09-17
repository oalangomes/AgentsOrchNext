# Exec plan — SAP Commerce cross-source linking

status: planned; blocked on S0-S4 executable gate
issue: none
pr: #245 (draft)
owner: architecture / implementation

## Goal

Resolve deterministic relationships across independently extracted SAP Commerce canonical evidence without fuzzy inference, Graph-specific source semantics, SAP-specific link metadata, or persistence of raw ImpEx data rows.

Resolution is `exact-unique` only. Zero candidates and multiple candidates both remain unresolved.

## Current architectural finding

The historical research implementation in `sap_commerce_linking.py` contains useful resolver intelligence but its integration contract is obsolete:

- it reads `sap_commerce_*` semantic facts from `KnowledgeDocument.metadata`;
- it writes `sap_commerce_links` / `sap_commerce_prelink` back to metadata;
- it defines a parallel `SapCommerceResolvedLink` model;
- it assumes legacy SAP-specific indexer lifecycle hooks.

Those surfaces must not be restored.

The reusable part is the **exact-unique resolution algorithm**, not the old storage model.

## Required generic seam before S5 implementation

S5 is inherently corpus-wide: a source-local enricher cannot know whether a bean, type, class, extension or path has zero, one or multiple canonical targets until the complete corpus exists.

The likely generic lifecycle is:

```text
source acquisition / interpretation
        -> canonical KnowledgeDocument set
        -> source-local semantic enrichment
        -> generic corpus semantic resolver(s)
        -> exact resolved SemanticRelationEvidence
        -> canonical diff / persistence
        -> Projection v3 / backend
```

The resolver contract must remain domain-neutral. A SAP pack may contribute a resolver implementation, but `RepositoryIndexer`, Projection v3 and backend schemas must not learn SAP concepts.

A resolved relationship should reuse the existing generic relation surface, for example:

```text
SemanticRelationEvidence(
    kind="references",
    target="catalogDao",
    resolution="exact-unique",
    evidence_basis="canonical-corpus",
    target_document_id="...",
    target_source_ref="...",
    target_path="...",
)
```

No second canonical link model is required.

## ImpEx row-reference boundary

S4 deliberately prevents ImpEx data rows from becoming canonical document content or semantic payload. S5 must preserve that invariant.

Some SAP Solr configuration references (for example provider bean IDs) exist only in allowlisted ImpEx data-row columns. Historical research hashed those values and persisted prelink metadata before later resolution.

The target architecture should be stricter:

1. inspect an admitted ImpEx source transiently under an allowlisted structural rule;
2. compare candidate identity against the canonical exact Spring-bean index;
3. persist only the final exact-unique generic relation when resolution succeeds;
4. persist neither the raw row value nor a prelink hash when resolution fails or is ambiguous.

If the implementation needs transient observations between source interpretation and corpus resolution, they should be execution-local resolver inputs rather than canonical `KnowledgeDocument.metadata`.

## Reusable research classification

| Research capability | Decision | Reason |
|---|---|---|
| exact-unique candidate rule | KEEP / PORT | core governance invariant |
| Spring bean + alias index | PORT | build from canonical Spring semantic evidence |
| Type declaration index | PORT | build from canonical Type System evidence |
| Java FQCN index | KEEP / PORT | already backend/domain neutral |
| extension identity index | PORT | build from canonical topology evidence |
| path/source index | KEEP / PORT | generic exact path identity |
| ambiguous => unresolved | KEEP | mandatory, no guessing |
| fuzzy/suffix matching | REMOVE / FORBIDDEN | violates resolution governance |
| `SapCommerceResolvedLink` canonical model | REMOVE | duplicate relation model |
| `sap_commerce_links` metadata | REMOVE | semantic facts do not belong in metadata |
| `sap_commerce_prelink` metadata | REMOVE | transient row observations should not become canonical state |
| SHA-256 row-candidate technique | REFACTOR | useful privacy technique only if needed transiently; do not persist by default |
| overlay exact target path logic | PORT / DEFER | reusable once overlay semantics are on canonical evidence |

## Initial S5 resolution set

S5 should first prove relations that can be derived entirely from canonical evidence already produced by S0-S4:

- Type System reference -> exact locally declared type;
- Spring bean reference -> exact named bean/alias target;
- Spring bean class -> exact Java FQCN;
- ImpEx processor/translator -> exact Java FQCN;
- extension `requires-extension` -> exact locally declared extension source.

The following should be a separate sub-slice if they require additional transient/source capabilities:

- allowlisted ImpEx provider row -> Spring bean;
- `config/customize/**` overlay -> materialized target source.

This keeps the first corpus resolver small and prevents source-observation concerns from contaminating the generic resolver contract.

## Exact-resolution rules

- compare canonical identities exactly; case behavior follows the owning identity contract rather than ad-hoc normalization;
- one distinct target => resolved relation;
- zero targets => unresolved, no derived relation;
- more than one distinct target => ambiguous, no derived relation;
- self-link is suppressed when it carries no additional relationship meaning;
- resolved target provenance is populated on `SemanticRelationEvidence`;
- observed source relation remains distinguishable from resolved relation through `resolution` and `evidence_basis`;
- no missing target is assigned SAP/product/custom origin by inference.

## Full-corpus lifecycle requirement

A change in one source can change a relation on another otherwise unchanged document. Until a proven incremental dependency/re-resolution algorithm exists, any active corpus resolver should conservatively require a full canonical scan + re-resolution for non-empty changed/removed path sets.

Resolution must happen **before canonical diffing/persistence** so relation changes participate normally in added/updated/removed/unchanged semantics.

## Product Baseline boundary

A target absent from the available corpus is not evidence that it belongs to SAP product baseline, an extension pack, or another repository. Product Baseline is a separate authority/source-provider concern.

S5 therefore resolves only against canonical sources actually present in the resolver input. Missing authority remains missing authority.

## Real-corpus calibration

Historical research on the supplied SAP Commerce corpus found substantial exact, ambiguous and absent candidate populations across types, Spring beans, Java classes, extension dependencies and provider references. Those historical counts remain research evidence, not current product results.

After the canonical resolver exists, calibration must be rerun against a frozen/sanitized `sapcomm` revision with explicit:

- corpus revision;
- source-selection policy;
- resolver version/fingerprint;
- exact / ambiguous / absent counts per relation family;
- no raw sensitive row values in artifacts.

## Acceptance criteria for implementation

- generic corpus resolver contract is backend/domain neutral;
- SAP resolver consumes canonical semantic evidence, not SAP metadata keys;
- exact-unique Type System, Spring, Java, ImpEx-class and extension links are represented as generic `SemanticRelationEvidence`;
- target document/source/path provenance is populated on resolved relations;
- ambiguous and absent targets produce no resolved relation;
- no fuzzy/suffix/name-similarity path exists;
- active corpus resolver participates in indexing fingerprint/version identity;
- non-empty deltas conservatively force full re-resolution until a proven incremental algorithm exists;
- resolver runs before canonical diff/persistence;
- Projection v3 and Solr/OpenSearch/Qdrant require no SAP-specific changes;
- Benchmark 006 remains untouched.

## Blocking gate

Do not implement the new corpus resolver seam until S0-S4 pass the executable gate in draft PR #245. The generic seam affects canonical indexing lifecycle and should not be stacked on top of an unvalidated source-interpreter change.

## Validation when unblocked

At minimum:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
python -m build
python scripts/verify_repository_guidance.py
```

Add focused resolver tests for exact, ambiguous, absent and target-provenance behavior before running a real-corpus calibration.

## Completion record

- current state: architecture/refactor plan ready; implementation intentionally blocked by S0-S4 gate
- reusable research: exact-unique indexing/resolution logic
- removed direction: SAP link/prelink metadata and parallel canonical link model
- next implementation after green gate: generic corpus resolver seam + smallest exact-evidence resolution slice
