#!/usr/bin/env bash
set -euo pipefail

NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export BENCHMARK_QDRANT_RETRIEVAL_MODE=hybrid
export QDRANT_ARTIFACT_SUFFIX="${QDRANT_ARTIFACT_SUFFIX:-qdrant-hybrid}"
exec bash "$NATIVE_ROOT/run-qdrant.sh" "$@"
