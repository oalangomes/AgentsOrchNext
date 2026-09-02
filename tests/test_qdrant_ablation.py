from __future__ import annotations

import runpy
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest


ROOT = Path(__file__).resolve().parents[1]
NATIVE_ROOT = ROOT / "benchmarks" / "006" / "native"
RUNNER = NATIVE_ROOT / "run-qdrant-ablation.sh"
METRICS = NATIVE_ROOT / "ablation_metrics.py"


def test_qdrant_ablation_runner_rejects_invalid_mode() -> None:
    completed = subprocess.run(
        ["bash", str(RUNNER), str(ROOT), "hybrid"],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert completed.returncode == 2
    assert "Invalid ablation mode: hybrid" in completed.stderr
    assert "raw, path-content, structural, projection-v3" in completed.stderr


def test_qdrant_ablation_runner_isolates_collection_and_artifact_by_mode() -> None:
    source = RUNNER.read_text(encoding="utf-8")

    assert 'QDRANT_COLLECTION="${QDRANT_COLLECTION_BASE}-${MODE}"' in source
    assert 'QDRANT_ARTIFACT_SUFFIX="qdrant-ablation-${MODE}"' in source


def test_ablation_metrics_report_vector_ranks_recovery_and_context_statuses() -> None:
    build_metrics = cast(
        Callable[[dict[str, Any], dict[str, Any], str], dict[str, Any]],
        runpy.run_path(str(METRICS))["build_metrics"],
    )
    execution = {
        "context_needs": [
            {
                "id": "need-implementation",
                "provenance": {"benchmark_role": "implementation"},
            },
            {
                "id": "need-tests",
                "provenance": {"benchmark_role": "tests"},
            },
        ],
        "final_state": {
            "context_needs": [
                {"id": "need-implementation", "status": "unresolved"},
                {"id": "need-tests", "status": "unresolved"},
            ]
        },
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [
                        {
                            "provider": "solr-knowledge",
                            "mode": "discovery",
                            "candidates": [{"source": "a.py"}],
                            "metadata": {
                                "backend": "qdrant-vector",
                                "context_need_ref": "need-implementation",
                                "candidate_order_before_cutoff": [
                                    {"source": "a.py", "pre_cutoff_rank": 1},
                                    {"source": "b.py", "pre_cutoff_rank": 7},
                                ],
                            },
                        },
                        {
                            "provider": "solr-knowledge",
                            "mode": "discovery",
                            "candidates": [{"source": "c.py"}],
                            "metadata": {
                                "backend": "qdrant-vector",
                                "context_need_ref": "need-tests",
                                "candidate_order_before_cutoff": [
                                    {"source": "a.py", "pre_cutoff_rank": 2},
                                    {"source": "c.py", "pre_cutoff_rank": 3},
                                    {"source": "b.py", "pre_cutoff_rank": 10},
                                ],
                            },
                        },
                        {
                            "provider": "solr-knowledge",
                            "mode": "targeted",
                            "candidates": [{"source": "b.py"}],
                            "metadata": {
                                "backend": "qdrant-vector",
                                "context_need_ref": "need-implementation",
                                "candidate_order_before_cutoff": [
                                    {"source": "b.py", "pre_cutoff_rank": 1},
                                ],
                            },
                        },
                    ],
                    "coverage": {
                        "requirements": [
                            {
                                "requirement_id": "need-implementation",
                                "status": "gap",
                                "reason": "no_evidence_found",
                                "rejected_by_reason": {
                                    "insufficient_grounding": 2
                                },
                                "satisfied_by": [{"source": "wrong.py"}],
                            },
                            {
                                "requirement_id": "need-tests",
                                "status": "gap",
                                "reason": "no_evidence_found",
                                "rejected_by_reason": {
                                    "insufficient_grounding": 1
                                },
                                "satisfied_by": [],
                            },
                        ]
                    },
                }
            }
        },
    }
    truth = {
        "ground_truth_sources": ["a.py", "b.py", "c.py"],
        "satisfying_sources": {
            "implementation": ["a.py", "b.py"],
            "tests": ["c.py"],
        },
    }

    result = build_metrics(execution, truth, "structural")

    assert result["mode"] == "structural"
    assert [row["rank"] for row in result["gt_ranks"]] == [1, 7, 3]
    assert result["recall_at_5"] == pytest.approx(2 / 3)
    assert result["recall_at_10"] == 1.0
    assert result["recall_at_20"] == 1.0
    assert result["recall_at_40"] == 1.0
    assert result["recall_at_80"] == 1.0
    assert result["mrr"] == pytest.approx((1 + 1 / 7 + 1 / 3) / 3)
    assert result["mean_gt_rank"] == pytest.approx(11 / 3)
    assert result["initial_gt_recovered"] == {
        "recovered": 2,
        "total": 3,
        "sources": ["a.py", "c.py"],
    }
    assert result["final_gt_recovered"] == {
        "recovered": 3,
        "total": 3,
        "sources": ["a.py", "b.py", "c.py"],
    }
    assert result["false_coverage"] == {
        "total": 1,
        "by_role": {"implementation": ["wrong.py"], "tests": []},
    }
    assert result["context_need_statuses"] == [
        {
            "need_id": "need-implementation",
            "role": "implementation",
            "status": "unresolved",
            "coverage_status": "gap",
            "coverage_reason": "no_evidence_found",
            "rejected_by_reason": {"insufficient_grounding": 2},
        },
        {
            "need_id": "need-tests",
            "role": "tests",
            "status": "unresolved",
            "coverage_status": "gap",
            "coverage_reason": "no_evidence_found",
            "rejected_by_reason": {"insufficient_grounding": 1},
        },
    ]
