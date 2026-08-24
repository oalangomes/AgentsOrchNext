"""Operational materialization of SAP Commerce runtime views from persisted corpora."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from agentsorch.knowledge.repository.indexing import KnowledgeDocument
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    sap_commerce_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_projection import (
    project_sap_commerce_runtime_documents,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_view import (
    SapCommerceProjectRuntimeView,
    SapCommerceRuntimeViewError,
    build_sap_commerce_project_runtime_view,
)


class RuntimeViewSnapshot(Protocol):
    revision: str


class RuntimeViewDocumentStore(Protocol):
    """Minimal persisted-corpus seam used by the runtime-view materializer."""

    def load_snapshot(self, repository: str) -> RuntimeViewSnapshot: ...

    def load_documents(self, repository: str) -> tuple[KnowledgeDocument, ...]: ...


@dataclass(frozen=True)
class SapCommerceRuntimeViewMaterialization:
    """One resolved view plus derived cross-corpus runtime document projections."""

    view: SapCommerceProjectRuntimeView
    documents: tuple[KnowledgeDocument, ...]
    project_snapshot_revision: str
    product_snapshot_revision: str

    def to_mapping(self) -> dict[str, object]:
        return {
            "view": self.view.to_mapping(),
            "snapshots": {
                "project_revision": self.project_snapshot_revision,
                "product_revision": self.product_snapshot_revision,
            },
            "document_scope": {
                "count": len(self.documents),
                "repositories": sorted({item.repository for item in self.documents}),
                "cross_corpus_relinked": True,
            },
        }


def materialize_sap_commerce_project_runtime_view(
    project_store: RuntimeViewDocumentStore,
    *,
    project_repository: str,
    product_store: RuntimeViewDocumentStore | None = None,
    product_repository: str | None = None,
    profile: str | None = None,
    require_complete: bool = True,
) -> SapCommerceRuntimeViewMaterialization:
    """Load ready canonical snapshots and resolve a project-specific runtime view.

    ``product_store`` may point at another Solr collection. This keeps project and
    shared SAP product projections independent while still allowing one derived
    runtime scope to compose both corpora. Cross-corpus links are recomputed only
    in the returned derived projection; source repository snapshots are unchanged.
    """

    if not project_repository.strip():
        raise SapCommerceRuntimeViewError("project repository must not be empty")
    project_snapshot = project_store.load_snapshot(project_repository)
    project_documents = project_store.load_documents(project_repository)
    product_version = _project_product_version(project_documents)

    baseline_repository = (
        product_repository.strip()
        if product_repository is not None and product_repository.strip()
        else f"sap-commerce/{product_version}"
    )
    resolved_product_store = product_store or project_store
    product_snapshot = resolved_product_store.load_snapshot(baseline_repository)
    product_documents = resolved_product_store.load_documents(baseline_repository)

    view = build_sap_commerce_project_runtime_view(
        project_documents,
        product_documents,
        profile=profile,
    )
    if view.product_baseline_repository != baseline_repository:
        raise SapCommerceRuntimeViewError(
            "materialized product repository does not match the runtime-view baseline"
        )
    projected = project_sap_commerce_runtime_documents(
        view,
        project_documents,
        product_documents,
        require_complete=require_complete,
    )
    return SapCommerceRuntimeViewMaterialization(
        view=view,
        documents=projected,
        project_snapshot_revision=project_snapshot.revision,
        product_snapshot_revision=product_snapshot.revision,
    )


def _project_product_version(documents: Iterable[KnowledgeDocument]) -> str:
    observations: dict[str, str] = {}
    for document in documents:
        evidence = sap_commerce_evidence_from_document(document)
        if evidence is None or evidence.project_manifest is None:
            continue
        observations.setdefault(
            document.source_ref,
            evidence.project_manifest.commerce_suite_version,
        )
    versions = set(observations.values())
    if not versions:
        raise SapCommerceRuntimeViewError(
            "SAP Commerce project corpus does not contain a project manifest"
        )
    if len(versions) != 1 or len(observations) != 1:
        raise SapCommerceRuntimeViewError(
            "SAP Commerce project corpus does not identify exactly one product version"
        )
    return next(iter(versions))
