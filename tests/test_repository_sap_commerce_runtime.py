from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_evidence_from_document,
)


def test_canonical_runtime_enriches_supported_sap_commerce_sources(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        """{
  "commerceSuiteVersion": "2211.5",
  "solrVersion": "8.11",
  "extensionPacks": [{"name": "hybris-b2ctelco-suite", "version": "2302.0"}],
  "useConfig": {"extensions": {"location": "hybris/config/cloudextensions.xml"}}
}""",
        encoding="utf-8",
    )
    cloud_extensions = tmp_path / "hybris" / "config" / "cloudextensions.xml"
    cloud_extensions.parent.mkdir(parents=True)
    cloud_extensions.write_text(
        """<hybrisconfig>
  <extensions>
    <extension name="customcore" />
    <extension name="commerceservices" />
  </extensions>
</hybrisconfig>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-a",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    manifest_document = next(item for item in result.documents if item.path == "manifest.json")
    manifest_evidence = sap_commerce_evidence_from_document(manifest_document)
    assert manifest_evidence is not None
    assert manifest_evidence.project_manifest is not None
    assert manifest_evidence.project_manifest.commerce_suite_version == "2211.5"
    assert (
        manifest_evidence.project_manifest.extension_config_location
        == "hybris/config/cloudextensions.xml"
    )

    extension_document = next(
        item for item in result.documents if item.path == "hybris/config/cloudextensions.xml"
    )
    extension_evidence = sap_commerce_evidence_from_document(extension_document)
    assert extension_evidence is not None
    assert extension_evidence.extension_set is not None
    assert extension_evidence.extension_set.profile == "cloud"
    assert extension_evidence.extension_set.extensions == (
        "customcore",
        "commerceservices",
    )


def test_canonical_runtime_does_not_promote_unrelated_manifest_json(tmp_path: Path) -> None:
    manifest = tmp_path / "web" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"files":{"main.js":"main.123.js"}}', encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/web",
        branch="main",
        revision="rev-a",
    )
    result = runtime.indexer.index(tmp_path)
    document = next(item for item in result.documents if item.path == "web/manifest.json")

    assert sap_commerce_evidence_from_document(document) is None
