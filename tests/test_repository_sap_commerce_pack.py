from __future__ import annotations

import pytest

from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    SapCommerceExtensionEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_pack import SapCommerceTopologyCodec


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
