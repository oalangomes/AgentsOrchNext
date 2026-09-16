#!/usr/bin/env python3
"""Validate a Benchmark 006-family execution without 006-only scientific conclusions."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
NATIVE_ROOT = ROOT / "benchmarks" / "006" / "native"
sys.path.insert(0, str(NATIVE_ROOT))
import validate as native_validate  # type: ignore[import-not-found]  # noqa: E402


def _scenario_truth(truth_path: Path, scenario_id: str) -> dict[str, Any]:
    payload = json.loads(truth_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("family ground truth must be a JSON object")
    scenarios = payload.get("scenarios")
    if isinstance(scenarios, dict):
        selected = scenarios.get(scenario_id)
        if not isinstance(selected, dict):
            raise ValueError(f"family ground truth missing scenario {scenario_id!r}")
        return dict(selected)
    return payload


def validate_family(
    execution_path: Path,
    truth_path: Path,
    *,
    scenario_id: str,
) -> tuple[bool, dict[str, Any]]:
    """Reuse frozen native invariants and emit scenario-neutral family metrics."""
    selected_truth = _scenario_truth(truth_path, scenario_id)
    with tempfile.TemporaryDirectory(prefix="agentsorch-006-family-validation-") as temp_dir:
        selected_path = Path(temp_dir) / "ground-truth.json"
        selected_path.write_text(
            json.dumps(selected_truth, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        valid, result = native_validate.validate(execution_path, selected_path)

    transformed = dict(result)
    transformed["benchmark"] = f"006-family-context-resolution-v1:{scenario_id}"
    transformed["scenario_id"] = scenario_id

    metrics = transformed.get("metrics")
    if isinstance(metrics, dict):
        metrics = dict(metrics)
        metrics.pop("historical_arm_a", None)
        metrics.pop("product_goal_3_of_3_false_coverage_zero", None)
        initial = metrics.get("native_initial")
        final = metrics.get("native_final")
        false_total = metrics.get("false_coverage_total")
        all_recovered = False
        if isinstance(final, dict):
            recovered = final.get("recovered")
            total = final.get("total")
            all_recovered = (
                isinstance(recovered, int)
                and isinstance(total, int)
                and total > 0
                and recovered == total
            )
        metrics["all_ground_truth_recovered_false_coverage_zero"] = (
            all_recovered and false_total == 0
        )
        if isinstance(initial, dict):
            initial = dict(initial)
            initial["metric_name"] = (
                "Initial GT recovery under frozen Benchmark 006-family retrieval budgets"
            )
            metrics["native_initial"] = initial
        transformed["metrics"] = metrics

    verdict = transformed.get("verdict")
    if isinstance(verdict, dict):
        verdict = dict(verdict)
        verdict.pop("controlled_arm_a_b_measurement", None)
        verdict["controlled_family_measurement"] = "valid" if valid else "invalid"
        transformed["verdict"] = verdict

    return valid, transformed


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate one Benchmark 006-family execution")
    parser.add_argument("execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    valid, result = validate_family(
        args.execution.resolve(),
        args.ground_truth.resolve(),
        scenario_id=args.scenario,
    )
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
