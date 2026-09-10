# Benchmark #120 — AC-12c persisted candidate capture/replay

Status: **implementation in progress**

Parent protocol: `reranking-r0-r1-v1`

Primary scorer: `BAAI/bge-reranker-v2-m3` at revision
`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`

Issue: #120

## Purpose

AC-12c turns the frozen R0/R1 protocol into an executable same-pool replay
contract before any target-corpus quality measurement.

The slice does not acquire candidates itself and does not evaluate Ground Truth.
It persists the output of one externally completed acquisition, reconstructs the
exact frozen `RerankInput`, emits R0 and R1 from that same capture, and validates
paired-comparison invariants.

## Frozen data flow

```text
acquisition executed once, reranking disabled
                  |
                  v
       acquisition snapshot
                  |
                  v
          persisted capture
          /              \
         /                \
        v                  v
 R0 exact baseline   R1 frozen BGE scorer
                           |
                           v
                  RerankingKernel
         \                /
          \              /
           v            v
             pair validity
```

No R1 path accepts a retrieval backend, repository/worktree, candidate-admission
callback, QueryPlan mutation, P6 execution, or Ground Truth.

## Capture contract

Capture schema version: `1`.

One source snapshot records the frozen acquisition identity:

- scenario id;
- corpus id and exact revision;
- demand fingerprint;
- QueryPlan fingerprint;
- captured P6 trajectory fingerprint;
- backend id/version;
- retrieval mode;
- retrieval-config fingerprint;
- embedding identity when applicable;
- Projection id/version/fingerprint;
- candidate budget;
- backend top-K;
- ordered candidate evidence;
- query signals used by the scorer serializer.

The capture canonicalizes the scorer-facing query through
`agentsorch.rerank-query` v1 and, for non-empty candidate pools, persists the
exact `RerankInput.to_mapping()` generated with the AC-12b frozen scorer
identity/parameters.

The persisted capture is bound by a `capture_fingerprint`. Candidate content and
ordering remain independently bound by the existing
`candidate_set_fingerprint`.

## R0 contract

R0:

- preserves the capture candidate sequence at JSON value level;
- invokes no scorer;
- adds no rank signal;
- preserves original score/provenance;
- references the same capture and candidate-set fingerprints.

## R1 contract

R1:

- restores only persisted `RerankInput`;
- validates the selected scorer manifest before scoring;
- applies the existing `RerankingKernel`;
- cannot admit/remove/replace candidates;
- preserves original score/provenance;
- records input/output/candidate-set fingerprints;
- records scorer latency separately from semantic fingerprints;
- propagates scorer failure without fallback.

For an empty pool, R1 is `NOT_APPLICABLE`; it never manufactures a candidate or
invokes the scorer.

## Pair-validity v1

The pair is `VALID` only if:

1. R0 and R1 point to the exact same capture fingerprint.
2. R0 and R1 have the exact same candidate-set fingerprint as capture.
3. R0 is the exact captured order/evidence.
4. R1 preserves the exact candidate identity set.
5. R1 preserves source, original rank, original score, provenance, revision and
   checksum for every candidate.
6. R1 scorer identity/version/model/revision/parameters equal the frozen AC-12b
   manifest.
7. Scorer query serialization is `agentsorch.rerank-query` v1.
8. R1 exposes no acquisition, query-mutation, Ground-Truth, or candidate-admission
   dependency.
9. No Ground-Truth/quality field is present in the capture.
10. Non-empty R1 is complete, scorer-invoked, and carries a real output
    fingerprint; scorer failure cannot masquerade as R0.

Before those semantic gates are accepted, V0 integrity checks reconstruct the
expected R0 document and the persisted `RerankResult` for R1. Stored fingerprint
strings are not trusted without recomputation.

Any failed gate is `INVALID`. It must not enter quality aggregation.

## Architectural evidence

The structural test suite must prove:

- deterministic repeated replay has the same input/output semantic fingerprint;
- capture tampering is rejected;
- GT-like fields are rejected before persistence;
- candidate pools above frozen acquisition budget are rejected;
- scorer-manifest drift is rejected;
- scorer failure is explicit;
- zero-candidate behavior is no-op/not-applicable;
- replay source has no retrieval backend/acquisition imports;
- persisted R0/R1 integrity is recomputed instead of trusting stored fingerprint strings;
- real replay runtime/device matches the frozen AC-12b manifest;
- Hugging Face/Transformers model loading is offline during R1.

These tests use a deterministic fake scorer only to exercise the boundary. They
do not choose or replace the frozen BGE treatment.

## AC-12c completion gate

AC-12c is complete when:

- [ ] capture/replay implementation is committed on the stacked branch;
- [ ] structural tests pass in repository CI;
- [ ] PR diff contains no product runtime changes;
- [ ] Architecture Guardian finds no blocker;
- [ ] one synthetic persisted capture produces `R0`, `R1`, and
      `pair-validity.status=VALID`;
- [ ] deterministic second replay reproduces R1 semantic/output fingerprints.

Only then may #120 proceed to the 006 infrastructure smoke and later target
quality measurements.
