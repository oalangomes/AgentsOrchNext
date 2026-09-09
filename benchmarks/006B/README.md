# Benchmark 006B — heterogeneous replication

Controlled replication of Benchmark 006 on `neurotrack-app`.

## Protocol

1. Freeze corpus identity before retrieval:

```bash
bash benchmarks/006B/freeze.sh /path/to/neurotrack-app
```

2. Run the three Solr arms on the frozen definition:

```bash
bash benchmarks/006B/run.sh /path/to/neurotrack-app
```

The runner executes `lexical`, `dense-only`, then `hybrid/RRF` with the frozen Benchmark 006 budgets and Context Resolution semantics. Ground truth is consumed only by terminal validation after each execution artifact exists.

Do not edit `demand.txt`, `context-needs.json`, `ground-truth.json`, `benchmark.json` or `freeze.json` after the first controlled arm. If any of those need to change, invalidate the run set and freeze a new benchmark definition.
