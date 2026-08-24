from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrDocumentMapper
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_evidence_from_document,
    sap_commerce_impex_evidence_from_document,
    sap_commerce_spring_evidence_from_document,
    sap_commerce_type_system_evidence_from_document,
)


def test_sap_commerce_evidence_round_trips_through_existing_solr_projection(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "customcore" / "extensioninfo.xml"
    source.parent.mkdir(parents=True)
    source.write_text(
        """<extensioninfo>
  <extension name="customcore">
    <requires-extension name="commerceservices" />
    <coremodule generated="true" manager="com.acme.core.Manager" packageroot="com.acme.core" />
  </extension>
</extensioninfo>""",
        encoding="utf-8",
    )
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-a",
        )
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.path.endswith("extensioninfo.xml")
    )
    mapper = SolrDocumentMapper()

    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert sap_commerce_evidence_from_document(restored) == sap_commerce_evidence_from_document(
        document
    )


def test_sap_items_semantic_unit_round_trips_through_existing_solr_projection(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "customcore" / "customcore-items.xml"
    source.parent.mkdir(parents=True)
    source.write_text(
        """<items><itemtypes>
  <itemtype code="CustomProduct" extends="Product">
    <attributes>
      <attribute qualifier="channel" type="ChannelType">
        <persistence type="property"/>
      </attribute>
    </attributes>
  </itemtype>
</itemtypes></items>""",
        encoding="utf-8",
    )
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-items",
        )
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.symbols == ("CustomProduct.channel",)
    )
    mapper = SolrDocumentMapper()

    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert (
        sap_commerce_type_system_evidence_from_document(restored)
        == sap_commerce_type_system_evidence_from_document(document)
    )


def test_sap_spring_semantic_unit_round_trips_through_existing_solr_projection(
    tmp_path: Path,
) -> None:
    source = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "customcore-spring.xml"
    )
    source.parent.mkdir(parents=True)
    source.write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="serviceBean" class="com.acme.Service" parent="baseService">
    <property name="dao" ref="daoBean"/>
  </bean>
</beans>""",
        encoding="utf-8",
    )
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-spring",
        )
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.symbols == ("serviceBean",)
    )
    mapper = SolrDocumentMapper()

    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert (
        sap_commerce_spring_evidence_from_document(restored)
        == sap_commerce_spring_evidence_from_document(document)
    )


def test_sap_impex_semantic_unit_round_trips_through_existing_solr_projection(
    tmp_path: Path,
) -> None:
    source = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "solr.impex"
    )
    source.parent.mkdir(parents=True)
    source.write_text(
        """$hProvider=fieldValueProvider
INSERT_UPDATE SolrIndexedProperty; indexedType(identifier)[unique=true]; name[unique=true]; $hProvider
; claroType ; code ; providerBean
""",
        encoding="utf-8",
    )
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-impex",
            include_patterns=("*.impex",),
        )
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.symbols[0] == "INSERT_UPDATE:SolrIndexedProperty"
    )
    mapper = SolrDocumentMapper()

    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert (
        sap_commerce_impex_evidence_from_document(restored)
        == sap_commerce_impex_evidence_from_document(document)
    )
