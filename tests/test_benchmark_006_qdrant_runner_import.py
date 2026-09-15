from __future__ import annotations

from pathlib import Path


def test_qdrant_runner_imports_embedding_contract_from_canonical_module() -> None:
    script = Path("benchmarks/006/native/run-qdrant.sh").read_text(encoding="utf-8")

    assert "from agentsorch.knowledge.embedding import (" in script
    assert "VECTOR_EMBEDDING_SERIALIZATION_VERSION" in script
    assert "vector_embedding_serializer_fingerprint" in script
    assert "from agentsorch.knowledge.backends.qdrant_vector import (\n    VECTOR_EMBEDDING_SERIALIZATION_VERSION" not in script
