# SAP Commerce legacy indexing research archive

This directory records the integration seam intentionally removed from the active `src/` and `tests/` trees while the SAP Commerce Knowledge Pack is ported onto the current Repository Knowledge architecture.

## Authoritative archive snapshot

The complete pre-quarantine implementation remains reproducibly available at commit:

`c6ec81a584e30c4f70f1d5306fc58764e007beab`

Recover any archived file with:

```bash
git show c6ec81a584e30c4f70f1d5306fc58764e007beab:<path>
```

The quarantine is architectural, not a rejection of the research. The old runtime/indexing seam subclasses repository indexers and depends on private indexing internals that are no longer part of the canonical core contract. Those internals must not be reintroduced merely to keep the research implementation importable.

## Classification

### KEEP / active

- `sap_commerce.py` — topology/parser evidence reused by the Knowledge Pack.
- `sap_commerce_detection.py` — SAP workspace activation.
- `sap_commerce_items.py` — parser/intelligence to port in S2.
- `sap_commerce_spring.py` — parser/intelligence to port in S3.
- `sap_commerce_impex.py` — parser/intelligence to port in S4.
- `sap_commerce_overlay.py` — path logic retained for later canonical port.
- `sap_commerce_linking.py` — exact-unique resolver research retained for S5 refactor.
- `sap_commerce_product_source.py` — backend-neutral source materialization retained; product baseline indexing remains deferred.
- `sap_commerce_pack.py` — current canonical pack seam.

### REMOVE from active runtime / REFERENCE

- `sap_commerce_indexing.py` — obsolete subclass seam using private `_Chunk`, `_IndexedSource`, `_document`, and `_documents_for_source` internals.
- `sap_commerce_linked_indexing.py` — obsolete full-corpus subclass seam built on `SapCommerceRepositoryIndexer`.

### DEFER / REFERENCE

- `sap_commerce_product_indexing.py` — useful Product Baseline research, but coupled to the obsolete linked indexer.
- `sap_commerce_runtime_view.py` — useful Runtime View research; depends on legacy hydration/product-baseline surfaces.
- `sap_commerce_runtime_projection.py` — derived runtime projection research; deferred until canonical SAP evidence/linking is stable.
- `sap_commerce_runtime_view_operations.py` — operational materialization research; deferred with Runtime View.

## Archived tests

Runtime tests coupled to the legacy indexer/product/runtime-view implementation were removed from the active test tree with the same quarantine commit. Parser tests, canonical semantic-evidence tests, pack tests, and the new SAP topology runtime tests remain active.

The archived tests remain available at the snapshot above and should be selectively ported as S2–S5 and later Product Baseline / Runtime View slices reach the canonical pack seam.

## Architectural rule

SAP-specific extractors/interpreters produce typed canonical evidence. Core indexing, Projection v3, and backend contracts remain domain-neutral.

`SAP source -> pack enricher -> KnowledgeEvidence -> KnowledgeDocument -> Projection v3 -> backend`

Do not restore private repository-indexer internals or SAP-specific metadata channels as a compatibility shortcut.
