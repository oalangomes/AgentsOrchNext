from __future__ import annotations

from agentsorch.knowledge.retrieval import (
    RetrievalBackendCapabilities,
    RetrievalConfig,
    validate_backend_retrieval,
)


def test_reranking_is_not_gated_by_candidate_acquisition_backend() -> None:
    config = RetrievalConfig.from_mapping({"reranking": {"enabled": True}})
    capabilities = RetrievalBackendCapabilities(
        lexical=True,
        reranking=False,
    )

    validate_backend_retrieval(
        config,
        backend_id="fixture-lexical",
        capabilities=capabilities,
    )

    assert config.mode == "lexical"
    assert config.reranking.enabled is True
