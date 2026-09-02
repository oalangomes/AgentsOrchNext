# Issue #104 — Backend-neutral Projection v3 validation

Date: 2026-09-02

## Outcome

Projection v3 ownership and naming are backend-neutral without a persisted or
behavioral contract change. Solr compatibility names retain class identity and
serialization shape. Solr and OpenSearch consume the same compiler, reader,
matching/alignment, query-channel, scoring, observation, relationship and
bounded-diagnostic contracts while retaining distinct physical query dialects,
transports, stores, backend telemetry and query-match provenance.

The focused legacy regression set passed `107` tests before the seven new
ownership contracts were included. Frozen Benchmark 006 passed for both engines.

## Acceptance evidence

| Property | Evidence | Result |
|---|---|---|
| Compatibility compiler/reader class identity | `test_canonical_and_solr_compatibility_names_preserve_class_identity` | PASS |
| Neutral and legacy record serialization identity | `test_neutral_mapping_and_legacy_solr_serialization_are_identical` | PASS |
| Frozen version, fields, payload and fingerprint | `test_projection_v3_payload_fields_version_and_fingerprint_remain_frozen` | PASS |
| Shared neutral compiler in both stores | `test_solr_and_opensearch_stores_use_the_same_neutral_compiler` | PASS |
| Shared neutral search contracts | `test_both_backends_reference_the_same_neutral_search_contracts` | PASS |
| No OpenSearch dependency on Solr backend modules | `test_opensearch_module_has_no_solr_backend_dependency` | PASS |
| Distinct Solr/OpenSearch match provenance | `test_backend_match_provenance_remains_distinct_with_shared_normalization` | PASS |

The behavior-named contracts live in
`tests/test_projection_v3_backend_neutrality.py`. Existing projection,
structural-ranking, typed-query, Solr, OpenSearch, repository-source and
structural-evidence suites remain the non-regression evidence for unchanged
runtime semantics.

## Frozen Benchmark 006 reruns

Commands:

```bash
bash benchmarks/006/native/run.sh ../NeuroTrack_MS .venv/bin/python 80
bash benchmarks/006/native/run-opensearch.sh ../NeuroTrack_MS .venv/bin/python 80
```

| Engine | New artifact/run | Initial GT | Final GT | False coverage | Verdict | Executor calls |
|---|---|---:|---:|---:|---|---:|
| Solr | `benchmark006-native-b5132884e5d5` | 1/3 | 3/3 | 0 | valid / PASS | 0 |
| OpenSearch | `benchmark006-native-ad746e26d269-opensearch` | 1/3 | 3/3 | 0 | valid / PASS | 0 |

Both runs preserved:

- repository `oalangomes/NeuroTrack_MS` at
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- corpus checksum
  `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`;
- `9,620` documents and ready snapshots;
- Projection version `3` and fingerprint
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`;
- frozen provider identity `solr-knowledge` even for backend `opensearch`;
- provider cap `80`, request cap `100`, and targeted-pass limit `1`;
- deterministic planning, no inference and zero executor calls.

Raw ranks and scores remained backend-native. The Solr targeted test rank was
4; the OpenSearch targeted test rank was 3. Both recovered the same three
ground-truth sources and selected no false coverage.

Local ignored artifact hashes:

| Engine | execution | index | validation |
|---|---|---|---|
| Solr | `75a651239864c8290409823ca6bc3aa62e1c53e1904fdcfc2080fae04aff76d9` | `8a8215e1cd21a542492040fffe09f374e7a12bc466324537b3dd5abd86b63a1f` | `6529a78a1d31b997e74137ebbbdbb1b73d885611e48324fe7915aa7569f37c42` |
| OpenSearch | `063bef74e60c6bd7a767921720f9eaffae932ebc75ac11f0c260f924944779e8` | `32edeb4142bce9c31fb7d3488242aaf6ca835ee8b19aedd6fdf334dc7a27fe15` | `b44f6e00fe745a21fce20b7e374c335cec8ed25317d5213c8ffc10a25bda163a` |

The runners created new ignored artifacts only. Frozen Benchmark 006
configuration, historical validation records and provider identities were not
rewritten.

## Repository gates

All required repository gates passed on the uncommitted Issue #104 worktree:

| Gate | Outcome |
|---|---|
| `git diff --check` | PASS |
| `ruff check src tests` | PASS |
| `mypy src/agentsorch` | PASS (`83` source files) |
| `pytest -q` | PASS (`1155 passed, 2 skipped`) |
| branch-coverage suite | PASS (`1155 passed, 2 skipped`; `84%` total) |
| `python -m build` | PASS (sdist and wheel) |
| `python scripts/verify_repository_guidance.py` | PASS |

## Architecture Guardian REVIEW/AUDIT

PASS with no remaining findings for AG-02, AG-03, AG-04, AG-09, AG-12, AG-16
and AG-20. See `architecture-guardian-audit.md`.
