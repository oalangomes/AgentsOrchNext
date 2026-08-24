"""Derived cross-corpus projection for one SAP Commerce project runtime view."""

from __future__ import annotations

from collections.abc import Iterable

from agentsorch.knowledge.repository.indexing import KnowledgeDocument
from agentsorch.knowledge.repository.sap_commerce_linking import link_sap_commerce_documents
from agentsorch.knowledge.repository.sap_commerce_runtime_view import (
    SapCommerceProjectRuntimeView,
    SapCommerceRuntimeViewError,
    select_sap_commerce_runtime_documents,
)


def project_sap_commerce_runtime_documents(
    view: SapCommerceProjectRuntimeView,
    project_documents: Iterable[KnowledgeDocument],
    product_documents: Iterable[KnowledgeDocument],
    *,
    require_complete: bool = True,
) -> tuple[KnowledgeDocument, ...]:
    """Select and relink one runtime scope without mutating persisted corpora.

    Project and product indexes are intentionally linked separately at persistence
    time. The runtime projection recomputes exact-unique links over the combined
    effective scope so previously unresolved custom references may resolve against
    the matching shared SAP product baseline. The returned documents are derived
    in-memory projections; callers must not persist them back into either source
    repository projection as canonical source documents.
    """

    if require_complete and not view.complete:
        raise SapCommerceRuntimeViewError(
            "SAP Commerce runtime view is incomplete and cannot be used as an authoritative scope"
        )
    selected = select_sap_commerce_runtime_documents(
        view,
        project_documents,
        product_documents,
    )
    return link_sap_commerce_documents(selected)
