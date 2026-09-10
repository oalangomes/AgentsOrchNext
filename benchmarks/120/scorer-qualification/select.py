#!/usr/bin/env python3
"""Select the #120 primary scorer from qualification reports only."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


PROTOCOL = "reranking-scorer-selection-v1"
MATERIALITY_RATIO = 1.10


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def _read(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"qualification report {path} must be an object")
    return value


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _metric(report: dict[str, object], name: str) -> float:
    measurements = report.get("measurements")
    if not isinstance(measurements, dict):
        raise ValueError(f"PASS report is missing measurements.{name}")
    value = measurements.get(name)
    if not isinstance(value, (int, float)):
        raise ValueError(f"PASS report is missing numeric measurements.{name}")
    return float(value)


def _scorer(report: dict[str, object]) -> dict[str, object]:
    value = report.get("scorer")
    if not isinstance(value, dict):
        raise ValueError("qualification report is missing scorer metadata")
    return value


def _materially_lower(left: float, right: float) -> bool:
    if left < 0 or right < 0:
        raise ValueError("qualification operational metrics cannot be negative")
    if right == 0:
        return False
    return left * MATERIALITY_RATIO < right


def _select(eligible: list[dict[str, object]]) -> tuple[dict[str, object], str]:
    if len(eligible) == 1:
        return eligible[0], "only candidate passing all qualification gates"
    if len(eligible) != 2:
        raise ValueError("selection v1 requires the frozen two-candidate shortlist")

    first, second = eligible
    first_latency = _metric(first, "large_median_ms")
    second_latency = _metric(second, "large_median_ms")
    if _materially_lower(first_latency, second_latency):
        return first, "materially lower 80-candidate median latency (>10% margin)"
    if _materially_lower(second_latency, first_latency):
        return second, "materially lower 80-candidate median latency (>10% margin)"

    first_memory = _metric(first, "peak_rss_mib")
    second_memory = _metric(second, "peak_rss_mib")
    if _materially_lower(first_memory, second_memory):
        return first, "latency within 10%; materially lower peak RSS (>10% margin)"
    if _materially_lower(second_memory, first_memory):
        return second, "latency within 10%; materially lower peak RSS (>10% margin)"

    first_spec = _scorer(first)
    second_spec = _scorer(second)
    first_complexity = int(first_spec["integration_complexity_rank"])
    second_complexity = int(second_spec["integration_complexity_rank"])
    if first_complexity != second_complexity:
        selected = first if first_complexity < second_complexity else second
        return selected, "latency/memory within 10%; lower predeclared integration complexity"

    selected = min(eligible, key=lambda item: str(_scorer(item)["key"]))
    return selected, "all operational criteria tied; stable scorer-key ordering"


def main() -> int:
    args = _parse_args()
    if len(args.reports) != 2:
        raise ValueError("selection v1 requires exactly two qualification reports")

    entries = [(path, _read(path)) for path in args.reports]
    eligible = [report for _path, report in entries if report.get("status") == "PASS"]
    result: dict[str, object] = {
        "protocol": PROTOCOL,
        "materiality_ratio": MATERIALITY_RATIO,
        "selection_inputs": [
            {
                "path": str(path),
                "sha256": _digest(path),
                "status": report.get("status"),
                "scorer": _scorer(report),
            }
            for path, report in entries
        ],
        "quality_evidence_used": False,
        "target_corpus_ground_truth_used": False,
        "selection_order": [
            "all qualification gates",
            "material 80-candidate median latency",
            "material peak RSS",
            "predeclared integration complexity",
            "stable scorer-key tie break",
        ],
    }

    if not eligible:
        result.update(
            {
                "status": "INCONCLUSIVE",
                "reason": "no candidate passed all qualification gates",
                "selected_scorer": None,
            }
        )
    else:
        selected, reason = _select(eligible)
        scorer = _scorer(selected)
        result.update(
            {
                "status": "FROZEN",
                "reason": reason,
                "selected_scorer": {
                    "scorer_id": scorer["scorer_id"],
                    "scorer_version": scorer["scorer_version"],
                    "model_id": scorer["model_id"],
                    "model_revision": scorer["model_revision"],
                    "adapter_kind": scorer["adapter_kind"],
                    "parameters": scorer["parameters"],
                    "qualification_device": next(
                        report["environment"]["device"]
                        for report in eligible
                        if _scorer(report)["key"] == scorer["key"]
                    ),
                },
                "experiment_contract": {
                    "protocol": "reranking-r0-r1-v1",
                    "query_serializer_id": "agentsorch.rerank-query",
                    "query_serializer_version": "1",
                    "window_rule": "min(80, captured_candidate_count)",
                    "product_promoted": False,
                },
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
