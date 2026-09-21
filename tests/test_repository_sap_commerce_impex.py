from __future__ import annotations

import json

from agentsorch.knowledge.repository.sap_commerce_impex import (
    SapCommerceImpexHeaderEvidence,
    extract_sap_commerce_impex_units,
    render_sap_commerce_impex_unit,
)


_IMPEX = """$hProvider=fieldValueProvider
$unsafeHeader=credential[default=SECRET_MACRO_DEFAULT]
INSERT_UPDATE SolrIndexedProperty[batchmode=true]; indexedType(identifier)[unique=true]; name[unique=true]; $hProvider; media[translator=de.hybris.platform.impex.jalo.media.MediaDataTranslator]; password[default=SECRET_DEFAULT]
; claroType ; offerCode ; providerBean ; SECRET_DATA_ROW ; SECRET_DATA_ROW
UPDATE GenericItem[processor=de.hybris.platform.commerceservices.impex.impl.ConfigPropertyImportProcessor]; pk[unique=true]
; 8796093054977
INSERT_UPDATE SolrIndexedProperty; $missingHeader
"""


def test_impex_extracts_header_schema_macros_and_safe_structural_modifiers() -> None:
    units = extract_sap_commerce_impex_units(_IMPEX)

    assert len(units) == 3
    first = units[0].evidence
    assert first.operation == "INSERT_UPDATE"
    assert first.item_type == "SolrIndexedProperty"
    assert first.modifier_keys == ("batchmode",)
    assert first.batch_mode is True
    assert first.processor is None
    assert first.referenced_macros == ("hProvider",)
    assert first.column_names == (
        "indexedType",
        "name",
        "fieldValueProvider",
        "media",
        "password",
    )

    indexed_type = first.columns[0]
    assert indexed_type.reference_path == ("identifier",)
    assert indexed_type.modifier_keys == ("unique",)
    assert indexed_type.unique is True

    provider = first.columns[2]
    assert provider.source_macro == "hProvider"
    assert provider.expression == "fieldValueProvider"

    media = first.columns[3]
    assert media.translator == "de.hybris.platform.impex.jalo.media.MediaDataTranslator"
    assert first.referenced_classes == (
        "de.hybris.platform.impex.jalo.media.MediaDataTranslator",
    )

    second = units[1].evidence
    assert second.item_type == "GenericItem"
    assert second.modifier_keys == ("processor",)
    assert (
        second.processor
        == "de.hybris.platform.commerceservices.impex.impl.ConfigPropertyImportProcessor"
    )
    assert second.referenced_classes == (second.processor,)

    unresolved = units[2].evidence.columns[0]
    assert unresolved.name == "missingHeader"
    assert unresolved.expression == "$missingHeader"
    assert unresolved.resolved is False


def test_impex_projection_never_copies_data_rows_or_arbitrary_modifier_values() -> None:
    units = extract_sap_commerce_impex_units(_IMPEX)

    rendered = "\n".join(render_sap_commerce_impex_unit(item.evidence) for item in units)
    mapped = json.dumps(
        [item.evidence.to_mapping() for item in units],
        sort_keys=True,
    )

    for secret in (
        "SECRET_DATA_ROW",
        "SECRET_DEFAULT",
        "SECRET_MACRO_DEFAULT",
        "8796093054977",
    ):
        assert secret not in rendered
        assert secret not in mapped
    assert "default" in rendered
    assert "translator=de.hybris.platform.impex.jalo.media.MediaDataTranslator" in rendered


def test_impex_header_evidence_round_trip_is_lossless() -> None:
    units = extract_sap_commerce_impex_units(_IMPEX)

    for unit in units:
        restored = SapCommerceImpexHeaderEvidence.from_mapping(unit.evidence.to_mapping())
        assert restored == unit.evidence
        assert unit.line_start == unit.line_end
        assert unit.line_start >= 1


def test_header_position_macro_is_resolved_without_exposing_its_modifier_values() -> None:
    units = extract_sap_commerce_impex_units(
        """$catalogVersion=catalogVersion(catalog(id[default=SECRET_CATALOG]),version[default='Online'])[unique=true]
INSERT_UPDATE Product; code[unique=true]; $catalogVersion
; p1 ; secret-row
"""
    )

    assert len(units) == 1
    header = units[0].evidence
    assert header.referenced_macros == ("catalogVersion",)
    catalog_version = header.columns[1]
    assert catalog_version.name == "catalogVersion"
    assert catalog_version.reference_path == ("catalog", "id", "version")
    assert catalog_version.unique is True
    assert catalog_version.source_macro == "catalogVersion"
    payload = json.dumps(header.to_mapping(), sort_keys=True)
    assert "SECRET_CATALOG" not in payload
    assert "secret-row" not in payload
