from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentsorch.knowledge.backends.opensearch import (
    OpenSearchBackend,
    OpenSearchIndexStore,
    OpenSearchKnowledgeIndex,
    OpenSearchSettings,
    UrllibOpenSearchTransport,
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
            first = 1.0 if "order" in folded or "history" in folded else 0.0
            second = 1.0 if first == 0.0 else 0.0
            vectors.append((first, second, *([0.0] * 766)))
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
            "hybrid": {
                "enabled": hybrid,
                "strategy": "rrf",
            },
        }
    )


pytestmark = [
    pytest.mark.opensearch_integration,
    pytest.mark.skipif(
        os.environ.get("AGENTSORCH_OPENSEARCH_INTEGRATION") != "1",
        reason=(
            "set AGENTSORCH_OPENSEARCH_INTEGRATION=1 "
            "with the local OpenSearch service running"
        ),
    ),
]


def test_real_opensearch_dense_and_hybrid_are_native_and_grounding_safe(
    tmp_path: Path,
) -> None:
    settings = OpenSearchSettings.from_mapping(
        {
            "url": os.environ.get("OPENSEARCH_URL", "http://localhost:9200"),
            "index": os.environ.get("OPENSEARCH_INDEX", "agentsorch-knowledge"),
            "timeout_seconds": 20,
            "batch_size": 2,
        }
    )
    transport = UrllibOpenSearchTransport(settings)
    provider = DeterministicEmbeddingProvider()
    repository = "integration/agentsorch-opensearch-vector"
    store = OpenSearchIndexStore(
        transport,
        settings,
        clock=lambda: "2026-09-08T00:00:00+00:00",
        embedding_provider=provider,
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
                revision="vector-rev-a",
            )
        )

        rebuilt = OpenSearchKnowledgeIndex(store, indexer).rebuild(tmp_path)

        assert rebuilt.snapshot.embedding_provider == provider.provider_id
        assert rebuilt.snapshot.embedding_model == provider.model_id
        assert rebuilt.snapshot.vector_dimensions == 768
        assert store.load_snapshot(repository) == rebuilt.snapshot

        backend = OpenSearchBackend(
            transport_factory=lambda _: transport,
            embedding_factory=lambda _: provider,
        )
        dense = backend.search(
            SearchIntent(semantic_terms=("order history",)),
            SearchScope(
                workspace=tmp_path,
                revision="vector-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=2,
                settings={
                    "url": settings.url,
                    "index": settings.index,
                    "timeout_seconds": settings.timeout_seconds,
                },
                retrieval=_retrieval(hybrid=False),
            ),
            (),
        )

        assert dense.metadata["retrieval_mode"] == "dense"
        assert dense.metadata["vector_only"] is True
        assert dense.results
        assert dense.results[0].source.endswith("OrderHistoryService.ts")
        assert dense.results[0].matched_terms == ()
        assert dense.results[0].matched_signals == ()
        assert dense.results[0].query_matches == ()
        assert dense.results[0].metadata["matched_channels"] == []

        hybrid = backend.search(
            SearchIntent(
                exact_terms=("get_order_history",),
                semantic_terms=("order history",),
            ),
            SearchScope(
                workspace=tmp_path,
                revision="vector-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=2,
                settings={
                    "url": settings.url,
                    "index": settings.index,
                    "timeout_seconds": settings.timeout_seconds,
                },
                retrieval=_retrieval(hybrid=True),
            ),
            (),
        )

        assert hybrid.metadata["retrieval_mode"] == "hybrid"
        assert hybrid.metadata["fusion_strategy"] == "rrf"
        assert hybrid.metadata["rrf_k"] == 60
        assert hybrid.results
        assert all("fused_rank" in item.metadata for item in hybrid.results)
        assert all("lexical_rank" in item.metadata for item in hybrid.results)
        assert all("dense_rank" in item.metadata for item in hybrid.results)
    finally:
        store.reset(repository)
