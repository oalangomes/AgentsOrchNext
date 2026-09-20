# Exec plan — #204 Context engineering North Star and bounded evaluation contract

status: complete
issue: #204
pr: #243
owner: oalangomes / ChatGPT

## Goal

Define, instrument and validate a backend-neutral evaluation contract for bounded context quality so AgentsOrch can compare retrieval/composition treatments by the quality of the governed `ContextView`, while preserving stage-local diagnostics and keeping Ground Truth evaluator-only.

The issue must establish a reproducible answer to:

> How much trustworthy required evidence and useful non-redundant context reaches the bounded `ContextView` for a frozen `ContextNeed`, under fixed acquisition/context budgets and declared operational constraints?

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `docs/AGENTS.md`
- `tests/AGENTS.md`
- `docs/context-need.md`
- current ContextView / ContextProjector contracts
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`, especially AG-09, AG-10, AG-11, AG-15, AG-16 and AG-20
- #184 governed benchmark executor contract

## Boundary

### Starts with

- governed generic benchmark execution from #184;
- existing frozen heterogeneous benchmark evidence for 006/006A/006B/006C;
- current runtime stage boundaries and existing stage-local retrieval metrics;
- no North-Star metric contract in product runtime.

### Ends with

- a documented backend-neutral North-Star evaluation contract;
- a versioned evaluator-only evidence schema;
- deterministic required-evidence coverage, useful-context yield and guardrail metrics;
- evidence-derived failure attribution where stage telemetry exists;
- explicit instrumentation gaps where evidence cannot support a metric;
- retrospective evaluation of existing heterogeneous evidence where scientifically valid;
- post-execution adapter integrated with the governed 006-family drivers;
- governed execution proof through #184;
- recorded ADR/no-ADR decision based on exercised evidence.

## Non-goals / forbidden expansion

- no retrieval tuning or default promotion;
- no RRF/BM25/ANN/embedding changes;
- no Projection v4 unless a separate demonstrated representation gap warrants it;
- no change to `ContextNeed`, Resolver authority/currentness/satisfaction or ContextProjector policy merely to improve evaluator metrics;
- no Ground Truth, acceptable-evidence alternatives or benchmark annotations in runtime query/ranking/selection behavior;
- no backend-specific evaluator semantics;
- no universal opaque scalar score that hides correctness guardrails;
- no executor/model success used as the sole retrieval/context metric.

## Frozen decisions

- Ground Truth and evaluator annotations remain offline/evaluator-only — AG-15/AG-16.
- `Projection v3` and `ContextProjector` remain distinct boundaries.
- `acquisition != fusion != reranking != selection != satisfaction != projection`.
- Acquisition/Ranking are observed at the governed global candidate-pool boundary because Resolver may reuse candidates across Needs.
- Resolver Selection and RequirementSatisfaction remain per-Need boundaries.
- the primary evaluation boundary is the bounded `ContextView`; stage-local metrics remain diagnostic.
- required evidence may use frozen acceptable-evidence groups when multiple artifacts materially establish the same fact; this never becomes runtime retrieval metadata.
- macro scenario aggregation is primary for heterogeneous suites; micro aggregation is supplementary.
- fixed-budget treatments receive no free candidate/context budget.
- #184 remains execution/orchestration authority; metric meaning belongs to evaluator artifacts inside the payload, not the generic executor.

## Affected contracts / files

Evaluator contract and implementation:

- `docs/benchmarks/context-engineering-north-star.md`
- `docs/benchmarks/context-north-star-retrospective-006-family.md`
- `benchmarks/evaluation/context-evaluation.schema.json`
- `benchmarks/evaluation/core.py`
- `benchmarks/evaluation/native_execution.py`
- `benchmarks/evaluation/__init__.py`
- `tests/test_context_evaluation.py`
- `tests/test_context_evaluation_native.py`
- `tests/test_context_evaluation_driver_boundary.py`

Post-execution integration:

- `benchmarks/006/family/evaluate-context.sh`
- Solr lexical/dense/hybrid wrappers;
- OpenSearch lexical/dense/hybrid wrappers;
- Qdrant dense/hybrid wrappers.

No product runtime file under `src/agentsorch/**` is changed by this work.

## Risks and failure modes

- GT/evaluator metadata leaks into product runtime or retrieval behavior;
- useful-context ratio hides missing mandatory evidence;
- exact historical paths are treated as the only acceptable proof despite valid frozen alternatives;
- duplicate/irrelevant classifications are accepted as arbitrary caller assertions;
- Resolver selection is mistaken for ContextNeed satisfaction;
- Need-specific query ranking is mistaken for the global pool even though Resolver may reuse candidates across Needs;
- failure attribution is guessed rather than derived;
- missing telemetry is interpreted as success/failure rather than an instrumentation gap;
- macro aggregation hides corpus-level correctness regression;
- a treatment wins through extra candidate/context budget or an undeclared operational envelope;
- generic #184 executor becomes coupled to retrieval-specific metric semantics;
- thresholds are chosen after holdout outcomes are seen.

## Acceptance evidence

| AC | Behavior to prove | Test(s) / evidence | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Backend-neutral North-Star statement and metric semantics | architecture review | `docs/benchmarks/context-engineering-north-star.md` | complete |
| AC-02 | Frozen acceptable evidence without runtime leakage | evaluator + driver boundary tests | evaluator files + `tests/test_context_evaluation_driver_boundary.py` | complete; CI #976 green |
| AC-03 | Required Evidence Coverage and Useful Context Yield deterministic | unit tests | `tests/test_context_evaluation.py`, `tests/test_context_evaluation_native.py` | complete; CI #976 green |
| AC-04 | False coverage, irrelevant, duplicate and unresolved guardrails explicit | unit tests | evaluator tests | complete; CI #976 green |
| AC-05 | Macro and micro aggregation distinct/reproducible | unit tests | `tests/test_context_evaluation.py` | complete; CI #976 green |
| AC-06 | Loss boundary derived across acquisition/ranking/selection/satisfaction/ContextView | unit + historical artifact audit | evaluator tests + retrospective + governed run #35 | complete; CI #976 green |
| AC-07 | Versioned deterministic evaluator artifact identity/schema | unit tests | schema + evaluator tests | complete; CI #976 green |
| AC-08 | 006/006A/006B/006C historical evidence used only where inputs exist | retrospective audit | retrospective document | complete |
| AC-09 | Missing inputs become instrumentation gaps, not invented metrics | adapter tests + retrospective audit | evaluator adapter + retrospective | complete; CI #976 green |
| AC-10 | Governed #184 run emits evaluator evidence without moving semantics into executor | governed benchmark artifact | run #35 / `context-evaluation.json` inside #184 payload | complete |
| AC-11 | PROMISING/NEUTRAL/REGRESSION/INCONCLUSIVE semantics exercised under predeclared criteria | contract exercise + governed evidence | North-Star decision exercise; run #35 comparability=`insufficient_evidence` | complete |
| AC-12 | ADR/no-ADR decision after cross-treatment evidence | issue decision record | ADR 0034 | complete — ADR warranted and recorded |

## Retrospective finding from #123

```text
hybrid candidate opportunity: 14/15 GT
required ContextNeeds: 8
resolved required ContextNeeds: 0/8
final ContextViews produced: 0/4
```

This does not reclassify #123 and does not prove a retrieval regression. It demonstrates that candidate-pool recall is insufficient as a final context-quality metric.

The preserved artifact also proved that current runtime evidence already contains the required per-Need stage facts:

- `report.selected` + `candidate_need_associations` derive per-Need Resolver selection;
- `candidate_need_evaluations` derives per-Need RequirementSatisfaction;
- `LifecycleContextView v2` and ContextProjector telemetry already expose final evidence identities, projection actions, coverage loss and budget data when a view is produced.

Therefore no new product-runtime telemetry contract is currently justified for Selection or Satisfaction.

## Negative assertions

- evaluator code performs no retrieval/provider/network/runtime calls;
- benchmark annotations never become query hints, boosts, filters, Resolver input or ContextProjector policy;
- no `src/agentsorch/**` change is required for the current evaluator/integration slice;
- no treatment receives extra candidate/context budget;
- no selected candidate is treated as satisfying evidence without RequirementSatisfaction evidence;
- no absence from Ground Truth is automatically classified as irrelevant;
- no unknown stage is guessed when evidence cannot isolate the boundary;
- no historical metric is fabricated when required artifacts are absent;
- all family wrappers invoke evaluation only after runtime execution and frozen validation/check steps.

## Closure findings

- Governed #184 run #35 preserved the repository SHA in `context-evaluation.json` and bound the payload through the parent `GovernedBenchmarkEvidence` execution identity + manifest fingerprint; no generic-executor contract change is required.
- Run #35 used exact token-weighted evaluator mode and reported no instrumentation gaps.
- Operational latency/cost envelopes remain experiment-specific controls to predeclare when a future treatment makes a promotion decision; they are not a missing #204 runtime contract.
- Cross-treatment/back-end evidence supports a durable architectural rule, so ADR 0034 records the ContextView-bounded evaluation North Star.

## Implementation notes

Slices:

1. contract + evaluator schema + deterministic metrics — complete;
2. retrospective evidence audit — complete;
3. post-execution native adapter + backend-neutral 006-family integration — complete;
4. governed #184 execution proof — complete via run #35;
5. ADR/no-ADR decision — complete: ADR 0034 accepted.

Do not combine a retrieval treatment change with evaluator/instrumentation work in the same causal benchmark.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Evaluator slice:

```bash
ruff check benchmarks/evaluation tests/test_context_evaluation.py tests/test_context_evaluation_native.py tests/test_context_evaluation_driver_boundary.py
pytest -q tests/test_context_evaluation.py tests/test_context_evaluation_native.py tests/test_context_evaluation_driver_boundary.py tests/test_benchmark_006_family.py
```

## Completion record

- final status: implementation and governed evidence complete; closure documentation CI/review pending
- governed proof: #184 run #35, repository SHA `6ea3e7d7dba3b284d76cf1291cd9c42ce0644222`
- evaluator proof: `context-evaluation.json` present inside governed payload, token-weighted, no instrumentation gaps
- ADR decision: ADR 0034 accepted
- merged PR: pending
- residual risks: no architectural blocker identified; operational envelopes remain treatment-specific benchmark controls
