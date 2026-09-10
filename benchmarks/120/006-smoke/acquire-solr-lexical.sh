#!/usr/bin/env bash
set -euo pipefail

SMOKE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$SMOKE_ROOT/../../.." && pwd)"
NATIVE_ROOT="$AGENTSORCH_ROOT/benchmarks/006/native"
BENCHMARK_ROOT="$AGENTSORCH_ROOT/benchmarks/006"

EXPECTED_REVISION="74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_CORPUS_CHECKSUM="f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4"
EXPECTED_PROJECTION_FINGERPRINT="sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462"
REPOSITORY_ID="oalangomes/NeuroTrack_MS"
CANDIDATE_BUDGET=80
DIAGNOSTIC_WINDOW=200

CORPUS="${1:-}"
PYTHON_BIN="${2:-python}"
OUTPUT_DIR="${3:-}"

if [[ -z "$CORPUS" || ! -d "$CORPUS/.git" || -z "$OUTPUT_DIR" ]]; then
  echo "usage: acquire-solr-lexical.sh NEUROTRACK_MS_REPOSITORY PYTHON OUTPUT_DIR" >&2
  exit 2
fi
if [[ ! -x "$(command -v "$PYTHON_BIN" 2>/dev/null || true)" && ! -x "$PYTHON_BIN" ]]; then
  echo "Python executable not found: $PYTHON_BIN" >&2
  exit 2
fi

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
TEMP_CONFIG="$WORKTREE_PARENT/config"
SOLR_INDEX_RESULT="$WORKTREE_PARENT/solr-index.json"
AGENTSORCH_HOME_ISOLATED="$WORKTREE_PARENT/agentsorch-home"
RUN_OUTPUT="$WORKTREE_PARENT/native-output"

cleanup() {
  git -C "$CORPUS" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  rm -rf "$WORKTREE_PARENT"
}
trap cleanup EXIT

git -C "$CORPUS" worktree add --detach "$WORKTREE" "$EXPECTED_REVISION"
test -z "$(git -C "$WORKTREE" status --short)"
ACTUAL_REVISION="$(git -C "$WORKTREE" rev-parse HEAD)"
if [[ "$ACTUAL_REVISION" != "$EXPECTED_REVISION" ]]; then
  echo "Corpus revision drift: $ACTUAL_REVISION" >&2
  exit 3
fi

export BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET"
export BENCHMARK_KNOWLEDGE_PROVIDER="solr-knowledge"
export BENCHMARK_DIAGNOSTIC_WINDOW="$DIAGNOSTIC_WINDOW"
export BENCHMARK_SOLR_RETRIEVAL_MODE="lexical"
export SOLR_URL="${SOLR_URL:-http://localhost:8983/solr}"
export SOLR_COLLECTION="${SOLR_COLLECTION:-agentsorch-knowledge}"
export AGENTSORCH_HOME="$AGENTSORCH_HOME_ISOLATED"
export PYTHONPATH="$AGENTSORCH_ROOT/src:$NATIVE_ROOT"

"$PYTHON_BIN" - "$BENCHMARK_ROOT/config" "$TEMP_CONFIG" "$WORKTREE" <<'PY'
from __future__ import annotations

import sys
from pathlib import Path

from harness import (
    assert_native_defaults,
    configure_solr_retrieval_arm,
    create_temporary_benchmark_config,
    load_native_config,
)

source_dir = Path(sys.argv[1])
target_dir = Path(sys.argv[2])
workspace = Path(sys.argv[3])
config_path = create_temporary_benchmark_config(source_dir, target_dir)
configure_solr_retrieval_arm(
    config_path,
    mode="lexical",
    embedding_provider="ollama",
    embedding_model="embeddinggemma",
)
assert_native_defaults()
config = load_native_config(workspace, target_dir)
settings = config.context_providers["solr-knowledge"].settings
retrieval = settings.get("retrieval")
if not isinstance(retrieval, dict):
    raise SystemExit("Solr retrieval arm lacks neutral retrieval config")
dense = retrieval.get("dense")
hybrid = retrieval.get("hybrid")
if not isinstance(dense, dict) or not isinstance(hybrid, dict):
    raise SystemExit("Solr retrieval arm has invalid dense/hybrid config")
if dense.get("enabled") is True or hybrid.get("enabled") is True:
    raise SystemExit("006 infrastructure smoke must remain lexical")
PY

"$PYTHON_BIN" -m agentsorch.solr_cli bootstrap
"$PYTHON_BIN" -m agentsorch.solr_cli rebuild \
  --workspace "$WORKTREE" \
  --repository "$REPOSITORY_ID" \
  --revision "$EXPECTED_REVISION" \
  --config-dir "$TEMP_CONFIG" \
  --context-provider solr-knowledge \
  >"$SOLR_INDEX_RESULT"

"$PYTHON_BIN" - \
  "$SOLR_INDEX_RESULT" \
  "$EXPECTED_REVISION" \
  "$EXPECTED_CORPUS_CHECKSUM" \
  "$EXPECTED_PROJECTION_FINGERPRINT" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
snapshot = payload.get("snapshot")
if not isinstance(snapshot, dict):
    raise SystemExit("Solr rebuild artifact lacks snapshot")
expected = {
    "snapshot_revision": sys.argv[2],
    "corpus_checksum": sys.argv[3],
    "projection_version": "3",
    "projection_fingerprint": sys.argv[4],
    "snapshot_status": "ready",
}
for key, expected_value in expected.items():
    if snapshot.get(key) != expected_value:
        raise SystemExit(
            f"frozen Solr snapshot drift: {key}={snapshot.get(key)!r}, "
            f"expected {expected_value!r}"
        )
for key in (
    "embedding_provider",
    "embedding_model",
    "vector_dimensions",
    "embedding_serializer_mode",
    "embedding_serializer_version",
    "embedding_serializer_fingerprint",
):
    if snapshot.get(key) is not None:
        raise SystemExit(f"lexical Solr arm leaked vector snapshot identity: {key}")
PY

mkdir -p "$RUN_OUTPUT"
"$PYTHON_BIN" "$NATIVE_ROOT/run.py" \
  --workspace "$WORKTREE" \
  --agentsorch-root "$AGENTSORCH_ROOT" \
  --config-dir "$TEMP_CONFIG" \
  --demand "$BENCHMARK_ROOT/demand.txt" \
  --fixture "$NATIVE_ROOT/context-needs.json" \
  --repository "$REPOSITORY_ID" \
  --solr-index "$SOLR_INDEX_RESULT" \
  --output-dir "$RUN_OUTPUT" \
  --candidate-budget "$CANDIDATE_BUDGET"

mkdir -p "$OUTPUT_DIR"
cp "$RUN_OUTPUT/execution.json" "$OUTPUT_DIR/execution.json"
cp "$SOLR_INDEX_RESULT" "$OUTPUT_DIR/solr-index.json"
"$PYTHON_BIN" - "$OUTPUT_DIR/retrieval-arm.json" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

payload = {
    "backend": "solr",
    "retrieval_mode": "lexical",
    "dense_enabled": False,
    "hybrid_enabled": False,
    "fusion_strategy": None,
    "embedding_provider": None,
    "embedding_model": None,
}
Path(sys.argv[1]).write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
PY

"$PYTHON_BIN" - "$OUTPUT_DIR/execution.json" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(payload["run_id"])
PY
