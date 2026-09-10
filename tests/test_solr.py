from __future__ import annotations

import copy
import inspect
import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

import agentsorch.knowledge.search as knowledge_search_module
import agentsorch.knowledge.backends.solr_projection as solr_projection_module
from agentsorch.configuration import load_config
from agentsorch.context.resolution import ContextProviderDefinition, ContextResolver
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.knowledge.retrieval import RetrievalConfig
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    SearchIntent,
    SearchRequirement,
    SearchScope,
)
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, PlanStep
from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    KnowledgeProvenance,
    RepositoryIndexConfig,
    RepositoryIndexResult,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.index_contract import (
    IndexContractSolrSnapshot,
    bind_indexing_contract_store,
)
from agentsorch.knowledge.repository.evidence import KnowledgeEvidence, LexicalEvidence
from agentsorch.knowledge.repository.lexical import extract_lexical_code_identifiers
from agentsorch.knowledge.backends.solr import (
    SOLR_PROJECTION_VERSION,
    SolrBackend,
    SolrDocumentMapper,
    SolrIndexSnapshot,
    SolrIndexStore,
    SolrKnowledgeIndex,
    SolrSettings,
    _comparable_projection_record,
    corpus_checksum,
    extract_content_identifiers,
    extract_identifiers,
    solr_embedding_provider,
)
from agentsorch.knowledge.backends.solr_projection import (
    ProjectedKnowledgeRecord,
    SolrCanonicalDocumentReader,
    SolrProjectionCompiler,
)


_SCHEMA_TYPES = {
    "id": "string",
    "record_kind": "string",
    "source_type": "string",
    "source_ref": "string",
    "chunk_ref": "string",
    "repository": "string",
    "branch": "string",
    "document_revision": "string",
    "path": "string",
    "filename": "string",
    "language": "string",
    "knowledge_type": "string",
    "technical_role": "identifier_ci",
    "symbols": "identifier_ci",
    "symbol_types": "string",
    "symbol_tokens": "identifier_ci",
    "content": "text_general",
    "line_start": "pint",
    "line_end": "pint",
    "checksum": "string",
    "source_checksum": "string",
    "identifiers_exact": "identifier_ci",
    "content_identifiers_exact": "identifier_ci",
    "filename_exact": "identifier_ci",
    "path_text": "text_general",
    "path_segments": "identifier_ci",
    "route_methods": "identifier_ci",
    "route_paths": "identifier_ci",
    "route_mechanisms": "identifier_ci",
    "import_targets": "identifier_ci",
    "dependency_targets": "identifier_ci",
    "relation_types": "identifier_ci",
    "relation_targets": "identifier_ci",
    "relation_tokens": "identifier_ci",
    "documentation_text": "text_general",
    "structural_tokens": "identifier_ci",
    "canonical_payload": "string",
    "embedding_vector": "knn_vector_768",
    "embedding_provider": "string",
    "embedding_model": "string",
    "vector_dimensions": "pint",
    "embedding_serializer_mode": "string",
    "embedding_serializer_version": "string",
    "embedding_serializer_fingerprint": "string",
    "projection_fingerprint": "string",
    "projection_version": "string",
    "snapshot_revision": "string",
    "corpus_checksum": "string",
    "document_count": "pint",
    "snapshot_indexed_at": "string",
    "snapshot_status": "string",
}


def _schema_fields() -> list[dict[str, object]]:
    fields = [
        {"name": name, "type": field_type, "indexed": True, "stored": True}
        for name, field_type in _SCHEMA_TYPES.items()
    ]
    canonical_payload = next(item for item in fields if item["name"] == "canonical_payload")
    canonical_payload["indexed"] = False
    return fields


def _schema_field_types() -> list[dict[str, object]]:
    return [
        {
            "name": "knn_vector_768",
            "class": "solr.DenseVectorField",
            "vectorDimension": 768,
            "similarityFunction": "cosine",
            "knnAlgorithm": "hnsw",
            "vectorEncoding": "FLOAT32",
        }
    ]


class FakeEmbeddingProvider:
    provider_id = "fake-embedding"
    model_id = "fixture-model"

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(float(index) / 768 for index in range(768)) for _ in texts)


class MemorySolrTransport:
    def __init__(self) -> None:
        self.documents: dict[str, dict[str, object]] = {}
        self._pending_documents: dict[str, dict[str, object]] | None = None
        self.get_calls: list[tuple[str, dict[str, object]]] = []
        self.post_calls: list[tuple[str, object, dict[str, object]]] = []
        self.search_scores: dict[str, float] = {}
        self.dense_search_scores: dict[str, float] = {}
        self.search_result_ids: set[str] | None = None
        self.dense_result_ids: set[str] | None = None
        self.failure: KnowledgeSearchError | None = None

    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        normalized = dict(params or {})
        self.get_calls.append((path, normalized))
        if self.failure is not None:
            raise self.failure
        if path == "admin/ping":
            return {"status": "OK"}
        if path == "schema":
            return {
                "schema": {
                    "uniqueKey": "id",
                    "fields": _schema_fields(),
                    "fieldTypes": _schema_field_types(),
                }
            }
        if path == "get":
            realtime = (
                self.documents if self._pending_documents is None else self._pending_documents
            )
            ids = {item for item in str(normalized.get("ids", "")).split(",") if item}
            docs = [copy.deepcopy(item) for key, item in realtime.items() if key in ids]
            docs.sort(key=lambda item: str(item["id"]))
            return {"response": {"numFound": len(docs), "docs": docs}}
        if path != "select":
            raise AssertionError(f"unexpected GET path: {path}")
        docs = [copy.deepcopy(item) for item in self.documents.values()]
        filters = normalized.get("fq", [])
        if isinstance(filters, str):
            filters = [filters]
        for raw_filter in cast(list[str], filters):
            if raw_filter == "record_kind:snapshot":
                docs = [item for item in docs if item.get("record_kind") == "snapshot"]
            elif raw_filter == "record_kind:knowledge":
                docs = [item for item in docs if item.get("record_kind") == "knowledge"]
            elif raw_filter.startswith("{!term f=repository}"):
                repository = raw_filter.removeprefix("{!term f=repository}")
                docs = [item for item in docs if item.get("repository") == repository]
            elif raw_filter.startswith("{!term f=document_revision}"):
                revision = raw_filter.removeprefix("{!term f=document_revision}")
                docs = [item for item in docs if item.get("document_revision") == revision]
            elif raw_filter.startswith("path:("):
                allowed = {part.strip().strip('"') for part in raw_filter[6:-1].split(" OR ")}
                docs = [item for item in docs if item.get("path") in allowed]
            elif raw_filter.startswith("knowledge_type:("):
                allowed = {part.strip().strip('"') for part in raw_filter[16:-1].split(" OR ")}
                docs = [item for item in docs if item.get("knowledge_type") in allowed]
        query = str(normalized.get("q", ""))
        is_search = query != "*:*"
        if is_search:
            dense_query = query.startswith("{!knn ")
            allowed_ids = self.dense_result_ids if dense_query else self.search_result_ids
            if allowed_ids is not None:
                docs = [item for item in docs if str(item["id"]) in allowed_ids]
            scores = self.dense_search_scores if dense_query else self.search_scores
            for item in docs:
                item["score"] = scores.get(str(item["id"]), 1.0)
            docs.sort(key=lambda item: (-float(cast(float, item["score"])), str(item["id"])))
        else:
            docs.sort(key=lambda item: str(item["id"]))
        num_found = len(docs)
        start = int(cast(int, normalized.get("start", 0)))
        rows = int(cast(int, normalized.get("rows", 10)))
        return {"response": {"numFound": num_found, "docs": docs[start : start + rows]}}

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        normalized = dict(params or {})
        self.post_calls.append((path, copy.deepcopy(payload), normalized))
        if self.failure is not None:
            raise self.failure
        if path == "select":
            assert isinstance(payload, dict)
            return self.get(
                "select",
                {
                    "q": payload["query"],
                    "fq": payload.get("filter", []),
                    "rows": payload.get("limit", 10),
                    "fl": payload.get("fields", "*"),
                    "sort": payload.get("sort"),
                },
            )
        assert path == "update"
        pending = (
            copy.deepcopy(self.documents)
            if self._pending_documents is None
            else self._pending_documents
        )
        if isinstance(payload, list):
            for raw_item in payload:
                item = cast(dict[str, object], raw_item)
                pending[str(item["id"])] = copy.deepcopy(item)
        elif isinstance(payload, dict) and "delete" in payload:
            delete = payload["delete"]
            if isinstance(delete, list):
                for item in delete:
                    pending.pop(str(item["id"]), None)
            elif isinstance(delete, dict):
                query = str(delete["query"])
                if query == "*:*":
                    pending.clear()
                elif query.startswith('repository:"'):
                    repository = query.removeprefix('repository:"').removesuffix('"')
                    repository = repository.replace("\\/", "/")
                    pending = {
                        key: item
                        for key, item in pending.items()
                        if item.get("repository") != repository
                    }
                else:
                    raise AssertionError(f"unexpected delete query: {query}")
        elif isinstance(payload, dict) and "commit" in payload:
            if self._pending_documents is not None:
                self.documents = self._pending_documents
            self._pending_documents = None
            return {"responseHeader": {"status": 0}}
        elif isinstance(payload, dict) and "rollback" in payload:
            self._pending_documents = None
            return {"responseHeader": {"status": 0}}
        else:
            raise AssertionError(f"unexpected update payload: {payload!r}")
        self._pending_documents = pending
        if normalized.get("commit") == "true":
            self.documents = pending
            self._pending_documents = None
        return {"responseHeader": {"status": 0}}


class LegacyLexicalSchemaTransport(MemorySolrTransport):
    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        if path == "schema":
            vector_fields = {
                "embedding_vector",
                "embedding_provider",
                "embedding_model",
                "vector_dimensions",
                "embedding_serializer_mode",
                "embedding_serializer_version",
                "embedding_serializer_fingerprint",
            }
            return {
                "schema": {
                    "uniqueKey": "id",
                    "fields": [
                        item
                        for item in _schema_fields()
                        if item.get("name") not in vector_fields
                    ],
                }
            }
        return super().get(path, params)


class FailOnceSolrTransport(MemorySolrTransport):
    def __init__(self) -> None:
        super().__init__()
        self.failure_predicate: Callable[[object], bool] | None = None

    def arm(self, predicate: Callable[[object], bool]) -> None:
        self.failure_predicate = predicate

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        if self.failure_predicate is not None and self.failure_predicate(payload):
            self.failure_predicate = None
            raise KnowledgeSearchError("injected update failure", category="index_update_failure")
        return super().post(path, payload, params)


def _document(
    *,
    document_id: str = "kdoc-1",
    path: str = "src/OrderHistoryService.ts",
    content: str = "export function get_order_history2() { return OrderHistoryService; }",
    knowledge_type: str = "code",
    revision: str = "rev-a",
    checksum: str = "chunk-checksum",
    repository: str = "example/repo",
    symbols: tuple[str, ...] = ("OrderHistoryService",),
    language: str | None = "typescript",
    lexical_identifiers: tuple[str, ...] | None = None,
) -> KnowledgeDocument:
    source_ref = f"repo://{repository}/{path}"
    canonical_identifiers = (
        extract_lexical_code_identifiers(language, content) or ()
        if lexical_identifiers is None
        else lexical_identifiers
    )
    return KnowledgeDocument(
        id=document_id,
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=f"{source_ref}#lines:region:0:segment:0",
        repository=repository,
        branch="main",
        revision=revision,
        path=path,
        filename=Path(path).name,
        language=language,
        knowledge_type=knowledge_type,
        technical_role="service",
        symbols=symbols,
        symbol_types=tuple("function" for _ in symbols),
        content=content,
        line_start=1,
        line_end=1,
        checksum=checksum,
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=f"{source_ref}#lines:region:0:segment:0",
            repository=repository,
            revision=revision,
            path=path,
            line_start=1,
            line_end=1,
            source_checksum="source-checksum",
        ),
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=canonical_identifiers)
        ),
        metadata={"chunk_discriminator": "lines:region:0:segment:0"},
        indexed_at="2026-08-14T00:00:00+00:00",
    )


def _settings() -> SolrSettings:
    return SolrSettings(url="http://solr.test/solr", collection="knowledge")


def _store(
    transport: MemorySolrTransport,
    *,
    batch_size: int = 200,
) -> SolrIndexStore:
    return SolrIndexStore(
        transport,
        SolrSettings(
            url="http://solr.test/solr",
            collection="knowledge",
            batch_size=batch_size,
        ),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )


def _snapshot(document: KnowledgeDocument, *, revision: str = "rev-a") -> SolrIndexSnapshot:
    return SolrIndexSnapshot(
        repository=document.repository,
        branch=document.branch,
        revision=revision,
        corpus_checksum=corpus_checksum((document,)),
        document_count=1,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )


def _vector_index_result(tmp_path: Path) -> RepositoryIndexResult:
    (tmp_path / "service.py").write_text(
        "def load_history():\n    return True\n",
        encoding="utf-8",
    )
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        )
    ).index(tmp_path)


def test_lexical_schema_remains_valid_without_vector_fields() -> None:
    transport = LegacyLexicalSchemaTransport()
    lexical_store = _store(transport)

    lexical_store.validate_schema()

    vector_store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with pytest.raises(KnowledgeSearchError) as missing_vectors:
        vector_store.validate_schema(require_vectors=True)

    assert missing_vectors.value.category == "schema_mismatch"
    missing = cast(list[str], missing_vectors.value.metadata["missing_fields"])
    assert "embedding_vector" in missing
    assert "embedding_serializer_fingerprint" in missing


def test_staged_vector_comparison_normalizes_solr_float32_precision() -> None:
    original = 1.0 / 3.0
    solr_float32 = 0.3333333432674408

    expected = _comparable_projection_record(
        {"id": "vector", "embedding_vector": [original]}
    )
    actual = _comparable_projection_record(
        {"id": "vector", "embedding_vector": [solr_float32]}
    )

    assert expected == actual
    assert expected["embedding_vector"] == [solr_float32]


def test_vector_indexing_is_opt_in_and_preserves_lexical_projection(
    tmp_path: Path,
) -> None:
    result = _vector_index_result(tmp_path)
    transport = MemorySolrTransport()
    lexical_store = _store(transport)

    lexical_store.full_rebuild(result)

    lexical_record = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    )
    lexical_snapshot = lexical_store.load_snapshot(result.repository)
    assert "embedding_vector" not in lexical_record
    assert lexical_snapshot.embedding_provider is None
    assert lexical_snapshot.embedding_model is None
    assert lexical_snapshot.vector_dimensions is None


def test_vector_enabled_store_persists_embedding_identity_and_projection_vectors(
    tmp_path: Path,
) -> None:
    index_result = _vector_index_result(tmp_path)
    transport = MemorySolrTransport()
    store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )

    result = store.full_rebuild(index_result)

    record = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    )
    assert len(cast(list[float], record["embedding_vector"])) == 768
    assert result.snapshot.embedding_provider == "fake-embedding"
    assert result.snapshot.embedding_model == "fixture-model"
    assert result.snapshot.vector_dimensions == 768
    assert result.snapshot.embedding_serializer_mode == "projection-v3"
    assert result.snapshot.embedding_serializer_version == "2"
    assert result.snapshot.embedding_serializer_fingerprint
    assert store.load_snapshot(index_result.repository) == result.snapshot


def test_sync_rebuilds_when_vector_identity_changes(
    tmp_path: Path,
) -> None:
    index_result = _vector_index_result(tmp_path)
    transport = MemorySolrTransport()
    lexical_store = _store(transport)
    lexical_store.full_rebuild(index_result)
    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository=index_result.repository,
            branch=index_result.branch,
            revision=index_result.revision,
        )
    )

    vector_store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    promoted = SolrKnowledgeIndex(vector_store, indexer).sync(tmp_path)

    assert promoted.mode == "full_rebuild"
    assert promoted.snapshot.embedding_provider == "fake-embedding"
    vector_record = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    )
    assert len(cast(list[float], vector_record["embedding_vector"])) == 768

    demoted = SolrKnowledgeIndex(lexical_store, indexer).sync(tmp_path)

    assert demoted.mode == "full_rebuild"
    assert demoted.snapshot.embedding_provider is None
    lexical_record = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    )
    assert "embedding_vector" not in lexical_record



def test_direct_incremental_sync_fails_closed_when_vector_identity_changes(
    tmp_path: Path,
) -> None:
    index_result = _vector_index_result(tmp_path)
    transport = MemorySolrTransport()
    lexical_store = _store(transport)
    lexical_store.full_rebuild(index_result)
    before = copy.deepcopy(transport.documents)

    vector_store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )

    with pytest.raises(KnowledgeSearchError) as stale:
        vector_store.incremental_sync(index_result)

    assert stale.value.category == "index_stale"
    assert stale.value.metadata["rebuild_required"] is True
    assert stale.value.metadata["reason"] == "embedding_identity_changed"
    assert transport.documents == before


def _dense_retrieval(*, hybrid: bool = False, model: str = "fixture-model") -> RetrievalConfig:
    return RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "fake-embedding",
                    "model": model,
                },
            },
            "hybrid": {
                "enabled": hybrid,
                "strategy": "rrf",
            },
        }
    )


def _vectorized_search_store(
    tmp_path: Path,
    transport: MemorySolrTransport,
) -> SolrIndexStore:
    result = _vector_index_result(tmp_path)
    store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    store.full_rebuild(result)
    return store


def test_dense_search_uses_native_knn_without_fabricating_lexical_grounding(
    tmp_path: Path,
) -> None:
    store = _vectorized_search_store(tmp_path, MemorySolrTransport())
    transport = cast(MemorySolrTransport, store.transport)
    knowledge = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    )
    transport.dense_search_scores[str(knowledge["id"])] = 0.91
    backend = SolrBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )
    signal = QuerySignal(
        value="load_history",
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="user",
        source="demand",
        section="objective",
        protected=True,
        required=True,
    )

    response = backend.search(
        SearchIntent(
            exact_terms=("load_history",),
            semantic_terms=("history loading",),
            signals=(signal,),
        ),
        SearchScope(
            workspace=tmp_path,
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
            retrieval=_dense_retrieval(),
        ),
        (),
    )

    assert response.metadata["retrieval_mode"] == "dense"
    assert response.metadata["vector_only"] is True
    assert response.metadata["lexical_fallback"] is False
    assert response.metadata["hybrid_fusion"] is False
    assert len(response.results) == 1
    result = response.results[0]
    assert result.capabilities == ("implementation",)
    assert result.matched_terms == ()
    assert result.matched_signals == ()
    assert result.query_matches == ()
    assert result.metadata["matched_channels"] == []
    assert result.metadata["dense_rank"] == 1
    assert result.observations
    dense_query = next(
        cast(dict[str, object], payload)
        for path, payload, _ in transport.post_calls
        if path == "select"
        and isinstance(payload, dict)
        and str(payload.get("query", "")).startswith("{!knn ")
    )
    assert str(dense_query["query"]).startswith("{!knn f=embedding_vector topK=10}")
    assert "{!term f=repository}example/repo" in cast(
        list[str], dense_query["filter"]
    )
    assert not any(
        str(item).startswith("{!term f=document_revision}")
        for item in cast(list[str], dense_query["filter"])
    )


def test_dense_search_uses_snapshot_revision_without_excluding_unchanged_chunks(
    tmp_path: Path,
) -> None:
    (tmp_path / "stable.py").write_text(
        "def stable_history():\n    return True\n",
        encoding="utf-8",
    )
    (tmp_path / "changed.py").write_text(
        "def changed_history():\n    return 1\n",
        encoding="utf-8",
    )
    first_indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        )
    )
    transport = MemorySolrTransport()
    store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    first = first_indexer.index(tmp_path)
    store.full_rebuild(first)
    previous = store.load_documents("example/repo")

    (tmp_path / "changed.py").write_text(
        "def changed_history():\n    return 2\n",
        encoding="utf-8",
    )
    second_indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-b",
        )
    )
    second = second_indexer.index(tmp_path, previous_documents=previous)
    store.incremental_sync(second)

    stable_record = next(
        item
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
        and item.get("path") == "stable.py"
    )
    assert stable_record["document_revision"] == "rev-a"
    transport.dense_search_scores[str(stable_record["id"])] = 0.99
    backend = SolrBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )

    response = backend.search(
        SearchIntent(semantic_terms=("stable history",)),
        SearchScope(
            workspace=tmp_path,
            revision="rev-b",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
            retrieval=_dense_retrieval(),
        ),
        (),
    )

    assert response.metadata["snapshot_revision"] == "rev-b"
    assert any(item.source == "stable.py" for item in response.results)
    dense_query = next(
        cast(dict[str, object], payload)
        for path, payload, _ in transport.post_calls
        if path == "select"
        and isinstance(payload, dict)
        and str(payload.get("query", "")).startswith("{!knn ")
    )
    assert not any(
        str(item).startswith("{!term f=document_revision}")
        for item in cast(list[str], dense_query["filter"])
    )


def test_dense_search_fails_closed_on_embedding_snapshot_identity_drift(
    tmp_path: Path,
) -> None:
    store = _vectorized_search_store(tmp_path, MemorySolrTransport())
    transport = cast(MemorySolrTransport, store.transport)

    class OtherModelEmbeddingProvider(FakeEmbeddingProvider):
        model_id = "other-model"

    backend = SolrBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: OtherModelEmbeddingProvider(),
    )

    with pytest.raises(KnowledgeSearchError) as stale:
        backend.search(
            SearchIntent(semantic_terms=("history",)),
            SearchScope(
                workspace=tmp_path,
                revision="rev-a",
                repository="example/repo",
                knowledge_types=("code",),
                max_results=10,
                settings={"url": "http://solr.test/solr", "collection": "knowledge"},
                retrieval=_dense_retrieval(model="other-model"),
            ),
            (),
        )

    assert stale.value.category == "index_stale"
    assert stale.value.metadata["rebuild_required"] is True
    mismatches = cast(
        dict[str, dict[str, object]],
        stale.value.metadata["embedding_identity_mismatches"],
    )
    assert mismatches["embedding_model"] == {
        "expected": "other-model",
        "actual": "fixture-model",
    }
    assert not any(
        path == "select"
        and isinstance(payload, dict)
        and str(payload.get("query", "")).startswith("{!knn ")
        for path, payload, _ in transport.post_calls
    )


def test_hybrid_search_uses_rrf_and_preserves_channel_provenance(
    tmp_path: Path,
) -> None:
    for name, symbol in (
        ("alpha.py", "shared_target"),
        ("beta.py", "shared_target"),
        ("gamma.py", "semantic_neighbor"),
    ):
        (tmp_path / name).write_text(
            f"def {symbol}():\n    return True\n",
            encoding="utf-8",
        )
    index_result = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        )
    ).index(tmp_path)
    transport = MemorySolrTransport()
    store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    store.full_rebuild(index_result)
    ids_by_path = {
        str(item["path"]): str(item["id"])
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    }
    alpha = ids_by_path["alpha.py"]
    beta = ids_by_path["beta.py"]
    gamma = ids_by_path["gamma.py"]
    transport.search_result_ids = {alpha, beta}
    transport.dense_result_ids = {beta, gamma}
    transport.search_scores = {alpha: 10.0, beta: 5.0}
    transport.dense_search_scores = {beta: 0.95, gamma: 0.90}
    backend = SolrBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )
    signal = QuerySignal(
        value="shared_target",
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="user",
        source="demand",
        section="objective",
        protected=True,
        required=True,
    )

    response = backend.search(
        SearchIntent(exact_terms=("shared_target",), signals=(signal,)),
        SearchScope(
            workspace=tmp_path,
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=3,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
            retrieval=_dense_retrieval(hybrid=True),
        ),
        (),
    )

    assert response.metadata["retrieval_mode"] == "hybrid"
    assert response.metadata["fusion_strategy"] == "rrf"
    assert response.metadata["fusion_parameters"] == {"k": 60}
    assert str(response.metadata["fusion_input_fingerprint"]).startswith("sha256:")
    assert response.metadata["fusion_normalization_identity"] == (
        "projection-v3-channel-scores-v1"
    )
    assert response.metadata["rrf_k"] == 60
    assert response.metadata["lexical_candidates_considered"] == 2
    assert response.metadata["dense_candidates_considered"] == 2
    assert [item.source for item in response.results] == [
        "beta.py",
        "alpha.py",
        "gamma.py",
    ]
    beta_result, alpha_result, gamma_result = response.results
    assert beta_result.metadata["lexical_rank"] == 2
    assert beta_result.metadata["dense_rank"] == 1
    assert beta_result.metadata["fused_rank"] == 1
    assert cast(float, beta_result.metadata["rrf_lexical_contribution"]) > 0
    assert cast(float, beta_result.metadata["rrf_dense_contribution"]) > 0
    assert beta_result.query_matches
    assert alpha_result.metadata["lexical_rank"] == 1
    assert alpha_result.metadata["dense_rank"] is None
    assert gamma_result.metadata["lexical_rank"] is None
    assert gamma_result.metadata["dense_rank"] == 2
    assert gamma_result.matched_terms == ()
    assert gamma_result.matched_signals == ()
    assert gamma_result.query_matches == ()
    assert gamma_result.metadata["matched_channels"] == []
    assert gamma_result.capabilities == ("implementation",)
    order = cast(list[dict[str, object]], response.metadata["candidate_order_before_cutoff"])
    assert [
        (item["source"], item["lexical_rank"], item["dense_rank"], item["fused_rank"])
        for item in order
    ] == [
        ("beta.py", 2, 1, 1),
        ("alpha.py", 1, None, 2),
        ("gamma.py", None, 2, 3),
    ]
    assert all(item["fusion_strategy"] == "rrf" for item in order)
    assert all(item["fusion_parameters"] == {"k": 60} for item in order)
    assert all(
        item["fusion_input_fingerprint"]
        == response.metadata["fusion_input_fingerprint"]
        for item in order
    )
    beta_telemetry = order[0]
    assert beta_telemetry["lexical_normalized_score"] is not None
    assert beta_telemetry["dense_normalized_score"] is not None
    assert beta_telemetry["lexical_raw_score"] == 5.0
    assert beta_telemetry["dense_raw_score"] == 0.95


def test_hybrid_diagnostic_window_does_not_expand_fusion_budget(
    tmp_path: Path,
) -> None:
    for name, symbol in (
        ("alpha.py", "alpha_target"),
        ("beta.py", "beta_target"),
        ("gamma.py", "gamma_target"),
    ):
        (tmp_path / name).write_text(
            f"def {symbol}():\n    return True\n",
            encoding="utf-8",
        )
    index_result = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        )
    ).index(tmp_path)
    transport = MemorySolrTransport()
    store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    store.full_rebuild(index_result)
    ids_by_path = {
        str(item["path"]): str(item["id"])
        for item in transport.documents.values()
        if item.get("record_kind") == "knowledge"
    }
    alpha = ids_by_path["alpha.py"]
    beta = ids_by_path["beta.py"]
    gamma = ids_by_path["gamma.py"]
    transport.search_result_ids = {alpha, beta}
    transport.dense_result_ids = {gamma, beta}
    transport.search_scores = {alpha: 10.0, beta: 9.0}
    transport.dense_search_scores = {gamma: 0.99, beta: 0.98}
    backend = SolrBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )

    response = backend.search(
        SearchIntent(semantic_terms=("target",)),
        SearchScope(
            workspace=tmp_path,
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=1,
            settings={
                "url": "http://solr.test/solr",
                "collection": "knowledge",
                "diagnostic_candidate_window": 3,
            },
            retrieval=_dense_retrieval(hybrid=True),
        ),
        (),
    )

    assert all(item.source != "beta.py" for item in response.results)
    assert response.metadata["lexical_candidates_observed"] == 2
    assert response.metadata["dense_candidates_observed"] == 2
    assert response.metadata["lexical_candidates_considered"] == 1
    assert response.metadata["dense_candidates_considered"] == 1
    assert response.metadata["candidates_considered"] == 2


def test_document_mapping_is_lossless_and_preserves_generic_exact_identifiers() -> None:
    document = _document(
        content="snake_case camelCase PascalCase value2 _private $token",
        symbols=(),
    )

    projection = SolrDocumentMapper().to_solr(document)
    reconstructed = SolrDocumentMapper().from_solr(projection)

    identifiers = set(extract_identifiers(document))
    assert {"snake_case", "camelcase", "pascalcase", "value2", "_private", "$token"} <= identifiers
    assert projection["record_kind"] == "knowledge"
    assert projection["knowledge_type"] == "code"
    assert projection["identifiers_exact"] == list(extract_identifiers(document))
    assert projection["content_identifiers_exact"] == list(
        extract_content_identifiers(document)
    )
    assert "orderhistoryservice" in cast(list[str], projection["identifiers_exact"])
    assert "orderhistoryservice" not in cast(
        list[str], projection["content_identifiers_exact"]
    )
    assert reconstructed == document


def test_projection_compiler_is_deterministic_lossless_and_metadata_safe() -> None:
    document = _document()
    metadata_before = copy.deepcopy(document.metadata)
    compiler = SolrProjectionCompiler()

    first = compiler.compile(document)
    second = compiler.compile(document)
    record = first.to_solr()
    expected_canonical_payload = json.dumps(
        document.to_mapping(),
        sort_keys=True,
        separators=(",", ":"),
    )

    assert isinstance(first, ProjectedKnowledgeRecord)
    assert first == second
    assert record == second.to_solr()
    assert record["canonical_payload"] == expected_canonical_payload
    assert SolrCanonicalDocumentReader().read(record) == document
    assert document.metadata == metadata_before
    canonical = json.loads(str(record["canonical_payload"]))
    assert canonical["metadata"] == metadata_before
    assert {
        "identifiers_exact",
        "content_identifiers_exact",
        "filename_exact",
        "path_text",
        "projection_version",
    }.isdisjoint(canonical["metadata"])


def test_projection_compiler_accepts_only_canonical_document_input() -> None:
    assert tuple(inspect.signature(SolrProjectionCompiler.compile).parameters) == (
        "self",
        "document",
    )
    assert tuple(inspect.signature(SolrDocumentMapper.to_solr).parameters) == (
        "self",
        "document",
    )
    assert not hasattr(solr_projection_module, "extract_lexical_code_identifiers")


def test_unknown_future_evidence_fails_closed_without_rewriting_canonical_payload() -> None:
    record = SolrProjectionCompiler().compile(_document()).to_solr()
    canonical = json.loads(str(record["canonical_payload"]))
    canonical["evidence"]["future_relation_pack"] = {
        "kind": "future_relation",
        "target": "SharedContract",
    }
    future_payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    record["canonical_payload"] = future_payload

    with pytest.raises(KnowledgeSearchError) as unsupported:
        SolrCanonicalDocumentReader().read(record)

    assert unsupported.value.category == "response_parsing_failure"
    assert unsupported.value.metadata["unknown_evidence_fields"] == [
        "future_relation_pack"
    ]
    assert record["canonical_payload"] == future_payload


def test_previous_canonical_payload_without_lexical_evidence_is_readable() -> None:
    record = SolrProjectionCompiler().compile(_document()).to_solr()
    canonical = json.loads(str(record["canonical_payload"]))
    canonical["evidence"].pop("lexical")
    previous_payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    record["canonical_payload"] = previous_payload

    restored = SolrCanonicalDocumentReader().read(record)

    assert restored.evidence.lexical == LexicalEvidence()
    assert record["canonical_payload"] == previous_payload


def test_js_exact_content_identifiers_exclude_strings_comments_and_keep_code() -> None:
    content = (
        "// UserService should call UserRepository\n"
        "export const prompt = {\n"
        "  taskPrompt: () => {\n"
        "    return 'You are an empathetic neurocoach specialized in ADHD';\n"
        "  },\n"
        "  createError: `${MEDICATION_MESSAGES_PREFIX}.createError`,\n"
        "  nested: { something: other },\n"
        "  'quoted-key': textualValue\n"
        "};\n"
        "const value = repository.findUser(id);\n"
    )
    document = _document(
        path="src/constants/messages/prompt.js",
        content=content,
        symbols=("prompt",),
        language="javascript",
    )

    projection = SolrDocumentMapper().to_solr(document)
    content_identifiers = set(cast(list[str], projection["content_identifiers_exact"]))
    identifiers = set(cast(list[str], projection["identifiers_exact"]))

    assert {
        "prompt",
        "taskprompt",
        "return",
        "createerror",
        "medication_messages_prefix",
        "nested",
        "something",
        "other",
        "textualvalue",
        "value",
        "repository",
        "finduser",
        "id",
    } <= content_identifiers
    assert {
        "userservice",
        "userrepository",
        "you",
        "are",
        "an",
        "empathetic",
        "neurocoach",
        "specialized",
        "adhd",
        "quoted",
        "key",
        "$",
    }.isdisjoint(content_identifiers)
    assert "prompt.js" not in content_identifiers
    assert "prompt" in identifiers
    assert "messages" in identifiers
    assert projection["content"] == content
    canonical = json.loads(str(projection["canonical_payload"]))
    assert canonical["content"] == content


def test_exact_identifier_hygiene_covers_python_java_and_compatible_fallback() -> None:
    python = _document(
        path="src/service.py",
        language="python",
        symbols=(),
        content=(
            "# UserRepository should be called\n"
            "def find_user(user_id):\n"
            "    message = 'You are empathetic'\n"
            "    return repository.find(user_id)\n"
        ),
    )
    java = _document(
        path="src/Service.java",
        language="java",
        symbols=(),
        content=(
            "// HiddenRepository\n"
            "String prompt = \"\"\"You are an empathetic neurocoach\n"
            "specialized in ADHD\"\"\";\n"
            "return repository.findUser(id);\n"
        ),
    )
    markdown = _document(
        path="README.md",
        language="markdown",
        knowledge_type="documentation",
        symbols=(),
        content="You are an empathetic neurocoach",
    )

    python_ids = set(extract_content_identifiers(python))
    java_ids = set(extract_content_identifiers(java))
    markdown_ids = set(extract_content_identifiers(markdown))

    assert {"def", "find_user", "user_id", "return", "repository", "find"} <= python_ids
    assert {"userrepository", "you", "are", "empathetic"}.isdisjoint(python_ids)
    assert {"string", "prompt", "return", "repository", "finduser", "id"} <= java_ids
    assert {
        "hiddenrepository",
        "you",
        "are",
        "an",
        "empathetic",
        "neurocoach",
        "specialized",
        "adhd",
    }.isdisjoint(java_ids)
    assert {"you", "are", "an", "empathetic", "neurocoach"} <= markdown_ids


@pytest.mark.parametrize("line_start", [1, 20])
def test_supported_document_without_lexical_evidence_fails_closed(
    line_start: int,
) -> None:
    initial = _document(
        path="src/messages.js",
        language="javascript",
        symbols=(),
        content="User.findFake() inside continued template text",
        lexical_identifiers=(),
    )
    document = replace(
        initial,
        line_start=line_start,
        line_end=line_start,
        provenance=replace(
            initial.provenance,
            line_start=line_start,
            line_end=line_start,
        ),
    )

    projection = SolrProjectionCompiler().compile(document).to_solr()

    assert projection["content_identifiers_exact"] == []


def test_non_initial_chunk_uses_canonical_source_proven_lexical_evidence() -> None:
    initial = _document(
        path="src/messages.js",
        language="javascript",
        symbols=(),
        content="User.findById(id) inside continued template expression",
    )
    document = replace(
        initial,
        line_start=20,
        line_end=20,
        provenance=replace(initial.provenance, line_start=20, line_end=20),
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=("User", "findById", "id"))
        ),
    )

    assert extract_content_identifiers(document) == ("user", "findbyid", "id")


def test_code_and_tests_remain_distinct_in_the_same_projection() -> None:
    mapper = SolrDocumentMapper()

    code = mapper.to_solr(_document())
    tests = mapper.to_solr(
        _document(
            document_id="kdoc-test",
            path="tests/OrderHistoryService.test.ts",
            knowledge_type="tests",
        )
    )

    assert code["knowledge_type"] == "code"
    assert tests["knowledge_type"] == "tests"
    assert code["record_kind"] == tests["record_kind"] == "knowledge"


def test_settings_validate_url_collection_timeout_and_configurable_boosts() -> None:
    settings = SolrSettings.from_mapping(
        {
            "url": "https://search.example/solr/",
            "collection": "project-knowledge",
            "timeout_seconds": 2.5,
            "diagnostic_candidate_window": 200,
            "signal_type_boosts": {"hint": 0.5},
            "field_boosts": {"identifiers_exact": 20, "content": 0.75},
        }
    )

    assert settings.url == "https://search.example/solr"
    assert settings.field_boosts["identifiers_exact"] == 20
    assert settings.field_boosts["content"] == 0.75
    assert settings.signal_type_boosts["hint"] == 0.5
    assert settings.diagnostic_candidate_window == 200
    with pytest.raises(KnowledgeSearchError, match="unsupported Solr boost"):
        SolrSettings.from_mapping({"field_boosts": {"benchmark_file": 99}})
    with pytest.raises(KnowledgeSearchError, match="unsupported Solr query signal"):
        SolrSettings.from_mapping({"signal_type_boosts": {"benchmark": 99}})


def test_search_maps_structured_intent_scope_and_bounded_scores() -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    first = _document()
    second = _document(
        document_id="kdoc-2",
        path="src/OrderNoise.ts",
        content="const order = true",
        checksum="noise-checksum",
    )
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum((first, second)),
        document_count=2,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for item in (mapper.to_solr(first), mapper.to_solr(second), snapshot.to_solr()):
        transport.documents[str(item["id"])] = item
    transport.search_scores = {first.id: 8.0, second.id: 3.0}
    signal = QuerySignal(
        value="get_order_history2",
        type="exact",
        classification="exact_identifier",
        priority=90,
        weight=2.0,
        origin="user",
        source="demand",
        section="objective",
        protected=True,
        required=True,
    )
    backend = SolrBackend(transport_factory=lambda _: transport, timer=lambda: 1.0)
    scope = SearchScope(
        workspace=Path("."),
        revision="rev-a",
        repository="example/repo",
        knowledge_types=("code",),
        max_results=1,
        settings={
            "url": "http://solr.test/solr",
            "collection": "knowledge",
            "language": "typescript",
            "source_type": ["repository"],
        },
    )

    response = backend.search(
        SearchIntent(
            exact_terms=("get_order_history2",),
            semantic_terms=("order history",),
            hints=("service",),
            signals=(signal,),
        ),
        scope,
        (
            SearchRequirement(
                id="implementation", knowledge_type="code", capabilities=("implementation",)
            ),
        ),
    )

    result = response.results[0]
    assert result.id == first.id
    assert 0 <= result.score <= 1
    assert 0 <= cast(float, result.query_alignment_score) <= 1
    assert result.revision == "rev-a"
    assert result.metadata["document_revision"] == "rev-a"
    assert result.metadata["raw_solr_score"] == 8.0
    assert result.matched_signals == (signal,)
    assert "implementation" in result.capabilities
    assert response.metadata["requirement_allocation"] == "disabled_v1"
    assert "satisfied_requirements" not in response.metadata
    search_params = transport.get_calls[-1][1]
    assert search_params["rows"] == 1
    assert "record_kind:knowledge" in cast(list[str], search_params["fq"])
    assert 'knowledge_type:("code")' in cast(list[str], search_params["fq"])
    assert 'language:("typescript")' in cast(list[str], search_params["fq"])
    assert 'source_type:("repository")' in cast(list[str], search_params["fq"])
    assert search_params["qf"] == "content^1"
    assert 'content_identifiers_exact:"get_order_history2"' in str(search_params["q"])
    assert 'identifiers_exact:"order history"' not in str(search_params["q"])
    assert 'identifiers_exact:"service"' not in str(search_params["q"])
    query_telemetry = cast(dict[str, object], response.metadata["solr_query"])
    assert query_telemetry["q"] == "<redacted>"
    assert query_telemetry["filter_fields"] == [
        "record_kind",
        "repository",
        "knowledge_type",
        "language",
        "source_type",
    ]
    assert "example/repo" not in str(query_telemetry)
    assert response.metadata["output_limit"] == 1


def test_query_mapping_preserves_signal_types_until_solr_fields() -> None:
    transport = MemorySolrTransport()
    document = _document(
        content="export function generate_invoice() { return processInvoice(); }",
        symbols=("generate_invoice",),
    )
    snapshot = _snapshot(document)
    mapper = SolrDocumentMapper()
    transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    signals = tuple(
        QuerySignal(
            value=value,
            type=signal_type,  # type: ignore[arg-type]
            classification=f"fixture_{signal_type}",
            priority=50,
                weight=1.0,
                origin="user",
                source="demand",
                section="objective",
            )
        for signal_type, value in (
            ("exact", "generate_invoice"),
            ("reference", "InvoiceService.ts"),
            ("semantic", "invoice processing"),
            ("hint", "service"),
            ("hint", "business"),
        )
    )

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(signals=signals),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    params = transport.get_calls[-1][1]
    query = str(params["q"])
    assert params["qf"] == "content^1"
    assert 'content_identifiers_exact:"generate_invoice"' in query
    assert 'symbols:"generate_invoice"' in query
    assert 'filename_exact:"invoiceservice.ts"' in query
    assert 'path_text:"invoiceservice.ts"' in query
    assert 'content:"invoice processing"' in query
    assert 'path_text:"invoice processing"' in query
    assert 'technical_role:"invoice processing"' in query
    assert 'identifiers_exact:"invoice processing"' not in query
    assert 'symbols:"invoice processing"' not in query
    assert 'identifiers_exact:"service"' not in query
    assert 'symbols:"business"' not in query
    mapping = cast(dict[str, object], response.metadata["typed_query_mapping"])
    fields = cast(dict[str, list[str]], mapping["fields_by_signal_type"])
    assert fields["semantic"] == [
        "content",
        "path_text",
        "technical_role",
        "documentation_text",
    ]
    assert fields["hint"] == [
        "content",
        "path_text",
        "technical_role",
        "route_methods",
        "route_mechanisms",
    ]


@pytest.mark.parametrize(
    ("document", "intent", "expected_capabilities"),
    (
        (
            _document(content="const history = loadArchive()", symbols=()),
            SearchIntent(semantic_terms=("history",)),
            (),
        ),
        (
            _document(content="export function build_order_report() {}", symbols=()),
            SearchIntent(exact_terms=("build_order_report",)),
            ("implementation",),
        ),
        (
            _document(content="export function renderReport() {}", symbols=("renderReport",)),
            SearchIntent(exact_terms=("renderReport",)),
            ("implementation",),
        ),
        (
            _document(
                path="src/build_order_report.ts",
                content="export const legacy = true",
                symbols=(),
            ),
            SearchIntent(exact_terms=("build_order_report",)),
            (),
        ),
        (
            _document(
                path="src/build_order_report/legacy.ts",
                content="export const legacy = true",
                symbols=(),
            ),
            SearchIntent(exact_terms=("build_order_report",)),
            (),
        ),
        (
            _document(content="export function renderReport() {}", symbols=("renderReport",)),
            SearchIntent(semantic_terms=("renderReport",)),
            ("implementation",),
        ),
        (
            _document(
                path="tests/order_report.test.ts",
                content="test('history', () => true)",
                knowledge_type="tests",
                symbols=(),
            ),
            SearchIntent(semantic_terms=("history",)),
            ("tests",),
        ),
    ),
)
def test_capability_classification_requires_structural_implementation_evidence(
    document: KnowledgeDocument,
    intent: SearchIntent,
    expected_capabilities: tuple[str, ...],
) -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    snapshot = _snapshot(document)
    transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()

    response = SolrBackend(transport_factory=lambda _: transport).search(
        intent,
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=(document.knowledge_type,),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    assert response.results[0].capabilities == expected_capabilities
    assert set(response.results[0].capability_sources) == set(expected_capabilities)


@pytest.mark.parametrize(
    ("document", "expected_channel", "expected_evidence"),
    (
        (
            _document(
                path="src/build_order_report.ts",
                content="export const legacy = true",
                symbols=(),
            ),
            "identifier_exact_filename",
            (),
        ),
        (
            _document(
                path="src/build_order_report/legacy.ts",
                content="export const legacy = true",
                symbols=(),
            ),
            "identifier_exact_path",
            (),
        ),
        (
            _document(content="export function build_order_report() {}", symbols=()),
            "identifier_exact_content",
            ("function_declaration",),
        ),
        (
            _document(content="export const legacy = true", symbols=("build_order_report",)),
            "symbol",
            ("executable_symbol",),
        ),
    ),
)
def test_identifier_match_provenance_controls_implementation_capability(
    document: KnowledgeDocument,
    expected_channel: str,
    expected_evidence: tuple[str, ...],
) -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    snapshot = _snapshot(document)
    transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(exact_terms=("build_order_report",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    result = response.results[0]
    assert expected_channel in cast(list[str], result.metadata["matched_channels"])
    assert tuple(cast(list[str], result.metadata["implementation_evidence"])) == expected_evidence
    assert ("implementation" in result.capabilities) is bool(expected_evidence)


def test_semantic_reuse_alignment_is_strong_only_with_structural_domain_evidence() -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    reusable = _document(
        document_id="reusable-customer-report",
        path="src/services/CustomerReportService.ts",
        content=(
            "export const listCustomerReports = async ({ customerId, historyFilter }) => { "
            "return loadCustomerReportHistory(customerId, historyFilter); };"
        ),
        checksum="reusable-checksum",
        symbols=(),
    )
    one_word_noise = _document(
        document_id="order-service-noise",
        path="src/services/OrderService.ts",
        content="export class OrderService { listOrders(customer) { return customer.orders; } }",
        checksum="noise-checksum",
        symbols=("OrderService",),
    )
    filename_only = _document(
        document_id="filename-only",
        path="src/create_customer_report.ts",
        content="export const legacy = true;",
        checksum="filename-checksum",
        symbols=(),
    )
    exact = _document(
        document_id="exact-customer-report",
        path="src/report.ts",
        content="export function create_customer_report() { return []; }",
        checksum="exact-checksum",
        symbols=("create_customer_report",),
    )
    documents = (reusable, one_word_noise, filename_only, exact)
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum(documents),
        document_count=len(documents),
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for document in documents:
        transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(
            exact_terms=("create_customer_report",),
            semantic_terms=("customer", "report", "history", "filters"),
        ),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    results = {item.id: item for item in response.results}
    assert "implementation" in results[reusable.id].capabilities
    assert cast(float, results[reusable.id].query_alignment_score) >= 0.45
    assert "implementation" in results[one_word_noise.id].capabilities
    assert cast(float, results[one_word_noise.id].query_alignment_score) < 0.45
    assert "implementation" not in results[filename_only.id].capabilities
    assert "implementation" in results[exact.id].capabilities
    assert cast(float, results[exact.id].query_alignment_score) > cast(
        float, results[reusable.id].query_alignment_score
    )


def test_hint_only_cannot_align_structural_implementation() -> None:
    transport = MemorySolrTransport()
    document = _document(
        path="src/services/PaymentService.ts",
        content="export class PaymentService { charge() { return true; } }",
        symbols=("PaymentService",),
    )
    mapper = SolrDocumentMapper()
    transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[_snapshot(document).id] = _snapshot(document).to_solr()

    result = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(hints=("service",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    ).results[0]

    assert "implementation" in result.capabilities
    assert cast(float, result.query_alignment_score) < 0.45


def test_solr_semantic_reuse_satisfies_implementation_and_tests_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    implementation = _document(
        document_id="customer-report-service",
        path="src/services/CustomerReportService.ts",
        content=(
            "export const listCustomerReports = async ({ customerId, historyFilter }) => { "
            "return loadCustomerReportHistory(customerId, historyFilter); };"
        ),
        checksum="implementation-checksum",
        symbols=(),
    )
    tests = _document(
        document_id="customer-report-tests",
        path="tests/CustomerReportService.test.ts",
        content=(
            "describe('customer report history filters', () => { "
            "it('lists customer reports', async () => listCustomerReports()); });"
        ),
        knowledge_type="tests",
        checksum="tests-checksum",
        symbols=(),
    )
    noise = _document(
        document_id="order-service",
        path="src/services/OrderService.ts",
        content=(
            "export class OrderService { listOrders(customer) { "
            "/* customer report history filters are logged incidentally */ "
            "return customer.orders; } }"
        ),
        checksum="noise-checksum",
        symbols=("OrderService",),
    )
    documents = (implementation, tests, noise)
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum(documents),
        document_count=len(documents),
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for document in documents:
        transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    transport.search_scores = {
        noise.id: 10.0,
        implementation.id: 5.0,
        tests.id: 4.0,
    }
    monkeypatch.setitem(
        knowledge_search_module._SEARCH_BACKENDS,
        "solr",
        SolrBackend(transport_factory=lambda _: transport),
    )
    definition = ContextProviderDefinition(
        id="solr-test",
        adapter="knowledge-search",
        capabilities=("discovery", "targeted", "lexical", "code", "tests", "implementation"),
        settings={
            "backend": "solr",
            "backend_settings": {
                "url": "http://solr.test/solr",
                "collection": "knowledge",
            },
        },
    )
    demand = Demand(
        id="customer-report-demand",
        goal=(
            "Implement create_customer_report by reusing existing services for customer "
            "report history and filters"
        ),
        repository="example/repo",
    )
    state = CanonicalContextState(
        run_id="run",
        demand_id=demand.id,
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    profile = ContextProfileDefinition(
        id="developer",
        providers=(definition.id,),
        knowledge_types=("code", "tests"),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                capabilities=("implementation",),
                required=True,
                minimum_relevant=1,
                min_alignment_score=0.45,
                target=1,
            ),
            EvidenceRequirement(
                "tests",
                "tests",
                required=True,
                minimum_relevant=1,
                min_alignment_score=0.45,
                target=1,
            ),
        ),
    )
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=4_000,
        sandbox="read-only",
        timeout_seconds=10,
    )
    config = load_config(tmp_path, include_global=False)

    report = ContextResolver(
        providers={definition.id: definition},
        policy=replace(config.context_resolution, providers=(definition.id,)),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="rev-a",
    )

    candidates = {item.id: item for item in report.candidates}
    assert "implementation" in candidates[implementation.id].capabilities
    assert candidates[tests.id].knowledge_type == "tests"
    assert candidates[tests.id].capabilities == ("tests",)
    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    assert [item.candidate_id for item in coverage["implementation"].satisfied_by] == [
        implementation.id
    ]
    assert [item.candidate_id for item in coverage["tests"].satisfied_by] == [tests.id]
    satisfied_ids = {
        item.candidate_id
        for requirement in coverage.values()
        for item in requirement.satisfied_by
    }
    assert noise.id not in satisfied_ids


def test_solr_provider_resolver_and_satisfaction_require_structural_implementation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    noise = _document(
        document_id="high-bm25-noise",
        path="src/archive.ts",
        content="export workflow audit history order report",
        checksum="noise-checksum",
        symbols=(),
    )
    filename_noise = _document(
        document_id="filename-exact-noise",
        path="src/build_order_report.ts",
        content="export const legacy = true",
        checksum="filename-noise-checksum",
        symbols=(),
    )
    path_noise = _document(
        document_id="path-exact-noise",
        path="src/build_order_report/legacy.ts",
        content="export const legacy = true",
        checksum="path-noise-checksum",
        symbols=(),
    )
    correct = _document(
        document_id="exact-implementation",
        path="src/report.ts",
        content="export function build_order_report() { return []; }",
        checksum="implementation-checksum",
        symbols=(),
    )
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum((noise, filename_noise, path_noise, correct)),
        document_count=4,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for document in (noise, filename_noise, path_noise, correct):
        transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    transport.search_scores = {
        noise.id: 20.0,
        filename_noise.id: 18.0,
        path_noise.id: 16.0,
        correct.id: 2.0,
    }
    monkeypatch.setitem(
        knowledge_search_module._SEARCH_BACKENDS,
        "solr",
        SolrBackend(transport_factory=lambda _: transport),
    )
    definition = ContextProviderDefinition(
        id="solr-test",
        adapter="knowledge-search",
        capabilities=("discovery", "targeted", "lexical", "code", "implementation"),
        settings={
            "backend": "solr",
            "backend_settings": {
                "url": "http://solr.test/solr",
                "collection": "knowledge",
            },
        },
    )
    demand = Demand(
        id="solr-demand",
        goal=(
            "Implement build_order_report for the export workflow with auxiliary "
            "audit and history guidance"
        ),
        repository="example/repo",
    )
    state = CanonicalContextState(
        run_id="run",
        demand_id=demand.id,
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    profile = ContextProfileDefinition(
        id="developer",
        providers=(definition.id,),
        knowledge_types=("code",),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                capabilities=("implementation",),
                required=True,
                minimum_relevant=1,
                min_alignment_score=0.45,
                target=1,
            ),
        ),
    )
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=4_000,
        sandbox="read-only",
        timeout_seconds=10,
    )
    config = load_config(tmp_path, include_global=False)

    report = ContextResolver(
        providers={definition.id: definition},
        policy=replace(config.context_resolution, providers=(definition.id,)),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="rev-a",
    )

    candidates = {item.id: item for item in report.candidates}
    assert candidates[noise.id].score > candidates[correct.id].score
    assert "implementation" not in candidates[noise.id].capabilities
    assert "implementation" not in candidates[filename_noise.id].capabilities
    assert "implementation" not in candidates[path_noise.id].capabilities
    assert "implementation" in candidates[correct.id].capabilities
    assert cast(float, candidates[correct.id].query_alignment_score) >= 0.75
    coverage = report.coverage.requirements[0]
    assert coverage.status == "satisfied"
    assert [item.candidate_id for item in coverage.satisfied_by] == [correct.id]
    assert {
        noise.id,
        filename_noise.id,
        path_noise.id,
    }.isdisjoint(item.candidate_id for item in coverage.satisfied_by)


def test_score_normalization_preserves_solr_order_and_caps_candidate_budget() -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    documents = tuple(
        _document(
            document_id=f"kdoc-{index}",
            path=f"src/Order{index}.ts",
            content="order history service",
            checksum=f"checksum-{index}",
        )
        for index in range(3)
    )
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum(documents),
        document_count=3,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for item in (*documents,):
        projected = mapper.to_solr(item)
        transport.documents[item.id] = projected
    transport.documents[snapshot.id] = snapshot.to_solr()
    transport.search_scores = {"kdoc-0": 9.0, "kdoc-1": 6.0, "kdoc-2": 1.0}

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(semantic_terms=("order",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=2,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    assert [item.id for item in response.results] == ["kdoc-0", "kdoc-1"]
    assert response.results[0].score >= response.results[1].score
    assert response.metadata["candidates_found"] == 3
    assert response.metadata["candidates_returned"] == 2
    assert response.metadata["output_truncated"] is True


def test_technical_role_metadata_cannot_fabricate_implementation() -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    base = _document(
        document_id="role-controller",
        path="src/CheckoutThing.ts",
        content="export const checkout = true",
        checksum="controller-checksum",
        symbols=(),
    )
    controller = replace(base, technical_role="controller")
    service = replace(
        base,
        id="role-service",
        checksum="service-checksum",
        technical_role="service",
    )
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum((controller, service)),
        document_count=2,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for document in (controller, service):
        transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(semantic_terms=("checkout",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=10,
            settings={"url": "http://solr.test/solr", "collection": "knowledge"},
        ),
        (),
    )

    assert {item.capabilities for item in response.results} == {()}
    assert len({item.query_alignment_score for item in response.results}) == 1
    assert cast(dict[str, object], response.metadata["technical_role_distribution"])[
        "returned"
    ] == {"controller": 1, "service": 1}


def test_diagnostic_window_observes_pre_cutoff_order_without_expanding_core_output() -> None:
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    documents = tuple(
        _document(
            document_id=f"diagnostic-{index}",
            path=f"src/Diagnostic{index}.ts",
            content="const history = true",
            checksum=f"diagnostic-checksum-{index}",
            symbols=(),
        )
        for index in range(3)
    )
    snapshot = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum=corpus_checksum(documents),
        document_count=len(documents),
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    )
    for document in documents:
        transport.documents[document.id] = mapper.to_solr(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    transport.search_scores = {
        "diagnostic-0": 9.0,
        "diagnostic-1": 6.0,
        "diagnostic-2": 3.0,
    }

    response = SolrBackend(transport_factory=lambda _: transport).search(
        SearchIntent(semantic_terms=("history",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=2,
            settings={
                "url": "http://solr.test/solr",
                "collection": "knowledge",
                "diagnostic_candidate_window": 200,
            },
        ),
        (),
    )

    assert len(response.results) == 2
    assert transport.get_calls[-1][1]["rows"] == 200
    order = cast(list[dict[str, object]], response.metadata["candidate_order_before_cutoff"])
    assert [item["pre_cutoff_rank"] for item in order] == [1, 2, 3]
    assert [item["returned"] for item in order] == [True, True, False]
    assert [item["raw_score"] for item in order] == [9.0, 6.0, 3.0]
    assert all(item["knowledge_type"] == "code" for item in order)
    assert all(item["technical_role"] == "service" for item in order)
    assert all("matched_channels" in item for item in order)
    assert response.metadata["candidates_observed_before_cutoff"] == 3


def test_snapshot_revision_mismatch_and_empty_index_are_explicit() -> None:
    transport = MemorySolrTransport()
    document = _document()
    snapshot = _snapshot(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    backend = SolrBackend(transport_factory=lambda _: transport)
    base_scope = SearchScope(
        workspace=Path("."),
        revision="rev-b",
        repository="example/repo",
        knowledge_types=("code",),
        max_results=80,
        settings={"url": "http://solr.test/solr", "collection": "knowledge"},
    )

    with pytest.raises(KnowledgeSearchError) as mismatch:
        backend.search(SearchIntent(semantic_terms=("order",)), base_scope, ())
    assert mismatch.value.category == "snapshot_revision_mismatch"

    transport.documents[snapshot.id] = SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-b",
        corpus_checksum=corpus_checksum(()),
        document_count=0,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-14T00:00:00+00:00",
    ).to_solr()
    with pytest.raises(KnowledgeSearchError) as empty:
        backend.search(SearchIntent(semantic_terms=("order",)), base_scope, ())
    assert empty.value.category == "empty_index"


def test_control_record_never_becomes_search_result() -> None:
    transport = MemorySolrTransport()
    document = _document()
    snapshot = _snapshot(document)
    transport.documents[snapshot.id] = snapshot.to_solr()
    original_get = transport.get
    select_calls = 0

    def leak_control(path: str, params: Mapping[str, object] | None = None) -> dict[str, object]:
        nonlocal select_calls
        if path == "select":
            select_calls += 1
            if select_calls == 2:
                return {
                    "response": {
                        "numFound": 1,
                        "docs": [{**snapshot.to_solr(), "score": 1.0}],
                    }
                }
        return original_get(path, params)

    transport.get = leak_control  # type: ignore[method-assign]

    with pytest.raises(KnowledgeSearchError) as leaked:
        SolrBackend(transport_factory=lambda _: transport).search(
            SearchIntent(semantic_terms=("order",)),
            SearchScope(
                workspace=Path("."),
                revision="rev-a",
                repository="example/repo",
                knowledge_types=(),
                max_results=10,
                settings={"url": "http://solr.test/solr", "collection": "knowledge"},
            ),
            (),
        )

    assert leaked.value.category == "schema_mismatch"


def test_full_rebuild_incremental_add_update_remove_and_unchanged(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("def first():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def second():\n    return 2\n", encoding="utf-8")
    transport = MemorySolrTransport()
    store = _store(transport)
    first_indexer = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", branch="main", revision="rev-a")
    )
    first = first_indexer.index(tmp_path)

    rebuilt = store.full_rebuild(first)

    assert rebuilt.mode == "full_rebuild"
    assert rebuilt.added == len(first.documents)
    assert store.load_snapshot("example/repo").revision == "rev-a"
    previous = store.load_documents("example/repo")
    (tmp_path / "a.py").write_text("def first():\n    return 10\n", encoding="utf-8")
    (tmp_path / "b.py").unlink()
    (tmp_path / "c.py").write_text("def third():\n    return 3\n", encoding="utf-8")
    second = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", branch="main", revision="rev-b")
    ).index(tmp_path, previous_documents=previous)

    synced = store.incremental_sync(second)

    assert synced.added == len(second.changes.added) > 0
    assert synced.updated == len(second.changes.updated) > 0
    assert synced.deleted == len(second.changes.removed) > 0
    assert synced.unchanged == len(second.changes.unchanged)
    assert store.load_snapshot("example/repo").revision == "rev-b"
    assert store.load_documents("example/repo") == second.documents
    assert not any(item.get("path") == "b.py" for item in transport.documents.values())


def test_full_rebuild_uses_canonical_full_source_lexical_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "messages.js").write_text(
        "const message = `prefix\n"
        "Hidden.findFake()\n"
        "${User.findById(id)}\n"
        "tail`;\n",
        encoding="utf-8",
    )
    result = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
            max_chunk_lines=2,
            chunk_overlap_lines=0,
        )
    ).index(tmp_path)
    transport = MemorySolrTransport()
    store = _store(transport)

    store.full_rebuild(result)

    projected = sorted(
        (
            item
            for item in transport.documents.values()
            if item.get("record_kind") == "knowledge"
        ),
        key=lambda item: int(cast(int, item["line_start"])),
    )
    assert projected[0]["content_identifiers_exact"] == ["const", "message"]
    assert set(cast(list[str], projected[1]["content_identifiers_exact"])) == {
        "user",
        "findbyid",
        "id",
    }
    canonical = json.loads(str(projected[1]["canonical_payload"]))
    assert canonical["evidence"]["lexical"]["exact_identifiers"] == [
        "User",
        "findById",
        "id",
    ]
    assert "lexical_identifiers" not in canonical["metadata"]
    assert "evidence" not in canonical["metadata"]
    assert not hasattr(result, "lexical_identifier_observations")

    reconstructed = store.load_documents("example/repo")
    rebuilt_identifiers = {
        item.id: SolrProjectionCompiler()
        .compile(item)
        .to_solr()["content_identifiers_exact"]
        for item in reconstructed
    }

    assert rebuilt_identifiers == {
        str(item["id"]): item["content_identifiers_exact"] for item in projected
    }


def _incremental_results(
    workspace: Path,
    store: SolrIndexStore,
) -> tuple[RepositoryIndexResult, RepositoryIndexResult]:
    (workspace / "a.py").write_text("def first():\n    return 1\n", encoding="utf-8")
    (workspace / "b.py").write_text("def second():\n    return 2\n", encoding="utf-8")
    first = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", branch="main", revision="rev-a")
    ).index(workspace)
    store.full_rebuild(first)
    previous = store.load_documents("example/repo")
    (workspace / "a.py").write_text("def first():\n    return 10\n", encoding="utf-8")
    (workspace / "b.py").unlink()
    (workspace / "c.py").write_text("def third():\n    return 3\n", encoding="utf-8")
    (workspace / "d.py").write_text("def fourth():\n    return 4\n", encoding="utf-8")
    second = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", branch="main", revision="rev-b")
    ).index(workspace, previous_documents=previous)
    return first, second


def _armed_failure(stage: str) -> Callable[[object], bool]:
    knowledge_batches = 0

    def predicate(payload: object) -> bool:
        nonlocal knowledge_batches
        if isinstance(payload, list) and payload:
            record_kind = cast(dict[str, object], payload[0]).get("record_kind")
            if record_kind == "knowledge":
                knowledge_batches += 1
                return stage == "first_upsert" or (
                    stage == "middle_upsert" and knowledge_batches == 2
                )
            return stage == "snapshot" and record_kind == "snapshot"
        if isinstance(payload, dict) and "delete" in payload:
            return stage == "delete" and isinstance(payload["delete"], list)
        return stage == "commit" and isinstance(payload, dict) and "commit" in payload

    return predicate


@pytest.mark.parametrize(
    "failure_stage",
    ("first_upsert", "middle_upsert", "delete", "commit", "snapshot"),
)
def test_incremental_failure_restores_previous_corpus_and_snapshot(
    tmp_path: Path,
    failure_stage: str,
) -> None:
    transport = FailOnceSolrTransport()
    store = _store(transport, batch_size=1)
    _, second = _incremental_results(tmp_path, store)
    before = copy.deepcopy(transport.documents)
    transport.arm(_armed_failure(failure_stage))

    with pytest.raises(KnowledgeSearchError) as failed:
        store.incremental_sync(second)

    assert failed.value.category == "index_update_failure"
    assert failed.value.metadata["rollback"] == "succeeded"
    assert transport.documents == before
    assert store.load_snapshot("example/repo").revision == "rev-a"
    assert (
        corpus_checksum(store.load_documents("example/repo"))
        == store.load_snapshot("example/repo").corpus_checksum
    )


def test_count_or_checksum_validation_failure_restores_previous_projection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    transport = FailOnceSolrTransport()
    store = _store(transport, batch_size=1)
    _, second = _incremental_results(tmp_path, store)
    before = copy.deepcopy(transport.documents)
    original_validate = store._validate_projected_state
    validation_calls = 0

    def fail_validation_once(
        expected_documents: tuple[KnowledgeDocument, ...],
        expected_snapshot: SolrIndexSnapshot,
    ) -> None:
        nonlocal validation_calls
        validation_calls += 1
        if validation_calls == 1:
            raise KnowledgeSearchError(
                "injected count validation failure",
                category="index_update_failure",
            )
        original_validate(expected_documents, expected_snapshot)

    monkeypatch.setattr(store, "_validate_projected_state", fail_validation_once)

    with pytest.raises(KnowledgeSearchError) as failed:
        store.incremental_sync(second)

    assert failed.value.metadata["rollback"] == "succeeded"
    assert validation_calls == 2
    assert transport.documents == before


def test_failed_full_rebuild_restores_previous_projection(tmp_path: Path) -> None:
    transport = FailOnceSolrTransport()
    store = _store(transport, batch_size=1)
    _, second = _incremental_results(tmp_path, store)
    before = copy.deepcopy(transport.documents)
    transport.arm(_armed_failure("snapshot"))

    with pytest.raises(KnowledgeSearchError) as failed:
        store.full_rebuild(second)

    assert failed.value.metadata["operation"] == "full_rebuild"
    assert failed.value.metadata["rollback"] == "succeeded"
    assert transport.documents == before


def test_failed_rebuild_restores_raw_incompatible_projection(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_text("def current():\n    return True\n", encoding="utf-8")
    transport = FailOnceSolrTransport()
    store = _store(transport, batch_size=1)
    legacy_document = SolrDocumentMapper().to_solr(_document())
    legacy_document["projection_version"] = "legacy"
    legacy_snapshot = _snapshot(_document()).to_solr()
    legacy_snapshot["projection_version"] = "legacy"
    transport.documents[str(legacy_document["id"])] = legacy_document
    transport.documents[str(legacy_snapshot["id"])] = legacy_snapshot
    before = copy.deepcopy(transport.documents)
    current = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-b")
    ).index(tmp_path)
    transport.arm(_armed_failure("snapshot"))

    with pytest.raises(KnowledgeSearchError) as failed:
        store.full_rebuild(current)

    assert failed.value.metadata["rollback"] == "succeeded"
    assert transport.documents == before


def test_revision_only_incremental_does_not_rewrite_unchanged_documents(tmp_path: Path) -> None:
    (tmp_path / "stable.py").write_text("def stable():\n    return True\n", encoding="utf-8")
    transport = MemorySolrTransport()
    store = _store(transport)
    first = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-a")
    ).index(tmp_path)
    store.full_rebuild(first)
    previous = store.load_documents("example/repo")
    transport.post_calls.clear()
    second = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-b")
    ).index(tmp_path, previous_documents=previous)

    synced = store.incremental_sync(second)

    knowledge_batches = [
        payload
        for _, payload, _ in transport.post_calls
        if isinstance(payload, list)
        and payload
        and cast(dict[str, object], payload[0]).get("record_kind") == "knowledge"
    ]
    assert synced.updated == 0
    assert synced.unchanged == len(second.documents)
    assert knowledge_batches == []
    assert store.load_snapshot("example/repo").revision == "rev-b"


def test_partial_scan_leaves_active_documents_and_snapshot_unchanged(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    transport = MemorySolrTransport()
    store = _store(transport)
    complete = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-a", max_files=10)
    ).index(tmp_path)
    store.full_rebuild(complete)
    before = copy.deepcopy(transport.documents)
    before_calls = len(transport.post_calls)
    partial = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-b", max_files=1)
    ).index(tmp_path, previous_documents=store.load_documents("example/repo"))

    with pytest.raises(KnowledgeSearchError) as unsafe:
        store.incremental_sync(partial)

    assert unsafe.value.category == "unsafe_snapshot"
    assert transport.documents == before
    assert len(transport.post_calls) == before_calls
    assert store.load_snapshot("example/repo").revision == "rev-a"


def test_knowledge_index_rebuilds_when_snapshot_is_missing_then_syncs(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-a")
    )
    lifecycle = SolrKnowledgeIndex(_store(transport), indexer)

    first = lifecycle.sync(tmp_path)

    assert first.mode == "full_rebuild"
    second = lifecycle.sync(tmp_path)
    assert second.mode == "incremental"
    assert second.unchanged == first.snapshot.document_count


def test_bound_index_contract_snapshot_survives_staged_rebuild_validation(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-a")
    )
    store = bind_indexing_contract_store(_store(transport), indexer)
    result = indexer.index(tmp_path)

    rebuilt = store.full_rebuild(result)

    assert isinstance(rebuilt.snapshot, IndexContractSolrSnapshot)
    assert store.load_snapshot("example/repo") == rebuilt.snapshot
    assert rebuilt.snapshot.indexing_fingerprint is not None


def test_projection_version_mismatch_is_observable_and_forces_rebuild(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    predecessor = f"{SOLR_PROJECTION_VERSION}-synthetic-predecessor"
    legacy_store = SolrIndexStore(
        transport,
        replace(_settings(), projection_version=predecessor),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    SolrKnowledgeIndex(legacy_store, indexer).sync(tmp_path)

    class ObservingCurrentStore(SolrIndexStore):
        prior_ready_during_validation = False

        def _validate_staged_projection(
            self,
            *,
            expected_records: tuple[dict[str, object], ...],
            previous_records: tuple[dict[str, object], ...],
            expected_snapshot: SolrIndexSnapshot,
        ) -> None:
            assert legacy_store.load_snapshot("example/repo").projection_version == predecessor
            self.prior_ready_during_validation = True
            super()._validate_staged_projection(
                expected_records=expected_records,
                previous_records=previous_records,
                expected_snapshot=expected_snapshot,
            )

    current_store = ObservingCurrentStore(
        transport,
        _settings(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )

    with pytest.raises(KnowledgeSearchError) as mismatch:
        current_store.load_snapshot("example/repo")

    assert mismatch.value.category == "schema_mismatch"
    assert mismatch.value.metadata["expected_projection_version"] == SOLR_PROJECTION_VERSION
    assert mismatch.value.metadata["actual_projection_version"] == predecessor
    assert mismatch.value.metadata["rebuild_required"] is True
    inspection = current_store.inspect_projection("example/repo")
    assert inspection["expected_projection_version"] == SOLR_PROJECTION_VERSION
    assert inspection["actual_projection_version"] == predecessor
    assert inspection["rebuild_required"] is True

    rebuilt = SolrKnowledgeIndex(current_store, indexer).sync(tmp_path)

    assert rebuilt.mode == "full_rebuild"
    assert current_store.prior_ready_during_validation is True
    assert rebuilt.snapshot.projection_version == SOLR_PROJECTION_VERSION
    assert current_store.load_snapshot("example/repo") == rebuilt.snapshot
    assert current_store.inspect_projection("example/repo")["rebuild_required"] is False

    resumed = SolrKnowledgeIndex(current_store, indexer).sync(tmp_path)

    assert resumed.mode == "incremental"
    assert resumed.unchanged == rebuilt.snapshot.document_count


def test_intermediate_v3_without_contract_fingerprint_requires_full_rebuild(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    store = _store(transport)
    initial = SolrKnowledgeIndex(store, indexer).sync(tmp_path)
    for record in transport.documents.values():
        record.pop("projection_fingerprint", None)

    with pytest.raises(KnowledgeSearchError) as mismatch:
        store.load_snapshot("example/repo")

    assert mismatch.value.metadata["expected_projection_version"] == SOLR_PROJECTION_VERSION
    assert mismatch.value.metadata["actual_projection_version"] == SOLR_PROJECTION_VERSION
    assert mismatch.value.metadata["actual_projection_fingerprint"] is None
    assert mismatch.value.metadata["rebuild_required"] is True

    rebuilt = SolrKnowledgeIndex(store, indexer).sync(tmp_path)

    assert initial.mode == "full_rebuild"
    assert rebuilt.mode == "full_rebuild"
    assert store.load_snapshot("example/repo") == rebuilt.snapshot
    assert all(
        item.get("projection_fingerprint") == rebuilt.snapshot.projection_fingerprint
        for item in transport.documents.values()
    )


def test_direct_incremental_sync_cannot_bypass_projection_rebuild_gate(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/repo", revision="rev-a")
    )
    predecessor = f"{SOLR_PROJECTION_VERSION}-synthetic-predecessor"
    predecessor_store = SolrIndexStore(
        transport,
        replace(_settings(), projection_version=predecessor),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    ready_v2 = SolrKnowledgeIndex(predecessor_store, indexer).sync(tmp_path).snapshot
    before = copy.deepcopy(transport.documents)
    post_count = len(transport.post_calls)
    current = indexer.index(tmp_path)

    with pytest.raises(KnowledgeSearchError) as mismatch:
        _store(transport).incremental_sync(current)

    assert mismatch.value.category == "schema_mismatch"
    assert mismatch.value.metadata["rebuild_required"] is True
    assert len(transport.post_calls) == post_count
    assert transport.documents == before
    assert predecessor_store.load_snapshot("example/repo") == ready_v2


def test_failed_v3_staging_preserves_ready_v2_until_activation(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    predecessor = f"{SOLR_PROJECTION_VERSION}-synthetic-predecessor"
    predecessor_store = SolrIndexStore(
        transport,
        replace(_settings(), projection_version=predecessor),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    ready_v2 = SolrKnowledgeIndex(predecessor_store, indexer).sync(tmp_path).snapshot
    before = copy.deepcopy(transport.documents)

    class RejectingV3Store(SolrIndexStore):
        observed_prior_ready = False

        def _validate_staged_projection(self, **kwargs: object) -> None:
            assert predecessor_store.load_snapshot("example/repo") == ready_v2
            assert predecessor_store.load_documents("example/repo")
            self.observed_prior_ready = True
            raise KnowledgeSearchError(
                "injected staged validation failure",
                category="index_update_failure",
            )

    current_store = RejectingV3Store(
        transport,
        _settings(),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )

    with pytest.raises(KnowledgeSearchError) as failed:
        SolrKnowledgeIndex(current_store, indexer).sync(tmp_path)

    assert current_store.observed_prior_ready is True
    assert failed.value.metadata["activation"] == "not_attempted"
    assert failed.value.metadata["prior_ready_snapshot_preserved"] is True
    assert transport.documents == before
    assert predecessor_store.load_snapshot("example/repo") == ready_v2
    assert predecessor_store.load_documents("example/repo")
    with pytest.raises(KnowledgeSearchError):
        current_store.load_snapshot("example/repo")


def test_mixed_projection_is_rejected_before_ready_snapshot_activation(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    predecessor = f"{SOLR_PROJECTION_VERSION}-synthetic-predecessor"
    predecessor_store = SolrIndexStore(
        transport,
        replace(_settings(), projection_version=predecessor),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    ready_v2 = SolrKnowledgeIndex(predecessor_store, indexer).sync(tmp_path).snapshot
    before = copy.deepcopy(transport.documents)

    original_get = transport.get

    def corrupt_staged_get(
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        payload = original_get(path, params)
        if path == "get":
            response = cast(dict[str, object], payload["response"])
            docs = cast(list[dict[str, object]], response["docs"])
            knowledge = next(
                (item for item in docs if item.get("record_kind") == "knowledge"),
                None,
            )
            if knowledge is not None:
                knowledge["projection_fingerprint"] = "sha256:incompatible"
        return payload

    transport.get = corrupt_staged_get  # type: ignore[method-assign]
    current_store = _store(transport)

    with pytest.raises(KnowledgeSearchError) as failed:
        SolrKnowledgeIndex(current_store, indexer).sync(tmp_path)

    assert failed.value.metadata["activation"] == "not_attempted"
    assert transport.documents == before
    assert predecessor_store.load_snapshot("example/repo") == ready_v2


def test_abandoned_uncommitted_rebuild_is_discarded_before_next_full_rebuild(
    tmp_path: Path,
) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    predecessor = f"{SOLR_PROJECTION_VERSION}-synthetic-predecessor"
    predecessor_store = SolrIndexStore(
        transport,
        replace(_settings(), projection_version=predecessor),
        clock=lambda: "2026-08-14T00:00:00+00:00",
        timer=lambda: 1.0,
    )
    ready_v2 = SolrKnowledgeIndex(predecessor_store, indexer).sync(tmp_path).snapshot
    abandoned = (
        SolrProjectionCompiler()
        .compile(_document(document_id="abandoned-v3", repository="example/repo"))
        .to_solr()
    )
    transport.post("update", [abandoned], {"commit": "false", "wt": "json"})

    assert predecessor_store.load_snapshot("example/repo") == ready_v2
    assert "abandoned-v3" not in transport.documents

    current_store = _store(transport)
    rebuilt = SolrKnowledgeIndex(current_store, indexer).sync(tmp_path)

    assert rebuilt.mode == "full_rebuild"
    assert current_store.load_snapshot("example/repo") == rebuilt.snapshot
    assert "abandoned-v3" not in transport.documents
    assert len(current_store.load_documents("example/repo")) == rebuilt.snapshot.document_count


def test_sync_resolves_repository_before_loading_previous_snapshot(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_text("value = 1\n", encoding="utf-8")
    transport = MemorySolrTransport()
    mapper = SolrDocumentMapper()
    foreign_document = _document(repository="example/repo-a")
    foreign_snapshot = _snapshot(foreign_document)
    transport.documents[foreign_document.id] = mapper.to_solr(foreign_document)
    transport.documents[foreign_snapshot.id] = foreign_snapshot.to_solr()
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository=None, revision="rev-b"))

    result = SolrKnowledgeIndex(_store(transport), indexer).sync(tmp_path)

    expected_repository = tmp_path.name
    assert result.mode == "full_rebuild"
    assert result.snapshot.repository == expected_repository
    assert _store(transport).load_snapshot("example/repo-a") == foreign_snapshot
    assert _store(transport).load_snapshot(expected_repository).revision == "rev-b"
    snapshot_queries = [
        params
        for path, params in transport.get_calls
        if path == "select" and "record_kind:snapshot" in cast(list[str], params.get("fq", []))
    ]
    assert snapshot_queries
    assert all(
        "{!term f=repository}" in " ".join(cast(list[str], params["fq"]))
        for params in snapshot_queries
    )


def test_transport_failures_are_not_hidden_by_local_fallback() -> None:
    transport = MemorySolrTransport()
    transport.failure = KnowledgeSearchError("timed out", category="timeout")
    backend = SolrBackend(transport_factory=lambda _: transport)

    with pytest.raises(KnowledgeSearchError) as failed:
        backend.search(
            SearchIntent(semantic_terms=("order",)),
            SearchScope(
                workspace=Path("."),
                revision="rev-a",
                repository="example/repo",
                knowledge_types=("code",),
                max_results=80,
                settings={"url": "http://solr.test/solr", "collection": "knowledge"},
            ),
            (),
        )

    assert failed.value.category == "timeout"


def test_schema_validation_checks_projection_fields() -> None:
    transport = MemorySolrTransport()

    _store(transport).validate_schema()

    original_get = transport.get

    def missing_field(path: str, params: Mapping[str, object] | None = None) -> dict[str, object]:
        if path == "schema":
            fields = [item for item in _schema_fields() if item["name"] != "snapshot_status"]
            return {"schema": {"uniqueKey": "id", "fields": fields}}
        return original_get(path, params)

    transport.get = missing_field  # type: ignore[method-assign]
    with pytest.raises(KnowledgeSearchError) as invalid:
        _store(transport).validate_schema()
    assert invalid.value.category == "schema_mismatch"
    assert invalid.value.metadata["missing_fields"] == ["snapshot_status"]

    def incompatible_type(
        path: str, params: Mapping[str, object] | None = None
    ) -> dict[str, object]:
        if path == "schema":
            fields = _schema_fields()
            identifiers = next(item for item in fields if item["name"] == "identifiers_exact")
            identifiers["type"] = "text_general"
            content_identifiers = next(
                item for item in fields if item["name"] == "content_identifiers_exact"
            )
            content_identifiers["type"] = "text_general"
            payload = next(item for item in fields if item["name"] == "canonical_payload")
            payload["indexed"] = True
            return {"schema": {"uniqueKey": "id", "fields": fields}}
        return original_get(path, params)

    transport.get = incompatible_type  # type: ignore[method-assign]
    with pytest.raises(KnowledgeSearchError) as wrong_types:
        _store(transport).validate_schema()
    assert wrong_types.value.category == "schema_mismatch"
    incompatible = cast(list[dict[str, object]], wrong_types.value.metadata["incompatible_fields"])
    assert {item["field"] for item in incompatible} == {
        "canonical_payload",
        "content_identifiers_exact",
        "identifiers_exact",
    }


    def incompatible_vector_type(
        path: str, params: Mapping[str, object] | None = None
    ) -> dict[str, object]:
        if path == "schema":
            field_types = _schema_field_types()
            field_types[0]["vectorDimension"] = 384
            return {
                "schema": {
                    "uniqueKey": "id",
                    "fields": _schema_fields(),
                    "fieldTypes": field_types,
                }
            }
        return original_get(path, params)

    transport.get = incompatible_vector_type  # type: ignore[method-assign]
    vector_store = SolrIndexStore(
        transport,
        _settings(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with pytest.raises(KnowledgeSearchError) as wrong_vector:
        vector_store.validate_schema(require_vectors=True)
    assert wrong_vector.value.category == "schema_mismatch"
    vector_type = cast(dict[str, object], wrong_vector.value.metadata["vector_field_type"])
    properties = cast(dict[str, dict[str, object]], vector_type["properties"])
    assert properties["vectorDimension"] == {
        "expected": 768,
        "actual": 384,
    }



def test_solr_embedding_provider_honors_operational_timeout_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_EMBEDDING_TIMEOUT_SECONDS", "120")
    retrieval = RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "ollama",
                    "model": "embeddinggemma",
                },
            }
        }
    )

    provider = solr_embedding_provider(retrieval)

    assert provider.timeout_seconds == 120.0


def test_solr_embedding_provider_rejects_invalid_operational_timeout_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_EMBEDDING_TIMEOUT_SECONDS", "not-a-number")
    retrieval = RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "ollama",
                    "model": "embeddinggemma",
                },
            }
        }
    )

    with pytest.raises(KnowledgeSearchError, match="must be numeric"):
        solr_embedding_provider(retrieval)
