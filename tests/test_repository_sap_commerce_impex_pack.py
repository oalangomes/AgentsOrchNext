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


def test_impex_source_interpreter_claims_data_only_source_without_raw_fallback(
    tmp_path,
) -> None:
    path = tmp_path / "data.impex"
    path.write_text("; secret ; data\n", encoding="utf-8")
    source = SafeSource(
        path=path,
        relative="data.impex",
        content="; secret ; data\n",
        size_bytes=len("; secret ; data\n".encode()),
        checksum="sha256:test",
    )

    assert SapCommerceImpexSourceInterpreter().interpret(source) == ()
