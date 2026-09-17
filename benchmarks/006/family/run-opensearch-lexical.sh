#!/usr/bin/env bash
set -euo pipefail
FAMILY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORPUS="${1:?corpus path is required}"
PYTHON="${2:?python executable is required}"
BUDGET="${3:?candidate budget is required}"
SCENARIO="${4:?benchmark scenario id is required}"
export BENCHMARK_OPENSEARCH_RETRIEVAL_MODE=lexical
log_file="$(mktemp)"
trap 'rm -f "$log_file"' EXIT
"$PYTHON" "$FAMILY_ROOT/run-backend.py" --backend opensearch --scenario "$SCENARIO" --corpus "$CORPUS" --python "$PYTHON" --candidate-budget "$BUDGET" | tee "$log_file"
artifact_dir="$(tail -n 1 "$log_file")"
"$PYTHON" "$FAMILY_ROOT/validate.py" "$artifact_dir/execution.json" "$FAMILY_ROOT/ground-truth.json" --scenario "$SCENARIO" --output "$artifact_dir/validation.json"
"$PYTHON" "$FAMILY_ROOT/check_artifact.py" "$artifact_dir" --scenario "$SCENARIO" --retrieval-mode lexical --backend opensearch
bash "$FAMILY_ROOT/evaluate-context.sh" "$artifact_dir" "$SCENARIO" "$PYTHON"
echo "$artifact_dir"
