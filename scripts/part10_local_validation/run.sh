#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
REPOS_ROOT="${REPOS_ROOT:-$HOME/projetos/GitHub}"
FINAL_OUT="$REPO_ROOT/docs/validation/repository-knowledge-part10-local-corpus"
STAGE="$(mktemp -d /tmp/agentsorch-part10-validation.XXXXXX)"
MANIFEST="$STAGE/manifest.runtime.yaml"
STARTED_AT="$(date --utc --iso-8601=seconds)"

PYTHON_BIN="${PYTHON_BIN:-$HOME/projetos/GitHub/agentsorch-next/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python)"
fi

export PYTHONPATH="$REPO_ROOT/src"

mkdir -p "$STAGE/logs/gates" "$STAGE/logs/rebuild"

publish_stage() {
  local exit_code=$?
  trap - EXIT

  local finished_at
  finished_at="$(date --utc --iso-8601=seconds)"

  "$PYTHON_BIN" - "$STAGE/run-metadata.json" "$STARTED_AT" "$finished_at" "$exit_code" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
payload = {
    "started_at_utc": sys.argv[2],
    "finished_at_utc": sys.argv[3],
    "exit_code": int(sys.argv[4]),
    "complete": int(sys.argv[4]) == 0,
}
path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
PY

  (
    cd "$STAGE"
    du -ah . | sort -h > artifact-sizes.txt
  )

  mkdir -p "$(dirname "$FINAL_OUT")"
  rm -rf "$FINAL_OUT"
  cp -a "$STAGE" "$FINAL_OUT"
  rm -rf "$STAGE"

  git status --short >"$FINAL_OUT/git-status-after-publish.txt"

  echo
  echo "Validation artifacts published at:"
  echo "$FINAL_OUT"

  exit "$exit_code"
}
trap publish_stage EXIT

cat > "$STAGE/README.md" <<'EOF'
# Repository Knowledge Part 10 — local corpus artifacts

This directory contains bounded validation evidence produced from local repository
workspaces and their rebuildable Solr projections.

The harness stages every intermediate artifact under `/tmp` and publishes only
the final bounded evidence here. This directory is excluded by the AgentsOrchNext
repository indexing policy, so validation evidence cannot become input to its own
repository corpus.

Only repositories whose forced rebuild succeeded and produced a matching `ready`
projection-v2 snapshot count as current-run validation evidence. A previous Solr
snapshot left behind after a failed rebuild is labeled stale and excluded from
current document totals and representative samples.

`documentation-corpus` is an interpretation label for documentation-first
repositories such as docsNeurotrackAPP. Markdown is measured separately rather
than globally excluded because engineering documentation remains useful repository
knowledge.

Artifacts include:

- canonical repository inventory and duplicate-workspace decisions;
- source extension inventory and corpus-role labels;
- orchestration manifest;
- per-repository rebuild results;
- persisted snapshot state with current/stale classification;
- full-current-corpus aggregate statistics;
- documents-per-source-path metrics by knowledge type;
- objective canonical-payload checks;
- bounded representative document samples from current rebuilds only;
- command/gate logs.

Coverage observations are evidence for later language/knowledge-pack decisions.
They are not automatically defects in Part 10.1/10.2.
EOF

cat > "$STAGE/architecture-guardian.md" <<'EOF'
# Architecture Guardian — Repository Knowledge Part 10.1/10.2

- status: `PENDING_AUDIT_AFTER_CURRENT_CORPUS_RUN`

This placeholder is emitted by the deterministic validation harness. Replace it
with a real Architecture Guardian AUDIT only after the current run completes and
its rebuild failures, stale-snapshot classification and corpus metrics have been
reviewed. A prior PASS must never survive as authority across a new corpus run.
EOF

echo "Repository root: $REPO_ROOT"
echo "Repositories root: $REPOS_ROOT"
echo "Python: $PYTHON_BIN"
echo "PYTHONPATH: $PYTHONPATH"
echo "Staging output: $STAGE"

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/inventory.py" \
  --repos-root "$REPOS_ROOT" \
  --current-worktree "$REPO_ROOT" \
  --out "$STAGE" \
  --manifest "$MANIFEST"

echo "=== Solr bootstrap ==="

for collection in agentsorch-knowledge agentsorch-neurotrack; do
  log="$STAGE/logs/bootstrap-${collection}.json"

  set +e
  "$PYTHON_BIN" -m agentsorch.solr_cli \
    --collection "$collection" \
    bootstrap >"$log" 2>&1
  code=$?
  set -e

  if [ "$code" -ne 0 ]; then
    echo "ERROR: Solr collection $collection is not ready."
    cat "$log"
    exit "$code"
  fi
done

echo "=== Gates before corpus mutation ==="

set +e

git diff --check \
  >"$STAGE/logs/gates/git-diff-check.log" 2>&1
GIT_DIFF_CODE=$?

"$PYTHON_BIN" -m ruff check \
  src \
  tests \
  scripts/part10_local_validation \
  >"$STAGE/logs/gates/ruff.log" 2>&1
RUFF_CODE=$?

"$PYTHON_BIN" -m py_compile \
  scripts/part10_local_validation/inventory.py \
  scripts/part10_local_validation/capture_solr.py \
  >"$STAGE/logs/gates/scripts-py-compile.log" 2>&1
SCRIPTS_COMPILE_CODE=$?

bash -n scripts/part10_local_validation/run.sh \
  >"$STAGE/logs/gates/bash-syntax.log" 2>&1
BASH_SYNTAX_CODE=$?

"$PYTHON_BIN" -m mypy src/agentsorch \
  >"$STAGE/logs/gates/mypy.log" 2>&1
MYPY_CODE=$?

"$PYTHON_BIN" -m pytest -q \
  >"$STAGE/logs/gates/pytest.log" 2>&1
PYTEST_CODE=$?

"$PYTHON_BIN" -m pytest \
  --cov=agentsorch \
  --cov-branch \
  --cov-report=term-missing \
  -q \
  >"$STAGE/logs/gates/pytest-coverage.log" 2>&1
COVERAGE_CODE=$?

"$PYTHON_BIN" -m build \
  >"$STAGE/logs/gates/build.log" 2>&1
BUILD_CODE=$?

"$PYTHON_BIN" scripts/verify_repository_guidance.py \
  >"$STAGE/logs/gates/repository-guidance.log" 2>&1
GUIDANCE_CODE=$?

set -e

cat > "$STAGE/logs/gates/summary.tsv" <<EOF
gate	exit_code
git_diff_check	$GIT_DIFF_CODE
ruff	$RUFF_CODE
scripts_py_compile	$SCRIPTS_COMPILE_CODE
bash_syntax	$BASH_SYNTAX_CODE
mypy	$MYPY_CODE
pytest	$PYTEST_CODE
pytest_coverage	$COVERAGE_CODE
build	$BUILD_CODE
repository_guidance	$GUIDANCE_CODE
EOF

if [ "$GIT_DIFF_CODE" -ne 0 ] || \
   [ "$RUFF_CODE" -ne 0 ] || \
   [ "$SCRIPTS_COMPILE_CODE" -ne 0 ] || \
   [ "$BASH_SYNTAX_CODE" -ne 0 ] || \
   [ "$MYPY_CODE" -ne 0 ] || \
   [ "$PYTEST_CODE" -ne 0 ] || \
   [ "$COVERAGE_CODE" -ne 0 ] || \
   [ "$BUILD_CODE" -ne 0 ] || \
   [ "$GUIDANCE_CODE" -ne 0 ]; then
  echo "One or more mandatory gates failed."
  cat "$STAGE/logs/gates/summary.tsv"
  exit 1
fi

echo "=== Multi-repository dry-run ==="

set +e
"$PYTHON_BIN" -m agentsorch.solr_cli \
  orchestrate \
  --manifest "$MANIFEST" \
  --dry-run \
  >"$STAGE/logs/orchestrate-dry-run.json" 2>&1
ORCHESTRATE_DRY_CODE=$?
set -e

echo "$ORCHESTRATE_DRY_CODE" >"$STAGE/logs/orchestrate-dry-run.exit-code"

echo "=== Forced repository rebuilds with current branch code ==="

printf 'repository\tcollection\tworkspace\texit_code\n' \
  >"$STAGE/rebuild-results.tsv"

while IFS=$'\t' read -r repository collection workspace; do
  safe_name="$(
    printf '%s' "$repository" |
    tr '/:@ ' '____' |
    tr -cd '[:alnum:]_.-'
  )"

  log="$STAGE/logs/rebuild/${safe_name}.json"

  echo "Rebuild: $repository -> $collection"

  set +e
  "$PYTHON_BIN" -m agentsorch.solr_cli \
    --collection "$collection" \
    rebuild \
    --workspace "$workspace" \
    >"$log" 2>&1
  code=$?
  set -e

  printf '%s\t%s\t%s\t%s\n' \
    "$repository" \
    "$collection" \
    "$workspace" \
    "$code" \
    >>"$STAGE/rebuild-results.tsv"
done < <(tail -n +2 "$STAGE/rebuild-plan.tsv")

echo "=== Orchestrator after forced rebuilds ==="

set +e
"$PYTHON_BIN" -m agentsorch.solr_cli \
  orchestrate \
  --manifest "$MANIFEST" \
  >"$STAGE/logs/orchestrate-after-rebuild.json" 2>&1
ORCHESTRATE_AFTER_CODE=$?
set -e

echo "$ORCHESTRATE_AFTER_CODE" \
  >"$STAGE/logs/orchestrate-after-rebuild.exit-code"

echo "=== Capture persisted current-run corpus evidence ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/capture_solr.py" \
  --solr "http://localhost:8983/solr" \
  --inventory "$STAGE/repository-inventory.json" \
  --rebuild-results "$STAGE/rebuild-results.tsv" \
  --out "$STAGE"

echo "=== Final source tree status before artifact publication ==="

git status --short >"$STAGE/git-status-before-publish.txt"
