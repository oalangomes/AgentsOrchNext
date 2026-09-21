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
    KnowledgeSourceUnit,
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


class _SafeInterpreter:
    indexing_contract_id = "example.safe-source"

    def __init__(self, version: str = "1", *, empty: bool = False) -> None:
        self.indexing_contract_version = version
        self.empty = empty

    def interpret(self, source: SafeSource) -> tuple[KnowledgeSourceUnit, ...] | None:
        if not source.relative.endswith(".safe"):
            return None
        if self.empty:
            return ()
        return (
            KnowledgeSourceUnit(
                discriminator="safe:unit:0",
                content="sanitized header\n",
                line_start=1,
                line_end=1,
                language="text",
                knowledge_type="configuration",
                strategy="safe-source",
            ),
        )


class _AlsoClaimsSafe:
    indexing_contract_id = "example.second-claim"
    indexing_contract_version = "1"

    def interpret(self, source: SafeSource) -> tuple[KnowledgeSourceUnit, ...] | None:
        if source.relative.endswith(".safe"):
            return ()
        return None


def _config() -> RepositoryIndexConfig:
    return RepositoryIndexConfig(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        include_patterns=("*.py", "*.safe"),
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


def test_active_source_interpreter_identity_and_version_participate_in_fingerprint() -> None:
    v1 = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter("1"),),
    )
    v2 = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter("2"),),
    )

    assert indexing_contract_fingerprint(v1) != indexing_contract_fingerprint(v2)


def test_active_repository_extensions_force_safe_full_scan_for_git_delta() -> None:
    baseline = SemanticDocumentRepositoryIndexer(_config())
    enricher = SemanticDocumentRepositoryIndexer(
        _config(),
        semantic_enrichers=(_RelationEnricher(),),
    )
    interpreter = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter(),),
    )

    assert baseline.requires_full_scan_for_paths(("src/example.py",)) is False
    assert enricher.requires_full_scan_for_paths(("src/example.py",)) is True
    assert interpreter.requires_full_scan_for_paths(("data/example.safe",)) is True
    assert interpreter.requires_full_scan_for_paths((), ("data/removed.safe",)) is True
    assert interpreter.requires_full_scan_for_paths((), ()) is False


def test_source_interpreter_replaces_raw_chunking_before_semantic_enrichment(
    tmp_path: Path,
) -> None:
    source = tmp_path / "example.safe"
    source.write_text("SECRET RAW DATA\nignored row\n", encoding="utf-8")
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter(),),
        semantic_enrichers=(_RelationEnricher(),),
    )

    result = indexer.index(tmp_path)

    assert len(result.documents) == 1
    document = result.documents[0]
    assert document.content == "sanitized header\n"
    assert "SECRET RAW DATA" not in document.content
    assert document.evidence.relations == RelationEvidence(
        semantic=(SemanticRelationEvidence(kind="extends", target="BaseType"),)
    )


def test_claimed_empty_source_never_falls_back_to_raw_text(tmp_path: Path) -> None:
    (tmp_path / "example.safe").write_text("SECRET RAW DATA\n", encoding="utf-8")
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter(empty=True),),
    )

    result = indexer.index(tmp_path)

    assert result.documents == ()


def test_multiple_source_interpreters_cannot_claim_the_same_source(tmp_path: Path) -> None:
    (tmp_path / "example.safe").write_text("value\n", encoding="utf-8")
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        source_interpreters=(_SafeInterpreter(), _AlsoClaimsSafe()),
    )

    with pytest.raises(ValueError, match="claimed by multiple interpreters"):
        indexer.index(tmp_path)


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
