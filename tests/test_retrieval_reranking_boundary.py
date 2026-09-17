from __future__ import annotations

import pytest

from agentsorch.knowledge.retrieval import (
    RetrievalBackendCapabilities,
    RetrievalConfig,
    validate_backend_retrieval,
)


@pytest.mark.parametrize("backend_reranking", [False, True])
def test_reranking_is_post_acquisition_not_backend_owned(
    backend_reranking: bool,
) -> None:
    config = RetrievalConfig.from_mapping(
        {
            "reranking": {
                "enabled": True,
                "scorer": {"id": "fixture-reranker", "version": "v1"},
                "window_size": 10,
            }
        }
    )
    capabilities = RetrievalBackendCapabilities(
        lexical=True,
        reranking=backend_reranking,
    )

    validate_backend_retrieval(
        config,
        backend_id="fixture-lexical",
        capabilities=capabilities,
    )

    assert config.mode == "lexical"
    assert config.reranking.enabled is True
    assert config.reranking.scorer_id == "fixture-reranker"
    assert config.reranking.scorer_version == "v1"
    assert config.reranking.window_size == 10


def test_disabled_reranking_does_not_change_backend_validation() -> None:
    config = RetrievalConfig.from_mapping({"reranking": {"enabled": False}})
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
    assert config.reranking.enabled is False
