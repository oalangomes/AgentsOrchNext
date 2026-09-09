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


## Lexical-channel comparability audit

`comparison.json` reports GT recovery across all native provider calls, so a
hybrid candidate's best lexical rank may originate from a different Need/pass than the
call that recovered it initially. Do not compare that aggregate rank directly with the
lexical-only arm.

After executions exist, regenerate validation/comparison and produce a call-level audit:

```bash
bash benchmarks/tools/replication-refresh-comparison.sh benchmarks/006A
```

The generated `channel-audit.json` fingerprints provider calls by Need, mode,
backend-neutral search intent, normalized scope and search requirements. Temporary
workspace paths and retrieval-mode configuration are excluded from the fingerprint.

Classifications:

- `equivalent`: logically identical calls produced the same bounded lexical order;
- `execution-diverged`: the arms executed different logical calls, so their ranks are
  not directly comparable;
- `backend-inconsistent`: logically identical calls produced different lexical
  ordering and require backend/harness investigation.

This audit is evaluation-only and does not alter retrieval, planning, budgets, RRF,
ground truth, thresholds, selection or satisfaction.


## Dense-only versus hybrid trajectory audit

The same refresh command also writes `dense-hybrid-audit.json`. It pairs
dense-only and hybrid Solr calls by the same backend-neutral fingerprint used by the
lexical-channel audit.

For equivalent calls, the audit first verifies that the hybrid dense subchannel
reproduces dense-only candidate ordering. Only then does it classify the fused rank
relative to the dense rank as `promotion`, `demotion`, `unchanged` or
`lexical-addition`.

If the two arms execute different logical calls, the audit reports
`trajectory-diverged` rather than attributing the difference to RRF. This keeps
retrieval ranking effects separate from P6 query-evolution effects.
