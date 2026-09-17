from __future__ import annotations

import pytest

from agentsorch.knowledge.repository.sap_commerce_spring import (
    extract_sap_commerce_spring_units,
)
from agentsorch.knowledge.repository.sap_commerce_spring_pack import SapCommerceSpringCodec


_SPRING_XML = """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="serviceBean" class="com.acme.Service" parent="baseService">
    <property name="dao" ref="daoBean"/>
  </bean>
  <alias name="serviceBean" alias="serviceAlias"/>
</beans>"""


def test_spring_codec_round_trip_preserves_units_and_line_provenance() -> None:
    codec = SapCommerceSpringCodec()
    units = extract_sap_commerce_spring_units(_SPRING_XML)
    assert units is not None

    payload = codec.to_payload(units)
    restored = codec.from_payload(payload)

    assert restored == units
    assert all(1 <= unit.line_start <= unit.line_end for unit in restored)
    assert codec.to_payload(restored) == payload


def test_spring_codec_rejects_unknown_nested_fields() -> None:
    codec = SapCommerceSpringCodec()
    units = extract_sap_commerce_spring_units(_SPRING_XML)
    assert units is not None
    payload = codec.to_payload(units)
    raw_units = payload["units"]
    assert isinstance(raw_units, list)
    bean_unit = next(
        item
        for item in raw_units
        if isinstance(item, dict)
        and isinstance(item.get("evidence"), dict)
        and item["evidence"].get("kind") == "bean"
    )
    evidence = bean_unit["evidence"]
    assert isinstance(evidence, dict)
    bean = evidence["bean"]
    assert isinstance(bean, dict)
    bean["future_field"] = "must-fail"

    with pytest.raises(ValueError, match="not canonical"):
        codec.from_payload(payload)


def test_spring_codec_rejects_unknown_semantic_kind() -> None:
    codec = SapCommerceSpringCodec()
    units = extract_sap_commerce_spring_units(_SPRING_XML)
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


def test_spring_codec_rejects_invalid_line_provenance() -> None:
    codec = SapCommerceSpringCodec()
    units = extract_sap_commerce_spring_units(_SPRING_XML)
    assert units is not None
    payload = codec.to_payload(units)
    raw_units = payload["units"]
    assert isinstance(raw_units, list)
    raw_unit = raw_units[0]
    assert isinstance(raw_unit, dict)
    raw_unit["line_end"] = 0

    with pytest.raises(ValueError, match="line_end must be a positive integer"):
        codec.from_payload(payload)
