from __future__ import annotations

import pytest

from agentsorch.knowledge.retrieval import (
    RetrievalBackendCapabilities,
    RetrievalConfig,
    RetrievalConfigurationError,
    validate_backend_retrieval,
)


@pytest.mark.parametrize("backend_reranking", [False, True])
def test_reranking_is_post_acquisition_not_backend_owned(
    backend_reranking: bool,
) -> None:
    config = RetrievalConfig.from_mapping({"reranking": {"enabled": True}})
    capabilities = RetrievalBackendCapabilities(
        lexical=True,
        reranking=backend_reranking,
    )

    with pytest.raises(RetrievalConfigurationError) as exc_info:
        validate_backend_retrieval(
            config,
            backend_id="fixture-lexical",
            capabilities=capabilities,
        )

    assert exc_info.value.category == "unsupported_capability"
    assert exc_info.value.metadata == {
        "capability": "reranking",
        "owner": "post_acquisition",
    }
    assert "backend" not in exc_info.value.metadata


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
