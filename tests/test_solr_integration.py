from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.knowledge.retrieval import RetrievalConfig
from agentsorch.knowledge.search import KnowledgeSearchError, SearchIntent, SearchScope
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.backends.solr import (
    SolrBackend,
    SolrIndexSnapshot,
    SolrIndexStore,
    SolrKnowledgeIndex,
    SolrSettings,
    UrllibSolrTransport,
    corpus_checksum,
)


class DeterministicEmbeddingProvider:
    provider_id = "integration-fake"
    model_id = "integration-model"

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        vectors: list[tuple[float, ...]] = []
        for text in texts:
            folded = text.casefold()
            head = 1.0 if "order" in folded or "history" in folded else 0.0
            second = 1.0 if head == 0.0 else 0.0
            vectors.append((head, second, *([0.0] * 766)))
        return tuple(vectors)


def _integration_retrieval(*, hybrid: bool) -> RetrievalConfig:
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
    pytest.mark.solr_integration,
    pytest.mark.skipif(
        os.environ.get("AGENTSORCH_SOLR_INTEGRATION") != "1",
        reason="set AGENTSORCH_SOLR_INTEGRATION=1 with the local Solr service running",
    ),
]


def test_real_solr_bootstrap_incremental_rebuild_search_and_revision_guard(
    tmp_path: Path,
) -> None:
    settings = SolrSettings.from_mapping(
        {
            "url": os.environ.get("SOLR_URL", "http://localhost:8983/solr"),
            "collection": os.environ.get("SOLR_COLLECTION", "agentsorch-knowledge"),
            "timeout_seconds": 20,
            "batch_size": 2,
        }
    )
    transport = UrllibSolrTransport(settings)
    store = SolrIndexStore(transport, settings)
    repository = "integration/agentsorch-solr"
    store.reset(repository)
    try:
        assert store.health()
        store.validate_schema()
        source = tmp_path / "src"
        tests = tmp_path / "tests"
        source.mkdir()
        tests.mkdir()
        (source / "OrderHistoryService.ts").write_text(
            "export function get_order_history() { return ['created']; }\n",
            encoding="utf-8",
        )
        (source / "OrderNoise.ts").write_text(
            "export const order = 'generic';\n",
            encoding="utf-8",
        )
        (source / "CheckoutController.ts").write_text(
            "export const checkoutValidation = 'checkout validation service checkout';\n",
            encoding="utf-8",
        )
        (source / "CheckoutService.ts").write_text(
            "export function validate_checkout() { return true; }\n",
            encoding="utf-8",
        )
        (source / "CheckoutValidator.ts").write_text(
            "export const validate_checkout = () => true;\n",
            encoding="utf-8",
        )
        (tests / "OrderHistoryService.test.ts").write_text(
            "test('history', () => get_order_history());\n",
            encoding="utf-8",
        )
        first_indexer = RepositoryIndexer(
            RepositoryIndexConfig(
                repository=repository,
                branch="main",
                revision="integration-rev-a",
            )
        )
        lifecycle = SolrKnowledgeIndex(store, first_indexer)

        rebuilt = lifecycle.rebuild(tmp_path)

        assert rebuilt.snapshot.document_count > 0
        assert rebuilt.snapshot.revision == "integration-rev-a"
        rebuilt_documents = store.load_documents(repository)
        assert len(rebuilt_documents) == rebuilt.snapshot.document_count
        assert corpus_checksum(rebuilt_documents) == rebuilt.snapshot.corpus_checksum
        assert store.load_snapshot(repository) == rebuilt.snapshot
        response = SolrBackend().search(
            SearchIntent(
                exact_terms=("get_order_history",),
                semantic_terms=("order history",),
            ),
            SearchScope(
                workspace=tmp_path,
                revision="integration-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=1,
                settings={
                    "url": settings.url,
                    "collection": settings.collection,
                    "timeout_seconds": settings.timeout_seconds,
                },
            ),
            (),
        )
        assert len(response.results) == 1
        assert response.results[0].source.endswith("OrderHistoryService.ts")
        assert response.results[0].metadata["raw_solr_score"] > 0
        assert 0 <= response.results[0].score <= 1
        assert response.results[0].query_alignment_score is not None
        assert response.results[0].query_alignment_score >= 0.75
        assert "implementation" in response.results[0].capabilities
        assert response.results[0].revision == "integration-rev-a"

        semantic_only = SolrBackend().search(
            SearchIntent(semantic_terms=("order",)),
            SearchScope(
                workspace=tmp_path,
                revision="integration-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=2,
                settings={"url": settings.url, "collection": settings.collection},
            ),
            (),
        )
        noise = next(item for item in semantic_only.results if item.source.endswith("OrderNoise.ts"))
        assert "implementation" not in noise.capabilities

        architecture = SolrBackend().search(
            SearchIntent(
                exact_terms=("validate_checkout",),
                semantic_terms=("checkout validation",),
                hints=("service",),
            ),
            SearchScope(
                workspace=tmp_path,
                revision="integration-rev-a",
                repository=repository,
                knowledge_types=("code",),
                max_results=3,
                settings={"url": settings.url, "collection": settings.collection},
            ),
            (),
        )
        assert {
            Path(item.source).name for item in architecture.results[:2]
        } == {"CheckoutService.ts", "CheckoutValidator.ts"}
        controller = next(
            item
            for item in architecture.results
            if item.source.endswith("CheckoutController.ts")
        )
        assert "implementation" not in controller.capabilities
        assert {
            item.metadata["technical_role"] for item in architecture.results
        } == {"controller", "service", "validator"}

        with pytest.raises(KnowledgeSearchError) as stale:
            SolrBackend().search(
                SearchIntent(semantic_terms=("order",)),
                SearchScope(
                    workspace=tmp_path,
                    revision="wrong-revision",
                    repository=repository,
                    knowledge_types=("code",),
                    max_results=80,
                    settings={"url": settings.url, "collection": settings.collection},
                ),
                (),
            )
        assert stale.value.category == "snapshot_revision_mismatch"

        (source / "OrderHistoryService.ts").write_text(
            "export function get_order_history() { return ['created', 'paid']; }\n",
            encoding="utf-8",
        )
        (source / "OrderNoise.ts").unlink()
        second_indexer = RepositoryIndexer(
            RepositoryIndexConfig(
                repository=repository,
                branch="main",
                revision="integration-rev-b",
            )
        )
        synced = SolrKnowledgeIndex(store, second_indexer).sync(tmp_path)

        assert synced.mode == "incremental"
        assert synced.updated > 0
        assert synced.deleted > 0
        assert synced.snapshot.revision == "integration-rev-b"
        synced_documents = store.load_documents(repository)
        assert all(item.path != "src/OrderNoise.ts" for item in synced_documents)
        assert len(synced_documents) == synced.snapshot.document_count
        assert corpus_checksum(synced_documents) == synced.snapshot.corpus_checksum
        assert store.load_snapshot(repository) == synced.snapshot
        equivalent = SolrKnowledgeIndex(store, second_indexer).rebuild(tmp_path)
        assert equivalent.snapshot.corpus_checksum == synced.snapshot.corpus_checksum
        assert equivalent.snapshot.document_count == synced.snapshot.document_count
    finally:
        store.reset(repository)


def test_real_solr_dense_and_hybrid_query_paths_are_native_and_grounding_safe(
    tmp_path: Path,
) -> None:
    settings = SolrSettings.from_mapping(
        {
            "url": os.environ.get("SOLR_URL", "http://localhost:8983/solr"),
            "collection": os.environ.get("SOLR_COLLECTION", "agentsorch-knowledge"),
            "timeout_seconds": 20,
            "batch_size": 2,
        }
    )
    transport = UrllibSolrTransport(settings)
    repository = "integration/agentsorch-solr-vector"
    provider = DeterministicEmbeddingProvider()
    store = SolrIndexStore(
        transport,
        settings,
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

        rebuilt = SolrKnowledgeIndex(store, indexer).rebuild(tmp_path)

        assert rebuilt.snapshot.embedding_provider == provider.provider_id
        assert rebuilt.snapshot.embedding_model == provider.model_id
        assert rebuilt.snapshot.vector_dimensions == 768
        backend = SolrBackend(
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
                    "collection": settings.collection,
                    "timeout_seconds": settings.timeout_seconds,
                },
                retrieval=_integration_retrieval(hybrid=False),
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
                    "collection": settings.collection,
                    "timeout_seconds": settings.timeout_seconds,
                },
                retrieval=_integration_retrieval(hybrid=True),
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


def test_real_solr_v2_to_v3_activation_preserves_prior_ready_snapshot(
    tmp_path: Path,
) -> None:
    settings = SolrSettings.from_mapping(
        {
            "url": os.environ.get("SOLR_URL", "http://localhost:8983/solr"),
            "collection": os.environ.get("SOLR_COLLECTION", "agentsorch-knowledge"),
            "timeout_seconds": 20,
            "batch_size": 2,
        }
    )
    transport = UrllibSolrTransport(settings)
    repository = "integration/projection-migration"
    current_store = SolrIndexStore(transport, settings)
    current_store.reset(repository)
    try:
        (tmp_path / "neutral.py").write_text(
            "def stable_value():\n    return 1\n",
            encoding="utf-8",
        )
        indexer = RepositoryIndexer(
            RepositoryIndexConfig(
                repository=repository,
                branch="main",
                revision="migration-rev-a",
            )
        )
        predecessor = f"{settings.projection_version}-synthetic-predecessor"
        predecessor_store = SolrIndexStore(
            transport,
            replace(settings, projection_version=predecessor),
        )
        ready_v2 = SolrKnowledgeIndex(predecessor_store, indexer).sync(tmp_path).snapshot
        assert predecessor_store.load_snapshot(repository) == ready_v2

        class RejectingStagedStore(SolrIndexStore):
            observed_prior_ready = False

            def _validate_staged_projection(
                self,
                *,
                expected_records: tuple[dict[str, object], ...],
                previous_records: tuple[dict[str, object], ...],
                expected_snapshot: SolrIndexSnapshot,
            ) -> None:
                del expected_records, previous_records, expected_snapshot
                assert predecessor_store.load_snapshot(repository) == ready_v2
                assert predecessor_store.load_documents(repository)
                self.observed_prior_ready = True
                raise KnowledgeSearchError(
                    "injected staged validation failure",
                    category="index_update_failure",
                )

        rejecting_store = RejectingStagedStore(transport, settings)
        with pytest.raises(KnowledgeSearchError) as failed:
            SolrKnowledgeIndex(rejecting_store, indexer).sync(tmp_path)

        assert rejecting_store.observed_prior_ready is True
        assert failed.value.metadata["activation"] == "not_attempted"
        assert predecessor_store.load_snapshot(repository) == ready_v2
        assert predecessor_store.load_documents(repository)

        class ObservingStagedStore(SolrIndexStore):
            observed_prior_ready = False

            def _validate_staged_projection(
                self,
                *,
                expected_records: tuple[dict[str, object], ...],
                previous_records: tuple[dict[str, object], ...],
                expected_snapshot: SolrIndexSnapshot,
            ) -> None:
                assert predecessor_store.load_snapshot(repository) == ready_v2
                self.observed_prior_ready = True
                super()._validate_staged_projection(
                    expected_records=expected_records,
                    previous_records=previous_records,
                    expected_snapshot=expected_snapshot,
                )

        observing_store = ObservingStagedStore(transport, settings)
        rebuilt = SolrKnowledgeIndex(observing_store, indexer).sync(tmp_path)

        assert observing_store.observed_prior_ready is True
        assert rebuilt.mode == "full_rebuild"
        assert observing_store.load_snapshot(repository) == rebuilt.snapshot
        assert observing_store.inspect_projection(repository)["rebuild_required"] is False

        incremental = SolrKnowledgeIndex(observing_store, indexer).sync(tmp_path)
        assert incremental.mode == "incremental"
        assert incremental.unchanged == rebuilt.snapshot.document_count
    finally:
        current_store.reset(repository)
