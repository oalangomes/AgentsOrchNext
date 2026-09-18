# ADR 0034: Bounded ContextView as the context-engineering evaluation North Star

## Status

Accepted.

Tracking issue: #204.

Implementation and validation PR: #243.

## Context

AgentsOrch context engineering spans multiple independent stages:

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

Earlier retrieval work demonstrated that strong candidate-pool metrics do not by
themselves establish that the bounded context delivered to an executor is useful,
complete or trustworthy.

The #123 retrospective is the clearest example. Hybrid acquisition exposed 14 of
15 expected benchmark items, while all eight required ContextNeeds remained
unresolved and no final ContextView was produced. A later governed portability
campaign (#221) showed the same separation across Solr, OpenSearch and Qdrant:
candidate recovery could be complete while Selection, Satisfaction and final
ContextView outcomes still differed or remained unresolved.

Issue #204 therefore defined and exercised a backend-neutral evaluation contract
that measures final bounded context quality while retaining local metrics for
diagnosis.

The contract was then exercised through the generic governed benchmark executor
from #184. Governed run #35 on repository SHA
`6ea3e7d7dba3b284d76cf1291cd9c42ce0644222` executed Benchmark 006 with:

- corpus revision `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- driver `006-family-solr`;
- hybrid retrieval;
- candidate budget 80;
- Solr plus `embeddinggemma`;
- evaluator annotations frozen outside runtime.

The run produced a valid `ContextEvaluationEvidence` artifact inside the
`GovernedBenchmarkEvidence` payload with no instrumentation gaps. It reported:

```text
RequiredEvidenceCoverage = 0.0
UnresolvedNeedRate       = 1.0
UsefulContextYield       = N/A
FalseCoverageRate        = N/A
```

and attributed the two required Needs to different downstream boundaries:

```text
implementation -> satisfaction
tests          -> resolver_selection
```

The result is intentionally not a retrieval-regression conclusion. It proves the
architectural need to keep acquisition opportunity, selection, satisfaction and
final ContextView quality separate.

## Decision

AgentsOrch adopts the bounded `ContextView` as the primary architectural
evaluation boundary for context engineering.

The North Star is:

> Maximize trustworthy required-evidence coverage and useful-context yield within
> fixed context and acquisition budgets, while minimizing false coverage,
> irrelevant context and redundant context, subject to a declared operational
> envelope.

This is a multi-dimensional contract. AgentsOrch does not define a single opaque
context-quality score.

### Primary and guardrail semantics

The primary final-context metrics are:

- Required Evidence Coverage;
- Useful Context Yield at the declared context budget.

Guardrails include:

- False Coverage;
- Irrelevant Context Ratio;
- Duplicate Context Ratio;
- Unresolved Need Rate.

Stage-local metrics remain required diagnostic evidence where relevant, including
Recall@K, MRR, rank deltas, channel contribution, fusion/reranking effects,
selection/rejection reasons, satisfaction evidence, projection loss, latency and
cost.

A strong local retrieval metric is not equivalent to a strong ContextView.

### Diagnostic boundaries

The following separation is normative:

```text
acquisition != fusion != reranking != selection != satisfaction != projection
```

Failure attribution should use the narrowest boundary supported by persisted
evidence:

```text
required evidence absent from candidate pool
  -> acquisition/query/index/representation

required evidence acquired but absent from usable ranked set
  -> ranking/fusion/intent

required evidence ranked but not selected
  -> Resolver selection

required evidence selected but not satisfying
  -> satisfaction

required evidence satisfying but absent from ContextView
  -> ContextProjector/composition/budget

ContextView sufficient but execution fails
  -> executor/model/instructions/TaskContract
```

When evidence cannot isolate a boundary, evaluation reports `unknown` plus an
instrumentation gap. It does not guess.

### Global versus per-Need observations

Acquisition and Ranking/Fusion may be observed at the governed global candidate
pool boundary because the Resolver can reuse candidates across ContextNeeds.

Resolver Selection and RequirementSatisfaction remain per-Need observations.

A Need-specific provider ranking is therefore not assumed to be a complete
superset of all evidence that may legitimately be selected for that Need.

### Ground Truth boundary

Ground Truth, acceptable-evidence alternatives and evaluator annotations are
strictly evaluator-only.

They must not influence:

- query planning;
- acquisition;
- ranking or fusion;
- Resolver selection;
- RequirementSatisfaction;
- ContextProjector behavior;
- ContextView composition;
- executor behavior.

Required evidence may be represented by frozen equivalence/acceptable-evidence
groups when multiple artifacts materially establish the same required fact.

### Fixed-budget comparability

A treatment does not become better by receiving undeclared additional resources.

Controlled comparisons freeze the relevant corpus/revision, ContextNeed
semantics, acquisition budget, ContextView budget, evaluator annotations,
representation identities and non-treatment runtime semantics.

Treatment-specific latency/cost envelopes must be declared when needed for a
promotion decision.

### Decision vocabulary

Context-engineering experiments use the common experimental decision vocabulary:

```text
PROMISING
NEUTRAL
REGRESSION
INCONCLUSIVE
```

`PROMISING` means the treatment satisfies predeclared comparability,
correctness and operational guardrails and meets its predeclared improvement
criterion. It does not automatically change a product default.

`NEUTRAL` means comparable evidence remains within the predeclared equivalence
band without guardrail regression.

`REGRESSION` means a predeclared negative threshold or correctness/guardrail
condition is violated.

`INCONCLUSIVE` means evidence, comparability, instrumentation or sample coverage
is insufficient for the other classifications.

Thresholds and equivalence bands are experiment-specific and must not be selected
after observing holdout outcomes.

## Execution and artifact authority

Issue #184 remains the governed benchmark execution/orchestration authority.

The architectural boundary is:

```text
versioned benchmark manifest
  -> governed benchmark executor
  -> allowlisted driver
  -> runtime artifacts
  -> evaluator-only annotations
  -> ContextEvaluationEvidence
  -> comparison / decision record
```

The generic executor owns authorization, exact execution identity, runner
governance and evidence envelopes. It does not own backend-specific retrieval
semantics or metric meaning.

Evaluator output is evidence, not an automatic product decision.

## Backend neutrality

This ADR does not select Solr, OpenSearch, Qdrant, Neo4j, an embedding model or
any other retrieval backend.

Lexical, dense, hybrid, intent-conditioned, graph-expanded, reranked and future
treatments are evaluated against the same final-context semantics when their
experimental controls make them comparable.

Backend-specific implementation details remain behind providers/adapters.

## Consequences

Positive consequences:

- retrieval capability and final-context quality are no longer conflated;
- downstream loss can be attributed without weakening backend neutrality;
- high candidate recall cannot hide unresolved ContextNeeds;
- ContextProjector and Resolver experiments share the same bounded outcome
  contract as retrieval experiments;
- heterogeneous backends can be compared without redefining success;
- Ground Truth remains outside runtime behavior;
- benchmark evidence remains auditable and reproducible.

Costs and constraints:

- a single retrieval metric can no longer serve as the whole evaluation story;
- historical artifacts may yield only partial metrics or approximations;
- experiments need explicit candidate/context budgets and comparability controls;
- some outcomes remain `INCONCLUSIVE` until sufficient stage evidence exists;
- exact Useful Context Yield may require token-level projection evidence.

## Alternatives considered

### Use candidate-pool Recall@K as the North Star

Rejected. #123 and #221 show that acquisition opportunity can remain high while
required Needs are unresolved and no ContextView is produced.

### Use executor success as the North Star

Rejected. It collapses retrieval, context composition, instructions, model and
TaskContract behavior into one outcome and prevents bounded causal diagnosis.

### Define one composite context-quality score

Rejected. A scalar can hide mandatory-evidence loss or false coverage behind a
favorable aggregate.

### Make one retrieval backend or hybrid configuration normative

Rejected. The architectural decision concerns evaluation semantics, not a
provider, model or retrieval default.

## Non-goals

This ADR does not:

- promote hybrid retrieval to the global default;
- tune RRF, BM25, ANN or embeddings;
- mandate Graph traversal or reranking;
- change ContextNeed, Resolver or ContextProjector runtime semantics;
- introduce Ground Truth into runtime;
- define universal numeric promotion thresholds;
- make benchmark conclusions canonical product state automatically.

## Evidence

The decision is supported by:

- the #123 heterogeneous retrospective;
- the #221 governed multi-backend portability campaign;
- the evaluator/schema/tests introduced by #204;
- governed #184 run #35 on SHA
  `6ea3e7d7dba3b284d76cf1291cd9c42ce0644222`, which produced
  `context-evaluation.json` inside the governed evidence payload with no
  instrumentation gaps.

Future evidence may refine metric implementations and operational thresholds
without changing this architectural separation. A change that redefines the
primary evaluation boundary or allows local retrieval metrics to stand in for
final bounded context quality requires an explicit ADR update or superseding ADR.
