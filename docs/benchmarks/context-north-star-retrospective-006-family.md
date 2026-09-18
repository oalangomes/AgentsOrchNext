# Context North Star retrospective — Benchmark 006 family

Status: retrospective descriptive audit for #204  
Source study: #123 hybrid acquisition + frozen BGE composition  
Purpose: determine which North-Star metrics and stage observations can be reconstructed from already-frozen evidence without changing or rerunning the historical treatment.

This document is **not new promotion evidence** for #123. The North-Star evaluator contract and acceptable-evidence grouping were formalized after the historical run, so these results are descriptive/readiness evidence only.

## Source provenance

Authoritative historical study record:

- `docs/benchmarks/retrieval-promotion-decision-2026-09-11.md`
- workflow run: `34590738570`
- historical HEAD: `14f222fb699be03ef03a6e1541ab8f0f2e60bfa1`
- artifact id: `10267000012`
- artifact digest: `sha256:6f063da0835e1dbd00fcf8e00567b795375abce2b5f644e216f6fc116364ecdd`
- artifact name: `benchmark-123-hybrid-rerank-evidence`

The audit inspected the preserved per-scenario `evaluation.json` and original `source/execution.json` runtime evidence for 006/006A/006B/006C.

## Frozen corpus identities

| Scenario | Repository | Revision |
|---|---|---|
| 006 | `oalangomes/NeuroTrack_MS` | `74ce3244956a65baed61f1dae6f498cb2be4f3b7` |
| 006A | `oalangomes/NeuroTrack_Web` | `53a129faab4feff42d1e4fe239ccbeb3f206b4c0` |
| 006B | `oalangomes/neurotrack-app` | `25700b6a9a866f404678e70669deba60e338e0a2` |
| 006C | `oalangomes/agentsorch` | `63c9288bff7409c31ad19fda63e49f00894d4b4e` |

## Retrospective evaluator mapping

The frozen 006-family Ground Truth contains two semantic satisfaction buckets per scenario:

```text
implementation
tests
```

The benchmark `ContextNeed` contracts contain the same two required roles with `minimum_relevant = 1`. For this retrospective audit, each required Need is represented as one required-evidence group whose alternatives are the already-frozen `satisfying_sources` for that role:

```text
implementation Need -> any one frozen implementation satisfying source
tests Need          -> any one frozen tests satisfying source
```

This preserves the original minimum-relevant semantics better than treating all 15 retrieval GT paths as independently mandatory final-context evidence. The 15 individual GT paths remain acquisition/ranking diagnostics.

Because the required-evidence grouping is being formalized after the historical run, it MUST NOT be presented as independent holdout promotion evidence. Future controlled studies freeze evaluator annotations before target evaluation.

## Observed historical outcome

| Scenario | GT in hybrid candidate pool | Required Needs | Need outcome | Final ContextView |
|---|---:|---:|---|---|
| 006 | 3/3 | 2 | 2 unresolved | absent |
| 006A | 4/5 | 2 | 2 unresolved | absent |
| 006B | 4/4 | 2 | 2 unresolved | absent |
| 006C | 3/3 | 2 | 2 unresolved | absent |
| **Total** | **14/15** | **8** | **8 unresolved** | **0/4 produced** |

The frozen runtime evidence therefore proves:

```text
high candidate opportunity
!=
Resolver selection
!=
RequirementSatisfaction
!=
ContextView production
```

It does not establish that retrieval was bad. It establishes that retrieval-local success alone was insufficient to describe final governed context quality.

## Retrospective North-Star metrics

### Required Evidence Coverage at ContextView

No scenario produced a `ContextView`:

```text
006  = 0/2
006A = 0/2
006B = 0/2
006C = 0/2
suite = 0/8 = 0.0
```

This final-context metric does not replace the historical 14/15 candidate-pool result.

### Useful Context Yield

Not applicable for all four scenarios because no bounded final `ContextView` exists and therefore no final-context denominator exists:

```text
UsefulContextYield = N/A
```

Reporting `0.0` would incorrectly imply that a produced ContextView consisted entirely of useless material.

### Unresolved Need Rate

```text
UnresolvedNeedRate = 8/8 = 1.0
```

### False Coverage Rate

No Need was reported satisfied, so the denominator is zero:

```text
FalseCoverageRate = N/A
```

This MUST NOT be conflated with the historical validator's `false_coverage_total`; the metrics answer different questions.

### Irrelevant / Duplicate Context Ratios

Not applicable at the final ContextView boundary because no ContextView was produced. Candidate-pool duplication/noise remains a retrieval diagnostic, not the same metric.

## Stage-attribution readiness — corrected after artifact inspection

The preserved `execution.json` contains more exact stage evidence than the first audit assumed.

| Boundary | Persisted evidence | Readiness for #204 |
|---|---|---|
| acquisition | provider candidates plus `candidate_order_before_cutoff` | **EXACT** for observed global candidate opportunity |
| ranking/fusion | provider returned/admitted candidate sets and historical R0/R1 ordering evidence | **EXACT** for the frozen candidate boundary |
| Resolver selection | `report.selected` + `need_resolution.candidate_need_associations` | **EXACT** for per-Need selected identities when both are emitted |
| satisfaction | `need_resolution.candidate_need_evaluations` with `requirement_id`, `source`, `satisfied`, rejection/grounding fields + final Need status | **EXACT** for candidate × Need RequirementSatisfaction evidence |
| ContextProjector | persisted `LifecycleContextView v2` supports evidence refs, projection actions, `coverage_lost`, budgets and limits | **AVAILABLE** in current contract; historical #123 never reached this boundary |
| executor | Tripwire/context-only study; executor not called | **NOT APPLICABLE** for #123 |

### Global acquisition/ranking boundary

The 006 artifact proves that Resolver selection can reuse candidates across Needs. Some candidates selected for the `tests` Need were discovered through other provider/query work and were not returned by the provider call labeled specifically for that Need.

Therefore the North-Star adapter treats Acquisition/Ranking as the **governed global candidate pool** and treats Selection/Satisfaction as **per-Need** observations:

```text
global acquired/ranked candidate pool
  -> per-Need Resolver selection
  -> per-Need RequirementSatisfaction
  -> bounded ContextView
```

This avoids falsely classifying legitimate cross-Need cooperation as evidence invented after ranking.

## What is no longer an instrumentation gap

The artifact audit closes two gaps from the initial retrospective hypothesis:

1. **Per-Need Resolver selection identity already exists** through `candidate_need_associations` combined with global `selected` evidence.
2. **Per-Need satisfying-evidence identity already exists** through `candidate_need_evaluations[satisfied=true]` plus final `ContextNeed` status.

No runtime contract change is justified for those facts.

`LifecycleContextView v2` and `ContextProjector` telemetry also already expose the primitives needed for produced-view evaluation: evidence identities, projection actions, item token counts where available, truncation/omission reasons, lost coverage, budget usage and limits. The #204 adapter consumes those persisted facts post-execution rather than introducing a parallel ContextView schema.

## Remaining instrumentation/readiness gaps

The remaining gaps are narrower:

- a produced ContextView may lack exact per-item token counts for some items; in that case the evaluator MUST label the result `item_weighted_approximation` instead of fabricating tokens;
- operational latency/cost must be aligned to the exact evaluated path before a treatment can use those values as promotion guardrails;
- generic #184 execution identity binds the payload at the parent `GovernedBenchmarkEvidence` envelope; driver-local `ContextEvaluationEvidence` may have null parent execution/manifest IDs when the runner does not propagate them, but MUST preserve its own repository/corpus/treatment/evaluator identities;
- future artifact versions that omit any stage observation must yield `unknown` plus an instrumentation gap, not a guessed diagnosis.

These are instrumentation/readiness concerns, not retrieval-quality regressions.

## What this retrospective demonstrates

### Demonstrated

- hybrid #123 exposed 14/15 GT items across heterogeneous candidate pools;
- all eight required ContextNeeds nevertheless remained unresolved;
- none of the four scenarios produced a final ContextView;
- acquisition recall did not describe final governed context quality;
- the existing runtime already persists exact per-Need Resolver selection and RequirementSatisfaction evidence needed by the #204 adapter;
- global acquisition/ranking and per-Need selection/satisfaction are distinct boundaries.

### Not demonstrated

This retrospective does not prove:

- that hybrid retrieval regressed;
- that ContextProjector caused the unresolved Needs;
- that BGE caused the lack of ContextView;
- that the historical #123 promotion decision should change;
- that all 15 GT paths should be mandatory final ContextView items;
- that runtime behavior should be modified to optimize retrospective annotations.

## Impact on #204

The evidence supports the diagnostic path:

```text
ContextNeed
  -> global Acquisition
  -> global Ranking / Fusion
  -> per-Need Resolver Selection
  -> per-Need RequirementSatisfaction
  -> ContextProjector
  -> ContextView
  -> Executor
```

The adapter must derive stage attribution from persisted evidence and return `unknown`/instrumentation-gap whenever a boundary cannot be proven.

## Additional governed evidence — #221 post-#242 portability campaign

Issue #221 produced a second, stronger retrospective source after the #123 study: nine governed hybrid runs using the same frozen 006A/006B/006C BenchmarkSpecs across Solr, OpenSearch and Qdrant.

These runs were executed after #242, under the governed executor, with candidate budget 80 and RRF k=60 frozen. They were portability/reproducibility smokes, not backend-promotion experiments.

### Governed run identities

| Scenario | Solr | OpenSearch | Qdrant |
|---|---|---|---|
| 006A | `35270262565` | `35270273225` | `35270285546` |
| 006B | `35270289294` | `35270297032` | `35270302958` |
| 006C | `35270311369` | `35270319438` | `35270326619` |

All nine runs completed with governed evidence status `success` and validation status `valid`.

### Stage observations reconstructed from the frozen artifacts

| Scenario/backend | GT recovered | GT marked `selected_as_evidence` | Required Needs | Final Need status | Final ContextView |
|---|---:|---:|---:|---|---|
| 006A / Solr | 4/5 | 4/5 | 2 | 2 unresolved | absent |
| 006A / OpenSearch | 4/5 | 4/5 | 2 | 2 unresolved | absent |
| 006A / Qdrant | 5/5 | 5/5 | 2 | 2 unresolved | absent |
| 006B / Solr | 4/4 | 3/4 | 2 | 2 unresolved | absent |
| 006B / OpenSearch | 4/4 | 3/4 | 2 | 2 unresolved | absent |
| 006B / Qdrant | 4/4 | 4/4 | 2 | 2 unresolved | absent |
| 006C / Solr | 3/3 | 2/3 | 2 | 2 unresolved | absent |
| 006C / OpenSearch | 3/3 | 2/3 | 2 | 2 unresolved | absent |
| 006C / Qdrant | 3/3 | 3/3 | 2 | 2 unresolved | absent |

Every run recorded `false_coverage_total = 0` in the historical 006-family validator. Initial and final GT recovery were identical in all nine runs, so bounded follow-up added no new GT recovery in this campaign.

The 006A acquisition difference is concrete: Solr/OpenSearch did not recover `src/app/dashboard/page.tsx`, while Qdrant did. In 006B and 006C all backends recovered the full GT set, although the validator's `selected_as_evidence` count still differed by backend.

### North-Star interpretation

Across the nine governed runs:

```text
candidate acquisition can be complete
  !=
all GT marked selected_as_evidence
  !=
ContextNeed satisfaction
  !=
ContextView production
```

The strongest examples are 006B and 006C:

- 006B: every backend recovered 4/4 GT, but all six required Needs across the three runs remained unresolved and no ContextView was produced;
- 006C: every backend recovered 3/3 GT, but all six required Needs across the three runs remained unresolved and no ContextView was produced.

This is direct evidence for #204's stage separation. It is not evidence that retrieval should be retuned.

### Retrospective North-Star metrics for the #221 campaign

Because no run produced a final ContextView:

```text
RequiredEvidenceCoverage@ContextView = 0/18 required Needs
UsefulContextYield                  = N/A
UnresolvedNeedRate                  = 18/18 = 1.0
FalseCoverageRate                   = N/A
```

The North-Star false-coverage denominator is zero because no Need was reported covered/satisfied. This is distinct from the 006-family validator's `false_coverage_total = 0`.

### Impact on attribution work

The #221 evidence strengthens the boundary between #204 and #202:

- #204 owns the metric/evaluation contract and the distinction between acquisition opportunity and bounded final-context quality;
- #202 should own reusable diagnostic attribution of *why* selected/recovered evidence did not become satisfying evidence or a ContextView.

The campaign does not justify changing Resolver or satisfaction semantics inside #204. It justifies preserving the stage boundary and carrying exact persisted observations into the evaluator.

## Next controlled proof

The evaluator is now integrated post-execution into the governed 006-family wrappers. The next controlled run through #184 should freeze evaluator annotations before target evaluation and verify that the copied payload contains `context-evaluation.json` alongside the runtime/validation artifacts.

The goal is not to make a retrieval treatment win. It is to prove that one governed evidence envelope can reproducibly answer what entered acquisition, what survived ranking/fusion, what was selected, what satisfied each Need, what reached the bounded ContextView, and which evidenced boundary lost required context.
