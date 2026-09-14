from __future__ import annotations

import ast
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest

import agentsorch.knowledge.embedding as embedding_module
from agentsorch.knowledge.embedding import (
    VECTOR_EMBEDDING_SERIALIZATION_VERSION,
    OllamaEmbeddingProvider,
    OllamaEmbeddingSettings,
    ProjectionEmbeddingMode,
    ProjectionV3EmbeddingSerializer,
    vector_embedding_serializer_fingerprint,
)


def test_embedding_contract_is_backend_neutral() -> None:
    tree = ast.parse(Path(embedding_module.__file__).read_text())
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert not {
        "agentsorch.knowledge.backends.qdrant_vector",
        "agentsorch.knowledge.backends.solr",
        "agentsorch.knowledge.backends.opensearch",
    }.intersection(imported_modules)


def test_embedding_identity_defaults_are_explicit_and_stable() -> None:
    settings = OllamaEmbeddingSettings()

    assert settings.url == "http://localhost:11434"
    assert settings.model == "embeddinggemma"
    assert settings.timeout_seconds == 30.0
    assert VECTOR_EMBEDDING_SERIALIZATION_VERSION == "2"
    assert (
        vector_embedding_serializer_fingerprint(ProjectionEmbeddingMode.PROJECTION_V3)
        == ProjectionV3EmbeddingSerializer().serializer_fingerprint
    )


def test_ollama_embedding_http_error_preserves_bounded_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise HTTPError(
            "http://localhost:11434/api/embed",
            400,
            "Bad Request",
            hdrs=None,
            fp=BytesIO(
                b'{"error":"input exceeds maximum context length and cannot be truncated further"}'
            ),
        )

    monkeypatch.setattr(embedding_module, "urlopen", fail)
    provider = OllamaEmbeddingProvider(model="embeddinggemma")
    texts = ("a" * 123, "b" * 456)

    with pytest.raises(Exception) as captured:
        provider.embed(texts)

    error = captured.value
    assert getattr(error, "category", None) == "embedding_failed"
    metadata = getattr(error, "metadata", {})
    assert metadata["http_status"] == 400
    assert metadata["embedding_model"] == "embeddinggemma"
    assert metadata["input_count"] == 2
    assert metadata["max_input_chars"] == 456
    assert metadata["total_input_chars"] == 579
    assert (
        metadata["provider_error"]
        == "input exceeds maximum context length and cannot be truncated further"
    )
