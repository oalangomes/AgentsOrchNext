#!/usr/bin/env bash
set -euo pipefail

NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export BENCHMARK_OPENSEARCH_RETRIEVAL_MODE=lexical
exec bash "$NATIVE_ROOT/run-opensearch.sh" "$@"
