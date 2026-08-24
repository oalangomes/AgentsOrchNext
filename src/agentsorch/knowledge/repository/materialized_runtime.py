"""Prepare canonical indexing runtimes from source-provider materializations."""

from __future__ import annotations

from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.html import HtmlStructuralExtractor
from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.index_operations import (
    RepositoryIndexRuntime,
    prepare_repository_index_runtime,
)
from agentsorch.knowledge.repository.index_policy import RepositoryIndexPolicy
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SapCommerceProductBaselineRepositoryIndexer,
    sap_commerce_product_baseline_config,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SAP_COMMERCE_PRODUCT_PROVIDER_ID,
    SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
)
from agentsorch.knowledge.repository.shell import ShellStructuralExtractor
from agentsorch.knowledge.repository.sources import MaterializedRepository
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def prepare_materialized_repository_index_runtime(
    materialized: MaterializedRepository,
) -> RepositoryIndexRuntime:
    """Construct the correct canonical runtime from provider-proven source identity."""

    if materialized.provider != SAP_COMMERCE_PRODUCT_PROVIDER_ID:
        return prepare_repository_index_runtime(
            materialized.workspace,
            repository=materialized.repository,
            branch=materialized.branch,
            revision=materialized.revision,
        )

    version = materialized.revision
    checksum = materialized.source_checksum
    if materialized.revision_scheme != SAP_COMMERCE_PRODUCT_REVISION_SCHEME:
        raise ValueError(
            "SAP Commerce product materialization requires "
            f"revision_scheme={SAP_COMMERCE_PRODUCT_REVISION_SCHEME!r}"
        )
    if version is None or not version.strip():
        raise ValueError("SAP Commerce product materialization requires a product version")
    if checksum is None or not checksum.startswith("sha256:"):
        raise ValueError("SAP Commerce product materialization requires a sha256 source checksum")
    if materialized.branch is not None:
        raise ValueError("SAP Commerce product materialization must not have a Git branch")

    snapshot_revision = f"{version}@{checksum}"
    config = sap_commerce_product_baseline_config(
        repository=materialized.repository,
        revision=snapshot_revision,
    )
    policy = RepositoryIndexPolicy(config=config)
    registry = default_structural_symbol_extractors()
    registry["shell"] = ShellStructuralExtractor()
    registry["html"] = HtmlStructuralExtractor()
    document_policy = RepositoryDocumentIndexPolicy()
    indexer = SapCommerceProductBaselineRepositoryIndexer(
        config,
        product_version=version,
        source_checksum=checksum,
        symbol_extractors=registry,
        document_policy=document_policy,
    )
    return RepositoryIndexRuntime(
        workspace=materialized.workspace,
        repository=materialized.repository,
        branch=None,
        revision=snapshot_revision,
        policy=policy,
        document_policy=document_policy,
        indexer=indexer,
        fingerprint=indexing_contract_fingerprint(indexer),
    )
