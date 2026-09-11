from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import harness


def _apply_opt_in_corpus_guard(solr_index_path: Path) -> None:
    """Parameterize Benchmark 006 corpus guards only for an explicit AC-12d scenario."""
    expected_revision = os.environ.get("BENCHMARK_EXPECTED_CORPUS_REVISION")
    if expected_revision is None:
        return
    if len(expected_revision) != 40:
        raise ValueError("BENCHMARK_EXPECTED_CORPUS_REVISION must be a full commit SHA")

    payload = json.loads(solr_index_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("snapshot"), dict):
        raise ValueError("scenario Solr rebuild artifact lacks snapshot")
    snapshot = payload["snapshot"]
    if snapshot.get("snapshot_revision") != expected_revision:
        raise ValueError(
            "scenario Solr snapshot revision differs from BENCHMARK_EXPECTED_CORPUS_REVISION"
        )
    if snapshot.get("snapshot_status") != "ready":
        raise ValueError("scenario Solr snapshot is not ready")
    if str(snapshot.get("projection_version")) != "3":
        raise ValueError("scenario Solr snapshot must use Projection v3")

    corpus_checksum = snapshot.get("corpus_checksum")
    projection_fingerprint = snapshot.get("projection_fingerprint")
    if not isinstance(corpus_checksum, str) or not corpus_checksum:
        raise ValueError("scenario Solr snapshot lacks corpus checksum")
    if not isinstance(projection_fingerprint, str) or not projection_fingerprint:
        raise ValueError("scenario Solr snapshot lacks projection fingerprint")

    harness.EXPECTED_CORPUS_REVISION = expected_revision
    harness.EXPECTED_CORPUS_CHECKSUM = corpus_checksum
    harness.EXPECTED_PROJECTION_FINGERPRINT = projection_fingerprint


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

    _apply_opt_in_corpus_guard(args.solr_index.resolve())
    output = harness.run_native_context(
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
