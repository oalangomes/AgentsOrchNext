"""Composable semantic enrichment for canonical repository knowledge."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Protocol

from agentsorch.knowledge.repository.document_extractors import DocumentSourceExtractor
from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexConfig,
    SymbolExtractor,
    _utc_now,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource


class KnowledgeDocumentEnricher(Protocol):
    """Semantic-only extension point applied after canonical text-source indexing."""

    indexing_contract_id: str
    indexing_contract_version: str

    def enrich(
        self,
        source: SafeSource,
        document: KnowledgeDocument,
    ) -> KnowledgeDocument:
        """Return the document with additional canonical evidence only."""
        ...


class SemanticDocumentRepositoryIndexer(DocumentRepositoryIndexer):
    """Canonical indexer with ordered, fingerprintable semantic enrichers."""

    def __init__(
        self,
        config: RepositoryIndexConfig | None = None,
        *,
        symbol_extractors: Mapping[str, SymbolExtractor] | None = None,
        document_extractors: Mapping[str, DocumentSourceExtractor] | None = None,
        document_policy: RepositoryDocumentIndexPolicy | None = None,
        semantic_enrichers: Iterable[KnowledgeDocumentEnricher] = (),
        clock: Callable[[], str] = _utc_now,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(
            config,
            symbol_extractors=symbol_extractors,
            document_extractors=document_extractors,
            document_policy=document_policy,
            clock=clock,
            timer=timer,
        )
        enrichers = tuple(semantic_enrichers)
        identities = tuple(_enricher_contract(item)["id"] for item in enrichers)
        if len(identities) != len(set(identities)):
            raise ValueError("semantic enricher indexing_contract_id values must be unique")
        self.semantic_enrichers = enrichers

    @property
    def semantic_indexing_contract(self) -> dict[str, object]:
        """Return deterministic semantic extension identity for diagnostics."""

        return {
            "enrichers": [_enricher_contract(item) for item in self.semantic_enrichers],
        }

    @property
    def document_indexing_contract(self) -> dict[str, object]:
        """Extend the existing fingerprint contract only when enrichers are active."""

        payload = dict(super().document_indexing_contract)
        if self.semantic_enrichers:
            payload["semantic_enrichers"] = [
                _enricher_contract(item) for item in self.semantic_enrichers
            ]
        return payload

    def requires_full_scan_for_paths(
        self,
        changed_paths: Sequence[str],
        removed_paths: Sequence[str] = (),
    ) -> bool:
        """Keep semantic enrichment deterministic until delta indexing can replay packs."""

        if self.semantic_enrichers and (changed_paths or removed_paths):
            return True
        return super().requires_full_scan_for_paths(changed_paths, removed_paths)

    def _documents_for_source(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> tuple[KnowledgeDocument, ...]:
        documents = super()._documents_for_source(
            source,
            repository=repository,
            branch=branch,
            revision=revision,
            indexed_at=indexed_at,
        )
        enriched: list[KnowledgeDocument] = []
        for document in documents:
            current = document
            for enricher in self.semantic_enrichers:
                candidate = enricher.enrich(source, current)
                _validate_semantic_only_change(current, candidate, enricher)
                current = candidate
            enriched.append(current)
        return tuple(enriched)


def _enricher_contract(enricher: KnowledgeDocumentEnricher) -> dict[str, str]:
    identity = enricher.indexing_contract_id.strip()
    version = enricher.indexing_contract_version.strip()
    if not identity:
        raise ValueError("semantic enricher indexing_contract_id must not be empty")
    if not version:
        raise ValueError("semantic enricher indexing_contract_version must not be empty")
    return {
        "id": identity,
        "version": version,
        "type": f"{type(enricher).__module__}.{type(enricher).__qualname__}",
    }


def _validate_semantic_only_change(
    original: KnowledgeDocument,
    enriched: KnowledgeDocument,
    enricher: KnowledgeDocumentEnricher,
) -> None:
    if not isinstance(enriched, KnowledgeDocument):
        raise TypeError(
            f"semantic enricher {enricher.indexing_contract_id!r} returned an invalid document"
        )
    if replace(enriched, evidence=original.evidence) != original:
        raise ValueError(
            f"semantic enricher {enricher.indexing_contract_id!r} may only change evidence"
        )
