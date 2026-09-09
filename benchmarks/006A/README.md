# Benchmark 006A — heterogeneous replication

Controlled replication of Benchmark 006 on `NeuroTrack_Web`.

## Protocol

1. Freeze corpus identity before retrieval:

```bash
bash benchmarks/006A/freeze.sh /path/to/NeuroTrack_Web
```

2. Run the three Solr arms on the frozen definition:

```bash
bash benchmarks/006A/run.sh /path/to/NeuroTrack_Web
```

The runner executes `lexical`, `dense-only`, then `hybrid/RRF` with the frozen Benchmark 006 budgets and Context Resolution semantics. Ground truth is consumed only by terminal validation after each execution artifact exists.

Do not edit `demand.txt`, `context-needs.json`, `ground-truth.json`, `benchmark.json` or `freeze.json` after the first controlled arm. If any of those need to change, invalidate the run set and freeze a new benchmark definition.
