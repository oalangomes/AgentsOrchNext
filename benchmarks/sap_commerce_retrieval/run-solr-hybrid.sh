#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$#" -ne 4 ]]; then
  echo "usage: run-solr-hybrid.sh <corpus> <python> <candidate-budget> <benchmark-spec>" >&2
  exit 2
fi

exec "$2" -m benchmarks.sap_commerce_retrieval.run \
  --corpus "$1" \
  --candidate-budget "$3" \
  --benchmark-spec "$4"
