#!/usr/bin/env python3
"""CLI for exporting one Benchmark 006 acquisition unit into the #120 smoke snapshot."""

from __future__ import annotations

import argparse
from pathlib import Path

from exporter import export_files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execution", type=Path, required=True)
    parser.add_argument("--retrieval-arm", type=Path, required=True)
    parser.add_argument("--solr-index", type=Path, required=True)
    parser.add_argument("--demand", type=Path, required=True)
    parser.add_argument("--backend-version", required=True)
    parser.add_argument("--snapshot-output", type=Path, required=True)
    parser.add_argument("--receipt-output", type=Path, required=True)
    args = parser.parse_args()
    export_files(
        execution_path=args.execution,
        retrieval_arm_path=args.retrieval_arm,
        solr_index_path=args.solr_index,
        demand_path=args.demand,
        backend_version=args.backend_version,
        snapshot_output=args.snapshot_output,
        receipt_output=args.receipt_output,
    )
    print(args.snapshot_output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
