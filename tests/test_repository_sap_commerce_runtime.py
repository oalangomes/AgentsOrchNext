from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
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


def test_default_sap_runtime_adds_impex_and_bounded_large_corpus_limits(tmp_path: Path) -> None:
    config_dir = tmp_path / "hybris" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "cloudextensions.xml").write_text(
        "<hybrisconfig><extensions><extension name=\"customcore\" /></extensions></hybrisconfig>",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-sap-defaults",
    )

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    assert "*.impex" in runtime.indexer.config.include_patterns
    assert runtime.indexer.config.max_files == 10_000
    assert runtime.indexer.config.max_total_bytes == 128_000_000


def test_explicit_repository_policy_remains_authoritative_for_sap_selection_and_limits(
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "hybris" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "cloudextensions.xml").write_text(
        "<hybrisconfig><extensions><extension name=\"customcore\" /></extensions></hybrisconfig>",
        encoding="utf-8",
    )
    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
selection:
  replace_default_includes: true
  include:
    - "*.xml"
limits:
  max_files: 17
  max_total_bytes: 12345
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-policy",
    )

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    assert runtime.policy.source is not None
    assert runtime.indexer.config.include_patterns == ("*.xml",)
    assert runtime.indexer.config.max_files == 17
    assert runtime.indexer.config.max_total_bytes == 12345


def test_canonical_runtime_does_not_activate_sap_pack_for_unrelated_manifest_json(
    tmp_path: Path,
) -> None:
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

    assert type(runtime.indexer) is DocumentRepositoryIndexer
    assert sap_commerce_evidence_from_document(document) is None


def test_sap_pack_excludes_sensitive_sources_before_acquisition_even_with_broad_include(
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "hybris" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "cloudextensions.xml").write_text(
        "<hybrisconfig><extensions><extension name=\"customcore\" /></extensions></hybrisconfig>",
        encoding="utf-8",
    )
    (config_dir / "local.properties").write_text(
        "synthetic.password=must-not-be-indexed",
        encoding="utf-8",
    )
    (config_dir / "project.properties").write_text(
        "safe.setting=visible",
        encoding="utf-8",
    )
    (config_dir / "synthetic.key").write_text(
        "must-not-be-indexed",
        encoding="utf-8",
    )
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            revision="rev-a",
            include_patterns=("*",),
        )
    )

    result = indexer.index(tmp_path)
    indexed_paths = {item.path for item in result.documents}
    indexed_content = "\n".join(item.content for item in result.documents)

    assert "hybris/config/project.properties" in indexed_paths
    assert "hybris/config/local.properties" not in indexed_paths
    assert "hybris/config/synthetic.key" not in indexed_paths
    assert "must-not-be-indexed" not in indexed_content
    assert set(SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS).issubset(
        set(indexer.config.exclude_patterns)
    )
