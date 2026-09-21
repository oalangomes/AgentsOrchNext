from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, RepositoryIndexConfig
from agentsorch.knowledge.repository.semantic import SemanticRelationEvidence
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)


class _ExactResolver:
    indexing_contract_id = "example.exact-resolution"

    def __init__(self, version: str = "1", target: str = "TargetA") -> None:
        self.indexing_contract_version = version
        self.target = target

    def resolve(
        self,
        documents: tuple[KnowledgeDocument, ...],
    ) -> tuple[KnowledgeDocument, ...]:
        resolved: list[KnowledgeDocument] = []
        for document in documents:
            relation = SemanticRelationEvidence(
                kind="references",
                target=self.target,
                resolution="exact-unique",
                evidence_basis="canonical-corpus",
                target_document_id="target-doc",
                target_source_ref="repository://example/repo/target.py",
                target_path="target.py",
            )
            relations = replace(
                document.evidence.relations,
                semantic=(*document.evidence.relations.semantic, relation),
            )
            resolved.append(
                replace(
                    document,
                    evidence=replace(document.evidence, relations=relations),
                )
            )
        return tuple(resolved)


class _InvalidAuthorityResolver:
    indexing_contract_id = "example.invalid-authority"
    indexing_contract_version = "1"

    def resolve(
        self,
        documents: tuple[KnowledgeDocument, ...],
    ) -> tuple[KnowledgeDocument, ...]:
        return tuple(replace(document, content="mutated") for document in documents)


class _InvalidMembershipResolver:
    indexing_contract_id = "example.invalid-membership"
    indexing_contract_version = "1"

    def resolve(
        self,
        documents: tuple[KnowledgeDocument, ...],
    ) -> tuple[KnowledgeDocument, ...]:
        return documents[:-1]


def _config() -> RepositoryIndexConfig:
    return RepositoryIndexConfig(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        include_patterns=("*.py",),
    )


def _workspace(tmp_path: Path) -> None:
    (tmp_path / "example.py").write_text("value = 1\n", encoding="utf-8")


def test_corpus_resolver_identity_and_version_participate_in_fingerprint() -> None:
    v1 = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_ExactResolver("1"),),
    )
    v2 = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_ExactResolver("2"),),
    )

    assert indexing_contract_fingerprint(v1) != indexing_contract_fingerprint(v2)


def test_corpus_resolver_adds_only_canonical_evidence(tmp_path: Path) -> None:
    _workspace(tmp_path)
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_ExactResolver(),),
    )

    result = indexer.index(tmp_path)

    assert len(result.documents) == 1
    document = result.documents[0]
    assert document.content == "value = 1\n"
    relation = document.evidence.relations.semantic[-1]
    assert relation.resolution == "exact-unique"
    assert relation.target_document_id == "target-doc"
    assert relation.target_path == "target.py"


def test_final_diff_is_computed_after_corpus_resolution(tmp_path: Path) -> None:
    _workspace(tmp_path)
    first = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_ExactResolver(target="TargetA"),),
    ).index(tmp_path)
    second = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_ExactResolver(target="TargetB"),),
    ).index(tmp_path, previous_documents=first.documents)

    assert not second.changes.added
    assert len(second.changes.updated) == 1
    assert second.changes.updated[0].previous_document_id == first.documents[0].id


def test_corpus_resolver_cannot_change_document_authority(tmp_path: Path) -> None:
    _workspace(tmp_path)
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_InvalidAuthorityResolver(),),
    )

    with pytest.raises(ValueError, match="may only change evidence"):
        indexer.index(tmp_path)


def test_corpus_resolver_cannot_change_membership(tmp_path: Path) -> None:
    _workspace(tmp_path)
    indexer = SemanticDocumentRepositoryIndexer(
        _config(),
        corpus_resolvers=(_InvalidMembershipResolver(),),
    )

    with pytest.raises(ValueError, match="may not change corpus membership"):
        indexer.index(tmp_path)
