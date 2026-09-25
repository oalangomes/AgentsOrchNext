#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCHMARK_ROOT="$(cd "$HERE/.." && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/.." && pwd)"
BENCHMARK006_ROOT="$BENCHMARK_ROOT/006"

EXPECTED_REVISION="74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_CORPUS_CHECKSUM="f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4"
EXPECTED_PROJECTION_FINGERPRINT="sha256:e20b32f6bca90b407f04f9c63e6f5de35aac4672bd3254d2cca411e0cea3f7ec"
EXPECTED_K=80
REPOSITORY_ID="${BENCHMARK_REPOSITORY_ID:-oalangomes/NeuroTrack_MS}"
CODEBASE_MEMORY_BINARY="${CODEBASE_MEMORY_BINARY:-codebase-memory-mcp}"
CBM_MEM_BUDGET_MB="${CBM_MEM_BUDGET_MB:-4096}"
BENCHMARK_CODEBASE_MEMORY_ARM="${BENCHMARK_CODEBASE_MEMORY_ARM:-semantic}"

usage() {
  echo "usage: bash benchmarks/007/run.sh NEUROTRACK_REPOSITORY [PYTHON] [80]" >&2
}

NEUROTRACK_REPOSITORY="${1:-}"
AGENTSORCH_PYTHON="${2:-$AGENTSORCH_ROOT/.venv/bin/python}"
CANDIDATE_BUDGET="${3:-80}"

if [[ -z "$NEUROTRACK_REPOSITORY" || ! -d "$NEUROTRACK_REPOSITORY/.git" ]]; then
  usage
  exit 2
fi
if [[ ! -x "$AGENTSORCH_PYTHON" ]]; then
  echo "Python executable not found: $AGENTSORCH_PYTHON" >&2
  exit 2
fi
if [[ "$CANDIDATE_BUDGET" != "$EXPECTED_K" ]]; then
  echo "Benchmark 007 candidate budget is frozen at 80" >&2
  exit 2
fi
case "$BENCHMARK_CODEBASE_MEMORY_ARM" in
  semantic|semantic_tokens|semantic_rrf|bm25|trace|query_graph|search_code|enrich) ;;
  *)
    echo "Unsupported Benchmark 007 arm: $BENCHMARK_CODEBASE_MEMORY_ARM" >&2
    echo "Use semantic, semantic_tokens, semantic_rrf, bm25, trace, query_graph, search_code, or enrich." >&2
    exit 2
    ;;
esac

if [[ "$CODEBASE_MEMORY_BINARY" == */* ]]; then
  if [[ ! -x "$CODEBASE_MEMORY_BINARY" ]]; then
    echo "Codebase Memory binary is not executable: $CODEBASE_MEMORY_BINARY" >&2
    exit 2
  fi
  BINARY_DIR="$(cd "$(dirname "$CODEBASE_MEMORY_BINARY")" && pwd)"
  CODEBASE_MEMORY_BINARY="$BINARY_DIR/$(basename "$CODEBASE_MEMORY_BINARY")"
else
  RESOLVED_CBM="$(command -v "$CODEBASE_MEMORY_BINARY" || true)"
  if [[ -z "$RESOLVED_CBM" ]]; then
    echo "Codebase Memory binary not found: $CODEBASE_MEMORY_BINARY" >&2
    echo "Set CODEBASE_MEMORY_BINARY to the installed codebase-memory-mcp executable." >&2
    exit 2
  fi
  CODEBASE_MEMORY_BINARY="$RESOLVED_CBM"
fi

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
TEMP_CONFIG="$WORKTREE_PARENT/config"
CONTROL_SNAPSHOT="$WORKTREE_PARENT/benchmark006-control-snapshot.json"
AGENTSORCH_HOME_ISOLATED="$WORKTREE_PARENT/agentsorch-home"
CBM_CACHE_DIR_ISOLATED="$WORKTREE_PARENT/cbm-cache"
RUN_OUTPUT="$WORKTREE_PARENT/output"

cleanup() {
  git -C "$NEUROTRACK_REPOSITORY" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  rm -rf "$WORKTREE_PARENT"
}
trap cleanup EXIT

git -C "$NEUROTRACK_REPOSITORY" worktree add --detach "$WORKTREE" "$EXPECTED_REVISION"
test -z "$(git -C "$WORKTREE" status --short)"
ACTUAL_REVISION="$(git -C "$WORKTREE" rev-parse HEAD)"
if [[ "$ACTUAL_REVISION" != "$EXPECTED_REVISION" ]]; then
  echo "Corpus revision drift: $ACTUAL_REVISION" >&2
  exit 3
fi

export BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET"
export BENCHMARK_KNOWLEDGE_PROVIDER="solr-knowledge"
export BENCHMARK_DIAGNOSTIC_WINDOW="${BENCHMARK_DIAGNOSTIC_WINDOW:-200}"
export BENCHMARK_CODEBASE_MEMORY_PROJECT="pending-index"
export BENCHMARK_CODEBASE_MEMORY_ARM
export CODEBASE_MEMORY_BINARY
export AGENTSORCH_HOME="$AGENTSORCH_HOME_ISOLATED"
export CBM_CACHE_DIR="$CBM_CACHE_DIR_ISOLATED"
export CBM_ALLOWED_ROOT="$WORKTREE"
export CBM_MEM_BUDGET_MB
export CBM_LOG_LEVEL="${CBM_LOG_LEVEL:-warn}"
export PYTHONPATH="$AGENTSORCH_ROOT/src:$BENCHMARK006_ROOT/native:$HERE"

"$AGENTSORCH_PYTHON" - "$BENCHMARK006_ROOT/config" "$TEMP_CONFIG" <<'PY'
from __future__ import annotations

import sys
from pathlib import Path

import yaml

from harness import create_temporary_benchmark_config

source_dir = Path(sys.argv[1])
target_dir = Path(sys.argv[2])
target = create_temporary_benchmark_config(source_dir, target_dir)
payload = yaml.safe_load(target.read_text(encoding="utf-8"))
provider = payload["context_providers"]["solr-knowledge"]
provider["settings"]["backend"] = "codebase-memory"
provider["settings"]["backend_settings"] = {
    "projection_version": "3",
    "binary": "${CODEBASE_MEMORY_BINARY}",
    "project": "${BENCHMARK_CODEBASE_MEMORY_PROJECT}",
    "raw_limit_multiplier": 4,
    "arm": "${BENCHMARK_CODEBASE_MEMORY_ARM}",
    "trace_seed_search_limit": 80,
    "trace_seed_count": 4,
    "trace_depth": 2,
    "trace_limit": 80,
    "query_graph_seed_search_limit": 80,
    "query_graph_seed_count": 4,
    "query_graph_depth": 2,
    "query_graph_max_rows": 80,
    "enrich_limit": 16,
}
target.write_text(
    yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
    encoding="utf-8",
)
PY

cat >"$CONTROL_SNAPSHOT" <<JSON
{
  "snapshot": {
    "snapshot_revision": "$EXPECTED_REVISION",
    "corpus_checksum": "$EXPECTED_CORPUS_CHECKSUM",
    "projection_version": "3",
    "projection_fingerprint": "$EXPECTED_PROJECTION_FINGERPRINT",
    "snapshot_status": "ready",
    "role": "Benchmark 006 frozen harness control only; not consumed by Codebase Memory"
  }
}
JSON

mkdir -p "$RUN_OUTPUT"

"$AGENTSORCH_PYTHON" "$HERE/run.py" \
  --workspace "$WORKTREE" \
  --agentsorch-root "$AGENTSORCH_ROOT" \
  --config-dir "$TEMP_CONFIG" \
  --demand "$BENCHMARK006_ROOT/demand.txt" \
  --fixture "$BENCHMARK006_ROOT/native/context-needs.json" \
  --repository "$REPOSITORY_ID" \
  --control-snapshot "$CONTROL_SNAPSHOT" \
  --output-dir "$RUN_OUTPUT" \
  --candidate-budget "$CANDIDATE_BUDGET" \
  --cbm-binary "$CODEBASE_MEMORY_BINARY" \
  --arm "$BENCHMARK_CODEBASE_MEMORY_ARM"

RUN_ID="$("$AGENTSORCH_PYTHON" -c \
  'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])' \
  "$RUN_OUTPUT/execution.json")"
ARTIFACT_DIR="$HERE/artifacts/$RUN_ID-cbm-$BENCHMARK_CODEBASE_MEMORY_ARM"
mkdir -p "$ARTIFACT_DIR"
cp "$RUN_OUTPUT/execution.json" "$ARTIFACT_DIR/execution.json"
cp "$RUN_OUTPUT/cbm-telemetry.json" "$ARTIFACT_DIR/cbm-telemetry.json"
cp "$RUN_OUTPUT/retrieval-arm.json" "$ARTIFACT_DIR/retrieval-arm.json"
cp "$CONTROL_SNAPSHOT" "$ARTIFACT_DIR/benchmark006-control-snapshot.json"

"$AGENTSORCH_PYTHON" "$HERE/validate.py" \
  "$ARTIFACT_DIR/execution.json" \
  "$BENCHMARK006_ROOT/ground-truth.json" \
  "$ARTIFACT_DIR/cbm-telemetry.json" \
  --output "$ARTIFACT_DIR/validation.json"

echo "$ARTIFACT_DIR"
