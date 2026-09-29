# Benchmark 006 — Arm B: Native Context Resolution V2

This directory contains the isolated Arm B harness for comparing the historical
Benchmark 006 bootstrap/compatibility path (Arm A) with the native Issue #3
Context Resolution V2 lifecycle path.

Arm A remains untouched under `benchmarks/006/`. This harness deliberately
does not replace its `run.sh`, `prepare.py`, `validate.py`, frozen Demand,
ground truth, baselines, or tracked benchmark config.

## What Arm B exercises

The execution boundary is intentionally narrower than a full product lifecycle:

```text
frozen Demand
  -> exactly two boundary-fixture ContextNeed v3 records
  -> DemandRepository / context.need.recorded
  -> ConfiguredLifecycleRuntime.advance()
  -> lifecycle-created QueryPlanningInput per Need
  -> passive ContextResolver boundary observation
  -> default DeterministicQueryPlanningStrategy
  -> durable ContextQueryPlan
  -> configured ContextResolver providers
  -> candidate x Need RequirementSatisfaction
  -> bounded deterministic P6 follow-up when a required Need remains unmet
  -> ContextProjector
  -> post-projection satisfaction
  -> LifecycleContextView
  -> binding unavailable
  -> STOP before execution allocation/envelope/executor
```

The fixture is a boundary input for Issue #3. It does **not** implement the
future richer lifecycle/context derivation owned by #43.

## Exactly two ContextNeeds

`context-needs.json` contains exactly two v3 Needs:

- implementation: `kind=code`, required, capability `implementation`,
  minimum 1, target 2, priority 100, minimum alignment 0.45;
- tests: `kind=tests`, required, minimum 1, target 1, priority 90, minimum
  alignment 0.45.

Their semantic text is supported by the frozen `benchmarks/006/demand.txt`
only. Runtime ownership coordinates are materialized when the Needs are
recorded.

The fixture contains no ground-truth path, repository-observed alias, fake path
reference, or requested-identifier field. The Demand-named capability appears
only as Demand-supported semantic content and receives no benchmark-specific
promotion.

## requested_identifiers remains empty

The current public native lifecycle integration constructs
`QueryPlanningInput` from Need semantics, governed reusable context, and
`scope.path_refs`; it does not currently populate `requested_identifiers`.
Arm B preserves that behavior. It does not promote the Demand-named capability
into an exact/protected requested identifier.

The raw initial `QueryPlanningInput` is not production-persisted today.
A strictly passive `ObservedContextResolver` records the inputs received at
`ContextResolver.resolve_input(...)` after they have been created by
`ConfiguredLifecycleRuntime`.

The observation is explicitly marked:

```text
source = passive benchmark observation
production_persisted = false
boundary = ContextResolver.resolve_input
producer = ConfiguredLifecycleRuntime
```

The observer delegates to the real resolver without changing the input,
provider composition, retrieval, ranking, satisfaction, follow-up, or returned
report.

Follow-up inputs are likewise observed by a passive subclass of the real
`GovernedQueryPlanningCoordinator`. It delegates directly to `super()`; the
production coordinator still owns deterministic planning and persistence.

## Query budgets

The historical `max_query_terms=20` belongs to the bootstrap/legacy query
planner. It is not transplanted into the native planner.

Arm B preserves native defaults:

- initial `DeterministicQueryPlanningConfig.max_query_signals = 16` globally
  for the batch;
- with exactly two Needs, current `plan_many()` allocation permits at most
  8 signals to each Need without the harness forcing that split;
- P6 `max_planning_signals = 16`;
- governed follow-up coordinator `max_query_signals = 16`;
- inference is not configured and must not be attempted.

## Providers are preserved from Arm A

The temporary config preserves the same configured provider set as Arm A:

- `solr-knowledge`;
- `repository-knowledge`;
- `github-issues`.

The harness does not turn Arm B into Solr-only and does not force a provider to
run or skip. Provider eligibility, calls, skips, candidate counts, and Solr
contribution are recorded from runtime output.

If `repository-knowledge` is skipped because the Solr snapshot is ready, that
is preserved as product behavior rather than hardcoded by the harness.

## Candidate budgets are request-global

Native `_ResolutionBudget` is shared by every Need and retrieval phase.

`max_candidates_per_provider=80` is a cumulative admission limit for that
provider across the complete request. It is **not** 80 candidates per call.

`max_candidates=100` is the request-global candidate admission limit.

The harness does not reserve, rebalance, or reset candidate quota between the
implementation Need, tests Need, or follow-up passes. A higher-priority Need
exhausting a provider budget before a later Need runs is therefore a legitimate
observable runtime result, not something the harness compensates for.

Per-call artifacts retain the best directly observable evidence for provider,
Need, pass/mode, returned/admitted counts, cumulative counts, remaining budget,
and skip reason. Fields not exposed without production changes are not
fabricated.

## Invalid first real Arm B measurement

Run `benchmark006-native-da26e8275779` is retained as diagnostic evidence, but
must not be compared with Arm A:

- native runtime execution: **valid** — unresolved required context stopped
  before View/envelope/executor and the runtime remained fail-closed;
- controlled Arm A/B measurement: **invalid**;
- reason: **provider-policy bypass / budget starvation**.

The frozen configured provider policy was `solr-knowledge`,
`repository-knowledge`, and `github-issues`. The native lifecycle instead
caused the resolver to consider every loaded definition, adding
`local-semantic-code` and `local`. Those two unauthorized providers were
actually called and admitted 80 + 20 candidates, exhausting the request-global
100-candidate budget before `repository-knowledge` or `solr-knowledge` could
run. The validator now reports configured provider policy, provider ids
considered, and actual provider calls separately, and rejects any provider
outside the frozen authorized set. There are currently no documented runtime
exceptions for non-policy providers.

This run is evidence of the defect only. It is not a controlled benchmark
result and does not authorize provider, budget, ordering, planner, Need,
satisfaction, or alias tuning.

## Projection v3 without mutating Arm A

`benchmarks/006/config/config.yaml` remains byte-identical.

The default native runner copies it to an isolated temporary config directory
and changes only:

```text
projection_version: "2" -> "3"
```

That legacy/default path remains unchanged. The #112 retrieval experiment adds
three explicit wrapper arms over the same isolated temporary config:
`run-solr-lexical.sh`, `run-solr-dense.sh`, and
`run-solr-hybrid.sh`. Those wrappers add only the backend-neutral
`settings.retrieval` block after the Projection v3 mutation. They do not
change Solr backend settings, provider order/policy, ContextNeed, QueryPlanning,
Resolver/P6, satisfaction thresholds, corpus revision, ground truth, or
candidate budgets.

Dense and hybrid rebuilds use that same neutral retrieval policy to select the
embedding provider/model for indexing, so query-time identity can be checked
against the active snapshot. The rebuild artifact must always prove the frozen
corpus revision/checksum, Projection version 3, frozen Projection fingerprint,
and ready status. Dense/hybrid arms additionally prove embedding
provider/model/dimensions and serializer mode/version/fingerprint. Explicit
lexical arms fail if vector identity leaks into the snapshot. Any drift aborts.

The historical config also enables Argos translation for the legacy planner.
That configuration is **not** passed into the native
`DeterministicQueryPlanningStrategy`; native deterministic translation remains
disabled.

## P6 is deterministic and inference-free

Arm B explicitly enables `ContextFollowUpPolicy(enabled=True)` while
preserving the native defaults:

- max observed signals per pass: 4;
- max planning signals: 16;
- max inference attempts: 1.

The planner is the real `GovernedQueryPlanningCoordinator` with
`inference=None` and default `max_query_signals=16`. Strategy selection is
deterministic. Any inference attempt invalidates the experiment.

Repository observations are produced only by the existing P6 rules over
candidate evidence. The harness does not synthesize repository vocabulary.

## Ground truth is evaluation-only

Execution modules (`run.py`, `harness.py`, observer code, and their
execution-path helpers) do not read `ground-truth.json` and do not import
`validate.py`.

The terminal flow is:

```text
execution inputs
  Demand + temp config + ContextNeed fixture + corpus
      -> execution.json
      -> validate.py + ground-truth.json
      -> validation.json
```

Ground truth therefore cannot influence query generation, retrieval, ranking,
candidate admission, grounding, satisfaction, follow-up, provider selection,
budget allocation, or projection.

## Context-only stop

The minimal catalog includes a legitimate execution policy and binding, but the
runner marks that binding unavailable.

If all required Needs survive projection, the runtime records
`LifecycleContextView`, then blocks on binding selection before allocation,
`ExecutionContextEnvelope`, result audit, or executor invocation.

`TripwireExecutor` makes accidental invocation a hard failure.

If a required Need remains unresolved after bounded P6, the real lifecycle may
block before projection/View. That is also a valid Arm B product result; the
harness never fabricates a ContextView.

## Retrieval terminology

Arm A keeps its historical `Recall@80 = 1/3` definition because that metric
came from its historical shared ranked candidate window.

Arm B may use multiple Need-scoped/provider/pass calls while all calls share
request-global candidate budgets. The native validator therefore reports:

- **Initial GT recovery under frozen native retrieval budgets**;
- **Final GT recovery after bounded follow-up**.

It does not call a multi-call union `Recall@80` unless the runtime itself
produces one globally ordered, deduplicated, explicitly 80-capped list.

A wrong candidate being retrieved is not automatically false coverage. False
coverage means incorrect evidence was actually used to declare a required Need
satisfied. Rejected evidence may still legitimately provide a grounded
`observed_repository` signal.

## Qdrant document-representation ablation

The controlled four-mode Qdrant vector-only experiment is documented in
[`docs/benchmarks/benchmark-006-qdrant-vector-ablation.md`](../../../docs/benchmarks/benchmark-006-qdrant-vector-ablation.md).
Its dedicated runner changes only the Projection v3 document text sent to the
embedding provider and writes retrieval metrics separately from this harness's
frozen validator.

## Future real execution

Only after independent harness audit, the historical/default native path
remains:

```bash
bash benchmarks/006/native/run.sh \
  /path/to/NeuroTrack_MS \
  /path/to/agentsorch-next/.venv/bin/python \
  80
```

The controlled Solr retrieval comparison uses separate commands:

```bash
bash benchmarks/006/native/run-solr-lexical.sh /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-solr-dense.sh   /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-solr-hybrid.sh  /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
```


The controlled OpenSearch #114 comparison uses the same frozen lifecycle
controls with an explicit backend substitution and the same neutral retrieval
policy:

```bash
bash benchmarks/006/native/run-opensearch-lexical.sh /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-opensearch-dense.sh   /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-opensearch-hybrid.sh  /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
```

The OpenSearch dense/hybrid wrappers use the same `EmbeddingProvider`,
`embeddinggemma`, Projection v3 serializer identity and frozen candidate
budgets as the Solr comparison. The first controlled lexical/dense/hybrid
measurement was executed on 2026-09-08 and is recorded in
[`docs/benchmarks/benchmark-006-opensearch-dense-hybrid-2026-09-08.md`](../../../docs/benchmarks/benchmark-006-opensearch-dense-hybrid-2026-09-08.md).

The final `80` remains the frozen request-global cumulative per-provider
admission limit. Other values fail explicitly. Each explicit retrieval arm
writes `retrieval-arm.json` beside the execution/index artifacts so the
backend mode, fusion strategy, and embedding identity used by the measurement
remain auditable.

## Measured Solr retrieval comparison — 2026-09-08

The first controlled #112 Solr lexical/dense/hybrid measurement has now been
executed against the frozen NeuroTrack corpus. The evidence is recorded in
[`docs/benchmarks/benchmark-006-solr-dense-hybrid-2026-09-08.md`](../../../docs/benchmarks/benchmark-006-solr-dense-hybrid-2026-09-08.md).

Summary:

- lexical: 1/3 initial -> 3/3 final, FC0;
- dense-only: 3/3 initial -> 3/3 final, FC0;
- hybrid/RRF: 3/3 initial -> 3/3 final, FC0.

Dense improved initial GT acquisition. Hybrid preserved 3/3 but did not add
recall over dense-only in this corpus. The measured record also preserves the
separate unresolved-context finding at the RequirementSatisfaction/grounding
boundary; no benchmark-driven tuning is authorized by that observation.

## Measured OpenSearch retrieval comparison — 2026-09-08

The controlled #114 OpenSearch lexical/dense/hybrid measurement completed
against the same frozen NeuroTrack corpus and Projection v3 contract used by
#112.

Summary:

- lexical: 1/3 initial -> 3/3 final, FC0;
- dense-only: 3/3 initial -> 3/3 final, FC0;
- hybrid/RRF: 3/3 initial -> 3/3 final, FC0;
- dense initial GT ranks: 7 / 5 / 2;
- hybrid initial GT ranks: 14 / 12 / 1.

The dense and hybrid initial ranks exactly reproduce the Solr #112 measurement.
This is evidence that the backend-neutral retrieval policy and RRF semantics are
portable across the two backends for this frozen experiment. It is not evidence
that either backend or retrieval mode is universally superior.


## FetchCore serving equivalence

The native runner can select the retrieval implementation without changing the
frozen Benchmark 006 controls:

```bash
BENCHMARK_IMPLEMENTATION=internal \
BENCHMARK_SOLR_RETRIEVAL_MODE=hybrid \
bash benchmarks/006/native/run.sh /path/to/NeuroTrack_MS .venv/bin/python 80

BENCHMARK_IMPLEMENTATION=fetchcore \
BENCHMARK_SOLR_RETRIEVAL_MODE=hybrid \
bash benchmarks/006/native/run.sh /path/to/NeuroTrack_MS .venv/bin/python 80
```

`BENCHMARK_IMPLEMENTATION` defaults to `internal` and accepts only
`internal|fetchcore`.

The FetchCore arm requires the `fetchcore` package to be importable by the
selected benchmark Python. The first equivalence slice deliberately reuses the
same AgentsOrch-created Solr index in both arms so the controlled variable is
serving/retrieval implementation, not indexing.

The emitted `retrieval-arm.json` records both `implementation` and the
effective backend id.
