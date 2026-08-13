#!/usr/bin/env bash
set -euo pipefail

BENCHMARK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"
NEUROTRACK_REPOSITORY="${NEUROTRACK_REPOSITORY:-/home/alangomes/projetos/GitHub/NeuroTrack_MS}"
BASELINE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["baseline"])' "$BENCHMARK_ROOT/ground-truth.json")"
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
PYTHONPATH="$AGENTSORCH_ROOT/src" "$AGENTSORCH_ROOT/.venv/bin/python" -m agentsorch.cli \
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
python3 "$BENCHMARK_ROOT/validate.py" "$ARTIFACT_DIR"
echo "$ARTIFACT_DIR"
