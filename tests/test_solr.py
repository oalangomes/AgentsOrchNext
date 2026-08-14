from __future__ import annotations

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest

from agentsorch.knowledge_search import (
    KnowledgeSearchError,
    SearchIntent,
    SearchRequirement,
    SearchScope,
)
from agentsorch.query_planning import QuerySignal
from agentsorch.repository_indexing import (
    KnowledgeDocument,
    KnowledgeProvenance,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.solr import (
    SOLR_PROJECTION_VERSION,
    SolrBackend,
    SolrDocumentMapper,
    SolrIndexSnapshot,
    SolrIndexStore,
    SolrKnowledgeIndex,
    SolrSettings,
    corpus_checksum,
    extract_identifiers,
)


class MemorySolrTransport:
    def __init__(self) -> None:
        self.documents: dict[str, dict[str, object]] = {}
        self.get_calls: list[tuple[str, dict[str, object]]] = []
        self.post_calls: list[tuple[str, object, dict[str, object]]] = []
        self.search_scores: dict[str, float] = {}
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
                    "fields": [
                        {"name": name}
                        for name in (
                            "id",
                            "record_kind",
                            "repository",
                            "content",
                            "identifiers_exact",
                            "canonical_payload",
                            "projection_version",
                        )
                    ],
                }
            }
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
            elif raw_filter.startswith("knowledge_type:("):
                allowed = {part.strip().strip('"') for part in raw_filter[16:-1].split(" OR ")}
                docs = [item for item in docs if item.get("knowledge_type") in allowed]
        is_search = normalized.get("q") != "*:*"
        if is_search:
            for item in docs:
                item["score"] = self.search_scores.get(str(item["id"]), 1.0)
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
        assert path == "update"
        if isinstance(payload, list):
            for raw_item in payload:
                item = cast(dict[str, object], raw_item)
                self.documents[str(item["id"])] = copy.deepcopy(item)
        elif isinstance(payload, dict) and "delete" in payload:
            delete = payload["delete"]
            if isinstance(delete, list):
                for item in delete:
                    self.documents.pop(str(item["id"]), None)
            elif isinstance(delete, dict):
                query = str(delete["query"])
                if query == "*:*":
                    self.documents.clear()
                elif query.startswith('repository:"'):
                    repository = query.removeprefix('repository:"').removesuffix('"')
                    self.documents = {
                        key: item
                        for key, item in self.documents.items()
                        if item.get("repository") != repository
                    }
                else:
                    raise AssertionError(f"unexpected delete query: {query}")
        elif isinstance(payload, dict) and "commit" in payload:
            pass
        else:
            raise AssertionError(f"unexpected update payload: {payload!r}")
        return {"responseHeader": {"status": 0}}


def _document(
    *,
    document_id: str = "kdoc-1",
    path: str = "src/OrderHistoryService.ts",
    content: str = "export function get_order_history2() { return OrderHistoryService; }",
    knowledge_type: str = "code",
    revision: str = "rev-a",
    checksum: str = "chunk-checksum",
) -> KnowledgeDocument:
    source_ref = f"repo://example/repo/{path}"
    return KnowledgeDocument(
        id=document_id,
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=f"{source_ref}#lines:region:0:segment:0",
        repository="example/repo",
        branch="main",
        revision=revision,
        path=path,
        filename=Path(path).name,
        language="typescript",
        knowledge_type=knowledge_type,
        technical_role="business_service",
        symbols=("OrderHistoryService",),
        symbol_types=("class",),
        content=content,
        line_start=1,
        line_end=1,
        checksum=checksum,
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=f"{source_ref}#lines:region:0:segment:0",
            repository="example/repo",
            revision=revision,
            path=path,
            line_start=1,
            line_end=1,
            source_checksum="source-checksum",
        ),
        metadata={"chunk_discriminator": "lines:region:0:segment:0"},
        indexed_at="2026-08-14T00:00:00+00:00",
    )


def _settings() -> SolrSettings:
    return SolrSettings(url="http://solr.test/solr", collection="knowledge")


def _store(transport: MemorySolrTransport) -> SolrIndexStore:
    return SolrIndexStore(
        transport,
        _settings(),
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


def test_document_mapping_is_lossless_and_preserves_generic_exact_identifiers() -> None:
    document = _document(
        content="snake_case camelCase PascalCase value2 _private $token",
    )

    projection = SolrDocumentMapper().to_solr(document)
    reconstructed = SolrDocumentMapper().from_solr(projection)

    identifiers = set(extract_identifiers(document))
    assert {"snake_case", "camelcase", "pascalcase", "value2", "_private", "$token"} <= identifiers
    assert projection["record_kind"] == "knowledge"
    assert projection["knowledge_type"] == "code"
    assert projection["identifiers_exact"] == list(extract_identifiers(document))
    assert reconstructed == document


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
            "field_boosts": {"identifiers_exact": 20, "content": 0.75},
        }
    )

    assert settings.url == "https://search.example/solr"
    assert settings.field_boosts["identifiers_exact"] == 20
    assert settings.field_boosts["content"] == 0.75
    with pytest.raises(KnowledgeSearchError, match="unsupported Solr boost"):
        SolrSettings.from_mapping({"field_boosts": {"benchmark_file": 99}})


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
    assert "identifiers_exact" in str(search_params["qf"])
    assert any("get_order_history2" in item for item in cast(list[str], search_params["bq"]))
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
    indexer = RepositoryIndexer(RepositoryIndexConfig(repository="example/repo", revision="rev-a"))
    lifecycle = SolrKnowledgeIndex(_store(transport), indexer)

    first = lifecycle.sync(tmp_path)

    assert first.mode == "full_rebuild"
    second = lifecycle.sync(tmp_path)
    assert second.mode == "incremental"
    assert second.unchanged == first.snapshot.document_count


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

    def incompatible(path: str, params: Mapping[str, object] | None = None) -> dict[str, object]:
        if path == "schema":
            return {"schema": {"uniqueKey": "legacy_id", "fields": []}}
        return original_get(path, params)

    transport.get = incompatible  # type: ignore[method-assign]
    with pytest.raises(KnowledgeSearchError) as invalid:
        _store(transport).validate_schema()
    assert invalid.value.category == "schema_mismatch"
