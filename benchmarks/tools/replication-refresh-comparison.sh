#!/usr/bin/env bash
set -euo pipefail

BENCHMARK_DIR="${1:-}"
if [[ -z "$BENCHMARK_DIR" ]]; then
  echo "usage: bash benchmarks/tools/replication-refresh-comparison.sh BENCHMARK_DIR [PYTHON]" >&2
  exit 2
fi
BENCHMARK_DIR="$(cd "$BENCHMARK_DIR" && pwd)"
ROOT="$(cd "$BENCHMARK_DIR/../.." && pwd)"
source "$ROOT/benchmarks/tools/replication-env.sh"
PYTHON="$(benchmark_resolve_python "$ROOT" "${2:-}")" || exit 2
COMPARISON="$BENCHMARK_DIR/comparison.json"
[[ -f "$COMPARISON" ]] || { echo "missing comparison.json: $COMPARISON" >&2; exit 3; }

mapfile -t ARTIFACTS < <("$PYTHON" - "$COMPARISON" <<'PY'
import json,sys
p=json.load(open(sys.argv[1],encoding="utf-8"))
by={item["arm"]:item["artifact"] for item in p.get("arms",[])}
for name in ("lexical","dense","hybrid"):
    value=by.get(name)
    if not value:
        raise SystemExit(f"comparison missing artifact for {name}")
    print(value)
PY
)
[[ "${#ARTIFACTS[@]}" -eq 3 ]] || { echo "comparison artifact metadata incomplete" >&2; exit 3; }

GROUND_TRUTH="$BENCHMARK_DIR/ground-truth.json"
for artifact in "${ARTIFACTS[@]}"; do
  [[ -f "$artifact/execution.json" ]] || { echo "missing execution artifact: $artifact" >&2; exit 3; }
  "$PYTHON" "$ROOT/benchmarks/006/native/validate.py"     "$artifact/execution.json"     "$GROUND_TRUTH"     --output "$artifact/validation.json"
done

"$PYTHON" "$ROOT/benchmarks/tools/replication-compare.py"   "$BENCHMARK_DIR"   "${ARTIFACTS[0]}"   "${ARTIFACTS[1]}"   "${ARTIFACTS[2]}"

"$PYTHON" "$ROOT/benchmarks/tools/replication-channel-audit.py" \
  "${ARTIFACTS[0]}/execution.json" \
  "${ARTIFACTS[2]}/execution.json" \
  "$GROUND_TRUTH" \
  --output "$BENCHMARK_DIR/channel-audit.json"

"$PYTHON" "$ROOT/benchmarks/tools/replication-dense-hybrid-audit.py" \
  "${ARTIFACTS[1]}/execution.json" \
  "${ARTIFACTS[2]}/execution.json" \
  "$GROUND_TRUTH" \
  --output "$BENCHMARK_DIR/dense-hybrid-audit.json"
