#!/usr/bin/env bash
set -euo pipefail

SMOKE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$SMOKE_ROOT/../../.." && pwd)"
NATIVE_ROOT="$AGENTSORCH_ROOT/benchmarks/006/native"
CAPTURE_ROOT="$AGENTSORCH_ROOT/benchmarks/120/capture-replay"
MANIFEST="$AGENTSORCH_ROOT/docs/benchmarks/benchmark-120-primary-scorer-manifest.json"
DEMAND="$AGENTSORCH_ROOT/benchmarks/006/demand.txt"

CORPUS="${1:-}"
PYTHON_BIN="${2:-python}"
OUTPUT_DIR="${3:-$AGENTSORCH_ROOT/.artifacts/benchmark-120/006-infrastructure-smoke}"
SOLR_URL="${SOLR_URL:-http://localhost:8983/solr}"

if [[ -z "$CORPUS" || ! -d "$CORPUS/.git" ]]; then
  echo "usage: bash benchmarks/120/006-smoke/run-smoke.sh NEUROTRACK_MS_REPOSITORY [PYTHON] [OUTPUT_DIR]" >&2
  exit 2
fi
if [[ ! -x "$(command -v "$PYTHON_BIN" 2>/dev/null || true)" && ! -x "$PYTHON_BIN" ]]; then
  echo "Python executable not found: $PYTHON_BIN" >&2
  exit 2
fi

rm -rf "$OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR/source"

# This is the single acquisition execution for the smoke. The native runner may
# legitimately perform multiple bounded Need/provider calls inside that one
# request; we do not reinterpret those internal calls as separate experiments.
NATIVE_LOG="$OUTPUT_DIR/native-run.log"
bash "$NATIVE_ROOT/run-solr-lexical.sh" "$CORPUS" "$PYTHON_BIN" 80 | tee "$NATIVE_LOG"
ARTIFACT_DIR="$(tail -n 1 "$NATIVE_LOG")"
if [[ ! -f "$ARTIFACT_DIR/execution.json" ]]; then
  echo "Native Benchmark 006 artifact directory not found: $ARTIFACT_DIR" >&2
  exit 3
fi

cp "$ARTIFACT_DIR/execution.json" "$OUTPUT_DIR/source/execution.json"
cp "$ARTIFACT_DIR/retrieval-arm.json" "$OUTPUT_DIR/source/retrieval-arm.json"
cp "$ARTIFACT_DIR/solr-index.json" "$OUTPUT_DIR/source/solr-index.json"

BACKEND_VERSION="$($PYTHON_BIN - "$SOLR_URL" <<'PY'
from __future__ import annotations

import json
import sys
import urllib.request

url = sys.argv[1].rstrip('/') + '/admin/info/system?wt=json'
with urllib.request.urlopen(url, timeout=10) as response:
    payload = json.load(response)
lucene = payload.get('lucene')
if not isinstance(lucene, dict):
    raise SystemExit('Solr system response lacks lucene metadata')
version = lucene.get('solr-spec-version') or lucene.get('solr-impl-version')
if not isinstance(version, str) or not version:
    raise SystemExit('Solr system response lacks a usable version')
print(version)
PY
)"

export PYTHONPATH="$AGENTSORCH_ROOT/src:$SMOKE_ROOT:$CAPTURE_ROOT"

"$PYTHON_BIN" "$SMOKE_ROOT/export_snapshot.py" \
  --execution "$OUTPUT_DIR/source/execution.json" \
  --retrieval-arm "$OUTPUT_DIR/source/retrieval-arm.json" \
  --solr-index "$OUTPUT_DIR/source/solr-index.json" \
  --demand "$DEMAND" \
  --backend-version "$BACKEND_VERSION" \
  --snapshot-output "$OUTPUT_DIR/acquisition-snapshot.json" \
  --receipt-output "$OUTPUT_DIR/acquisition-receipt.json"

"$PYTHON_BIN" "$CAPTURE_ROOT/capture.py" \
  --snapshot "$OUTPUT_DIR/acquisition-snapshot.json" \
  --manifest "$MANIFEST" \
  --output "$OUTPUT_DIR/capture.json"

"$PYTHON_BIN" "$CAPTURE_ROOT/replay.py" \
  --capture "$OUTPUT_DIR/capture.json" \
  --manifest "$MANIFEST" \
  --r0-output "$OUTPUT_DIR/r0-a.json" \
  --r1-output "$OUTPUT_DIR/r1-a.json" \
  --pair-output "$OUTPUT_DIR/pair-a.json" \
  --device cpu

"$PYTHON_BIN" "$CAPTURE_ROOT/replay.py" \
  --capture "$OUTPUT_DIR/capture.json" \
  --manifest "$MANIFEST" \
  --r0-output "$OUTPUT_DIR/r0-b.json" \
  --r1-output "$OUTPUT_DIR/r1-b.json" \
  --pair-output "$OUTPUT_DIR/pair-b.json" \
  --device cpu

"$PYTHON_BIN" "$SMOKE_ROOT/validate_smoke.py" \
  --receipt "$OUTPUT_DIR/acquisition-receipt.json" \
  --pair-a "$OUTPUT_DIR/pair-a.json" \
  --pair-b "$OUTPUT_DIR/pair-b.json" \
  --r1-a "$OUTPUT_DIR/r1-a.json" \
  --r1-b "$OUTPUT_DIR/r1-b.json" \
  --output "$OUTPUT_DIR/smoke-validation.json"

echo "$OUTPUT_DIR"
