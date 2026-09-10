from __future__ import annotations

import ast
from pathlib import Path

import agentsorch.knowledge.embedding as embedding_module
from agentsorch.knowledge.embedding import (
    VECTOR_EMBEDDING_SERIALIZATION_VERSION,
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
