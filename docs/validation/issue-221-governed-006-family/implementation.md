# Issue #221 — governed Benchmark 006 family generalization

## Status

Implementation candidate ready for CI. Governed hybrid portability smokes for 006A/006B/006C across the selectable backends remain required before #221 is considered complete.

## Architectural separation

```text
BenchmarkSpec
  = frozen scientific/corpus identity

DriverSpec
  = allowlisted backend execution capability

Manifest
  = one authorized governed execution

GovernedBenchmarkEvidence
  = immutable execution evidence
```

A BenchmarkSpec is backend-independent. The same frozen 006/006A/006B/006C scenario can be paired only with an allowlisted DriverSpec that declares support for that spec and retrieval mode.

## Backend capability matrix

| Driver | 006/A/B/C | lexical | dense | hybrid |
|---|---|---|---|---|
| `006-family-solr` | yes | yes | yes | yes |
| `006-family-opensearch` | yes | yes | yes | yes |
| `006-family-qdrant` | yes | no | yes | yes |

Qdrant lexical-only is intentionally unsupported and fails closed. No fallback or lexical emulation is allowed.

## Frozen source of truth

006/006A/006B/006C repository revisions, corpus checksums, Projection v3 fingerprint, Demand/ContextNeeds and embedding serializer identity are preserved from the previously persisted heterogeneous evidence/contracts. Hybrid fusion remains RRF with frozen `k=60`.

The migration does not infer new frozen values after observing new rankings.

## Runtime/evaluator boundary

Runtime specs contain Demand and ContextNeeds only. Evaluation Ground Truth is stored separately in `benchmarks/006/family/ground-truth.json` and is selected only after runtime execution completes.

The family validator reuses native Benchmark 006 harness invariants but deliberately removes 006-only historical conclusions (`historical_arm_a`, `product_goal_3_of_3_false_coverage_zero`). It emits scenario-neutral recovery and false-coverage diagnostics instead.

## Governed backend lifecycle

- Solr reuses the existing isolated governed lifecycle.
- OpenSearch uses the pinned `opensearchproject/opensearch:3.8.0` service under the `opensearch` compose profile, with a per-run port and index identity.
- Qdrant reuses the pinned `qdrant/qdrant:v1.19.0` isolated lifecycle.
- Backend services are started only when the selected driver requires them and are torn down with volumes after execution.
- Ollama is required only for dense/hybrid modes and the allowlisted model remains `embeddinggemma`.

## Compatibility

The existing `006-native` and `006-qdrant` identifiers remain allowlisted and restricted to the original `006` BenchmarkSpec. Existing legacy manifests retain their requirement shape.

New family drivers select backend capability without duplicating BenchmarkSpec, Demand, ContextNeeds or Ground Truth.

## Operational proof still required

Versioned hybrid smoke manifests exist for 006A/006B/006C under each supported family backend:

- Solr: `006a-hybrid.yaml`, `006b-hybrid.yaml`, `006c-hybrid.yaml`
- OpenSearch: `006a-opensearch-hybrid.yaml`, `006b-opensearch-hybrid.yaml`, `006c-opensearch-hybrid.yaml`
- Qdrant: `006a-qdrant-hybrid.yaml`, `006b-qdrant-hybrid.yaml`, `006c-qdrant-hybrid.yaml`

These runs are portability/reproducibility smokes, not a replacement for the historical research matrix and not a product-default promotion study.
