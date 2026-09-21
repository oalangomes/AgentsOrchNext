"""Contracts protecting backend-neutral Projection v3 ownership and compatibility."""

from __future__ import annotations

import ast
import json
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

import agentsorch.knowledge.backends.opensearch as opensearch_backend
import agentsorch.knowledge.backends.solr as solr_backend
from agentsorch.knowledge import projection_semantics
from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.opensearch import (
    OpenSearchIndexStore,
    OpenSearchSettings,
)
from agentsorch.knowledge.backends.solr import SolrIndexStore, SolrSettings
from agentsorch.knowledge.backends.solr_projection import (
    SOLR_PROJECTION_VERSION,
    SolrCanonicalDocumentReader,
    SolrProjectionCompiler,
)
from agentsorch.knowledge.projection import (
    PROJECTION_VERSION,
    ProjectedKnowledgeRecord,
    ProjectionV3CanonicalDocumentReader,
    ProjectionV3Compiler,
    projection_contract_fingerprint,
)
from agentsorch.knowledge.repository.evidence import KnowledgeEvidence, RelationEvidence
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    KnowledgeProvenance,
)
from agentsorch.knowledge.repository.semantic import SemanticRelationEvidence
from agentsorch.knowledge.search import KnowledgeSearchError, SearchIntent


FROZEN_PROJECTION_FIELDS = {
    "branch",
    "canonical_payload",
    "checksum",
    "chunk_ref",
    "content",
    "content_identifiers_exact",
    "dependency_targets",
    "document_revision",
    "documentation_text",
    "filename",
    "filename_exact",
    "id",
    "identifiers_exact",
    "import_targets",
    "knowledge_type",
    "language",
    "line_end",
    "line_start",
    "path",
    "path_segments",
    "path_text",
    "projection_fingerprint",
    "projection_version",
    "record_kind",
    "relation_targets",
    "relation_tokens",
    "relation_types",
    "repository",
    "route_mechanisms",
    "route_methods",
    "route_paths",
    "source_checksum",
    "source_ref",
    "source_type",
    "structural_tokens",
    "symbol_tokens",
    "symbol_types",
    "symbols",
    "technical_role",
}
# Active runtime contract guard. Historical benchmark fingerprints stay immutable.
FROZEN_PROJECTION_FINGERPRINT = (
    "sha256:e20b32f6bca90b407f04f9c63e6f5de35aac4672bd3254d2cca411e0cea3f7ec"
)


class _SolrTransport:
    def get(
        self,
        path: str,
        params: dict[str, object] | None = None,
    ) -> dict[str, object]:
        raise AssertionError(f"unexpected Solr GET: {path} {params}")

    def post(
        self,
        path: str,
        payload: object,
        params: dict[str, object] | None = None,
    ) -> dict[str, object]:
        raise AssertionError(f"unexpected Solr POST: {path} {payload} {params}")


class _OpenSearchTransport:
    def request(
        self,
        method: str,
        path: str,
        payload: object | bytes | None = None,
        *,
        content_type: str = "application/json",
    ) -> dict[str, object]:
        raise AssertionError(
            f"unexpected OpenSearch request: {method} {path} {payload!r} {content_type}"
        )


def _document() -> KnowledgeDocument:
    source_ref = "repo://example/repo/src/neutral.py"
    chunk_ref = f"{source_ref}#symbol:neutral:0:segment:0"
    return KnowledgeDocument(
        id="kdoc-neutral-projection",
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=chunk_ref,
        repository="example/repo",
        branch="main",
        revision="rev-a",
        path="src/neutral.py",
        filename="neutral.py",
        language="python",
        knowledge_type="code",
        technical_role="service",
        symbols=("neutral",),
        symbol_types=("function",),
        content="def neutral():\n    return True\n",
        line_start=1,
        line_end=2,
        checksum="chunk-checksum",
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=chunk_ref,
            repository="example/repo",
            revision="rev-a",
            path="src/neutral.py",
            line_start=1,
            line_end=2,
            source_checksum="source-checksum",
        ),
        metadata={"chunk_strategy": "symbol"},
        indexed_at="2026-09-02T00:00:00+00:00",
    )


def test_canonical_and_solr_compatibility_names_preserve_class_identity() -> None:
    assert SolrProjectionCompiler is ProjectionV3Compiler
    assert SolrCanonicalDocumentReader is ProjectionV3CanonicalDocumentReader
    assert SOLR_PROJECTION_VERSION == PROJECTION_VERSION == "3"


def test_neutral_mapping_and_legacy_solr_serialization_are_identical() -> None:
    record = ProjectionV3Compiler().compile(_document())

    assert type(record) is ProjectedKnowledgeRecord
    assert record.to_mapping() == record.to_solr()
    assert SolrProjectionCompiler().compile(_document()) == record
    assert ProjectionV3CanonicalDocumentReader().read(record.to_mapping()) == _document()


def test_generic_semantic_relation_projects_without_domain_specific_logic() -> None:
    document = replace(
        _document(),
        evidence=KnowledgeEvidence(
            relations=RelationEvidence(
                semantic=(
                    SemanticRelationEvidence(kind="extends", target="Product"),
                )
            )
        ),
    )

    mapping = ProjectionV3Compiler().compile(document).to_mapping()

    assert "extends" in mapping["relation_types"]
    assert "product" in mapping["relation_targets"]
    assert "extends:product" in mapping["relation_tokens"]


def test_projection_v3_payload_fields_version_and_fingerprint_remain_frozen() -> None:
    document = _document()
    mapping = ProjectionV3Compiler().compile(document).to_mapping()

    assert set(mapping) == FROZEN_PROJECTION_FIELDS
    assert mapping["projection_version"] == "3"
    assert mapping["projection_fingerprint"] == FROZEN_PROJECTION_FINGERPRINT
    assert projection_contract_fingerprint() == FROZEN_PROJECTION_FINGERPRINT
    assert mapping["canonical_payload"] == json.dumps(
        document.to_mapping(),
        sort_keys=True,
        separators=(",", ":"),
    )


def test_projection_fingerprint_mismatch_requires_rebuild_without_version_bump() -> None:
    mapping = ProjectionV3Compiler().compile(_document()).to_mapping()
    mapping["projection_fingerprint"] = "sha256:stale-runtime-contract"

    with pytest.raises(KnowledgeSearchError) as raised:
        ProjectionV3CanonicalDocumentReader().read(mapping)

    assert raised.value.category == "schema_mismatch"
    assert raised.value.metadata["rebuild_required"] is True
    assert raised.value.metadata["actual_projection_fingerprint"] == (
        "sha256:stale-runtime-contract"
    )
    assert raised.value.metadata["expected_projection_fingerprint"] == (
        FROZEN_PROJECTION_FINGERPRINT
    )


def test_solr_and_opensearch_stores_use_the_same_neutral_compiler() -> None:
    solr_store = SolrIndexStore(
        cast(solr_backend.SolrTransport, _SolrTransport()),
        SolrSettings.from_mapping(None),
    )
    opensearch_store = OpenSearchIndexStore(
        cast(opensearch_backend.OpenSearchTransport, _OpenSearchTransport()),
        OpenSearchSettings.from_mapping({"collection": "agentsorch-knowledge"}),
        clock=lambda: "2026-09-02T00:00:00+00:00",
    )

    assert type(solr_store.compiler) is ProjectionV3Compiler
    assert type(opensearch_store.compiler) is ProjectionV3Compiler


def test_both_backends_reference_the_same_neutral_search_contracts() -> None:
    shared_contracts = (
        (solr_backend._matches, opensearch_backend.match_projection_record),
        (solr_backend._typed_query_entries, opensearch_backend.typed_query_entries),
        (solr_backend._query_field_boost, opensearch_backend.query_field_boost),
        (solr_backend._capabilities, opensearch_backend.classify_capabilities),
        (
            solr_backend._solr_structural_observations,
            opensearch_backend.structural_observations,
        ),
        (solr_backend._solr_relationships, opensearch_backend.relationships),
        (
            solr_backend._provider_relevance_scores,
            opensearch_backend.normalize_provider_scores,
        ),
        (
            solr_backend._diagnostic_metadata,
            opensearch_backend.bounded_diagnostic_metadata,
        ),
    )

    assert all(left is right for left, right in shared_contracts)
    assert solr_backend._SIGNAL_FIELD_FACTORS is projection_semantics.SIGNAL_FIELD_FACTORS
    assert (
        solr_backend._V3_QUERY_FIELDS_BY_SIGNAL_TYPE
        is projection_semantics.QUERY_FIELDS_BY_SIGNAL_TYPE
    )


def test_opensearch_module_has_no_solr_backend_dependency() -> None:
    source_path = Path(opensearch_backend.__file__)
    tree = ast.parse(source_path.read_text())
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert "agentsorch.knowledge.backends.solr" not in imported_modules
    assert "agentsorch.knowledge.backends.solr_projection" not in imported_modules


def test_backend_match_provenance_remains_distinct_with_shared_normalization() -> None:
    match = projection_semantics.match_projection_record(
        SearchIntent(
            signals=(
                QuerySignal(
                    value="neutral",
                    type="exact",
                    classification="exact_identifier",
                    priority=100,
                    weight=1.0,
                    origin="user",
                    source="demand",
                    section="objective",
                ),
            )
        ),
        ProjectionV3Compiler().compile(_document()).to_mapping(),
        SolrSettings.from_mapping(None),
    )

    solr_matches = solr_backend._solr_query_matches(
        match,
        source_ref=_document().source_ref,
    )
    opensearch_matches = projection_semantics.query_match_evidence(
        match,
        source_ref=_document().source_ref,
        provenance="opensearch_projection_v3_match",
    )

    assert {item.provenance for item in solr_matches} == {
        "solr_projection_v3_match"
    }
    assert {item.provenance for item in opensearch_matches} == {
        "opensearch_projection_v3_match"
    }
