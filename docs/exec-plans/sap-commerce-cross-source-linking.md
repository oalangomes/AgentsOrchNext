# Exec plan — SAP Commerce cross-source linking

status: complete
issue: none
pr: none
owner: implementation

## Goal

Resolve deterministic relationships across independently extracted SAP Commerce canonical evidence without introducing fuzzy inference, Graph-specific source semantics, or raw ImpEx data rows into knowledge.

The linker runs only after full canonical extraction, attaches exact-unique derived links to canonical metadata, and preserves unresolved or ambiguous references as unresolved rather than guessing a target.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/sap-commerce-knowledge-pack.md`
- `docs/exec-plans/sap-commerce-items-type-system.md`
- `docs/exec-plans/sap-commerce-spring-wiring.md`
- `docs/exec-plans/sap-commerce-impex-semantics.md`
- `docs/exec-plans/sap-commerce-product-overlays.md`

## Boundary

### Starts with

SAP Commerce indexing contract v25, where source-local evidence exists for topology/runtime, items type system, Spring wiring, ImpEx headers, and project customize overlays, but those observations are not resolved to one another.

### Ends with

Exact-unique derived links for:

- SAP type reference -> locally declared type;
- Spring bean reference -> locally declared named bean/alias target;
- Spring bean class -> exact Java FQCN;
- ImpEx processor/translator -> exact Java FQCN;
- allowlisted Solr ImpEx provider row reference -> exact Spring bean through SHA-256 prelink observation;
- extension `requires-extension` -> exact locally declared extension source;
- `config/customize/**` overlay -> exact materialized target source path when present.

The canonical indexing contract advances to v26. Solr projection remains v2 because the existing canonical payload already round-trips the link metadata losslessly.

## Non-goals / forbidden expansion

- fuzzy, similarity, suffix, or heuristic symbol matching;
- resolving absent targets to SAP/product/extension-pack origin by name;
- treating ambiguous targets as a resolved relationship;
- storing arbitrary ImpEx data-row values;
- copying the supplied corporate corpus into repository fixtures;
- product baseline acquisition;
- effective runtime dependency closure across unavailable SAP product sources;
- Graph projection or graph-specific canonical edges;
- Solr projection-v3 fields.

## Frozen decisions

- Cross-source links are derived evidence and remain in SAP-specific canonical metadata; directly observed source relations remain separate.
- Resolution is `exact-unique` only. Zero candidates and multiple candidates both produce no link.
- Java resolution requires an exact fully-qualified class name represented in canonical Java evidence.
- ImpEx data rows remain excluded from document content and ordinary metadata.
- Only allowlisted provider columns may create a prelink observation.
- An allowlisted row candidate is retained only as SHA-256 until it exactly matches a unique known Spring bean identity.
- Prelink is rejected when ImpEx header positions cannot be proven against the canonical header columns; unsupported columns cannot shift row positions into a false link.
- A source change can alter relationships on otherwise unchanged documents, so the linked SAP indexer requests a full canonical scan/relink for every non-empty changed/removed path set.
- The complete corpus is linked before canonical document diffing, so relationship changes participate in normal added/updated/removed/unchanged semantics.
- Product-baseline absence is not repaired by inference. Unresolved references remain evidence of missing corpus authority.

## Derived link kinds

| Kind | Source | Target | Resolution |
|---|---|---|---|
| `sap-type-reference` | items semantic unit | items type declaration | exact unique symbol |
| `spring-bean-reference` | Spring bean/collection/wiring unit | named Spring bean | exact unique bean/alias |
| `spring-bean-class` | Spring bean | Java type | exact FQCN |
| `impex-java-class` | ImpEx processor/translator | Java type | exact FQCN |
| `impex-spring-bean-reference` | allowlisted ImpEx provider row observation | Spring bean | SHA-256 equality + exact unique bean |
| `extension-dependency` | `extensioninfo.xml` dependency | extension source | exact unique extension name |
| `overlay-target` | customize overlay | materialized bin source | exact unique source path |

## Real-corpus calibration

The supplied local SAP Commerce corpus was used only for structural/statistical calibration. No corporate source excerpt or raw reference value is committed.

### Type-system references

| Outcome | Count |
|---|---:|
| observed type references | 2,833 |
| exact-unique local target | 289 |
| ambiguous local target | 570 |
| target absent from custom corpus | 1,974 |

### Spring bean references

| Outcome | Count |
|---|---:|
| observed bean references | 3,673 |
| exact-unique local target | 1,747 |
| ambiguous local target | 55 |
| target absent from custom corpus | 1,871 |

### Spring bean class -> Java

| Outcome | Count |
|---|---:|
| beans with declared class | 1,589 |
| exact-unique custom Java target | 1,067 |
| ambiguous custom Java target | 44 |
| class absent from custom Java corpus | 478 |

### Extension dependencies

| Outcome | Count |
|---|---:|
| `requires-extension` declarations | 70 |
| exact-unique custom extension target | 24 |
| ambiguous custom target | 0 |
| target absent from custom extension corpus | 46 |

### Solr ImpEx provider prelink calibration

- 96 `SolrIndexedProperty` headers observed;
- 325 allowlisted provider-reference row candidates passed the structural candidate grammar;
- 101 candidates match an exact-unique Spring bean identity;
- 224 remain unresolved against the custom Spring corpus;
- no raw provider value is required in canonical prelink metadata.

### Customize overlay target materialization

- 13 customize overlay sources observed;
- 1 corresponding target is materialized in the supplied repository corpus;
- 12 remain unresolved because their product/module targets are outside the supplied custom corpus.

These unresolved counts are a direct input to the next Product Baseline slice: they show missing corpus authority rather than a reason to weaken exact-match governance.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | type, Spring, Java, ImpEx, extension and overlay sources resolve across one canonical runtime | `test_runtime_resolves_exact_links_across_sap_commerce_sources` | implemented |
| AC-02 | ambiguous and absent bean/type targets cannot produce links | `test_ambiguous_or_missing_targets_do_not_create_cross_source_links` | implemented |
| AC-03 | ImpEx prelink refuses unproven row/header positional correspondence | `test_impex_prelink_rejects_unproven_header_positions` | implemented |
| AC-04 | any SAP source delta requires full-corpus relink | `test_linked_sap_indexer_requires_full_relink_for_any_source_delta` | implemented |
| AC-05 | resolved link metadata round-trips through existing Solr v2 canonical payload | `test_resolved_link_metadata_round_trips_through_solr_v2` | implemented |
| AC-06 | canonical semantics bump v25 -> v26 while Solr remains v2 | `test_contract_v26_changes_v25_fingerprint_without_changing_projection_version` | implemented |

## Negative assertions

- no fuzzy match path exists;
- no ambiguous reference is promoted;
- no missing reference receives an inferred SAP/custom origin;
- no arbitrary ImpEx row value is persisted;
- no provider candidate appears in prelink metadata before exact known-bean resolution;
- no unsupported ImpEx header shape is allowed to shift row positions into a link;
- no supplied corporate source/fixture is committed;
- no Solr projection change occurs;
- no Graph node/edge contract is introduced.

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

This runtime does not have an executable checkout of the GitHub branch, so the full command suite is not claimed as executed here. The committed GitHub delta was reviewed and the supplied local corpus was calibrated directly without committing its contents.

## Completion record

- final status: implementation complete; full repository command suite not executed in this runtime
- canonical indexing contract: v26
- Solr projection: v2
- merged PR: none
- next slice: SAP Commerce Product Baseline / source-provider architecture
- residual risk: local exact resolution is intentionally bounded by available corpus; unresolved OOTB/platform/module references require a separately versioned product baseline source rather than heuristic linking
