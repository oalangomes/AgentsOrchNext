# Issue #221 — governed Benchmark 006 family generalization

## Status

Completed. The governed hybrid portability campaign for 006A/006B/006C passed across Solr, OpenSearch and Qdrant on the post-#242 baseline. Issue #221 acceptance was recorded and the issue was closed as completed.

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

## Operational proof completed

Versioned hybrid smoke manifests were executed for 006A/006B/006C under every supported family backend.

| BenchmarkSpec | Solr | OpenSearch | Qdrant |
|---|---|---|---|
| 006A | PASS — run `35270262565` | PASS — run `35270273225` | PASS — run `35270285546` |
| 006B | PASS — run `35270289294` | PASS — run `35270297032` | PASS — run `35270302958` |
| 006C | PASS — run `35270311369` | PASS — run `35270319438` | PASS — run `35270326619` |

All nine governed executions produced valid evidence and the operational smoke PRs #229–#237 were closed without merge after evidence collection.

### Observed retrieval outcomes

The portability campaign also produced evaluator-side Ground Truth recovery diagnostics:

| BenchmarkSpec | Solr hybrid | OpenSearch hybrid | Qdrant hybrid |
|---|---:|---:|---:|
| 006A | 4/5, FC=0 | 4/5, FC=0 | 5/5, FC=0 |
| 006B | 4/4, FC=0 | 4/4, FC=0 | 4/4, FC=0 |
| 006C | 3/3, FC=0 | 3/3, FC=0 | 3/3, FC=0 |

For these nine runs, final Ground Truth recovery was equal to initial recovery; bounded follow-up did not add recovered Ground Truth files.

In all nine runs, the frozen runtime implementation/test ContextNeeds remained `gap`/unresolved under the normal Resolver acceptance and grounding rules. Ground Truth recovery is an evaluator metric and is not equivalent to runtime ContextNeed satisfaction. This campaign therefore proves governed backend portability and retrieval acquisition behavior, not end-to-end ContextView satisfaction.

The 9/9 PASS result proves portability/reproducibility of the governed execution contract. It is not a backend ranking, does not replace the historical research matrix, and does not promote a product default.
