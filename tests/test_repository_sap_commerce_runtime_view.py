from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.materialized_runtime import (
    prepare_materialized_repository_index_runtime,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SapCommerceProductBaselineSourceProvider,
)
from agentsorch.knowledge.repository.sap_commerce_runtime_view import (
    SAP_COMMERCE_RUNTIME_VIEW_VERSION,
    SapCommerceRuntimeViewError,
    build_sap_commerce_project_runtime_view,
    select_sap_commerce_runtime_documents,
)
from agentsorch.knowledge.repository.sources import RepositorySourceRequest


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _extension(root: Path, name: str, *, requires: tuple[str, ...] = ()) -> None:
    dependencies = "\n".join(
        f'    <requires-extension name="{dependency}"/>' for dependency in requires
    )
    _write(
        root / "extensioninfo.xml",
        f"""<extensioninfo><extension name="{name}">
{dependencies}
</extension></extensioninfo>
""",
    )
    _write(
        root / "src" / f"{name.title().replace('-', '')}.java",
        f"public class {name.title().replace('-', '')} {{}}\n",
    )


def _project(
    root: Path,
    *,
    version: str = "2211.5",
    cloud_extensions: tuple[str, ...] = ("customfacades", "commercefacades"),
    autoload: str = "false",
    duplicate_product_extension: bool = False,
) -> None:
    _write(
        root / "manifest.json",
        f"""{{
  "commerceSuiteVersion": "{version}",
  "solrVersion": "8.11",
  "extensionPacks": [{{"name": "hybris-b2ctelco-suite", "version": "2302.0"}}],
  "useConfig": {{"extensions": {{"location": "hybris/config/cloudextensions.xml"}}}}
}}
""",
    )
    cloud_rows = "\n".join(
        f'    <extension name="{name}"/>' for name in cloud_extensions
    )
    _write(
        root / "hybris" / "config" / "cloudextensions.xml",
        f"""<hybrisconfig><extensions>
    <path dir="${{HYBRIS_BIN_DIR}}" autoload="{autoload}"/>
{cloud_rows}
</extensions></hybrisconfig>
""",
    )
    _write(
        root / "hybris" / "config" / "localextensions.xml",
        """<hybrisconfig><extensions>
    <path dir="${HYBRIS_BIN_DIR}" autoload="false"/>
    <extension name="localonly"/>
</extensions></hybrisconfig>
""",
    )
    custom = root / "hybris" / "bin" / "custom" / "acme"
    _extension(
        custom / "customfacades",
        "customfacades",
        requires=("customcore", "commercefacades"),
    )
    _extension(custom / "customcore", "customcore", requires=("commerceservices",))
    _extension(custom / "localonly", "localonly")
    if duplicate_product_extension:
        _extension(custom / "commercefacades", "commercefacades")


def _product(root: Path) -> None:
    _write(
        root / "hybris" / "bin" / "platform" / "resources" / "platform.properties",
        "platform.setting=true\n",
    )
    modules = root / "hybris" / "bin" / "modules" / "commerce-services"
    _extension(
        modules / "commercefacades",
        "commercefacades",
        requires=("commerceservices",),
    )
    _extension(
        modules / "commerceservices",
        "commerceservices",
        requires=("basecommerce",),
    )
    _extension(modules / "unrelated", "unrelated")
    _extension(root / "hybris" / "bin" / "ext-commerce" / "basecommerce", "basecommerce")


def _documents(
    tmp_path: Path,
    *,
    project_version: str = "2211.5",
    cloud_extensions: tuple[str, ...] = ("customfacades", "commercefacades"),
    autoload: str = "false",
    duplicate_product_extension: bool = False,
):
    project = tmp_path / "project"
    product = tmp_path / "product"
    _project(
        project,
        version=project_version,
        cloud_extensions=cloud_extensions,
        autoload=autoload,
        duplicate_product_extension=duplicate_product_extension,
    )
    _product(product)

    project_runtime = prepare_repository_index_runtime(
        project,
        repository="acme/project",
        branch="main",
        revision="project-rev",
    )
    project_result = project_runtime.indexer.index(project)

    provider = SapCommerceProductBaselineSourceProvider()
    with provider.materialize(
        RepositorySourceRequest(source=product, revision="2211.5")
    ) as materialized:
        product_runtime = prepare_materialized_repository_index_runtime(materialized)
        product_result = product_runtime.indexer.index(product)

    return project_result.documents, product_result.documents


def test_runtime_view_resolves_cloud_direct_and_transitive_extension_closure(
    tmp_path: Path,
) -> None:
    project_documents, product_documents = _documents(tmp_path)

    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)

    assert view.version == SAP_COMMERCE_RUNTIME_VIEW_VERSION == "1"
    assert view.profile == "cloud"
    assert view.project_repository == "acme/project"
    assert view.product_version == "2211.5"
    assert view.product_baseline_repository == "sap-commerce/2211.5"
    assert view.direct_extensions == ("customfacades", "commercefacades")
    assert view.effective_extensions == (
        "customfacades",
        "commercefacades",
        "customcore",
        "commerceservices",
        "basecommerce",
    )
    assert view.complete is True
    assert view.issues == ()
    assert [item.name for item in view.foundations] == ["sap-commerce-platform"]
    assert view.declared_extension_packs[0].name == "hybris-b2ctelco-suite"
    assert view.declared_extension_packs[0].version == "2302.0"

    members = {item.name: item for item in view.members}
    assert members["customfacades"].activation == "direct"
    assert members["customfacades"].source_kind == "project"
    assert members["customcore"].activation == "transitive"
    assert members["customcore"].introduced_by == ("customfacades",)
    assert members["commercefacades"].source_kind == "product-baseline"
    assert members["commerceservices"].introduced_by == (
        "commercefacades",
        "customcore",
    )
    assert members["basecommerce"].distribution_kind == "product-extension-tree"


def test_runtime_view_selects_existing_canonical_scope_without_copying_corpora(
    tmp_path: Path,
) -> None:
    project_documents, product_documents = _documents(tmp_path)
    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)

    selected = select_sap_commerce_runtime_documents(
        view,
        project_documents,
        product_documents,
    )
    paths = {item.path for item in selected}

    assert "manifest.json" in paths
    assert "hybris/config/cloudextensions.xml" in paths
    assert "hybris/config/localextensions.xml" not in paths
    assert any("/customfacades/" in f"/{path}/" for path in paths)
    assert any("/customcore/" in f"/{path}/" for path in paths)
    assert any("/commercefacades/" in f"/{path}/" for path in paths)
    assert any("/commerceservices/" in f"/{path}/" for path in paths)
    assert any("/basecommerce/" in f"/{path}/" for path in paths)
    assert any(path.startswith("hybris/bin/platform/") for path in paths)
    assert not any("/localonly/" in f"/{path}/" for path in paths)
    assert not any("/unrelated/" in f"/{path}/" for path in paths)
    assert view.selected_document_count == len(selected)
    assert dict(view.selected_document_counts)["acme/project"] > 0
    assert dict(view.selected_document_counts)["sap-commerce/2211.5"] > 0


def test_runtime_view_profile_override_uses_local_extension_set(tmp_path: Path) -> None:
    project_documents, product_documents = _documents(tmp_path)

    view = build_sap_commerce_project_runtime_view(
        project_documents,
        product_documents,
        profile="local",
    )

    assert view.profile == "local"
    assert view.direct_extensions == ("localonly",)
    assert view.effective_extensions == ("localonly",)
    assert view.complete is True
    assert "localextensions.xml" in view.extension_config_path


def test_runtime_view_keeps_unresolved_extension_explicit(tmp_path: Path) -> None:
    project_documents, product_documents = _documents(
        tmp_path,
        cloud_extensions=("customfacades", "missingextension"),
    )

    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)

    assert view.complete is False
    assert "missingextension" not in view.effective_extensions
    assert any(
        issue.kind == "unresolved-extension" and issue.subject == "missingextension"
        for issue in view.issues
    )


def test_runtime_view_rejects_ambiguous_extension_identity(tmp_path: Path) -> None:
    project_documents, product_documents = _documents(
        tmp_path,
        duplicate_product_extension=True,
    )

    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)

    assert view.complete is False
    assert "commercefacades" not in view.effective_extensions
    ambiguous = next(
        issue
        for issue in view.issues
        if issue.kind == "ambiguous-extension" and issue.subject == "commercefacades"
    )
    assert len(ambiguous.candidates) == 2


def test_runtime_view_marks_autoload_path_incomplete_instead_of_guessing(tmp_path: Path) -> None:
    project_documents, product_documents = _documents(tmp_path, autoload="true")

    view = build_sap_commerce_project_runtime_view(project_documents, product_documents)

    assert view.complete is False
    assert any(issue.kind == "autoload-path-unresolved" for issue in view.issues)
    assert view.effective_extensions[:2] == ("customfacades", "commercefacades")


def test_runtime_view_requires_matching_product_baseline_version(tmp_path: Path) -> None:
    project_documents, product_documents = _documents(tmp_path, project_version="2211.6")

    with pytest.raises(SapCommerceRuntimeViewError, match="2211.6.*not available"):
        build_sap_commerce_project_runtime_view(project_documents, product_documents)
