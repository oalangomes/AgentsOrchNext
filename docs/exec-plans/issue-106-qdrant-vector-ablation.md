# Exec plan — Benchmark 006 Projection v3 vector retrieval ablation

status: complete
issue: #106
pr: #109 (draft)
owner: Codex

## Goal

Measure how much Qdrant vector-only retrieval performance comes from the
Projection v3 embedding representation versus poorer representations of the
same projected document.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0017-context-resolution-v2.md`
- `docs/adr/0024-repository-knowledge-boundary.md`
- `docs/architecture/invariants.md`
- `docs/exec-plans/issue-104-backend-neutral-projection-v3.md`

## Boundary

### Starts with

The merged Qdrant vector-only Benchmark 006 arm consuming backend-neutral
Projection v3 records.

### Ends with

Four deterministic document embedding representations, mode-specific snapshot
identity and runner isolation, and a separate retrieval-ablation artifact.

## Non-goals / forbidden expansion

- no Resolver, ContextNeed, P6, threshold, K, ground-truth, corpus, revision,
  provider-policy or query-serialization change;
- no hybrid retrieval;
- no generic source chunking;
- no main-validator change;
- no change to Projection v3 compilation or fingerprint.

## Frozen decisions

- Projection is compiled as v3 before every serializer mode.
- Only document text sent to EmbeddingGemma varies.
- Query embedding text is mode-independent.
- Default mode is `projection-v3`.
- Snapshot compatibility includes serializer version, mode and fingerprint.
- K=80, minimum alignment=0.45, revision
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`, corpus checksum
  `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`,
  and Projection fingerprint
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`.

## Affected contracts / files

- `src/agentsorch/knowledge/backends/qdrant_vector.py`
- `src/agentsorch/qdrant_cli.py`
- `benchmarks/006/native/run-qdrant.sh`
- `benchmarks/006/native/run-qdrant-ablation.sh`
- `benchmarks/006/native/ablation_metrics.py`
- focused tests and experiment documentation

## Risks and failure modes

- conditioning query serialization on the document mode;
- silently reusing a collection or snapshot from another mode;
- changing the complete `projection-v3` document text;
- deriving retrieval metrics from post-cutoff candidates when pre-cutoff order
  is available;
- leaking evaluation ground truth into execution.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Four exact, deterministic document modes | serializer mode tests | `tests/test_qdrant_vector.py` | pass |
| AC-02 | Fingerprint and snapshot identity are mode-specific | fingerprint/snapshot compatibility tests | `tests/test_qdrant_vector.py` | pass |
| AC-03 | Projection-v3 text and query serialization are invariant | exact serialization/query tests | `tests/test_qdrant_vector.py` | pass |
| AC-04 | Runner rejects invalid mode and isolates outputs | runner tests | `tests/test_qdrant_ablation.py` | pass |
| AC-05 | Separate retrieval artifact computes all requested metrics | metrics test | `tests/test_qdrant_ablation.py` | pass |

## Negative assertions

- `matched_terms`, `matched_signals` and `query_matches` remain empty.
- No hybrid/sparse/reranker behavior is introduced.
- The frozen validator is unchanged.
- Ground truth is read only after execution by the separate metrics tool.

## Open questions

none

## Implementation notes

The serializer's mode selects ordered labels and their Projection v3 source
fields. Structural `identifiers` is sourced from canonical
`identifiers_exact`; Projection records themselves are not changed.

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

- final status: complete; Architecture Guardian REVIEW PASS
- draft PR: #109
- merged PR: pending
- residual risks: live four-arm results require local Qdrant, Ollama and the
  frozen NeuroTrack_MS checkout supplied by the operator
