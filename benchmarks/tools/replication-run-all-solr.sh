#!/usr/bin/env bash
set -euo pipefail
BENCHMARK_DIR="${1:-}"
CORPUS_REPOSITORY="${2:-}"
if [[ -z "$BENCHMARK_DIR" || -z "$CORPUS_REPOSITORY" ]]; then
  echo "usage: bash benchmarks/tools/replication-run-all-solr.sh BENCHMARK_DIR CORPUS_REPOSITORY [PYTHON]" >&2
  exit 2
fi
BENCHMARK_DIR="$(cd "$BENCHMARK_DIR" && pwd)"
ROOT="$(cd "$BENCHMARK_DIR/../.." && pwd)"
source "$ROOT/benchmarks/tools/replication-env.sh"
PYTHON="$(benchmark_resolve_python "$ROOT" "${3:-}")" || exit 2
if ! benchmark_is_git_worktree "$CORPUS_REPOSITORY"; then
  echo "Corpus path is not a Git worktree: $CORPUS_REPOSITORY" >&2
  exit 2
fi
LEXICAL="$(bash "$ROOT/benchmarks/tools/replication-run.sh" "$BENCHMARK_DIR" "$CORPUS_REPOSITORY" lexical "$PYTHON" | tail -n 1)"
DENSE="$(bash "$ROOT/benchmarks/tools/replication-run.sh" "$BENCHMARK_DIR" "$CORPUS_REPOSITORY" dense "$PYTHON" | tail -n 1)"
HYBRID="$(bash "$ROOT/benchmarks/tools/replication-run.sh" "$BENCHMARK_DIR" "$CORPUS_REPOSITORY" hybrid "$PYTHON" | tail -n 1)"
"$PYTHON" "$ROOT/benchmarks/tools/replication-compare.py" "$BENCHMARK_DIR" "$LEXICAL" "$DENSE" "$HYBRID"
printf 'lexical=%s\ndense=%s\nhybrid=%s\ncomparison=%s\n' "$LEXICAL" "$DENSE" "$HYBRID" "$BENCHMARK_DIR/comparison.json"
