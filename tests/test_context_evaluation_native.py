"""Regression tests for post-execution native ContextEvaluationEvidence adaptation."""

from __future__ import annotations

import pytest

from benchmarks.evaluation.native_execution import (
    annotation_fingerprint,
    build_native_context_evaluation,
    treatment_identity,
)


def _annotations() -> dict:
    return {
        "schema_version": 1,
        "scenarios": {
            "006": {
                "ground_truth_sources": ["service.py"],
                "satisfying_sources": {
                    "implementation": ["service.py"],
                    "tests": ["service.test.py"],
                },
            }
        },
    }


def _execution(*, satisfied: bool = False, with_view: bool = False) -> dict:
    candidates = [
        {"id": "cand-service", "source": "service.py"},
        {"id": "cand-noise", "source": "noise.md"},
    ]
    need = {
        "id": "need-implementation",
        "status": "satisfied" if satisfied else "unresolved",
        "requirement": "required",
        "provenance": {"benchmark_role": "implementation"},
    }
    context_view = None
    if with_view:
        context_view = {
            "schema_version": 2,
            "id": "view-1",
            "checksum": "sha256:" + "1" * 64,
            "context_need_refs": ["need-implementation"],
            "evidence_refs": ["cand-service", "cand-noise"],
            "projection": {
                "actions": [
                    {
                        "item_id": "cand-service",
                        "action": "included",
                        "reason": "selected",
                        "tokens": 100,
                    },
                    {
                        "item_id": "cand-noise",
                        "action": "included",
                        "reason": "selected",
                        "tokens": 50,
                    },
                ]
            },
            "budget_usage": {"code": 150},
            "limits": {"max_input_tokens": 4000},
        }

    return {
        "identity": {
            "agentsorch_commit": "a" * 40,
            "corpus_repository": "oalangomes/NeuroTrack_MS",
            "corpus_revision": "b" * 40,
            "corpus_checksum": "c" * 64,
            "temporary_config_checksum": "sha256:" + "d" * 64,
        },
        "controls": {
            "configured_providers": ["solr-knowledge"],
            "max_candidates_per_provider": 80,
            "max_candidates": 100,
            "context_projection_tokens": 4000,
            "projection_fingerprint": "sha256:" + "e" * 64,
        },
        "context_needs": [need],
        "production_audits": {
            "context_resolution": {
                "report": {
                    "candidates": candidates,
                    "providers": [
                        {
                            "provider": "solr-knowledge",
                            "metadata": {
                                "context_need_ref": "need-implementation",
                                "candidate_order_before_cutoff": [
                                    {"source": "service.py"},
                                    {"source": "noise.md"},
                                ],
                            },
                            "candidates": candidates,
                        }
                    ],
                    "selected": candidates,
                    "need_resolution": {
                        "candidate_need_associations": [
                            {
                                "candidate_id": "cand-service",
                                "context_need_ref": "need-implementation",
                            },
                            {
                                "candidate_id": "cand-noise",
                                "context_need_ref": "need-implementation",
                            },
                        ],
                        "candidate_need_evaluations": [
                            {
                                "candidate_id": "cand-service",
                                "requirement_id": "need-implementation",
                                "source": "service.py",
                                "satisfied": satisfied,
                            },
                            {
                                "candidate_id": "cand-noise",
                                "requirement_id": "need-implementation",
                                "source": "noise.md",
                                "satisfied": False,
                            },
                        ],
                    },
                }
            }
        },
        "final_state": {
            "context_needs": [need],
            "context_view": context_view,
            "executor_calls": 0,
            "execution_result_produced": False,
            "stage_block_reasons": [],
        },
    }


def _evaluate(execution: dict) -> dict:
    return build_native_context_evaluation(
        execution=execution,
        annotations=_annotations(),
        scenario_id="006",
        benchmark_id="006-family-context-north-star",
        retrieval_arm={
            "backend": "solr",
            "retrieval_mode": "hybrid",
            "candidate_budget": 80,
            "fusion_strategy": "rrf",
            "rrf_k": 60,
        },
    )


def test_selected_required_evidence_that_fails_requirement_is_satisfaction_loss() -> None:
    artifact = _evaluate(_execution(satisfied=False, with_view=False))

    need = artifact["needs"][0]
    assert need["stage_observation"]["selected_evidence_ids"] == ["noise.md", "service.py"]
    assert need["stage_observation"]["satisfying_evidence_ids"] == []
    assert need["failure_attributions"] == [
        {
            "group_id": "implementation-satisfying-evidence",
            "stage": "satisfaction",
            "reason": "acceptable selected evidence was not recorded as satisfying evidence",
        }
    ]
    assert need["metrics"]["required_evidence_coverage"] == 0.0
    assert need["metrics"]["useful_context_yield"] is None
    assert artifact["aggregate"]["macro"]["unresolved_need_rate"] == 1.0


def test_satisfying_required_evidence_missing_from_completed_view_is_projector_loss() -> None:
    execution = _execution(satisfied=True, with_view=True)
    view = execution["final_state"]["context_view"]
    view["evidence_refs"] = ["cand-noise"]
    view["projection"]["actions"] = [
        {
            "item_id": "cand-noise",
            "action": "included",
            "reason": "selected",
            "tokens": 50,
        }
    ]

    artifact = _evaluate(execution)

    need = artifact["needs"][0]
    assert need["stage_observation"]["projection_status"] == "completed"
    assert need["stage_observation"]["satisfying_evidence_ids"] == ["service.py"]
    assert need["failure_attributions"][0]["stage"] == "context_projector"
    assert need["metrics"]["false_coverage"] is True
    assert artifact["aggregate"]["macro"]["false_coverage_rate"] == 1.0


def test_projection_coverage_loss_is_observed_as_completed_projection() -> None:
    execution = _execution(satisfied=True, with_view=False)
    execution["final_state"]["context_needs"][0]["status"] = "unresolved"
    execution["final_state"]["stage_block_reasons"] = ["projection_coverage_lost"]

    artifact = _evaluate(execution)

    need = artifact["needs"][0]
    assert need["system_status"] == "unresolved"
    assert need["stage_observation"]["projection_status"] == (
        "completed_required_coverage_lost"
    )
    assert need["stage_observation"]["projection_blocker_need_ids"] == [
        "need-implementation"
    ]
    assert need["stage_observation"]["satisfying_evidence_ids"] == ["service.py"]
    assert need["failure_attributions"] == [
        {
            "group_id": "implementation-satisfying-evidence",
            "stage": "context_projector",
            "reason": (
                "ContextView projection completed but post-projection "
                "RequirementSatisfaction lost required coverage"
            ),
        }
    ]
    assert need["metrics"]["false_coverage"] is False


def test_required_unresolved_need_makes_missing_projection_not_applicable() -> None:
    execution = _execution(satisfied=True, with_view=False)
    blocked_need = {
        "id": "need-tests",
        "status": "unresolved",
        "requirement": "required",
        "provenance": {"benchmark_role": "tests"},
    }
    execution["final_state"]["context_needs"].append(blocked_need)
    execution["context_needs"].append(blocked_need)

    artifact = _evaluate(execution)

    implementation = next(
        need for need in artifact["needs"] if need["need_id"] == "need-implementation"
    )
    assert implementation["stage_observation"]["projection_status"] == (
        "not_attempted_required_need_unresolved"
    )
    assert implementation["stage_observation"]["projection_blocker_need_ids"] == [
        "need-tests"
    ]
    assert implementation["metrics"]["false_coverage"] is None
    assert implementation["failure_attributions"][0]["stage"] == "lifecycle_gate"
    assert artifact["aggregate"]["macro"]["false_coverage_rate"] is None
    assert artifact["aggregate"]["macro"]["unresolved_need_rate"] == pytest.approx(0.5)


def test_context_view_projection_tokens_produce_exact_useful_context_yield() -> None:
    artifact = _evaluate(_execution(satisfied=True, with_view=True))

    assert artifact["evaluator"]["measurement_mode"] == "token_weighted"
    need = artifact["needs"][0]
    assert need["metrics"]["required_evidence_coverage"] == 1.0
    assert need["metrics"]["useful_context_yield"] == pytest.approx(2 / 3)
    assert need["metrics"]["irrelevant_context_ratio"] == 0.0
    assert need["context_items"][0]["classification"] == "required"
    assert need["context_items"][1]["classification"] == "unclassified"
    assert artifact["instrumentation_gaps"] == []


def test_missing_context_item_token_evidence_is_labeled_item_approximation() -> None:
    execution = _execution(satisfied=True, with_view=True)
    view = execution["final_state"]["context_view"]
    view["projection"]["actions"][1].pop("tokens")

    artifact = _evaluate(execution)

    assert artifact["evaluator"]["measurement_mode"] == "item_weighted_approximation"
    assert artifact["needs"][0]["metrics"]["useful_context_yield"] == pytest.approx(0.5)
    assert artifact["instrumentation_gaps"] == [
        "ContextView item token accounting unavailable for: cand-noise"
    ]


def test_evaluator_does_not_infer_irrelevance_from_absence_in_ground_truth() -> None:
    artifact = _evaluate(_execution(satisfied=True, with_view=True))

    noise = next(
        item for item in artifact["needs"][0]["context_items"] if item["evidence_id"] == "noise.md"
    )
    assert noise["classification"] == "unclassified"
    assert artifact["needs"][0]["metrics"]["irrelevant_context_ratio"] == 0.0


def test_annotation_and_treatment_fingerprints_are_semantic_and_deterministic() -> None:
    annotations = _annotations()
    reordered = {"scenarios": annotations["scenarios"], "schema_version": 1}
    treatment = {"retrieval_mode": "hybrid", "backend": "solr"}
    treatment_reordered = {"backend": "solr", "retrieval_mode": "hybrid"}

    assert annotation_fingerprint(annotations) == annotation_fingerprint(reordered)
    assert treatment_identity(treatment) == treatment_identity(treatment_reordered)
