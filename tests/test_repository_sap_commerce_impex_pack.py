from __future__ import annotations

import pytest

from agentsorch.knowledge.repository.sap_commerce_impex import (
    extract_sap_commerce_impex_units,
)
from agentsorch.knowledge.repository.sap_commerce_impex_pack import (
    SapCommerceImpexCodec,
    SapCommerceImpexSourceInterpreter,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource


def _units():
    return extract_sap_commerce_impex_units(
        """INSERT_UPDATE Product; code[unique=true]; media[translator=de.hybris.platform.impex.jalo.media.MediaDataTranslator]
; secret-product ; secret-data
"""
    )


def _source(tmp_path, content: str) -> SafeSource:
    path = tmp_path / "data.impex"
    path.write_text(content, encoding="utf-8")
    return SafeSource(
        path=path,
        relative="data.impex",
        content=content,
        size_bytes=len(content.encode()),
        checksum="sha256:test",
    )


def test_impex_codec_round_trip_preserves_exact_header_and_line_provenance() -> None:
    units = _units()
    assert len(units) == 1
    codec = SapCommerceImpexCodec()

    payload = codec.to_payload(units[0])
    restored = codec.from_payload(payload)

    assert restored == units[0]
    assert codec.to_payload(restored) == payload


def test_impex_codec_rejects_unknown_nested_fields() -> None:
    units = _units()
    assert len(units) == 1
    codec = SapCommerceImpexCodec()
    payload = codec.to_payload(units[0])
    evidence = payload["evidence"]
    assert isinstance(evidence, dict)
    columns = evidence["columns"]
    assert isinstance(columns, list)
    first = columns[0]
    assert isinstance(first, dict)
    first["future_field"] = "must-fail"

    with pytest.raises(ValueError, match="not canonical"):
        codec.from_payload(payload)


def test_impex_codec_rejects_unknown_operation() -> None:
    units = _units()
    assert len(units) == 1
    codec = SapCommerceImpexCodec()
    payload = codec.to_payload(units[0])
    evidence = payload["evidence"]
    assert isinstance(evidence, dict)
    evidence["operation"] = "UPSERT_MAGIC"

    with pytest.raises(ValueError, match="unsupported SAP Commerce ImpEx operation"):
        codec.from_payload(payload)


def test_impex_codec_rejects_unsafe_item_type_and_column_expression() -> None:
    units = _units()
    assert len(units) == 1
    codec = SapCommerceImpexCodec()

    unsafe_type = codec.to_payload(units[0])
    type_evidence = unsafe_type["evidence"]
    assert isinstance(type_evidence, dict)
    type_evidence["item_type"] = "Product; unsafe"
    with pytest.raises(ValueError, match="item type is not a safe structural identifier"):
        codec.from_payload(unsafe_type)

    unsafe_expression = codec.to_payload(units[0])
    expression_evidence = unsafe_expression["evidence"]
    assert isinstance(expression_evidence, dict)
    columns = expression_evidence["columns"]
    assert isinstance(columns, list)
    first = columns[0]
    assert isinstance(first, dict)
    first["expression"] = "code\nSECRET_VALUE"
    with pytest.raises(ValueError, match="column expression is not structurally safe"):
        codec.from_payload(unsafe_expression)


def test_impex_source_interpreter_claims_data_only_source_without_raw_fallback(
    tmp_path,
) -> None:
    source = _source(tmp_path, "; secret ; data\n")

    assert SapCommerceImpexSourceInterpreter().interpret(source) == ()


def test_duplicate_impex_headers_keep_deterministic_occurrence_discriminators(
    tmp_path,
) -> None:
    source = _source(
        tmp_path,
        """INSERT_UPDATE Product; code[unique=true]
; first
INSERT_UPDATE Product; code[unique=true]
; second
INSERT_UPDATE Product; code[unique=true]
; third
""",
    )

    units = SapCommerceImpexSourceInterpreter().interpret(source)

    assert units is not None
    assert [unit.discriminator for unit in units] == [
        "sap:impex:INSERT_UPDATE:Product:occurrence:0",
        "sap:impex:INSERT_UPDATE:Product:occurrence:1",
        "sap:impex:INSERT_UPDATE:Product:occurrence:2",
    ]
    assert [unit.line_start for unit in units] == [1, 3, 5]
    assert all("first" not in unit.content for unit in units)
    assert all("second" not in unit.content for unit in units)
    assert all("third" not in unit.content for unit in units)
