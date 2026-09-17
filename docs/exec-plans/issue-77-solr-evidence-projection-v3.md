# Exec plan — #77 Solr Evidence Projection v3 + structural retrieval

status: active
issue: #77
pr: pending
owner: repository knowledge / Solr projection

## Goal

Implement Solr Evidence Projection v3 as the generic compilation layer between canonical Repository Knowledge and Solr retrieval.

The delivery is successful only if richer canonical evidence becomes discriminative and explainable retrieval signals **without** making Solr a second semantic model, without moving authority/satisfaction into the provider, and without hardcoding Benchmark 006, SAP Commerce, a repository layout or lifecycle semantics.

Canonical direction:

```text
KnowledgeDocument / KnowledgeEvidence
              ↓
      projection compiler
              ↓
 lexical + structural + relation channels
              ↓
             Solr
              ↓
 EvidenceCandidate[] + diagnostics
              ↓
       Context Resolver
```

## Authority and required reading

- issue #77 — normative requirements and ACs;
- `docs/document-authority.md`;
- root `AGENTS.md` and applicable subtree `AGENTS.md` files;
- `CODEX_RULES.md`;
- current Repository Knowledge / Solr documentation;
- `src/agentsorch/knowledge/backends/solr.py`;
- current Solr integration tests;
- `benchmarks/006/ground-truth.json`;
- `benchmarks/006/run.sh`;
- `benchmarks/006/validate.py`;
- Part 10.1/10.2 validation checkpoint under `docs/validation/repository-knowledge-part10-local-corpus/`.

## Boundary

### Starts with

The Part 10.1/10.2 foundation merged into `main`:

- backend-neutral canonical `KnowledgeDocument`;
- canonical typed `KnowledgeEvidence`;
- lossless `canonical_payload`;
- safe repository indexing, incremental observation and removal handling;
- Projection v2 persisted and operational;
- Projection v2 Benchmark 006 result preserved as comparison baseline.

### Ends with

A safe Projection v3 that:

- compiles canonical evidence into generic retrieval channels;
- performs channel-aware Solr retrieval/ranking;
- returns bounded explainable diagnostics;
- migrates v2 snapshots safely through full rebuild;
- remains deterministic after rebuild;
- passes final real-corpus validation;
- reruns Benchmark 006 without executor execution and compares v2 versus v3 honestly.

## Frozen decisions

1. `KnowledgeDocument` and `KnowledgeEvidence` remain canonical truth.
2. `KnowledgeDocument.metadata` remains operational only.
3. `canonical_payload` remains lossless and projection-independent.
4. RepositoryIndexer remains backend-neutral.
5. Solr score remains provider relevance, not authority or `RequirementSatisfaction`.
6. Context Resolver remains owner of authority, trust, coverage and satisfaction.
7. Projection v3 is generic across languages/frameworks/domains.
8. Projection v3 must normalize relationships generically rather than know SAP Commerce, Flutter, NeuroTrack or another domain.
9. The canonical indexing contract is not bumped merely because the Solr projection changes. If a real canonical semantic change becomes necessary, stop and review it separately.
10. Projection-version tests must not pin numeric literals as the behavioral proof.
11. Benchmark 006 stays at the existing controlled candidate budget for v2/v3 comparison; budget inflation is not a ranking fix.
12. Benchmark 006 must remain executor-free during this delivery.
13. No Graph/vector/embedding/SAP/Slice03 work enters this PR.

## Known baseline

Projection v2 Benchmark 006 baseline to preserve before implementation:

```text
candidate budget         80
Recall@80                0.3333333333333333
implementation retrieval FAIL
tests retrieval          PASS
false coverage           1
executor called          false
```

The baseline is evidence, not a test fixture to optimize against with repository-specific rules.

## P0 completion evidence — 2026-08-24

This implementation run is intentionally bounded to P0 and P1. It started from
`origin/main` revision `ae6dc3b06278ea43d48a95fd5e76b4ea9ab1e820`, the merged
Part 10.1/10.2 foundation, with the branch containing only this exec plan on top.
The worktree was clean and `git rev-list --left-right --count origin/main...HEAD`
reported `0 1` before production changes.

The Projection v2 comparison baseline above remains unchanged. Benchmark 006
was inspected only as a frozen control; it was not executed or tuned in P0/P1.

### Current v2 boundary inventory

- `SolrDocumentMapper` currently combines canonical serialization, derived Solr
  field compilation and canonical hydration in
  `src/agentsorch/knowledge/backends/solr.py`;
- `SOLR_PROJECTION_VERSION` and the builtin provider default are v2;
- projection mismatch is rejected before hydration/search and causes the
  existing indexing coordinator to choose a full rebuild;
- `canonical_payload` is the stored, non-indexed lossless representation used
  to reconstruct previous canonical state;
- schema/query/ranking diagnostics are the existing v2 behavior and remain
  outside P1 except for wiring the explicit compiler boundary.

### Architecture Guardian PRECHECK

Verdict: `PASS WITH CONCERNS` for the P0/P1 slice.

Affected boundaries are canonical Repository Knowledge → derived Solr
projection, canonical read-back, projection settings/version and snapshot
compatibility. Relevant invariants are AG-02, AG-03, AG-04, AG-09, AG-12,
AG-15, AG-16 and AG-20.

The minimum safe P1 proof is:

1. an explicit deterministic compiler owns canonical → projected record;
2. canonical round-trip and exact serialized payload remain lossless;
3. compilation neither mutates nor adds derived fields to canonical metadata;
4. projection-version mismatch reports expected/actual versions and requires
   the existing full-rebuild path without bumping the indexing contract;
5. unknown/future evidence fails safely or remains opaque in canonical payload,
   never being silently rewritten as known canonical truth.

Explicitly excluded from this run are P2+ channels, relations, query mapping,
ranking/diagnostic tuning, live migration/corpus runs, Benchmark 006 execution,
NeuroTrack tuning and any SAP/Slice03/vector/graph semantics.

### P0/P1 AC evidence map

| AC | P0/P1 proof planned | Evidence location |
|---|---|---|
| AC-01 | explicit compiler + deterministic record equality | focused projection tests |
| AC-02 | canonical authority and metadata non-mutation/contamination assertions | focused projection tests |
| AC-03 (P1 portion) | dynamic mismatch observability/rebuild selection; safe migration remains P6 | focused snapshot/index tests |
| AC-11 (boundary only) | no Resolver/lifecycle/provider-satisfaction changes in diff | Architecture Guardian review |
| AC-13 | exact canonical payload + semantic round-trip equality | focused projection tests |
| AC-16 (precheck only) | production diff scan contains no benchmark/repository vocabulary | Architecture Guardian review |
| AC-18 (P0 only) | v2 baseline preserved without benchmark execution | this completion evidence |
| AC-20 (P0/P1) | diff contains no future-slice semantics | Architecture Guardian review |

## Primary code areas

Expected areas include, subject to current repository structure:

- `src/agentsorch/knowledge/backends/solr.py`;
- a projection/compiler module if separation is needed to keep mapping responsibility explicit;
- Solr bootstrap/schema/configuration owned by the repository;
- Solr provider query compilation and diagnostics;
- `tests/test_solr.py` and focused Repository Knowledge projection tests;
- live Solr integration tests;
- `benchmarks/006/*` only where generic diagnostics/comparison reporting must evolve;
- validation artifacts/docs only after the relevant run is complete.

Do not move canonical extraction logic into Solr-specific code.

---

# Phase 0 — Baseline lock + conformance precheck

## Objective

Freeze the comparison point and prove the implementation branch begins from the merged Part 10.1/10.2 foundation without silently changing benchmark controls.

## Work

- record branch base revision from `main`;
- inspect current v2 mapper/query/schema boundaries;
- inventory existing projected fields and Solr diagnostics;
- record current Benchmark 006 v2 baseline in the exec-plan completion evidence without reranking/tuning it;
- identify the current snapshot/projection mismatch behavior;
- run Architecture Guardian PRECHECK for issue #77 boundaries;
- create an `AC -> phase -> test/evidence` implementation map before production changes.

## Exit gate

- no unresolved architectural ownership question between canonical model, projection, provider and Resolver;
- baseline controls are recorded;
- no benchmark-specific implementation proposal survives precheck.

## ACs primarily prepared

- AC-02, AC-11, AC-16, AC-18, AC-20.

---

# Phase 1 — Explicit projection compiler + v3 contract

## Objective

Isolate deterministic canonical → Solr projection and introduce Projection v3 without changing canonical truth.

## Work

- introduce/evolve an explicit projection compiler boundary;
- compile a `KnowledgeDocument` into a projected Solr record deterministically;
- preserve `canonical_payload` exactly;
- move projection-only derivation out of canonical metadata paths;
- evolve projection version semantics to v3;
- make projection mismatch observable;
- ensure identical canonical input + projection configuration produces identical projected output;
- establish safe handling for unknown/future typed evidence.

## Tests

- deterministic projection fixture;
- canonical round-trip equality;
- canonical metadata contamination negative test;
- dynamic projection-version-change behavior test;
- unknown evidence remains canonical/lossless and projection-safe.

## Exit gate

Projection v3 records can be compiled and round-tripped before any ranking optimization exists.

## P1 completion evidence — 2026-08-24

Status: `CLOSED` after the ADR 0027 canonical-contract remediation completed on
2026-08-25. P2 was not started.

### ADR 0027 remediation implementation

ADR 0027 resolves the previously recorded contract gap by making the smallest
canonical change: `KnowledgeEvidence.lexical.exact_identifiers` now persists
the source-proven per-chunk facts already produced by full-source lexical
analysis. It does not persist lexer state, masks, parser dumps or source bytes.
`RepositoryIndexer` writes the typed evidence into each `KnowledgeDocument`,
including non-initial chunks, and remains backend-neutral.

This genuine canonical semantic change evolves the indexing contract from v21
to v22. It is independent from Solr Projection v3. A prior canonical payload
without the new evidence family remains readable as empty evidence and is not
silently enriched; an incompatible indexing fingerprint selects the established
full-rebuild path before loading the stale corpus for incremental sync.

`RepositoryIndexResult.lexical_identifier_observations` no longer has another
responsibility and was removed. `SolrProjectionCompiler.compile(document)` now
has only the canonical document as its runtime input and compiles exact content
identifiers from canonical evidence. `canonical_payload` remains the exact
serialized document, while `KnowledgeDocument.metadata` remains operational.

Metadata was rejected because the facts are semantic; the sidecar was rejected
because it created a second projection authority; isolated chunk re-lexing was
rejected because it loses opening lexical state; and lexically self-contained
chunking was rejected because it would alter cross-language chunk identities
and boundaries when the existing fact can be represented losslessly. These are
the implementation consequences of ADR 0027, not a new decision in this plan.

### P1 AC -> test -> evidence

| AC | Test/evidence | Result |
|---|---|---|
| AC-01 | `test_projection_compiler_accepts_only_canonical_document_input`; `test_projection_compiler_is_deterministic_lossless_and_metadata_safe`; `test_full_rebuild_uses_canonical_full_source_lexical_evidence` in `tests/test_solr.py` | PASS: explicit deterministic canonical-only compiler and canonical-corpus rebuild |
| AC-02 | `test_result_and_telemetry_are_backend_neutral_and_serializable` in `tests/test_repository_indexing.py`; deterministic/lossless compiler test in `tests/test_solr.py` | PASS: canonical authority is complete and metadata has no semantic leakage |
| AC-03 (P1) | `test_contract_version_participates_in_fingerprint_without_mutating_projection`; `test_indexing_contract_mismatch_forces_rebuild_before_loading_corpus`; `test_projection_version_mismatch_is_observable_and_forces_rebuild` | PASS: independent version axes, observable mismatch and existing rebuild selection |
| AC-11 (P1 boundary) | changed-path/diff audit; no `ContextResolver`, lifecycle, satisfaction, authority or coverage production file changed | PASS |
| AC-13 | `test_knowledge_evidence_mapping_round_trip_is_lossless`; `test_lexical_evidence_round_trip_is_deterministic_and_deduplicated`; `test_previous_canonical_payload_without_lexical_evidence_is_readable`; canonical payload assertions in the compiler/rebuild tests | PASS: current payload is lossless and prior payloads remain readable without guessed facts |
| AC-16 (P1 boundary) | production diff vocabulary/scope audit | PASS: no benchmark, repository, framework, language or domain-specific rule |
| AC-20 (P1) | changed-path/diff audit plus Architecture Guardian REVIEW | PASS: no P2+ channel, relation, query, ranking, diagnostic or budget behavior |

### Required Phase 1 architectural proof

| Required proof | Test/evidence | Result |
|---|---|---|
| compiler has no external semantic observation input | signature inspection for `SolrProjectionCompiler.compile` and `SolrDocumentMapper.to_solr`; production references removed | PASS |
| identical canonical document + configuration yields an identical record | `test_projection_compiler_is_deterministic_lossless_and_metadata_safe` | PASS |
| canonical-corpus rebuild is independent of the removed sidecar | `test_full_rebuild_uses_canonical_full_source_lexical_evidence` | PASS |
| non-initial chunk preserves source-aware lexical behavior | `test_non_initial_chunk_uses_canonical_source_proven_lexical_evidence` plus JS/template, Python/docstring, Java/text-block and Groovy source-aware regressions | PASS |
| canonical lexical evidence round-trips deterministically | `test_knowledge_evidence_mapping_round_trip_is_lossless`; `test_lexical_evidence_round_trip_is_deterministic_and_deduplicated` | PASS |
| `canonical_payload` remains lossless | deterministic compiler, canonical reader and full-rebuild reconstruction assertions | PASS |
| `KnowledgeDocument.metadata` remains operational | repository-result and compiler metadata negative assertions | PASS |
| projection mismatch remains observable and selects rebuild | `test_projection_version_mismatch_is_observable_and_forces_rebuild` | PASS |
| no P2+ behavior enters the remediation diff | changed paths and production diff review | PASS |

Validation evidence for the remediation:

```text
focused Repository Knowledge + Solr loop            151 passed
git diff --check                                    PASS
ruff check src tests                                PASS
mypy src/agentsorch                                 PASS
pytest -q                                           848 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q         848 passed, 1 skipped; 85.46%
python -m build                                     PASS
python scripts/verify_repository_guidance.py        PASS
Benchmark 006                                       NOT RUN (explicit scope boundary)
Context Resolver                                    NOT CHANGED
```

### Independent P1 audit residual finding — resolved 2026-08-25

The independent P1 audit returned `PASS WITH FINDINGS` after the ADR 0027
remediation because `solr_projection.py` still re-ran lexical source extraction
for a supported-language document without canonical lexical evidence when its
first line was line 1. This did not restore the removed sidecar, but it left
source-observation responsibility in the backend projection layer.

The fallback is now removed. For every language covered by the source-aware
lexical policy, `content_identifiers_exact` is exclusively the normalized
projection of `KnowledgeEvidence.lexical.exact_identifiers`. Empty or absent
canonical evidence produces an empty projected field for both initial and
non-initial chunks; Solr does not reconstruct missing facts. The existing
generic projection behavior remains unchanged only for languages outside that
policy.

Current-contract Solr fixtures now provide typed lexical evidence explicitly,
using the repository-owned lexical analysis helper only while arranging the
fixture. Legacy fixtures provide empty evidence and prove fail-closed behavior.
`test_projection_compiler_accepts_only_canonical_document_input` also proves
that the Solr projection module does not import the lexical source extractor.

```text
P1 independent audit                  PASS WITH FINDINGS
projection lexical fallback removed  PASS
P1 final status                       PASS / CLOSED
residual P1 findings                  NONE
```

Residual-finding validation evidence:

```text
focused Solr/Repository Knowledge loop             112 passed
git diff --check                                    PASS
ruff check src tests                                PASS
mypy src/agentsorch                                 PASS
pytest -q                                           849 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q         849 passed, 1 skipped; 85.45%
python -m build                                     PASS
python scripts/verify_repository_guidance.py        PASS
Benchmark 006                                       NOT RUN (explicit scope boundary)
Context Resolver                                    NOT CHANGED
```

### Superseded Phase 1 audit finding - canonical lexical contract gap

The audit found that the compiler boundary delivered in P1 is not exclusively
`KnowledgeDocument + projection configuration -> ProjectedKnowledgeRecord`.
`SolrProjectionCompiler.compile()` accepts `lexical_identifiers`, and
`SolrIndexStore` supplies that argument from the non-serialized
`RepositoryIndexResult.lexical_identifier_observations` sidecar.

The current canonical contract cannot preserve the same semantics for an
arbitrary non-initial chunk without that sidecar:

- full-source lexical analysis computes the opening string/comment/template
  state before projecting `LexicalChunkProjection` onto each chunk;
- `KnowledgeDocument.content` intentionally preserves only the raw chunk;
- `KnowledgeDocument.evidence` does not contain the lexical mask, opening state
  or complete exact content identifiers;
- `KnowledgeDocument.provenance.source_checksum` proves source identity but is
  opaque and cannot reconstruct missing source bytes or lexical state;
- therefore identical chunk text can denote executable identifiers in one
  source and quoted/comment prose in another, depending only on source content
  before `line_start`.

Re-lexing every non-initial chunk as if it starts in code creates false exact
identifiers. Returning no identifiers for such chunks silently removes the
existing full-source lexical capability. Mining only the currently typed
structural evidence loses ordinary executable identifiers that are not modeled
as symbols, relations or framework evidence and would also begin P2 semantics.
Passing the sidecar, consulting the workspace or hiding observations in
projection configuration leaves a second semantic source outside the canonical
payload.

The semantically safe options require an explicit canonical decision, such as
representing the observed per-chunk lexical facts as typed canonical evidence,
or changing the canonical chunking contract so every projected chunk is
lexically self-contained. Either option changes canonical indexing semantics
and requires a separately reviewed contract version, compatibility/read path
and semantic regression proof.

Per the issue #77 frozen decision and the audit remediation stop condition, no
canonical model, indexing contract, compiler/store wiring or test was changed
in this remediation attempt. The contract gap is recorded before any such
evolution. The prior P1 Architecture Guardian PASS and P1 completion claim are
superseded for this finding.

Implementation decisions:

- `src/agentsorch/knowledge/backends/solr_projection.py` now owns the explicit
  `SolrProjectionCompiler -> ProjectedKnowledgeRecord` boundary;
- canonical hydration is isolated in `SolrCanonicalDocumentReader`, so the
  compiler cannot acquire reader/governance responsibilities;
- `SolrDocumentMapper` remains as a compatibility facade for foundation callers;
- `SolrIndexStore` persists compiler output directly;
- `SOLR_PROJECTION_VERSION` and the builtin Solr provider default move to v3;
- `INDEXING_CONTRACT_VERSION`, canonical models, Solr schema, v2 query mapping,
  ranking weights and Benchmark 006 controls remain unchanged;
- mismatch diagnostics preserve expected/actual projection versions and the
  existing coordinator selects full rebuild dynamically;
- an unknown future canonical evidence family is rejected fail-closed during
  hydration without rewriting the stored payload.

Historical AC evidence at the time of the Phase 1 audit finding (superseded by
the remediation evidence above):

| AC | Test/evidence | Result |
|---|---|---|
| AC-01 | required compiler-input, deterministic-record, canonical-corpus rebuild and non-initial-chunk proofs | BLOCKED by the canonical lexical contract gap above; the existing deterministic fixture omits the external-input path |
| AC-02 | `test_projection_compiler_is_deterministic_lossless_and_metadata_safe` still proves metadata immutability, but the store wiring reads the transient lexical sidecar | PARTIAL; canonical authority is not proved |
| AC-03 (P1) | `test_projection_version_mismatch_is_observable_and_forces_rebuild`; builtin version uses the shared constant | PASS; P6 migration safety still pending |
| AC-11 (boundary) | production diff does not touch Resolver/lifecycle/satisfaction | PASS; unaffected by this finding |
| AC-13 | exact canonical JSON plus semantic reader round-trip equality | PASS |
| AC-16 (P1 boundary) | production diff scan has no benchmark/repository/domain vocabulary | PASS; no benchmark-specific remediation was introduced |
| AC-20 (P1) | audit stop record plus unchanged production diff | PASS; no P2+ behavior was introduced |

Historical architectural proof status before ADR 0027 implementation:

| Required proof | Test/evidence | Result |
|---|---|---|
| compiler has no external semantic observation input | `SolrProjectionCompiler.compile(..., lexical_identifiers=...)` and `SolrIndexStore._upsert_documents()` wiring | BLOCKED; the audited input still exists |
| identical canonical document + configuration yields an identical record | `test_projection_compiler_is_deterministic_lossless_and_metadata_safe` covers the no-sidecar fixture only | BLOCKED; callers can supply different transient observations for the same canonical input |
| canonical-corpus rebuild is independent of `RepositoryIndexResult.lexical_identifier_observations` | `test_full_rebuild_consumes_transient_full_source_lexical_observations` | BLOCKED; the existing test proves the opposite boundary |
| non-initial chunk preserves correct lexical behavior without a second Solr truth source | `test_supported_chunk_without_full_source_lexical_projection_fails_closed` plus the full-rebuild sidecar test | BLOCKED; the canonical chunk lacks its opening lexical state |
| `canonical_payload` remains lossless | `test_projection_compiler_is_deterministic_lossless_and_metadata_safe` and semantic reader round-trip | PASS |
| `KnowledgeDocument.metadata` remains operational and free of derived fields | `test_projection_compiler_is_deterministic_lossless_and_metadata_safe`; `test_full_rebuild_consumes_transient_full_source_lexical_observations` | PASS |
| projection mismatch remains observable and selects the existing rebuild | `test_projection_version_mismatch_is_observable_and_forces_rebuild` | PASS |
| no P2+ behavior enters the remediation diff | production/test diff is empty; only this P1 audit record changed | PASS |

Validation evidence:

```text
focused P0 baseline before production change        67 passed
focused P1 loop                                     82 passed
ruff check src tests                                PASS
mypy src/agentsorch                                 PASS
pytest -q                                           844 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q         844 passed, 1 skipped; 85.45%
python -m build                                     PASS
python scripts/verify_repository_guidance.py        PASS
git diff --check                                    PASS
Benchmark 006                                       NOT RUN (explicit scope boundary)
NeuroTrack tuning                                   NOT PERFORMED
```

Architecture Guardian PRECHECK verdict before ADR 0027 resolved the contract
decision: `BLOCK`. The 2026-08-25 remediation PRECHECK was
`PASS WITH CONCERNS`; its minimum proof is captured above.
AG-02, AG-03, AG-04, AG-09, AG-12, AG-16, AG-17 and AG-20 prevent replacing
the sidecar with another non-canonical input or discarding non-initial-chunk
semantics. The block requires a canonical contract decision before production
implementation can resume. P2 channels, P3 relations, P4/P5
query/ranking/diagnostics, P6 live migration safety, P7 real corpus and P8
Benchmark 006 remain pending and were not started by this remediation.

## ACs

- AC-01, AC-02, AC-03, AC-13.

---

# Phase 2 — Generic lexical + structural channels

## Objective

Project stronger source semantics into stable generic channel families while preserving separation between code identity and prose.

## Channels

Implement/evaluate where canonical evidence exists:

- content;
- exact identifiers;
- symbols + generic symbol kinds;
- path/source segments;
- canonical technical roles;
- routes;
- imports/dependencies;
- typed documentation terms;
- generic structural descriptors.

## Required invariants

- documentation/comments/strings do not regain exact-identifier authority;
- technical role is projected only when canonically established;
- no repository-layout or framework-specific ranking rule is introduced;
- path is a retrieval signal, not authority;
- framework/domain details remain canonical evidence and are normalized only into generic search semantics.

## Tests

Neutral fixtures must prove:

- exact identifier separate from prose;
- symbol identity projected independently from broad content;
- canonical technical role projected without filename inference in Solr;
- documentation contributes recall but not exact identifiers;
- route/import/structural channels are diagnosable.

## Exit gate

All non-relation v3 channel families are deterministic and covered independently of Benchmark 006.

## ACs

- AC-04, AC-05, AC-06, AC-08.

## P2 completion evidence — 2026-08-25

Status: `CLOSED`. Phase 3 was not started.

The compiler now emits explicit, deterministic non-relation channel fields from
canonical input already available in `KnowledgeDocument` and
`KnowledgeEvidence`:

```text
content                              <- KnowledgeDocument.content
content_identifiers_exact            <- KnowledgeEvidence.lexical
symbols / symbol_types / tokens      <- canonical symbol names + kinds
path_text / path_segments            <- canonical repository-relative path
technical_role                       <- canonical technical role only
route methods / paths / mechanisms   <- typed canonical routes
import_targets                       <- typed canonical import sources
dependency_targets                   <- typed manifest dependencies
documentation_text                   <- typed canonical documentation
structural_tokens                    <- canonical source/section/manifest descriptors
```

`RelationEvidence` is deliberately not consumed by these helpers. Imports and
manifest dependencies are flat P2 channel views; no relation type/target pair,
edge token or relation diagnostic exists. The existing query mapper, ranking,
boosts and diagnostics do not reference the new fields.

### P2 AC -> test -> evidence

| AC | Tests | Implementation/evidence | Result |
|---|---|---|---|
| AC-04 | `test_p2_generic_channels_are_deterministic_and_canonical_only`; `test_documentation_and_comments_never_enter_exact_identifier_channel`; existing RepositoryIndexer lexical hygiene suite | `content_identifiers_exact` is compiled only from canonical `LexicalEvidence`; documentation has its own field | PASS |
| AC-05 | `test_p2_generic_channels_are_deterministic_and_canonical_only` | existing `symbols`/`symbol_types` plus deterministic `symbol_tokens=kind:name` | PASS |
| AC-06 | `test_projection_does_not_infer_technical_role_from_path` | compiler copies only `KnowledgeDocument.technical_role`; path remains a separate signal | PASS |
| AC-08 (P2) | `test_p2_generic_channels_are_deterministic_and_canonical_only`; `test_missing_canonical_evidence_keeps_p2_channels_empty`; `test_p2_schema_exposes_generic_channels_as_indexed_stored_fields`; schema validation tests | route/import/manifest-dependency/documentation/structural fields are explicit, indexed and fail closed | PASS; relation portion remains P3 |

### P2 negative evidence

- the P2 implementation and completion diff introduced no relation type,
  target, token or edge projection; relation normalization was added only by
  the separately bounded P3 diff;
- production diff does not touch query construction, field boosts, ranking,
  diagnostics, candidate budget, `ContextResolver` or canonical indexing;
- `canonical_payload` equality and metadata non-contamination remain explicit
  in the neutral P2 fixture;
- no source parser, repository/domain vocabulary or benchmark rule was added to
  Solr.

### P2 validation evidence

```text
focused P2 + affected Repository Knowledge loop     132 passed
git diff --check                                    PASS
ruff check src tests                                PASS
mypy src/agentsorch                                 PASS
pytest -q                                           854 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q         854 passed, 1 skipped; 85.48%
python -m build                                     PASS
python scripts/verify_repository_guidance.py        PASS
Benchmark 006                                       NOT RUN (explicit scope boundary)
Context Resolver                                    NOT CHANGED
```

### P2 Architecture Guardian REVIEW

Verdict: `PASS`.

Scope reviewed: canonical Repository Knowledge to non-relation Solr channel
compilation, schema declaration/validation and neutral regression fixtures.
Invariants checked: AG-03, AG-04, AG-09, AG-12, AG-16, AG-17 and AG-20.

Findings: none. Missing P2 regression proof: none. Scope drift: none. Relation
normalization, query mapping, ranking/boosts, matched-channel diagnostics,
candidate budget, canonical contracts, source parsing, `ContextResolver` and
Benchmark 006 remain unchanged.

---

# Phase 3 — Generic relationship normalization

## Objective

Compile typed canonical evidence into searchable generic relation semantics that future domain packs can reuse unchanged.

## Work

Normalize applicable canonical evidence into a projection equivalent to:

```text
relation_type
relation_target
paired relation token/edge
```

Initial canonical relation sources include at least applicable:

- calls;
- references;
- imports;
- existing route/structural relationships where semantically valid.

The mechanism must be extensible to future canonical relations such as:

```text
extends
implements
depends_on
configured_by
includes
populates
converts
indexes
```

without creating SAP-specific Solr schema branches.

## Tests

- relation type and target are emitted deterministically in the projected record;
- relation target is present in an indexed/searchable Solr schema field, without
  enabling it in query mapping yet;
- same target under different relation types remains distinguishable;
- relation type/target pairing is preserved deterministically by the paired
  token/edge in the projected record;
- unknown future evidence does not corrupt projection.

P3 does not prove consumption of that pairing by retrieval diagnostics or
ranking. Integration of the paired relation representation into diagnostics,
including bounded relation-match explainability, belongs to P5. Neutral proof
of caller/reference ranking value also belongs to P5.

## Exit gate

The projection can consume generic relation semantics without knowing the technology that produced them.

## ACs

- AC-07 and relation portions of AC-08.

## P3 completion evidence — 2026-08-25

Status: `CLOSED`. Phase 4 was not started.

`SolrProjectionCompiler` now consumes only explicit typed canonical evidence
and emits these rebuildable relation views:

```text
CallEvidence.target                         -> calls:<target>
ReferenceEvidence.target                    -> references:<target>
ImportEvidence.source                       -> imports:<target>
RelationEvidence.dependencies[]             -> depends_on:<target>
ManifestDependencyEvidence.identity         -> depends_on:<target>
```

`relation_types` and `relation_targets` provide independently searchable flat
views. `relation_tokens` is the authoritative projected pairing view: each
deduplicated token is encoded as `relation_type:target`, so calls and references
to the same target cannot collapse. Canonical `KnowledgeEvidence` remains the
only relation authority; the P2 `import_targets` and `dependency_targets` fields
are not read by relation compilation.

### P3 AC -> test -> evidence

| AC | Tests | Implementation/evidence | Result |
|---|---|---|---|
| AC-07 | `test_p3_relations_are_deterministic_paired_and_canonical_only`; `test_import_relations_do_not_depend_on_language_or_framework`; `test_missing_relation_evidence_keeps_p3_channels_empty`; `test_p3_schema_exposes_searchable_stored_relation_fields`; existing `test_unknown_future_evidence_fails_closed_without_rewriting_canonical_payload` | `_canonical_relations` maps only typed canonical targets into generic type/target/token views; pair deduplication uses the complete `(type, target)` key; schema fields are indexed, stored and multi-valued | PASS |
| AC-08 (relation portion) | `test_p3_relations_are_deterministic_paired_and_canonical_only`; `test_import_relations_do_not_depend_on_language_or_framework` | canonical imports and dependencies normalize without language, framework, repository or domain branches | PASS |
| AC-08 (P2 + P3) | P2 channel suite plus P3 relation suite | route/import/documentation/structural and relation portions are now covered by deterministic canonical projection | PASS / COMPLETE |

### P3 negative evidence

- the P3 completion diff contained no query mapping or configured relation
  boosts; the temporary P3-only negative assertion was retired when P4
  intentionally made the fields queryable, without changing P3 projection
  semantics;
- canonical payload equality and metadata non-contamination are asserted in the
  paired-edge fixture;
- absence of relation evidence emits empty relation channels, while the
  existing canonical reader test keeps unknown/future evidence fail-closed;
- existing projection-version mismatch coverage continues selecting the safe
  rebuild path;
- production code contains no source parsing, benchmark/repository/domain
  vocabulary, relation inference from metadata/path/content, or P4/P5 behavior.

### P3 validation evidence

```text
focused P3 + affected Repository Knowledge loop      80 passed
git diff --check                                     PASS
ruff check src tests                                 PASS
mypy src/agentsorch                                  PASS
pytest -q                                            862 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q          862 passed, 1 skipped; 85.49%
python -m build                                      PASS
python scripts/verify_repository_guidance.py         PASS
origin/main...HEAD before implementation             0 behind, 7 ahead
Benchmark 006                                        NOT RUN (explicit scope boundary)
Context Resolver                                     NOT CHANGED
```

### P3 Architecture Guardian REVIEW

Verdict: `PASS`.

Scope reviewed: typed canonical call/reference/import/dependency evidence to
generic paired Solr relation projection, schema declaration/validation, neutral
fixtures and P3 documentation.

Invariants checked: AG-03, AG-04, AG-09, AG-12, AG-16, AG-17 and AG-20.

Findings: none. Missing P3 regression proof: none. Scope drift: none. The paired
token remains derived and rebuildable; canonical evidence retains authority.
Phase 4 query mapping, ranking/boosts, Phase 5 diagnostics, candidate budget,
canonical contracts, source parsing, `ContextResolver` and Benchmark 006 remain
unchanged.

---

# Phase 4 — Channel-aware Solr query compilation

## Objective

Allow existing `ContextQueryPlan` signals to use Projection v3 channels without building a second query planner.

## Work

- map exact terms to exact identifier/symbol opportunities;
- map semantic terms to content/documentation recall;
- allow matching relation targets, routes/imports and compatible technical roles;
- keep direct references structurally distinct where current provider contracts support them;
- preserve bounded deterministic query construction;
- retain provider independence above the Solr adapter.

## Forbidden

- reconstructing a competing `ContextQueryPlan` in Solr;
- interpreting lifecycle stage names as ranking rules;
- treating role/path matches as satisfaction;
- adding benchmark ground-truth source hints.

## Tests

- exact signal reaches structural channels;
- semantic term still supports lexical recall;
- relation-target signal participates without overriding unrelated query semantics;
- same query plan compiles deterministically;
- provider output stays ordinary `EvidenceCandidate[]`.

## Exit gate

V3 channels are actually queryable through the existing provider boundary before ranking weights are optimized.

## ACs

- AC-09, AC-11.

## P4 completion evidence — 2026-08-25

Status: `CLOSED`. Phase 5 was not started.

The existing typed Solr query compiler now extends each current `QuerySignal`
type with a fixed compatible Projection v3 field set:

```text
exact       -> existing exact identifier/symbol fields
semantic    -> existing semantic fields + documentation_text
reference   -> existing reference fields + path/route/import/dependency/
               flat relation target fields
hint        -> existing hint fields + route method/mechanism fields
```

`_typed_query_entries` remains the only provider-local consumption of
`SearchIntent`; no second plan or signal classification layer was introduced.
The v3 field lists are finite and deterministic. Each newly enabled field uses
a neutral field contribution and inherits only the existing signal multiplier;
no new field boost, ranking weight or tuning knob was added.

### P4 AC -> test -> evidence

| AC | Tests | Implementation/evidence | Result |
|---|---|---|---|
| AC-09 | `test_p4_flat_identifier_channels_match_projected_values_under_schema_analyzer`; `test_p4_semantic_channels_match_projected_text_under_schema_analyzer`; `test_p4_raw_signals_never_query_unconstructable_prefixed_tokens`; `test_p4_same_bounded_plan_compiles_deterministically_without_budget_change`; existing `test_query_mapping_preserves_signal_types_until_solr_fields` | `_V3_QUERY_FIELDS_BY_SIGNAL_TYPE` extends `_typed_query_clause` without changing `_typed_query_entries`; behavioral tests connect actual projected values, declared index/query analyzers and generated clauses | PASS |
| AC-11 (P4 boundary) | `test_p4_raw_signals_never_query_unconstructable_prefixed_tokens`; existing `test_knowledge_search_provider_normalizes_backend_results`; `test_search_requirement_contains_only_retrieval_allocation_hints`; `test_solr_provider_resolver_and_satisfaction_require_structural_implementation` | provider output remains ordinary `EvidenceCandidate[]`; query fields do not add satisfaction/coverage, authority, capabilities or Resolver policy | PASS |

### P4 negative evidence

- reference-only flat relation/structural fields remain distinct from exact and
  semantic mappings; direct references are not collapsed into broad discovery;
- duplicate existing signals compile once, the fixed field expansion is finite,
  deterministic and `rows` remains exactly the existing candidate limit;
- new channel clauses have neutral field contribution and are absent from
  configurable `field_boosts`;
- new projected fields are not requested by `fl` for `_matches`, so P5
  matched-channel diagnostics/alignment were not started;
- production code contains no lifecycle, language, framework, repository,
  domain or benchmark-specific query rule.

### Residual P4 finding correction — 2026-08-25

The initial P4 mapping incorrectly emitted raw clauses for paired/prefixed
`identifier_ci` values:

```text
symbol_tokens     stores kind:name
relation_tokens   stores relation_type:target
structural_tokens stores descriptor_type:value
```

Because `identifier_ci` uses `KeywordTokenizer` plus lowercase filtering, a raw
signal cannot match those complete stored keywords. The current signal contract
does not provide the missing kind/type/prefix. The correction therefore removes
all three fields from raw query mapping rather than inventing that information.
P3 projection and schema remain unchanged; valid flat fields continue to be
queried.

Behavioral evidence now proves the full compatibility chain:

```text
SolrProjectionCompiler output
  -> schema index analyzer tokens
  -> schema query analyzer tokens from generated clauses
  -> non-empty compatible intersection
```

The same fixture proves the prefixed projected values exist while their fields
are absent from raw clauses and telemetry. Residual P4 findings after this
correction: `NONE`.

### P4 validation evidence

```text
focused P4 + affected query/provider loop             83 passed
git diff --check                                      PASS
ruff check src tests                                  PASS
mypy src/agentsorch                                   PASS
pytest -q                                             865 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q           865 passed, 1 skipped; 85.51%
python -m build                                       PASS
python scripts/verify_repository_guidance.py          PASS
origin/main...HEAD before implementation              0 behind, 9 ahead
Benchmark 006                                         NOT RUN (explicit scope boundary)
Context Resolver                                      NOT CHANGED
RequirementSatisfaction                               NOT CHANGED
candidate budget                                      NOT CHANGED
```

### P4 Architecture Guardian REVIEW

Verdict: `PASS`.

Scope reviewed: existing typed `SearchIntent`/`QuerySignal` compilation into
fixed compatible Projection v3 Solr fields, compiler/schema/query-analyzer
compatibility, neutral query clauses, provider boundary regressions and P4
documentation after the residual finding correction.

Invariants checked: AG-01, AG-02, AG-03, AG-09, AG-10, AG-12, AG-16, AG-17 and
AG-20.

Findings: none; residual P4 findings: none. Missing P4 regression proof: none.
Scope drift: none. Query mapping remains provider-local and consumes the
existing plan unchanged. Raw signals only reach fields whose index/query
analyzers can match the actually projected value; paired/prefixed P3 fields
remain unchanged and fail closed until a complete token is available. The diff
does not modify existing field boosts, alignment/match classification,
diagnostics, satisfaction/coverage, `ContextResolver`, candidate budget,
canonical contracts or source parsing. Phase 5 and Benchmark 006 remain
unstarted.

---

# Phase 5 — Structural ranking + bounded explainability

## Objective

Make stronger generic structure capable of outranking shallow lexical similarity and make that decision auditable.

## Work

Introduce generic, documented ranking contributions for applicable channel families:

- exact identifier;
- symbol;
- relation target/type;
- route/import structure;
- compatible technical role;
- path/source;
- content;
- documentation.

Numeric weights are implementation decisions that require neutral deterministic evidence. They are not benchmark constants.

Expose bounded diagnostics sufficient to answer:

- which channels matched;
- which query signals matched those channels;
- pre-cutoff rank;
- returned/not-returned state;
- truncation/output limit;
- enough score/channel data to compare candidate A versus candidate B.

Do not expose unbounded Solr explain output or private reasoning.

## Neutral ranking Harness

At minimum prove outside NeuroTrack:

1. exact identifier beats generic prose-only similarity;
2. symbol match beats unrelated same-domain content;
3. relation-target match improves the genuine caller/reference candidate;
4. technical role can refine comparable candidates but cannot fabricate satisfaction;
5. documentation can improve recall while staying weaker than exact structural identity;
6. relation type differences remain diagnosable.

## Exit gate

Every ranking rule motivated by a benchmark observation also has a neutral non-NeuroTrack fixture proving generic value.

## ACs

- AC-10, AC-11, AC-12, AC-16.

## P5 implementation evidence — 2026-08-25

Status: `CLOSED`. Phase 6 was not started.

### P5 Architecture Guardian PRECHECK

Verdict: `PASS WITH CONCERNS`.

Affected boundary: existing `SearchIntent` / `QuerySignal` compilation into
Solr ranking, projected response fields, provider relevance and
`SearchResult`/`EvidenceCandidate` diagnostics. Canonical Repository Knowledge
and Context Resolver policy are outside the change.

Invariants at risk: AG-02, AG-03, AG-09, AG-10, AG-12, AG-15, AG-16, AG-17 and
AG-20. The minimum safe proof requires neutral result ordering rather than
constant inspection, diagnostics derived from actually returned projection
fields, preserved relation pairing, explicit output bounds/truncation, and
negative evidence that relevance does not become authority, coverage or
satisfaction.

P6 migration, canonical contracts, RepositoryIndexer, Resolver policy,
RequirementSatisfaction, candidate budget, lifecycle behavior, real-corpus
validation and Benchmark 006 remain explicitly excluded.

### Implemented ranking and diagnostic boundary

The existing fielded Solr query remains the ranking mechanism. P5 replaces the
P4 neutral contribution for compatible v3 flat fields with one generic,
documented hierarchy:

```text
exact canonical identifier / symbol
        > relation target
        > route path / import / dependency
        > route method or mechanism
        > path and technical-role refinement
        > content / documentation recall
```

Weights remain provider configuration and are emitted with per-signal factors
in bounded query telemetry. No raw signal was reconnected to `symbol_tokens`,
`relation_tokens` or `structural_tokens`. `relation_tokens` is requested only
as projected diagnostic evidence: after a flat `relation_target` match, the
backend selects complete stored edges having that exact target, retaining the
canonical projected relation type instead of inferring one from the query.

Returned candidates carry provider-local score, pre-cutoff rank, returned and
output-truncation state, matched channel values/weights, query-signal to channel
traces and paired relation edges. Passive not-returned candidates use the
existing optional diagnostic window. Detail is bounded to 32 matched signals,
eight values per channel, 16 relation edges and 256 characters per value; both
candidate-window and match-detail truncation are explicit. Solr raw `explain`
is neither requested nor exposed.

### P5 AC -> test -> evidence

| AC | Tests | Implementation/evidence | Result |
|---|---|---|---|
| AC-10 | `test_exact_identifier_match_outranks_shallow_prose`; `test_symbol_match_outranks_same_domain_content_without_symbol_identity`; `test_relation_target_outranks_lexical_noise_and_preserves_edge_pairing`; `test_role_path_and_documentation_refine_relevance_without_authority` | neutral behavioral transport evaluates the generated fielded query against actual `SolrProjectionCompiler` records; `_V3_SIGNAL_FIELD_FACTORS` and validated field boosts establish the generic hierarchy | PASS |
| AC-11 (P5 boundary) | `test_role_path_and_documentation_refine_relevance_without_authority`; `test_knowledge_search_provider_normalizes_backend_results`; existing `test_search_requirement_contains_only_retrieval_allocation_hints` and RequirementSatisfaction suite | diagnostics remain `SearchResult.metadata` and survive ordinary `EvidenceCandidate` normalization; no authority/coverage/satisfaction output or Resolver policy change | PASS |
| AC-12 | `test_relation_target_outranks_lexical_noise_and_preserves_edge_pairing`; `test_p5_diagnostics_are_deterministic_bounded_and_explicitly_truncated`; existing `test_diagnostic_window_observes_pre_cutoff_order_without_expanding_core_output` | `_matches` reads only returned projected fields; `_diagnostic_metadata` reports provider score, rank, returned state, limits and explicit truncation without raw explain | PASS |
| AC-16 | all P5 ranking fixtures above plus production diff audit | fixtures and production policy use neutral identifiers, roles, paths and relations; no benchmark, repository, language, framework or domain vocabulary enters ranking | PASS |

### P5 negative evidence

- `relation_tokens`, `symbol_tokens` and `structural_tokens` remain absent from
  raw query clauses; paired relation tokens are diagnostic inputs only;
- the Solr response field list was expanded only with existing Projection v3
  fields needed to verify matches; schema and projection representation are
  unchanged;
- provider diagnostics contain no authority, coverage,
  `RequirementSatisfaction`, lifecycle transition or Context Resolver policy;
- `rows` remains bounded by the existing output limit or explicitly configured
  diagnostic window; `SearchScope.max_results` and repository candidate defaults
  are unchanged;
- Benchmark 006 and real-corpus/P6 migration harnesses were not executed.

### P5 validation evidence

```text
focused P5 + affected Solr/provider/requirement loop  84 passed
git diff --check HEAD^ HEAD                          PASS
ruff check src tests                                PASS
mypy src/agentsorch                                 PASS
pytest -q                                           867 passed, 1 skipped
pytest --cov=agentsorch --cov-branch ... -q         867 passed, 1 skipped; 85.57%
python -m build                                     PASS
python scripts/verify_repository_guidance.py        PASS
branch sync before P5 implementation                0 behind origin/main
Benchmark 006                                       NOT RUN (explicit scope boundary)
Context Resolver policy                             NOT CHANGED
RequirementSatisfaction                             NOT CHANGED
candidate budget                                    NOT CHANGED
canonical contracts                                 NOT CHANGED
```

### P5 Architecture Guardian REVIEW

Verdict: `PASS`.

Scope reviewed: commit `d2b344e`, covering provider-local v3 channel weights,
Solr response-field selection, matched-channel/signal diagnostics, bounded
pre-cutoff telemetry, neutral behavioral fixtures and shipped-state
documentation.

Invariants checked: AG-01, AG-02, AG-03, AG-09, AG-10, AG-12, AG-15, AG-16,
AG-17, AG-19 and AG-20.

Findings: none. Residual P5 findings: none. Missing P5 regression proof: none.
Scope drift: none. Result ordering is proven by evaluating generated fielded
queries against actual neutral `SolrProjectionCompiler` records rather than by
inspecting constants alone. Diagnostics read only projected fields explicitly
returned by Solr, retain complete canonical relation edges, cap candidate and
detail output, and expose truncation without requesting raw Solr explain.

The provider continues returning ordinary `SearchResult[]` normalized into
`EvidenceCandidate[]`. Solr relevance does not become authority, coverage or
`RequirementSatisfaction`; Context Resolver policy, canonical contracts,
candidate budget, lifecycle behavior and RepositoryIndexer are unchanged. P6,
real-corpus validation and Benchmark 006 were not started.

---

# Phase 6 — Safe v2 → v3 migration / rebuild

## Objective

Move persisted repositories from Projection v2 to v3 without exposing mixed or incomplete ready snapshots.

## Required flow

```text
ready v2 snapshot
      ↓
projection mismatch
      ↓
full v3 rebuild
      ↓
complete observation + projection validation
      ↓
ready v3 snapshot becomes active
```

## Work/tests

- projection mismatch requires full rebuild;
- prior ready snapshot survives failed/incomplete v3 rebuild;
- no mixed projection snapshot can be ready;
- successful v3 rebuild replaces the active projection only after completion;
- inspection reports mismatch/rebuild need clearly;
- incremental sync resumes normally after valid v3 rebuild;
- rollback/snapshot safety remains consistent with the existing model.

## Exit gate

Migration safety is proven with live/integration Solr behavior before full corpus migration.

## ACs

- AC-03, AC-14.

## P6 completion evidence — 2026-08-25

Status: `PASS / CLOSED`.

### Architecture Guardian PRECHECK

Verdict: `PASS WITH CONCERNS`. The persisted lifecycle could proceed only if
P6 addressed two concrete risks without changing canonical contracts: a
snapshot stamped only with the major literal `3` could not distinguish an
intermediate/incomplete v3 layout, and the prior implementation validated the
projected corpus only after the commit that made it visible. Invariants checked
for the plan were AG-02, AG-03, AG-04, AG-09, AG-12, AG-17 and AG-20. P7,
query/ranking changes, Resolver policy, satisfaction and benchmark execution
were explicit non-goals.

### Persisted migration protocol

- projection version remains the major migration axis; a deterministic
  `projection_fingerprint` separately identifies the complete stored v3 record
  contract and is persisted on every knowledge record and snapshot;
- a v3 snapshot/record from an intermediate branch state with no current
  fingerprint is incompatible and requires rebuild even though its major
  version is already `3`;
- full rebuild first discards any abandoned uncommitted update-log state, then
  compiles the complete projection before mutation;
- old ids are deleted and the complete replacement corpus plus ready snapshot
  are written with `commit=false`;
- Solr realtime-get validates every expected record, every removed/previous id,
  the projection fingerprint, canonical payload, count and snapshot before the
  activation commit;
- ordinary select/search continues seeing the previous ready snapshot while
  realtime validation is in progress; one Solr commit then exposes the complete
  validated replacement atomically;
- validation/staging failure uses Solr rollback and leaves the prior committed
  projection active; an ambiguous/post-commit failure retains the existing
  compensating restore path;
- status/inspect reports expected and actual projection version/fingerprint,
  snapshot status and `rebuild_required` without accepting an incompatible
  snapshot as ready.

`projection_fingerprint` is Solr lifecycle control state, not canonical
Repository Knowledge and not `KnowledgeDocument.metadata`. The canonical
indexing fingerprint remains a distinct axis in the snapshot canonical control
payload.

### P6 AC -> tests -> evidence

| AC / requirement | Test(s) | Evidence |
|---|---|---|
| AC-03: ready predecessor mismatch is observable and selects full rebuild | `test_projection_version_mismatch_is_observable_and_forces_rebuild`; `test_inspection_exposes_projection_mismatch_and_full_rebuild_requirement` | expected/actual version and fingerprint plus `rebuild_required=true`; sync result is `full_rebuild` |
| AC-03: intermediate major-v3 snapshots are not accepted by literal alone | `test_intermediate_v3_without_contract_fingerprint_requires_full_rebuild` | same major version with absent fingerprint is rejected and completely rebuilt |
| AC-03: mixed/incomplete projection never activates | `test_mixed_projection_is_rejected_before_ready_snapshot_activation`; `test_abandoned_uncommitted_rebuild_is_discarded_before_next_full_rebuild`; `test_direct_incremental_sync_cannot_bypass_projection_rebuild_gate` | corrupt staged record and abandoned update-log state are rejected/discarded before commit; direct incremental mismatch performs zero writes |
| AC-03: successful v3 activates only after complete validation | `test_projection_version_mismatch_is_observable_and_forces_rebuild`; `test_real_solr_v2_to_v3_activation_preserves_prior_ready_snapshot` | predecessor remains selectable inside staged validation; current snapshot becomes selectable only after commit |
| AC-03: valid v3 resumes incremental sync without rebuild loop | `test_projection_version_mismatch_is_observable_and_forces_rebuild`; live migration test | same repository/revision after activation returns `incremental` with the complete corpus unchanged |
| AC-03: canonical payload/count/checksum remain coherent | `test_full_rebuild_uses_canonical_full_source_lexical_evidence`; `test_real_solr_bootstrap_incremental_rebuild_search_and_revision_guard` | lossless read-back; persisted count and canonical corpus checksum equal the activated snapshot |
| AC-14: failed rebuild preserves the prior ready snapshot | `test_failed_v3_staging_preserves_ready_v2_until_activation`; `test_real_solr_v2_to_v3_activation_preserves_prior_ready_snapshot` | rollback reports `activation=not_attempted`; predecessor snapshot and documents remain intact and readable |
| P6 scope boundary | full focused/full-suite regression plus Architecture Guardian review | no query/ranking/Resolver/satisfaction/candidate-budget/canonical-contract diff; neutral fixtures only |

The opt-in live Solr tests used a temporary collection created from the checked-in
configset and removed it after the run. No real corpus or Benchmark 006 was run.

### P6 normative gates and Architecture Guardian REVIEW

- focused persisted lifecycle/operations regression: `74 passed`;
- opt-in live Solr suite: `2 passed`; final migration-only rerun after update-log
  hardening: `1 passed`;
- `git diff --check`: PASS;
- `ruff check src tests`: PASS;
- `mypy src/agentsorch`: PASS;
- `pytest -q`: `873 passed, 2 skipped` (the two live tests remain opt-in in the
  normative default invocation);
- branch coverage: `85.61%`, `873 passed, 2 skipped`;
- `python -m build`: PASS;
- `python scripts/verify_repository_guidance.py`: PASS.

Architecture Guardian REVIEW verdict: `PASS`. The initial residual finding—that
a direct `SolrIndexStore.incremental_sync` caller could bypass the coordinator's
mismatch rebuild selection—was fixed at the persistence boundary and has a
zero-write negative regression. Final checks covered AG-02, AG-03, AG-04, AG-09,
AG-12, AG-17 and AG-20. Residual P6 findings: none. The diff does not change
query mapping, ranking, candidate budget, Context Resolver,
`RequirementSatisfaction`, canonical contracts or RepositoryIndexer semantics.
P7 was not started.

---

# Phase 7 — Live Solr + real corpus + determinism gate

## Objective

Prove Projection v3 is operational on real repositories and has not regressed the repository foundation.

## Sequence

1. run focused live Solr integration;
2. run a Tier A repository subset for fast structural inspection;
3. inspect channel distributions/diagnostics for obvious projection pathologies;
4. run same-revision rebuild → sync determinism on Tier A;
5. run the final configured 35-repository corpus harness with Projection v3;
6. classify current/stale/safety/empty states using the existing validation semantics.

## Required evidence

- no unexpected rebuild failures;
- no current invalid snapshot;
- no stale snapshot counted as current;
- no canonical payload loss/mutation;
- no unsafe-snapshot regression;
- Tier A unchanged sync has zero add/update/delete mutations after same-revision rebuild;
- expected Sheffield safety rejection remains fail-closed rather than being weakened for coverage;
- Markdown/document policy remains unchanged unless independently justified.

## Stop conditions

Do not proceed to Benchmark 006 if real-corpus validation reveals:

- canonical corruption;
- stale/current accounting regression;
- non-deterministic projection;
- migration/snapshot safety regression;
- unexplained systemic document loss.

## ACs

- AC-15, AC-17.

## P7 resumed validation and closure — 2026-08-25/26

Current status: `PASS / CLOSED` at
`8a3d2199ae2cf68004c42e71e61b7642907a7374`. Live Solr, Tier A determinism,
the configured full corpus and the final Architecture Guardian REVIEW are PASS.
The historical blocked/resumption records below are retained as audit history,
not current status.

Historical run status: `BLOCKED`; resumed exactly at
`10bb1ec7c565b1b11110f776de493680e9f082bc`. P1–P6 remain closed. P8 and
Benchmark 006 have not started.

### Post-P6 hardening already committed

The first Tier A rebuild exposed a false negative in staged validation: the
operational store produces `IndexContractSolrSnapshot`, but validation read the
staged record as the base `SolrIndexSnapshot` before comparing dataclasses. The
derived snapshot type and its canonical indexing fingerprint were therefore
absent from the comparison object. This was a validation-reader mismatch, not
canonical payload corruption. The operation failed closed, reported
`activation=not_attempted` and `rollback=succeeded`, and did not publish an
invalid ready snapshot. The isolated initial rebuild had no predecessor
snapshot; it does not prove predecessor preservation by itself.

Commit `10bb1ec` already contains the minimal polymorphic read through
`type(expected_snapshot).from_solr` and
`test_bound_index_contract_snapshot_survives_staged_rebuild_validation`.
Neither the fix nor the phase was reimplemented during this resumption. Carried
forward evidence from the same corrected source is: focused regression PASS,
affected live Solr suite `2 passed in 132.55s`, and the real AgentsOrchNext rebuild
completed with `4,644` documents and a ready snapshot. This is post-P6 hardening
discovered by P7, with **fail-closed behavior and no safety breach**.

The interrupted validation used a disposable container and `/tmp` clones. They
were absent after the local runtime restart. The preceding successful rebuild
is retained as historical run evidence, not falsely presented as a currently
available snapshot or as a completed same-revision no-op proof.

### Historical blocker: configured corpus classifier required Projection v2

At the blocked run, `scripts/part10_local_validation/capture_solr.py::validation_state` required the
literal projection version `"2"` and emits
`snapshot_projection_version_not_2` otherwise. Its per-document validation also
requires `"2"`. The configured `run.sh` invokes this classifier directly. Thus a
successful ready v3 rebuild with the correct revision is classified as
`CURRENT_RUN_INVALID_SNAPSHOT` before its documents can contribute to current
validation evidence. A numeric-only substitution would also fail to prove the
complete v3 fingerprint contract established by P6.

The read-only reproduction at `10bb1ec` calls the then-existing classifier
with the runtime `SOLR_PROJECTION_VERSION`, a ready snapshot, matching revision
and successful rebuild exit code. It returns
`CURRENT_RUN_INVALID_SNAPSHOT / snapshot_projection_version_not_2`.
See `docs/validation/issue-77-p7/blocker-reproduction.json`. This is a defect in
the operational validation contract, **not an observed invalid persisted
snapshot**. No current/stale totals from the old v2 artifacts are reused as v3
evidence.

Per the explicit stop instruction for a new structural problem, no harness or
production correction was made, no full corpus was started, and the remaining
Tier A sequence was not advanced. The minimum next action requires a separate
bounded correction of the validation harness: consume runtime projection
compatibility (including the fingerprint), preserve current/stale/safety/empty
semantics, and add positive/negative classifier regression proof before
resuming the remaining Tier A and 35-repository gates. Do not weaken safety or
Markdown/document policy.

### P7 AC -> tests -> evidence

| AC | Test / operational proof | Evidence | Status |
|---|---|---|---|
| AC-15 | live Solr; same-revision rebuild → sync across the five foundation Tier A repositories | `docs/validation/issue-77-p7/tier-a/determinism.json`, locked revisions and per-repository rebuild/sync plus before/after canonical/projection digests; zero add/update/delete in all five | PASS |
| AC-17 | configured 35-repository v3 current/stale/safety/empty gate | `docs/validation/repository-knowledge-part10-local-corpus/`: complete run, 35 catalog / 34 materialized / 33 current validated / 1 expected safety rejection / 1 empty, 45,954 documents, zero unexpected failures/invalid-current/stale-current/objective violations, `final_gate_ready=true` | PASS |

### Historical P7 normative gates and Architecture Guardian REVIEW

Gates rerun at `10bb1ec` during this resumption:

| Gate | Result |
|---|---|
| `git diff --check` | PASS |
| `ruff check src tests` | PASS |
| `mypy src/agentsorch` | PASS; 74 source files |
| `pytest -q` | 874 passed, 2 skipped; 34.96s |
| `pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q` | 874 passed, 2 skipped; 85.62%; 140.56s |
| `python -m build` | PASS; sdist and wheel built |
| `python scripts/verify_repository_guidance.py` | PASS |
| CI core-contract selection | 88 passed |
| CI packaged-defaults check | PASS |

The two skipped tests are the opt-in live Solr suite. The previously recorded
corrected-source live run remains `2 passed`; no fresh live/corpus sequence was
continued after the new blocker. Gate evidence is summarized in
`docs/validation/issue-77-p7/gates.json`; full local logs are under that
directory's ignored `logs/` folder.

Architecture Guardian REVIEW verdict: `BLOCK` for P7 closure. Invariants
checked: AG-02, AG-03, AG-04, AG-09, AG-12, AG-16, AG-17, AG-19 and AG-20.
The literal-v2 classifier is a MAJOR finding and phase blocker: it makes the
configured v3 validation accounting unusable. No new finding in the already
committed polymorphic reader fix was identified in this bounded review. Missing
proof remains the compatible/incompatible v3 classifier regressions, remaining
Tier A zero-mutation matrix and full 35-repository gate. Scope drift: none.
The complete review and minimal next action are in
`docs/validation/issue-77-p7/README.md`.

No source/test/schema change was made relative to `10bb1ec`. The pre-existing
`run.sh` executable-bit-only diff was left untouched. The original Solr service
was restored with its original volume and total record counts (`40,990` and
`16,015`) preserved; these old collection counts are not current-run v3
evidence. There were no new rebuilds, invalid ready activations or observed
canonical/safety regressions in this resumption. Unexecuted corpus checks are
not represented as PASS. At that historical checkpoint P7 was `BLOCKED`; P8 and
Benchmark 006 were `NOT STARTED` / `NOT RUN`.

### Bounded P7 harness blocker correction — 2026-08-25

Base head: `bc3f1ec5ff94c06caa6c926b9e40f24101548d83`. This follow-up fixes only
the authorized validation-harness blocker. It does not restart Tier A, run the
35-repository corpus, close AC-15/AC-17, or revisit the committed post-P6 fix.

Architecture Guardian PRECHECK: the affected boundary is development capture
and classification of persisted projection records, not production snapshot
lifecycle. Risks are version-only acceptance, omitted fingerprint fields,
knowledge violations that do not block finalization, and stale/safety records
being promoted to current. Minimum proof is positive/negative runtime-contract
compatibility plus unchanged classification/finalization through the existing
capture pipeline. No new canonical or provider semantics are needed.

`capture_solr.py::projection_mismatches` reads
`solr_projection.SOLR_PROJECTION_VERSION` and
`solr_projection.projection_contract_fingerprint(version)` from the runtime for
both snapshots and knowledge records. No replacement literal version or copied
fingerprint contract is introduced. `FIELDS` and representative samples now
include `projection_fingerprint`. Ready/current snapshots require both contract
values; incompatible knowledge records retain per-field violation counters and
also emit `incompatible_knowledge_projection` objective findings, so the existing
finalizer cannot report `final_gate_ready=true` for them.

The ordering of rebuild-failure classification, revision/readiness checks,
current/stale counts, safety rejection, empty and materialization handling is
unchanged. `finalize_corpus.py` is unchanged. The canonical indexing fingerprint
remains a separate axis; no canonical payload is rewritten. No production,
schema, ranking, query, Resolver, satisfaction, budget or document-policy file
is changed.

#### Harness requirement -> tests -> evidence

All tests below are in `tests/test_corpus_validation_harness.py` and exercise
neutral temporary fixtures. Capture/finalize tests write and inspect the real
JSON reports; the mocked read-only Solr transport honors `fl`, using a real
`SolrProjectionCompiler` record. No real corpus or Solr lifecycle is invoked.

| Requirement | Test | Evidence |
|---|---|---|
| Current version + current fingerprint accepted | `test_snapshot_requires_runtime_projection_contract` (compatible case) | `CURRENT_RUN_VALIDATED`, no violations, fingerprint returned by field selection and retained in sample, final gate true |
| Wrong/missing version rejected | same test (version cases) | `CURRENT_RUN_INVALID_SNAPSHOT`, version mismatch reason, zero knowledge reads, final gate false |
| Current version + missing/wrong fingerprint rejected | same test (fingerprint cases) | fingerprint mismatch reason, zero knowledge reads, final gate false; version-only acceptance impossible |
| Runtime contract, not a numeric pin | `test_projection_expectations_follow_runtime_not_a_numeric_pin` | future runtime version and same-version fingerprint changes are consumed without editing the harness |
| Incompatible knowledge reported and blocks gate | `test_incompatible_knowledge_projection_is_a_blocking_violation` | exact per-field counters and objective finding; final gate false; source record/canonical payload unchanged |
| Current/stale/safety/empty/rebuild-failure semantics preserved | `test_current_stale_safety_empty_and_failure_accounting_is_preserved` | stale docs excluded, only current docs fetched, expected safety with/without predecessor, empty is not failure, unexpected failures remain blocking; canonical indexing fingerprint distinct |
| Safety is not weakened | `test_safety_rejection_still_requires_typed_incomplete_observation` | complete observation or absent blockers cannot become expected safety rejection |

Validation results and final Architecture Guardian REVIEW are recorded in
`docs/validation/issue-77-p7/harness-remediation.md`. Historical
`blocker-reproduction.json` and `gates.json` are preserved, not relabeled as new
corpus evidence. At that historical checkpoint the handoff was
`READY TO RESUME`, subject to explicit user resumption; P7 was not
`PASS / CLOSED`. P8 and Benchmark 006 were not started.

### Final P7 governance closure — 2026-08-26

Closure reviewed the committed evidence without rerunning Tier A or the corpus.
`docs/validation/repository-knowledge-part10-local-corpus/run-metadata.json`
records `exit_code=0` and `complete=true`. The final corpus accounts for all 35
catalog repositories as 33 `CURRENT_RUN_VALIDATED`, one
`EXPECTED_SAFETY_REJECTION` and one `EMPTY_NO_CORPUS`; 34 were materialized.
There are 45,954 current validated documents, zero unexpected rebuild failures,
zero current invalid snapshots, zero stale documents counted as current, zero
projection/objective violations and `final_gate_ready=true`.

The expected Sheffield failure remains typed `unsafe_snapshot` with
`blockers=[max_files]`, `removal_detection_complete=false` and
`scan_traversal_complete=false`. The active snapshot was not changed, no partial
snapshot was activated and the failure is not counted as unexpected.

Tier A independently proves five same-revision rebuild → sync no-ops with zero
added/updated/deleted documents and unchanged canonical/projection digests.
Across the full corpus, all 33 current snapshots are ready Projection v3 records
with the same current projection fingerprint and counts summing to 45,954.
Compared with the preceding persisted v2 corpus, 30 repository counts are
unchanged; the three repositories at newer revisions increased by 24, 129 and
243 documents. No canonical corruption, stale/current regression, projection
nondeterminism, migration/snapshot safety regression or unexplained systemic
document loss is present.

The post-P6 polymorphic staged-snapshot reader defect remains recorded as
P7-discovered hardening. It failed closed before activation; the bounded fix
preserves the expected snapshot subtype/indexing fingerprint and no safety breach
occurred. The literal-v2 classifier defect and its runtime-version/fingerprint
remediation remain validation-harness hardening only, with no production semantic
change.

Architecture Guardian REVIEW verdict: `PASS`. Invariants checked: AG-02, AG-03,
AG-04, AG-09, AG-12, AG-16, AG-17, AG-19 and AG-20. Findings: none. Missing P7
regression proof: none. Scope drift: none. The full review is in
`docs/validation/repository-knowledge-part10-local-corpus/architecture-guardian.md`.
P7, AC-15 and AC-17 are `PASS / CLOSED`. P8 and Benchmark 006 were not started.

---

# Phase 8 — Benchmark 006 v2 × v3 comparison

## Objective

Measure whether generic Projection v3 improves real retrieval after deterministic and corpus gates are already green.

## Controls

Keep comparable:

- benchmark repository baseline;
- demand;
- ground truth;
- candidate budget (`80` unless the benchmark itself is deliberately versioned for all comparison arms);
- query-plan semantics outside the generic v3 provider compilation;
- executor remains uncalled;
- contamination markers remain excluded.

## Report

Compare at least:

```text
                        v2       v3
candidate budget         80       80
Recall@80                .3333    ?
implementation retrieval FAIL     ?
tests retrieval          PASS     ?
false coverage           1        ?
ground-truth ranks       known    ?
matched channels         limited  v3 diagnostics
executor called          false    false
```

Also inspect the previously missed implementation sources and the false-positive `medicationReportController.js` to explain how their channel/rank behavior changed.

## Target

Desired outcome:

```text
ground truth       3/3
implementation     PASS
tests              PASS
false coverage     0
```

The issue may not hide a remaining limitation by:

- increasing candidate budget only for v3;
- injecting file/path ground truth;
- weakening false-coverage checks;
- making the validator accept the wrong implementation;
- adding NeuroTrack-specific production ranking rules.

If the target is not reached after generic v3 behavior is exhausted, document the remaining limitation precisely and keep the issue open or explicitly narrow the completion decision. Do not manufacture PASS.

## Exit gate

A reproducible v2×v3 report exists, with bounded channel diagnostics explaining material rank changes.

## ACs

- AC-18, AC-19, AC-20.

---

# Implementation order and commit discipline

Preferred implementation order:

```text
P0 baseline/precheck
  ↓
P1 compiler/version
  ↓
P2 structural channels
  ↓
P3 relations
  ↓
P4 query compilation
  ↓
P5 ranking/diagnostics
  ↓
P6 migration safety
  ↓
P7 real corpus/determinism
  ↓
P8 Benchmark 006
```

Keep commits phase-oriented and reviewable. Do not mix SAP Commerce extraction, Slice 03 lifecycle work or unrelated provider features into the branch.

A phase may reveal the need to reorder a local implementation detail, but the architectural gates above remain ordered: canonical projection correctness before ranking, migration safety before corpus migration, corpus correctness before benchmark claims.

## Acceptance evidence map

| AC | Primary phase | Required proof |
|---|---|---|
| AC-01 | P1 | explicit deterministic projection compiler |
| AC-02 | P0/P1 | canonical authority + metadata negative assertions |
| AC-03 | P1/P6 | dynamic version mismatch + safe rebuild |
| AC-04 | P2 | exact identifier channel fixtures |
| AC-05 | P2 | symbol channel fixtures |
| AC-06 | P2 | canonical technical-role fixtures |
| AC-07 | P3 | generic relation type/target pairing |
| AC-08 | P2/P3 | route/import/docs/structural generic channels |
| AC-09 | P4 | existing query-plan → channel-aware Solr query |
| AC-10 | P5 | neutral structural ranking fixtures |
| AC-11 | P0/P4/P5 | provider/Resolver boundary negative assertions |
| AC-12 | P5 | bounded matched-channel/signal diagnostics |
| AC-13 | P1 | canonical payload round-trip |
| AC-14 | P6 | failed rebuild preserves prior ready snapshot |
| AC-15 | P7 | Tier A same-revision rebuild→sync noop |
| AC-16 | P0/P5 | anti-overfitting scan + neutral fixtures |
| AC-17 | P7 | final configured corpus v3 validation |
| AC-18 | P0/P8 | preserved v2 baseline + explicit v2×v3 report |
| AC-19 | P8 | retrieval improvement/objective result |
| AC-20 | all | diff/Architecture Guardian proves no scope leakage |

## Negative assertions

The final diff/tests must prove absence of:

- semantic evidence written into operational `KnowledgeDocument.metadata`;
- SAP/Flutter/NeuroTrack/repository-name-specific projection fields or boosts;
- lifecycle stage/outcome logic inside Solr;
- Solr-produced `RequirementSatisfaction` decisions;
- benchmark ground-truth file hints in production code/config;
- candidate-budget inflation used as the v3 improvement;
- canonical indexing-contract bump with no canonical semantic change;
- tests hardcoding numeric projection/index contract literals as their behavioral assertion;
- weakened safe-scan, stale-snapshot or removal-detection behavior.

## Validation cadence

### Fast loop during P1–P5

Run focused unit/integration tests plus:

```text
git diff --check
ruff
mypy
focused pytest
repository guidance guardrail
```

### Before/after P6

Add live Solr integration and migration-specific tests.

### P7 final foundation gate

Run full normal quality gates + live Solr + Tier A determinism + configured repository corpus validation.

### P8 product evidence gate

Run Benchmark 006 with Solr v3 only after P7 is green and preserve comparison artifacts.

## Risks and failure modes

- flattening relations loses type/target pairing and creates noisy recall;
- richer fields improve recall but create new false coverage;
- path/technical-role boosts accidentally encode repository conventions;
- documentation terms contaminate identifier authority;
- ranking logic duplicates Context Resolver governance;
- v3 migration mutates an active v2 snapshot before completeness is proven;
- diagnostics become unbounded or tightly coupled to Solr internals;
- benchmark tuning appears generic but has no neutral fixture;
- canonical contract is changed merely to make Solr mapping convenient;
- full corpus grows enough that old v2 weights become misleading, causing apparent progress only through budget changes.

## Open questions to resolve during implementation

These are implementation questions, not permission to break the frozen architecture:

1. exact projected field names and Solr field types for each generic channel;
2. whether channel families are explicit fields, dynamic fields, paired encoded tokens or a bounded combination;
3. the smallest diagnostic representation that explains ranking without exposing full Solr `explain` output;
4. initial generic ranking weights/functions, chosen from neutral fixtures before Benchmark 006;
5. whether provider candidate contracts already carry all v3 diagnostics losslessly or require a minimal version-safe extension;
6. how relation pair encoding best supports both search and diagnostics without becoming a graph model inside Solr.

## Completion record

- current status: P0 complete; P1 closed after implementing ADR 0027; P2 closed
  with deterministic non-relation lexical/structural channels; P3 closed with
  generic canonical relation normalization; P4 closed with typed channel-aware
  query compilation; P5 closed with generic structural ranking and bounded
  provider diagnostics; P6 closed with precommit persisted-projection validation,
  atomic v3 activation and predecessor rollback safety; P7 closed at `8a3d219`
  after Tier A determinism, the configured 35-repository corpus and final
  Architecture Guardian REVIEW passed; P8 measurement complete at `8679383`
  with the target honestly not achieved; final issue-level governance audit
  passed and the issue #77 delivery is complete
- merged PR: pending
- projection v2 baseline: preserved
- projection v3 benchmark: measured at K=80 in P8; target not achieved
- P1 audit-remediation Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P1 audit-remediation independent audit: PASS WITH FINDINGS
- residual lexical-fallback Architecture Guardian REVIEW/AUDIT: PASS
- P2 Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P2 Architecture Guardian REVIEW/AUDIT: PASS
- P3 Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P3 Architecture Guardian REVIEW/AUDIT: PASS
- P4 Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P4 Architecture Guardian REVIEW/AUDIT: PASS after residual query/analyzer
  compatibility correction; residual findings: none
- P5 Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P5 Architecture Guardian REVIEW/AUDIT: PASS; residual findings: none
- P6 Architecture Guardian PRECHECK: PASS WITH CONCERNS
- P6 Architecture Guardian REVIEW/AUDIT: PASS; residual findings: none
- P7 Architecture Guardian REVIEW: PASS; AC-15 and AC-17 PASS; residual
  findings: none
- P8 Architecture Guardian PRECHECK: PASS WITH CONCERNS for the measurement-only
  boundary
- final issue Architecture Guardian AUDIT: PASS; residual issue #77 findings:
  none
- residual dependency: P8 preserved Recall@80 at 1/3, implementation retrieval FAIL,
  tests retrieval PASS and false coverage 1; correct implementation sources
  remained outside K=80 while the known false positive moved to rank 1 through
  content/documentation/path evidence without the exact structural anchor. The
  missing ContextNeed-driven repository-native query signals and authoritative
  satisfaction/lifecycle semantics belong to issue #3, not Projection v3.
  Benchmark 006 requires a later E2E rerun after that work

P8 was executed as a measurement-only run on 2026-08-26. The frozen v2 artifact
`run_0fb39d30c1bf` was compared with Projection v3 artifact
`run_f73a04b10d6a` at the same NeuroTrack revision, Demand, K=80, query/ranking
configuration, ground truth, validator and executor-free mode. V3 did not
improve Recall@80 or requirements: the service/controller/test ranks changed
from 91/183/51 to 102/194/56, and the same
`medicationReportController.js` false positive remained satisfying coverage.
The target remains not achieved and no post-measurement tuning was performed.
The final Architecture Guardian AUDIT subsequently classified the remaining
limitation outside Projection v3 and found no residual issue #77 finding. The
delivery is ready to merge and close while preserving the P8 red result;
ContextNeed-driven Context Resolution/lifecycle semantics remain tracked by
issue #3, followed by a later Benchmark 006 E2E rerun. Evidence is under
`docs/validation/issue-77-p8/`.
