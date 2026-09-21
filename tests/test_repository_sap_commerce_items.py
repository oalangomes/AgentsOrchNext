from __future__ import annotations

from agentsorch.knowledge.repository.sap_commerce_items import (
    SapCommerceTypeSystemEvidence,
    extract_sap_commerce_type_system_units,
)


_ITEMS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<items>
  <collectiontypes>
    <collectiontype code="TagList" elementtype="java.lang.String" type="list"/>
  </collectiontypes>
  <maptypes>
    <maptype code="LocalizedLabelMap" argumenttype="java.lang.String" returntype="java.lang.String"/>
  </maptypes>
  <enumtypes>
    <enumtype code="ChannelType" autocreate="true" generate="true" dynamic="false">
      <value code="WEB"/>
      <value code="APP"/>
    </enumtype>
  </enumtypes>
  <relations>
    <relation code="Product2Tag" localized="false" autocreate="true" generate="true">
      <sourceElement type="Product" qualifier="products" cardinality="many" collectiontype="set"/>
      <targetElement type="Tag" qualifier="tags" cardinality="many" collectiontype="list" ordered="true"/>
    </relation>
  </relations>
  <itemtypes>
    <itemtype code="CustomProduct" extends="Product" autocreate="true" generate="true">
      <deployment table="CustomProducts" typecode="12001"/>
      <attributes>
        <attribute qualifier="channel" type="ChannelType">
          <persistence type="property"/>
          <modifiers read="true" write="true" search="true" optional="false"/>
        </attribute>
        <attribute qualifier="tags" type="TagList" redeclare="true">
          <persistence type="dynamic" attributeHandler="tagAttributeHandler"/>
        </attribute>
      </attributes>
    </itemtype>
  </itemtypes>
</items>
"""


def _by_kind() -> dict[str, list[SapCommerceTypeSystemEvidence]]:
    units = extract_sap_commerce_type_system_units(_ITEMS_XML)
    assert units is not None
    grouped: dict[str, list[SapCommerceTypeSystemEvidence]] = {}
    for unit in units:
        grouped.setdefault(unit.evidence.kind, []).append(unit.evidence)
        assert 1 <= unit.line_start <= unit.line_end
    return grouped


def test_items_xml_extracts_typed_semantic_units() -> None:
    grouped = _by_kind()

    assert set(grouped) == {
        "attribute",
        "collection-type",
        "enum-type",
        "item-type",
        "map-type",
        "relation",
    }
    assert len(grouped["attribute"]) == 2

    item = grouped["item-type"][0].item_type
    assert item is not None
    assert item.code == "CustomProduct"
    assert item.extends == "Product"
    assert item.deployment_table == "CustomProducts"
    assert item.deployment_typecode == "12001"

    attribute = grouped["attribute"][0].attribute
    assert attribute is not None
    assert attribute.qualified_name == "CustomProduct.channel"
    assert attribute.declared_type == "ChannelType"
    assert attribute.persistence_type == "property"
    assert attribute.readable is True
    assert attribute.writable is True
    assert attribute.searchable is True
    assert attribute.optional is False

    dynamic_attribute = grouped["attribute"][1].attribute
    assert dynamic_attribute is not None
    assert dynamic_attribute.redeclare is True
    assert dynamic_attribute.persistence_type == "dynamic"
    assert dynamic_attribute.attribute_handler == "tagAttributeHandler"


def test_items_xml_preserves_relation_enum_collection_and_map_references() -> None:
    grouped = _by_kind()

    relation = grouped["relation"][0]
    assert relation.relation is not None
    assert relation.relation.source.type_name == "Product"
    assert relation.relation.target.type_name == "Tag"
    assert relation.relation.target.ordered is True
    assert relation.referenced_types == ("Product", "Tag")

    enum_type = grouped["enum-type"][0].enum_type
    assert enum_type is not None
    assert enum_type.code == "ChannelType"
    assert enum_type.values == ("WEB", "APP")
    assert enum_type.dynamic is False

    collection = grouped["collection-type"][0]
    assert collection.collection_type is not None
    assert collection.collection_type.element_type == "java.lang.String"
    assert collection.referenced_types == ("java.lang.String",)

    map_type = grouped["map-type"][0]
    assert map_type.map_type is not None
    assert map_type.referenced_types == ("java.lang.String",)


def test_type_system_evidence_round_trip_is_lossless() -> None:
    units = extract_sap_commerce_type_system_units(_ITEMS_XML)
    assert units is not None

    for unit in units:
        restored = SapCommerceTypeSystemEvidence.from_mapping(unit.evidence.to_mapping())
        assert restored == unit.evidence


def test_items_xml_rejects_doctype_and_invalid_xml() -> None:
    assert (
        extract_sap_commerce_type_system_units(
            '<!DOCTYPE items SYSTEM "http://example.invalid/items.dtd"><items/>'
        )
        is None
    )
    assert extract_sap_commerce_type_system_units("<items><itemtypes>") is None
