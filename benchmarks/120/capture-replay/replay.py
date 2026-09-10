#!/usr/bin/env python3
"""Replay benchmark #120 R0/R1 from one persisted capture only."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUALIFICATION_DIR = HERE.parent / "scorer-qualification"
if str(QUALIFICATION_DIR) not in sys.path:
    sys.path.insert(0, str(QUALIFICATION_DIR))

from harness import build_r0, load_json, run_r1, validate_pair, write_json
from scorers import load_scorer, scorer_spec


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--r0-output", type=Path, required=True)
    parser.add_argument("--r1-output", type=Path, required=True)
    parser.add_argument("--pair-output", type=Path, required=True)
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    return parser.parse_args()


def _selected_key(manifest: dict[str, object]) -> str:
    selected = manifest.get("selected_scorer")
    if not isinstance(selected, dict):
        raise ValueError("selected scorer manifest is missing selected_scorer")
    scorer_id = selected.get("scorer_id")
    scorer_version = selected.get("scorer_version")
    matches = [
        key
        for key in ("qwen3-reranker-0.6b", "bge-reranker-v2-m3")
        if scorer_spec(key).scorer_id == scorer_id
        and scorer_spec(key).scorer_version == scorer_version
    ]
    if len(matches) != 1:
        raise ValueError("selected scorer is not represented by the frozen qualification adapters")
    return matches[0]


def main() -> int:
    args = _args()
    capture = load_json(args.capture)
    manifest = load_json(args.manifest)
    r0 = build_r0(capture)
    write_json(args.r0_output, r0)

    if int(capture.get("candidate_count", 0)) == 0:
        class NeverScorer:
            scorer_id = "not-applicable"
            scorer_version = "not-applicable"

            def score(self, **_kwargs):
                raise AssertionError("zero-candidate replay must not invoke scorer")

        scorer = NeverScorer()
    else:
        scorer = load_scorer(_selected_key(manifest), device=args.device)

    r1 = run_r1(capture, manifest, scorer)
    write_json(args.r1_output, r1)

    pair = validate_pair(capture, manifest, r0, r1)
    write_json(args.pair_output, pair)
    print(pair["status"])
    return 0 if pair["status"] == "VALID" else 2


if __name__ == "__main__":
    raise SystemExit(main())
