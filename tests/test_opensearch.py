from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.opensearch import (
    OpenSearchBackend,
    OpenSearchIndexSnapshot,
    OpenSearchIndexStore,
    OpenSearchSettings,
    _index_mapping,
    _search_body,
)
from agentsorch.knowledge.backends.solr_projection import (
    SolrProjectionCompiler,
    projection_contract_fingerprint,
)
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    SearchIntent,
    SearchScope,
    get_knowledge_search_backend,
)


class QueueTransport:
    def __init__(self, responses: list[dict[str, object]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str, object | bytes | None, str]] = []

    def request(
        self,
        method: str,
        path: str,
        payload: object | bytes | None = None,
        *,
        content_type: str = "application/json",
    ) -> dict[str, object]:
        self.calls.append((method, path, payload, content_type))
        if not self.responses:
            raise AssertionError(f"unexpected OpenSearch request: {method} {path}")
        return self.responses.pop(0)


def _snapshot(*, revision: str = "rev-a") -> OpenSearchIndexSnapshot:
    return OpenSearchIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision=revision,
        corpus_checksum="corpus-checksum",
        document_count=1,
        projection_version="3",
        indexed_at="2026-09-01T00:00:00+00:00",
        projection_fingerprint=projection_contract_fingerprint("3"),
    )


def _hit(source: dict[str, object], *, score: float = 1.0) -> dict[str, object]:
    return {
        "_id": str(source["id"]),
        "_score": score,
        "_source": source,
    }


def _search_response(*hits: dict[str, object]) -> dict[str, object]:
    return {
        "hits": {
            "total": {"value": len(hits), "relation": "eq"},
            "hits": list(hits),
        }
    }


def _knowledge_document() -> dict[str, object]:
    return {
        "id": "kdoc-1",
        "record_kind": "knowledge",
        "source_type": "repository",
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
        "symbol_tokens": [
            "class:medicationusagehistoryservice",
            "method:getusagehistory",
        ],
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
            "source_type:repository",
            "knowledge_type:code",
            "technical_role:service",
        ],
        "projection_version": "3",
        "projection_fingerprint": projection_contract_fingerprint("3"),
    }


def test_backend_is_registered_without_changing_provider_contract() -> None:
    assert get_knowledge_search_backend("opensearch").backend_id == "opensearch"


def test_store_consumes_the_existing_projection_v3_compiler() -> None:
    settings = OpenSearchSettings.from_mapping(
        {
            "url": "http://opensearch.test:9200",
            "index": "agentsorch-knowledge",
            "projection_version": "3",
        }
    )
    store = OpenSearchIndexStore(
        QueueTransport([]),
        settings,
        clock=lambda: "2026-09-01T00:00:00+00:00",
    )

    assert isinstance(store.compiler, SolrProjectionCompiler)
    assert store.projection_fingerprint == projection_contract_fingerprint("3")


def test_settings_accept_solr_collection_name_for_backend_only_swap() -> None:
    settings = OpenSearchSettings.from_mapping(
        {
            "url": "http://opensearch.test:9200",
            "collection": "agentsorch-knowledge",
            "projection_version": "3",
            "field_boosts": {"symbols": 50},
        }
    )

    assert settings.index == "agentsorch-knowledge"
    assert settings.projection_version == "3"
    assert settings.field_boosts["symbols"] == 50


def test_projection_v3_mapping_keeps_exact_and_semantic_channels_distinct() -> None:
    mapping = _index_mapping()
    mappings = cast(dict[str, object], mapping["mappings"])
    properties = cast(dict[str, dict[str, object]], mappings["properties"])

    assert properties["content_identifiers_exact"] == {
        "type": "keyword",
        "normalizer": "agentsorch_identifier_ci",
    }
    assert properties["symbols"] == {
        "type": "keyword",
        "normalizer": "agentsorch_identifier_ci",
    }
    assert properties["content"] == {"type": "text"}
    assert properties["documentation_text"] == {"type": "text"}
    assert properties["canonical_payload"] == {"type": "text", "index": False}


def test_query_compilation_preserves_typed_projection_v3_channels() -> None:
    settings = OpenSearchSettings.from_mapping(
        {
            "url": "http://opensearch.test:9200",
            "index": "agentsorch-knowledge",
            "projection_version": "3",
        }
    )
    scope = SearchScope(
        workspace=Path("."),
        revision="rev-a",
        repository="example/repo",
        knowledge_types=("code",),
        max_results=80,
        settings={},
    )
    body = _search_body(
        SearchIntent(
            exact_terms=("getUsageHistory",),
            semantic_terms=("medication usage history",),
        ),
        scope,
        _snapshot(),
        settings,
    )
    rendered = str(body).casefold()

    assert "content_identifiers_exact" in rendered
    assert "symbols" in rendered
    assert "documentation_text" in rendered
    assert "getusagehistory" in rendered
    assert "medication usage history" in rendered
    assert "{'term': {'repository': 'example/repo'}}" in rendered
    assert "{'terms': {'knowledge_type': ['code']}}" in rendered


def test_repository_source_lookup_preserves_case_insensitive_path_semantics() -> None:
    settings = OpenSearchSettings.from_mapping(
        {
            "url": "http://opensearch.test:9200",
            "index": "agentsorch-knowledge",
            "projection_version": "3",
        }
    )
    requested = (
        "src/modules/medicationUsage/services/"
        "medicationusagehistoryservice.js"
    )
    body = _search_body(
        SearchIntent(),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            repository_paths=(requested,),
            max_results=40,
            settings={},
        ),
        _snapshot(),
        settings,
    )

    rendered = str(body).casefold()
    assert "path_text" in rendered
    assert requested.casefold() in rendered
    assert "'terms': {'path':" not in rendered


def test_backend_reuses_projection_v3_structural_evidence_and_normalizes_results() -> None:
    snapshot = _snapshot()
    document = _knowledge_document()
    signal = QuerySignal(
        value="getUsageHistory",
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
    transport = QueueTransport(
        [
            _search_response(_hit(snapshot.to_mapping(), score=0.0)),
            _search_response(_hit(document, score=12.0)),
        ]
    )
    backend = OpenSearchBackend(transport_factory=lambda _: transport, timer=lambda: 1.0)

    response = backend.search(
        SearchIntent(
            exact_terms=("getUsageHistory",),
            semantic_terms=("medication usage history",),
            signals=(signal,),
        ),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=80,
            settings={
                "url": "http://opensearch.test:9200",
                "index": "agentsorch-knowledge",
                "projection_version": "3",
            },
        ),
        (),
    )

    assert response.backend == "opensearch"
    assert response.status == "found"
    assert len(response.results) == 1
    result = response.results[0]
    assert result.source == "src/MedicationUsageHistoryService.js"
    assert "implementation" in result.capabilities
    assert any(item.value.casefold() == "getusagehistory" for item in result.observations)
    assert any(item.target == "medicationusagecontroller" for item in result.relationships)
    assert result.matched_signals == (signal,)
    assert result.query_matches
    assert {
        item.provenance for item in result.query_matches
    } == {"opensearch_projection_v3_match"}
    assert result.metadata["projection_version"] == "3"
    assert response.metadata["projection_fingerprint"] == projection_contract_fingerprint("3")


def test_backend_fails_closed_on_projection_fingerprint_mismatch() -> None:
    snapshot = _snapshot().to_mapping()
    snapshot["projection_fingerprint"] = "sha256:stale"
    transport = QueueTransport([_search_response(_hit(snapshot, score=0.0))])
    backend = OpenSearchBackend(transport_factory=lambda _: transport)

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
                    "url": "http://opensearch.test:9200",
                    "index": "agentsorch-knowledge",
                    "projection_version": "3",
                },
            ),
            (),
        )

    assert captured.value.category == "schema_mismatch"
    assert captured.value.metadata["rebuild_required"] is True
