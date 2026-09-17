# Retrieval promotion decision — #120 / #123

Status: **completed evidence record**  
Date: 2026-09-11  
Issues: #120, #123, cleanup #181

This document is the durable repository-controlled record for the completed reranking and heterogeneous hybrid-composition study. It intentionally outlives the issue-specific GitHub Actions workflows and expiring workflow artifacts.

It records observations and promotion decisions separately. It does not change runtime behavior, retrieval defaults, Resolver semantics, or benchmark outcomes.

## Final architecture decision

The strongest near-term retrieval composition supported by the completed evidence is:

```text
ContextNeed
  ↓
lexical + dense acquisition
  ↓
RRF fusion
  ↓
high-recall bounded candidate pool
  ↓
Resolver / context selection
  ↓
ContextView
```

Promotion state:

| Capability | Decision |
|---|---|
| lexical / structured retrieval | compatibility baseline |
| dense retrieval | recommended capability |
| hybrid lexical + dense + RRF (`k=60`) | recommended opt-in; strongest current future-default candidate |
| RRF `k=60` | frozen for this evidence chain |
| frozen BGE reranking | experimental |
| hybrid + BGE as mandatory product path | not promoted |
| global default change | deferred to a separate compatibility decision |

Normative separation remains:

```text
acquisition != fusion != reranking != selection != satisfaction
```

## Frozen protocol identities

- reranking protocol: `reranking-r0-r1-v1`
- scorer query serializer: `agentsorch.rerank-query` v1
- candidate/provider ceiling: 80 where applicable
- rerank window: `min(80, captured_candidate_count)`
- RRF: `k=60`
- Projection: v3
- Ground Truth: terminal evaluator only
- R0/R1: same captured candidate pool
- R1 performs no acquisition, QueryPlan mutation, P6, relationship discovery, candidate admission, or corpus refresh

Canonical protocol: `docs/benchmarks/benchmark-120-reranking-protocol.md`.

## Frozen scorer identity

Primary scorer was frozen before target-corpus quality evaluation:

- scorer id: `bge-reranker-v2-m3`
- scorer version: `953dc6f`
- model: `BAAI/bge-reranker-v2-m3`
- model revision: `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`
- adapter: `sequence_classification`
- batch size: 8
- max length: 2048
- qualification device: CPU
- target-corpus Ground Truth used for scorer selection: false
- target-corpus quality evidence used for scorer selection: false

Canonical manifest: `docs/benchmarks/benchmark-120-primary-scorer-manifest.json`.

Authoritative scorer-qualification workflow run:

- run: `34529008123`
- conclusion: `success`
- historical workflow: `.github/workflows/reranking-scorer-qualification.yml`

The workflow path above is historical provenance. It is removed by #181 after this evidence is persisted.

## Frozen heterogeneous corpora

| Benchmark | Repository | Revision |
|---|---|---|
| 006 | `oalangomes/NeuroTrack_MS` | `74ce3244956a65baed61f1dae6f498cb2be4f3b7` |
| 006A | `oalangomes/NeuroTrack_Web` | `53a129faab4feff42d1e4fe239ccbeb3f206b4c0` |
| 006B | `oalangomes/neurotrack-app` | `25700b6a9a866f404678e70669deba60e338e0a2` |
| 006C | `oalangomes/agentsorch` | `63c9288bff7409c31ad19fda63e49f00894d4b4e` |

The corpus revisions are part of the scientific identity of the completed experiment and must not be changed retroactively.

## Infrastructure proof — real 006 capture/replay smoke

Authoritative workflow run:

- run: `34546585546`
- artifact id: `10179503734`
- artifact digest: `sha256:5bec02c2e1fc1ba8581495e96e85faa64271c93cf30f27d7358c9334910856d5`
- acquisition execution count: 1
- candidate count: 26
- pair A/B validity: `VALID`
- S1-S10: true
- Ground Truth used by execution path: false
- quality evidence used by execution path: false
- historical workflow: `.github/workflows/benchmark-120-006-smoke.yml`

Interpretation: the same-pool capture/replay machinery was proven against one real acquisition without allowing the treatment arm to reacquire candidates.

## #120 — lexical acquisition + frozen BGE

Authoritative evidence:

- workflow run: `34550242746`
- HEAD: `0604638a8ae25b0214801610c0cc2c1e8822a1e4`
- artifact id: `10180941347`
- artifact digest: `sha256:5338c36a5bb14003d05ba099fde31eaa0c8ac27981bd11e60cfb20a5bd5dc694`
- historical workflow: `.github/workflows/benchmark-120-ac12d.yml`

Observed aggregate:

- Ground Truth total: 15
- GT absent from captured lexical candidate pools: 13/15
- GT available to rerank: 2/15
- promotions: 2
- demotions: 0
- Recall@5: `0.066666666667 -> 0.133333333333`
- Recall@10: `0.133333333333 -> 0.133333333333`
- Recall@20: `0.133333333333 -> 0.133333333333`
- mean corpus MRR: `0.076388888889 -> 0.25`
- total scorer latency: `199715.916 ms`

Scientific decision:

**INCONCLUSIVE for promotion.**

The frozen BGE scorer showed positive conditional evidence when a relevant candidate was already present, but lexical acquisition exposed only 2/15 GT items to the reranker. The dominant limitation was acquisition opportunity, not an observed reranker regression.

Later #123 evidence must not be used retroactively to upgrade the #120 classification.

## #123 — hybrid acquisition + frozen BGE composition

Authoritative evidence:

- workflow run: `34590738570`
- job: `103271753205`
- HEAD: `14f222fb699be03ef03a6e1541ab8f0f2e60bfa1`
- artifact id: `10267000012`
- artifact digest: `sha256:6f063da0835e1dbd00fcf8e00567b795375abce2b5f644e216f6fc116364ecdd`
- historical workflow: `.github/workflows/benchmark-123-hybrid-rerank.yml`

Observed aggregate:

- Ground Truth total: 15
- H0 hybrid candidate coverage: 14/15 GT present
- lexical #120 candidate absence for comparison: 13/15 GT absent
- H0 Recall@5: `0.60`
- H1 Recall@5: `0.60`
- H0 Recall@10: `0.666666666667`
- H1 Recall@10: `0.866666666667`
- H0 Recall@20: `0.866666666667`
- H1 Recall@20: `0.933333333333`
- mean corpus MRR: `0.822916666666 -> 0.66875`
- BGE movements: 3 promotions / 6 demotions / 5 unchanged / 1 absent
- total BGE scorer latency: `580358.794 ms`

Scientific interpretation:

1. Hybrid lexical + dense acquisition with RRF materially improved candidate opportunity compared with the lexical-only heterogeneous capture.
2. The largest observed gain in the study came from acquisition, not from post-acquisition reranking.
3. Frozen BGE reranking improved deeper-cutoff recall in this composition but was not uniformly additive: demotions exceeded promotions and mean MRR regressed.
4. This result does not mean BGE is globally harmful; it means mandatory BGE-after-hybrid was not justified by this experiment.
5. No post-hoc scorer, window, embedding, RRF, K, QueryPlan, P6, Projection, Ground Truth, or budget tuning is part of this result.

Promotion decision:

- hybrid lexical + dense + RRF: **recommended opt-in**
- BGE reranking: **experimental**
- BGE as mandatory hybrid path: **not promoted**
- global retrieval default: **unchanged**

## Evidence boundaries

These studies establish evidence for acquisition/fusion/reranking only within their declared controls.

They do not claim that:

- the current Resolver consumes the experimental H1 reranked ordering as product ranking authority;
- a reranker score is authority, trust, grounding, or satisfaction;
- high retrieval recall implies ContextNeed satisfaction;
- one backend or one embedding model is universally optimal;
- hybrid has been promoted to the global product default.

The next product questions remain downstream of the candidate pool, especially bounded selection, ContextView yield, and ContextNeed satisfaction.

## Durable benchmark assets retained

The completed workflows are disposable orchestration; the following repository-controlled assets remain intentionally retained:

- `benchmarks/120/capture-replay/**`
- `benchmarks/120/scorer-qualification/**`
- `benchmarks/120/006-smoke/**`
- `benchmarks/120/ac12d/**`
- `benchmarks/123/hybrid-rerank/**`
- `docs/benchmarks/benchmark-120-reranking-protocol.md`
- `docs/benchmarks/benchmark-120-primary-scorer-manifest.json`
- `docs/benchmarks/benchmark-120-scorer-selection.md`
- `docs/benchmarks/benchmark-120-capture-replay.md`

These assets are retained because removal would reduce reproducibility or erase the exact frozen study machinery. Their dedicated GitHub Actions workflows are not retained as active execution paths.

## Historical workflow retirement

Issue #181 retires these completed one-off workflow entry points:

```text
.github/workflows/reranking-scorer-qualification.yml
.github/workflows/benchmark-120-006-smoke.yml
.github/workflows/benchmark-120-ac12d.yml
.github/workflows/benchmark-123-hybrid-rerank.yml
```

References to these paths in this document are historical provenance, not instructions to execute them.

Future reusable benchmark orchestration should be governed by a separate contract/issue rather than by cloning these historical workflows.
