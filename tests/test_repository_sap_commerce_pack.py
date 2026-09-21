from __future__ import annotations

import pytest

from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    SapCommerceExtensionEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_items import (
    extract_sap_commerce_type_system_units,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SapCommerceTopologyCodec,
    SapCommerceTypeSystemCodec,
)


def test_topology_codec_round_trip_preserves_exact_canonical_payload() -> None:
    codec = SapCommerceTopologyCodec()
    evidence = SapCommerceEvidence(
        extension=SapCommerceExtensionEvidence(
            name="orders",
            distribution_kind="custom",
            requires_extensions=("commerceservices",),
        )
    )

    payload = codec.to_payload(evidence)
    restored = codec.from_payload(payload)

    assert restored == evidence
    assert restored.to_mapping() == payload


def test_topology_codec_rejects_unknown_versioned_payload_fields() -> None:
    codec = SapCommerceTopologyCodec()

    with pytest.raises(ValueError, match="unsupported SAP Commerce topology fields"):
        codec.from_payload(
            {
                "project_manifest": None,
                "extension_set": None,
                "extension": None,
                "future_field": {},
            }
        )


def test_topology_codec_rejects_nested_payload_that_would_be_lossily_normalized() -> None:
    codec = SapCommerceTopologyCodec()

    with pytest.raises(ValueError, match="payload is not canonical"):
        codec.from_payload(
            {
                "project_manifest": None,
                "extension_set": {
                    "profile": "cloud",
                    "paths": [],
                    "extensions": ["customcore", 42],
                },
                "extension": None,
            }
        )


def test_type_system_codec_round_trip_preserves_units_and_line_provenance() -> None:
    codec = SapCommerceTypeSystemCodec()
    units = extract_sap_commerce_type_system_units(
        """<items>
  <itemtypes>
    <itemtype code="CustomProduct" extends="Product">
      <attributes>
        <attribute qualifier="channel" type="ChannelType"/>
      </attributes>
    </itemtype>
  </itemtypes>
</items>"""
    )
    assert units is not None

    payload = codec.to_payload(units)
    restored = codec.from_payload(payload)

    assert restored == units
    assert restored[0].line_start >= 1
    assert restored[-1].line_end >= restored[-1].line_start
    assert codec.to_payload(restored) == payload


def test_type_system_codec_rejects_unknown_nested_fields() -> None:
    codec = SapCommerceTypeSystemCodec()
    units = extract_sap_commerce_type_system_units(
        '<items><itemtypes><itemtype code="CustomProduct"/></itemtypes></items>'
    )
    assert units is not None
    payload = codec.to_payload(units)
    raw_units = payload["units"]
    assert isinstance(raw_units, list)
    raw_unit = raw_units[0]
    assert isinstance(raw_unit, dict)
    evidence = raw_unit["evidence"]
    assert isinstance(evidence, dict)
    item_type = evidence["item_type"]
    assert isinstance(item_type, dict)
    item_type["future_field"] = "must-fail"

    with pytest.raises(ValueError, match="not canonical"):
        codec.from_payload(payload)


def test_type_system_codec_rejects_unknown_semantic_kind() -> None:
    codec = SapCommerceTypeSystemCodec()
    units = extract_sap_commerce_type_system_units(
        '<items><itemtypes><itemtype code="CustomProduct"/></itemtypes></items>'
    )
    assert units is not None
    payload = codec.to_payload(units)
    raw_units = payload["units"]
    assert isinstance(raw_units, list)
    raw_unit = raw_units[0]
    assert isinstance(raw_unit, dict)
    evidence = raw_unit["evidence"]
    assert isinstance(evidence, dict)
    evidence["kind"] = "future-kind"

    with pytest.raises(ValueError, match="unsupported evidence kind"):
        codec.from_payload(payload)


def test_type_system_codec_rejects_invalid_line_provenance() -> None:
    codec = SapCommerceTypeSystemCodec()
    units = extract_sap_commerce_type_system_units(
        '<items><itemtypes><itemtype code="CustomProduct"/></itemtypes></items>'
    )
    assert units is not None
    payload = codec.to_payload(units)
    raw_units = payload["units"]
    assert isinstance(raw_units, list)
    raw_unit = raw_units[0]
    assert isinstance(raw_unit, dict)
    raw_unit["line_start"] = 0

    with pytest.raises(ValueError, match="line_start must be a positive integer"):
        codec.from_payload(payload)
