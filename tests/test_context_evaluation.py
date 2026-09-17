"""Tests for the evaluator-only context engineering North Star contract."""

from __future__ import annotations

import pytest

from benchmarks.evaluation.core import ContextEvaluationError, build_context_evaluation


def _raw_evaluation(*, measurement_mode: str = "token_weighted") -> dict:
    return {
        "benchmark_id": "006-family-hybrid",
        "scenario_id": "006",
        "source_execution": {
            "execution_identity": "sha256:" + "a" * 64,
            "repository_sha": "b" * 40,
            "manifest_fingerprint": "sha256:" + "c" * 64,
            "historical_source": None,
        },
        "evaluator": {
            "annotation_version": "north-star-v1",
            "annotation_fingerprint": "sha256:" + "d" * 64,
            "measurement_mode": measurement_mode,
            "implementation_version": "issue-204-v1",
        },
        "controls": {
            "corpus": {
                "id": "006",
                "repository": "oalangomes/NeuroTrack_MS",
                "revision": "74ce3244956a65baed61f1dae6f498cb2be4f3b7",
                "checksum": None,
            },
            "acquisition_budget": {"candidate_count": 80, "provider_count": 3},
            "context_budget": {"unit": "tokens", "limit": 4000},
            "projection_fingerprint": "sha256:projection-v3",
            "treatment_identity": "hybrid-rrf-k60",
            "runtime_config_fingerprint": None,
        },
        "needs": [
            {
                "need_id": "need-1",
                "system_status": "covered",
                "required_evidence_groups": [
                    {
                        "group_id": "service-behavior",
                        "alternatives": [
                            {"evidence_id": "service.py", "description": None},
                            {"evidence_id": "service-alt.py", "description": None},
                        ],
                    },
                    {
                        "group_id": "controller-contract",
                        "alternatives": [
                            {"evidence_id": "controller.py", "description": None}
                        ],
                    },
                ],
                "context_items": [
                    {
                        "evidence_id": "service.py",
                        "classification": "required",
                        "token_count": 100,
                        "equivalence_group": "service-behavior",
                        "duplicate": False,
                    },
                    {
                        "evidence_id": "support.md",
                        "classification": "supporting",
                        "token_count": 50,
                        "equivalence_group": None,
                        "duplicate": False,
                    },
                    {
                        "evidence_id": "noise.md",
                        "classification": "irrelevant",
                        "token_count": 25,
                        "equivalence_group": None,
                        "duplicate": False,
                    },
                    {
                        "evidence_id": "service-copy.py",
                        "classification": "supporting",
                        "token_count": 25,
                        "equivalence_group": "service-behavior",
                        "duplicate": True,
                    },
                ],
                "stage_attribution": {
                    "stage": "context_projector",
                    "reason": "controller evidence did not reach bounded ContextView",
                },
            },
            {
                "need_id": "need-2",
                "system_status": "unresolved",
                "required_evidence_groups": [
                    {
                        "group_id": "test-behavior",
                        "alternatives": [
                            {"evidence_id": "test_service.py", "description": None}
                        ],
                    }
                ],
                "context_items": [
                    {
                        "evidence_id": "test_service.py",
                        "classification": "required",
                        "token_count": 100,
                        "equivalence_group": "test-behavior",
                        "duplicate": False,
                    },
                    {
                        "evidence_id": "unknown.md",
                        "classification": "unclassified",
                        "token_count": 100,
                        "equivalence_group": None,
                        "duplicate": False,
                    },
                ],
                "stage_attribution": {"stage": "unknown", "reason": None},
            },
        ],
        "comparability": {"status": "comparable", "reasons": []},
        "operational": {
            "total_latency_ms": 1200.0,
            "evaluation_latency_ms": 5.0,
            "estimated_cost": None,
            "cost_unit": None,
        },
        "instrumentation_gaps": [],
    }


def test_build_context_evaluation_computes_required_and_quality_metrics() -> None:
    artifact = build_context_evaluation(_raw_evaluation())

    first = artifact["needs"][0]
    assert first["required_evidence_groups"][0]["covered"] is True
    assert first["required_evidence_groups"][0]["matched_evidence_ids"] == ["service.py"]
    assert first["required_evidence_groups"][1]["covered"] is False
    assert first["metrics"] == pytest.approx(
        {
            "required_evidence_coverage": 0.5,
            "useful_context_yield": 0.75,
            "irrelevant_context_ratio": 0.125,
            "duplicate_context_ratio": 0.125,
            "false_coverage": True,
            "unresolved": False,
        }
    )


def test_aggregate_reports_macro_and_micro_without_hiding_required_groups() -> None:
    artifact = build_context_evaluation(_raw_evaluation())

    macro = artifact["aggregate"]["macro"]
    assert macro["required_evidence_coverage"] == pytest.approx(0.75)
    assert macro["useful_context_yield"] == pytest.approx(0.625)
    assert macro["irrelevant_context_ratio"] == pytest.approx(0.0625)
    assert macro["duplicate_context_ratio"] == pytest.approx(0.0625)
    assert macro["false_coverage_rate"] == pytest.approx(1.0)
    assert macro["unresolved_need_rate"] == pytest.approx(0.5)

    micro = artifact["aggregate"]["micro"]
    assert micro["required_evidence_coverage"] == pytest.approx(2 / 3)
    assert micro["useful_context_yield"] == pytest.approx(0.625)
    assert micro["irrelevant_context_ratio"] == pytest.approx(0.0625)
    assert micro["duplicate_context_ratio"] == pytest.approx(0.0625)
    assert micro["false_coverage_rate"] == pytest.approx(1.0)
    assert micro["unresolved_need_rate"] == pytest.approx(0.5)


def test_item_weighted_approximation_does_not_require_token_counts() -> None:
    raw = _raw_evaluation(measurement_mode="item_weighted_approximation")
    for need in raw["needs"]:
        for item in need["context_items"]:
            item["token_count"] = None

    artifact = build_context_evaluation(raw)

    assert artifact["evaluator"]["measurement_mode"] == "item_weighted_approximation"
    assert artifact["needs"][0]["metrics"]["useful_context_yield"] == pytest.approx(0.5)


def test_token_weighted_mode_fails_closed_without_token_count() -> None:
    raw = _raw_evaluation()
    raw["needs"][0]["context_items"][0]["token_count"] = None

    with pytest.raises(ContextEvaluationError, match="requires non-negative integer token_count"):
        build_context_evaluation(raw)


def test_evaluation_identity_is_deterministic() -> None:
    first = build_context_evaluation(_raw_evaluation())
    second = build_context_evaluation(_raw_evaluation())

    assert first["evaluation_identity"] == second["evaluation_identity"]
    assert first["evaluation_identity"].startswith("sha256:")


def test_false_coverage_zero_denominator_is_not_applicable() -> None:
    raw = _raw_evaluation()
    for need in raw["needs"]:
        need["system_status"] = "unresolved"

    artifact = build_context_evaluation(raw)

    assert artifact["aggregate"]["macro"]["false_coverage_rate"] is None
    assert artifact["aggregate"]["micro"]["false_coverage_rate"] is None
