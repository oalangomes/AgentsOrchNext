from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentsorch.context.resolution import ContextProviderResult, EvidenceCandidate
from benchmarks.tools.local_semantic_benchmark import (
    evaluate_local_semantic_mapping,
    evaluate_local_semantic_retrieval,
    main,
)


def _candidate(
    candidate_id: str, source: str, *, source_ref: str | None = None
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id=candidate_id,
        provider="local-semantic-code",
        source=source,
        source_ref=source_ref,
        knowledge_type="code",
        content="fixture",
        score=0.5,
    )


def _result() -> ContextProviderResult:
    return ContextProviderResult(
        provider="local-semantic-code",
        status="success",
        candidates=(
            _candidate("noise", "README.md"),
            _candidate("relevant-a-1", "src/a.py", source_ref="repository://src/a.py"),
            _candidate("relevant-a-2", "src/a.py", source_ref="repository://src/a.py"),
            _candidate("relevant-b", "tests/test_a.py"),
        ),
        metadata={
            "raw_matches": 31,
            "consolidated_candidates": 4,
            "files_evaluated": 18,
        },
    )


def test_offline_metrics_are_source_level_and_include_provider_telemetry() -> None:
    metrics = evaluate_local_semantic_retrieval(
        _result(),
        relevant_sources=("repository://src/a.py", "tests/test_a.py"),
    )

    assert metrics.recall_at_10 == 1.0
    assert metrics.recall_at_20 == 1.0
    assert metrics.recall_at_40 == 1.0
    assert metrics.precision_at_20 == 0.10
    assert metrics.first_relevant_rank == 2
    assert metrics.relevant_sources == 2
    assert metrics.unique_sources_returned == 3
    assert metrics.candidates_returned == 4
    assert metrics.raw_matches == 31
    assert metrics.consolidated_candidates == 4
    assert metrics.files_evaluated == 18


def test_serialized_result_runner_writes_deterministic_metrics(tmp_path: Path) -> None:
    result_path = tmp_path / "provider-result.json"
    truth_path = tmp_path / "ground-truth.json"
    output_path = tmp_path / "metrics.json"
    result_path.write_text(json.dumps(_result().to_mapping()), encoding="utf-8")
    truth_path.write_text(
        json.dumps(
            {
                "relevant_sources": [
                    "repository://src/a.py",
                    "tests/test_a.py",
                ]
            }
        ),
        encoding="utf-8",
    )

    assert (
        main(
            [
                str(result_path),
                "--ground-truth",
                str(truth_path),
                "--output",
                str(output_path),
            ]
        )
        == 0
    )

    assert json.loads(output_path.read_text(encoding="utf-8")) == {
        "candidates_returned": 4,
        "consolidated_candidates": 4,
        "files_evaluated": 18,
        "first_relevant_rank": 2,
        "precision_at_20": 0.1,
        "raw_matches": 31,
        "recall_at_10": 1.0,
        "recall_at_20": 1.0,
        "recall_at_40": 1.0,
        "relevant_sources": 2,
        "unique_sources_returned": 3,
    }


def test_benchmark_rejects_missing_ground_truth_or_runtime_telemetry() -> None:
    with pytest.raises(ValueError, match="at least one relevant source"):
        evaluate_local_semantic_retrieval(_result(), relevant_sources=())

    with pytest.raises(ValueError, match="raw_matches"):
        evaluate_local_semantic_mapping(
            {"candidates": [], "metadata": {}},
            relevant_sources=("src/a.py",),
        )
