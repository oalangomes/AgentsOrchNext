from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from agentsorch.knowledge.fusion import (
    FusionCandidate,
    FusionChannelSignal,
    FusionInput,
    FusionKernel,
    FusionRequest,
)


ROOT = Path(__file__).resolve().parents[1]


def _load_compare():
    path = ROOT / "benchmarks/tools/fusion_compare.py"
    spec = importlib.util.spec_from_file_location("fusion_compare", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _replay_payload(
    strategy: str,
    *,
    dense_score: float,
    lexical_score: float,
) -> dict[str, object]:
    fusion_input = FusionInput(
        candidates=(
            FusionCandidate(
                candidate_id="target",
                source="src/target.py",
                lexical=FusionChannelSignal(
                    rank=2,
                    normalized_score=lexical_score,
                ),
                dense=FusionChannelSignal(
                    rank=1,
                    normalized_score=dense_score,
                ),
            ),
            FusionCandidate(
                candidate_id="other",
                source="src/other.py",
                dense=FusionChannelSignal(
                    rank=2,
                    normalized_score=0.99,
                ),
            ),
        ),
        max_results=2,
    )
    kernel = FusionKernel()
    result = kernel.fuse(
        FusionRequest(
            input=fusion_input,
            strategy=strategy,  # type: ignore[arg-type]
            parameters={"k": 60} if strategy == "rrf" else {},
        )
    )
    return {
        "schema_version": 1,
        "source_bundle_fingerprint": "sha256:bundle",
        "strategy": strategy,
        "parameters": {"k": 60} if strategy == "rrf" else {},
        "calls": [
            {
                "provider_call_ordinal": 7,
                "mode": "targeted",
                "need": "need-implementation",
                "input_fingerprint": fusion_input.fingerprint,
                "baseline_validation": (
                    "equivalent" if strategy == "rrf" else None
                ),
                "fusion_result": result.to_mapping(),
            }
        ],
    }


def test_compare_requires_same_frozen_input_and_validated_rrf() -> None:
    module = _load_compare()
    baseline = _replay_payload(
        "rrf",
        dense_score=0.8,
        lexical_score=0.8,
    )
    treatment = _replay_payload(
        "normalized-score",
        dense_score=0.8,
        lexical_score=0.8,
    )

    result = module.compare(
        baseline,
        treatment,
        ("src/target.py",),
    )

    assert result["valid"] is True
    assert result["baseline_strategy"] == "rrf"
    assert result["treatment_strategy"] == "normalized-score"
    assert result["summary"]["ground_truth_sources"] == 1


def test_compare_fails_when_input_fingerprints_differ() -> None:
    module = _load_compare()
    baseline = _replay_payload(
        "rrf",
        dense_score=0.8,
        lexical_score=0.8,
    )
    treatment = _replay_payload(
        "normalized-score",
        dense_score=0.7,
        lexical_score=0.8,
    )

    with pytest.raises(ValueError, match="input fingerprint differs"):
        module.compare(
            baseline,
            treatment,
            ("src/target.py",),
        )


def test_compare_fails_when_rrf_baseline_is_not_validated() -> None:
    module = _load_compare()
    baseline = _replay_payload(
        "rrf",
        dense_score=0.8,
        lexical_score=0.8,
    )
    treatment = _replay_payload(
        "normalized-score",
        dense_score=0.8,
        lexical_score=0.8,
    )
    baseline["calls"][0]["baseline_validation"] = None

    with pytest.raises(ValueError, match="baseline replay is not validated"):
        module.compare(
            baseline,
            treatment,
            ("src/target.py",),
        )
