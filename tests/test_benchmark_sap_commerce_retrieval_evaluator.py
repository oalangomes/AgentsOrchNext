from __future__ import annotations

import pytest

from benchmarks.sap_commerce_retrieval.evaluate import (
    _acquisition_metrics,
    _candidate_matches_selector,
)


def test_candidate_selector_requires_matching_source_and_all_anchors() -> None:
    candidate = {
        "id": "candidate-1",
        "source": "/tmp/corpus/custom/resources/search.impex",
        "content": "INSERT_UPDATE SolrIndexedProperty; Product; name",
    }
    selector = {
        "source": "custom/resources/search.impex",
        "anchors": ["Product", "name"],
    }

    assert _candidate_matches_selector(candidate, selector) is True
    assert (
        _candidate_matches_selector(
            candidate,
            {**selector, "anchors": ["Product", "missing-anchor"]},
        )
        is False
    )
    assert (
        _candidate_matches_selector(
            candidate,
            {**selector, "source": "custom/resources/other.impex"},
        )
        is False
    )


def test_acquisition_metrics_use_final_rrf_rank_and_channel_contribution() -> None:
    groups = [
        {"group_id": "required-a"},
        {"group_id": "required-b"},
    ]
    matches = {
        "required-a": ("candidate-a",),
        "required-b": ("candidate-b",),
    }
    telemetry = {
        "candidate-a": {
            "rank": 3,
            "lexical_rank": 2,
            "dense_rank": 5,
            "rrf_score": 0.12,
            "rrf_lexical_contribution": 0.07,
            "rrf_dense_contribution": 0.05,
        },
        "candidate-b": {
            "rank": 9,
            "lexical_rank": None,
            "dense_rank": 7,
            "rrf_score": 0.04,
            "rrf_lexical_contribution": None,
            "rrf_dense_contribution": 0.04,
        },
    }

    metrics = _acquisition_metrics(
        groups,
        matches,
        telemetry,
        candidate_budget=80,
    )

    assert metrics["requirement_recall"] == {
        "at_5": 0.5,
        "at_10": 1.0,
        "at_20": 1.0,
        "at_k": 1.0,
        "k": 80,
    }
    assert metrics["mrr"] == pytest.approx((1 / 3 + 1 / 9) / 2)
    assert metrics["mean_required_evidence_rank"] == 6.0
    assert metrics["worst_required_evidence_rank"] == 9
    assert metrics["missing_required_evidence"] == 0
    assert metrics["channel_contribution"] == {
        "lexical_only": 0,
        "dense_only": 1,
        "both": 1,
        "missing": 0,
    }
