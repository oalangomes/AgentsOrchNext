from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_solr import (
    SapCommerceSolrEvidence,
    SapCommerceSolrIndexedTypeEvidence,
    SapCommerceSolrUnit,
    extract_sap_commerce_solr_units,
)
from agentsorch.knowledge.repository.sap_commerce_solr_pack import (
    SapCommerceSolrFacetSearchCodec,
    sap_commerce_solr_evidence_from_document,
)


def _activate_sap(workspace: Path) -> None:
    config = workspace / "hybris" / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "cloudextensions.xml").write_text(
        '<hybrisconfig><extensions><extension name="customcore" /></extensions></hybrisconfig>',
        encoding="utf-8",
    )


def _exact_relations(document):
    return tuple(
        relation
        for relation in document.evidence.relations.semantic
        if relation.resolution == "exact-unique"
    )


def _solr_units(document):
    return sap_commerce_solr_evidence_from_document(document) or ()


def test_s7_codec_round_trips_and_rejects_noncanonical_payloads() -> None:
    codec = SapCommerceSolrFacetSearchCodec()
    unit = SapCommerceSolrUnit(
        evidence=SapCommerceSolrEvidence(
            kind="indexed-type",
            operation="INSERT_UPDATE",
            indexed_type=SapCommerceSolrIndexedTypeEvidence(
                identifier="ProductIndex",
                item_type="Product",
                variant=False,
                default_field_value_provider="modelAttributesValueResolver",
            ),
        ),
        header_line=10,
        line_start=11,
        line_end=11,
    )

    payload = codec.to_payload((unit,))
    assert codec.from_payload(payload) == (unit,)

    invalid = {
        "units": [
            {
                **payload["units"][0],
                "unexpected": "must-fail",
            }
        ]
    }
    with pytest.raises(ValueError, match="requires exactly"):
        codec.from_payload(invalid)


def test_s7_parser_expands_header_macro_defaults_before_row_alignment() -> None:
    units = extract_sap_commerce_solr_units(
        """$solrIndexedType = ProductIndex
$hIndexType = solrIndexedType(identifier)[unique = true, default = ProductIndex]
INSERT_UPDATE SolrIndexedProperty; $hIndexType; name[unique = true]; fieldValueProvider
; ; productDisplayName; productNameResolver
"""
    )

    assert len(units) == 1
    evidence = units[0].evidence.indexed_property
    assert evidence is not None
    assert evidence.indexed_type == "ProductIndex"
    assert evidence.name == "productDisplayName"
    assert evidence.field_value_provider == "productNameResolver"


def test_s7_runtime_extracts_safe_solr_semantics_and_resolves_exact_relations(
    tmp_path: Path,
) -> None:
    _activate_sap(tmp_path)
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)

    (resources / "catalog-items.xml").write_text(
        """<items>
  <itemtypes>
    <itemtype code="Product"/>
  </itemtypes>
</items>
""",
        encoding="utf-8",
    )
    (resources / "catalog-spring.xml").write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="modelAttributesValueResolver" class="com.acme.ModelAttributesValueResolver"/>
  <bean id="productNameResolver" class="com.acme.ProductNameResolver"/>
</beans>
""",
        encoding="utf-8",
    )
    (resources / "solr.impex").write_text(
        """$solrIndexedType = ProductIndex
$hIndexType = solrIndexedType(identifier)[unique = true, default = ProductIndex]
$indexLanguages = en, pt
$indexCurrencies = USD, BRL

INSERT_UPDATE SolrIndexedType; identifier[unique = true]; type(code); variant; defaultFieldValueProvider; identityProvider; configSet; indexName
; $solrIndexedType; Product; false; modelAttributesValueResolver; productIdentityProvider; default; products

INSERT_UPDATE SolrIndexedProperty; $hIndexType; name[unique = true]; type(code); sortableType(code); fieldValueProvider; localized[default = false]; multiValue[default = false]; facet[default = true]; useForSpellchecking[default = false]; useForAutocomplete[default = false]; includeInResponse[default = false]
; ; productDisplayName; text; sortabletext; productNameResolver; true; ; ; true; true; true

INSERT_UPDATE SolrFacetSearchConfig; name[unique = true]; solrIndexedTypes(identifier); indexNamePrefix; solrSearchConfig(description); solrIndexConfig(name); solrServerConfig(name); languages(isocode); currencies(isocode)
; ProductFacetSearch; $solrIndexedType; products; ProductSearch; ProductIndexConfig; Default; $indexLanguages; $indexCurrencies

INSERT_UPDATE SolrServerConfig; name[unique=true]; username; password; indexingUsername; indexingPassword
; Default; SECRET_USER; SECRET_PASSWORD; SECRET_INDEX_USER; SECRET_INDEX_PASSWORD
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-s7",
    )
    result = runtime.indexer.index(tmp_path)

    assert [
        item.indexing_contract_id for item in runtime.indexer.semantic_enrichers
    ][-2:] == [
        "sap.commerce.impex-header",
        "sap.commerce.solr-facet-search",
    ]

    solr_documents = [
        document
        for document in result.documents
        if sap_commerce_solr_evidence_from_document(document) is not None
    ]
    assert len(solr_documents) == 3

    indexed_type_document = next(
        document
        for document in solr_documents
        if any(unit.evidence.kind == "indexed-type" for unit in _solr_units(document))
    )
    indexed_type = _solr_units(indexed_type_document)[0].evidence.indexed_type
    assert indexed_type is not None
    assert indexed_type.identifier == "ProductIndex"
    assert indexed_type.item_type == "Product"
    assert indexed_type.variant is False
    assert indexed_type.default_field_value_provider == "modelAttributesValueResolver"
    assert any(
        relation.kind == "indexes_type"
        and relation.target == "Product"
        and relation.target_path.endswith("catalog-items.xml")
        for relation in _exact_relations(indexed_type_document)
    )
    assert any(
        relation.kind == "uses_value_provider"
        and relation.target == "modelAttributesValueResolver"
        and relation.target_path.endswith("catalog-spring.xml")
        for relation in _exact_relations(indexed_type_document)
    )

    property_document = next(
        document
        for document in solr_documents
        if any(unit.evidence.kind == "indexed-property" for unit in _solr_units(document))
    )
    property_unit = _solr_units(property_document)[0]
    indexed_property = property_unit.evidence.indexed_property
    assert indexed_property is not None
    assert property_document.line_start < property_unit.line_start
    assert property_document.line_end == property_unit.line_end
    assert indexed_property.indexed_type == "ProductIndex"
    assert indexed_property.name == "productDisplayName"
    assert indexed_property.value_type == "text"
    assert indexed_property.sortable_type == "sortabletext"
    assert indexed_property.field_value_provider == "productNameResolver"
    assert indexed_property.localized is True
    assert indexed_property.multi_value is False
    assert indexed_property.facet is True
    assert indexed_property.use_for_spellchecking is True
    assert indexed_property.use_for_autocomplete is True
    assert indexed_property.include_in_response is True

    property_exact = _exact_relations(property_document)
    assert any(
        relation.kind == "belongs_to_indexed_type"
        and relation.target == "ProductIndex"
        and relation.target_document_id
        for relation in property_exact
    )
    assert any(
        relation.kind == "uses_value_provider"
        and relation.target == "productNameResolver"
        and relation.target_path.endswith("catalog-spring.xml")
        for relation in property_exact
    )

    config_document = next(
        document
        for document in solr_documents
        if any(unit.evidence.kind == "facet-search-config" for unit in _solr_units(document))
    )
    facet_config = _solr_units(config_document)[0].evidence.facet_search_config
    assert facet_config is not None
    assert facet_config.name == "ProductFacetSearch"
    assert facet_config.indexed_types == ("ProductIndex",)
    assert facet_config.index_name_prefix == "products"
    assert facet_config.languages == ("en", "pt")
    assert facet_config.currencies == ("USD", "BRL")
    assert any(
        relation.kind == "uses_indexed_type"
        and relation.target == "ProductIndex"
        and relation.target_document_id
        for relation in _exact_relations(config_document)
    )

    assert "SAP Commerce Solr indexed property: productDisplayName" in property_document.content
    assert "productdisplayname" not in property_document.metadata

    projection = ProjectionV3Compiler().compile(property_document).to_mapping()
    assert "productdisplayname" in projection["content_identifiers_exact"]
    assert "productdisplayname" in projection["identifiers_exact"]
    assert "belongs_to_indexed_type" in projection["relation_types"]
    assert "uses_value_provider" in projection["relation_types"]
    assert "productindex" in projection["relation_targets"]
    assert "productnameresolver" in projection["relation_targets"]
    assert not any(key.startswith("sap_") for key in projection)

    rendered = repr([document.to_mapping() for document in result.documents])
    for secret in (
        "SECRET_USER",
        "SECRET_PASSWORD",
        "SECRET_INDEX_USER",
        "SECRET_INDEX_PASSWORD",
    ):
        assert secret not in rendered


def test_s7_dynamic_values_remain_unknown_instead_of_becoming_semantics(
    tmp_path: Path,
) -> None:
    _activate_sap(tmp_path)
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    (resources / "dynamic.impex").write_text(
        """$unsafeProvider = @bean.lookup()
$unsafeType = ${dynamic.index.type}
INSERT_UPDATE SolrIndexedProperty; solrIndexedType(identifier); name[unique=true]; type(code); fieldValueProvider
; $unsafeType; dynamicName; text; $unsafeProvider
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-s7-dynamic",
    )
    result = runtime.indexer.index(tmp_path)
    document = next(
        item
        for item in result.documents
        if item.path.endswith("dynamic.impex")
        and sap_commerce_solr_evidence_from_document(item) is not None
    )

    unit = _solr_units(document)[0]
    assert unit.evidence.indexed_property is not None
    assert unit.evidence.indexed_property.name == "dynamicName"
    assert unit.evidence.indexed_property.indexed_type is None
    assert unit.evidence.indexed_property.field_value_provider is None
    assert not any(
        relation.kind in {"belongs_to_indexed_type", "uses_value_provider"}
        for relation in document.evidence.relations.semantic
    )


def test_s7_ambiguous_indexed_type_target_remains_unresolved(tmp_path: Path) -> None:
    _activate_sap(tmp_path)
    first = tmp_path / "hybris" / "bin" / "custom" / "a" / "resources"
    second = tmp_path / "hybris" / "bin" / "custom" / "b" / "resources"
    consumer = tmp_path / "hybris" / "bin" / "custom" / "c" / "resources"
    for path in (first, second, consumer):
        path.mkdir(parents=True)

    declaration = """INSERT_UPDATE SolrIndexedType; identifier[unique=true]; type(code)
; SharedIndex; Product
"""
    (first / "solr-a.impex").write_text(declaration, encoding="utf-8")
    (second / "solr-b.impex").write_text(declaration, encoding="utf-8")
    (consumer / "solr-config.impex").write_text(
        """INSERT_UPDATE SolrFacetSearchConfig; name[unique=true]; solrIndexedTypes(identifier)
; SharedConfig; SharedIndex
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-s7-ambiguous",
    )
    result = runtime.indexer.index(tmp_path)
    config_document = next(
        item
        for item in result.documents
        if item.path.endswith("solr-config.impex")
        and sap_commerce_solr_evidence_from_document(item) is not None
    )

    assert any(
        relation.kind == "uses_indexed_type"
        and relation.target == "SharedIndex"
        and relation.resolution == "observed"
        for relation in config_document.evidence.relations.semantic
    )
    assert not any(
        relation.kind == "uses_indexed_type"
        and relation.target == "SharedIndex"
        for relation in _exact_relations(config_document)
    )
