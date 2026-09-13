# Benchmark 006 Product Gate preflight

This directory is the readiness boundary for the future Product Gate. It does
not replace or modify the historical Context/Retrieval Gate in the parent and
`native/` directories.

The preflight is deliberately read-only. It does not invoke Codex, run a
lifecycle, call a retrieval provider, rebuild/query Solr, modify NeuroTrack, or
create benchmark result artifacts. It only reads configuration/source
contracts, resolves the Codex executable with `PATH`, and executes read-only Git
inspection commands.

## Run

Human-readable output:

```bash
python benchmarks/006/product-gate/preflight.py \
  --repository /path/to/NeuroTrack_MS
```

Machine-readable output:

```bash
python benchmarks/006/product-gate/preflight.py \
  --repository /path/to/NeuroTrack_MS \
  --json
```

The current Codex executor definition does not select a concrete model. An
operator may test an explicit future freeze without editing production defaults:

```bash
python benchmarks/006/product-gate/preflight.py \
  --repository /path/to/NeuroTrack_MS \
  --codex-model <concrete-model> \
  --json
```

This option only validates and reports the proposed model identity. It does not
invoke Codex. The future official A/B/C runners must consume one reviewed,
versioned benchmark configuration so the same Developer model/options are used
by all arms.

## Result contract

The process exits `0` only when every readiness check passes. It exits `1` for
both kinds of closed gate:

- `FOUNDATION_BLOCKER`: production/runtime support is missing and must not be
  patched inside the benchmark;
- `BENCHMARK_ONLY_GAP`: a benchmark/environment freeze or fixture is missing;
- `READY`: the check or complete preflight passed.

The JSON document has `schema_version: 1`, a fail-closed `ready` boolean, an
`overall_status`, individual checks, and the stage-by-stage capability audit.
It contains no benchmark measurements or Product Gate conclusions.
