from __future__ import annotations

from dataclasses import dataclass

from agentsorch.knowledge.repository.indexing import KnowledgeDocument, KnowledgeProvenance
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    SapCommerceExtensionEvidence,
    SapCommerceExtensionPathEvidence,
    SapCommerceExtensionSetEvidence,
    SapCommerceProjectManifestEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SAP_COMMERCE_PRODUCT_BASELINE_METADATA_KEY,
    SapCommerceProductBaselineEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_view_operations import (
    materialize_sap_commerce_project_runtime_view,
)


_CHECKSUM = "sha256:" + "a" * 64


@dataclass(frozen=True)
class _Snapshot:
    revision: str


class _Store:
    def __init__(self, values: dict[str, tuple[KnowledgeDocument, ...]]) -> None:
        self.values = values
        self.snapshot_calls: list[str] = []
        self.document_calls: list[str] = []

    def load_snapshot(self, repository: str) -> _Snapshot:
        self.snapshot_calls.append(repository)
        return _Snapshot(revision=f"snapshot:{repository}")

    def load_documents(self, repository: str) -> tuple[KnowledgeDocument, ...]:
        self.document_calls.append(repository)
        return self.values[repository]


def _document(
    *,
    repository: str,
    path: str,
    metadata: dict[str, object] | None = None,
    revision: str = "rev",
) -> KnowledgeDocument:
    source_ref = f"repository://{repository}/{path}"
    return KnowledgeDocument(
        id=f"{repository}:{path}",
        source_type="repository_source",
        source_ref=source_ref,
        chunk_ref=f"{source_ref}#1-1",
        repository=repository,
        branch=None,
        revision=revision,
        path=path,
        filename=path.rsplit("/", 1)[-1],
        language=None,
        knowledge_type="configuration",
        technical_role=None,
        symbols=(),
        symbol_types=(),
        content="fixture\n",
        line_start=1,
        line_end=1,
        checksum=_CHECKSUM,
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=f"{source_ref}#1-1",
            repository=repository,
            revision=revision,
            path=path,
            line_start=1,
            line_end=1,
            source_checksum=_CHECKSUM,
        ),
        metadata=dict(metadata or {}),
        indexed_at="2026-08-24T20:00:00+00:00",
        corpus_purpose="mixed",
        source_origin="mirrored" if repository.startswith("sap-commerce/") else "authored",
    )


def _sap_metadata(evidence: SapCommerceEvidence) -> dict[str, object]:
    return {"sap_commerce": evidence.to_mapping()}


def _product_metadata(extension: str, *, tree: str = "modules") -> dict[str, object]:
    return {
        SAP_COMMERCE_PRODUCT_BASELINE_METADATA_KEY: SapCommerceProductBaselineEvidence(
            product_version="2211.5",
            revision_scheme="sap-commerce-version",
            source_checksum=_CHECKSUM,
            distribution_kind="bundled-module" if tree == "modules" else "platform",
            product_tree=tree,
            module_group="commerce-services" if tree == "modules" else None,
            extension=extension,
        ).to_mapping()
    }


def test_materializer_composes_project_and_separate_product_stores() -> None:
    project_repository = "acme/project"
    product_repository = "sap-commerce/2211.5"
    project_documents = (
        _document(
            repository=project_repository,
            path="manifest.json",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    project_manifest=SapCommerceProjectManifestEvidence(
                        commerce_suite_version="2211.5",
                        extension_config_location="hybris/config/cloudextensions.xml",
                    )
                )
            ),
        ),
        _document(
            repository=project_repository,
            path="hybris/config/cloudextensions.xml",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    extension_set=SapCommerceExtensionSetEvidence(
                        profile="cloud",
                        paths=(
                            SapCommerceExtensionPathEvidence(
                                directory="${HYBRIS_BIN_DIR}",
                                autoload=False,
                            ),
                        ),
                        extensions=("customfacades",),
                    )
                )
            ),
        ),
        _document(
            repository=project_repository,
            path="hybris/bin/custom/acme/customfacades/extensioninfo.xml",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    extension=SapCommerceExtensionEvidence(
                        name="customfacades",
                        distribution_kind="custom",
                        requires_extensions=("commercefacades",),
                    )
                )
            ),
        ),
        _document(
            repository=project_repository,
            path="hybris/bin/custom/acme/customfacades/src/Facade.java",
        ),
    )
    commerce_path = (
        "hybris/bin/modules/commerce-services/commercefacades/extensioninfo.xml"
    )
    commerce_metadata = _sap_metadata(
        SapCommerceEvidence(
            extension=SapCommerceExtensionEvidence(
                name="commercefacades",
                distribution_kind="unknown",
            )
        )
    )
    commerce_metadata.update(_product_metadata("commercefacades"))
    platform_metadata = _product_metadata("platform", tree="platform")
    product_documents = (
        _document(
            repository=product_repository,
            path=commerce_path,
            metadata=commerce_metadata,
            revision="2211.5@" + _CHECKSUM,
        ),
        _document(
            repository=product_repository,
            path="hybris/bin/platform/resources/platform.properties",
            metadata=platform_metadata,
            revision="2211.5@" + _CHECKSUM,
        ),
    )

    project_store = _Store({project_repository: project_documents})
    product_store = _Store({product_repository: product_documents})

    materialized = materialize_sap_commerce_project_runtime_view(
        project_store,
        project_repository=project_repository,
        product_store=product_store,
    )

    assert materialized.view.complete is True
    assert materialized.view.effective_extensions == ("customfacades", "commercefacades")
    assert {item.repository for item in materialized.documents} == {
        project_repository,
        product_repository,
    }
    assert project_store.snapshot_calls == [project_repository]
    assert project_store.document_calls == [project_repository]
    assert product_store.snapshot_calls == [product_repository]
    assert product_store.document_calls == [product_repository]
    assert materialized.project_snapshot_revision == f"snapshot:{project_repository}"
    assert materialized.product_snapshot_revision == f"snapshot:{product_repository}"


def test_materializer_allows_explicit_product_repository_override() -> None:
    project_repository = "acme/project"
    product_repository = "shared/sap-2211"
    project_documents = (
        _document(
            repository=project_repository,
            path="manifest.json",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    project_manifest=SapCommerceProjectManifestEvidence(
                        commerce_suite_version="2211.5",
                        extension_config_location="hybris/config/cloudextensions.xml",
                    )
                )
            ),
        ),
        _document(
            repository=project_repository,
            path="hybris/config/cloudextensions.xml",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    extension_set=SapCommerceExtensionSetEvidence(
                        profile="cloud",
                        extensions=("customfacades",),
                    )
                )
            ),
        ),
        _document(
            repository=project_repository,
            path="hybris/bin/custom/acme/customfacades/extensioninfo.xml",
            metadata=_sap_metadata(
                SapCommerceEvidence(
                    extension=SapCommerceExtensionEvidence(
                        name="customfacades",
                        distribution_kind="custom",
                    )
                )
            ),
        ),
    )
    product_documents = (
        _document(
            repository=product_repository,
            path="hybris/bin/platform/resources/platform.properties",
            metadata=_product_metadata("platform", tree="platform"),
            revision="2211.5@" + _CHECKSUM,
        ),
    )
    store = _Store(
        {
            project_repository: project_documents,
            product_repository: product_documents,
        }
    )

    materialized = materialize_sap_commerce_project_runtime_view(
        store,
        project_repository=project_repository,
        product_repository=product_repository,
    )

    assert materialized.view.product_baseline_repository == product_repository
    assert store.snapshot_calls == [project_repository, product_repository]
