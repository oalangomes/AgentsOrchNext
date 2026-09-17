# Benchmark #120 capture/replay harness

AC-12c persists one already-acquired bounded candidate pool and reuses that exact
capture for the R0 baseline and R1 reranking treatment.

This directory is benchmark tooling only. It does not modify product runtime
semantics, retrieval providers, Resolver ranking, Ground Truth, or product
reranking promotion.

## Boundary

```text
product acquisition, exactly once
          |
          v
 acquisition snapshot
          |
          v
      capture.py
          |
          v
 persisted capture
     |         |
     v         v
    R0        R1
 baseline     frozen scorer + RerankingKernel
     \         /
      \       /
       v     v
     pair validity
```

`replay.py` accepts only:

- a persisted capture;
- the frozen primary scorer manifest;
- output paths;
- scorer device mode.

It accepts no repository path, retrieval backend, QueryPlan mutator, P6 executor,
Ground Truth, top-K override, candidate-admission callback, or acquisition
dependency.

## Capture schema v1

The input acquisition snapshot must contain exactly:

- `scenario`: scenario/corpus/revision and frozen demand/query/P6 fingerprints;
- `acquisition`: backend/config/projection/budget identity;
- `query`: typed/legacy query signals used to reproduce
  `agentsorch.rerank-query` v1;
- `candidates`: the already-acquired ordered bounded pool.

Candidates retain source, original rank, original score, score provenance,
scoring content, revision, and checksum.

The persisted capture records:

- `candidate_set_fingerprint`;
- canonical scoring query and query fingerprint;
- exact `RerankInput` for non-empty pools;
- one `capture_fingerprint`;
- the fact that acquisition happened once with product reranking disabled and
  Ground Truth absent.

Capture rejects unknown shape drift, non-contiguous ranks, candidate counts above
the frozen budget/top-K, Ground-Truth/quality fields, and fingerprint tampering.

## R0

R0 is the exact persisted baseline ordering. No scorer is called and no synthetic
score is created.

## R1

R1 restores `RerankInput.from_mapping(...)` from the persisted capture and applies
only the scorer frozen in
`docs/benchmarks/benchmark-120-primary-scorer-manifest.json`.

The replay path has no retrieval-acquisition import or backend dependency. A
scorer failure propagates explicitly; it never falls back to R0.

Zero-candidate captures produce `R1.status=NOT_APPLICABLE` and do not invoke the
scorer.

## Pair validity

`validate_pair(...)` emits `VALID` only when all v1 gates pass:

- same capture fingerprint;
- same candidate-set fingerprint;
- R0 exactly equals the captured order/evidence;
- R1 preserves the candidate identity set;
- R1 preserves original source/rank/score/provenance/revision/checksum;
- scorer identity/version/model/parameters match the frozen manifest;
- query serializer remains `agentsorch.rerank-query` v1;
- R1 exposes no acquisition/query-mutation/GT/candidate-admission dependency;
- no GT-like key appears in the persisted capture;
- R1 did not silently fall back.

A failed gate is `INVALID`, not a quality result. V0 integrity gates recompute
R0 and reconstruct the persisted `RerankResult` for R1, so stored fingerprint
strings are not trusted by themselves.

## Structural smoke

The repository tests use a deterministic fake scorer with the exact frozen scorer
identity. This proves capture/replay semantics without loading ML dependencies or
consulting benchmark Ground Truth.

```bash
pytest -q tests/test_benchmark_120_capture_replay.py
```

The persisted structural smoke can also be run directly:

```bash
python benchmarks/120/capture-replay/structural_smoke.py \
  --output-dir .artifacts/benchmark-120/ac12c-smoke
```

## Real scorer replay

The selected BGE adapter remains benchmark-only under the AC-12b qualification
directory. After a real acquisition snapshot has been exported:

```bash
python benchmarks/120/capture-replay/capture.py \
  --snapshot /path/to/acquisition-snapshot.json \
  --manifest docs/benchmarks/benchmark-120-primary-scorer-manifest.json \
  --output .artifacts/benchmark-120/capture.json

python benchmarks/120/capture-replay/replay.py \
  --capture .artifacts/benchmark-120/capture.json \
  --manifest docs/benchmarks/benchmark-120-primary-scorer-manifest.json \
  --r0-output .artifacts/benchmark-120/r0.json \
  --r1-output .artifacts/benchmark-120/r1.json \
  --pair-output .artifacts/benchmark-120/pair-validity.json \
  --device cpu
```

The scorer runtime dependencies stay benchmark-only and must match the frozen
AC-12b manifest/runtime for the measured experiment. `replay.py` validates the
runtime/device and forces Hugging Face/Transformers offline before loading the
frozen scorer; a missing local model cache fails closed instead of reaching the
network.

## What this does not do

AC-12c does not evaluate Recall/MRR, read Ground Truth, run 006*, or claim that
reranking improves retrieval. Those steps begin only after the persisted
same-pool replay contract is green.
