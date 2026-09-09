from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from agentsorch.knowledge.fusion import (
    FusionCandidate,
    FusionChannelSignal,
    FusionConfigurationError,
    FusionInput,
)


ROOT = Path(__file__).resolve().parents[1]


def _load_tool(module_name: str, relative_path: str):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fusion_input() -> FusionInput:
    return FusionInput(
        candidates=(
            FusionCandidate(
                candidate_id="beta",
                source="beta.py",
                lexical=FusionChannelSignal(
                    rank=2,
                    normalized_score=0.5,
                    raw_score=5.0,
                ),
                dense=FusionChannelSignal(
                    rank=1,
                    normalized_score=0.95,
                    raw_score=0.95,
                ),
            ),
            FusionCandidate(
                candidate_id="alpha",
                source="alpha.py",
                lexical=FusionChannelSignal(
                    rank=1,
                    normalized_score=1.0,
                    raw_score=10.0,
                ),
            ),
            FusionCandidate(
                candidate_id="gamma",
                source="gamma.py",
                dense=FusionChannelSignal(
                    rank=2,
                    normalized_score=0.9,
                    raw_score=0.9,
                ),
            ),
        ),
        max_results=3,
    )


def _execution(fusion_input: FusionInput) -> dict[str, object]:
    from agentsorch.knowledge.fusion import FusionKernel, FusionRequest

    production = FusionKernel().fuse(
        FusionRequest(
            input=fusion_input,
            strategy="rrf",
            parameters={"k": 60},
        )
    )
    return {
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [
                        {
                            "provider": "solr-knowledge",
                            "mode": "targeted",
                            "metadata": {
                                "context_need_ref": "need-implementation",
                                "search_backend": "solr",
                                "fusion_input": fusion_input.to_mapping(
                                    include_raw_scores=True
                                ),
                                "fusion_strategy": "rrf",
                                "fusion_parameters": {"k": 60},
                                "fusion_output_fingerprint": (
                                    production.output_fingerprint
                                ),
                            },
                        }
                    ]
                }
            }
        }
    }


def test_capture_then_rrf_replay_preserves_frozen_input_and_order() -> None:
    capture_module = _load_tool(
        "fusion_capture",
        "benchmarks/tools/fusion-capture.py",
    )
    replay_module = _load_tool(
        "fusion_replay",
        "benchmarks/tools/fusion-replay.py",
    )
    fusion_input = _fusion_input()

    captured = capture_module.capture(
        _execution(fusion_input),
        source_sha256="execution-sha",
    )
    assert len(captured["calls"]) == 1
    call = captured["calls"][0]
    assert call["input_fingerprint"] == fusion_input.fingerprint
    assert str(captured["bundle_fingerprint"]).startswith("sha256:")

    replayed = replay_module.replay(
        captured,
        strategy="rrf",
        rrf_k=60,
    )
    replay_call = replayed["calls"][0]
    result = replay_call["fusion_result"]
    assert result["input_fingerprint"] == fusion_input.fingerprint
    assert result["parameters"] == {"k": 60}
    assert replay_call["baseline_validation"] == "equivalent"
    assert [
        item["candidate_id"] for item in result["candidates"]
    ] == ["beta", "alpha", "gamma"]
    assert str(result["output_fingerprint"]).startswith("sha256:")


def test_capture_fails_closed_when_execution_has_no_fusion_input() -> None:
    capture_module = _load_tool(
        "fusion_capture_missing",
        "benchmarks/tools/fusion-capture.py",
    )

    with pytest.raises(FusionConfigurationError):
        capture_module.capture(
            {
                "production_audits": {
                    "context_resolution": {
                        "report": {
                            "providers": [
                                {
                                    "provider": "solr-knowledge",
                                    "metadata": {},
                                }
                            ]
                        }
                    }
                }
            },
            source_sha256="execution-sha",
        )


def test_replay_fails_closed_when_frozen_input_is_tampered() -> None:
    capture_module = _load_tool(
        "fusion_capture_tampered",
        "benchmarks/tools/fusion-capture.py",
    )
    replay_module = _load_tool(
        "fusion_replay_tampered",
        "benchmarks/tools/fusion-replay.py",
    )
    fusion_input = _fusion_input()
    captured = capture_module.capture(
        _execution(fusion_input),
        source_sha256="execution-sha",
    )
    captured_input = captured["calls"][0]["fusion_input"]
    captured_input["max_results"] = 2

    with pytest.raises(FusionConfigurationError):
        replay_module.replay(
            captured,
            strategy="rrf",
            rrf_k=60,
        )


def test_replay_tool_has_no_backend_or_embedding_dependency() -> None:
    source = (ROOT / "benchmarks/tools/fusion-replay.py").read_text(
        encoding="utf-8"
    )

    assert "SolrBackend" not in source
    assert "OpenSearchBackend" not in source
    assert "EmbeddingProvider" not in source
    assert "FusionKernel" in source



def test_same_frozen_input_replays_rrf_and_normalized_score() -> None:
    capture_module = _load_tool(
        "fusion_capture_multistrategy",
        "benchmarks/tools/fusion-capture.py",
    )
    replay_module = _load_tool(
        "fusion_replay_multistrategy",
        "benchmarks/tools/fusion-replay.py",
    )
    fusion_input = _fusion_input()
    captured = capture_module.capture(
        _execution(fusion_input),
        source_sha256="execution-sha",
    )

    rrf = replay_module.replay(captured, strategy="rrf", rrf_k=60)
    normalized = replay_module.replay(
        captured,
        strategy="normalized-score",
        rrf_k=60,
    )

    rrf_result = rrf["calls"][0]["fusion_result"]
    normalized_result = normalized["calls"][0]["fusion_result"]
    assert rrf_result["input_fingerprint"] == fusion_input.fingerprint
    assert normalized_result["input_fingerprint"] == fusion_input.fingerprint
    assert rrf_result["strategy"] == "rrf"
    assert normalized_result["strategy"] == "normalized-score"
    assert rrf_result["parameters"] == {"k": 60}
    assert normalized_result["parameters"] == {}



def test_rrf_replay_fails_when_production_output_fingerprint_does_not_match() -> None:
    capture_module = _load_tool(
        "fusion_capture_bad_baseline",
        "benchmarks/tools/fusion-capture.py",
    )
    replay_module = _load_tool(
        "fusion_replay_bad_baseline",
        "benchmarks/tools/fusion-replay.py",
    )
    fusion_input = _fusion_input()
    captured = capture_module.capture(
        _execution(fusion_input),
        source_sha256="execution-sha",
    )
    captured["calls"][0]["production_fusion"]["output_fingerprint"] = (
        "sha256:not-the-production-output"
    )

    with pytest.raises(ValueError, match="baseline replay"):
        replay_module.replay(
            captured,
            strategy="rrf",
            rrf_k=60,
        )
