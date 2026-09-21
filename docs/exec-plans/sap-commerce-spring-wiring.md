# Exec plan — SAP Commerce Spring wiring

status: complete
issue: none
pr: none
owner: implementation

## Goal

Promote directly observable Spring wiring from SAP Commerce Spring XML into bounded semantic `KnowledgeDocument` units, preserving source provenance and explicit bean references without indexing arbitrary literal property/configuration values.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/sap-commerce-knowledge-pack.md`
- `docs/exec-plans/sap-commerce-items-type-system.md`

## Boundary

### Starts with

SAP Commerce indexing contract v22, where manifest/runtime/extension topology and `*-items.xml` type-system semantics are available but Spring XML remains generic XML knowledge.

### Ends with

Semantic units for:

- Spring beans, including named and anonymous beans;
- aliases;
- imports;
- component scans;
- explicit property, constructor, parent, factory-bean and depends-on references;
- explicit `ref`/`*-ref` wiring from Spring integration/security namespace elements;
- named top-level `list`, `map`, and `set` collections that contain explicit bean references.

Every promoted unit keeps source file checksum and source line provenance, exposes a stable symbol identity for retrieval, and stores typed Spring wiring metadata.

## Non-goals / forbidden expansion

- indexing arbitrary `value=` attributes or `<value>` element contents;
- resolving bean references to Java implementation classes across files;
- interpreting Spring EL/property placeholder expressions as runtime values;
- inferring override/replace semantics across multiple Spring application contexts;
- ImpEx parsing;
- product overlay semantics;
- SAP product baseline acquisition;
- Graph projection;
- Solr projection-v3 fields;
- committing source excerpts from the supplied corporate corpus.

## Frozen decisions

- Spring promotion requires an explicit `http://www.springframework.org/schema/` signature; a filename containing `spring` is not sufficient authority.
- XML containing a DOCTYPE or malformed XML receives no Spring semantic promotion and remains observable through the generic XML pipeline.
- Literal property/config values are excluded from both searchable semantic content and typed Spring metadata.
- Named beans use `id` first; `name` declarations are retained as aliases. Beans without an explicit id/name use `anonymous:<class>` plus the canonical occurrence discriminator so duplicate anonymous beans cannot collide.
- Explicit bean references are promoted into generic canonical dependency relations for retrieval, but target existence/origin is not inferred.
- Top-level namespace elements are promoted only when they carry explicit `ref`/`*-ref` attributes.
- Context-free top-level `<entry>`/`<ref>` nodes are not emitted as standalone documents. Named `list`/`map`/`set` containers own those references instead.
- Collections without an explicit `id`/`name` do not receive manufactured identities.

## Real-corpus calibration

The supplied local SAP Commerce corpus is used only for structural calibration; no source excerpt is committed.

Observed candidate set:

- 86 custom XML files whose filename contains `spring`;
- all 86 contain an explicit Spring schema signature;
- 0 parse failures in structural calibration;
- 0 observed DOCTYPE declarations.

Observed semantic structure:

| Unit | Count |
|---|---:|
| Spring beans | 2,501 |
| named beans | 2,096 |
| anonymous beans | 405 |
| nested beans | 149 |
| aliases | 544 |
| imports | 38 |
| component scans | 13 |
| top-level namespace-wiring units | 103 |
| named collection-wiring units | 19 |
| **projected semantic units** | **3,218** |

Named collection wiring in the corpus contains 168 explicit bean references across 12 lists, 6 maps, and 1 set.

Observed direct bean wiring includes at least:

| Explicit source | Count |
|---|---:|
| property `ref` | 2,247 |
| bean `parent` | 1,153 |
| nested `entry value-ref` | 198 |
| nested `<ref bean/local>` | 193 |
| `depends-on` declarations | 77 |
| constructor `ref` | 55 |
| `factory-bean` | 1 |
| top-level namespace `ref/*-ref` attributes | 110 |

The corpus also contains more than two thousand literal-bearing Spring structures (`property value`, `constructor-arg value`, `entry value`, and `<value>` elements); those values are deliberately outside this canonical slice.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | bean identity/class/parent/depends-on/property/constructor wiring is typed | `test_spring_xml_extracts_structural_wiring_without_literal_values` | implemented |
| AC-02 | aliases, imports, component scans and namespace refs are typed | `test_spring_alias_import_component_scan_and_namespace_refs_are_typed` | implemented |
| AC-03 | typed Spring evidence mapping is lossless | `test_spring_evidence_round_trip_is_lossless` | implemented |
| AC-04 | DOCTYPE and malformed XML fail closed | `test_spring_xml_rejects_doctype_and_invalid_xml` | implemented |
| AC-05 | non-Spring XML cannot promote by filename alone | `test_non_spring_xml_with_spring_filename_signature_does_not_promote` | implemented |
| AC-06 | anonymous duplicate beans keep deterministic occurrence-safe identities | `test_anonymous_spring_beans_keep_explicit_class_identity` + runtime duplicate test | implemented |
| AC-07 | id/name aliases remain lossless | `test_bean_id_and_name_aliases_are_preserved_together` | implemented |
| AC-08 | named top-level collection refs stay at container scope | collection parser/runtime tests | implemented |
| AC-09 | runtime replaces generic Spring chunks with semantic units and excludes literal values | `test_runtime_replaces_generic_spring_chunks_with_semantic_wiring` | implemented |
| AC-10 | explicit Spring bean refs become canonical dependency relations | `test_spring_runtime_promotes_only_explicit_bean_references` | implemented |
| AC-11 | unsafe Spring XML remains observable without false Spring semantics | `test_unsafe_spring_xml_falls_back_without_false_spring_semantics` | implemented |
| AC-12 | Solr v2 round trip preserves Spring semantic metadata | `test_sap_spring_semantic_unit_round_trips_through_existing_solr_projection` | implemented |
| AC-13 | canonical semantics bump v22 -> v23 while Solr remains v2 | `test_contract_v23_changes_v22_fingerprint_without_changing_projection_version` | implemented |

## Negative assertions

- no supplied corporate source or fixture is committed;
- no literal property/config value is projected;
- no bean target is labeled custom/SAP/extension-pack by name;
- no Spring application-context closure is inferred;
- no context-free map/list entry document is manufactured;
- no Graph-specific contract is introduced;
- no Solr schema/projection-version change occurs.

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

This runtime does not have an executable checkout of the GitHub branch, so the full repository command suite is not claimed as executed here. Review was performed against committed GitHub deltas and the supplied local corpus was structurally calibrated without committing its contents.

## Completion record

- final status: implementation complete; full repository command suite not executed in this runtime
- canonical indexing contract: v23
- Solr projection: v2
- merged PR: none
- residual risks: full pytest/ruff/mypy/build validation must be run from an executable checkout before merge/release; cross-file bean-to-Java resolution belongs to the later cross-source linking slice
