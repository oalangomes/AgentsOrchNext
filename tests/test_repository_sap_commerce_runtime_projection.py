from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.materialized_runtime import (
    prepare_materialized_repository_index_runtime,
)
from agentsorch.knowledge.repository.sap_commerce_linking import links_from_document
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SapCommerceProductBaselineSourceProvider,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_projection import (
    project_sap_commerce_runtime_documents,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_view import (
    build_sap_commerce_project_runtime_view,
)
from agentsorch.knowledge.repository.sources import RepositorySourceRequest


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_runtime_projection_resolves_custom_type_and_extension_against_baseline(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    product = tmp_path / "product"
    custom = project / "hybris" / "bin" / "custom" / "acme" / "customcore"
    commerce = (
        product
        / "hybris"
        / "bin"
        / "modules"
        / "commerce-services"
        / "commerceservices"
    )

    _write(
        project / "manifest.json",
        """{
  "commerceSuiteVersion": "2211.5",
  "useConfig": {"extensions": {"location": "hybris/config/cloudextensions.xml"}}
}
""",
    )
    _write(
        project / "hybris" / "config" / "cloudextensions.xml",
        """<hybrisconfig><extensions>
  <path dir="${HYBRIS_BIN_DIR}" autoload="false"/>
  <extension name="customcore"/>
</extensions></hybrisconfig>
""",
    )
    _write(
        custom / "extensioninfo.xml",
        """<extensioninfo><extension name="customcore">
  <requires-extension name="commerceservices"/>
</extension></extensioninfo>
""",
    )
    _write(
        custom / "resources" / "customcore-items.xml",
        """<items><itemtypes>
  <itemtype code="CustomProduct" extends="Product"/>
</itemtypes></items>
""",
    )

    _write(
        product / "hybris" / "bin" / "platform" / "resources" / "platform.properties",
        "platform.setting=true\n",
    )
    _write(
        commerce / "extensioninfo.xml",
        """<extensioninfo><extension name="commerceservices"/></extensioninfo>\n""",
    )
    _write(
        commerce / "resources" / "commerceservices-items.xml",
        """<items><itemtypes>
  <itemtype code="Product"/>
</itemtypes></items>
""",
    )

    project_runtime = prepare_repository_index_runtime(
        project,
        repository="acme/project",
        branch="main",
        revision="project-rev",
    )
    project_documents = project_runtime.indexer.index(project).documents
    custom_product_before = next(
        item for item in project_documents if item.symbols == ("CustomProduct",)
    )
    custom_extension_before = next(
        item
        for item in project_documents
        if item.path.endswith("customcore/extensioninfo.xml")
    )
    assert not any(
        link.kind == "sap-type-reference" and link.target_symbol == "Product"
        for link in links_from_document(custom_product_before)
    )
    assert not any(
        link.kind == "extension-dependency" and link.target_symbol == "commerceservices"
        for link in links_from_document(custom_extension_before)
    )

    provider = SapCommerceProductBaselineSourceProvider()
    with provider.materialize(
        RepositorySourceRequest(source=product, revision="2211.5")
    ) as materialized:
        product_runtime = prepare_materialized_repository_index_runtime(materialized)
        product_documents = product_runtime.indexer.index(product).documents

    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)
    assert view.complete is True
    assert view.effective_extensions == ("customcore", "commerceservices")

    projected = project_sap_commerce_runtime_documents(
        view,
        project_documents,
        product_documents,
    )
    custom_product_after = next(
        item for item in projected if item.symbols == ("CustomProduct",)
    )
    custom_extension_after = next(
        item for item in projected if item.path.endswith("customcore/extensioninfo.xml")
    )

    product_link = next(
        link
        for link in links_from_document(custom_product_after)
        if link.kind == "sap-type-reference" and link.target_symbol == "Product"
    )
    assert product_link.target_path.endswith("commerceservices-items.xml")
    assert product_link.target_document_id is not None

    extension_link = next(
        link
        for link in links_from_document(custom_extension_after)
        if link.kind == "extension-dependency" and link.target_symbol == "commerceservices"
    )
    assert extension_link.target_path.endswith("commerceservices/extensioninfo.xml")
    assert extension_link.target_source_ref != custom_extension_after.source_ref
