from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.evidence import RelationEvidence
from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, RepositoryIndexConfig
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.semantic import SemanticRelationEvidence
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)


class _RelationEnricher:
    indexing_contract_id = "example.relations"

    def __init__(self, version: str = "1") -> None:
        self.indexing_contract_version = version

    def enrich(
        self,
        source: SafeSource,
        document: KnowledgeDocument,
    ) -> KnowledgeDocument:
        relation = SemanticRelationEvidence(kind="extends", target="BaseType")
        evidence = replace(
            document.evidence,
            relations=replace(
                document.evidence.relations,
                semantic=(*document.evidence.relations.semantic, relation),
            ),
        )
        return replace(document, evidence=evidence)


class _InvalidMetadataEnricher:
    indexing_contract_id = "example.invalid"
    indexing_contract_version = "1"

    def enrich(
        self,
        source: SafeSource,
        document: KnowledgeDocument,
    ) -> KnowledgeDocument:
        metadata = dict(document.metadata)
        metadata["semantic-leak"] = True
        return replace(document, metadata=metadata)


def _config() -> RepositoryIndexConfig:
    return RepositoryIndexConfig(
        repository="example/repo",
        branch="main",
        revision="rev-a",
    )


def test_empty_semantic_seam_preserves_existing_index_fingerprint() -> None:
    baseline = DocumentRepositoryIndexer(_config())
    extensible = SemanticDocumentRepositoryIndexer(_config())

    assert indexing_contract_fingerprint(extensible) == indexing_contract_fingerprint(baseline)


def test_active_enricher_identity_and_version_participate_in_fingerprint() -> None:
    v1 = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_RelationEnricher("1"),),
    )
    v2 = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_RelationEnricher("2"),),
    )

    assert indexing_contract_fingerprint(v1) != indexing_contract_fingerprint(v2)


def test_active_semantic_enricher_forces_safe_full_scan_for_git_delta() -> None:
    baseline = SemanticDocumentRepositoryIndexer(_config())
    active = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_RelationEnricher(),),
    )

    assert baseline.requires_full_scan_for_paths(("src/example.py",)) is False
    assert active.requires_full_scan_for_paths(("src/example.py",)) is True
    assert active.requires_full_scan_for_paths((), ("src/removed.py",)) is True
    assert active.requires_full_scan_for_paths((), ()) is False


def test_semantic_enricher_composes_without_private_indexer_contracts(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    source.write_text("class Example:\n    pass\n", encoding="utf-8")
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_RelationEnricher(),),
    )

    result = indexer.index(tmp_path)

    assert result.documents
    assert result.documents[0].evidence.relations == RelationEvidence(
        semantic=(SemanticRelationEvidence(kind="extends", target="BaseType"),)
    )
    assert "semantic-leak" not in result.documents[0].metadata


def test_semantic_enricher_cannot_mutate_document_authority(tmp_path: Path) -> None:
    (tmp_path / "example.py").write_text("value = 1\n", encoding="utf-8")
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_InvalidMetadataEnricher(),),
    )

    with pytest.raises(ValueError, match="may only change evidence"):
        indexer.index(tmp_path)
