# Exec plan — SAP Commerce ImpEx semantics

status: complete
issue: none
pr: none
owner: implementation

## Goal

Promote directly observable SAP Commerce ImpEx header/schema semantics into bounded canonical `KnowledgeDocument` units while preventing data rows, arbitrary macro values, and arbitrary modifier literal values from becoming repository knowledge.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/sap-commerce-knowledge-pack.md`
- `docs/exec-plans/sap-commerce-items-type-system.md`
- `docs/exec-plans/sap-commerce-spring-wiring.md`

## Boundary

### Starts with

SAP Commerce indexing contract v23, where manifest/runtime topology, `items.xml` type-system semantics, and Spring wiring are canonical but `.impex` is not part of the default repository scan.

### Ends with

Semantic units for supported ImpEx operation headers:

- `INSERT_UPDATE`;
- `INSERT`;
- `UPDATE`;
- `REMOVE`.

Each header unit preserves:

- operation and item type;
- column expressions and reference paths;
- modifier names without arbitrary modifier values;
- `unique=true/false` when explicitly declared;
- safe Java translator class references;
- safe header processor class references;
- `batchmode=true/false` when explicitly declared;
- header-position macro identity and safe structural expansion;
- unresolved macro identity with `resolved=false` rather than guessed semantics;
- source path/checksum and exact header line provenance.

## Data minimization and fail-closed rules

- ImpEx data rows are never emitted as canonical document content or metadata.
- Macro definitions are not emitted as standalone knowledge.
- Macro values are interpreted only when a macro is used in header position and the expansion reduces to safe structural column grammar.
- `default=...`, language values, dates, modes, and arbitrary modifier values are not preserved.
- A safe Java-qualified `translator` or header `processor` is structural wiring and may be preserved.
- An SAP `.impex` source that contains no supported semantic header produces zero canonical documents; it never falls back to generic raw-text chunking.
- Unresolved header macros retain only the macro name and `resolved=false`.

## SAP-specific default scan profile

The generic repository defaults do not include `*.impex` and are intentionally small (`max_files=1000`, `max_total_bytes=32MB`). A real SAP Commerce custom repository exceeds that boundary.

When SAP Commerce is detected **and there is no explicit `.agentsorch/indexing.yaml`**, the runtime now applies bounded SAP defaults:

- adds `*.impex` to include patterns;
- `max_files = 10_000`;
- `max_total_bytes = 128_000_000`.

An explicit repository indexing policy remains authoritative and is not silently expanded or overridden.

## Real-corpus calibration

The supplied local SAP Commerce corpus was used only for structural calibration. No source excerpt or corporate fixture is committed.

Observed corpus:

| Observation | Count |
|---|---:|
| `.impex` files | 600 |
| files with supported operation headers | 575 |
| operation headers | 6,116 |
| macro definitions | 4,741 |
| `INSERT_UPDATE` | 5,527 |
| `UPDATE` | 503 |
| `REMOVE` | 53 |
| `INSERT` | 33 |
| `SolrIndexedProperty` headers | 96 |
| safe header `processor` references | 17 |
| explicit `batchmode` headers | 15 |
| safe translator references after macro expansion | 164 |
| headers using header-position macros | 993 |
| unresolved header macros | 7 |

The final local calibration parser recognized all 6,116 operation headers. The seven unresolved macros remain fail-closed rather than inferred.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | operation/item type/columns are typed | `test_impex_extracts_header_schema_macros_and_safe_structural_modifiers` | implemented |
| AC-02 | header macros resolve only to safe structural columns | parser macro tests | implemented |
| AC-03 | data rows and arbitrary modifier/macro literal values never enter canonical payload | `test_impex_projection_never_copies_data_rows_or_arbitrary_modifier_values` | implemented |
| AC-04 | nested reference-path macro expansion remains structural and lossless | `test_header_position_macro_is_resolved_without_exposing_its_modifier_values` | implemented |
| AC-05 | typed evidence mapping round trip is lossless | `test_impex_header_evidence_round_trip_is_lossless` | implemented |
| AC-06 | default SAP runtime discovers `.impex` with bounded larger corpus limits | `test_default_sap_runtime_adds_impex_and_bounded_large_corpus_limits` | implemented |
| AC-07 | explicit repository indexing policy remains authoritative | `test_explicit_repository_policy_remains_authoritative_for_sap_selection_and_limits` | implemented |
| AC-08 | runtime emits one semantic document per ImpEx header and no data rows | `test_runtime_indexes_impex_as_header_semantic_units_without_data_rows` | implemented |
| AC-09 | data-only/unrecognized ImpEx never falls back to raw chunks | `test_impex_without_supported_headers_never_falls_back_to_raw_text` | implemented |
| AC-10 | safe processor/translator classes become observable dependencies | `test_safe_impex_processor_and_translator_become_observed_dependencies` | implemented |
| AC-11 | duplicate headers retain deterministic occurrence identities | `test_duplicate_impex_headers_keep_distinct_occurrence_identities` | implemented |
| AC-12 | Solr v2 canonical payload round trip preserves typed ImpEx metadata | `test_sap_impex_semantic_unit_round_trips_through_existing_solr_projection` | implemented |
| AC-13 | canonical semantics bump v23 -> v24 while Solr projection remains v2 | `test_contract_v24_changes_v23_fingerprint_without_changing_projection_version` | implemented |

## Negative assertions

- no supplied corporate source or fixture is committed;
- no ImpEx data row is projected;
- no arbitrary macro value is projected;
- no arbitrary modifier literal value is projected;
- no unresolved macro is guessed;
- no generic raw-text fallback exists for SAP `.impex` sources;
- no product-baseline origin is inferred;
- no Graph-specific edge contract is introduced;
- no Solr projection-v3 field or projection-version bump is introduced.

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

This runtime does not have an executable checkout of the GitHub branch, so the full command suite is not claimed as executed here. The committed GitHub delta was reviewed, and the supplied local ZIP was structurally calibrated with an equivalent parser against all 600 ImpEx files.

## Completion record

- final status: implementation complete; full repository command suite not executed in this runtime
- canonical indexing contract: v24
- Solr projection: v2
- merged PR: none
- residual risks: full pytest/ruff/mypy/build validation must be run from an executable checkout before merge/release
