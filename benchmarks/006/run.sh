#!/usr/bin/env bash
set -euo pipefail

BENCHMARK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$BENCHMARK_ROOT/../.." && pwd)"

usage() {
  echo "usage: bash benchmarks/006/run.sh [--dry-run] [--backend solr|local-semantic] NEUROTRACK_REPOSITORY [PYTHON] [CANDIDATE_BUDGET]" >&2
}

DRY_RUN=false
BACKEND="${BENCHMARK_BACKEND:-solr}"
POSITIONAL=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --backend)
      if [[ $# -lt 2 ]]; then
        usage
        exit 2
      fi
      BACKEND="$2"
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    --)
      shift
      POSITIONAL+=("$@")
      break
      ;;
    -*)
      echo "Unsupported option: $1" >&2
      usage
      exit 2
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done
set -- "${POSITIONAL[@]}"

NEUROTRACK_REPOSITORY="${1:-${NEUROTRACK_REPOSITORY:-}}"
AGENTSORCH_PYTHON="${2:-${AGENTSORCH_PYTHON:-$AGENTSORCH_ROOT/.venv/bin/python}}"
CANDIDATE_BUDGET="${3:-${BENCHMARK_CANDIDATE_BUDGET:-80}}"
DIAGNOSTIC_WINDOW="${BENCHMARK_DIAGNOSTIC_WINDOW:-200}"
SOLR_URL="${SOLR_URL:-http://localhost:8983/solr}"
SOLR_COLLECTION="${SOLR_COLLECTION:-agentsorch-knowledge}"
BENCHMARK_REPOSITORY_ID="${BENCHMARK_REPOSITORY_ID:-oalangomes/NeuroTrack_MS}"

case "$BACKEND" in
  solr)
    KNOWLEDGE_PROVIDER="solr-knowledge"
    ;;
  local-semantic)
    KNOWLEDGE_PROVIDER="local-semantic-code"
    ;;
  *)
    echo "Backend must be solr or local-semantic: $BACKEND" >&2
    exit 2
    ;;
esac

if [[ -z "$NEUROTRACK_REPOSITORY" || ! -d "$NEUROTRACK_REPOSITORY/.git" ]]; then
  usage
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
if [[ ! "$DIAGNOSTIC_WINDOW" =~ ^[1-9][0-9]*$ ]]; then
  echo "Diagnostic window must be a positive integer: $DIAGNOSTIC_WINDOW" >&2
  exit 2
fi
BASELINE="$("$AGENTSORCH_PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["baseline"])' "$BENCHMARK_ROOT/ground-truth.json")"

if [[ "$DRY_RUN" == true ]]; then
  echo "Benchmark 006 runner dry-run"
  echo "backend=$BACKEND"
  echo "knowledge_provider=$KNOWLEDGE_PROVIDER"
  echo "repository=$NEUROTRACK_REPOSITORY"
  echo "repository_id=$BENCHMARK_REPOSITORY_ID"
  echo "baseline=$BASELINE"
  echo "python=$AGENTSORCH_PYTHON"
  echo "candidate_budget=$CANDIDATE_BUDGET"
  echo "diagnostic_window=$DIAGNOSTIC_WINDOW"
  echo "solr_url=$SOLR_URL"
  echo "solr_collection=$SOLR_COLLECTION"
  echo "actions=create_detached_worktree,validate_clean_baseline"
  if [[ "$BACKEND" == solr ]]; then
    echo "actions+=solr_bootstrap,solr_full_rebuild"
  fi
  echo "actions+=agentsorch_context_dry_run,copy_artifacts,validate_ground_truth"
  echo "side_effects=none"
  exit 0
fi

WORKTREE_PARENT="$(mktemp -d)"
WORKTREE="$WORKTREE_PARENT/neurotrack"
SOLR_INDEX_RESULT="$WORKTREE_PARENT/solr-index.json"
PLAN_DIR="$WORKTREE_PARENT/plan"
ISOLATED_AGENTSORCH_HOME="$WORKTREE_PARENT/agentsorch-home"

cleanup() {
  git -C "$NEUROTRACK_REPOSITORY" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  rm -f "$SOLR_INDEX_RESULT"
  rm -f "$PLAN_DIR/demand.json" "$PLAN_DIR/plan.json"
  rmdir "$PLAN_DIR" >/dev/null 2>&1 || true
  rmdir "$WORKTREE_PARENT" >/dev/null 2>&1 || true
}
trap cleanup EXIT

git -C "$NEUROTRACK_REPOSITORY" worktree add --detach "$WORKTREE" "$BASELINE"
test -z "$(git -C "$WORKTREE" status --short)"

if [[ "$BACKEND" == solr ]]; then
  SOLR_URL="$SOLR_URL" SOLR_COLLECTION="$SOLR_COLLECTION" \
    PYTHONPATH="$AGENTSORCH_ROOT/src" \
    "$AGENTSORCH_PYTHON" -m agentsorch.solr_cli bootstrap
  SOLR_URL="$SOLR_URL" SOLR_COLLECTION="$SOLR_COLLECTION" \
    PYTHONPATH="$AGENTSORCH_ROOT/src" \
    "$AGENTSORCH_PYTHON" -m agentsorch.solr_cli rebuild \
    --workspace "$WORKTREE" \
    --repository "$BENCHMARK_REPOSITORY_ID" \
    --revision "$BASELINE" \
    >"$SOLR_INDEX_RESULT"
fi

BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET" \
BENCHMARK_DIAGNOSTIC_WINDOW="$DIAGNOSTIC_WINDOW" \
BENCHMARK_KNOWLEDGE_PROVIDER="$KNOWLEDGE_PROVIDER" \
SOLR_URL="$SOLR_URL" \
SOLR_COLLECTION="$SOLR_COLLECTION" \
AGENTSORCH_HOME="$ISOLATED_AGENTSORCH_HOME" \
PYTHONPATH="$AGENTSORCH_ROOT/src" "$AGENTSORCH_PYTHON" "$BENCHMARK_ROOT/prepare.py" \
  --workspace "$WORKTREE" \
  --config-dir "$BENCHMARK_ROOT/config" \
  --request "$BENCHMARK_ROOT/demand.txt" \
  --repository "$BENCHMARK_REPOSITORY_ID" \
  --output-dir "$PLAN_DIR"

BENCHMARK_CANDIDATE_BUDGET="$CANDIDATE_BUDGET" \
BENCHMARK_DIAGNOSTIC_WINDOW="$DIAGNOSTIC_WINDOW" \
BENCHMARK_KNOWLEDGE_PROVIDER="$KNOWLEDGE_PROVIDER" \
SOLR_URL="$SOLR_URL" \
SOLR_COLLECTION="$SOLR_COLLECTION" \
AGENTSORCH_HOME="$ISOLATED_AGENTSORCH_HOME" \
PYTHONPATH="$AGENTSORCH_ROOT/src" "$AGENTSORCH_PYTHON" -m agentsorch.cli \
  -C "$WORKTREE" \
  --config-dir "$BENCHMARK_ROOT/config" \
  run "$PLAN_DIR/plan.json" \
  --demand "$PLAN_DIR/demand.json" \
  --dry-run

RUN_DIR="$(find "$WORKTREE/.agentsorch/runs" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -nr | head -n1 | cut -d' ' -f2-)"
ARTIFACT_DIR="$BENCHMARK_ROOT/artifacts/$BACKEND/$(basename "$RUN_DIR")"
mkdir -p "$BENCHMARK_ROOT/artifacts/$BACKEND"
cp -a "$RUN_DIR" "$ARTIFACT_DIR"
if [[ -s "$SOLR_INDEX_RESULT" ]]; then
  cp "$SOLR_INDEX_RESULT" "$ARTIFACT_DIR/solr-index.json"
fi
"$AGENTSORCH_PYTHON" "$BENCHMARK_ROOT/validate.py" "$ARTIFACT_DIR"
echo "$ARTIFACT_DIR"
