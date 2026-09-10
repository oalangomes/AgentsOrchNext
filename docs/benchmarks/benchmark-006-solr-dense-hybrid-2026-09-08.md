# Benchmark 006 — Solr lexical vs dense vs hybrid (2026-09-08)

Issue: #112  
Parent epic: #113  
Measured implementation SHA: `748b8222449542c7eb31f238c2fd14ca80b216d0`

## Purpose

Record the first controlled Benchmark 006 measurement of the Solr retrieval
modes implemented by #112 behind the backend-neutral #115 retrieval contract.

This record is evidence, not tuning authority. It preserves the frozen corpus,
Projection v3, native Context Resolution budgets, Resolver/P6 behavior,
satisfaction thresholds and ground truth. No benchmark-specific vocabulary,
ranking rule, threshold or budget change was introduced for these runs.

## Controlled arms

| Arm | Run id | Retrieval mode | Dense | Hybrid | Fusion |
|---|---|---|---:|---:|---|
| A | `e9d5f1fc29d5` | lexical/structured | off | off | — |
| B | `ffe8f730fce4` | dense-only | on | off | — |
| C | `0afcda625318` | lexical + dense | on | on | RRF |

All three runs completed the benchmark validator as valid controlled
measurements under the frozen provider policy and corpus invariants.

## Frozen evidence boundary

The runner validated the Benchmark 006 frozen inputs before measurement:

- NeuroTrack_MS revision:
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- Projection version: `3`;
- Projection fingerprint:
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`;
- max candidates per provider: `80`;
- dense/hybrid embedding provider: `ollama`;
- dense/hybrid embedding model: `embeddinggemma`;
- vector dimensions: `768`;
- serializer mode: `projection-v3`;
- no retrieval arm changed ContextNeed, QueryPlanning, Resolver/P6,
  satisfaction thresholds or candidate budgets.

Ground truth entered only after execution artifacts were complete.

## Measured result

Ground-truth order used below:

1. service — `src/modules/medicationUsage/services/medicationUsageHistoryService.js`;
2. controller — `src/modules/medicationUsage/controllers/medicationUsageController.js`;
3. test — `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`.

| Metric | A — lexical | B — dense-only | C — hybrid/RRF |
|---|---:|---:|---:|
| Initial GT recovery | **1/3** | **3/3** | **3/3** |
| Final GT recovery | **3/3** | **3/3** | **3/3** |
| False coverage | **0** | **0** | **0** |
| Initial GT ranks (service/controller/test) | — / — / 9 | 7 / 5 / 2 | 14 / 12 / 1 |
| Initial mean GT rank | not comparable; 2 GT absent | 4.67 | 9.00 |
| Context Resolution duration | ~49.5 s | ~56.5 s | ~83.5 s |
| Solr rebuild duration | ~302 s | ~784 s | ~781 s |

The Context Resolution duration above is the observed end-to-end context
resolution measurement from the benchmark artifacts. It must not be relabeled
as isolated backend retrieval latency.

## Hybrid channel contribution

The hybrid arm preserved channel provenance and original ranks.

For the two implementation GT files, the initial recovery came from the dense
channel only:

| GT | Lexical rank | Dense rank | Fused rank |
|---|---:|---:|---:|
| service | — | 7 | 14 |
| controller | — | 5 | 12 |
| test | 9 | 2 | 1 |

The test file was present in both channels and RRF promoted it to fused rank 1.
The service and controller had no lexical rank in that initial discovery, so
RRF placed them behind candidates supported by both channels.

This is evidence of the current fusion behavior, not evidence of a fusion bug
and not authorization to tune RRF against this ground truth.

## Interpretation

### Dense-only

Dense-only materially improved initial acquisition on this corpus:

```text
lexical initial: 1/3
dense initial:   3/3
```

It preserved final 3/3 recovery and false coverage 0. The initial GT ranks were
7/5/2.

### Hybrid/RRF

Hybrid preserved 3/3 initial and final recovery with false coverage 0, but it
did not add recall over dense-only in this benchmark. Compared with dense-only,
two implementation GT ranks became worse (7 -> 14 and 5 -> 12), while the test
improved (2 -> 1).

The observed Context Resolution duration was also materially higher than
dense-only in this run.

Benchmark 006 therefore provides evidence for the value of Solr dense retrieval
on this corpus, but does **not** establish that the initial hybrid/RRF strategy
is superior to dense-only.

This single benchmark must not be used to promote, remove or retune hybrid
retrieval globally. #119 remains responsible for controlled fusion comparison.

## Retrieval is not satisfaction

All three runs ultimately ended with required ContextNeeds unresolved
(`gap` / `unresolved_context`) even though final GT recovery was 3/3.

That observation is intentionally recorded separately from retrieval quality:

```text
retrieval
  -> correct GT recovered
  -> RequirementSatisfaction / grounding boundary
  -> required Needs remain unresolved
```

The measurement therefore reinforces the architectural separation:

> retrieval != selection != satisfaction

The unresolved ContextNeeds do not invalidate the controlled retrieval
measurement. They are evidence for a separate investigation of
RequirementSatisfaction/grounding and must not be “fixed” by changing retrieval
ranking, thresholds or benchmark-specific vocabulary.

## Metrics not claimed

The native harness does not expose one globally ordered, deduplicated,
explicitly capped candidate list across all Need-scoped/provider/pass calls.
Therefore this record does **not** invent or report global:

- Recall@10;
- Recall@20;
- Recall@80.

The artifacts also did not provide a reliable comparable storage/index-size
measurement, so index size is not claimed here.

Isolated backend retrieval latency is likewise not claimed; only the observed
Context Resolution duration is recorded.

## Outcome for #112

Measured evidence supports these statements:

- compatibility lexical behavior remains 1/3 initial -> 3/3 final, FC0;
- Solr dense-only is independently executable and measured at 3/3 initial ->
  3/3 final, FC0;
- Solr hybrid/RRF is independently executable and measured at 3/3 initial ->
  3/3 final, FC0;
- dense-only improves initial GT acquisition over lexical in Benchmark 006;
- hybrid/RRF preserves recall but provides no recall advantage over dense-only
  in this corpus;
- hybrid fusion provenance is observable;
- no false coverage was introduced;
- the remaining unresolved-context result belongs to the
  RequirementSatisfaction/grounding boundary, not to GT acquisition.

Next action is analysis and broader evidence, not benchmark-driven tuning.
