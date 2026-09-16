# Issue #221 — governed Benchmark 006 family generalization

## Status

Implementation candidate ready for CI. Operational hybrid smokes for 006A/006B/006C remain required before #221 is considered complete.

## Architectural separation

```text
BenchmarkSpec
  = frozen scientific/corpus identity

DriverSpec
  = allowlisted execution mechanism

Manifest
  = one authorized governed execution

GovernedBenchmarkEvidence
  = immutable execution evidence
```

The reusable Solr family driver is not allowed to redefine corpus identity. It can execute only benchmark specs registered at the exact repository SHA under `benchmarks/006/family/specs.json`.

## Frozen source of truth

006/006A/006B/006C repository revisions, corpus checksums, Projection v3 fingerprint and embedding serializer identity were taken from the previously persisted heterogeneous evidence produced by Benchmark #123 (workflow run `34590738570`, artifact `10267000012`).

The migration does not infer new frozen values after observing new rankings.

## Runtime/evaluator boundary

Runtime specs contain Demand and ContextNeeds only. Evaluation Ground Truth is stored separately in `benchmarks/006/family/ground-truth.json` and is selected only after runtime execution completes.

The family validator reuses native Benchmark 006 harness invariants but deliberately removes 006-only historical conclusions (`historical_arm_a`, `product_goal_3_of_3_false_coverage_zero`). It emits a scenario-neutral `all_ground_truth_recovered_false_coverage_zero` diagnostic instead.

## Compatibility

The existing `006-native` and `006-qdrant` driver identifiers remain allowlisted and restricted to the original `006` BenchmarkSpec. The existing `.agentsorch/benchmark.yaml` therefore remains valid.

The new `006-family-solr` driver can execute registered 006-family single-repository scenarios without duplicating one driver per corpus.

## Operational proof still required

Run the following manifests through the governed workflow using an exact repository SHA:

- `benchmarks/006/family/manifests/006a-hybrid.yaml`
- `benchmarks/006/family/manifests/006b-hybrid.yaml`
- `benchmarks/006/family/manifests/006c-hybrid.yaml`

These runs are reproducibility/genericity smokes, not a replacement for the historical 9-arm research matrix and not a product-default promotion study.
