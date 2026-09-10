#!/usr/bin/env bash
set -euo pipefail

BENCHMARK_DIR="${1:-}"
CORPUS_REPOSITORY="${2:-}"
if [[ -z "$BENCHMARK_DIR" || -z "$CORPUS_REPOSITORY" ]]; then
  echo "usage: bash benchmarks/tools/replication-freeze.sh BENCHMARK_DIR CORPUS_REPOSITORY [PYTHON]" >&2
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

if ! META_OUTPUT="$("$PYTHON" - "$BENCHMARK_DIR/benchmark.json" <<'PY'
import json,sys
p=json.load(open(sys.argv[1], encoding="utf-8"))
print(p["benchmark_id"]); print(p["repository"]); print(p["revision"])
PY
)"; then
  echo "Benchmark definition metadata could not be loaded." >&2
  exit 3
fi
mapfile -t META <<<"$META_OUTPUT"
if [[ "${#META[@]}" -ne 3 ]]; then
  echo "Benchmark definition metadata is incomplete." >&2
  exit 3
fi
BENCHMARK_ID="${META[0]}"
REPOSITORY_ID="${META[1]}"
REVISION="${META[2]}"

benchmark_ensure_commit "$CORPUS_REPOSITORY" "$REVISION" || exit 3

TMP="$(mktemp -d)"
WORKTREE="$TMP/corpus"
CONFIG="$TMP/config"
INDEX="$TMP/solr-index.json"
HOME_DIR="$TMP/agentsorch-home"
cleanup() {
  git -C "$CORPUS_REPOSITORY" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

git -C "$CORPUS_REPOSITORY" worktree add --detach "$WORKTREE" "$REVISION"
[[ "$(git -C "$WORKTREE" rev-parse HEAD)" == "$REVISION" ]]
test -z "$(git -C "$WORKTREE" status --short)"

export BENCHMARK_ID
export BENCHMARK_CANDIDATE_BUDGET=80
export BENCHMARK_KNOWLEDGE_PROVIDER=solr-knowledge
export BENCHMARK_SOLR_RETRIEVAL_MODE=lexical
export BENCHMARK_EMBEDDING_PROVIDER="${BENCHMARK_EMBEDDING_PROVIDER:-ollama}"
export BENCHMARK_EMBEDDING_MODEL="${BENCHMARK_EMBEDDING_MODEL:-embeddinggemma}"
export SOLR_URL="${SOLR_URL:-http://localhost:8983/solr}"
export SOLR_COLLECTION="${SOLR_COLLECTION:-agentsorch-knowledge}"
export AGENTSORCH_HOME="$HOME_DIR"
export PYTHONPATH="$ROOT/src:$ROOT/benchmarks/006/native"

"$PYTHON" - "$ROOT/benchmarks/006/config" "$CONFIG" "$WORKTREE" <<'PY'
from pathlib import Path
import os,sys
from harness import create_temporary_benchmark_config, configure_solr_retrieval_arm, load_native_config, assert_native_defaults
target=create_temporary_benchmark_config(Path(sys.argv[1]), Path(sys.argv[2]))
configure_solr_retrieval_arm(
    target,
    mode="lexical",
    embedding_provider=os.environ["BENCHMARK_EMBEDDING_PROVIDER"],
    embedding_model=os.environ["BENCHMARK_EMBEDDING_MODEL"],
    backend_batch_size=(
        int(os.environ["BENCHMARK_SOLR_BATCH_SIZE"])
        if os.environ.get("BENCHMARK_SOLR_BATCH_SIZE")
        else None
    ),
)
assert_native_defaults()
load_native_config(Path(sys.argv[3]), Path(sys.argv[2]))
PY

"$PYTHON" -m agentsorch.solr_cli bootstrap
"$PYTHON" -m agentsorch.solr_cli rebuild --workspace "$WORKTREE" --repository "$REPOSITORY_ID" --revision "$REVISION" --config-dir "$CONFIG" --context-provider solr-knowledge >"$INDEX"

"$PYTHON" - "$INDEX" "$BENCHMARK_DIR" "$ROOT" "$REVISION" "$REPOSITORY_ID" <<'PY'
import hashlib,json,os,subprocess,sys
from pathlib import Path
from agentsorch.knowledge.embedding import VECTOR_EMBEDDING_SERIALIZATION_VERSION, vector_embedding_serializer_fingerprint
index=json.load(open(sys.argv[1], encoding="utf-8"))
snapshot=index.get("snapshot")
if not isinstance(snapshot,dict): raise SystemExit("rebuild artifact lacks snapshot")
if snapshot.get("snapshot_revision") != sys.argv[4]: raise SystemExit("revision drift while freezing")
if snapshot.get("projection_version") != "3": raise SystemExit("Projection v3 required")
if snapshot.get("snapshot_status") != "ready": raise SystemExit("snapshot is not ready")
bench=Path(sys.argv[2]); root=Path(sys.argv[3])
digest=hashlib.sha256()
for name in ("benchmark.json","demand.txt","context-needs.json","ground-truth.json"):
    data=(bench/name).read_bytes(); digest.update(name.encode()); digest.update(b"\0"); digest.update(data)
payload={
 "schema_version":1,
 "benchmark_id":json.loads((bench/"benchmark.json").read_text())["benchmark_id"],
 "repository":sys.argv[5],
 "revision":sys.argv[4],
 "corpus_checksum":snapshot["corpus_checksum"],
 "projection_version":"3",
 "projection_fingerprint":snapshot["projection_fingerprint"],
 "benchmark_definition_checksum":"sha256:"+digest.hexdigest(),
 "embedding_provider":"ollama",
 "embedding_model":"embeddinggemma",
 "vector_dimensions":768,
 "embedding_serializer_version":VECTOR_EMBEDDING_SERIALIZATION_VERSION,
 "embedding_serializer_fingerprint":vector_embedding_serializer_fingerprint(),
 "solr_batch_size":int(os.environ.get("BENCHMARK_SOLR_BATCH_SIZE","200")),
 "embedding_timeout_seconds":float(
     os.environ.get("OLLAMA_EMBEDDING_TIMEOUT_SECONDS","30")
 ),
 "agentsorch_commit":subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
}
(bench/"freeze.json").write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n",encoding="utf-8")
print(bench/"freeze.json")
PY
