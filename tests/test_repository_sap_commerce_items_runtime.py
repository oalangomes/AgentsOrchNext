from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_type_system_evidence_from_document,
)


_ITEMS_XML = """<items>
  <collectiontypes>
    <collectiontype code="TagList" elementtype="Tag" type="list"/>
  </collectiontypes>
  <maptypes>
    <maptype code="LabelMap" argumenttype="Language" returntype="java.lang.String"/>
  </maptypes>
  <enumtypes>
    <enumtype code="ChannelType" dynamic="true">
      <value code="WEB"/>
      <value code="APP"/>
    </enumtype>
  </enumtypes>
  <relations>
    <relation code="Product2Tag" localized="false">
      <sourceElement type="Product" qualifier="products" cardinality="many"/>
      <targetElement type="Tag" qualifier="tags" cardinality="many" collectiontype="set"/>
    </relation>
  </relations>
  <itemtypes>
    <itemtype code="CustomProduct" extends="Product">
      <description>text that must not be copied into every semantic projection</description>
      <attributes>
        <attribute qualifier="channel" type="ChannelType">
          <persistence type="property"/>
        </attribute>
      </attributes>
    </itemtype>
  </itemtypes>
</items>
"""


def test_runtime_replaces_generic_items_chunks_with_semantic_units(tmp_path: Path) -> None:
    source = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "acmecore"
        / "resources"
        / "acmecore-items.xml"
    )
    source.parent.mkdir(parents=True)
    source.write_text(_ITEMS_XML, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-items",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    documents = [item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()]
    assert len(documents) == 6
    assert {item.metadata["chunk_strategy"] for item in documents} == {"sap-commerce-items"}
    assert {item.symbol_types[0] for item in documents} == {
        "sap-attribute",
        "sap-collection-type",
        "sap-enum-type",
        "sap-item-type",
        "sap-map-type",
        "sap-relation",
    }
    assert all(item.technical_role == "model" for item in documents)
    assert all(
        "text that must not be copied" not in item.content
        for item in documents
    )


def test_items_semantic_units_keep_typed_references_and_source_provenance(tmp_path: Path) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "core" / "core-items.xml"
    source.parent.mkdir(parents=True)
    source.write_text(_ITEMS_XML, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-items",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()]

    item_document = next(item for item in documents if item.symbols == ("CustomProduct",))
    item_evidence = sap_commerce_type_system_evidence_from_document(item_document)
    assert item_evidence is not None
    assert item_evidence.item_type is not None
    assert item_evidence.item_type.extends == "Product"
    assert item_document.evidence.relations.dependencies == ("Product",)

    attribute_document = next(
        item for item in documents if item.symbols == ("CustomProduct.channel",)
    )
    attribute_evidence = sap_commerce_type_system_evidence_from_document(attribute_document)
    assert attribute_evidence is not None
    assert attribute_evidence.attribute is not None
    assert attribute_evidence.attribute.declared_type == "ChannelType"
    assert attribute_document.evidence.relations.dependencies == ("ChannelType",)

    relation_document = next(item for item in documents if item.symbols == ("Product2Tag",))
    relation_evidence = sap_commerce_type_system_evidence_from_document(relation_document)
    assert relation_evidence is not None
    assert relation_evidence.relation is not None
    assert relation_document.evidence.relations.dependencies == ("Product", "Tag")

    for document in documents:
        assert document.provenance.source_checksum == document.metadata["source_checksum"]
        assert document.provenance.path == document.path
        assert 1 <= document.line_start <= document.line_end


def test_unsafe_items_xml_falls_back_to_generic_xml_without_false_semantics(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "core" / "core-items.xml"
    source.parent.mkdir(parents=True)
    source.write_text(
        '<!DOCTYPE items SYSTEM "http://example.invalid/items.dtd"><items/>',
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-unsafe-items",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()]

    assert documents
    assert all(item.metadata["chunk_strategy"] != "sap-commerce-items" for item in documents)
    assert all(
        sap_commerce_type_system_evidence_from_document(item) is None
        for item in documents
    )


def test_duplicate_type_declarations_keep_distinct_occurrence_ids(tmp_path: Path) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "core" / "core-items.xml"
    source.parent.mkdir(parents=True)
    source.write_text(
        """<items><itemtypes>
  <itemtype code="RepeatedType" extends="Product"/>
  <itemtype code="RepeatedType" extends="VariantProduct"/>
</itemtypes></items>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-duplicates",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.symbols == ("RepeatedType",)]

    assert len(documents) == 2
    assert len({item.id for item in documents}) == 2
    assert len({item.chunk_ref for item in documents}) == 2
    assert sorted(item.chunk_ref.rsplit("occurrence%3A", 1)[-1] for item in documents) == ["0", "1"]
    assert {
        sap_commerce_type_system_evidence_from_document(item).item_type.extends  # type: ignore[union-attr]
        for item in documents
    } == {"Product", "VariantProduct"}
