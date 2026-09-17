#!/usr/bin/env python3
"""Validate the Benchmark 006 infrastructure smoke without consulting quality labels."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path


class SmokeValidationError(ValueError):
    """Fail-closed infrastructure-smoke validation error."""


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SmokeValidationError(f"{path} must contain a JSON object")
    return value


def validate_smoke(
    receipt: Mapping[str, object],
    pair_a: Mapping[str, object],
    pair_b: Mapping[str, object],
    r1_a: Mapping[str, object],
    r1_b: Mapping[str, object],
) -> dict[str, object]:
    """Require one acquisition execution, valid pairs, and deterministic R1 replay."""
    gates = {
        "S1_exactly_one_acquisition_execution": receipt.get("acquisition_execution_count") == 1,
        "S2_exporter_did_not_read_ground_truth": receipt.get("ground_truth_read_by_exporter") is False,
        "S3_exporter_did_not_compute_quality": receipt.get("quality_metrics_computed") is False,
        "S4_both_pairs_are_valid": pair_a.get("status") == pair_b.get("status") == "VALID",
        "S5_pairs_use_same_candidate_set": (
            isinstance(pair_a.get("candidate_set_fingerprint"), str)
            and pair_a.get("candidate_set_fingerprint") == pair_b.get("candidate_set_fingerprint")
            and pair_a.get("candidate_count") == pair_b.get("candidate_count") == receipt.get("candidate_count")
        ),
        "S6_r1_output_fingerprint_replays": (
            isinstance(r1_a.get("output_fingerprint"), str)
            and r1_a.get("output_fingerprint") == r1_b.get("output_fingerprint")
        ),
        "S7_r1_semantic_fingerprint_replays": (
            isinstance(r1_a.get("semantic_fingerprint"), str)
            and r1_a.get("semantic_fingerprint") == r1_b.get("semantic_fingerprint")
        ),
        "S8_r1_candidate_set_is_identical": (
            r1_a.get("candidate_set_fingerprint") == r1_b.get("candidate_set_fingerprint")
            == pair_a.get("candidate_set_fingerprint")
        ),
        "S9_real_scorer_invoked_twice": (
            r1_a.get("status") == r1_b.get("status") == "COMPLETE"
            and r1_a.get("scorer_invoked") is True
            and r1_b.get("scorer_invoked") is True
        ),
        "S10_pair_semantics_replay": (
            isinstance(pair_a.get("semantic_fingerprint"), str)
            and pair_a.get("semantic_fingerprint") == pair_b.get("semantic_fingerprint")
        ),
    }
    status = "PASS" if all(gates.values()) else "FAIL"
    return {
        "schema_version": 1,
        "protocol": "reranking-r0-r1-v1",
        "smoke": "006-infrastructure",
        "status": status,
        "source_run_id": receipt.get("source_run_id"),
        "candidate_count": receipt.get("candidate_count"),
        "gates": gates,
        "quality_evidence_used": False,
        "ground_truth_used": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--pair-a", type=Path, required=True)
    parser.add_argument("--pair-b", type=Path, required=True)
    parser.add_argument("--r1-a", type=Path, required=True)
    parser.add_argument("--r1-b", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = validate_smoke(
        _load(args.receipt),
        _load(args.pair_a),
        _load(args.pair_b),
        _load(args.r1_a),
        _load(args.r1_b),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(result["status"])
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
