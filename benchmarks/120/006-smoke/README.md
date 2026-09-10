# Benchmark #120 — 006 infrastructure smoke

This slice proves that the frozen `reranking-r0-r1-v1` laboratory can consume one
real Benchmark 006 acquisition without turning the smoke itself into quality
evidence.

## Contract

```text
Benchmark 006 native Solr lexical execution — exactly once
        |
        v
execution.json + retrieval-arm.json + solr-index.json
        |
        v
export one real initial Need/provider acquisition unit
        |
        v
AC-12c persisted capture
        |-----------------------|
        v                       v
       R0                      R1-A
baseline                  frozen BGE scorer
                                 |
                                 v
                               R1-B
                         same persisted capture
        |-----------------------|
        v
smoke-validation.json
```

`acquisition_execution_count=1` means one invocation of the existing Benchmark 006
native acquisition execution. The native resolver may legitimately perform multiple
bounded Need/provider calls inside that one request. The exporter does **not** merge
those distinct queries into an artificial candidate pool.

For this infrastructure smoke, the exporter selects the first non-empty initial
`solr-knowledge` provider result that can be matched to the initial
`ContextQueryPlan` for the same `context_need_ref`. Targeted/follow-up results are
excluded so a later plan can never be paired with an earlier provider result merely
because they share the same Need id.

This smoke does not read `ground-truth.json`, does not import the native benchmark
quality validator, and does not compute Recall/MRR or promotion evidence. An
execution artifact containing injected GT/quality keys is rejected.

## PASS gates

The smoke passes only when:

1. the native Benchmark 006 execution was invoked exactly once;
2. the exporter consumed no Ground Truth or quality annotations;
3. the AC-12c paired comparison is `VALID` on both replays;
4. both R1 executions use the exact same candidate-set fingerprint;
5. the frozen BGE scorer is invoked in both R1 executions;
6. R1 output and semantic fingerprints reproduce exactly;
7. pair semantic fingerprints reproduce exactly.

The existing AC-12c replay continues to enforce the frozen BGE model/revision,
parameters, runtime versions, offline model loading, query serializer and window rule.

## Run locally

```bash
bash benchmarks/120/006-smoke/run-smoke.sh /path/to/NeuroTrack_MS python
```

The corpus must already exist locally and the frozen revision must be present. The
runner does not clone, update, or substitute another corpus revision.

Outputs are written under `.artifacts/benchmark-120/006-infrastructure-smoke/` by
default and include the original execution inputs, acquisition snapshot/receipt,
AC-12c capture, R0/R1 pairs, and final smoke validation.

## Scientific boundary

A PASS here means only that the controlled experiment infrastructure is valid on a
real 006 acquisition. It does not mean reranking improved retrieval. Recall, MRR, GT
promotions/demotions and the heterogeneous 006/006A/006B/006C comparison remain
AC-12d evidence and must be evaluated separately.
