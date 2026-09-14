# Issue #118 — Qdrant dense+sparse hybrid delivery

## Scope

Issue #118 evolves the specialized Qdrant backend from proven dense-only
retrieval to an opt-in dense+sparse hybrid mode while preserving the existing
backend-neutral retrieval contract.

## Capability truthfulness

Qdrant advertises:

- `lexical=false`;
- `dense=true`;
- `hybrid=true`;
- `reranking=false`;
- `ltr=false`.

Hybrid therefore requires the neutral `dense + hybrid` capabilities. It does
not imply that the Qdrant adapter supports standalone lexical-only retrieval.
An explicit lexical-only request fails closed as unsupported.

## Hybrid boundary

```text
Projection v3 -> EmbeddingProvider -> Qdrant dense --------┐
                                                           ├-> FusionInput -> FusionKernel -> RRF k=60
Projection v3 -> deterministic lexical -> Qdrant sparse ---┘
```

The sparse transport/storage mechanics remain Qdrant-specific. Candidate fusion
and its provenance remain in the shared backend-neutral `FusionKernel`.

## Grounding

Dense similarity never creates lexical grounding. Sparse results are admitted
to the lexical side only when deterministic query terms intersect the stored
Projection v3 lexical representation. Projection v3 matching then produces the
normal matched terms/signals and `QueryMatchEvidence`.

## Compatibility

Dense-only remains the compatibility path. New snapshots persist sparse-vector
and analyzer identity. Hybrid search fails closed and requests a rebuild when a
snapshot lacks or drifts from that sparse contract.

## Validation

Before PR creation:

- focused Qdrant/retrieval/fusion suite: 61 tests passed;
- Ruff: clean;
- mypy on Qdrant sparse/backend/retrieval contracts: clean;
- Benchmark 006 dense/hybrid wrappers: shell syntax valid;
- real repository-pinned Qdrant v1.19 integration: passed for rebuild,
  dense-only, dense+sparse hybrid, shared RRF and grounding.

The frozen NeuroTrack_MS A/B benchmark is prepared but not claimed as executed
by this implementation delivery.
