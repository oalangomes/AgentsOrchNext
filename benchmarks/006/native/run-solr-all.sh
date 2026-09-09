#!/usr/bin/env bash
set -euo pipefail
NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$NATIVE_ROOT/../../.." && pwd)"
CORPUS="${1:-}"
PYTHON="${2:-$ROOT/.venv/bin/python}"
[[ -n "$CORPUS" ]] || { echo "usage: bash benchmarks/006/native/run-solr-all.sh NEUROTRACK_REPOSITORY [PYTHON]" >&2; exit 2; }
LEXICAL="$(bash "$NATIVE_ROOT/run-solr-lexical.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
DENSE="$(bash "$NATIVE_ROOT/run-solr-dense.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
HYBRID="$(bash "$NATIVE_ROOT/run-solr-hybrid.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
printf 'lexical=%s\ndense=%s\nhybrid=%s\n' "$LEXICAL" "$DENSE" "$HYBRID"
