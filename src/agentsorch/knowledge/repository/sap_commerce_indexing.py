"""Repository indexing adapter for typed SAP Commerce source evidence."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import replace

from agentsorch.knowledge.repository.document_extractors import DocumentSourceExtractor
from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.evidence import _StructureObservation
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexConfig,
    SymbolExtractor,
    SymbolSpan,
    _Chunk,
    _IndexedSource,
    _source_ref,
    _utc_now,
)
from agentsorch.knowledge.repository.lexical import LexicalChunkProjection
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    extract_sap_commerce_evidence,
    sap_commerce_declared_dependencies,
)
from agentsorch.knowledge.repository.sap_commerce_impex import (
    SAP_COMMERCE_IMPEX_METADATA_KEY,
    SapCommerceImpexHeaderEvidence,
    extract_sap_commerce_impex_units,
    render_sap_commerce_impex_unit,
)
from agentsorch.knowledge.repository.sap_commerce_items import (
    SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY,
    SapCommerceTypeSystemEvidence,
    extract_sap_commerce_type_system_units,
    render_sap_commerce_type_system_unit,
)
from agentsorch.knowledge.repository.sap_commerce_overlay import (
    SAP_COMMERCE_OVERLAY_METADATA_KEY,
    SapCommerceOverlayEvidence,
    extract_sap_commerce_overlay_evidence,
)
from agentsorch.knowledge.repository.sap_commerce_spring import (
    SAP_COMMERCE_SPRING_METADATA_KEY,
    SapCommerceSpringEvidence,
    extract_sap_commerce_spring_units,
    render_sap_commerce_spring_unit,
)


SAP_COMMERCE_METADATA_KEY = "sap_commerce"
SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS = (
    "local.properties",
    "*.jks",
    "*.p12",
    "*.pfx",
    "*.pem",
    "*.key",
    "*.keystore",
)
SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS = (
    "*.jar",
    "*.war",
    "*.ear",
    "*.class",
    "*.zip",
)


class SapCommerceRepositoryIndexer(DocumentRepositoryIndexer):
    """Add fail-closed SAP Commerce evidence to canonical repository knowledge."""

    def __init__(
        self,
        config: RepositoryIndexConfig | None = None,
        *,
        symbol_extractors: Mapping[str, SymbolExtractor] | None = None,
        document_extractors: Mapping[str, DocumentSourceExtractor] | None = None,
        document_policy: RepositoryDocumentIndexPolicy | None = None,
        clock: Callable[[], str] = _utc_now,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        resolved = config or RepositoryIndexConfig()
        safe_excludes = tuple(
            dict.fromkeys(
                (
                    *resolved.exclude_patterns,
                    *SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
                )
            )
        )
        super().__init__(
            replace(resolved, exclude_patterns=safe_excludes),
            symbol_extractors=symbol_extractors,
            document_extractors=document_extractors,
            document_policy=document_policy,
            clock=clock,
            timer=timer,
        )

    def _documents_for_source(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource:
        normalized = source.relative.casefold()
        if normalized.endswith("-items.xml"):
            promoted = self._documents_for_items(
                source,
                repository=repository,
                branch=branch,
                revision=revision,
                indexed_at=indexed_at,
            )
            if promoted is not None:
                return self._with_overlay(source, promoted)
        if normalized.endswith(".impex"):
            return self._with_overlay(
                source,
                self._documents_for_impex(
                    source,
                    repository=repository,
                    branch=branch,
                    revision=revision,
                    indexed_at=indexed_at,
                ),
            )
        if _is_spring_xml(source.relative):
            promoted = self._documents_for_spring(
                source,
                repository=repository,
                branch=branch,
                revision=revision,
                indexed_at=indexed_at,
            )
            if promoted is not None:
                return self._with_overlay(source, promoted)
        indexed = super()._documents_for_source(
            source,
            repository=repository,
            branch=branch,
            revision=revision,
            indexed_at=indexed_at,
        )
        return self._with_overlay(source, indexed)

    def _with_overlay(self, source: SafeSource, indexed: _IndexedSource) -> _IndexedSource:
        overlay = extract_sap_commerce_overlay_evidence(source.relative)
        if overlay is None or not indexed.documents:
            return indexed
        documents: list[KnowledgeDocument] = []
        for document in indexed.documents:
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_OVERLAY_METADATA_KEY] = overlay.to_mapping()
            documents.append(replace(document, metadata=metadata))
        return _IndexedSource(
            documents=tuple(documents),
            lexical_identifier_observations=indexed.lexical_identifier_observations,
        )

    def _documents_for_items(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource | None:
        units = extract_sap_commerce_type_system_units(source.content)
        if units is None or not units:
            return None

        source_ref = _source_ref(repository, source.relative)
        occurrences: Counter[tuple[str, str]] = Counter()
        documents: list[KnowledgeDocument] = []
        for unit in units:
            key = (unit.evidence.kind, unit.evidence.symbol_name)
            occurrence = occurrences[key]
            occurrences[key] += 1
            symbol = SymbolSpan(
                name=unit.evidence.symbol_name,
                symbol_type=f"sap-{unit.evidence.kind}",
                line_start=unit.line_start,
                line_end=unit.line_end,
            )
            chunk = _Chunk(
                discriminator=(
                    f"sap:items:{unit.evidence.kind}:{unit.evidence.symbol_name}:"
                    f"occurrence:{occurrence}"
                ),
                content=render_sap_commerce_type_system_unit(unit.evidence),
                line_start=unit.line_start,
                line_end=unit.line_end,
                symbols=(symbol,),
                strategy="sap-commerce-items",
            )
            document = super()._document(
                source,
                chunk,
                repository=repository,
                branch=branch,
                revision=revision,
                source_ref=source_ref,
                language="xml",
                knowledge_type="configuration",
                indexed_at=indexed_at,
                extractor=None,
                structure=None,
                lexical=None,
            )
            dependencies = tuple(
                dict.fromkeys(
                    (
                        *document.evidence.relations.dependencies,
                        *unit.evidence.referenced_types,
                    )
                )
            )
            evidence = replace(
                document.evidence,
                relations=replace(
                    document.evidence.relations,
                    dependencies=dependencies,
                ),
            )
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY] = unit.evidence.to_mapping()
            documents.append(
                replace(
                    document,
                    evidence=evidence,
                    metadata=metadata,
                    technical_role="model",
                )
            )
        return _IndexedSource(documents=tuple(documents), lexical_identifier_observations={})

    def _documents_for_impex(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource:
        units = extract_sap_commerce_impex_units(source.content)
        if not units:
            return _IndexedSource(documents=(), lexical_identifier_observations={})

        source_ref = _source_ref(repository, source.relative)
        occurrences: Counter[tuple[str, str]] = Counter()
        documents: list[KnowledgeDocument] = []
        for unit in units:
            key = (unit.evidence.operation, unit.evidence.item_type)
            occurrence = occurrences[key]
            occurrences[key] += 1
            symbol_values = [
                SymbolSpan(
                    name=unit.evidence.symbol_name,
                    symbol_type="sap-impex-header",
                    line_start=unit.line_start,
                    line_end=unit.line_end,
                )
            ]
            symbol_values.extend(
                SymbolSpan(
                    name=column_name,
                    symbol_type="sap-impex-column",
                    line_start=unit.line_start,
                    line_end=unit.line_end,
                )
                for column_name in dict.fromkeys(unit.evidence.column_names)
                if column_name
            )
            chunk = _Chunk(
                discriminator=(
                    f"sap:impex:{unit.evidence.operation}:{unit.evidence.item_type}:"
                    f"occurrence:{occurrence}"
                ),
                content=render_sap_commerce_impex_unit(unit.evidence),
                line_start=unit.line_start,
                line_end=unit.line_end,
                symbols=tuple(symbol_values),
                strategy="sap-commerce-impex",
            )
            document = super()._document(
                source,
                chunk,
                repository=repository,
                branch=branch,
                revision=revision,
                source_ref=source_ref,
                language="impex",
                knowledge_type="configuration",
                indexed_at=indexed_at,
                extractor=None,
                structure=None,
                lexical=None,
            )
            dependencies = tuple(
                dict.fromkeys(
                    (
                        *document.evidence.relations.dependencies,
                        *unit.evidence.referenced_classes,
                    )
                )
            )
            evidence = replace(
                document.evidence,
                relations=replace(
                    document.evidence.relations,
                    dependencies=dependencies,
                ),
            )
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_IMPEX_METADATA_KEY] = unit.evidence.to_mapping()
            documents.append(
                replace(
                    document,
                    evidence=evidence,
                    metadata=metadata,
                    technical_role="configuration",
                )
            )
        return _IndexedSource(documents=tuple(documents), lexical_identifier_observations={})

    def _documents_for_spring(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource | None:
        units = extract_sap_commerce_spring_units(source.content)
        if units is None or not units:
            return None

        source_ref = _source_ref(repository, source.relative)
        occurrences: Counter[tuple[str, str]] = Counter()
        documents: list[KnowledgeDocument] = []
        for unit in units:
            key = (unit.evidence.kind, unit.evidence.symbol_name)
            occurrence = occurrences[key]
            occurrences[key] += 1
            symbol = SymbolSpan(
                name=unit.evidence.symbol_name,
                symbol_type=f"sap-spring-{unit.evidence.kind}",
                line_start=unit.line_start,
                line_end=unit.line_end,
            )
            chunk = _Chunk(
                discriminator=(
                    f"sap:spring:{unit.evidence.kind}:{unit.evidence.symbol_name}:"
                    f"occurrence:{occurrence}"
                ),
                content=render_sap_commerce_spring_unit(unit.evidence),
                line_start=unit.line_start,
                line_end=unit.line_end,
                symbols=(symbol,),
                strategy="sap-commerce-spring",
            )
            document = super()._document(
                source,
                chunk,
                repository=repository,
                branch=branch,
                revision=revision,
                source_ref=source_ref,
                language="xml",
                knowledge_type="configuration",
                indexed_at=indexed_at,
                extractor=None,
                structure=None,
                lexical=None,
            )
            dependencies = tuple(
                dict.fromkeys(
                    (
                        *document.evidence.relations.dependencies,
                        *unit.evidence.referenced_beans,
                    )
                )
            )
            evidence = replace(
                document.evidence,
                relations=replace(
                    document.evidence.relations,
                    dependencies=dependencies,
                ),
            )
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_SPRING_METADATA_KEY] = unit.evidence.to_mapping()
            documents.append(
                replace(
                    document,
                    evidence=evidence,
                    metadata=metadata,
                    technical_role="configuration",
                )
            )
        return _IndexedSource(documents=tuple(documents), lexical_identifier_observations={})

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
    """Hydrate typed SAP Commerce topology evidence from canonical metadata."""

    raw = document.metadata.get(SAP_COMMERCE_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceEvidence.from_mapping(raw)


def sap_commerce_type_system_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceTypeSystemEvidence | None:
    """Hydrate one typed items semantic unit from canonical metadata."""

    raw = document.metadata.get(SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceTypeSystemEvidence.from_mapping(raw)


def sap_commerce_impex_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceImpexHeaderEvidence | None:
    """Hydrate one typed ImpEx header unit from canonical metadata."""

    raw = document.metadata.get(SAP_COMMERCE_IMPEX_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceImpexHeaderEvidence.from_mapping(raw)


def sap_commerce_spring_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceSpringEvidence | None:
    """Hydrate one typed Spring wiring unit from canonical metadata."""

    raw = document.metadata.get(SAP_COMMERCE_SPRING_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceSpringEvidence.from_mapping(raw)


def sap_commerce_overlay_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceOverlayEvidence | None:
    """Hydrate path-derived config/customize overlay evidence from canonical metadata."""

    raw = document.metadata.get(SAP_COMMERCE_OVERLAY_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceOverlayEvidence.from_mapping(raw)


def _is_spring_xml(relative: str) -> bool:
    filename = relative.rsplit("/", 1)[-1].casefold()
    return filename.endswith(".xml") and "spring" in filename
