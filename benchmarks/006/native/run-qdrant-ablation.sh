#!/usr/bin/env bash
set -euo pipefail

NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCHMARK_ROOT="$(cd "$NATIVE_ROOT/.." && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"

usage() {
  echo "usage: bash benchmarks/006/native/run-qdrant-ablation.sh NEUROTRACK_REPOSITORY MODE" >&2
  echo "MODE must be exactly one of: raw, path-content, structural, projection-v3" >&2
}

if [[ "$#" -ne 2 ]]; then
  usage
  exit 2
fi

NEUROTRACK_REPOSITORY="$1"
MODE="$2"

case "$MODE" in
  raw|path-content|structural|projection-v3) ;;
  *)
    echo "Invalid ablation mode: $MODE" >&2
    usage
    exit 2
    ;;
esac

AGENTSORCH_PYTHON="${AGENTSORCH_PYTHON:-$AGENTSORCH_ROOT/.venv/bin/python}"
QDRANT_COLLECTION_BASE="${QDRANT_ABLATION_COLLECTION_BASE:-agentsorch-vector-ablation}"
export QDRANT_COLLECTION="${QDRANT_COLLECTION_BASE}-${MODE}"
export QDRANT_EMBEDDING_SERIALIZER_MODE="$MODE"
export QDRANT_ARTIFACT_SUFFIX="qdrant-ablation-${MODE}"

RUN_LOG="$(mktemp)"
cleanup() {
  rm -f "$RUN_LOG"
}
trap cleanup EXIT

bash "$NATIVE_ROOT/run-qdrant.sh" \
  "$NEUROTRACK_REPOSITORY" \
  "$AGENTSORCH_PYTHON" \
  80 | tee "$RUN_LOG"

ARTIFACT_DIR="$(tail -n 1 "$RUN_LOG")"
if [[ ! -d "$ARTIFACT_DIR" ]]; then
  echo "Qdrant ablation artifact directory was not produced: $ARTIFACT_DIR" >&2
  exit 3
fi

"$AGENTSORCH_PYTHON" "$NATIVE_ROOT/ablation_metrics.py" \
  "$ARTIFACT_DIR/execution.json" \
  "$BENCHMARK_ROOT/ground-truth.json" \
  "$MODE" \
  --output "$ARTIFACT_DIR/ablation-retrieval.json"

echo "$ARTIFACT_DIR"
