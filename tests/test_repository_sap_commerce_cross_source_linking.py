from __future__ import annotations

import json
from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrDocumentMapper
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, RepositoryIndexResult
from agentsorch.knowledge.repository.sap_commerce_indexing import sap_commerce_evidence_from_document
from agentsorch.knowledge.repository.sap_commerce_linked_indexing import (
    LinkedSapCommerceRepositoryIndexer,
)
from agentsorch.knowledge.repository.sap_commerce_linking import (
    SAP_COMMERCE_PRELINK_METADATA_KEY,
    links_from_document,
    prelink_observations_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_overlay import (
    SAP_COMMERCE_OVERLAY_METADATA_KEY,
)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _java_source(name: str) -> str:
    return f"package com.acme;\n\npublic class {name} {{}}\n"


def _write_reference_workspace(root: Path) -> None:
    _write(
        root / "hybris" / "config" / "cloudextensions.xml",
        """<hybrisconfig><extensions>
  <extension name="customcore"/>
  <extension name="customservices"/>
</extensions></hybrisconfig>""",
    )
    _write(
        root / "hybris" / "bin" / "custom" / "acme" / "customcore" / "extensioninfo.xml",
        """<extensioninfo><extension name="customcore">
  <requires-extension name="customservices"/>
  <coremodule generated="true" manager="com.acme.core.Manager" packageroot="com.acme.core"/>
</extension></extensioninfo>""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customservices"
        / "extensioninfo.xml",
        """<extensioninfo><extension name="customservices">
  <coremodule generated="true" manager="com.acme.services.Manager" packageroot="com.acme.services"/>
</extension></extensioninfo>""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "customcore-items.xml",
        """<items><itemtypes>
  <itemtype code="BaseCustomType"/>
  <itemtype code="ChildCustomType" extends="BaseCustomType">
    <attributes>
      <attribute qualifier="related" type="BaseCustomType">
        <persistence type="property"/>
      </attribute>
    </attributes>
  </itemtype>
</itemtypes></items>""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "customcore-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="targetBean" class="com.acme.TargetService"/>
  <bean id="serviceBean" class="com.acme.Service">
    <property name="target" ref="targetBean"/>
  </bean>
  <bean id="providerBean" class="com.acme.Provider"/>
</beans>""",
    )
    java_root = (
        root
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "src"
        / "com"
        / "acme"
    )
    _write(java_root / "TargetService.java", _java_source("TargetService"))
    _write(java_root / "Service.java", _java_source("Service"))
    _write(java_root / "Provider.java", _java_source("Provider"))
    _write(java_root / "Translator.java", _java_source("Translator"))
    _write(
        root
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "solr.impex",
        """INSERT_UPDATE SolrIndexedProperty;name[unique=true];fieldValueProvider
;code;providerBean
INSERT_UPDATE CustomThing;code[unique=true];payload[translator=com.acme.Translator]
;thing;SENSITIVE_ROW_VALUE
""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "modules"
        / "platform"
        / "sampleextension"
        / "resources"
        / "sample.properties",
        "sap.baseline.setting=true\n",
    )
    _write(
        root
        / "hybris"
        / "config"
        / "customize"
        / "modules"
        / "platform"
        / "sampleextension"
        / "resources"
        / "sample.properties",
        "project.overlay.setting=true\n",
    )


def _document_with_symbol(result: RepositoryIndexResult, symbol: str) -> KnowledgeDocument:
    return next(
        item
        for item in result.documents
        if item.symbols and item.symbols[0] == symbol
    )


def test_runtime_resolves_exact_links_across_sap_commerce_sources(tmp_path: Path) -> None:
    _write_reference_workspace(tmp_path)

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-links",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, LinkedSapCommerceRepositoryIndexer)

    child = _document_with_symbol(result, "ChildCustomType")
    type_links = links_from_document(child)
    assert any(
        item.kind == "sap-type-reference" and item.target_symbol == "BaseCustomType"
        for item in type_links
    )

    service = _document_with_symbol(result, "serviceBean")
    service_links = links_from_document(service)
    assert any(
        item.kind == "spring-bean-reference" and item.target_symbol == "targetBean"
        for item in service_links
    )
    assert any(
        item.kind == "spring-bean-class" and item.target_symbol == "com.acme.Service"
        for item in service_links
    )

    impex_documents = [
        item
        for item in result.documents
        if item.metadata.get("chunk_strategy") == "sap-commerce-impex"
    ]
    solr_property = next(
        item
        for item in impex_documents
        if item.symbols[0] == "INSERT_UPDATE:SolrIndexedProperty"
    )
    solr_links = links_from_document(solr_property)
    assert any(
        item.kind == "impex-spring-bean-reference" and item.target_symbol == "providerBean"
        for item in solr_links
    )
    observations = prelink_observations_from_document(solr_property)
    assert observations
    assert all(len(item.value_sha256) == 64 for item in observations)
    assert "providerBean" not in json.dumps(
        solr_property.metadata[SAP_COMMERCE_PRELINK_METADATA_KEY],
        sort_keys=True,
    )
    assert "providerBean" not in solr_property.content

    provider = _document_with_symbol(result, "providerBean")
    assert any(
        item.kind == "spring-bean-class" and item.target_symbol == "com.acme.Provider"
        for item in links_from_document(provider)
    )

    translated = next(
        item
        for item in impex_documents
        if item.symbols[0] == "INSERT_UPDATE:CustomThing"
    )
    assert any(
        item.kind == "impex-java-class" and item.target_symbol == "com.acme.Translator"
        for item in links_from_document(translated)
    )
    assert "SENSITIVE_ROW_VALUE" not in translated.content

    extension_document = next(
        item
        for item in result.documents
        if (
            (evidence := sap_commerce_evidence_from_document(item)) is not None
            and evidence.extension is not None
            and evidence.extension.name == "customcore"
        )
    )
    assert any(
        item.kind == "extension-dependency" and item.target_symbol == "customservices"
        for item in links_from_document(extension_document)
    )

    overlay_document = next(
        item
        for item in result.documents
        if item.metadata.get(SAP_COMMERCE_OVERLAY_METADATA_KEY) is not None
    )
    overlay_links = links_from_document(overlay_document)
    assert any(
        item.kind == "overlay-target"
        and item.target_path
        == "hybris/bin/modules/platform/sampleextension/resources/sample.properties"
        for item in overlay_links
    )


def test_ambiguous_or_missing_targets_do_not_create_cross_source_links(tmp_path: Path) -> None:
    _write(
        tmp_path / "hybris" / "config" / "cloudextensions.xml",
        "<hybrisconfig><extensions><extension name=\"customcore\"/></extensions></hybrisconfig>",
    )
    resources = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
    )
    _write(
        resources / "a-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="duplicateBean" class="com.acme.First"/>
  <bean id="sourceBean" class="com.acme.Source">
    <property name="ambiguous" ref="duplicateBean"/>
    <property name="missing" ref="missingBean"/>
  </bean>
</beans>""",
    )
    _write(
        resources / "b-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="duplicateBean" class="com.acme.Second"/>
</beans>""",
    )
    _write(
        resources / "a-items.xml",
        """<items><itemtypes>
  <itemtype code="DuplicateType"/>
  <itemtype code="SourceType" extends="DuplicateType"/>
  <itemtype code="MissingSourceType" extends="MissingType"/>
</itemtypes></items>""",
    )
    _write(
        resources / "b-items.xml",
        "<items><itemtypes><itemtype code=\"DuplicateType\"/></itemtypes></items>",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-ambiguous",
    )
    result = runtime.indexer.index(tmp_path)
    source = _document_with_symbol(result, "sourceBean")
    source_type = _document_with_symbol(result, "SourceType")
    missing_source_type = _document_with_symbol(result, "MissingSourceType")

    assert not any(
        item.kind == "spring-bean-reference"
        and item.target_symbol in {"duplicateBean", "missingBean"}
        for item in links_from_document(source)
    )
    assert not any(
        item.kind == "sap-type-reference" and item.target_symbol == "DuplicateType"
        for item in links_from_document(source_type)
    )
    assert not any(
        item.kind == "sap-type-reference" and item.target_symbol == "MissingType"
        for item in links_from_document(missing_source_type)
    )


def test_impex_prelink_rejects_unproven_header_positions(tmp_path: Path) -> None:
    _write(
        tmp_path / "hybris" / "config" / "cloudextensions.xml",
        "<hybrisconfig><extensions><extension name=\"customcore\"/></extensions></hybrisconfig>",
    )
    resources = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
    )
    _write(
        resources / "customcore-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="providerBean" class="com.acme.Provider"/>
</beans>""",
    )
    _write(
        resources / "unsafe-position.impex",
        """INSERT_UPDATE SolrIndexedProperty;name[unique=true];invalid?column;fieldValueProvider
;code;providerBean;differentProvider
""",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex-position",
    )
    result = runtime.indexer.index(tmp_path)
    impex = next(
        item
        for item in result.documents
        if item.path.endswith("unsafe-position.impex")
    )

    assert prelink_observations_from_document(impex) == ()
    assert not any(
        item.kind == "impex-spring-bean-reference"
        for item in links_from_document(impex)
    )


def test_linked_sap_indexer_requires_full_relink_for_any_source_delta(tmp_path: Path) -> None:
    _write(
        tmp_path / "hybris" / "config" / "cloudextensions.xml",
        "<hybrisconfig><extensions><extension name=\"customcore\"/></extensions></hybrisconfig>",
    )
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-delta",
    )

    assert isinstance(runtime.indexer, LinkedSapCommerceRepositoryIndexer)
    assert runtime.indexer.requires_full_scan_for_paths(("src/Foo.java",), ()) is True
    assert runtime.indexer.requires_full_scan_for_paths((), ("resources/foo.impex",)) is True
    assert runtime.indexer.requires_full_scan_for_paths((), ()) is False


def test_resolved_link_metadata_round_trips_through_solr_v2(tmp_path: Path) -> None:
    _write_reference_workspace(tmp_path)
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-solr-links",
    )
    result = runtime.indexer.index(tmp_path)
    source = _document_with_symbol(result, "serviceBean")
    assert links_from_document(source)

    mapper = SolrDocumentMapper()
    restored = mapper.from_solr(mapper.to_solr(source))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == source
    assert links_from_document(restored) == links_from_document(source)
