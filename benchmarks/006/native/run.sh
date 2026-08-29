#!/usr/bin/env bash
set -euo pipefail

NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCHMARK_ROOT="$(cd "$NATIVE_ROOT/.." && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"

EXPECTED_REVISION="74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_CORPUS_CHECKSUM="f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4"
EXPECTED_PROJECTION_FINGERPRINT="sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462"
EXPECTED_K=80
REPOSITORY_ID="${BENCHMARK_REPOSITORY_ID:-oalangomes/NeuroTrack_MS}"
SOLR_URL="${SOLR_URL:-http://localhost:8983/solr}"
SOLR_COLLECTION="${SOLR_COLLECTION:-agentsorch-knowledge}"
DIAGNOSTIC_WINDOW="${BENCHMARK_DIAGNOSTIC_WINDOW:-200}"

usage() {
  echo "usage: bash benchmarks/006/native/run.sh NEUROTRACK_REPOSITORY [PYTHON] [80]" >&2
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
  echo "Benchmark 006 native max_candidates_per_provider is frozen at 80" >&2
  exit 2
fi

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
TEMP_CONFIG="$WORKTREE_PARENT/config"
SOLR_INDEX_RESULT="$WORKTREE_PARENT/solr-index.json"
AGENTSORCH_HOME_ISOLATED="$WORKTREE_PARENT/agentsorch-home"
RUN_OUTPUT="$WORKTREE_PARENT/native-output"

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

mkdir -p "$TEMP_CONFIG"
"$AGENTSORCH_PYTHON" - "$BENCHMARK_ROOT/config/config.yaml" "$TEMP_CONFIG/config.yaml" <<'PY'
from __future__ import annotations

import copy
import sys
from pathlib import Path

import yaml

source = Path(sys.argv[1])
target = Path(sys.argv[2])
payload = yaml.safe_load(source.read_text(encoding="utf-8"))
if not isinstance(payload, dict):
    raise SystemExit("benchmark config must be a mapping")
expected = copy.deepcopy(payload)
backend = payload["context_providers"]["solr-knowledge"]["settings"]["backend_settings"]
if str(backend.get("projection_version")) != "2":
    raise SystemExit("tracked Arm A config no longer selects Projection v2")
backend["projection_version"] = "3"
expected["context_providers"]["solr-knowledge"]["settings"]["backend_settings"][
    "projection_version"
] = "3"
if payload != expected:
    raise SystemExit("temporary config changed more than projection_version")
target.write_text(
    yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
    encoding="utf-8",
)
PY

export BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET"
export BENCHMARK_KNOWLEDGE_PROVIDER="solr-knowledge"
export BENCHMARK_DIAGNOSTIC_WINDOW="$DIAGNOSTIC_WINDOW"
export SOLR_URL
export SOLR_COLLECTION
export AGENTSORCH_HOME="$AGENTSORCH_HOME_ISOLATED"
export PYTHONPATH="$AGENTSORCH_ROOT/src"

"$AGENTSORCH_PYTHON" -m agentsorch.solr_cli bootstrap
"$AGENTSORCH_PYTHON" -m agentsorch.solr_cli rebuild   --workspace "$WORKTREE"   --repository "$REPOSITORY_ID"   --revision "$EXPECTED_REVISION"   >"$SOLR_INDEX_RESULT"

"$AGENTSORCH_PYTHON" -   "$SOLR_INDEX_RESULT"   "$EXPECTED_REVISION"   "$EXPECTED_CORPUS_CHECKSUM"   "$EXPECTED_PROJECTION_FINGERPRINT" <<'PY'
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
for key, value in expected.items():
    if snapshot.get(key) != value:
        raise SystemExit(
            f"frozen Solr snapshot drift: {key}={snapshot.get(key)!r}, expected {value!r}"
        )
PY

mkdir -p "$RUN_OUTPUT"
"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/run.py"   --workspace "$WORKTREE"   --agentsorch-root "$AGENTSORCH_ROOT"   --config-dir "$TEMP_CONFIG"   --demand "$BENCHMARK_ROOT/demand.txt"   --fixture "$NATIVE_ROOT/context-needs.json"   --repository "$REPOSITORY_ID"   --solr-index "$SOLR_INDEX_RESULT"   --output-dir "$RUN_OUTPUT"   --candidate-budget "$CANDIDATE_BUDGET"

RUN_ID="$("$AGENTSORCH_PYTHON" -c   'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])'   "$RUN_OUTPUT/execution.json")"
ARTIFACT_DIR="$NATIVE_ROOT/artifacts/$RUN_ID"
mkdir -p "$ARTIFACT_DIR"
cp "$RUN_OUTPUT/execution.json" "$ARTIFACT_DIR/execution.json"
cp "$SOLR_INDEX_RESULT" "$ARTIFACT_DIR/solr-index.json"

# Ground truth enters only after the execution artifact is complete.
"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/validate.py"   "$ARTIFACT_DIR/execution.json"   "$BENCHMARK_ROOT/ground-truth.json"   --output "$ARTIFACT_DIR/validation.json"

echo "$ARTIFACT_DIR"
