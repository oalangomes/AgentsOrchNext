# Exec plan — Issue #104 backend-neutral Projection v3

status: completed
issue: #104
pr: #105
owner: Codex

## Goal

Move Projection v3 compilation and search semantics to backend-neutral owners
without changing the persisted field contract, fingerprint, ranking, boosts,
alignment, bounds, provenance identities, provider configuration or Resolver/P6
behavior.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0009-governed-engineering-lifecycle-product-thesis.md`
- `docs/adr/0007-solr-knowledge-provider.md`
- `docs/adr/0027-canonical-lexical-evidence.md`
- `docs/repository-indexing.md`
- `docs/knowledge-search.md`
- `docs/solr-knowledge-search.md`

## Boundary

### Starts with

Commit `a5e998fa4d67b89bbaba9fab1c05b748cedf82c7`, where OpenSearch reproduces
Projection v3 behavior by importing the Solr compiler, settings and private
search helpers.

### Ends with

One backend-neutral Projection v3 compiler/reader/record contract and one
backend-neutral search-semantics contract consumed directly by both stores,
with the existing Solr API retained as compatibility aliases/wrappers and each
backend retaining its own transport, persistence/query dialect and telemetry.

## Non-goals / forbidden expansion

- No Projection v3 version, field, fingerprint or persisted-payload evolution.
- No boost, threshold, alignment, budget or diagnostic-bound tuning.
- No provider-ID, Benchmark 006 identity, frozen configuration or historical
  validation rewrite.
- No Resolver/P6, authority, satisfaction or lifecycle behavior change.
- No change to PR #101 or `feat/issue-100-opensearch-backend`.

## Frozen decisions

- Projection version remains `3`.
- Fingerprint remains
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`.
- Solr query-match provenance remains `solr_projection_v3_match`.
- OpenSearch query-match provenance remains `opensearch_projection_v3_match`.
- Provider IDs remain configuration identity and do not follow backend identity.

## Affected contracts / files

- `src/agentsorch/knowledge/projection.py`
- `src/agentsorch/knowledge/projection_semantics.py`
- `src/agentsorch/knowledge/backends/solr_projection.py`
- `src/agentsorch/knowledge/backends/solr.py`
- `src/agentsorch/knowledge/backends/opensearch.py`
- `tests/test_projection_v3_backend_neutrality.py`
- live Knowledge Search and current-status documentation

## Risks and failure modes

- Compatibility names cease to be the same class objects.
- The canonical field set, payload rendering or fingerprint changes during move.
- Shared settings defaults diverge or backend validation messages/values drift.
- OpenSearch retains a direct or transitive dependency on the Solr backend.
- Provenance, raw-score metadata or physical query dialects collapse.
- Copied matching code drifts from the monotonic score and diagnostic bounds.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Neutral compiler/reader own v3 while Solr aliases preserve identity | `test_canonical_and_solr_compatibility_names_preserve_class_identity` | `tests/test_projection_v3_backend_neutrality.py` | passed |
| AC-02 | `to_mapping()` and `to_solr()` are identical | `test_neutral_mapping_and_legacy_solr_serialization_are_identical` | same | passed |
| AC-03 | Version, field set, canonical payload and fingerprint are frozen | `test_projection_v3_payload_fields_version_and_fingerprint_remain_frozen` | same | passed |
| AC-04 | Both stores instantiate the same neutral compiler | `test_solr_and_opensearch_stores_use_the_same_neutral_compiler` | same | passed |
| AC-05 | Both backends reference the same neutral search contracts | `test_both_backends_reference_the_same_neutral_search_contracts` | same | passed |
| AC-06 | OpenSearch has no Solr backend dependency | `test_opensearch_module_has_no_solr_backend_dependency` | same | passed |
| AC-07 | Backend provenance and dialect/telemetry remain distinct | `test_backend_match_provenance_remains_distinct_with_shared_normalization`; existing Solr query-channel and OpenSearch Query DSL tests | same; `tests/test_solr_query_channels.py`; `tests/test_opensearch.py` | passed |
| AC-08 | Existing projection/ranking/backend/repository-source behavior remains | focused regression set | validation record | passed: 107 legacy tests before new contract suite |
| AC-09 | Frozen Benchmark 006 remains 3/3 + FC0 for both engines | frozen local benchmark runner | `docs/validation/issue-104-projection-v3-neutral/README.md` | passed |
| AC-10 | Architecture invariants AG-02/03/04/09/12/16/20 pass review | Architecture Guardian REVIEW/AUDIT | `docs/validation/issue-104-projection-v3-neutral/architecture-guardian-audit.md` | passed |

## Negative assertions

- No executor call, approval, StageOutcome or Transition is introduced.
- No benchmark-specific vocabulary, source name, alias or ranking exception enters runtime.
- No OpenSearch import from `knowledge.backends.solr` or `solr_projection` remains.
- No frozen Benchmark 006 input/configuration or historical validation artifact is edited.

## Open questions

none

## Implementation notes

Compatibility names are aliases where class identity is contractual. The one
query-match compatibility wrapper supplies Solr's frozen provenance explicitly;
OpenSearch supplies its own provenance to the same neutral normalizer.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: completed
- merged PR: pending
- residual risks: none identified in the Issue #104 scope
