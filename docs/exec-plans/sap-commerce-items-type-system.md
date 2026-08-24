# Exec plan — SAP Commerce items type system

status: complete
issue: none
pr: none
owner: implementation

## Goal

Promote directly observable SAP Commerce `*-items.xml` type-system declarations into bounded semantic `KnowledgeDocument` units with source provenance, without resolving referenced type origin or introducing Graph-specific semantics.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/sap-commerce-knowledge-pack.md`

## Boundary

### Starts with

SAP Commerce indexing contract v21, where manifest/runtime/extension topology is available but `*-items.xml` remains generic XML knowledge.

### Ends with

Semantic units for:

- itemtypes;
- itemtype attributes;
- relations and their source/target endpoints;
- enum types and values;
- collection types;
- map types.

Every unit keeps the source file checksum and source line range, exposes an exact symbol name/type for retrieval, and stores typed SAP Commerce type-system metadata.

## Non-goals / forbidden expansion

- resolving `extends`, attribute types, relation endpoints, collection element types, or map types to custom/SAP/extension-pack origins;
- Spring wiring;
- ImpEx parsing;
- product overlay semantics;
- product baseline acquisition;
- effective runtime dependency closure;
- Graph projection;
- Solr projection-v3 fields;
- copying the supplied corporate SAP Commerce corpus into repository fixtures.

## Frozen decisions

- One semantic unit becomes one canonical document; the full `items.xml` model is not duplicated into every generic XML chunk.
- Semantic document content is a bounded searchable projection; source authority remains the original file through path, line range, revision, and source checksum.
- Attribute symbols use `<owner_type>.<qualifier>` to prevent cross-itemtype qualifier collisions.
- Duplicate declarations of the same semantic symbol remain distinct through deterministic occurrence discriminators.
- Referenced type names may be copied into generic relation dependencies for retrieval, but their origin remains unresolved.
- XML with a DOCTYPE or malformed XML does not receive SAP type-system promotion; the source remains available through the generic XML path.
- Enum values are preserved inside the enum semantic unit rather than emitted as independent documents in this slice.
- Collection and map types are part of the slice because real attributes can reference them.

## Real-corpus calibration

The supplied local corpus is used only for structural calibration. No source excerpt is committed.

Observed structure and local traversal result:

| Unit | Count |
|---|---:|
| `itemtype` | 389 |
| `attribute` | 2,295 |
| `relation` | 149 |
| `enumtype` | 82 |
| `collectiontype` | 70 |
| `maptype` | 3 |
| **total semantic units** | **2,988** |

Additional observations:

- 15 `*-items.xml` files traversed;
- 0 structural parse failures in the supplied corpus;
- no observed `DOCTYPE` in those files;
- every observed relation contains source and target endpoints;
- duplicate semantic names occur in a real file, and the implementation retains them through occurrence-safe IDs/chunk refs.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | typed itemtype and attribute facts are preserved | `test_items_xml_extracts_typed_semantic_units` | implemented |
| AC-02 | relation, enum, collection and map semantics are preserved | `test_items_xml_preserves_relation_enum_collection_and_map_references` | implemented |
| AC-03 | typed evidence mapping is lossless | `test_type_system_evidence_round_trip_is_lossless` | implemented |
| AC-04 | DOCTYPE and malformed XML fail closed | `test_items_xml_rejects_doctype_and_invalid_xml` | implemented |
| AC-05 | runtime replaces generic `items.xml` chunks with semantic units | `test_runtime_replaces_generic_items_chunks_with_semantic_units` | implemented |
| AC-06 | semantic units retain typed references and provenance | `test_items_semantic_units_keep_typed_references_and_source_provenance` | implemented |
| AC-07 | Solr v2 round trip preserves semantic metadata | `test_sap_items_semantic_unit_round_trips_through_existing_solr_projection` | implemented |
| AC-08 | canonical semantics bump v21 -> v22 while Solr remains v2 | `test_contract_v22_changes_v21_fingerprint_without_changing_projection_version` | implemented |
| AC-09 | unsafe items XML remains observable but cannot gain false SAP semantics | `test_unsafe_items_xml_falls_back_to_generic_xml_without_false_semantics` | implemented |
| AC-10 | duplicate semantic declarations keep distinct stable occurrence identities | `test_duplicate_type_declarations_keep_distinct_occurrence_ids` | implemented |

## Negative assertions

- no supplied corporate fixture or source excerpt is committed;
- no dependency/type origin is inferred;
- no full-file semantic model is duplicated into every chunk;
- no literal description/default-value payload is copied into the bounded semantic projection;
- no unsafe XML is promoted to SAP type-system evidence;
- no Solr schema/version change occurs.

## Validation

Required repository validation remains:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

This runtime does not have an executable checkout of the GitHub branch and cannot resolve `github.com`, so the full command suite was not claimed as executed here. Review was performed against the committed GitHub delta and the supplied local corpus was structurally calibrated without committing its contents.

## Completion record

- final status: implementation complete; full repository command suite not executed in this runtime
- canonical indexing contract: v22
- Solr projection: v2
- merged PR: none
- residual risks: full pytest/ruff/mypy/build validation must be run from an executable checkout before merge/release
