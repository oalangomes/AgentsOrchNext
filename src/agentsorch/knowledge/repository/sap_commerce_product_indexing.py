"""Canonical indexing for a versioned SAP Commerce product baseline.

A product baseline is a shared, mirrored corpus with source identity independent
from project Git. Product metadata is attached after source-local SAP extraction
and full-corpus linking so the existing items/Spring/ImpEx semantics remain the
same while provenance clearly identifies platform/module/product-tree sources.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from agentsorch.knowledge.repository.document_extractors import DocumentSourceExtractor
from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    KnowledgeDocument,
    RepositoryIndexConfig,
    RepositoryIndexResult,
    SymbolExtractor,
    _diff_documents,
    _utc_now,
    _validate_document_uniqueness,
)
from agentsorch.knowledge.repository.sap_commerce_linked_indexing import (
    LinkedSapCommerceRepositoryIndexer,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
    SAP_COMMERCE_PRODUCT_SOURCE_PATTERNS,
)


SAP_COMMERCE_PRODUCT_BASELINE_METADATA_KEY = "sap_commerce_product_baseline"

_PRODUCT_EXCLUDE_PATTERNS = (
    "hybris/bin/custom",
    "hybris/bin/custom/**",
)
_PRODUCT_MAX_FILES = 100_000
_PRODUCT_MAX_FILE_BYTES = 10_000_000
_PRODUCT_MAX_TOTAL_BYTES = 1_000_000_000


@dataclass(frozen=True)
class SapCommerceProductBaselineEvidence:
    """Path-proven product-distribution identity for one canonical document."""

    product_version: str
    revision_scheme: str
    source_checksum: str
    distribution_kind: str
    product_tree: str
    module_group: str | None = None
    extension: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "product_version": self.product_version,
            "revision_scheme": self.revision_scheme,
            "source_checksum": self.source_checksum,
            "distribution_kind": self.distribution_kind,
            "product_tree": self.product_tree,
            "module_group": self.module_group,
            "extension": self.extension,
        }

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, object],
    ) -> SapCommerceProductBaselineEvidence:
        return cls(
            product_version=str(value.get("product_version", "")),
            revision_scheme=str(value.get("revision_scheme", "")),
            source_checksum=str(value.get("source_checksum", "")),
            distribution_kind=str(value.get("distribution_kind", "unknown")),
            product_tree=str(value.get("product_tree", "unknown")),
            module_group=_optional_string(value.get("module_group")),
            extension=_optional_string(value.get("extension")),
        )


class SapCommerceProductBaselineRepositoryIndexer(LinkedSapCommerceRepositoryIndexer):
    """Index only the mirrored SAP product corpus for one explicit product version."""

    def __init__(
        self,
        config: RepositoryIndexConfig,
        *,
        product_version: str,
        source_checksum: str,
        symbol_extractors: Mapping[str, SymbolExtractor] | None = None,
        document_extractors: Mapping[str, DocumentSourceExtractor] | None = None,
        document_policy: RepositoryDocumentIndexPolicy | None = None,
        clock: Callable[[], str] = _utc_now,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        if not product_version.strip():
            raise ValueError("SAP Commerce product_version must not be empty")
        if not source_checksum.startswith("sha256:"):
            raise ValueError("SAP Commerce product source_checksum must be sha256")
        exclude_patterns = tuple(
            dict.fromkeys((*config.exclude_patterns, *_PRODUCT_EXCLUDE_PATTERNS))
        )
        baseline_config = replace(
            config,
            include_patterns=SAP_COMMERCE_PRODUCT_SOURCE_PATTERNS,
            exclude_patterns=exclude_patterns,
            default_corpus_purpose="mixed",
            default_source_origin="mirrored",
            max_files=max(config.max_files, _PRODUCT_MAX_FILES),
            max_file_bytes=max(config.max_file_bytes, _PRODUCT_MAX_FILE_BYTES),
            max_total_bytes=max(config.max_total_bytes, _PRODUCT_MAX_TOTAL_BYTES),
        )
        super().__init__(
            baseline_config,
            symbol_extractors=symbol_extractors,
            document_extractors=document_extractors,
            document_policy=document_policy,
            clock=clock,
            timer=timer,
        )
        self.product_version = product_version.strip()
        self.product_source_checksum = source_checksum

    def index(
        self,
        workspace: Path,
        *,
        previous_documents: Iterable[KnowledgeDocument] = (),
    ) -> RepositoryIndexResult:
        previous = tuple(previous_documents)
        base = super().index(workspace, previous_documents=())
        _require_complete_product_scan(base)
        documents = tuple(self._attach_product_evidence(item) for item in base.documents)

        foreign = sorted(
            {item.repository for item in previous if item.repository != base.repository}
        )
        if foreign:
            raise ValueError(f"previous documents belong to another repository: {foreign}")
        _validate_document_uniqueness(previous, repository=base.repository, corpus="previous")
        _validate_document_uniqueness(documents, repository=base.repository, corpus="current")
        changes = _diff_documents(
            documents,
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
        return replace(base, documents=documents, changes=changes, telemetry=telemetry)

    def _attach_product_evidence(self, document: KnowledgeDocument) -> KnowledgeDocument:
        observed = extract_sap_commerce_product_baseline_evidence(
            document.path,
            product_version=self.product_version,
            source_checksum=self.product_source_checksum,
        )
        if observed is None:
            return document
        metadata = dict(document.metadata)
        metadata[SAP_COMMERCE_PRODUCT_BASELINE_METADATA_KEY] = observed.to_mapping()
        return replace(
            document,
            metadata=metadata,
            corpus_purpose="mixed",
            source_origin="mirrored",
        )


def product_baseline_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceProductBaselineEvidence | None:
    raw = document.metadata.get(SAP_COMMERCE_PRODUCT_BASELINE_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    return SapCommerceProductBaselineEvidence.from_mapping(raw)


def extract_sap_commerce_product_baseline_evidence(
    path: str,
    *,
    product_version: str,
    source_checksum: str,
) -> SapCommerceProductBaselineEvidence | None:
    """Classify only path facts proven by a materialized SAP product distribution."""

    parts = PurePosixPath(path).parts
    lowered = tuple(item.casefold() for item in parts)
    if len(parts) < 3 or lowered[0:2] != ("hybris", "bin"):
        return None
    tree = parts[2]
    normalized_tree = tree.casefold()
    if normalized_tree == "custom":
        return None

    distribution_kind = "product-extension-tree"
    module_group: str | None = None
    extension: str | None = None
    if normalized_tree == "platform":
        distribution_kind = "platform"
        extension = "platform"
    elif normalized_tree == "modules":
        if len(parts) < 5:
            return None
        distribution_kind = "bundled-module"
        module_group = parts[3]
        extension = parts[4]
    elif len(parts) >= 4:
        extension = parts[3]

    return SapCommerceProductBaselineEvidence(
        product_version=product_version,
        revision_scheme=SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
        source_checksum=source_checksum,
        distribution_kind=distribution_kind,
        product_tree=tree,
        module_group=module_group,
        extension=extension,
    )


def sap_commerce_product_baseline_config(
    *,
    repository: str,
    revision: str,
) -> RepositoryIndexConfig:
    """Return bounded baseline defaults without depending on project-local policy."""

    return RepositoryIndexConfig(
        repository=repository,
        branch=None,
        revision=revision,
        include_patterns=SAP_COMMERCE_PRODUCT_SOURCE_PATTERNS,
        exclude_patterns=tuple(
            dict.fromkeys((*DEFAULT_EXCLUDE_PATTERNS, *_PRODUCT_EXCLUDE_PATTERNS))
        ),
        default_corpus_purpose="mixed",
        default_source_origin="mirrored",
        max_files=_PRODUCT_MAX_FILES,
        max_file_bytes=_PRODUCT_MAX_FILE_BYTES,
        max_total_bytes=_PRODUCT_MAX_TOTAL_BYTES,
    )


def _require_complete_product_scan(result: RepositoryIndexResult) -> None:
    telemetry = result.telemetry
    if (
        not telemetry.scan_truncated
        and telemetry.scan_traversal_complete
        and result.changes.removal_detection_complete
    ):
        return
    reasons = tuple(
        dict.fromkeys(
            (*telemetry.truncation_reasons, *telemetry.removal_detection_blockers)
        )
    )
    rendered = ", ".join(reasons) if reasons else "incomplete traversal"
    raise ValueError(f"SAP Commerce product baseline scan is incomplete: {rendered}")


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None
