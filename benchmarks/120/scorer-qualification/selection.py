#!/usr/bin/env python3
"""Select the #120 primary scorer from qualification reports only."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


PROTOCOL = "reranking-scorer-selection-v1"
QUALIFICATION_PROTOCOL = "reranking-scorer-qualification-v1"
MATERIALITY_RATIO = 1.10
EXPECTED_RUNTIME = {
    "device": "cpu",
    "python_prefix": "3.11.",
    "torch_prefix": "2.7.1",
    "transformers": "4.51.3",
    "sentencepiece": "0.2.0",
    "safetensors": "0.5.3",
}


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


def _mapping(report: dict[str, object], name: str) -> dict[str, object]:
    value = report.get(name)
    if not isinstance(value, dict):
        raise ValueError(f"qualification report is missing {name} metadata")
    return value


def _metric(report: dict[str, object], name: str) -> float:
    measurements = _mapping(report, "measurements")
    value = measurements.get(name)
    if not isinstance(value, (int, float)):
        raise ValueError(f"PASS report is missing numeric measurements.{name}")
    return float(value)


def _scorer(report: dict[str, object]) -> dict[str, object]:
    return _mapping(report, "scorer")


def _qualification_violations(report: dict[str, object]) -> list[str]:
    violations: list[str] = []
    if report.get("protocol") != QUALIFICATION_PROTOCOL:
        violations.append("qualification_protocol_mismatch")
    gates = report.get("gates")
    if not isinstance(gates, dict) or not gates or not all(value is True for value in gates.values()):
        violations.append("qualification_gates_not_all_true")
    measurements = report.get("measurements")
    if not isinstance(measurements, dict) or measurements.get("large_candidate_count") != 80:
        violations.append("large_candidate_count_not_80")
    environment = report.get("environment")
    if not isinstance(environment, dict):
        violations.append("environment_missing")
        return violations
    if environment.get("device") != EXPECTED_RUNTIME["device"]:
        violations.append("device_drift")
    if not str(environment.get("python", "")).startswith(EXPECTED_RUNTIME["python_prefix"]):
        violations.append("python_version_drift")
    if not str(environment.get("torch", "")).startswith(EXPECTED_RUNTIME["torch_prefix"]):
        violations.append("torch_version_drift")
    for name in ("transformers", "sentencepiece", "safetensors"):
        if environment.get(name) != EXPECTED_RUNTIME[name]:
            violations.append(f"{name}_version_drift")
    return violations


def _pair_violations(
    first: dict[str, object],
    second: dict[str, object],
) -> list[str]:
    violations: list[str] = []
    first_fixture = _mapping(first, "fixture")
    second_fixture = _mapping(second, "fixture")
    if first_fixture.get("sha256") != second_fixture.get("sha256"):
        violations.append("fixture_fingerprint_mismatch")

    first_fingerprints = _mapping(first, "fingerprints")
    second_fingerprints = _mapping(second, "fingerprints")
    if first_fingerprints.get("large_candidate_set") != second_fingerprints.get(
        "large_candidate_set"
    ):
        violations.append("large_candidate_set_fingerprint_mismatch")

    first_query = _mapping(first, "query_serialization")
    second_query = _mapping(second, "query_serialization")
    for field in ("serializer_id", "serializer_version", "fingerprint", "text"):
        if first_query.get(field) != second_query.get(field):
            violations.append(f"query_serialization_{field}_mismatch")

    first_environment = _mapping(first, "environment")
    second_environment = _mapping(second, "environment")
    for field in (
        "python",
        "platform",
        "machine",
        "device",
        "torch",
        "transformers",
        "sentencepiece",
        "safetensors",
    ):
        if first_environment.get(field) != second_environment.get(field):
            violations.append(f"environment_{field}_mismatch")
    return violations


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
    pass_reports = [report for _path, report in entries if report.get("status") == "PASS"]
    violations = [
        f"{_scorer(report).get('key')}:{violation}"
        for report in pass_reports
        for violation in _qualification_violations(report)
    ]
    if len(pass_reports) == 2:
        violations.extend(_pair_violations(pass_reports[0], pass_reports[1]))
    eligible = [] if violations else pass_reports

    result: dict[str, object] = {
        "protocol": PROTOCOL,
        "qualification_protocol": QUALIFICATION_PROTOCOL,
        "materiality_ratio": MATERIALITY_RATIO,
        "expected_runtime": EXPECTED_RUNTIME,
        "comparability_violations": violations,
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
            "all qualification and comparability gates",
            "material 80-candidate median latency",
            "material peak RSS",
            "predeclared integration complexity",
            "stable scorer-key tie break",
        ],
    }

    if violations:
        result.update(
            {
                "status": "INVALID",
                "reason": "qualification reports violate frozen comparability constraints",
                "selected_scorer": None,
            }
        )
    elif not eligible:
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
        environment = _mapping(selected, "environment")
        query = _mapping(selected, "query_serialization")
        fingerprints = _mapping(selected, "fingerprints")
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
                    "qualification_environment": environment,
                },
                "qualification_capture": {
                    "fixture_sha256": _mapping(selected, "fixture")["sha256"],
                    "candidate_set_fingerprint": fingerprints["large_candidate_set"],
                    "query_serializer_id": query["serializer_id"],
                    "query_serializer_version": query["serializer_version"],
                    "query_fingerprint": query["fingerprint"],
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
