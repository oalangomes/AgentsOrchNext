# Exec plan — SAP Commerce ImpEx semantics

status: implementation complete; executable gate pending
issue: none
pr: #245 (draft)
owner: implementation

## Goal

Promote directly observable SAP Commerce ImpEx header/schema semantics into bounded canonical `KnowledgeDocument` units while preventing data rows, arbitrary macro values, and arbitrary modifier literal values from becoming repository knowledge.

## Current architecture

The previous research implementation created SAP-specific indexer subclasses. That integration seam is no longer authoritative.

The current implementation follows the generic Repository Knowledge extension path:

```text
SAP Commerce .impex source
        -> SapCommerceImpexSourceInterpreter
        -> sanitized KnowledgeSourceUnit
        -> canonical KnowledgeDocument construction
        -> SapCommerceImpexEnricher
        -> KnowledgeEvidence.semantic + generic SemanticRelationEvidence
        -> generic Projection v3
        -> backend
```

`RepositoryIndexer`, Projection v3 and backend schemas remain SAP-agnostic.

The generic `KnowledgeSourceInterpreter` seam exists because semantic enrichment alone is too late for ImpEx: ordinary raw-text chunking would already have copied data rows into `KnowledgeDocument.content`. The interpreter therefore owns source representation before canonical document construction.

Contract semantics are deliberate:

- `None`: interpreter does not claim the source; ordinary indexing may continue;
- `()`: interpreter claims the source but found no safe canonical knowledge; raw fallback is forbidden;
- non-empty tuple: only the sanitized units become canonical documents.

## Boundary

### Starts with

Canonical SAP topology, Type System and Spring capabilities already composed through the backend-neutral knowledge-pack seam.

### Ends with

Semantic units for supported ImpEx operation headers:

- `INSERT_UPDATE`;
- `INSERT`;
- `UPDATE`;
- `REMOVE`.

Each header unit preserves only safe structural facts:

- operation and item type;
- column expressions and reference paths;
- modifier names without arbitrary modifier values;
- `unique=true/false` when explicitly declared;
- safe Java translator class references;
- safe header processor class references;
- `batchmode=true/false` when explicitly declared;
- header-position macro identity and safe structural expansion;
- unresolved macro identity with `resolved=false` rather than guessed semantics;
- exact header line provenance.

The canonical semantic envelope is `sap.commerce/impex-header@1`.

## Generic observed relations

S4 emits only relations directly stated by the header:

- `targets_type -> <item type>`;
- `uses_processor -> <safe Java processor class>`;
- `uses_translator -> <safe Java translator class>`.

These remain observed relations. S4 does not resolve a type, processor or translator to another repository document. Exact cross-source resolution belongs to S5.

## Data minimization and fail-closed rules

- ImpEx data rows are never emitted as canonical document content or semantic payload.
- Macro definitions are not emitted as standalone knowledge.
- Macro values are interpreted only when a macro is used in header position and the expansion reduces to safe structural column grammar.
- `default=...`, language values, dates, modes, and arbitrary modifier values are not preserved.
- A safe Java-qualified `translator` or header `processor` is structural wiring and may be preserved.
- An admitted SAP `.impex` source that contains no supported semantic header produces zero canonical documents; it never falls back to generic raw-text chunking.
- Unresolved header macros retain only the macro name and `resolved=false`.
- Unknown/lossy codec payloads fail closed during hydration.

## SAP-specific default scan profile

The generic repository defaults intentionally do not include `*.impex`.

When SAP Commerce is detected **and there is no explicit `.agentsorch/indexing.yaml`**, the pack applies bounded defaults:

- adds `*.impex` to include patterns;
- `max_files >= 10_000`;
- `max_total_bytes >= 128_000_000`.

An explicit repository indexing policy remains authoritative for selection and limits. Mandatory SAP safety exclusions still apply.

## Indexing contract and projection

S4 does not introduce a SAP-specific projection or backend schema.

The generic source interpreter and semantic enricher both expose `indexing_contract_id` and `indexing_contract_version`; these identities are included in the existing repository indexing fingerprint. Therefore this slice does **not** require a global `INDEXING_CONTRACT_VERSION` bump merely to make S4 rebuildable.

Projection v3 already consumes generic `SemanticRelationEvidence`, so S4 does not require a Projection v3 contract revision either.

Historical Benchmark 006 fingerprints and treatment configuration remain untouched.

## Real-corpus calibration

The `oalangomes/sapcomm` repository is used as a real SAP Commerce calibration corpus, not as normative product architecture. Historical research in this branch recorded broad ImpEx coverage counts, but those counts are not reasserted here as fresh measurements until the current canonical runtime is executed against a sanitized/frozen corpus revision.

No sensitive environment configuration from that corpus is required for S4 parsing.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | operation/item type/columns are typed without rows | `test_repository_sap_commerce_impex.py` | implemented |
| AC-02 | header macros resolve only to safe structural columns | parser macro tests | implemented |
| AC-03 | arbitrary data/modifier/macro literal values do not enter canonical content/payload | parser + runtime minimization tests | implemented |
| AC-04 | codec round trip preserves one header and exact line provenance | `test_repository_sap_commerce_impex_pack.py` | implemented |
| AC-05 | unknown/lossy semantic payload fails closed | codec negative tests | implemented |
| AC-06 | default SAP runtime admits `.impex` with bounded limits | `test_default_sap_runtime_admits_impex_with_bounded_pack_defaults` | implemented |
| AC-07 | explicit repository policy remains authoritative | `test_explicit_policy_controls_impex_admission_and_limits` | implemented |
| AC-08 | source interpreter runs before raw chunking | generic source-interpreter tests | implemented |
| AC-09 | data-only/unrecognized ImpEx never falls back to raw chunks | generic + SAP runtime tests | implemented |
| AC-10 | safe processor/translator references become generic observed relations | ImpEx runtime Projection v3 test | implemented |
| AC-11 | duplicate headers receive deterministic occurrence discriminators | interpreter implementation / parser behavior | implemented; executable regression gate pending |
| AC-12 | interpreter/enricher identities participate in indexing fingerprint | generic semantic-indexing tests | implemented |
| AC-13 | Projection remains generic and backend-neutral | existing Projection v3 generic relation contract | implemented |

## Negative assertions

- no corporate fixture is committed from the calibration corpus;
- no ImpEx data row is projected;
- no arbitrary macro value is projected;
- no arbitrary modifier literal value is projected;
- no unresolved macro is guessed;
- no raw-text fallback exists once an ImpEx interpreter claims an admitted source;
- no product-baseline origin is inferred;
- no Graph-specific edge contract is introduced;
- no SAP-specific Projection v3 field is introduced;
- no Solr/OpenSearch/Qdrant schema specialization is introduced;
- no Benchmark 006 tuning is part of this slice.

## Validation

Draft PR #245 exists specifically to provide executable evidence through the repository CI. Until those jobs complete successfully, this plan must not claim the repository gate green.

Required validation remains at least:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- implementation: complete for S4 canonical port
- architectural review: no known SAP/backend leak in the current seam
- executable gate: pending PR #245 CI
- global indexing contract version: unchanged; component identities are fingerprinted
- Projection v3: unchanged; generic semantic relation projection reused
- next slice after a clean gate: S5 exact cross-source resolution
