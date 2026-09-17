# Benchmark 006 — OpenSearch lexical vs dense vs hybrid (2026-09-08)

Issue: #114  
Parent epic: #113  
Measured implementation SHA: `cab70bbd2c468b22636c48b77dbdf2e79942b86f`

## Purpose

Record the first controlled Benchmark 006 measurement of the OpenSearch
retrieval modes implemented by #114 behind the backend-neutral #115 retrieval
contract.

This record is evidence, not tuning authority. It preserves the frozen corpus,
Projection v3, native Context Resolution budgets, Resolver/P6 behavior,
satisfaction thresholds and ground truth. No benchmark-specific vocabulary,
ranking rule, threshold or budget change was introduced for these runs.

## Controlled arms

| Arm | Run id | Retrieval mode | Dense | Hybrid | Fusion |
|---|---|---|---:|---:|---|
| A | `638664d0a7c0` | lexical/structured | off | off | — |
| B | `68dc2d5ab982` | dense-only | on | off | — |
| C | `989ebf52b66c` | lexical + dense | on | on | RRF |

All three runs completed the benchmark validator as valid controlled
measurements under the frozen provider policy and corpus invariants.

A separate earlier lexical run, `a477b008eacd`, produced the same retrieval
outcome and initial GT rank pattern (1/3 initial, 3/3 final, FC0; test rank 9).
It is retained as a reproducibility observation, not as an additional arm.

## Frozen evidence boundary

The runner artifacts validate the Benchmark 006 frozen inputs:

- AgentsOrch commit:
  `cab70bbd2c468b22636c48b77dbdf2e79942b86f`;
- NeuroTrack_MS revision:
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- corpus checksum:
  `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`;
- Projection version: `3`;
- Projection fingerprint:
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`;
- max candidates per provider: `80`;
- dense/hybrid embedding provider: `ollama`;
- dense/hybrid embedding model: `embeddinggemma`;
- vector dimensions: `768`;
- serializer mode: `projection-v3`;
- serializer version: `2`;
- serializer fingerprint:
  `sha256:5f859289b8b3a594e924545edb1c3ae6178b77ea22cf3ff224d43c5ec7aeb43a`;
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
| Context Resolution duration | 1.322 s | 2.591 s | 2.593 s |
| OpenSearch full rebuild duration | 6.521 s | 331.688 s | 315.404 s |

The Context Resolution duration is the observed end-to-end benchmark context
resolution measurement. It must not be relabeled as isolated OpenSearch
retrieval latency.

## Hybrid channel contribution

The hybrid arm preserved channel provenance and original ranks.

| GT | Lexical rank | Dense rank | Fused rank |
|---|---:|---:|---:|
| service | — | 7 | 14 |
| controller | — | 5 | 12 |
| test | 9 | 2 | 1 |

The two implementation GT files entered the initial discovery through the dense
channel only. The test was present in both channels and RRF promoted it to fused
rank 1. Candidates supported by both channels therefore outranked the
dense-only implementation GT files under the current RRF policy.

This is evidence of current fusion behavior, not evidence of a fusion defect and
not authorization to tune RRF against this ground truth.

## Cross-backend reproduction with Solr #112

The OpenSearch result reproduces the measured Solr #112 retrieval pattern
exactly at the GT acquisition/rank level:

| Mode | Solr #112 | OpenSearch #114 |
|---|---|---|
| lexical | 1/3 initial -> 3/3 final, FC0; test rank 9 | 1/3 initial -> 3/3 final, FC0; test rank 9 |
| dense-only | 3/3 -> 3/3, FC0; ranks 7/5/2 | 3/3 -> 3/3, FC0; ranks 7/5/2 |
| hybrid/RRF | 3/3 -> 3/3, FC0; ranks 14/12/1 | 3/3 -> 3/3, FC0; ranks 14/12/1 |

That exact reproduction is evidence that the neutral retrieval configuration,
Projection-v3 embedding serialization, dense query semantics and RRF fusion
policy can be carried across Solr and OpenSearch without changing the frozen
experiment.

It does **not** establish universal equivalence between the engines and does not
justify selecting an engine based on this single corpus. Timing observations
between the two historical benchmark executions are not treated as a controlled
cross-engine performance benchmark.

## Interpretation

### Dense-only

Dense-only materially improved initial acquisition on this corpus:

```text
lexical initial: 1/3
dense initial:   3/3
```

It preserved final 3/3 recovery and false coverage 0. The initial GT ranks were
7/5/2.

Observed Context Resolution duration was about 96% higher than lexical in this
run. Full rebuild cost was dominated by embedding generation and was roughly
51x the lexical rebuild observation. Those costs are evidence for this
execution only.

### Hybrid/RRF

Hybrid preserved 3/3 initial and final recovery with false coverage 0, but did
not add recall over dense-only. Compared with dense-only, the implementation GT
ranks moved from 7/5 to 14/12 while the test moved from 2 to 1.

Its observed Context Resolution duration was effectively the same as dense-only
in this execution (2.593 s vs 2.591 s), while the full rebuild duration was
315.404 s.

Benchmark 006 therefore reproduces the earlier Solr finding: dense retrieval
adds initial GT acquisition value on this corpus, while the current hybrid/RRF
arm preserves recall without demonstrating a recall advantage over dense-only.

This single benchmark must not be used to promote, remove or retune hybrid
retrieval globally. #119 remains responsible for controlled fusion comparison.

## Retrieval is not satisfaction

All three runs ended with both required ContextNeeds unresolved and the stage
blocked even though final GT recovery was 3/3 with false coverage 0.

That observation remains separate from retrieval quality:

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
RequirementSatisfaction/grounding and must not be fixed by benchmark-driven
ranking, threshold or vocabulary changes.

## Metrics not claimed

The native harness does not expose one globally ordered, deduplicated,
explicitly capped candidate list across all Need-scoped/provider/pass calls.
Therefore this record does not invent or report global Recall@10, Recall@20 or
Recall@80.

The artifacts do not provide a reliable comparable storage/index-size
measurement, so index size is not claimed.

Isolated backend retrieval latency is likewise not claimed; only observed
end-to-end Context Resolution duration is recorded.

## Outcome for #114

Measured evidence supports these statements:

- OpenSearch lexical compatibility remains 1/3 initial -> 3/3 final, FC0;
- OpenSearch dense-only is independently executable and measured at 3/3 initial
  -> 3/3 final, FC0;
- OpenSearch hybrid/RRF is independently executable and measured at 3/3 initial
  -> 3/3 final, FC0;
- dense-only improves initial GT acquisition over lexical in Benchmark 006;
- hybrid/RRF preserves recall but provides no recall advantage over dense-only
  in this corpus;
- hybrid fusion provenance is observable;
- no false coverage was introduced;
- Solr and OpenSearch reproduce the same initial GT rank patterns for all three
  retrieval modes under the frozen experiment;
- the remaining unresolved-context result belongs to the
  RequirementSatisfaction/grounding boundary, not GT acquisition.

Next action is broader corpus evidence, not benchmark-driven tuning.
