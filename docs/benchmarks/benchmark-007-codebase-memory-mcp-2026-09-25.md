# Benchmark 007 — Codebase Memory MCP external code-intelligence evaluation

Status: **FINAL — study closed on 2026-09-25**

Issue family: #305, #307, #309, #311, #313, #317, #319

## Decision

Benchmark 007 does **not** support promoting Codebase Memory MCP as the primary
AgentsOrch repository retrieval backend or as a replacement for Projection v3
plus the existing Solr/OpenSearch/Qdrant retrieval paths.

Codebase Memory remains interesting as an **optional external code-intelligence
tool** for targeted graph/navigation/architecture/change workflows. That is a
separate product hypothesis and must be evaluated by a separate benchmark
family rather than by changing this frozen study.

The strongest Codebase Memory treatment in this study was semantic multi-query
RRF. It recovered two of the three frozen Ground Truth files with false coverage
zero. No Codebase Memory arm recovered the frozen test Ground Truth file.

No production `src/agentsorch/**` integration is authorized by this result.

## Research question

Can `DeusData/codebase-memory-mcp` satisfy the repository-context acquisition
need demonstrated by Benchmark 006 while AgentsOrch keeps its existing governed
ContextNeed / QueryPlan / Resolver / lifecycle path?

This is a **system-level code-intelligence comparison**, not a pure
retrieval-engine ablation. Codebase Memory owns its Tree-sitter/Hybrid-LSP graph
representation and indexing pipeline; Benchmark 006 Solr/OpenSearch/Qdrant arms
use AgentsOrch Projection v3.

## Frozen controls

- corpus: `oalangomes/NeuroTrack_MS`
- revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`
- candidate budget: K=80 after repository-file normalization
- same Benchmark 006 Demand and ContextNeed v3 fixture
- same deterministic QueryPlan / Resolver / bounded follow-up path
- same request/provider budgets
- Ground Truth unavailable to runtime
- production `src/agentsorch/**` untouched
- measured Codebase Memory version: `0.11.0`
- false coverage evaluated by the existing Benchmark 006 validation boundary

Frozen Ground Truth:

1. `src/modules/medicationUsage/services/medicationUsageHistoryService.js`
2. `src/modules/medicationUsage/controllers/medicationUsageController.js`
3. `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`

## Final results

| Arm | Initial GT | Final GT | FC | Recovered GT | First observed GT rank(s) | Runtime MCP calls |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| semantic S0 | 1/3 | 1/3 | 0 | service | service 21 | 4 |
| BM25 | 1/3 | 1/3 | 0 | service | service 25 | 4 |
| trace_path | 1/3 | 1/3 | 0 | service | service 25 | 24 |
| query_graph | 1/3 | 1/3 | 0 | service | service 30 | 36 |
| search_code | 0/3 | 0/3 | 0 | none | — | 4 |
| native enrichment | 1/3 | 1/3 | 0 | service | service 25 | 108 |
| semantic atomic tokens | 0/3 | 0/3 | 0 | none | — | 4 |
| **semantic multi-query RRF** | **2/3** | **2/3** | **0** | **service + controller** | **service 5, controller 8** | **32** |

The product goal `3/3 with false coverage 0` was not reached by any Codebase
Memory treatment.

### Ground Truth observation

The frozen test file was never recovered by any valid Codebase Memory arm:

`src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`

That is the clearest remaining recall gap in this study.

## Interpretation

### 1. Query-contract mismatch was real

The original semantic treatment passed planner terms directly to Codebase
Memory's native `semantic_query`. Codebase Memory evaluates multi-term
semantic input using a minimum-cosine style aggregation across the requested
keywords. That is a poor fit for this QueryPlan shape.

Atomic tokenization alone did not solve the problem: the
`semantic_tokens` arm recovered 0/3.

Issuing independent native semantic searches and applying deterministic RRF did:
`semantic_rrf` recovered service + controller at ranks 5 and 8. Therefore part
of the poor S0 result was caused by query/fusion semantics rather than by an
absence of useful signal in the Codebase Memory index.

### 2. The graph did not close the recall gap

The bounded graph treatments were valid and executed their intended tools:

- `trace_path`: four seeds, depth two, tests included;
- `query_graph`: bounded inbound/outbound `CALLS*1..2` traversal.

Neither improved final Ground Truth recovery beyond 1/3. In this frozen corpus,
the graph representation/navigation did not surface the missing controller/test
sources sufficiently to beat simple BM25.

### 3. Native enrichment did not improve the decision boundary

The enrichment arm intentionally kept the BM25 candidate pool fixed and used
`get_code_snippet` plus `get_file_outline` only to enrich candidate content.
It therefore was not expected to create recall.

Measured result: 108 runtime MCP calls, final recovery still 1/3, and required
ContextNeeds still unresolved. Under this benchmark contract, the additional
native hydration cost did not produce a useful outcome improvement.

### 4. Retrieval recovery and RequirementSatisfaction are different metrics

Every arm still ended with required ContextNeeds unresolved. This must not be
read as zero retrieval recall.

For example, `semantic_rrf` recovered and selected both implementation Ground
Truth sources, while the candidate x Need decisions still failed grounding /
eligibility requirements. Benchmark 007 therefore reports Ground Truth recovery
separately from RequirementSatisfaction.

No result in this study weakens the existing governance boundary merely to make
an external provider pass.

## Historical Benchmark 006 context

Historical Benchmark 006 measurements on the same frozen corpus show that the
problem is difficult but not impossible for the existing retrieval stack:

- Qdrant Projection v3: service/controller/test ranks `7 / 5 / 2`, 3/3 initial
  and 3/3 final, FC0.
- OpenSearch dense-only: 3/3 initial and 3/3 final, FC0.
- OpenSearch hybrid/RRF: 3/3 initial and 3/3 final, FC0.
- lexical Solr/OpenSearch required bounded follow-up to reach 3/3 in the
  historical comparison.

See:

- `docs/benchmarks/benchmark-006-qdrant-vector-ablation.md`
- `docs/benchmarks/benchmark-006-opensearch-dense-hybrid-2026-09-08.md`
- `docs/benchmarks/benchmark-006-solr-dense-hybrid-2026-09-08.md`

Those measurements remain historical controls, not a timing comparison against
Codebase Memory.

## Performance boundary

Index creation was operationally lightweight in these runs (roughly 7–14 s),
and steady MCP searches were often fast after process startup. Benchmark 007 was
not designed as a controlled performance benchmark, however.

Do **not** use these artifacts to claim latency or throughput superiority over
Solr, OpenSearch or Qdrant. Runtime MCP call counts are retained only to expose
treatment complexity.

## Preserved artifacts

Valid final artifacts:

- S0 semantic:
  `benchmarks/007/artifacts/benchmark006-native-6d4371b7038f-cbm-search/`
- BM25:
  `benchmarks/007/artifacts/benchmark006-native-0cb56fac4a35-cbm-bm25/`
- trace_path:
  `benchmarks/007/artifacts/benchmark006-native-9744807b0e8a-cbm-trace/`
- query_graph:
  `benchmarks/007/artifacts/benchmark006-native-b3bdf22d914d-cbm-query_graph/`
- search_code:
  `benchmarks/007/artifacts/benchmark006-native-dfb1b060adb0-cbm-search_code/`
- native enrichment:
  `benchmarks/007/artifacts/benchmark006-native-5635712a0b0b-cbm-enrich/`
- semantic atomic tokens:
  `benchmarks/007/artifacts/benchmark006-native-0ac872c27d27-cbm-semantic_tokens/`
- semantic multi-query RRF:
  `benchmarks/007/artifacts/benchmark006-native-66f8b168cd20-cbm-semantic_rrf/`

Each successful directory preserves:

- `benchmark006-control-snapshot.json`
- `cbm-telemetry.json`
- `execution.json`
- `retrieval-arm.json`
- `validation.json`

The earlier
`benchmark006-native-a541ad269234-cbm-trace/` artifact is preserved as a
**superseded invalid measurement**: seed discovery returned no trace seed and
the intended `trace_path` treatment did not execute. It is not included in the
final result table.

## Final architectural disposition

For the AgentsOrch architecture after Benchmark 007:

```text
AgentsOrch
  |
  +-- primary repository retrieval
  |     +-- Projection v3
  |     +-- Solr / OpenSearch / Qdrant
  |
  +-- optional external code intelligence
        +-- Codebase Memory MCP (future, use-case-specific evaluation)
```

Benchmark 007 does not justify replacing the primary retrieval path with
Codebase Memory.

It also does not claim that Codebase Memory is generally inferior. The study
shows a narrower fact: under the frozen Benchmark 006 context-retrieval problem,
Codebase Memory 0.11.0 did not reach the required 3/3 recall, while independent
semantic-query fusion materially improved its implementation-file recall.

## Closure rule

This benchmark is frozen after this finalization.

Further work must not tune Benchmark 007 until it reaches 3/3. A materially new
Codebase Memory release, representation, retrieval primitive, corpus, or
code-intelligence use case should receive a new benchmark identity with its own
hypothesis and controlled artifacts.
