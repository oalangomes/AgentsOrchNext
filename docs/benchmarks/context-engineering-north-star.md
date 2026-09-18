# Context Engineering North Star and Bounded Evaluation Contract

Status: validated contract for issue #204. The durable architectural principle is formalized by ADR 0034. This document defines evaluation semantics; it does not change product runtime behavior.

## North Star

AgentsOrch evaluates context engineering primarily at the bounded `ContextView` boundary while retaining stage-local metrics for diagnosis.

> Maximize trustworthy required-evidence coverage and useful-context yield within fixed context and acquisition budgets, while minimizing false coverage, irrelevant context and redundant context, subject to a declared operational envelope.

The objective is not to produce a perfect retriever or maximize an isolated rank metric. The objective is the smallest governed composition that produces the best trustworthy `ContextView` for the evaluated `ContextNeed` under controlled budgets.

This is a multi-dimensional evaluation contract, not a single opaque score.

## Evaluation path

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

The stages remain distinct:

```text
acquisition != fusion != reranking != selection != satisfaction != projection
```

Selection means evidence was retained/selected by the governed resolution path. Satisfaction means that selected or otherwise governed evidence actually met the `ContextNeed` satisfaction contract. Evidence may be useful enough to navigate or select without being sufficient to satisfy a Need.

`Projection v3` is a repository retrieval representation. `ContextProjector` is the downstream bounded composition step. They are not interchangeable concepts.

## Evaluation unit

The smallest reporting unit is one evaluated `ContextNeed` in one frozen scenario.

A scenario MUST identify the corpus/repository revision, benchmark/evaluator annotations, runtime configuration identities, acquisition budget and `ContextView` budget required to reproduce the result.

Results MAY be aggregated to corpus and benchmark-suite views, but the per-scenario evidence remains authoritative for regression diagnosis.

## Evaluator-only evidence model

Ground Truth and evaluator annotations MUST NOT influence query planning, acquisition, ranking, Resolver behavior, satisfaction, projection, `ContextView` composition or executor behavior.

A required fact SHOULD be modeled as a required-evidence group rather than an exact file path whenever multiple independently acceptable artifacts can establish the same fact.

Conceptually:

```yaml
required_evidence_groups:
  - id: medication-service-behavior
    any_of:
      - evidence-id-a
      - evidence-id-b
```

The evaluator considers the group covered when at least one declared acceptable alternative is present in the evaluated `ContextView`.

Rules:

- `required evidence != required exact document/path` unless the scenario specifically requires that artifact;
- alternatives MUST be frozen before the evaluated run;
- alternatives MUST represent materially equivalent evidence for the tested need;
- benchmark-specific aliases or annotations remain evaluator-only;
- adding an alternative after observing treatment output invalidates independent promotion evidence unless the scenario is explicitly classified as development/tuning data.

Supporting evidence MAY be annotated separately when it contributes useful context without being mandatory for required-evidence coverage.

## Primary metrics

### Required Evidence Coverage

Measures whether the bounded `ContextView` contains evidence sufficient to cover the evaluator-defined required groups.

```text
RequiredEvidenceCoverage
  = covered_required_groups / total_required_groups
```

Coverage is group-based so that acceptable evidence alternatives do not double-count the same required fact.

This metric takes precedence over an apparently high useful-context ratio when mandatory evidence is absent.

### Useful Context Yield @ Budget

Measures how much of the final bounded context budget is occupied by evaluator-annotated useful evidence.

```text
UsefulContextYield@B
  = useful_context_tokens / total_context_tokens_at_budget_B
```

Useful evidence includes covered required evidence plus explicitly annotated supporting evidence. Duplicate copies of equivalent evidence do not become additionally useful merely because they repeat the same fact.

The report MUST state the concrete budget, for example `@2K`, `@4K` or `@8K`.

If exact token accounting is unavailable in historical artifacts, an item-weighted approximation MAY be reported only when clearly labeled as an approximation. It MUST NOT be mixed with token-weighted results as if directly comparable.

When no bounded `ContextView` exists, Useful Context Yield is not applicable/undefined because there is no final-context denominator. It MUST NOT be silently reported as zero.

## Guardrail metrics

### False Coverage

A false-coverage event occurs when the governed pipeline reports or behaves as if a `ContextNeed` is covered/satisfied while evaluator-defined required evidence is insufficient.

```text
FalseCoverageRate
  = falsely_covered_needs / needs_reported_as_covered
```

A zero-denominator case MUST be reported as not applicable, not silently converted to zero.

False coverage is a stronger correctness failure than an explicit unresolved result because the system has claimed evidence sufficiency it did not have.

### Irrelevant Context Ratio

```text
IrrelevantContextRatio
  = evaluator_irrelevant_context_tokens / total_context_tokens
```

Unclassified evidence MUST remain separately observable. It MUST NOT automatically be counted as irrelevant merely because the evaluator did not label it useful.

### Duplicate Context Ratio

```text
DuplicateContextRatio
  = redundant_equivalent_context_tokens / total_context_tokens
```

Duplicate/equivalent evidence is determined through canonical identity, benchmark-safe equivalence annotations or deterministic compaction evidence. The first useful occurrence is not counted as duplicate solely because equivalent alternatives exist elsewhere.

### Unresolved Need Rate

```text
UnresolvedNeedRate
  = explicitly_unresolved_needs / total_evaluated_needs
```

Unresolved status and reason remain observable and are not automatically considered worse than false coverage.

## Stage-local diagnostic metrics

The following remain important diagnostic evidence but are not the North Star in isolation:

- candidate-pool Recall@K;
- MRR and rank deltas;
- lexical/dense channel contribution;
- fusion promotion/demotion;
- reranker promotion/demotion;
- graph-only recovery and relationship contribution;
- Resolver selection/rejection reason;
- satisfaction outcome/reason;
- projection/truncation loss;
- candidate and context token counts;
- latency and cost.

Failure attribution MUST be derived from observed stage evidence where possible rather than accepted as a caller-provided diagnosis. It SHOULD follow the narrowest evidenced boundary:

```text
required evidence absent from candidate pool
  -> acquisition/query/index/representation

required evidence acquired but absent from usable ranked set
  -> intent/ranking/fusion

required evidence ranked but not selected
  -> Resolver selection/authority/currentness/trust

required evidence selected but not satisfying
  -> satisfaction contract

required evidence satisfying but omitted from ContextView
  -> ContextProjector/composition/budget

ContextView sufficient but task execution fails
  -> executor/model/instructions/TaskContract
```

A downstream observed fact takes precedence over incomplete upstream telemetry for attribution. For example, explicitly recorded satisfying evidence that is absent from the `ContextView` is a ContextProjector/composition loss even if the acquisition trace is incomplete.

If evidence is insufficient to isolate the stage, report `unknown` plus an instrumentation gap. Do not guess a stage merely to complete a taxonomy.

## Budget and operational controls

A treatment MUST NOT win by receiving free context or an undeclared resource increase.

Controlled comparisons declare and freeze, as applicable:

- corpus/repository revision and checksum;
- evaluator annotations/GT version;
- `ContextNeed` semantics;
- acquisition/candidate budget;
- final `ContextView` budget;
- Projection identity/fingerprint;
- embedding/fusion/reranking identities not under treatment;
- Resolver/authority/currentness/satisfaction semantics;
- treatment-specific capability/configuration identity.

Operational results MUST report at least total resolution/evaluation latency when available. Experiments that make a promotion decision SHOULD also predeclare an acceptable latency/cost envelope appropriate to the treatment.

Quality gains outside a predeclared operational envelope cannot be classified as an unconditional promotion.

## Aggregation semantics

Per-scenario results are the diagnostic source of truth.

Benchmark summaries MUST report macro aggregation across scenarios so that a corpus or scenario with many evidence items does not dominate the result.

Micro aggregation MAY be reported as a supplementary view when useful, but it MUST be labeled separately.

For heterogeneous suites, report at minimum:

```text
scenario -> corpus -> suite
```

and preserve per-corpus results. A suite-level average MUST NOT hide a correctness regression in a corpus; regressions remain visible as guardrail failures.

Do not combine token-weighted and item-weighted approximations into one aggregate.

## Decision classification

Experiments using this contract classify conclusions as one of:

```text
PROMISING
NEUTRAL
REGRESSION
INCONCLUSIVE
```

The experiment MUST declare decision thresholds/equivalence bands before holdout evaluation when numeric thresholds are needed.

### PROMISING

Use only when the treatment satisfies all predeclared comparability controls and operational guardrails, does not violate required-evidence/false-coverage guardrails, and meets the predeclared improvement criterion on the target primary metric(s).

### NEUTRAL

Use when evidence is comparable and differences remain inside the predeclared equivalence band without guardrail regression.

### REGRESSION

Use when a correctness/guardrail criterion is violated or the treatment crosses a predeclared negative threshold.

### INCONCLUSIVE

Use when comparability, instrumentation, sample coverage or execution evidence is insufficient to support the other classifications.

Do not choose thresholds after observing holdout outcomes and then present the same outcomes as independent promotion evidence.

### Decision-semantics exercise

The contract was exercised against explicit controlled cases so the classification
vocabulary is reusable without inventing a universal score:

| Controlled condition | Classification |
|---|---|
| comparable treatment; predeclared improvement criterion met; correctness and operational guardrails pass | `PROMISING` |
| comparable treatment; deltas remain inside the predeclared equivalence band; no guardrail regression | `NEUTRAL` |
| a predeclared correctness/guardrail or negative threshold is violated | `REGRESSION` |
| peer evidence, comparability, instrumentation or sample coverage is insufficient | `INCONCLUSIVE` |

Governed #184 run #35 is a real exercise of the last case at the comparison
layer: the emitted `ContextEvaluationEvidence` is valid, but its comparability
status is `insufficient_evidence` because no comparison peer was supplied. The
run therefore supports diagnostics and contract validation, not treatment
promotion.

## Comparability

A context-quality comparison is comparable only when frozen controls required by the experiment match.

Recommended explicit outcomes:

```text
comparable
not_comparable
insufficient_evidence
```

A non-comparable result may still be useful diagnostically but MUST NOT support treatment promotion.

## Artifact boundary and #184

Issue #184 provides the governed generic benchmark executor and should remain responsible for execution identity, allowlisting, runner governance and durable benchmark envelopes.

North-Star semantics SHOULD live in evaluator artifacts emitted inside the benchmark payload rather than becoming backend/retrieval semantics in the generic executor.

Conceptually:

```text
versioned benchmark manifest
  -> #184 governed executor
  -> allowlisted benchmark driver
  -> runtime artifacts
  -> evaluator-only context annotations
  -> context-evaluation artifact
  -> decision/report
```

The generic executor may surface pointers or a compact validated summary, but it SHOULD NOT become the owner of retrieval-specific metric meaning.

## Historical evidence

Existing 006/006A/006B/006C artifacts should be evaluated retrospectively where their captured evidence supports the metric.

Rules:

- do not rerun or modify a frozen treatment merely to make historical evidence look complete;
- report metrics only when required inputs are present;
- clearly mark approximations;
- classify unavailable metrics as instrumentation gaps;
- instrumentation gaps are separate from retrieval-quality failures;
- do not reinterpret historical candidate-pool recall as final `ContextView` coverage;
- preserve the historical selection/satisfaction semantics that actually existed in the captured runtime.

## Relationship to current fronts

This contract is intended to provide a stable evaluation target for independent treatments including:

- intent-conditioned retrieval (#183 and follow-ups);
- representation/readiness audits (#187);
- bounded graph expansion (#14 and related slices);
- future retrieval/fusion/reranking experiments;
- future Resolver, satisfaction and ContextProjector experiments.

Independent variables should first be evaluated independently. A later composition may combine proven capabilities, but should not erase evidence about which capability produced the gain.

## Non-goals

This contract does not:

- select a retrieval backend;
- change the global retrieval default;
- tune RRF/BM25/ANN/embeddings;
- introduce a new repository Projection version;
- change `ContextNeed` semantics;
- redefine Resolver satisfaction;
- use GT at runtime;
- make Graph or reranking mandatory;
- reduce context quality to executor success;
- define one universal scalar score for all future experiments.

## ADR decision

The ADR gate is satisfied.

The contract was exercised against the #123 heterogeneous retrospective, the #221
governed multi-backend evidence, and governed #184 run #35 on repository SHA
`6ea3e7d7dba3b284d76cf1291cd9c42ce0644222`. Run #35 emitted
`context-evaluation.json` inside the governed evidence payload with no
instrumentation gaps and preserved stage-specific attribution.

The durable architectural principle is therefore recorded in **ADR 0034:
Bounded ContextView as the context-engineering evaluation North Star**.

This document remains the operational metric/evaluator contract. ADR 0034 owns
the durable architectural decision; neither document promotes a retrieval
backend or treatment to the global default.