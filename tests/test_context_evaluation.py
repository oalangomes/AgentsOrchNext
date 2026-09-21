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
                    },
                    {
                        "evidence_id": "support.md",
                        "classification": "supporting",
                        "token_count": 50,
                        "equivalence_group": None,
                    },
                    {
                        "evidence_id": "noise.md",
                        "classification": "irrelevant",
                        "token_count": 25,
                        "equivalence_group": None,
                    },
                    {
                        "evidence_id": "service-copy.py",
                        "classification": "supporting",
                        "token_count": 25,
                        "equivalence_group": "service-behavior",
                    },
                ],
                "stage_observation": {
                    "acquired_evidence_ids": ["service.py", "controller.py"],
                    "ranked_evidence_ids": ["service.py", "controller.py"],
                    "selected_evidence_ids": ["service.py", "controller.py"],
                    "satisfying_evidence_ids": ["service.py", "controller.py"],
                    "executor_status": "not_evaluated",
                    "projection_status": "completed",
                    "projection_blocker_need_ids": [],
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
                    },
                    {
                        "evidence_id": "unknown.md",
                        "classification": "unclassified",
                        "token_count": 100,
                        "equivalence_group": None,
                    },
                ],
                "stage_observation": {
                    "acquired_evidence_ids": ["test_service.py"],
                    "ranked_evidence_ids": ["test_service.py"],
                    "selected_evidence_ids": ["test_service.py"],
                    "satisfying_evidence_ids": ["test_service.py"],
                    "executor_status": "not_evaluated",
                },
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
    assert first["metrics"]["required_evidence_coverage"] == pytest.approx(0.5)
    assert first["metrics"]["useful_context_yield"] == pytest.approx(0.75)
    assert first["metrics"]["irrelevant_context_ratio"] == pytest.approx(0.125)
    assert first["metrics"]["duplicate_context_ratio"] == pytest.approx(0.125)
    assert first["metrics"]["false_coverage"] is True
    assert first["metrics"]["unresolved"] is False


def test_duplicate_ratio_is_derived_from_equivalence_not_caller_boolean() -> None:
    raw = _raw_evaluation()
    raw["needs"][0]["context_items"][-1]["duplicate"] = False

    artifact = build_context_evaluation(raw)

    copied = artifact["needs"][0]["context_items"][-1]
    assert copied["duplicate"] is True
    assert artifact["needs"][0]["metrics"]["duplicate_context_ratio"] == pytest.approx(
        0.125
    )


def test_satisfying_evidence_missing_from_context_is_context_projector_loss() -> None:
    artifact = build_context_evaluation(_raw_evaluation())

    assert artifact["needs"][0]["failure_attributions"] == [
        {
            "group_id": "controller-contract",
            "stage": "context_projector",
            "reason": (
                "acceptable satisfying evidence was absent from the bounded ContextView"
            ),
        }
    ]
    assert artifact["instrumentation_gaps"] == []


def test_selected_evidence_that_does_not_satisfy_is_not_projector_loss() -> None:
    raw = _raw_evaluation()
    raw["needs"][0]["stage_observation"]["satisfying_evidence_ids"] = ["service.py"]

    artifact = build_context_evaluation(raw)

    attribution = artifact["needs"][0]["failure_attributions"][0]
    assert attribution["stage"] == "satisfaction"
    assert "not recorded as satisfying evidence" in attribution["reason"]


def test_failure_attribution_distinguishes_acquisition_ranking_and_selection() -> None:
    cases = [
        ("acquisition", [], [], []),
        ("ranking_fusion", ["controller.py"], [], []),
        ("resolver_selection", ["controller.py"], ["controller.py"], []),
    ]

    for expected_stage, acquired, ranked, selected in cases:
        raw = _raw_evaluation()
        observation = raw["needs"][0]["stage_observation"]
        observation["acquired_evidence_ids"] = ["service.py", *acquired]
        observation["ranked_evidence_ids"] = ["service.py", *ranked]
        observation["selected_evidence_ids"] = ["service.py", *selected]
        observation["satisfying_evidence_ids"] = ["service.py"]

        artifact = build_context_evaluation(raw)

        attribution = artifact["needs"][0]["failure_attributions"][0]
        assert attribution["stage"] == expected_stage


def test_missing_satisfaction_telemetry_does_not_guess_projector_or_satisfaction() -> None:
    raw = _raw_evaluation()
    raw["needs"][0]["stage_observation"]["satisfying_evidence_ids"] = None

    artifact = build_context_evaluation(raw)

    attribution = artifact["needs"][0]["failure_attributions"][0]
    assert attribution["stage"] == "unknown"
    assert artifact["instrumentation_gaps"] == [
        "need-1: stage attribution unavailable for required group controller-contract"
    ]


def test_missing_all_stage_telemetry_remains_unknown_and_records_gap() -> None:
    raw = _raw_evaluation()
    raw["needs"][0].pop("stage_observation")

    artifact = build_context_evaluation(raw)

    attribution = artifact["needs"][0]["failure_attributions"][0]
    assert attribution["stage"] == "unknown"
    assert artifact["instrumentation_gaps"] == [
        "need-1: stage attribution unavailable for required group controller-contract"
    ]


def test_executor_failure_is_attributed_only_after_required_context_is_complete() -> None:
    raw = _raw_evaluation()
    first = raw["needs"][0]
    first["context_items"].append(
        {
            "evidence_id": "controller.py",
            "classification": "required",
            "token_count": 100,
            "equivalence_group": "controller-contract",
        }
    )
    first["stage_observation"]["executor_status"] = "failed"

    artifact = build_context_evaluation(raw)

    assert artifact["needs"][0]["metrics"]["required_evidence_coverage"] == pytest.approx(
        1.0
    )
    assert artifact["needs"][0]["failure_attributions"] == [
        {
            "group_id": None,
            "stage": "executor",
            "reason": (
                "required ContextView evidence was complete but observed executor status failed"
            ),
        }
    ]


def test_stage_observation_fails_closed_when_selection_invents_ranked_evidence() -> None:
    raw = _raw_evaluation()
    raw["needs"][0]["stage_observation"] = {
        "acquired_evidence_ids": ["service.py"],
        "ranked_evidence_ids": ["service.py"],
        "selected_evidence_ids": ["service.py", "controller.py"],
        "satisfying_evidence_ids": [],
        "executor_status": "not_evaluated",
        "projection_status": "completed",
        "projection_blocker_need_ids": [],
    }

    with pytest.raises(ContextEvaluationError, match="must be a subset of ranked evidence"):
        build_context_evaluation(raw)


def test_completed_projection_with_required_coverage_loss_is_projector_failure() -> None:
    raw = _raw_evaluation()
    need = raw["needs"][0]
    need["system_status"] = "unresolved"
    need["context_items"] = []
    need["stage_observation"]["projection_status"] = (
        "completed_required_coverage_lost"
    )
    need["stage_observation"]["projection_blocker_need_ids"] = ["need-1"]

    artifact = build_context_evaluation(raw)

    evaluated = artifact["needs"][0]
    assert evaluated["metrics"]["false_coverage"] is False
    assert evaluated["failure_attributions"] == [
        {
            "group_id": "service-behavior",
            "stage": "context_projector",
            "reason": (
                "ContextView projection completed but post-projection "
                "RequirementSatisfaction lost required coverage"
            ),
        },
        {
            "group_id": "controller-contract",
            "stage": "context_projector",
            "reason": (
                "ContextView projection completed but post-projection "
                "RequirementSatisfaction lost required coverage"
            ),
        },
    ]


def test_satisfying_evidence_with_blocked_projection_is_lifecycle_gate_not_false_coverage() -> None:
    raw = _raw_evaluation()
    need = raw["needs"][0]
    need["context_items"] = []
    need["stage_observation"]["projection_status"] = (
        "not_attempted_required_need_unresolved"
    )
    need["stage_observation"]["projection_blocker_need_ids"] = ["need-tests"]

    artifact = build_context_evaluation(raw)

    evaluated = artifact["needs"][0]
    assert evaluated["metrics"]["false_coverage"] is None
    assert evaluated["failure_attributions"] == [
        {
            "group_id": "service-behavior",
            "stage": "lifecycle_gate",
            "reason": (
                "ContextView projection was not attempted because another required "
                "ContextNeed remained unresolved"
            ),
        },
        {
            "group_id": "controller-contract",
            "stage": "lifecycle_gate",
            "reason": (
                "ContextView projection was not attempted because another required "
                "ContextNeed remained unresolved"
            ),
        },
    ]
    assert artifact["aggregate"]["macro"]["false_coverage_rate"] is None
    assert artifact["aggregate"]["micro"]["false_coverage_rate"] is None


def test_empty_context_view_has_zero_required_coverage_and_undefined_yield() -> None:
    raw = _raw_evaluation()
    need = raw["needs"][0]
    need["system_status"] = "unresolved"
    need["context_items"] = []
    need["stage_observation"]["satisfying_evidence_ids"] = []

    artifact = build_context_evaluation(raw)

    metrics = artifact["needs"][0]["metrics"]
    assert metrics["required_evidence_coverage"] == 0.0
    assert metrics["useful_context_yield"] is None
    assert metrics["irrelevant_context_ratio"] is None
    assert metrics["duplicate_context_ratio"] is None
    assert metrics["false_coverage"] is False
    assert metrics["unresolved"] is True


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
