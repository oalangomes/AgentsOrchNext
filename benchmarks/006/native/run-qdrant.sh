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
QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
QDRANT_COLLECTION="${QDRANT_COLLECTION:-agentsorch-vector}"
OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434}"
QDRANT_EMBEDDING_MODEL="${QDRANT_EMBEDDING_MODEL:-embeddinggemma}"
QDRANT_EMBEDDING_SERIALIZER_MODE="${QDRANT_EMBEDDING_SERIALIZER_MODE:-projection-v3}"
QDRANT_RETRIEVAL_MODE="${BENCHMARK_QDRANT_RETRIEVAL_MODE:-dense}"
QDRANT_ARTIFACT_SUFFIX="${QDRANT_ARTIFACT_SUFFIX:-qdrant-vector}"
DIAGNOSTIC_WINDOW="${BENCHMARK_DIAGNOSTIC_WINDOW:-200}"

usage() {
  echo "usage: bash benchmarks/006/native/run-qdrant.sh NEUROTRACK_REPOSITORY [PYTHON] [80]" >&2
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
case "$QDRANT_RETRIEVAL_MODE" in
  dense|hybrid) ;;
  *)
    echo "Unsupported BENCHMARK_QDRANT_RETRIEVAL_MODE: $QDRANT_RETRIEVAL_MODE" >&2
    exit 2
    ;;
esac
case "$QDRANT_EMBEDDING_SERIALIZER_MODE" in
  raw|path-content|structural|projection-v3) ;;
  *)
    echo "Invalid Qdrant embedding serializer mode: $QDRANT_EMBEDDING_SERIALIZER_MODE" >&2
    exit 2
    ;;
esac
if [[ ! "$QDRANT_ARTIFACT_SUFFIX" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
  echo "Invalid Qdrant artifact suffix: $QDRANT_ARTIFACT_SUFFIX" >&2
  exit 2
fi

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
TEMP_CONFIG="$WORKTREE_PARENT/config"
VECTOR_INDEX_RESULT="$WORKTREE_PARENT/qdrant-vector-index.json"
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

export BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET"
export BENCHMARK_KNOWLEDGE_PROVIDER="solr-knowledge"
export BENCHMARK_DIAGNOSTIC_WINDOW="$DIAGNOSTIC_WINDOW"
export QDRANT_URL
export QDRANT_COLLECTION
export OLLAMA_URL
export QDRANT_EMBEDDING_MODEL
export QDRANT_EMBEDDING_SERIALIZER_MODE
export QDRANT_RETRIEVAL_MODE
export AGENTSORCH_HOME="$AGENTSORCH_HOME_ISOLATED"
export PYTHONPATH="$AGENTSORCH_ROOT/src:$NATIVE_ROOT"

"$AGENTSORCH_PYTHON" - "$BENCHMARK_ROOT/config" "$TEMP_CONFIG" "$WORKTREE" <<'PY'
from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

from harness import (
    assert_native_defaults,
    create_temporary_benchmark_config,
    load_native_config,
)

source_dir = Path(sys.argv[1])
target_dir = Path(sys.argv[2])
workspace = Path(sys.argv[3])
target = create_temporary_benchmark_config(source_dir, target_dir)

payload = yaml.safe_load(target.read_text(encoding="utf-8"))
provider = payload["context_providers"]["solr-knowledge"]
settings = provider["settings"]
settings["backend"] = "qdrant-vector"
settings["backend_settings"] = {
    "url": os.environ["QDRANT_URL"],
    "collection": os.environ["QDRANT_COLLECTION"],
    "projection_version": "3",
    "embedding_serializer_mode": os.environ[
        "QDRANT_EMBEDDING_SERIALIZER_MODE"
    ],
    "embedding_url": os.environ["OLLAMA_URL"],
    "embedding_model": os.environ["QDRANT_EMBEDDING_MODEL"],
    "diagnostic_candidate_window": int(os.environ["BENCHMARK_DIAGNOSTIC_WINDOW"]),
}
mode = os.environ["QDRANT_RETRIEVAL_MODE"]
settings["retrieval"] = {
    "dense": {
        "enabled": True,
        "embedding": {
            "provider": "ollama",
            "model": os.environ["QDRANT_EMBEDDING_MODEL"],
        },
    },
    "hybrid": {
        "enabled": mode == "hybrid",
        "strategy": "rrf",
    },
}
target.write_text(
    yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
    encoding="utf-8",
)

assert_native_defaults()
config = load_native_config(workspace, target_dir)
configured = config.context_providers["solr-knowledge"].settings
if configured.get("backend") != "qdrant-vector":
    raise SystemExit("Benchmark 006 Qdrant backend substitution did not apply")
retrieval = configured.get("retrieval")
if not isinstance(retrieval, dict):
    raise SystemExit("Benchmark 006 Qdrant retrieval block did not apply")
if bool(retrieval["hybrid"]["enabled"]) != (mode == "hybrid"):
    raise SystemExit("Benchmark 006 Qdrant retrieval mode drift")
PY

"$AGENTSORCH_PYTHON" -m agentsorch.qdrant_cli bootstrap
"$AGENTSORCH_PYTHON" -m agentsorch.qdrant_cli rebuild \
  --workspace "$WORKTREE" \
  --repository "$REPOSITORY_ID" \
  --revision "$EXPECTED_REVISION" \
  >"$VECTOR_INDEX_RESULT"

"$AGENTSORCH_PYTHON" - \
  "$VECTOR_INDEX_RESULT" \
  "$EXPECTED_REVISION" \
  "$EXPECTED_CORPUS_CHECKSUM" \
  "$EXPECTED_PROJECTION_FINGERPRINT" \
  "$QDRANT_EMBEDDING_MODEL" \
  "$QDRANT_EMBEDDING_SERIALIZER_MODE" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

from agentsorch.knowledge.backends.qdrant_vector import (
    VECTOR_EMBEDDING_SERIALIZATION_VERSION,
    vector_embedding_serializer_fingerprint,
)
from agentsorch.knowledge.qdrant_sparse import (
    SPARSE_ANALYZER_FINGERPRINT,
    SPARSE_ANALYZER_VERSION,
    SPARSE_MODIFIER,
    SPARSE_VECTOR_NAME,
)

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
snapshot = payload.get("snapshot")
if not isinstance(snapshot, dict):
    raise SystemExit("Qdrant vector rebuild artifact lacks snapshot")
expected = {
    "snapshot_revision": sys.argv[2],
    "corpus_checksum": sys.argv[3],
    "projection_version": "3",
    "projection_fingerprint": sys.argv[4],
    "embedding_provider": "ollama",
    "embedding_model": sys.argv[5],
    "embedding_serializer_mode": sys.argv[6],
    "embedding_serializer_version": VECTOR_EMBEDDING_SERIALIZATION_VERSION,
    "embedding_serializer_fingerprint": vector_embedding_serializer_fingerprint(
        sys.argv[6]
    ),
    "sparse_vector_name": SPARSE_VECTOR_NAME,
    "sparse_analyzer_version": SPARSE_ANALYZER_VERSION,
    "sparse_analyzer_fingerprint": SPARSE_ANALYZER_FINGERPRINT,
    "sparse_modifier": SPARSE_MODIFIER,
    "snapshot_status": "ready",
}
for key, value in expected.items():
    if snapshot.get(key) != value:
        raise SystemExit(
            f"frozen Qdrant vector snapshot drift: {key}={snapshot.get(key)!r}, "
            f"expected {value!r}"
        )
if int(snapshot.get("vector_dimensions", 0)) <= 0:
    raise SystemExit("Qdrant vector snapshot has no valid vector dimensions")
PY

mkdir -p "$RUN_OUTPUT"

# run.py/harness retain the historical --solr-index argument name. The file is
# only a frozen snapshot-contract artifact. Retrieval itself is qdrant-vector.
"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/run.py" \
  --workspace "$WORKTREE" \
  --agentsorch-root "$AGENTSORCH_ROOT" \
  --config-dir "$TEMP_CONFIG" \
  --demand "$BENCHMARK_ROOT/demand.txt" \
  --fixture "$NATIVE_ROOT/context-needs.json" \
  --repository "$REPOSITORY_ID" \
  --solr-index "$VECTOR_INDEX_RESULT" \
  --output-dir "$RUN_OUTPUT" \
  --candidate-budget "$CANDIDATE_BUDGET"

RUN_ID="$("$AGENTSORCH_PYTHON" -c \
  'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])' \
  "$RUN_OUTPUT/execution.json")"
ARTIFACT_DIR="$NATIVE_ROOT/artifacts/$RUN_ID-$QDRANT_ARTIFACT_SUFFIX"
mkdir -p "$ARTIFACT_DIR"
cp "$RUN_OUTPUT/execution.json" "$ARTIFACT_DIR/execution.json"
cp "$VECTOR_INDEX_RESULT" "$ARTIFACT_DIR/qdrant-vector-index.json"

"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/validate.py" \
  "$ARTIFACT_DIR/execution.json" \
  "$BENCHMARK_ROOT/ground-truth.json" \
  --output "$ARTIFACT_DIR/validation.json"

echo "$ARTIFACT_DIR"
