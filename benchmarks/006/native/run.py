from __future__ import annotations

import argparse
import json
from pathlib import Path

from harness import run_native_context


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark 006 Arm B native Context Resolution runner"
    )
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--agentsorch-root", type=Path, required=True)
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--demand", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--solr-index", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--candidate-budget", type=int, required=True)
    args = parser.parse_args()

    output = run_native_context(
        workspace=args.workspace.resolve(),
        agentsorch_root=args.agentsorch_root.resolve(),
        config_dir=args.config_dir.resolve(),
        demand_path=args.demand.resolve(),
        fixture_path=args.fixture.resolve(),
        repository_id=args.repository,
        solr_index_path=args.solr_index.resolve(),
        output_dir=args.output_dir.resolve(),
        candidate_budget=args.candidate_budget,
    )
    print(json.dumps({"execution_artifact": str(output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
