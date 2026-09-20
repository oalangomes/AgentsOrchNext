#!/usr/bin/env bash
set -euo pipefail

NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCHMARK_ROOT="$(cd "$NATIVE_ROOT/.." && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"

EXPECTED_REVISION="74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_CORPUS_CHECKSUM="f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4"
EXPECTED_PROJECTION_FINGERPRINT="sha256:e20b32f6bca90b407f04f9c63e6f5de35aac4672bd3254d2cca411e0cea3f7ec"
EXPECTED_K=80
REPOSITORY_ID="${BENCHMARK_REPOSITORY_ID:-oalangomes/NeuroTrack_MS}"
OPENSEARCH_URL="${OPENSEARCH_URL:-http://localhost:9200}"
OPENSEARCH_INDEX="${OPENSEARCH_INDEX:-agentsorch-knowledge}"
DIAGNOSTIC_WINDOW="${BENCHMARK_DIAGNOSTIC_WINDOW:-200}"
RETRIEVAL_MODE="${BENCHMARK_OPENSEARCH_RETRIEVAL_MODE:-}"
EMBEDDING_PROVIDER="${BENCHMARK_EMBEDDING_PROVIDER:-ollama}"
EMBEDDING_MODEL="${BENCHMARK_EMBEDDING_MODEL:-embeddinggemma}"

usage() {
  echo "usage: bash benchmarks/006/native/run-opensearch.sh NEUROTRACK_REPOSITORY [PYTHON] [80]" >&2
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
case "$RETRIEVAL_MODE" in
  ""|lexical|dense|hybrid) ;;
  *)
    echo "Unsupported BENCHMARK_OPENSEARCH_RETRIEVAL_MODE: $RETRIEVAL_MODE" >&2
    exit 2
    ;;
esac

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
TEMP_CONFIG="$WORKTREE_PARENT/config"
INDEX_RESULT="$WORKTREE_PARENT/opensearch-index.json"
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
# Keep the frozen provider/config shape and substitute only its backend.
export SOLR_URL="$OPENSEARCH_URL"
export SOLR_COLLECTION="$OPENSEARCH_INDEX"
export OPENSEARCH_URL
export OPENSEARCH_INDEX
export BENCHMARK_OPENSEARCH_RETRIEVAL_MODE="$RETRIEVAL_MODE"
export BENCHMARK_EMBEDDING_PROVIDER="$EMBEDDING_PROVIDER"
export BENCHMARK_EMBEDDING_MODEL="$EMBEDDING_MODEL"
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
    configure_solr_retrieval_arm,
    create_temporary_benchmark_config,
    load_native_config,
)

source_dir = Path(sys.argv[1])
target_dir = Path(sys.argv[2])
workspace = Path(sys.argv[3])
target = create_temporary_benchmark_config(source_dir, target_dir)
payload = yaml.safe_load(target.read_text(encoding="utf-8"))
provider = payload["context_providers"]["solr-knowledge"]
provider["settings"]["backend"] = "opensearch"
target.write_text(
    yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
    encoding="utf-8",
)
mode = os.environ.get("BENCHMARK_OPENSEARCH_RETRIEVAL_MODE", "").strip()
if mode:
    configure_solr_retrieval_arm(
        target,
        mode=mode,
        embedding_provider=os.environ["BENCHMARK_EMBEDDING_PROVIDER"],
        embedding_model=os.environ["BENCHMARK_EMBEDDING_MODEL"],
    )
assert_native_defaults()
config = load_native_config(workspace, target_dir)
settings = config.context_providers["solr-knowledge"].settings
if settings.get("backend") != "opensearch":
    raise SystemExit("Benchmark 006 OpenSearch backend substitution did not apply")
if mode:
    retrieval = settings.get("retrieval")
    if not isinstance(retrieval, dict):
        raise SystemExit("OpenSearch retrieval arm lacks neutral retrieval config")
    dense = retrieval.get("dense")
    hybrid = retrieval.get("hybrid")
    if not isinstance(dense, dict) or not isinstance(hybrid, dict):
        raise SystemExit("OpenSearch retrieval arm has invalid dense/hybrid config")
    actual_mode = (
        "hybrid"
        if hybrid.get("enabled") is True
        else "dense"
        if dense.get("enabled") is True
        else "lexical"
    )
    if actual_mode != mode:
        raise SystemExit(
            f"OpenSearch retrieval mode drift: {actual_mode!r}, expected {mode!r}"
        )
PY

"$AGENTSORCH_PYTHON" -m agentsorch.opensearch_cli bootstrap
REBUILD_ARGS=(
  --workspace "$WORKTREE"
  --repository "$REPOSITORY_ID"
  --revision "$EXPECTED_REVISION"
)
if [[ -n "$RETRIEVAL_MODE" ]]; then
  REBUILD_ARGS+=(
    --config-dir "$TEMP_CONFIG"
    --context-provider solr-knowledge
  )
fi
"$AGENTSORCH_PYTHON" -m agentsorch.opensearch_cli rebuild "${REBUILD_ARGS[@]}" >"$INDEX_RESULT"

"$AGENTSORCH_PYTHON" -   "$INDEX_RESULT"   "$EXPECTED_REVISION"   "$EXPECTED_CORPUS_CHECKSUM"   "$EXPECTED_PROJECTION_FINGERPRINT"   "$RETRIEVAL_MODE"   "$EMBEDDING_PROVIDER"   "$EMBEDDING_MODEL" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

from agentsorch.knowledge.embedding import (
    VECTOR_EMBEDDING_SERIALIZATION_VERSION,
    vector_embedding_serializer_fingerprint,
)

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
snapshot = payload.get("snapshot")
if not isinstance(snapshot, dict):
    raise SystemExit("OpenSearch rebuild artifact lacks snapshot")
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
            f"frozen OpenSearch snapshot drift: {key}={snapshot.get(key)!r}, "
            f"expected {value!r}"
        )

mode = sys.argv[5]
if mode in {"dense", "hybrid"}:
    vector_expected = {
        "embedding_provider": sys.argv[6],
        "embedding_model": sys.argv[7],
        "vector_dimensions": 768,
        "embedding_serializer_mode": "projection-v3",
        "embedding_serializer_version": VECTOR_EMBEDDING_SERIALIZATION_VERSION,
        "embedding_serializer_fingerprint": vector_embedding_serializer_fingerprint(),
    }
    for key, value in vector_expected.items():
        if snapshot.get(key) != value:
            raise SystemExit(
                f"OpenSearch vector snapshot drift: {key}={snapshot.get(key)!r}, "
                f"expected {value!r}"
            )
elif mode == "lexical":
    forbidden = (
        "embedding_provider",
        "embedding_model",
        "vector_dimensions",
        "embedding_serializer_mode",
        "embedding_serializer_version",
        "embedding_serializer_fingerprint",
    )
    leaked = [key for key in forbidden if snapshot.get(key) is not None]
    if leaked:
        raise SystemExit(
            f"lexical OpenSearch arm leaked vector snapshot identity: {leaked!r}"
        )
PY

mkdir -p "$RUN_OUTPUT"
"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/run.py"   --workspace "$WORKTREE"   --agentsorch-root "$AGENTSORCH_ROOT"   --config-dir "$TEMP_CONFIG"   --demand "$BENCHMARK_ROOT/demand.txt"   --fixture "$NATIVE_ROOT/context-needs.json"   --repository "$REPOSITORY_ID"   --solr-index "$INDEX_RESULT"   --output-dir "$RUN_OUTPUT"   --candidate-budget "$CANDIDATE_BUDGET"

RUN_ID="$("$AGENTSORCH_PYTHON" -c   'import json,sys; print(json.load(open(sys.argv[1]))["run_id"])'   "$RUN_OUTPUT/execution.json")"
ARTIFACT_DIR="$NATIVE_ROOT/artifacts/$RUN_ID-opensearch"
mkdir -p "$ARTIFACT_DIR"
cp "$RUN_OUTPUT/execution.json" "$ARTIFACT_DIR/execution.json"
cp "$INDEX_RESULT" "$ARTIFACT_DIR/opensearch-index.json"
"$AGENTSORCH_PYTHON" -   "$ARTIFACT_DIR/retrieval-arm.json"   "$RETRIEVAL_MODE"   "$EMBEDDING_PROVIDER"   "$EMBEDDING_MODEL" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

mode = sys.argv[2] or "legacy-lexical"
payload = {
    "backend": "opensearch",
    "retrieval_mode": mode,
    "dense_enabled": mode in {"dense", "hybrid"},
    "hybrid_enabled": mode == "hybrid",
    "fusion_strategy": "rrf" if mode == "hybrid" else None,
    "embedding_provider": sys.argv[3] if mode in {"dense", "hybrid"} else None,
    "embedding_model": sys.argv[4] if mode in {"dense", "hybrid"} else None,
}
Path(sys.argv[1]).write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
PY

"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/validate.py"   "$ARTIFACT_DIR/execution.json"   "$BENCHMARK_ROOT/ground-truth.json"   --output "$ARTIFACT_DIR/validation.json"

echo "$ARTIFACT_DIR"
