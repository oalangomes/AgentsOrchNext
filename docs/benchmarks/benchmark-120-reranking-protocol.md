# Benchmark #120 — frozen backend-neutral reranking protocol

Status: **protocol frozen before scorer selection**

Protocol version: `reranking-r0-r1-v1`

Issue: #120

Promotion consumer: #123

## Scientific question

Given the exact same already-acquired bounded candidate pool, can one backend-neutral scorer improve useful evidence concentration near the beginning of the ordering without changing candidate acquisition, candidate budget, query planning, projection, grounding, authority or requirement-satisfaction semantics?

This protocol evaluates **ordering quality only**. It does not promote reranking into the normative Resolver ranking contract.

## Experimental arms

```text
captured bounded candidate pool
        |
        +--> R0: captured baseline ordering
        |
        +--> R1: same capture -> RerankingKernel -> scorer ordering
```

### R0 — baseline

R0 is the exact captured candidate order before reranking.

No scorer is invoked. No synthetic scores are created. The original candidate identity, rank, provider-native score and provenance remain the baseline evidence.

### R1 — treatment

R1 restores the same captured candidates and applies exactly one frozen `RerankScorer` through `RerankingKernel`.

The scorer may only score the supplied bounded candidates. It cannot retrieve, admit, remove or replace candidates.

The treatment variable is only:

```text
post-acquisition ordering policy
```

## Frozen acquisition contract

For each scenario, acquisition is executed **once** with product reranking disabled. The resulting candidate capture is then reused by both R0 and R1.

The following must be identical between arms:

- demand/scenario identity;
- corpus identity and exact revision/checksum;
- ContextNeed / QueryPlan input;
- scoring-query source intent;
- retrieval backend and backend version/configuration;
- retrieval mode and embedding identity where applicable;
- Projection version/fingerprint;
- candidate budget and backend top-K;
- captured P6/query-plan trajectory;
- candidate identities and order before treatment;
- candidate contents used for scoring;
- source/revision/checksum provenance;
- `candidate_set_fingerprint`.

R0 and R1 must not independently rerun acquisition. A paired comparison is invalid if the candidate-set fingerprint differs.

## Frozen reranking input contract

`RerankInput` schema version is frozen at `1` for this experiment.

Scorer-facing query serialization is frozen as:

```text
serializer_id      = agentsorch.rerank-query
serializer_version = 1
group_order        = exact, reference, semantic, hint
```

The exact canonical serialized query and its SHA-256 fingerprint are recorded for every scenario.

Ground-truth labels, expected ranks, benchmark answers and promotion decisions are forbidden scorer inputs.

## Window rule

The experiment reranks the complete captured bounded pool up to the established retrieval ceiling:

```text
window_size = min(80, captured_candidate_count)
```

A scenario with zero captured candidates is recorded as having no applicable R1 scoring execution and cannot manufacture candidates.

The `80` ceiling matches the established bounded candidate acquisition ceiling used by the native benchmark family. The rule is frozen before scorer selection and must not be tuned per corpus or after observing results.

If a technically compatible corpus has a lower externally frozen acquisition ceiling, the effective window is the full captured pool under that lower ceiling; the benchmark record must identify the governing acquisition limit.

## Scorer selection protocol

Exactly one primary experimental scorer is selected before any R1 run on the target benchmark corpora.

Selection uses these criteria, in this order:

1. backend-neutral `RerankScorer` compatibility;
2. reproducible model/provider identity and version;
3. deterministic or operationally reproducible inference configuration;
4. local/offline execution preferred when quality and feasibility are reasonable;
5. ability to score query-candidate pairs without acquisition access;
6. bounded latency and memory for at most 80 candidates;
7. observable dependency/model cost;
8. integration complexity that does not modify Resolver semantics.

Selection must not use performance on 006/006A/006B/006C as a model-selection tournament. No target-corpus fine-tuning, prompt tuning, threshold tuning or parameter sweep is permitted before the primary result.

Once selected, freeze and record:

- `scorer_id`;
- `scorer_version`;
- model/provider artifact identity;
- model revision/checksum when available;
- inference/runtime version;
- device/runtime mode when materially relevant;
- scorer parameters;
- query serializer identity/version;
- window rule.

Any changed scorer/model/parameter set is a **new experiment**, not another sample of R1-v1.

## Product-runtime boundary

The scorer registry is experimental infrastructure for #120. Controlled benchmark/replay code must explicitly resolve it with experimental opt-in.

Ordinary `KnowledgeSearchProvider` product execution with `retrieval.reranking.enabled=true` fails closed while reranking has not been promoted. This prevents the experiment from silently changing Resolver behavior before evidence exists.

The benchmark must not overwrite or reinterpret:

- `EvidenceCandidate.score`;
- `EvidenceCandidate.query_alignment_score`;
- authority hints;
- trust level;
- grounding evidence;
- requirement satisfaction.

A successful R1 rank improvement therefore means **the reranker produced a better bounded ordering under this offline experiment**, not that the current Resolver already consumes that ordering as a new normative ranking signal.

## Replay and side-effect rules

R1 must execute from persisted/captured rerank input rather than invoking a `KnowledgeSearchBackend`.

During R1:

- no backend search call;
- no embedding generation for acquisition;
- no QueryPlan mutation;
- no P6 execution;
- no relationship discovery;
- no candidate admission;
- no corpus refresh/index rebuild;
- no ground-truth lookup from scorer code.

Replay may invoke only the frozen scorer required by R1. Repeating R1 with the same semantic input and deterministic scorer configuration must reproduce the same output fingerprint. If the selected provider is inherently non-deterministic, the protocol must classify deterministic replay as unsupported and the final evidence must carry that limitation; the protocol must not hide it with fallback.

## Corpus family

Execute where technically compatible:

```text
006  — NeuroTrack_MS
006A — NeuroTrack_Web
006B — neurotrack-app
006C — legacy AgentsOrch
```

A corpus may be marked `INCOMPATIBLE` only with an explicit technical reason recorded before aggregate conclusions. Benchmark 006 alone cannot justify promotion.

## Required measurements

For each scenario and aggregate corpus result record at minimum:

- Recall@5;
- Recall@10;
- Recall@20;
- MRR;
- worst GT rank;
- GT promotions;
- GT demotions;
- unchanged GT;
- GT absent from the captured pool;
- GT newly entering each early cutoff;
- GT leaving each early cutoff;
- rerank scorer latency;
- total R1 additional latency;
- model/provider cost where applicable;
- candidate count and effective rerank window;
- candidate-set fingerprint;
- RerankInput fingerprint;
- RerankResult/output fingerprint;
- scorer identity/version/configuration;
- scoring-query serializer identity/version/fingerprint;
- candidate provenance preservation;
- false-coverage and grounding-invariant checks that are applicable without changing Resolver semantics.

Operational latency, timestamps, machine/device observations and monetary cost do not participate in semantic input/output fingerprints.

## Paired-comparison validity gates

A scenario is valid for R0/R1 comparison only if all of the following hold:

- candidate-set fingerprint is identical for both arms;
- original rank/score/provenance values are unchanged in R1 capture;
- scorer identity/version/parameters equal the frozen treatment manifest;
- query serializer is `agentsorch.rerank-query` v1;
- corpus/revision and retrieval configuration match the frozen capture;
- candidate budget did not increase;
- no candidate identity was added or removed;
- no acquisition I/O occurred during R1;
- no GT-derived value entered scorer input;
- scorer failure did not silently fall back to R0.

Failure of any gate makes the scenario `INVALID`, not a win/loss for either arm.

## Decision rules

The final #120 result is classified as one of:

```text
PROMISING
NEUTRAL
REGRESSION
INCONCLUSIVE
```

Interpretation is based on the complete heterogeneous evidence, not a single winning query.

### PROMISING

Evidence shows a repeatable improvement in early-rank concentration/MRR or early Recall without material systematic demotions and with operational cost plausibly acceptable for further promotion study.

### NEUTRAL

Ordering changes are small/inconsistent and do not provide enough benefit to justify additional runtime complexity/cost.

### REGRESSION

The treatment materially worsens early-rank quality, creates systematic GT demotions, or imposes disproportionate latency/cost for the observed quality.

### INCONCLUSIVE

Evidence is insufficient, incompatible, non-reproducible or too mixed to support a directional conclusion.

No classification in #120 changes product defaults. A `PROMISING` result only qualifies reranking as evidence for #123 and a later explicit product-integration/promotion decision.

## Forbidden post-hoc changes

After the first target-corpus R1 execution begins, do not change within this protocol version:

- scorer/model;
- scorer prompt/instruction if applicable;
- scorer parameters;
- window rule;
- query serializer;
- candidate budget/top-K;
- corpus revision;
- embedding/retrieval configuration;
- projection;
- Ground Truth;
- metric definitions;
- decision categories.

A desired change requires a new explicitly named protocol/arm and must not overwrite the primary R1-v1 evidence.

## Pre-execution checklist

Before the first measured R1 run:

- [x] backend-neutral reranking contracts implemented;
- [x] deterministic kernel and stable tie semantics implemented;
- [x] candidate/input/output fingerprints implemented;
- [x] scorer-facing query serializer frozen as `agentsorch.rerank-query` v1;
- [x] product runtime fails closed for unpromoted experimental scorer use;
- [x] Architecture Guardian pre-experiment review recorded;
- [x] R0/R1 protocol frozen before scorer selection;
- [ ] primary scorer selected and manifest frozen;
- [ ] benchmark harness writes paired evidence and validity gates;
- [ ] target corpora executed;
- [ ] aggregate decision reviewed.
