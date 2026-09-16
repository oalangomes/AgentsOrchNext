#!/usr/bin/env bash
set -euo pipefail

FAMILY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORPUS="${1:?corpus path is required}"
PYTHON="${2:?python executable is required}"
BUDGET="${3:?candidate budget is required}"
SCENARIO="${4:?benchmark scenario id is required}"

export BENCHMARK_SOLR_RETRIEVAL_MODE=lexical
exec "$PYTHON" "$FAMILY_ROOT/run.py" \
  --scenario "$SCENARIO" \
  --corpus "$CORPUS" \
  --python "$PYTHON" \
  --candidate-budget "$BUDGET"
