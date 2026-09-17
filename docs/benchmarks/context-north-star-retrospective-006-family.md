# Context North Star retrospective — Benchmark 006 family

Status: retrospective descriptive audit for #204  
Source study: #123 hybrid acquisition + frozen BGE composition  
Purpose: determine which North-Star metrics can be computed from already-frozen evidence and identify instrumentation gaps without changing or rerunning the historical treatment.

This document is **not new promotion evidence** for #123. The North-Star evaluator contract and acceptable-evidence grouping were defined after the historical run, so these results are descriptive/readiness evidence only.

## Source provenance

Authoritative historical study record:

- `docs/benchmarks/retrieval-promotion-decision-2026-09-11.md`
- workflow run: `34590738570`
- historical HEAD: `14f222fb699be03ef03a6e1541ab8f0f2e60bfa1`
- artifact id: `10267000012`
- artifact digest: `sha256:6f063da0835e1dbd00fcf8e00567b795375abce2b5f644e216f6fc116364ecdd`
- artifact name: `benchmark-123-hybrid-rerank-evidence`

The audit inspected the preserved per-scenario `evaluation.json` plus the original `source/execution.json` runtime evidence for 006/006A/006B/006C.

## Frozen corpus identities

| Scenario | Repository | Revision |
|---|---|---|
| 006 | `oalangomes/NeuroTrack_MS` | `74ce3244956a65baed61f1dae6f498cb2be4f3b7` |
| 006A | `oalangomes/NeuroTrack_Web` | `53a129faab4feff42d1e4fe239ccbeb3f206b4c0` |
| 006B | `oalangomes/neurotrack-app` | `25700b6a9a866f404678e70669deba60e338e0a2` |
| 006C | `oalangomes/agentsorch` | `63c9288bff7409c31ad19fda63e49f00894d4b4e` |

## Retrospective evaluator mapping

The frozen 006-family Ground Truth has two semantic satisfaction buckets per scenario:

```text
implementation
tests
```

The benchmark `ContextNeed` contracts also contain two required Needs with those roles and `minimum_relevant = 1`.

For this retrospective audit only, each required Need is therefore represented as one required-evidence group whose acceptable alternatives are the already-frozen `satisfying_sources` for that role:

```text
implementation Need
  -> any one frozen implementation satisfying source

tests Need
  -> any one frozen tests satisfying source
```

This preserves the original minimum-relevant semantics better than treating every one of the 15 retrieval GT paths as independently mandatory final-context evidence.

The 15 individual GT paths remain acquisition/ranking diagnostics.

Because this mapping is being formalized after the historical run, it MUST NOT be presented as independent holdout promotion evidence. Future controlled studies freeze evaluator annotations before evaluation.

## Observed historical outcome

The #123 R0 hybrid candidate pools recovered:

| Scenario | GT in hybrid candidate pool | Required Needs | Need outcome | Final ContextView |
|---|---:|---:|---|---|
| 006 | 3/3 | 2 | 2 unresolved | absent |
| 006A | 4/5 | 2 | 2 unresolved | absent |
| 006B | 4/4 | 2 | 2 unresolved | absent |
| 006C | 3/3 | 2 | 2 unresolved | absent |
| **Total** | **14/15** | **8** | **8 unresolved** | **0/4 produced** |

The runtime `context_resolution` reports also contain selected candidate evidence, while every required Need remains unresolved and every final `context_view` is `null`.

This is an important boundary observation:

```text
high candidate opportunity
!=
Need satisfaction
!=
ContextView production
```

It does not establish that retrieval was bad. It establishes that retrieval-local success alone was insufficient to describe the final governed context outcome in this frozen study.

## Retrospective North-Star metrics

Given the mapping above and the actual final runtime state:

### Required Evidence Coverage at ContextView

No scenario produced a `ContextView`, so no required-evidence group reached that boundary.

```text
006  = 0/2
006A = 0/2
006B = 0/2
006C = 0/2
suite = 0/8 = 0.0
```

This is a final-context metric. It does not replace the historical 14/15 candidate-pool retrieval result.

### Useful Context Yield

Not applicable for all four scenarios.

There is no bounded final `ContextView` and therefore no final-context token/item denominator:

```text
UsefulContextYield = N/A
```

Reporting `0.0` would incorrectly imply that a produced ContextView consisted entirely of useless material.

### Unresolved Need Rate

All eight required Needs remained explicitly unresolved:

```text
UnresolvedNeedRate = 8/8 = 1.0
```

### False Coverage Rate

No Need was reported as covered/satisfied, so the North-Star false-coverage denominator is zero:

```text
FalseCoverageRate = N/A
```

This MUST NOT be conflated with the historical benchmark validator's `false_coverage_total = 0`; the two metrics answer different questions.

### Irrelevant Context Ratio / Duplicate Context Ratio

Not applicable at the final ContextView boundary because no ContextView was produced.

Candidate-pool duplication/noise can still be studied as a retrieval diagnostic, but it is not the same metric.

## Stage-attribution readiness

The frozen artifacts contain meaningful evidence at several boundaries, but not every attribution can be reconstructed losslessly per Need.

| Boundary | Historical evidence | Readiness for #204 |
|---|---|---|
| acquisition | per-Need captured hybrid candidate pools and GT ranks | **EXACT** for candidate presence/rank diagnostics |
| ranking/fusion | R0 hybrid ordering and R1 reranked ordering | **EXACT** for frozen study ordering diagnostics |
| Resolver selection | global selected evidence plus coverage audit | **PARTIAL** for per-Need loss attribution |
| satisfaction | Need status/evidence refs and coverage `satisfied_by` | **EXACT** for the observed unresolved/satisfied outcome |
| ContextProjector | final `context_view` plus runtime stop state | **EXACT** for whether a ContextView existed; insufficient to attribute every missing item when satisfaction already failed |
| executor | Tripwire/context-only study; executor not called | **NOT APPLICABLE** for executor-quality evaluation |

The evaluator MUST therefore avoid automatically classifying every missing final-context item as a ContextProjector loss. Selection and satisfaction are distinct stages.

Where the artifacts prove that a required Need was unresolved before projection, the final missing ContextView is downstream consequence rather than evidence of a projection defect.

## Instrumentation gaps exposed by the retrospective

The historical evidence is strong enough to demonstrate the boundary problem but not enough to reconstruct all future North-Star metrics without ambiguity.

Current gaps relevant to future controlled runs:

1. durable per-Need identity mapping for evidence after Resolver selection;
2. explicit satisfying-evidence identities at the satisfaction boundary, separate from generic selected candidates;
3. final ContextView item identities and token accounting in a directly evaluator-consumable form;
4. explicit projection loss/truncation reasons per Need/evidence when satisfying evidence does not reach ContextView;
5. end-to-end latency/cost fields aligned to the exact evaluated context path where promotion decisions need operational guardrails.

These are **instrumentation gaps**, not proof of retrieval-quality regressions.

Any product/runtime instrumentation opened from this audit should capture already-existing governed facts. It must not add benchmark GT, acceptable-evidence aliases or evaluator classifications to runtime behavior.

## What this retrospective demonstrates

### Demonstrated

- the hybrid #123 acquisition had strong GT opportunity: 14/15 GT present across heterogeneous candidate pools;
- all eight required ContextNeeds nevertheless remained unresolved in the original runtime artifacts;
- none of the four scenarios produced a final ContextView;
- retrieval-local recall therefore did not describe final governed context quality;
- selection, satisfaction and final projection must remain independently observable.

### Not demonstrated

This retrospective does not prove:

- that hybrid retrieval regressed;
- that ContextProjector caused the unresolved Needs;
- that BGE caused the lack of ContextView;
- that the historical run should be reclassified for product promotion;
- that all 15 GT paths should have been mandatory final ContextView items;
- that runtime behavior should be modified to optimize these retrospective annotations.

## Impact on #204

The historical audit validates the need for a bounded ContextView North Star while also refining its diagnostic path to:

```text
ContextNeed
  -> Acquisition
  -> Ranking / Fusion
  -> Resolver Selection
  -> Satisfaction
  -> ContextProjector
  -> ContextView
  -> Executor
```

The first evaluator implementation must preserve these boundaries and return `unknown`/instrumentation-gap when historical or future evidence cannot isolate the loss stage.

## Next controlled proof

After the evaluator contract is validated and the minimum required observations are available, run at least one study through the governed #184 benchmark executor with evaluator annotations frozen before target evaluation.

The goal of that run is not to make a retrieval treatment win. It is to prove that the same evidence envelope can reproducibly answer:

- what entered acquisition;
- what survived ranking/fusion;
- what was selected;
- what satisfied the Need;
- what reached the bounded ContextView;
- what was lost and at which evidenced boundary;
- what the final context quality was under the frozen budget.
