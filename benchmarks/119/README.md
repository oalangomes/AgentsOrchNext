# Benchmark #119 — backend-neutral fusion strategy replay

This experiment compares the frozen production baseline **RRF k=60** with
**normalized-score** fusion over identical captured lexical+dense candidates.

Historical 006/006A/006B/006C freezes and artifacts remain untouched. #119
materializes temporary benchmark definitions from those exact fixtures and
reuses the existing replication freeze/run guards.

The experiment freezes Solr backend/indexing batch_size at 32 and Ollama
embedding request timeout at 120 seconds as operational controls for the local
embedding provider. These do not change the retrieval candidate budget (80),
QueryPlanning/P6, embedding model, serializer, candidate admission, scores, or
the fusion comparison. Existing benchmark paths keep their historical/default
batch_size=200 and embedding timeout=30 seconds unless explicitly overridden.

## Protocol

For each corpus:

```bash
bash benchmarks/119/freeze.sh 006  /path/to/NeuroTrack_MS
bash benchmarks/119/run.sh    006  /path/to/NeuroTrack_MS

bash benchmarks/119/freeze.sh 006A /path/to/NeuroTrack_Web
bash benchmarks/119/run.sh    006A /path/to/NeuroTrack_Web

bash benchmarks/119/freeze.sh 006B /path/to/neurotrack-app
bash benchmarks/119/run.sh    006B /path/to/neurotrack-app

bash benchmarks/119/freeze.sh 006C /path/to/agentsorch
bash benchmarks/119/run.sh    006C /path/to/agentsorch
```

Each scenario performs exactly one real Solr hybrid/RRF acquisition. Terminal
GT validation is deferred. The execution then produces `fusion-inputs.json`,
replays RRF k=60 and normalized-score through the production FusionKernel,
compares those replays over the same input fingerprints, and only then runs
GT-backed comparison/validation.

Artifacts are isolated under:

```text
benchmarks/119/artifacts/<scenario>/<run-id>/
```

Expected files:

```text
execution.json
solr-index.json
retrieval-arm.json
fusion-inputs.json
fusion-replay-rrf.json
fusion-replay-normalized-score.json
fusion-comparison.json
validation.json
experiment.json
```

## Frozen F1 semantics

```text
0.5 * lexical.normalized_score
+ 0.5 * dense.normalized_score
```

A missing channel contributes zero. Weights are not renormalized per candidate.
There is no weight sweep. RRF k=60 remains frozen.

## Validity

- RRF replay must reproduce the captured production output fingerprint.
- RRF and normalized-score must consume identical FusionInput fingerprints.
- replay performs no backend I/O, indexing, embedding generation, QueryPlanning or P6.
- source Demand, ContextNeeds and GT are copied byte-for-byte into an ephemeral
  benchmark definition whose checksum is guarded by the existing replication harness.
- GT is consumed only after both replay artifacts exist.
