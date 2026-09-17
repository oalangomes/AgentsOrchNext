#!/usr/bin/env python3
"""Persist a synthetic AC-12c same-pool smoke without ML or Ground Truth."""

from __future__ import annotations

import argparse
from pathlib import Path

from agentsorch.knowledge.reranking import RerankScore

from harness import (
    build_r0,
    capture_snapshot,
    load_json,
    run_r1,
    validate_pair,
    write_json,
)


HERE = Path(__file__).resolve().parent
DEFAULT_FIXTURE = HERE / "fixtures" / "synthetic-acquisition.json"
DEFAULT_MANIFEST = (
    HERE.parents[2] / "docs" / "benchmarks" / "benchmark-120-primary-scorer-manifest.json"
)


class StructuralFrozenScorer:
    """Deterministic non-ML scorer using the exact frozen scorer identity."""

    scorer_id = "bge-reranker-v2-m3"
    scorer_version = "953dc6f"

    def score(self, *, query, candidates, parameters):
        """Return deterministic scores solely to exercise the replay boundary."""
        if not query:
            raise ValueError("structural smoke requires a scoring query")
        if parameters != (("batch_size", 8), ("max_length", 2048)):
            raise ValueError("structural smoke parameters drifted")
        return tuple(
            RerankScore(
                candidate_id=candidate.candidate_id,
                score=float(candidate.original_rank),
            )
            for candidate in candidates
        )


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = _args()
    manifest = load_json(args.manifest)
    capture = capture_snapshot(load_json(args.fixture), manifest)
    r0 = build_r0(capture)
    r1 = run_r1(capture, manifest, StructuralFrozenScorer())
    pair = validate_pair(capture, manifest, r0, r1)
    replay2 = run_r1(capture, manifest, StructuralFrozenScorer())

    if pair["status"] != "VALID":
        raise SystemExit("structural pair is not VALID")
    if r1["output_fingerprint"] != replay2["output_fingerprint"]:
        raise SystemExit("structural replay output fingerprint is not deterministic")
    if r1["semantic_fingerprint"] != replay2["semantic_fingerprint"]:
        raise SystemExit("structural replay semantic fingerprint is not deterministic")

    outputs = {
        "capture.json": capture,
        "r0.json": r0,
        "r1.json": r1,
        "pair-validity.json": pair,
        "r1-replay-2.json": replay2,
    }
    for name, payload in outputs.items():
        write_json(args.output_dir / name, payload)
    print(pair["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
