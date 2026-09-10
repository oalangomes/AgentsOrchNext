#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/benchmarks/tools/replication-env.sh"
PYTHON="$(benchmark_resolve_python "$ROOT" "${3:-}")" || exit 2
exec "$PYTHON" "$ROOT/benchmarks/119/experiment.py" freeze "${1:-}" "${2:-}"
