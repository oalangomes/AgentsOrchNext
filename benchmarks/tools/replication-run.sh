#!/usr/bin/env bash
set -euo pipefail
BENCHMARK_DIR="${1:-}"
CORPUS_REPOSITORY="${2:-}"
MODE="${3:-}"
if [[ -z "$BENCHMARK_DIR" || -z "$CORPUS_REPOSITORY" || ! "$MODE" =~ ^(lexical|dense|hybrid)$ ]]; then
  echo "usage: bash benchmarks/tools/replication-run.sh BENCHMARK_DIR CORPUS_REPOSITORY lexical|dense|hybrid [PYTHON]" >&2
  exit 2
fi
BENCHMARK_DIR="$(cd "$BENCHMARK_DIR" && pwd)"
ROOT="$(cd "$BENCHMARK_DIR/../.." && pwd)"
PYTHON="${4:-$ROOT/.venv/bin/python}"
FREEZE="$BENCHMARK_DIR/freeze.json"
[[ -f "$FREEZE" ]] || { echo "missing freeze.json; run freeze.sh first" >&2; exit 3; }

mapfile -t META < <("$PYTHON" - "$BENCHMARK_DIR/benchmark.json" "$FREEZE" <<'PY'
import json,sys
b=json.load(open(sys.argv[1],encoding="utf-8")); f=json.load(open(sys.argv[2],encoding="utf-8"))
for key in ("benchmark_id","repository","revision"):
    if b[key] != f[key]: raise SystemExit(f"freeze drift: {key}")
print(b["benchmark_id"]); print(b["repository"]); print(b["revision"]); print(f["corpus_checksum"]); print(f["projection_fingerprint"])
PY
)
export BENCHMARK_ID="${META[0]}"
export BENCHMARK_REPOSITORY_ID="${META[1]}"
export BENCHMARK_EXPECTED_REVISION="${META[2]}"
export BENCHMARK_EXPECTED_CORPUS_CHECKSUM="${META[3]}"
export BENCHMARK_EXPECTED_PROJECTION_FINGERPRINT="${META[4]}"
export BENCHMARK_ROOT_OVERRIDE="$BENCHMARK_DIR"
export BENCHMARK_CONFIG_SOURCE="$ROOT/benchmarks/006/config"
export BENCHMARK_DEMAND="$BENCHMARK_DIR/demand.txt"
export BENCHMARK_CONTEXT_NEEDS="$BENCHMARK_DIR/context-needs.json"
export BENCHMARK_GROUND_TRUTH="$BENCHMARK_DIR/ground-truth.json"
export BENCHMARK_ARTIFACT_ROOT="$BENCHMARK_DIR/artifacts"
exec bash "$ROOT/benchmarks/006/native/run-solr-$MODE.sh" "$CORPUS_REPOSITORY" "$PYTHON" 80
