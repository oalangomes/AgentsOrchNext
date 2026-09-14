# Benchmark 006 — Qdrant dense vs dense+sparse hybrid (#118)

Issue: #118  
Parent: #113  
Depends on: #115 and the shared fusion boundary from #119.

## Research question

Does adding a deterministic native Qdrant sparse lexical channel to the proven
Projection v3 dense arm improve candidate acquisition without weakening
reproducibility, grounding, or backend-neutral retrieval semantics?

This document defines the executable comparison. It does **not** claim a new
NeuroTrack result until both frozen arms are executed and their artifacts are
validated.

## Frozen benchmark controls

Both arms retain the existing Benchmark 006 controls:

- corpus: `oalangomes/NeuroTrack_MS`;
- revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- corpus checksum: `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`;
- Projection v3 fingerprint: `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`;
- candidate budget / K: `80`;
- embedding provider: Ollama;
- embedding model: `embeddinggemma` unless explicitly overridden by the same
  value for both arms;
- embedding serializer: `projection-v3`;
- QueryPlan, ContextNeeds, ground truth, P6 and resolver budgets are unchanged;
- no reranking, LTR, HyDE, multi-query expansion or benchmark-specific
  vocabulary is introduced.

## Arms

### A — Qdrant dense-only

```bash
bash benchmarks/006/native/run-qdrant-dense.sh /path/to/NeuroTrack_MS
```

Neutral retrieval intent:

```yaml
retrieval:
  dense:
    enabled: true
    embedding:
      provider: ollama
      model: embeddinggemma
  hybrid:
    enabled: false
    strategy: rrf
```

This is the compatibility arm for the historical Qdrant vector-only evidence.
The rebuilt collection now also carries the deterministic sparse index so that
A and B use the same indexed corpus contract, but the sparse channel is not
queried or fused in Arm A.

### B — Qdrant dense + native sparse + shared RRF

```bash
bash benchmarks/006/native/run-qdrant-hybrid.sh /path/to/NeuroTrack_MS
```

Neutral retrieval intent:

```yaml
retrieval:
  dense:
    enabled: true
    embedding:
      provider: ollama
      model: embeddinggemma
  hybrid:
    enabled: true
    strategy: rrf
```

Acquisition is independent by channel:

```text
Projection v3 -> EmbeddingGemma -> Qdrant dense --------┐
                                                        ├-> FusionInput -> FusionKernel -> RRF k=60
Projection v3 -> deterministic hashed lexical -> sparse ┘
```

The sparse channel is a named Qdrant vector (`lexical`) using the Qdrant IDF
modifier. Document/query weights are deterministic binary weights. Terms are
mapped to stable uint32 sparse indices from SHA-256; the analyzer identity and
fingerprint are persisted in the snapshot.

Fusion remains in AgentsOrch rather than using engine-native fusion. This keeps
the fusion policy, `k=60`, provenance and replay fingerprints identical to the
backend-neutral #119 boundary.

## Grounding contract

Dense similarity alone continues to produce no lexical `matched_terms`,
`matched_signals` or `QueryMatchEvidence`.

Sparse candidates are accepted into the lexical side of fusion only when the
actual query terms and the candidate's Projection v3 lexical terms intersect.
After that guard, normal Projection v3 match semantics produce lexical
`QueryMatchEvidence`. A sparse hash collision therefore cannot become lexical
grounding merely because Qdrant returned a sparse hit.

## Evidence to compare after execution

Record, without comparing raw backend scores across engines:

- initial and final GT recovery;
- GT ranks and worst GT rank;
- false coverage;
- dense-only, sparse-only and both-channel candidate contribution;
- fused rank changes relative to dense-only;
- unresolved ContextNeeds / satisfaction outcomes;
- Context Resolution duration;
- rebuild/index duration;
- sparse analyzer and fusion fingerprints;
- failures, unsupported-capability behavior and snapshot compatibility.

Recall@K or MRR should only be published if the produced artifacts support a
formally comparable calculation. Do not infer those metrics from a few observed
GT ranks.

## Already validated before NeuroTrack execution

The implementation has a separate real-backend integration proof using the
repository-pinned Qdrant `v1.19.0`. That proof covers collection creation with
dense + named sparse vectors, rebuild, dense-only search, sparse acquisition,
shared RRF fusion and grounding behavior. It is implementation evidence, not a
Benchmark 006 result.

## Result status

**Pending controlled A/B execution on the frozen NeuroTrack_MS corpus.**
