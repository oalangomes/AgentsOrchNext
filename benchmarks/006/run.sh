#!/usr/bin/env bash
set -euo pipefail

BENCHMARK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"
NEUROTRACK_REPOSITORY="${1:-${NEUROTRACK_REPOSITORY:-}}"
AGENTSORCH_PYTHON="${2:-${AGENTSORCH_PYTHON:-$AGENTSORCH_ROOT/.venv/bin/python}}"
CANDIDATE_BUDGET="${3:-${BENCHMARK_CANDIDATE_BUDGET:-80}}"
if [[ -z "$NEUROTRACK_REPOSITORY" || ! -d "$NEUROTRACK_REPOSITORY/.git" ]]; then
  echo "usage: bash benchmarks/006/run.sh NEUROTRACK_REPOSITORY [PYTHON] [CANDIDATE_BUDGET]" >&2
  exit 2
fi
if [[ ! "$CANDIDATE_BUDGET" =~ ^[1-9][0-9]*$ ]]; then
  echo "Candidate budget must be a positive integer: $CANDIDATE_BUDGET" >&2
  exit 2
fi
if [[ ! -x "$AGENTSORCH_PYTHON" ]]; then
  echo "Python executable not found: $AGENTSORCH_PYTHON" >&2
  exit 2
fi
BASELINE="$("$AGENTSORCH_PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["baseline"])' "$BENCHMARK_ROOT/ground-truth.json")"
WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"

cleanup() {
  git -C "$NEUROTRACK_REPOSITORY" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  rmdir "$WORKTREE_PARENT" >/dev/null 2>&1 || true
}
trap cleanup EXIT

git -C "$NEUROTRACK_REPOSITORY" worktree add --detach "$WORKTREE" "$BASELINE"
test -z "$(git -C "$WORKTREE" status --short)"

REQUEST_TEXT="$(<"$BENCHMARK_ROOT/demand.txt")"
BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET" \
PYTHONPATH="$AGENTSORCH_ROOT/src" "$AGENTSORCH_PYTHON" -m agentsorch.cli \
  -C "$WORKTREE" \
  --config-dir "$BENCHMARK_ROOT/config" \
  ask "$REQUEST_TEXT" \
  --profile developer \
  --executor codex \
  --reasoning-effort medium \
  --max-context-tokens 24000 \
  --sandbox workspace-write \
  --timeout-seconds 900 \
  --dry-run

RUN_DIR="$(find "$WORKTREE/.agentsorch/runs" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -nr | head -n1 | cut -d' ' -f2-)"
ARTIFACT_DIR="$BENCHMARK_ROOT/artifacts/$(basename "$RUN_DIR")"
mkdir -p "$BENCHMARK_ROOT/artifacts"
cp -a "$RUN_DIR" "$ARTIFACT_DIR"
"$AGENTSORCH_PYTHON" "$BENCHMARK_ROOT/validate.py" "$ARTIFACT_DIR"
echo "$ARTIFACT_DIR"
