#!/usr/bin/env bash
set -uo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
REPOS_ROOT="${REPOS_ROOT:-$HOME/projetos/GitHub}"
OUT="$REPO_ROOT/docs/validation/repository-knowledge-part10-local-corpus"
MANIFEST="/tmp/agentsorch-part10-local-repositories.yaml"

PYTHON_BIN="${PYTHON_BIN:-$HOME/projetos/GitHub/agentsorch-next/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python)"
fi

export PYTHONPATH="$REPO_ROOT/src"

mkdir -p "$OUT/logs/gates" "$OUT/logs/rebuild"

echo "Repository root: $REPO_ROOT"
echo "Repositories root: $REPOS_ROOT"
echo "Python: $PYTHON_BIN"
echo "PYTHONPATH: $PYTHONPATH"

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/inventory.py" \
  --repos-root "$REPOS_ROOT" \
  --current-worktree "$REPO_ROOT" \
  --out "$OUT" \
  --manifest "$MANIFEST"

cp "$MANIFEST" "$OUT/manifest.runtime.yaml"

cat > "$OUT/README.md" <<'EOF'
# Repository Knowledge Part 10 — local corpus artifacts

This directory contains bounded validation evidence produced from local repository
workspaces and their rebuildable Solr projections.

It intentionally does not contain a full copy of the Solr corpus.

Artifacts include:

- canonical repository inventory and duplicate-workspace decisions;
- source extension inventory;
- orchestration manifest;
- per-repository rebuild results;
- persisted snapshots;
- full-corpus aggregate statistics;
- objective canonical-payload checks;
- bounded representative document samples;
- command/gate logs.

Coverage observations are evidence for later language/knowledge-pack decisions.
They are not automatically defects in Part 10.1/10.2.
EOF

echo "=== Solr bootstrap ==="

for collection in agentsorch-knowledge agentsorch-neurotrack; do
  log="$OUT/logs/bootstrap-${collection}.json"

  set +e
  "$PYTHON_BIN" -m agentsorch.solr_cli \
    --collection "$collection" \
    bootstrap >"$log" 2>&1
  code=$?
  set -e 2>/dev/null || true

  if [ "$code" -ne 0 ]; then
    echo "ERROR: Solr collection $collection is not ready."
    cat "$log"
    exit "$code"
  fi
done

echo "=== Gates before corpus mutation ==="

set +e

git diff --check \
  >"$OUT/logs/gates/git-diff-check.log" 2>&1
GIT_DIFF_CODE=$?

"$PYTHON_BIN" -m ruff check src tests \
  >"$OUT/logs/gates/ruff.log" 2>&1
RUFF_CODE=$?

"$PYTHON_BIN" -m mypy src/agentsorch \
  >"$OUT/logs/gates/mypy.log" 2>&1
MYPY_CODE=$?

"$PYTHON_BIN" -m pytest -q \
  >"$OUT/logs/gates/pytest.log" 2>&1
PYTEST_CODE=$?

"$PYTHON_BIN" -m pytest \
  --cov=agentsorch \
  --cov-branch \
  --cov-report=term-missing \
  -q \
  >"$OUT/logs/gates/pytest-coverage.log" 2>&1
COVERAGE_CODE=$?

"$PYTHON_BIN" -m build \
  >"$OUT/logs/gates/build.log" 2>&1
BUILD_CODE=$?

"$PYTHON_BIN" scripts/verify_repository_guidance.py \
  >"$OUT/logs/gates/repository-guidance.log" 2>&1
GUIDANCE_CODE=$?

set -e 2>/dev/null || true

cat > "$OUT/logs/gates/summary.tsv" <<EOF
gate	exit_code
git_diff_check	$GIT_DIFF_CODE
ruff	$RUFF_CODE
mypy	$MYPY_CODE
pytest	$PYTEST_CODE
pytest_coverage	$COVERAGE_CODE
build	$BUILD_CODE
repository_guidance	$GUIDANCE_CODE
EOF

if [ "$GIT_DIFF_CODE" -ne 0 ] || \
   [ "$RUFF_CODE" -ne 0 ] || \
   [ "$MYPY_CODE" -ne 0 ] || \
   [ "$PYTEST_CODE" -ne 0 ] || \
   [ "$COVERAGE_CODE" -ne 0 ] || \
   [ "$BUILD_CODE" -ne 0 ] || \
   [ "$GUIDANCE_CODE" -ne 0 ]; then
  echo "One or more mandatory gates failed."
  cat "$OUT/logs/gates/summary.tsv"
  exit 1
fi

echo "=== Multi-repository dry-run ==="

set +e
"$PYTHON_BIN" -m agentsorch.solr_cli \
  orchestrate \
  --manifest "$MANIFEST" \
  --dry-run \
  >"$OUT/logs/orchestrate-dry-run.json" 2>&1
ORCHESTRATE_DRY_CODE=$?
set -e 2>/dev/null || true

echo "orchestrate dry-run exit: $ORCHESTRATE_DRY_CODE"

echo "=== Forced repository rebuilds with current branch code ==="

printf 'repository\tcollection\tworkspace\texit_code\n' \
  >"$OUT/rebuild-results.tsv"

tail -n +2 "$OUT/rebuild-plan.tsv" |
while IFS=$'\t' read -r repository collection workspace; do
  safe_name="$(
    printf '%s' "$repository" |
    tr '/:@ ' '____' |
    tr -cd '[:alnum:]_.-'
  )"

  log="$OUT/logs/rebuild/${safe_name}.json"

  echo "Rebuild: $repository -> $collection"

  set +e
  "$PYTHON_BIN" -m agentsorch.solr_cli \
    --collection "$collection" \
    rebuild \
    --workspace "$workspace" \
    >"$log" 2>&1
  code=$?
  set -e 2>/dev/null || true

  printf '%s\t%s\t%s\t%s\n' \
    "$repository" \
    "$collection" \
    "$workspace" \
    "$code" \
    >>"$OUT/rebuild-results.tsv"
done

echo "=== Orchestrator after forced rebuilds ==="

set +e
"$PYTHON_BIN" -m agentsorch.solr_cli \
  orchestrate \
  --manifest "$MANIFEST" \
  >"$OUT/logs/orchestrate-after-rebuild.json" 2>&1
ORCHESTRATE_AFTER_CODE=$?
set -e 2>/dev/null || true

echo "$ORCHESTRATE_AFTER_CODE" \
  >"$OUT/logs/orchestrate-after-rebuild.exit-code"

echo "=== Capture persisted corpus evidence ==="

"$PYTHON_BIN" \
  "$REPO_ROOT/scripts/part10_local_validation/capture_solr.py" \
  --solr "http://localhost:8983/solr" \
  --inventory "$OUT/repository-inventory.json" \
  --out "$OUT"

echo "=== Final artifact sizes ==="

du -ah "$OUT" | sort -h >"$OUT/artifact-sizes.txt"

echo "=== Final git status ==="

git status --short >"$OUT/git-status-before-commit.txt"

echo
echo "Validation artifacts generated at:"
echo "$OUT"
