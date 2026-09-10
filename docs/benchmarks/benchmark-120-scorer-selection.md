# Benchmark #120 — scorer qualification and primary selection

Status: **qualification contract frozen; execution pending**

Parent protocol: `reranking-r0-r1-v1`

Qualification protocol: `reranking-scorer-qualification-v1`

Selection protocol: `reranking-scorer-selection-v1`

Issue: #120

## Purpose

Select exactly one primary scorer for AC-12b without using retrieval quality on
006/006A/006B/006C as a model-selection tournament.

This stage answers only whether a candidate is reproducible and operationally
suitable for the already-frozen `RerankScorer` boundary. It does not claim that
either model improves retrieval quality.

## Frozen shortlist

### Qwen3-Reranker-0.6B

- scorer id: `qwen3-reranker`
- scorer version: `0.6b-e61197e`
- model: `Qwen/Qwen3-Reranker-0.6B`
- revision: `e61197ed45024b0ed8a2d74b80b4d909f1255473`
- adapter: causal-LM yes/no logits following the upstream reranker example
- max length: 2048
- batch size: 8
- instruction: `Given the retrieval-signal JSON query, score whether the document contains implementation evidence useful for satisfying that query.`
- predeclared integration-complexity rank: 2

### BGE reranker v2 m3

- scorer id: `bge-reranker-v2-m3`
- scorer version: `953dc6f`
- model: `BAAI/bge-reranker-v2-m3`
- revision: `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`
- adapter: sequence-classification query/document logits following the upstream encoder-reranker example
- max length: 2048
- batch size: 8
- no additional instruction
- predeclared integration-complexity rank: 1

The model revisions and all qualification parameters above are frozen before
execution. Changing any of them invalidates comparison with qualification v1.

## Isolation

Candidate adapters live only under:

`benchmarks/120/scorer-qualification/`

They are not added to `src/agentsorch`, runtime defaults, scorer registration,
configuration defaults, or production dependencies.

The qualification harness invokes only:

```text
synthetic fixture
    -> RerankQuerySerializer v1
    -> immutable RerankInput
    -> qualification-only RerankScorer
    -> existing RerankingKernel
    -> operational evidence JSON
```

It never invokes `KnowledgeSearchBackend`, `ContextResolver`, P6, projection,
corpus indexing, or target Ground Truth.

## Synthetic fixture rule

The fixture contains query and candidate text only. It intentionally contains no:

- expected ordering;
- relevance labels;
- Ground Truth;
- known benchmark source names;
- 006/006A/006B/006C answers;
- quality threshold;
- promotion label.

Synthetic content may exercise code/search language, but scorer selection cannot
use whether one model appears to rank the synthetic examples "better".

## Qualification gates

Every candidate must emit evidence for:

- G1 backend-neutral protocol compatibility;
- G2 full model revision pinned;
- G3 repeatable output fingerprint for identical input;
- G4 scoring remains possible after model load with Hugging Face hub access forced offline;
- G5 query-candidate pair scoring only;
- G6 successful bounded 80-candidate run;
- G7 latency/memory/runtime measurements recorded;
- G8 no Resolver/backend integration required.

Only candidates with `status=PASS` are eligible.

## Paired comparability gates

Before operational measurements can choose between two passing candidates, the
selector also requires the reports to describe the same qualification input and
runtime. It fails with `INVALID` if any of these drift:

- qualification protocol;
- synthetic fixture SHA-256;
- 80-candidate `candidate_set_fingerprint`;
- scoring-query serializer id/version/fingerprint/text;
- Python/platform/machine/device;
- PyTorch/Transformers/SentencePiece/Safetensors versions;
- the frozen 80-candidate run size.

A comparability failure is not a win for either scorer and cannot be repaired by
looking at target benchmark quality.

## Frozen selection algorithm

The two reports are evaluated without quality metrics in this order:

1. reject the selection if qualification/comparability gates are invalid;
2. if exactly one candidate passes every gate, select it;
3. if both pass, prefer a candidate whose median 80-candidate latency is more
   than 10% lower;
4. if latency is within the 10% materiality band, prefer a candidate whose peak
   RSS is more than 10% lower;
5. if both operational measurements are within the materiality band, prefer the
   lower predeclared integration-complexity rank;
6. only if every criterion ties, use stable scorer-key lexical order.

The 10% materiality ratio is frozen at `1.10` before execution. It exists to
prevent ordinary timing noise from choosing the treatment.

There is no accuracy/MRR/Recall tie-breaker at this stage.

## Frozen execution environment

Qualification v1 runs on the AgentsOrch self-hosted Linux runner in CPU mode with:

- Python 3.11;
- PyTorch `2.7.1` from `https://download.pytorch.org/whl/cpu`;
- Transformers `4.51.3`;
- SentencePiece `0.2.0`;
- Safetensors `0.5.3`.

The workflow also records the exact resolved package/runtime identities,
platform, machine, peak memory, model-load latency and repeated inference latency
in the artifact. These ML dependencies remain outside `pyproject.toml` and the
normal AgentsOrch installation.

CPU is intentional for the primary qualification because it is the most portable
runtime currently available to repository CI. Accelerator-specific follow-up
measurements may be recorded later, but they cannot replace or rewrite the
primary v1 selection.

## Evidence artifact

The workflow uploads:

```text
reranking-scorer-qualification/
  qwen.json
  bge.json
  selection-manifest.json
```

The generated selection manifest is not automatically a product configuration.
The coordinator must review it and commit the exact selected scorer manifest to
the #120 branch before the first target-corpus R1 execution.

If no scorer passes, the status is `INCONCLUSIVE` and AC-12b remains open. We do
not weaken gates or inspect target benchmark outcomes to rescue the selection.

## Post-selection freeze

Once the reviewed manifest is committed, the selected scorer id/version, model
revision, scorer parameters, query serializer v1 and window rule become frozen
for the primary R1-v1 treatment.

The next stage is AC-12c: build the persisted candidate capture/replay harness.
Only after that harness proves same-pool validity do we run the infrastructure
smoke and then 006/006A/006B/006C.
