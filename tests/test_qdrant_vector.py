from __future__ import annotations

import ast
from pathlib import Path
from typing import cast

import pytest

import agentsorch.knowledge.backends.qdrant_vector as qdrant_backend
from agentsorch.knowledge.backends.qdrant_vector import (
    QdrantVectorBackend,
    QdrantVectorSettings,
    QdrantVectorSnapshot,
)
from agentsorch.knowledge.embedding import (
    VECTOR_EMBEDDING_SERIALIZATION_VERSION,
    ProjectionEmbeddingMode,
    ProjectionV3EmbeddingSerializer,
    vector_embedding_serializer_fingerprint,
)
from agentsorch.knowledge.projection import (
    ProjectedKnowledgeRecord,
    projection_contract_fingerprint,
)
from agentsorch.knowledge.retrieval import RetrievalConfig
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    SearchIntent,
    SearchScope,
    get_knowledge_search_backend,
)


class FakeEmbeddingProvider:
    provider_id = "fake-embedding"
    model_id = "fixture-model"

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return tuple((0.25, 0.5, 0.75) for _ in texts)


class FakeQdrantTransport:
    def __init__(self, snapshot: QdrantVectorSnapshot) -> None:
        self.snapshot = snapshot
        self.calls: list[tuple[str, str, object | None]] = []

    def request(
        self,
        method: str,
        path: str,
        payload: object | None = None,
    ) -> dict[str, object]:
        self.calls.append((method, path, payload))
        if path.endswith("/points") and isinstance(payload, dict) and "ids" in payload:
            return {
                "result": [
                    {
                        "id": self.snapshot.point_id,
                        "payload": self.snapshot.to_mapping(),
                    }
                ]
            }
        if path.endswith("/points/count"):
            return {"result": {"count": 4}}
        if path.endswith("/points/query"):
            return {
                "result": {
                    "points": [
                        {
                            "id": "point-1",
                            "score": 0.82,
                            "payload": _knowledge_payload(),
                        }
                    ]
                }
            }
        raise AssertionError(f"unexpected request: {method} {path} {payload!r}")


def _snapshot(
    *,
    embedding_provider: str = "fake-embedding",
    embedding_model: str = "fixture-model",
    serializer_mode: ProjectionEmbeddingMode = ProjectionEmbeddingMode.PROJECTION_V3,
) -> QdrantVectorSnapshot:
    return QdrantVectorSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum="corpus",
        document_count=4,
        projection_version="3",
        projection_fingerprint=projection_contract_fingerprint("3"),
        embedding_provider=embedding_provider,
        embedding_model=embedding_model,
        vector_dimensions=3,
        serializer_mode=serializer_mode,
        serializer_version=VECTOR_EMBEDDING_SERIALIZATION_VERSION,
        serializer_fingerprint=vector_embedding_serializer_fingerprint(
            serializer_mode
        ),
        indexed_at="2026-09-01T00:00:00+00:00",
    )


def _knowledge_payload() -> dict[str, object]:
    return {
        "id": "knowledge-1",
        "record_kind": "knowledge",
        "source_type": "repository_file",
        "source_ref": "repo://example/repo/src/MedicationUsageHistoryService.js",
        "chunk_ref": (
            "repo://example/repo/src/MedicationUsageHistoryService.js"
            "#lines:region:0:segment:0"
        ),
        "repository": "example/repo",
        "branch": "main",
        "document_revision": "rev-a",
        "path": "src/MedicationUsageHistoryService.js",
        "filename": "MedicationUsageHistoryService.js",
        "language": "javascript",
        "knowledge_type": "code",
        "technical_role": "service",
        "symbols": ["MedicationUsageHistoryService", "getUsageHistory"],
        "symbol_types": ["class", "method"],
        "content": (
            "class MedicationUsageHistoryService { "
            "getUsageHistory() { return medicationUsageController(); } }"
        ),
        "line_start": 1,
        "line_end": 3,
        "checksum": "chunk-checksum",
        "source_checksum": "source-checksum",
        "identifiers_exact": [
            "medicationusagehistoryservice",
            "getusagehistory",
            "medicationusagecontroller",
        ],
        "content_identifiers_exact": [
            "medicationusagehistoryservice",
            "getusagehistory",
            "medicationusagecontroller",
        ],
        "filename_exact": "medicationusagehistoryservice.js",
        "path_text": "src/MedicationUsageHistoryService.js",
        "path_segments": ["src", "medicationusagehistoryservice.js"],
        "route_methods": [],
        "route_paths": [],
        "route_mechanisms": [],
        "import_targets": [],
        "dependency_targets": [],
        "relation_types": ["calls"],
        "relation_targets": ["medicationusagecontroller"],
        "relation_tokens": ["calls:medicationusagecontroller"],
        "documentation_text": [],
        "structural_tokens": [
            "source_type:repository_file",
            "knowledge_type:code",
            "technical_role:service",
        ],
        "projection_version": "3",
        "projection_fingerprint": projection_contract_fingerprint("3"),
    }


def test_qdrant_vector_backend_is_registered() -> None:
    assert get_knowledge_search_backend("qdrant-vector").backend_id == "qdrant-vector"


def test_qdrant_vector_backend_depends_only_on_neutral_projection_contracts() -> None:
    tree = ast.parse(Path(qdrant_backend.__file__).read_text())
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert "agentsorch.knowledge.projection" in imported_modules
    assert "agentsorch.knowledge.embedding" in imported_modules
    assert "agentsorch.knowledge.backends.solr" not in imported_modules
    assert "agentsorch.knowledge.backends.solr_projection" not in imported_modules


def test_embedding_serializer_is_projection_v3_derived_and_deterministic() -> None:
    serializer = ProjectionV3EmbeddingSerializer("3")
    record = ProjectedKnowledgeRecord.from_mapping(_knowledge_payload())

    first = serializer.serialize_record(record)
    second = serializer.serialize_record(record)

    assert first == second
    assert "technical_role:\nservice" in first
    assert "symbols:\nMedicationUsageHistoryService\ngetUsageHistory" in first
    assert "relation_targets:\nmedicationusagecontroller" in first
    assert "content:" in first


@pytest.mark.parametrize(
    ("mode", "expected_fields"),
    [
        (ProjectionEmbeddingMode.RAW, ("content",)),
        (
            ProjectionEmbeddingMode.PATH_CONTENT,
            ("path", "filename", "content"),
        ),
        (
            ProjectionEmbeddingMode.STRUCTURAL,
            (
                "path",
                "filename",
                "technical_role",
                "symbols",
                "symbol_types",
                "identifiers",
                "content",
            ),
        ),
        (
            ProjectionEmbeddingMode.PROJECTION_V3,
            (
                "source_type",
                "knowledge_type",
                "language",
                "technical_role",
                "path",
                "filename",
                "symbols",
                "symbol_types",
                "identifiers_exact",
                "content_identifiers_exact",
                "path_segments",
                "route_methods",
                "route_paths",
                "route_mechanisms",
                "import_targets",
                "dependency_targets",
                "relation_types",
                "relation_targets",
                "relation_tokens",
                "documentation_text",
                "structural_tokens",
                "content",
            ),
        ),
    ],
)
def test_embedding_serializer_modes_select_exact_ordered_document_fields(
    mode: ProjectionEmbeddingMode,
    expected_fields: tuple[str, ...],
) -> None:
    serializer = ProjectionV3EmbeddingSerializer("3", mode)
    record = ProjectedKnowledgeRecord.from_mapping(_knowledge_payload())

    first = serializer.serialize_record(record)
    second = serializer.serialize_record(record)

    assert serializer.document_fields == expected_fields
    assert first == second


def test_raw_embedding_serializer_emits_content_without_field_framing() -> None:
    serializer = ProjectionV3EmbeddingSerializer("3", ProjectionEmbeddingMode.RAW)
    record = ProjectedKnowledgeRecord.from_mapping(_knowledge_payload())

    assert serializer.serialize_record(record) == _knowledge_payload()["content"]


def test_embedding_serializer_fingerprint_is_unique_per_mode() -> None:
    fingerprints = {
        mode: vector_embedding_serializer_fingerprint(mode)
        for mode in ProjectionEmbeddingMode
    }

    assert len(set(fingerprints.values())) == len(ProjectionEmbeddingMode)


def test_projection_v3_mode_preserves_existing_document_serialization() -> None:
    serializer = ProjectionV3EmbeddingSerializer(
        "3", ProjectionEmbeddingMode.PROJECTION_V3
    )
    record = ProjectedKnowledgeRecord.from_mapping(_knowledge_payload())

    assert serializer.serialize_record(record) == (
        "source_type:\nrepository_file\n"
        "knowledge_type:\ncode\n"
        "language:\njavascript\n"
        "technical_role:\nservice\n"
        "path:\nsrc/MedicationUsageHistoryService.js\n"
        "filename:\nMedicationUsageHistoryService.js\n"
        "symbols:\nMedicationUsageHistoryService\ngetUsageHistory\n"
        "symbol_types:\nclass\nmethod\n"
        "identifiers_exact:\nmedicationusagehistoryservice\n"
        "getusagehistory\nmedicationusagecontroller\n"
        "content_identifiers_exact:\nmedicationusagehistoryservice\n"
        "getusagehistory\nmedicationusagecontroller\n"
        "path_segments:\nsrc\nmedicationusagehistoryservice.js\n"
        "relation_types:\ncalls\n"
        "relation_targets:\nmedicationusagecontroller\n"
        "relation_tokens:\ncalls:medicationusagecontroller\n"
        "structural_tokens:\nsource_type:repository_file\n"
        "knowledge_type:code\ntechnical_role:service\n"
        "content:\nclass MedicationUsageHistoryService { "
        "getUsageHistory() { return medicationUsageController(); } }"
    )


def test_query_serialization_preserves_signal_classes_without_weights() -> None:
    serializer = ProjectionV3EmbeddingSerializer("3")
    query = serializer.serialize_query(
        SearchIntent(
            exact_terms=("MedicationUsageHistoryService",),
            semantic_terms=("medication usage history",),
            hints=("service",),
        )
    )

    assert query == (
        "exact:\nMedicationUsageHistoryService\n"
        "semantic:\nmedication usage history\n"
        "hint:\nservice"
    )


def test_query_serialization_is_identical_across_document_modes() -> None:
    intent = SearchIntent(
        exact_terms=("MedicationUsageHistoryService",),
        semantic_terms=("medication usage history",),
        hints=("service",),
    )

    serialized = {
        ProjectionV3EmbeddingSerializer("3", mode).serialize_query(intent)
        for mode in ProjectionEmbeddingMode
    }

    expected = (
        "exact:\nMedicationUsageHistoryService\n"
        "semantic:\nmedication usage history\n"
        "hint:\nservice"
    )
    assert serialized == {expected}


def test_vector_backend_returns_dense_score_without_fabricating_query_evidence() -> None:
    snapshot = _snapshot()
    transport = FakeQdrantTransport(snapshot)
    backend = QdrantVectorBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
        timer=lambda: 1.0,
    )

    response = backend.search(
        SearchIntent(
            exact_terms=("MedicationUsageHistoryService",),
            semantic_terms=("medication usage history",),
        ),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=80,
            settings={
                "url": "http://qdrant.test:6333",
                "collection": "agentsorch-vector",
                "embedding_url": "http://ollama.test:11434",
                "embedding_model": "fixture-model",
                "projection_version": "3",
            },
        ),
        (),
    )

    assert response.backend == "qdrant-vector"
    assert len(response.results) == 1
    result = response.results[0]
    assert result.score == pytest.approx(0.82)
    assert result.query_alignment_score == pytest.approx(0.82)
    assert result.matched_terms == ()
    assert result.matched_signals == ()
    assert result.query_matches == ()
    assert result.capabilities == ("implementation",)
    assert any(
        item.value.casefold() == "medicationusagehistoryservice"
        for item in result.observations
    )
    assert any(
        item.target == "medicationusagecontroller"
        for item in result.relationships
    )
    assert response.metadata["retrieval_mode"] == "dense_vector_only"
    assert response.metadata["lexical_fallback"] is False
    assert response.metadata["hybrid_fusion"] is False
    assert response.metadata["reranker"] is False

    query_call = next(item for item in transport.calls if item[1].endswith("/points/query"))
    query_payload = cast(dict[str, object], query_call[2])
    query_filter = cast(dict[str, object], query_payload["filter"])
    assert {
        condition["key"]
        for condition in cast(list[dict[str, object]], query_filter["must"])
    } >= {"record_kind", "repository", "document_revision", "knowledge_type"}


def test_vector_backend_consumes_neutral_dense_embedding_identity() -> None:
    snapshot = _snapshot()
    transport = FakeQdrantTransport(snapshot)
    backend = QdrantVectorBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
        timer=lambda: 1.0,
    )
    retrieval = RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "fake-embedding",
                    "model": "fixture-model",
                },
            }
        }
    )

    response = backend.search(
        SearchIntent(semantic_terms=("medication usage history",)),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=80,
            settings={
                "url": "http://qdrant.test:6333",
                "collection": "agentsorch-vector",
                "embedding_url": "http://ollama.test:11434",
                "embedding_model": "legacy-wrong-model",
                "projection_version": "3",
            },
            retrieval=retrieval,
        ),
        (),
    )

    assert response.status == "success"
    assert response.metadata["embedding_provider"] == "fake-embedding"
    assert response.metadata["embedding_model"] == "fixture-model"


def test_vector_backend_fails_closed_when_embedding_model_does_not_match_snapshot() -> None:
    snapshot = _snapshot(embedding_model="other-model")
    transport = FakeQdrantTransport(snapshot)
    backend = QdrantVectorBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )

    with pytest.raises(KnowledgeSearchError) as captured:
        backend.search(
            SearchIntent(semantic_terms=("history",)),
            SearchScope(
                workspace=Path("."),
                revision="rev-a",
                repository="example/repo",
                knowledge_types=("code",),
                max_results=80,
                settings={
                    "url": "http://qdrant.test:6333",
                    "collection": "agentsorch-vector",
                    "embedding_url": "http://ollama.test:11434",
                    "embedding_model": "fixture-model",
                    "projection_version": "3",
                },
            ),
            (),
        )

    assert captured.value.category == "schema_mismatch"
    assert captured.value.metadata["rebuild_required"] is True


def test_vector_backend_rejects_snapshot_from_another_serializer_mode() -> None:
    snapshot = _snapshot(serializer_mode=ProjectionEmbeddingMode.RAW)
    transport = FakeQdrantTransport(snapshot)
    backend = QdrantVectorBackend(
        transport_factory=lambda _: transport,
        embedding_factory=lambda _: FakeEmbeddingProvider(),
    )

    with pytest.raises(KnowledgeSearchError) as captured:
        backend.search(
            SearchIntent(semantic_terms=("history",)),
            SearchScope(
                workspace=Path("."),
                revision="rev-a",
                repository="example/repo",
                knowledge_types=("code",),
                max_results=80,
                settings={
                    "url": "http://qdrant.test:6333",
                    "collection": "agentsorch-vector",
                    "embedding_url": "http://ollama.test:11434",
                    "embedding_model": "fixture-model",
                    "projection_version": "3",
                },
            ),
            (),
        )

    assert captured.value.category == "schema_mismatch"
    assert captured.value.metadata["expected"]["serializer_mode"] == "projection-v3"
    assert captured.value.metadata["actual"]["serializer_mode"] == "raw"
    assert captured.value.metadata["rebuild_required"] is True


def test_settings_default_to_projection_v3_embedding_serializer() -> None:
    settings = QdrantVectorSettings.from_mapping(None)

    assert settings.embedding_serializer_mode is ProjectionEmbeddingMode.PROJECTION_V3


def test_snapshot_persists_embedding_serializer_audit_fields() -> None:
    snapshot = _snapshot(serializer_mode=ProjectionEmbeddingMode.STRUCTURAL)

    payload = snapshot.to_mapping()

    assert payload["embedding_serializer_version"] == (
        VECTOR_EMBEDDING_SERIALIZATION_VERSION
    )
    assert payload["embedding_serializer_mode"] == "structural"
    assert payload["embedding_serializer_fingerprint"] == (
        vector_embedding_serializer_fingerprint(ProjectionEmbeddingMode.STRUCTURAL)
    )
    assert QdrantVectorSnapshot.from_mapping(payload) == snapshot


def test_snapshot_contract_identity_is_distinct_per_serializer_mode() -> None:
    raw_snapshot = _snapshot(serializer_mode=ProjectionEmbeddingMode.RAW)
    projection_snapshot = _snapshot(
        serializer_mode=ProjectionEmbeddingMode.PROJECTION_V3
    )

    assert raw_snapshot.serializer_mode != projection_snapshot.serializer_mode
    assert raw_snapshot.serializer_fingerprint != projection_snapshot.serializer_fingerprint


def test_settings_reject_invalid_embedding_serializer_mode() -> None:
    with pytest.raises(KnowledgeSearchError) as captured:
        QdrantVectorSettings.from_mapping({"embedding_serializer_mode": "hybrid"})

    assert captured.value.category == "schema_mismatch"


def test_settings_reject_invalid_collection_prefix() -> None:
    with pytest.raises(KnowledgeSearchError):
        QdrantVectorSettings.from_mapping({"collection": "INVALID Collection"})
