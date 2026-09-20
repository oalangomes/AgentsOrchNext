from __future__ import annotations

from collections import Counter
from pathlib import Path

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
    sap_commerce_topology_evidence_from_document,
    sap_commerce_type_system_evidence_from_document,
)
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)


def test_canonical_runtime_activates_sap_topology_without_subclassing_core(
    tmp_path: Path,
) -> None:
    (tmp_path / "manifest.json").write_text(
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

    assert isinstance(runtime.indexer, SemanticDocumentRepositoryIndexer)
    assert [item.indexing_contract_id for item in runtime.indexer.source_interpreters] == [
        "sap.commerce.impex-source"
    ]
    assert [item.indexing_contract_id for item in runtime.indexer.semantic_enrichers] == [
        "sap.commerce.extension-topology",
        "sap.commerce.type-system",
        "sap.commerce.java-role",
        "sap.commerce.java-extension-point",
        "sap.commerce.spring-wiring",
        "sap.commerce.impex-header",
        "sap.commerce.solr-facet-search",
    ]

    manifest_document = next(item for item in result.documents if item.path == "manifest.json")
    manifest_evidence = sap_commerce_topology_evidence_from_document(manifest_document)
    assert manifest_evidence is not None
    assert manifest_evidence.project_manifest is not None
    assert manifest_evidence.project_manifest.commerce_suite_version == "2211.5"
    assert manifest_document.evidence.semantic[0].schema_id == (
        "sap.commerce/extension-topology@1"
    )
    assert not any(key.startswith("sap_commerce") for key in manifest_document.metadata)

    extension_document = next(
        item for item in result.documents if item.path == "hybris/config/cloudextensions.xml"
    )
    extension_evidence = sap_commerce_topology_evidence_from_document(extension_document)
    assert extension_evidence is not None
    assert extension_evidence.extension_set is not None
    assert extension_evidence.extension_set.extensions == ("customcore", "commerceservices")

    projection = ProjectionV3Compiler().compile(extension_document).to_mapping()
    assert "includes" in projection["relation_types"]
    assert "customcore" in projection["relation_targets"]
    assert "includes:customcore" in projection["relation_tokens"]


def test_items_type_system_flows_through_canonical_evidence_and_projection(
    tmp_path: Path,
) -> None:
    custom = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    custom.mkdir(parents=True)
    items = custom / "catalog-items.xml"
    items.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<items>
  <collectiontypes>
    <collectiontype code="TagList" elementtype="Tag" type="list"/>
  </collectiontypes>
  <relations>
    <relation code="Product2Tag">
      <sourceElement type="Product" qualifier="products" cardinality="many"/>
      <targetElement type="Tag" qualifier="tags" cardinality="many"/>
    </relation>
  </relations>
  <itemtypes>
    <itemtype code="CustomProduct" extends="Product">
      <attributes>
        <attribute qualifier="channel" type="ChannelType"/>
      </attributes>
    </itemtype>
  </itemtypes>
</items>
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-items",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [
        item for item in result.documents if item.path.endswith("catalog-items.xml")
    ]

    assert documents
    units = tuple(
        unit
        for document in documents
        for unit in (sap_commerce_type_system_evidence_from_document(document) or ())
    )
    assert {unit.evidence.kind for unit in units} == {
        "attribute",
        "collection-type",
        "item-type",
        "relation",
    }
    item_type = next(unit for unit in units if unit.evidence.kind == "item-type")
    assert item_type.evidence.item_type is not None
    assert item_type.evidence.item_type.code == "CustomProduct"
    assert item_type.evidence.item_type.extends == "Product"
    assert 1 <= item_type.line_start <= item_type.line_end
    assert all(
        not any(key.startswith("sap_commerce") for key in document.metadata)
        for document in documents
    )

    projections = [
        ProjectionV3Compiler().compile(document).to_mapping()
        for document in documents
    ]
    relation_types = {
        value
        for projection in projections
        for value in projection["relation_types"]
    }
    relation_targets = {
        value
        for projection in projections
        for value in projection["relation_targets"]
    }
    relation_tokens = {
        value
        for projection in projections
        for value in projection["relation_tokens"]
    }
    assert {"extends", "typed_as", "source_type", "target_type", "element_type"} <= relation_types
    assert {"product", "channeltype", "tag"} <= relation_targets
    assert {"extends:product", "typed_as:channeltype"} <= relation_tokens


def test_items_semantic_units_follow_canonical_chunk_windows(
    tmp_path: Path,
) -> None:
    custom = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    custom.mkdir(parents=True)
    expected = [f"CustomType{index}" for index in range(20)]
    body = ["<items>", "  <itemtypes>"]
    body.extend(
        f'    <itemtype code="{name}" extends="Product"/>'
        for name in expected
    )
    body.extend(("  </itemtypes>", "</items>"))
    (custom / "bulk-items.xml").write_text("\n".join(body) + "\n", encoding="utf-8")

    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
chunking:
  max_lines: 8
  overlap_lines: 2
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-items-chunked",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("bulk-items.xml")]

    assert len(documents) > 1
    observed: list[str] = []
    for document in documents:
        units = sap_commerce_type_system_evidence_from_document(document)
        if units is None:
            continue
        observed.extend(unit.evidence.symbol_name for unit in units)
        assert all(document.line_start <= unit.line_start <= document.line_end for unit in units)
        assert len(units) < len(expected)

    occurrences = Counter(observed)
    assert set(occurrences) == set(expected)
    assert max(occurrences.values()) <= 2
    assert len(observed) < len(expected) * len(documents)


def test_extensioninfo_dependencies_reuse_existing_generic_dependency_relation(
    tmp_path: Path,
) -> None:
    extension_info = tmp_path / "hybris" / "bin" / "custom" / "orders" / "extensioninfo.xml"
    extension_info.parent.mkdir(parents=True)
    extension_info.write_text(
        """<extensioninfo>
  <extension name="orders">
    <requires-extension name="commerceservices" />
    <requires-extension name="basecommerce" />
  </extension>
</extensioninfo>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-topology",
    )
    result = runtime.indexer.index(tmp_path)
    document = next(item for item in result.documents if item.path.endswith("extensioninfo.xml"))

    assert document.evidence.relations.dependencies == ("commerceservices", "basecommerce")
    projection = ProjectionV3Compiler().compile(document).to_mapping()
    assert "depends_on" in projection["relation_types"]
    assert "commerceservices" in projection["relation_targets"]
    assert "depends_on:commerceservices" in projection["relation_tokens"]


def test_explicit_repository_policy_remains_authoritative_when_sap_pack_is_active(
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

    assert runtime.policy.source is not None
    assert runtime.indexer.config.include_patterns == ("*.xml",)
    assert runtime.indexer.config.max_files == 17
    assert runtime.indexer.config.max_total_bytes == 12345
    assert set(SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS).issubset(
        set(runtime.indexer.config.exclude_patterns)
    )


def test_unrelated_manifest_does_not_activate_sap_pack(tmp_path: Path) -> None:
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

    assert isinstance(runtime.indexer, SemanticDocumentRepositoryIndexer)
    assert runtime.indexer.source_interpreters == ()
    assert runtime.indexer.semantic_enrichers == ()
    assert sap_commerce_topology_evidence_from_document(document) is None
    assert sap_commerce_type_system_evidence_from_document(document) is None


def test_sap_pack_excludes_sensitive_sources_before_acquisition(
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
    (config_dir / "synthetic.key").write_text("must-not-be-indexed", encoding="utf-8")
    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
selection:
  replace_default_includes: true
  include:
    - "*"
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-safe",
    )
    result = runtime.indexer.index(tmp_path)
    indexed_paths = {item.path for item in result.documents}
    indexed_content = "\n".join(item.content for item in result.documents)

    assert "hybris/config/project.properties" in indexed_paths
    assert "hybris/config/local.properties" not in indexed_paths
    assert "hybris/config/synthetic.key" not in indexed_paths
    assert "must-not-be-indexed" not in indexed_content
