#!/usr/bin/env bash
set -euo pipefail

SMOKE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTSORCH_ROOT="$(cd "$SMOKE_ROOT/../../.." && pwd)"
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

# Exactly one Benchmark 006 acquisition execution. This wrapper intentionally
# stops after execution.json/retrieval/index artifacts exist and never invokes
# the historical quality-validation phase.
ACQUISITION_LOG="$OUTPUT_DIR/acquisition-run.log"
bash "$SMOKE_ROOT/acquire-solr-lexical.sh" \
  "$CORPUS" "$PYTHON_BIN" "$OUTPUT_DIR/source" | tee "$ACQUISITION_LOG"
if [[ ! -f "$OUTPUT_DIR/source/execution.json" ]]; then
  echo "Benchmark 006 acquisition execution did not produce execution.json" >&2
  exit 3
fi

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
