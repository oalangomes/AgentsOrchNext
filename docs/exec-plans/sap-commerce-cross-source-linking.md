# Exec plan — SAP Commerce cross-source linking

status: implementation in progress; first exact-canonical slice implemented
issue: none
pr: #245 (draft)
owner: architecture / implementation

## Goal

Resolve deterministic relationships across independently extracted SAP Commerce canonical evidence without fuzzy inference, Graph-specific source semantics, SAP-specific link metadata, or persistence of raw ImpEx data rows.

Resolution is `exact-unique` only. Zero candidates and multiple candidates both remain unresolved.

## Implemented architecture

S5 now uses the generic backend/domain-neutral corpus resolution seam:

```text
source acquisition / interpretation
        -> canonical KnowledgeDocument set
        -> source-local semantic enrichment
        -> KnowledgeCorpusResolver(s)
        -> exact resolved SemanticRelationEvidence
        -> canonical diff / persistence
        -> Projection v3 / backend
```

`SemanticDocumentRepositoryIndexer` accepts ordered, fingerprinted `KnowledgeCorpusResolver` implementations. A resolver:

- runs only after the complete current corpus exists;
- must return the same document membership and ordering;
- may change only `KnowledgeDocument.evidence`;
- participates in the indexing fingerprint through id/version/type;
- conservatively forces a full scan for any changed/removed path while incremental re-resolution is not proven;
- runs before the final canonical diff is computed, so relation-only changes become ordinary document updates.

A SAP pack contributes `SapCommerceCorpusResolver`; the generic runtime, Projection v3 and search backends do not know SAP concepts.

## Canonical resolved relation

Resolved relationships reuse the existing relation surface:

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

The directly observed relation remains canonical alongside the resolved relation. This preserves the distinction between source observation and corpus-derived resolution without introducing a second link model.

## Implemented first S5 resolution set

The first resolver slice derives exact targets entirely from canonical evidence already produced by S0-S4:

- Type System relations (`extends`, `typed_as`, relation endpoints, collection/map element/argument/return types) -> exact locally declared SAP type;
- Spring bean references, parent, factory bean, depends-on and aliases -> exact named Spring bean / alias target;
- Spring `implemented_by` class -> exact Java FQCN;
- ImpEx `targets_type` -> exact canonical SAP type;
- ImpEx processor / translator -> exact Java FQCN;
- extension `requires-extension` -> exact locally declared extension source.

Synthetic integration coverage proves a corpus containing items.xml, Spring, Java, ImpEx and extension topology can resolve these relations while preserving ImpEx data-row minimization.

## Exact uniqueness is declaration-based, not chunk-based

Repository chunking can represent one physical declaration in more than one canonical document through overlap or long-symbol segmentation. Therefore `exact-unique` must not mean "exactly one chunk exists".

The resolver deduplicates candidate declarations by canonical declaration identity and source provenance before deciding uniqueness:

- SAP type: source + semantic-unit source lines + semantic kind + symbol;
- Spring bean: source + semantic-unit source lines + bean identity;
- Java type: source + symbol source span + symbol kind + exact FQCN;
- extension: source + exact extension name.

When one declaration is represented by multiple chunks, a deterministic representative document is selected for target provenance. Multiple distinct declaration identities remain ambiguous and produce no resolved relation.

## Historical linker classification

The historical `sap_commerce_linking.py` contained useful resolver intelligence but its integration contract was obsolete:

- it read `sap_commerce_*` semantic facts from `KnowledgeDocument.metadata`;
- it wrote `sap_commerce_links` / `sap_commerce_prelink` back to metadata;
- it defined a parallel `SapCommerceResolvedLink` model;
- it assumed legacy SAP-specific indexer lifecycle hooks.

It has been removed from the active `src/agentsorch` runtime. Its historical Git blob and reusable/rejected concepts are documented under `research/sap-commerce/legacy-linking/README.md`.

Reusable decisions:

| Research capability | Decision | Current implementation |
|---|---|---|
| exact-unique candidate rule | KEEP / PORT | implemented |
| Spring bean + alias index | PORT | canonical Spring semantic evidence |
| Type declaration index | PORT | canonical Type System semantic evidence |
| Java FQCN index | KEEP / PORT | canonical Java symbol/structure evidence |
| extension identity index | PORT | canonical topology evidence |
| ambiguous => unresolved | KEEP | implemented |
| fuzzy/suffix matching | REMOVE / FORBIDDEN | no path exists |
| `SapCommerceResolvedLink` canonical model | REMOVE | deleted from active runtime |
| `sap_commerce_links` metadata | REMOVE | deleted direction |
| `sap_commerce_prelink` metadata | REMOVE | deleted direction |
| SHA-256 row-candidate technique | REFACTOR / DEFER | transient-only design required before use |
| overlay exact target path logic | PORT / DEFER | overlay evidence exists; resolution not in first S5 slice |

## ImpEx row-reference boundary — DEFER

S4 deliberately prevents ImpEx data rows from becoming canonical document content or semantic payload. S5 preserves that invariant.

Some SAP Solr configuration references, such as provider bean IDs, can exist only in allowlisted ImpEx data-row columns. Historical research hashed those values and persisted prelink metadata before later resolution.

That storage model is not restored merely for feature parity. A future sub-slice may introduce a bounded transient-observation contract that:

1. inspects an admitted ImpEx source execution-locally under an allowlisted structural rule;
2. compares candidate identity against the canonical exact Spring-bean index;
3. emits only a final exact-unique generic relation when resolution succeeds;
4. persists neither the raw row value nor an intermediate hash when resolution fails or is ambiguous.

Until that contract is justified and tested, provider-row linking remains explicitly deferred.

## Overlay boundary — DEFER

`config/customize/**` overlay evidence and exact path interpretation remain reusable. Cross-source overlay target resolution is not part of the first S5 implementation slice and remains deferred rather than inferred.

## Exact-resolution rules

- compare canonical identities exactly; case behavior follows the owning identity contract rather than ad-hoc normalization;
- one distinct declaration target => resolved relation;
- zero declaration targets => unresolved, no derived relation;
- more than one distinct declaration target => ambiguous, no derived relation;
- target provenance is populated on exact-resolved `SemanticRelationEvidence`;
- observed source relation remains distinguishable through `resolution="observed"` / `evidence_basis="source"`;
- resolved relation uses `resolution="exact-unique"` / `evidence_basis="canonical-corpus"`;
- no missing target is assigned SAP/product/custom origin by inference.

## Product Baseline boundary

A target absent from the available corpus is not evidence that it belongs to SAP product baseline, an extension pack, or another repository. Product Baseline is a separate authority/source-provider concern.

S5 resolves only against canonical sources actually present in the resolver input. Missing authority remains missing authority.

## Validation implemented

Generic resolver contract tests cover:

- resolver id/version changes indexing fingerprint;
- resolver can add canonical evidence;
- resolver cannot mutate document authority/content;
- resolver cannot add/remove corpus members;
- final diff is computed after corpus resolution, so a resolved-relation change produces an update.

SAP-focused tests cover:

- exact Type System target resolution;
- exact Spring bean-reference resolution;
- exact Spring class -> Java FQCN resolution;
- exact ImpEx target type / processor -> Java resolution;
- exact extension dependency resolution;
- ImpEx data rows remain absent from canonical content;
- duplicate exact Java FQCN declarations remain ambiguous and do not produce an exact-resolved relation.

## Executable gate status

Draft PR #245 is the executable validation surface.

Observed CI progress:

- repository guidance: passed;
- Ruff previously exposed and then cleared obsolete SAX noqa directives from S2/S3;
- the first S5 CI execution found one missing `Path` import in the new corpus-aware index method; that defect was corrected;
- touched-file public-docstring cleanliness remains a branch-level gate for several existing/ported APIs before mypy and pytest can execute on the final branch state.

Therefore the implementation must not yet be called fully green or READY TO MERGE.

Required repository validation remains:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
python -m build
python scripts/verify_repository_guidance.py
```

## Acceptance status

| Acceptance criterion | Status |
|---|---|
| generic corpus resolver is backend/domain neutral | implemented |
| SAP resolver consumes canonical evidence, not SAP semantic metadata | implemented |
| exact Type/Spring/Java/ImpEx-class/extension links use `SemanticRelationEvidence` | implemented |
| target document/source/path provenance populated | implemented |
| ambiguous/absent target produces no exact-resolved relation | implemented/tested synthetically |
| no fuzzy/suffix/name-similarity path | implemented |
| resolver participates in indexing fingerprint | implemented/tested |
| non-empty deltas conservatively force full re-resolution | implemented |
| resolver runs before final canonical diff | implemented/tested |
| Projection v3/backends remain SAP-neutral | implemented by architecture; executable regression pending |
| ImpEx provider row -> Spring exact link | DEFER — transient observation seam required |
| customize overlay -> exact target | DEFER |
| full repository gate | BLOCKED on touched-file docstring hygiene before mypy/pytest |

## Completion record

- current state: first canonical S5 exact-resolution slice implemented; executable gate still in progress
- canonical model: existing `SemanticRelationEvidence`; no parallel SAP link model
- generic lifecycle seam: `KnowledgeCorpusResolver`
- historical metadata linker: quarantined/removed from active runtime
- deferred: ImpEx provider-row transient resolution and customize-overlay target resolution
- next: clear branch gate, run mypy/pytest/build, then calibrate exact/ambiguous/absent counts against a frozen sanitized SAP corpus
