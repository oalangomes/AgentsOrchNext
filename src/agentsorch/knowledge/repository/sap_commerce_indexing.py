"""Repository indexing adapter for typed SAP Commerce source evidence."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.evidence import _StructureObservation
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    SymbolExtractor,
    _Chunk,
)
from agentsorch.knowledge.repository.lexical import LexicalChunkProjection
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    extract_sap_commerce_evidence,
    sap_commerce_declared_dependencies,
)


SAP_COMMERCE_METADATA_KEY = "sap_commerce"


class SapCommerceRepositoryIndexer(DocumentRepositoryIndexer):
    """Add fail-closed SAP Commerce topology evidence to canonical documents."""

    def _document(
        self,
        source: SafeSource,
        chunk: _Chunk,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        source_ref: str,
        language: str | None,
        knowledge_type: str,
        indexed_at: str,
        extractor: SymbolExtractor | None,
        structure: _StructureObservation | None,
        lexical: LexicalChunkProjection | None,
    ) -> KnowledgeDocument:
        document = super()._document(
            source,
            chunk,
            repository=repository,
            branch=branch,
            revision=revision,
            source_ref=source_ref,
            language=language,
            knowledge_type=knowledge_type,
            indexed_at=indexed_at,
            extractor=extractor,
            structure=structure,
            lexical=lexical,
        )
        observed = extract_sap_commerce_evidence(source.relative, source.content)
        if observed is None:
            return document

        dependencies = tuple(
            dict.fromkeys(
                (
                    *document.evidence.relations.dependencies,
                    *sap_commerce_declared_dependencies(observed),
                )
            )
        )
        evidence = replace(
            document.evidence,
            relations=replace(document.evidence.relations, dependencies=dependencies),
        )
        metadata = dict(document.metadata)
        metadata[SAP_COMMERCE_METADATA_KEY] = observed.to_mapping()
        return replace(document, evidence=evidence, metadata=metadata)


def sap_commerce_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceEvidence | None:
    """Hydrate typed SAP Commerce evidence from the canonical metadata payload."""

    raw = document.metadata.get(SAP_COMMERCE_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceEvidence.from_mapping(raw)
