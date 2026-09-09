#!/usr/bin/env bash
set -euo pipefail
NATIVE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$NATIVE_ROOT/../../.." && pwd)"
CORPUS="${1:-}"
source "$ROOT/benchmarks/tools/replication-env.sh"
PYTHON="$(benchmark_resolve_python "$ROOT" "${2:-}")" || exit 2
[[ -n "$CORPUS" ]] || { echo "usage: bash benchmarks/006/native/run-solr-all.sh NEUROTRACK_REPOSITORY [PYTHON]" >&2; exit 2; }
if ! benchmark_is_git_worktree "$CORPUS"; then
  echo "Corpus path is not a Git worktree: $CORPUS" >&2
  exit 2
fi
LEXICAL="$(bash "$NATIVE_ROOT/run-solr-lexical.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
DENSE="$(bash "$NATIVE_ROOT/run-solr-dense.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
HYBRID="$(bash "$NATIVE_ROOT/run-solr-hybrid.sh" "$CORPUS" "$PYTHON" 80 | tail -n 1)"
printf 'lexical=%s\ndense=%s\nhybrid=%s\n' "$LEXICAL" "$DENSE" "$HYBRID"
