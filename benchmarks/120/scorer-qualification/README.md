# Benchmark #120 scorer qualification

This directory qualifies the two predeclared scorer candidates for AC-12b without
using Ground Truth or measured quality from benchmark 006/006A/006B/006C.

It is development/benchmark tooling only. Nothing here is imported, registered,
or shipped by the AgentsOrch product runtime.

## Frozen shortlist

| key | model | pinned revision | adapter |
| --- | --- | --- | --- |
| `qwen3-reranker-0.6b` | `Qwen/Qwen3-Reranker-0.6B` | `e61197ed45024b0ed8a2d74b80b4d909f1255473` | causal yes/no logits |
| `bge-reranker-v2-m3` | `BAAI/bge-reranker-v2-m3` | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` | sequence-classification logits |

The Qwen adapter follows the upstream yes/no-logit formulation. The BGE adapter
uses the upstream encoder reranker formulation. Both implement the existing
`RerankScorer` protocol structurally and receive only the supplied query and
bounded candidate tuple.

## Frozen qualification runtime

The primary v1 execution is intentionally CPU-only and pins the benchmark-only
ML runtime before either model is executed:

- Python 3.11;
- PyTorch `2.7.1` from the official CPU wheel index;
- Transformers `4.51.3`;
- SentencePiece `0.2.0`;
- Safetensors `0.5.3`.

These packages are qualification dependencies only and are not added to
`pyproject.toml` or the AgentsOrch product installation.

## What is measured

Qualification v1 records operational feasibility only:

- pinned model/revision identity;
- scorer/runtime identity;
- deterministic replay on repeated identical inputs;
- inference after model load with Hugging Face hub access forced offline;
- a complete 80-candidate bounded run;
- model load time;
- small warm inference time;
- three 80-candidate inference times and median;
- process peak RSS;
- peak accelerator allocation when available;
- Python/Torch/Transformers/runtime environment.

The synthetic fixture intentionally contains no expected ranking, relevance
label, target source, benchmark answer, or promotion outcome.

## Qualification gates

`qualify.py` emits G1-G8:

1. backend-neutral scorer protocol;
2. full model revision pin;
3. repeatable output fingerprints;
4. scorer execution after model load with model hub offline;
5. query-candidate pair scoring only;
6. successful bounded 80-candidate execution;
7. operational measurements recorded;
8. no Resolver/backend integration required.

A failed gate makes that candidate ineligible. It is not interpreted as a
retrieval-quality regression.

## Selection policy

`selection.py` consumes exactly two qualification reports. It never loads target
Ground Truth and never reads benchmark 006 results.

Selection is frozen as:

```text
all qualification and comparability gates
    -> if only one PASS: select it
    -> otherwise material (>10%) lower 80-candidate median latency
    -> otherwise material (>10%) lower peak RSS
    -> otherwise lower predeclared integration-complexity rank
    -> otherwise stable scorer-key order
```

The selector also rejects drift in the fixture, 80-candidate candidate-set
fingerprint, scoring-query serialization, machine/runtime identity, or pinned
qualification dependency versions.

The 10% materiality margin is frozen before execution so ordinary timing noise
does not decide the scorer.

The resulting `selection-manifest.json` is an execution artifact. It becomes the
AC-12b frozen manifest only after the coordinator reviews the evidence and
commits that exact selection to the #120 branch. Any later scorer/model/parameter
change is a new experiment, not R1-v1.

## Local execution

Install benchmark-only dependencies in an isolated environment; do not add them
to the AgentsOrch runtime dependencies:

```bash
python -m pip install -e .
python -m pip install 'torch==2.7.1' \
  --index-url https://download.pytorch.org/whl/cpu
python -m pip install \
  'transformers==4.51.3' \
  'sentencepiece==0.2.0' \
  'safetensors==0.5.3'

mkdir -p .artifacts/reranking-qualification
python benchmarks/120/scorer-qualification/qualify.py \
  --scorer qwen3-reranker-0.6b \
  --device cpu \
  --output .artifacts/reranking-qualification/qwen.json

python benchmarks/120/scorer-qualification/qualify.py \
  --scorer bge-reranker-v2-m3 \
  --device cpu \
  --output .artifacts/reranking-qualification/bge.json

python benchmarks/120/scorer-qualification/selection.py \
  .artifacts/reranking-qualification/qwen.json \
  .artifacts/reranking-qualification/bge.json \
  --output .artifacts/reranking-qualification/selection-manifest.json
```

The dedicated GitHub Actions workflow runs the same sequence on the self-hosted
Linux runner and uploads the three JSON files as one artifact.
