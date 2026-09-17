"""Boundary regressions for evaluator-only Benchmark 006-family integration."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "benchmarks" / "006" / "family"


@pytest.mark.parametrize(
    "script_name",
    ["run-solr-lexical.sh", "run-solr-dense.sh", "run-solr-hybrid.sh"],
)
def test_solr_family_north_star_evaluator_runs_only_after_runtime_validation(
    script_name: str,
) -> None:
    script = (FAMILY / script_name).read_text(encoding="utf-8")

    run_position = script.index('"$FAMILY_ROOT/run.py"')
    artifact_check_position = script.index('"$FAMILY_ROOT/check_artifact.py"')
    validation_position = script.index('"$FAMILY_ROOT/validate.py"')
    evaluation_position = script.index('"$FAMILY_ROOT/evaluate-context.sh"')

    assert run_position < artifact_check_position < validation_position < evaluation_position


def test_evaluator_ground_truth_is_confined_to_post_execution_helper() -> None:
    helper = (FAMILY / "evaluate-context.sh").read_text(encoding="utf-8")
    runtime = (FAMILY / "run.py").read_text(encoding="utf-8")

    assert "ground-truth.json" in helper
    assert "benchmarks.evaluation.native_execution" in helper
    assert "ground-truth.json" not in runtime
    assert "benchmarks.evaluation" not in runtime


def test_post_execution_helper_writes_inside_driver_artifact_payload() -> None:
    helper = (FAMILY / "evaluate-context.sh").read_text(encoding="utf-8")

    assert '--output "$ARTIFACT_DIR/context-evaluation.json"' in helper
    assert '--execution "$ARTIFACT_DIR/execution.json"' in helper
    assert '--retrieval-arm "$ARTIFACT_DIR/retrieval-arm.json"' in helper
