"""Full-corpus SAP Commerce indexer with deterministic cross-source resolution."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexResult,
    _IndexedSource,
    _diff_documents,
    _validate_document_uniqueness,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.sap_commerce_impex import extract_sap_commerce_impex_units
from agentsorch.knowledge.repository.sap_commerce_indexing import SapCommerceRepositoryIndexer
from agentsorch.knowledge.repository.sap_commerce_linking import (
    SAP_COMMERCE_PRELINK_METADATA_KEY,
    link_sap_commerce_documents,
    observe_impex_reference_hashes,
)


class LinkedSapCommerceRepositoryIndexer(SapCommerceRepositoryIndexer):
    """Resolve exact SAP links after complete source extraction and before diffing."""

    def _documents_for_impex(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource:
        indexed = super()._documents_for_impex(
            source,
            repository=repository,
            branch=branch,
            revision=revision,
            indexed_at=indexed_at,
        )
        if not indexed.documents:
            return indexed
        units = extract_sap_commerce_impex_units(source.content)
        observations = observe_impex_reference_hashes(source.content, units)
        if not observations:
            return indexed
        documents: list[KnowledgeDocument] = []
        for document in indexed.documents:
            observed = observations.get(document.line_start, ())
            if not observed:
                documents.append(document)
                continue
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_PRELINK_METADATA_KEY] = [
                item.to_mapping() for item in observed
            ]
            documents.append(replace(document, metadata=metadata))
        return _IndexedSource(
            documents=tuple(documents),
            lexical_identifier_observations=indexed.lexical_identifier_observations,
        )

    def index(
        self,
        workspace: Path,
        *,
        previous_documents: Iterable[KnowledgeDocument] = (),
    ) -> RepositoryIndexResult:
        previous = tuple(previous_documents)
        base = super().index(workspace, previous_documents=())
        linked_documents = link_sap_commerce_documents(base.documents)

        foreign = sorted(
            {item.repository for item in previous if item.repository != base.repository}
        )
        if foreign:
            raise ValueError(f"previous documents belong to another repository: {foreign}")
        _validate_document_uniqueness(
            previous,
            repository=base.repository,
            corpus="previous",
        )
        _validate_document_uniqueness(
            linked_documents,
            repository=base.repository,
            corpus="current",
        )
        changes = _diff_documents(
            linked_documents,
            previous,
            removal_detection_complete=base.changes.removal_detection_complete,
        )
        telemetry = replace(
            base.telemetry,
            added=len(changes.added),
            updated=len(changes.updated),
            removed=len(changes.removed),
            unchanged=len(changes.unchanged),
            removal_detection_complete=changes.removal_detection_complete,
        )
        return replace(
            base,
            documents=linked_documents,
            changes=changes,
            telemetry=telemetry,
        )

    def requires_full_scan_for_paths(
        self,
        changed_paths: Sequence[str],
        removed_paths: Sequence[str],
    ) -> bool:
        """Any source change can alter exact links in otherwise unchanged documents."""

        return bool(changed_paths or removed_paths)
