from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.qdrant_vector import (
    QdrantVectorBackend,
    QdrantVectorIndexStore,
    QdrantVectorKnowledgeIndex,
    QdrantVectorSettings,
    UrllibQdrantTransport,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.retrieval import RetrievalConfig
from agentsorch.knowledge.search import SearchIntent, SearchScope


class DeterministicEmbeddingProvider:
    provider_id = "integration-fake"
    model_id = "integration-model"

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        vectors: list[tuple[float, ...]] = []
        for text in texts:
            folded = text.casefold()
            if "order" in folded or "history" in folded:
                vectors.append((1.0, 0.0, 0.0))
            else:
                vectors.append((0.0, 1.0, 0.0))
        return tuple(vectors)


def _retrieval(*, hybrid: bool) -> RetrievalConfig:
    return RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "integration-fake",
                    "model": "integration-model",
                },
            },
            "hybrid": {"enabled": hybrid, "strategy": "rrf"},
        }
    )


pytestmark = [
    pytest.mark.qdrant_integration,
    pytest.mark.skipif(
        os.environ.get("AGENTSORCH_QDRANT_INTEGRATION") != "1",
        reason="set AGENTSORCH_QDRANT_INTEGRATION=1 with Qdrant running",
    ),
]


def test_real_qdrant_dense_sparse_hybrid_is_native_and_grounding_safe(
    tmp_path: Path,
) -> None:
    settings = QdrantVectorSettings.from_mapping(
        {
            "url": os.environ.get("QDRANT_URL", "http://localhost:6333"),
            "collection": os.environ.get("QDRANT_COLLECTION", "agentsorch-issue118"),
            "embedding_url": "http://unused.test:11434",
            "embedding_model": "integration-model",
            "timeout_seconds": 20,
            "batch_size": 2,
        }
    )
    transport = UrllibQdrantTransport(settings)
    provider = DeterministicEmbeddingProvider()
    repository = "integration/agentsorch-qdrant-hybrid"
    store = QdrantVectorIndexStore(
        transport,
        settings,
        provider,
        clock=lambda: "2026-09-14T00:00:00+00:00",
    )
    store.reset(repository)
    try:
        source = tmp_path / "src"
        source.mkdir()
        (source / "OrderHistoryService.ts").write_text(
            "export function get_order_history() { return ['created']; }\n",
            encoding="utf-8",
        )
        (source / "CatalogService.ts").write_text(
            "export function list_catalog() { return ['internet']; }\n",
            encoding="utf-8",
        )
        indexer = RepositoryIndexer(
            RepositoryIndexConfig(
                repository=repository,
                branch="main",
                revision="hybrid-rev-a",
            )
        )
        rebuilt = QdrantVectorKnowledgeIndex(store, indexer).rebuild(tmp_path)

        assert rebuilt.snapshot.embedding_provider == provider.provider_id
        assert rebuilt.snapshot.embedding_model == provider.model_id
        assert rebuilt.snapshot.vector_dimensions == 3
        assert rebuilt.snapshot.sparse_vector_name == "lexical"
        assert rebuilt.snapshot.sparse_analyzer_version
        assert rebuilt.snapshot.sparse_analyzer_fingerprint

        backend = QdrantVectorBackend(
            transport_factory=lambda _: transport,
            embedding_factory=lambda _: provider,
        )
        dense = backend.search(
            SearchIntent(semantic_terms=("order history",)),
            SearchScope(
                workspace=tmp_path,
                revision="hybrid-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=2,
                settings={
                    "url": settings.url,
                    "collection": settings.collection,
                    "embedding_url": settings.embedding_url,
                },
                retrieval=_retrieval(hybrid=False),
            ),
            (),
        )

        assert dense.metadata["retrieval_mode"] == "dense_vector_only"
        assert dense.metadata["sparse_retrieval"] is False
        assert dense.metadata["hybrid_fusion"] is False
        assert dense.results
        assert dense.results[0].source.endswith("OrderHistoryService.ts")
        assert dense.results[0].query_matches == ()

        signal = QuerySignal(
            value="get_order_history",
            type="exact",
            classification="exact_identifier",
            priority=100,
            weight=1.0,
            origin="context_need.requested_identifiers",
            source="requested_identifier",
            section="context_need",
            protected=True,
            required=True,
        )
        hybrid = backend.search(
            SearchIntent(
                exact_terms=("get_order_history",),
                semantic_terms=("order history",),
                signals=(signal,),
            ),
            SearchScope(
                workspace=tmp_path,
                revision="hybrid-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=2,
                settings={
                    "url": settings.url,
                    "collection": settings.collection,
                    "embedding_url": settings.embedding_url,
                },
                retrieval=_retrieval(hybrid=True),
            ),
            (),
        )

        assert hybrid.metadata["retrieval_mode"] == "hybrid"
        assert hybrid.metadata["sparse_retrieval"] is True
        assert hybrid.metadata["hybrid_fusion"] is True
        assert hybrid.metadata["fusion_strategy"] == "rrf"
        assert hybrid.metadata["rrf_k"] == 60
        assert hybrid.metadata["sparse_vector_name"] == "lexical"
        assert hybrid.results
        first = hybrid.results[0]
        assert first.source.endswith("OrderHistoryService.ts")
        assert first.metadata["dense_rank"] is not None
        assert first.metadata["sparse_rank"] is not None
        assert first.metadata["fused_rank"] == 1
        assert "getorderhistory" in first.metadata["sparse_matched_terms"]
        assert first.matched_signals == (signal,)
        assert first.query_matches
    finally:
        store.reset(repository)
