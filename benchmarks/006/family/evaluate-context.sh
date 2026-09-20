#!/usr/bin/env bash
set -euo pipefail

FAMILY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$FAMILY_ROOT/../../.." && pwd)"
ARTIFACT_DIR="${1:?artifact directory is required}"
SCENARIO="${2:?benchmark scenario id is required}"
PYTHON="${3:?python executable is required}"
BENCHMARK_ID="${4:-006-family-context-north-star}"
REPOSITORY_SHA="${AGENTSORCH_BENCHMARK_REPOSITORY_SHA:-$(git -C "$REPO_ROOT" rev-parse HEAD)}"

# Evaluator-only boundary: this script is invoked only after runtime execution and
# frozen artifact validation have completed. Ground Truth never enters run.py.
args=(
  --execution "$ARTIFACT_DIR/execution.json"
  --annotations "$FAMILY_ROOT/ground-truth.json"
  --scenario "$SCENARIO"
  --benchmark-id "$BENCHMARK_ID"
  --retrieval-arm "$ARTIFACT_DIR/retrieval-arm.json"
  --output "$ARTIFACT_DIR/context-evaluation.json"
  --repository-sha "$REPOSITORY_SHA"
)

if [[ -n "${AGENTSORCH_BENCHMARK_EXECUTION_IDENTITY:-}" ]]; then
  args+=(--execution-identity "$AGENTSORCH_BENCHMARK_EXECUTION_IDENTITY")
fi
if [[ -n "${AGENTSORCH_BENCHMARK_MANIFEST_FINGERPRINT:-}" ]]; then
  args+=(--manifest-fingerprint "$AGENTSORCH_BENCHMARK_MANIFEST_FINGERPRINT")
fi

(
  cd "$REPO_ROOT"
  "$PYTHON" -m benchmarks.evaluation.native_execution "${args[@]}"
)
