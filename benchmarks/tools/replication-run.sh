#!/usr/bin/env bash
set -euo pipefail
BENCHMARK_DIR="${1:-}"
CORPUS_REPOSITORY="${2:-}"
MODE="${3:-}"
if [[ -z "$BENCHMARK_DIR" || -z "$CORPUS_REPOSITORY" || ! "$MODE" =~ ^(lexical|dense|hybrid)$ ]]; then
  echo "usage: bash benchmarks/tools/replication-run.sh BENCHMARK_DIR CORPUS_REPOSITORY lexical|dense|hybrid [PYTHON]" >&2
  exit 2
fi
BENCHMARK_DIR="$(cd "$BENCHMARK_DIR" && pwd)"
ROOT="$(cd "$BENCHMARK_DIR/../.." && pwd)"
source "$ROOT/benchmarks/tools/replication-env.sh"
PYTHON="$(benchmark_resolve_python "$ROOT" "${4:-}")" || exit 2
if ! benchmark_is_git_worktree "$CORPUS_REPOSITORY"; then
  echo "Corpus path is not a Git worktree: $CORPUS_REPOSITORY" >&2
  exit 2
fi
FREEZE="$BENCHMARK_DIR/freeze.json"
[[ -f "$FREEZE" ]] || { echo "missing freeze.json; run freeze.sh first" >&2; exit 3; }

if ! META_OUTPUT="$("$PYTHON" - "$BENCHMARK_DIR/benchmark.json" "$FREEZE" <<'PY'
import hashlib,json,os,subprocess,sys
from pathlib import Path
benchmark_path=Path(sys.argv[1]); freeze_path=Path(sys.argv[2]); root=benchmark_path.parent
b=json.load(open(benchmark_path,encoding="utf-8")); f=json.load(open(freeze_path,encoding="utf-8"))
current=subprocess.check_output(["git","-C",str(root.parent.parent),"rev-parse","HEAD"],text=True).strip()
if current != f.get("agentsorch_commit"):
    raise SystemExit("AgentsOrch code drift after freeze; freeze again before running arms")
for key in ("benchmark_id","repository","revision"):
    if b[key] != f[key]: raise SystemExit(f"freeze drift: {key}")
digest=hashlib.sha256()
for name in ("benchmark.json","demand.txt","context-needs.json","ground-truth.json"):
    data=(root/name).read_bytes(); digest.update(name.encode()); digest.update(b"\0"); digest.update(data)
actual="sha256:"+digest.hexdigest()
if actual != f.get("benchmark_definition_checksum"):
    raise SystemExit("benchmark definition changed after freeze")
frozen_batch=int(f.get("solr_batch_size",200))
active_batch=int(os.environ.get("BENCHMARK_SOLR_BATCH_SIZE","200"))
if active_batch != frozen_batch:
    raise SystemExit(
        f"Solr operational batch drift: {active_batch}, expected {frozen_batch}"
    )
frozen_embedding_timeout=float(f.get("embedding_timeout_seconds",30))
active_embedding_timeout=float(
    os.environ.get("OLLAMA_EMBEDDING_TIMEOUT_SECONDS","30")
)
if active_embedding_timeout != frozen_embedding_timeout:
    raise SystemExit(
        "Ollama embedding timeout drift: "
        f"{active_embedding_timeout}, expected {frozen_embedding_timeout}"
    )
print(b["benchmark_id"]); print(b["repository"]); print(b["revision"]); print(f["corpus_checksum"]); print(f["projection_fingerprint"])
PY
)"; then
  echo "Benchmark freeze validation failed; no retrieval arm was started." >&2
  exit 3
fi
mapfile -t META <<<"$META_OUTPUT"
if [[ "${#META[@]}" -ne 5 ]]; then
  echo "Benchmark freeze validation returned incomplete metadata." >&2
  exit 3
fi
export BENCHMARK_ID="${META[0]}"
export BENCHMARK_REPOSITORY_ID="${META[1]}"
export BENCHMARK_EXPECTED_REVISION="${META[2]}"
export BENCHMARK_EXPECTED_CORPUS_CHECKSUM="${META[3]}"
export BENCHMARK_EXPECTED_PROJECTION_FINGERPRINT="${META[4]}"
export BENCHMARK_ROOT_OVERRIDE="$BENCHMARK_DIR"
export BENCHMARK_CONFIG_SOURCE="$ROOT/benchmarks/006/config"
export BENCHMARK_DEMAND="$BENCHMARK_DIR/demand.txt"
export BENCHMARK_CONTEXT_NEEDS="$BENCHMARK_DIR/context-needs.json"
export BENCHMARK_GROUND_TRUTH="$BENCHMARK_DIR/ground-truth.json"
export BENCHMARK_ARTIFACT_ROOT="$BENCHMARK_DIR/artifacts"
exec bash "$ROOT/benchmarks/006/native/run-solr-$MODE.sh" "$CORPUS_REPOSITORY" "$PYTHON" 80
