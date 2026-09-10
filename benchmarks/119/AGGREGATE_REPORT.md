# Benchmark #119 — Aggregate Fusion Report

## Scope

This report aggregates the controlled fusion replay experiment for issue #119 across Benchmark 006, 006A, 006B and 006C.

The experiment compares only the fusion policy over frozen candidate inputs:

- baseline: `rrf`, `k=60`;
- treatment: `normalized-score`;
- treatment score: `0.5 * lexical.normalized_score + 0.5 * dense.normalized_score`;
- missing-channel contribution: `0`;
- no per-candidate weight renormalization;
- same bounded `FusionInput` per strategy;
- ground truth joins only after replay output exists.

No backend query, indexing, embedding generation, query planning or P6 follow-up occurs during strategy replay.

## Frozen operating conditions

| Variable | Value |
| --- | --- |
| AgentsOrch experiment SHA | `7e8ea093c00fd90e9db51efa134a47d7fef784e0` |
| Projection | v3 |
| Projection fingerprint | `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462` |
| Embedding provider | Ollama |
| Embedding model | `embeddinggemma` |
| Embedding serializer | v2 |
| Vector dimensions | 768 |
| Solr embedding batch size | 32 |
| Embedding timeout | 120 s |
| Candidate budget | 80 |
| RRF parameter | `k=60` |

## Per-corpus result

| Corpus | GT | RRF returned | Normalized returned | RRF MRR | Normalized MRR | Delta | Main effect |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 006 | 3 | 3 | 3 | 0.733333 | 0.750000 | +0.016667 | one GT promotion |
| 006A | 5 | 3 | 3 | 0.418182 | 0.408000 | -0.010182 | one material GT demotion |
| 006B | 4 | 4 | 4 | 0.639706 | 0.640625 | +0.000919 | one minor GT promotion |
| 006C | 3 | 3 | 3 | 0.833333 | 0.833333 | 0.000000 | exact tie |

### 006

Normalized-score improves the best rank of `medicationUsageController.js` from 5 to 4 while preserving all three returned GT sources. The other two GT best ranks are unchanged.

Two complete executions were observed and reproduced the same MRR values and GT-level effects.

### 006A

This corpus is the strongest counter-evidence against promotion of normalized-score.

`src/components/neuro/neuro-page-header.tsx` changes from best rank 11 under RRF to best rank 25 under normalized-score. In the comparable targeted call it moves from rank 11 to rank 27, outside that call's returned bounded output.

Aggregate GT recovery remains 3/5 in both strategies, but the ranking regression is material and was reproduced by both complete executions.

### 006B

Both strategies return all 4 GT sources. Normalized-score changes `medication_model.dart` from best rank 17 to 16; the other three GT sources are unchanged.

Two complete executions reproduced the same metrics and effects.

### 006C

Both strategies return all 3 GT sources with identical best ranks. MRR is exactly equal at `0.8333333333333334`.

One complete #119 replay run was observed. The older `benchmark006-native-f843d51ab7fa` directory was incomplete and is excluded from the experiment because it did not contain the fusion capture/replay/comparison/validation chain.

## Aggregate result

Across 15 GT sources:

- RRF returned GT: **13/15**;
- normalized-score returned GT: **13/15**;
- weighted-by-GT RRF MRR: **0.6233155080**;
- weighted-by-GT normalized-score MRR: **0.6235000000**;
- absolute MRR delta: **+0.0001844920**;
- relative MRR change: approximately **+0.03%**.

GT-level effects relative to RRF:

- promotions: **2**;
- demotions: **1**;
- unchanged: **10**;
- absent in both strategies: **2**.

The aggregate recall is unchanged and the aggregate MRR difference is negligible. The treatment also introduces a reproducible material regression on 006A.

## Decision

**Do not promote normalized-score as the default fusion policy from this experiment.**

`RRF k=60` remains the preferred frozen baseline, not because it universally dominates, but because the heterogeneous evidence is insufficient to justify replacing it. Normalized-score produces small gains in 006 and 006B, an exact tie in 006C, and a material repeatable regression in 006A.

This result should be classified as:

> **No sufficient heterogeneous evidence to replace the existing RRF baseline.**

It is intentionally acceptable for #119 to conclude without a universal winner.

## Guardrails and next-step interpretation

This evidence does **not** justify tuning `RRF k`, sweeping lexical/dense weights over 006/006A/006B/006C, or changing retrieval inputs to improve the fusion result. Doing so would turn these evaluation corpora into tuning data.

A later weighted-score policy, reranking experiment, or promotion study should use a separately justified fixed policy and new/held-out evidence.

## Artifact retention

Raw `benchmarks/119/artifacts/` outputs are intentionally not versioned. They include very large `execution.json` and replay payloads and can be regenerated from the frozen scenario.

The repository retains the compact experiment definition/freeze information and this aggregate report as durable evidence. Local temporary `.issue119-*` directories are ignored as well.
