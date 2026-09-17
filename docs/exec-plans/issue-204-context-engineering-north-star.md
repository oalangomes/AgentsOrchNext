# Exec plan — #204 Context engineering North Star and bounded evaluation contract

status: active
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
- current ContextView / ContextProjector contracts and implementation when instrumentation work begins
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
- deterministic calculation of required-evidence coverage, useful-context yield and guardrail metrics;
- evidence-derived failure attribution where stage telemetry exists;
- explicit instrumentation gaps where historical/runtime evidence cannot support a metric;
- retrospective evaluation of existing heterogeneous evidence where scientifically valid;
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
- the diagnostic path distinguishes `Resolver Selection -> Satisfaction -> ContextProjector`; selected evidence is not automatically satisfying evidence.
- the primary evaluation boundary is the bounded `ContextView`; stage-local metrics remain diagnostic.
- required evidence may use frozen acceptable-evidence groups when multiple artifacts materially establish the same fact; this never becomes runtime retrieval metadata.
- macro scenario aggregation is primary for heterogeneous suites; micro aggregation is supplementary.
- fixed-budget treatments receive no free candidate/context budget.
- #184 remains the execution/orchestration authority; North-Star metric meaning belongs to evaluator artifacts, not the generic executor.

## Affected contracts / files

Initial slice:

- `docs/benchmarks/context-engineering-north-star.md`
- `docs/benchmarks/context-north-star-retrospective-006-family.md`
- `benchmarks/evaluation/context-evaluation.schema.json`
- `benchmarks/evaluation/core.py`
- `benchmarks/evaluation/__init__.py`
- `tests/test_context_evaluation.py`

Later slices may add:

- retrospective 006-family annotation/evidence adapters under benchmark scope;
- narrowly scoped instrumentation only where the evaluator proves a concrete evidence gap;
- benchmark manifests/drivers required to exercise the evaluator through #184.

Product runtime files are not affected by the initial slice.

## Risks and failure modes

- GT/evaluator metadata accidentally leaks into product runtime or retrieval behavior.
- a metric rewards high useful-context ratio while mandatory evidence is missing.
- exact historical file paths are treated as the only acceptable proof when equivalent evidence exists.
- duplicate/irrelevant classifications are accepted as arbitrary caller assertions without deterministic/evaluator evidence.
- Resolver selection is mistaken for ContextNeed satisfaction.
- failure attribution is guessed rather than derived from observed stage boundaries.
- missing historical telemetry is silently interpreted as success/failure instead of an instrumentation gap.
- macro aggregation hides a corpus-level correctness regression.
- a treatment wins because it received more candidate/context budget or exceeded the allowed operational envelope.
- generic #184 executor becomes coupled to retrieval-specific metric semantics.
- thresholds are chosen after holdout results are seen.

## Acceptance evidence

| AC | Behavior to prove | Test(s) / evidence | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Backend-neutral North-Star statement and metric semantics are documented | architecture review | `docs/benchmarks/context-engineering-north-star.md` | implemented; validation pending |
| AC-02 | Required evidence supports frozen acceptable alternatives without runtime leakage | evaluator unit tests + contract review | `benchmarks/evaluation/core.py`, schema, tests | implemented; validation pending |
| AC-03 | Required Evidence Coverage and Useful Context Yield are deterministic under declared measurement mode | unit tests | `tests/test_context_evaluation.py` | implemented; validation pending |
| AC-04 | False coverage, irrelevant context, duplicate context and unresolved needs remain explicit guardrails | unit tests | `tests/test_context_evaluation.py` | implemented; validation pending |
| AC-05 | Macro and micro aggregation are distinct and reproducible | unit tests | `tests/test_context_evaluation.py` | implemented; validation pending |
| AC-06 | Loss boundary is derived from observed acquisition/ranking/selection/satisfaction/ContextView evidence; missing telemetry becomes unknown/gap | unit tests | `tests/test_context_evaluation.py` | implemented; validation pending |
| AC-07 | Evaluator artifacts have deterministic versioned identity and schema validation | unit tests | `context-evaluation.schema.json`, `core.py` | implemented; validation pending |
| AC-08 | Existing 006/006A/006B/006C evidence is evaluated only where inputs are actually present | retrospective evidence report | `docs/benchmarks/context-north-star-retrospective-006-family.md` | complete |
| AC-09 | Missing historical/runtime inputs are recorded separately as instrumentation gaps | retrospective/evaluator evidence | retrospective report + evaluator `instrumentation_gaps` | complete for historical audit; runtime follow-up pending |
| AC-10 | At least one governed run exercises the contract through #184 without moving metric semantics into the executor | governed benchmark artifact | pending | pending |
| AC-11 | PROMOTE/NEUTRAL/REGRESSION/INCONCLUSIVE decision semantics are exercised with predeclared thresholds/guardrails where applicable | comparison/report | pending | pending |
| AC-12 | ADR/no-ADR decision is recorded after cross-treatment evidence | issue decision record | pending | pending |

## Retrospective finding from #123

The preserved #123 evidence exposed the exact reason this contract is needed:

```text
hybrid candidate opportunity: 14/15 GT
required ContextNeeds: 8
resolved required ContextNeeds: 0/8
final ContextViews produced: 0/4
```

This does not reclassify #123 and does not prove a retrieval regression. It demonstrates that candidate-pool recall is insufficient as a final context-quality metric and that Selection, Satisfaction and ContextView production must remain separately observable.

The descriptive retrospective therefore reports:

- final ContextView Required Evidence Coverage: `0/8 = 0.0` under the documented Need-level alternative mapping;
- Useful Context Yield: `N/A` because no bounded ContextView exists;
- Unresolved Need Rate: `8/8 = 1.0`;
- North-Star False Coverage Rate: `N/A` because zero Needs were reported covered;
- ContextView irrelevant/duplicate ratios: `N/A` because no ContextView exists.

See `docs/benchmarks/context-north-star-retrospective-006-family.md` for provenance, limitations and instrumentation-readiness classification.

## Negative assertions

- evaluator code performs no retrieval/provider/network/runtime calls;
- benchmark annotations never become query hints, boosts, filters, Resolver input or ContextProjector policy;
- no product runtime source under `src/agentsorch/**` changes in the initial evaluator-contract slice;
- no treatment receives additional candidate/context budget merely because it adds intent conditioning, graph expansion or reranking;
- no selected candidate is treated as satisfying evidence without the satisfaction boundary proving it;
- no unknown stage is guessed when evidence cannot isolate the boundary;
- no historical metric is fabricated when required artifacts are absent.

## Open questions

- Which minimal per-Need selection/satisfaction observations should be captured durably in future benchmark/runtime evidence without adding evaluator semantics to product state?
- Can existing ContextView records already provide stable item identity + token accounting, or is a narrow benchmark observation adapter sufficient?
- After exercising multiple treatments, does this philosophy warrant a dedicated ADR or remain an evaluation/harness contract?

## Implementation notes

Implement in slices:

1. contract + evaluator schema + deterministic metrics;
2. retrospective evidence audit/adapters for 006-family;
3. narrowly scoped instrumentation gaps, if any;
4. governed #184 execution and comparison proof;
5. ADR/no-ADR decision.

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

Additionally for this benchmark evaluator slice:

```bash
ruff check benchmarks/evaluation tests/test_context_evaluation.py
pytest -q tests/test_context_evaluation.py
```

## Completion record

- final status: pending
- merged PR: pending
- residual risks: current HEAD validation, future per-Need selection/satisfaction telemetry and governed #184 execution proof remain pending
