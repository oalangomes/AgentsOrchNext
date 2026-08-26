#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
REPOS_ROOT="${REPOS_ROOT:-$HOME/projetos/GitHub}"
FINAL_OUT="$REPO_ROOT/docs/validation/repository-knowledge-part10-local-corpus"
STAGE="$(mktemp -d /tmp/agentsorch-part10-validation.XXXXXX)"
RUNTIME_ROOT="$(mktemp -d /tmp/agentsorch-part10-runtime.XXXXXX)"
MATERIALIZED_REPOS="$RUNTIME_ROOT/repositories"
MANIFEST="$STAGE/manifest.runtime.yaml"
CORPUS_CATALOG="$REPO_ROOT/scripts/part10_local_validation/repository-corpus.json"
STARTED_AT="$(date --utc --iso-8601=seconds)"

PYTHON_BIN="${PYTHON_BIN:-$REPO_ROOT/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python)"
fi

export PYTHONPATH="$REPO_ROOT/src"

mkdir -p "$STAGE/logs/gates" "$STAGE/logs/rebuild" "$MATERIALIZED_REPOS"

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

  rm -rf "$RUNTIME_ROOT"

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
# Repository Knowledge Part 10 — full corpus artifacts

This directory contains bounded validation evidence for the complete Part 10
GitHub repository corpus catalog.

The catalog is versioned at `scripts/part10_local_validation/repository-corpus.json`.
Each run resolves every configured default branch to an exact remote SHA and stores
that run-level lock in `repository-corpus-lock.json`. Clean local clones are reused
only when they exactly match the resolved SHA. Missing, dirty, or divergent clones
are replaced by isolated temporary checkouts under `/tmp` and removed after the run.
AgentsOrchNext itself intentionally uses the current worktree revision under test.

Remote repositories with no commit are classified `EMPTY_NO_CORPUS`; they are part
of the 35-repository matrix but do not execute a rebuild. Materialization failures
remain explicit and blocking rather than disappearing from the report.

Only repositories whose forced rebuild succeeded and produced a matching `ready`
snapshot count as `CURRENT_RUN_VALIDATED`. Typed `unsafe_snapshot` failures with
incomplete removal detection are finalized as `EXPECTED_SAFETY_REJECTION`; stale
snapshots are never counted as current-run evidence.

`source-scan-coverage.json` records source-kind visibility using the same resolved
repository policy as the canonical indexer. Final coverage observations distinguish
not-included sources, read sources that produced no persisted path, and unvisited or
unsafe sources. Excluded sources remain visible in the scan evidence but are not
misreported as capability gaps.

All intermediate clones live outside the published artifact tree, so validation
workspaces cannot become input to the AgentsOrchNext repository corpus.
EOF

cat > "$STAGE/architecture-guardian.md" <<'EOF'
# Architecture Guardian — Repository Knowledge Part 10.1/10.2

- status: `PENDING_AUDIT_AFTER_CURRENT_CORPUS_RUN`

This placeholder is emitted by the deterministic validation harness. Replace it
with a real Architecture Guardian AUDIT only after the current full-corpus run
completes and its materialization states, rebuild outcomes, safety rejections,
snapshot classification and corpus metrics have been reviewed. A prior PASS must
never survive as authority across a new corpus run.
EOF

echo "Repository root: $REPO_ROOT"
echo "Local repository cache root: $REPOS_ROOT"
echo "Corpus catalog: $CORPUS_CATALOG"
echo "Python: $PYTHON_BIN"
echo "PYTHONPATH: $PYTHONPATH"
echo "Staging output: $STAGE"
echo "Temporary runtime: $RUNTIME_ROOT"

echo "=== Gates before network access or corpus mutation ==="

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
  scripts/part10_local_validation/materialize_corpus.py \
  scripts/part10_local_validation/capture_source_scan.py \
  scripts/part10_local_validation/capture_solr.py \
  scripts/part10_local_validation/finalize_corpus.py \
  scripts/part10_local_validation/refine_coverage.py \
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

echo "=== Resolve and materialize 35-repository corpus ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/materialize_corpus.py" \
  --catalog "$CORPUS_CATALOG" \
  --repos-root "$REPOS_ROOT" \
  --current-worktree "$REPO_ROOT" \
  --runtime-root "$MATERIALIZED_REPOS" \
  --out "$STAGE"

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/inventory.py" \
  --repos-root "$MATERIALIZED_REPOS" \
  --current-worktree "$REPO_ROOT" \
  --out "$STAGE" \
  --manifest "$MANIFEST"

"$PYTHON_BIN" - "$STAGE/repository-materialization.json" "$STAGE/repository-inventory.json" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

materialization = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
inventory = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
materialized_states = {"CURRENT_WORKTREE", "LOCAL_REUSED", "TEMP_CLONE"}
expected = sum(
    1
    for item in materialization["repositories"]
    if item["materialization_state"] in materialized_states
)
observed = int(inventory["repository_count"])
if expected != observed:
    raise SystemExit(
        f"materialization/inventory mismatch: expected {expected} workspaces, observed {observed}"
    )
PY

echo "=== Capture source-kind scan coverage with resolved repository policy ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/capture_source_scan.py" \
  --inventory "$STAGE/repository-inventory.json" \
  --out "$STAGE"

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

echo "=== Finalize complete 35-repository matrix ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/finalize_corpus.py" \
  --catalog "$CORPUS_CATALOG" \
  --materialization "$STAGE/repository-materialization.json" \
  --out "$STAGE"

echo "=== Refine source coverage observations ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/refine_coverage.py" \
  --source-scan "$STAGE/source-scan-coverage.json" \
  --out "$STAGE"

echo "=== Final source tree status before artifact publication ==="

git status --short >"$STAGE/git-status-before-publish.txt"
