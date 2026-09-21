from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pytest

from agentsorch.knowledge.repository.evidence import KnowledgeEvidence, RelationEvidence
from agentsorch.knowledge.repository.semantic import (
    SemanticEvidenceEnvelope,
    SemanticRelationEvidence,
    decode_semantic_evidence,
    encode_semantic_evidence,
)


@dataclass(frozen=True)
class _DeclarationEvidence:
    symbol: str
    role: str


class _DeclarationCodec:
    namespace = "example.repository"
    kind = "declaration"
    version = "1"

    def to_payload(self, value: _DeclarationEvidence) -> Mapping[str, object]:
        return {"role": value.role, "symbol": value.symbol}

    def from_payload(self, value: Mapping[str, object]) -> _DeclarationEvidence:
        if set(value) != {"role", "symbol"}:
            raise ValueError("declaration payload has unsupported fields")
        role = value.get("role")
        symbol = value.get("symbol")
        if not isinstance(role, str) or not role:
            raise ValueError("declaration role must be a non-empty string")
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("declaration symbol must be a non-empty string")
        return _DeclarationEvidence(symbol=symbol, role=role)


def test_typed_semantic_evidence_round_trip_is_deterministic() -> None:
    codec = _DeclarationCodec()
    value = _DeclarationEvidence(symbol="Product", role="base-type")

    envelope = encode_semantic_evidence(codec, value)
    evidence = KnowledgeEvidence(
        semantic=(envelope,),
        relations=RelationEvidence(
            semantic=(
                SemanticRelationEvidence(
                    kind="extends",
                    target="Product",
                    resolution="observed",
                    evidence_basis="source",
                ),
            )
        ),
    )

    mapping = evidence.to_mapping()
    restored = KnowledgeEvidence.from_mapping(mapping)

    assert envelope.schema_id == "example.repository/declaration@1"
    assert envelope.payload_json == '{"role":"base-type","symbol":"Product"}'
    assert decode_semantic_evidence(codec, envelope) == value
    assert restored == evidence
    assert restored.to_mapping() == mapping


def test_well_formed_unknown_schema_is_preserved_but_not_decoded_by_wrong_codec() -> None:
    envelope = SemanticEvidenceEnvelope.from_payload(
        namespace="example.repository",
        kind="future-declaration",
        version="2",
        payload={"symbol": "Product"},
    )

    restored = KnowledgeEvidence.from_mapping(
        KnowledgeEvidence(semantic=(envelope,)).to_mapping()
    )

    assert restored.semantic == (envelope,)
    with pytest.raises(ValueError, match="semantic evidence schema mismatch"):
        decode_semantic_evidence(_DeclarationCodec(), restored.semantic[0])


def test_malformed_semantic_evidence_does_not_disappear_during_hydration() -> None:
    with pytest.raises(ValueError, match="semantic evidence item 1 must be an object"):
        KnowledgeEvidence.from_mapping(
            {
                "semantic": [
                    {
                        "namespace": "example.repository",
                        "kind": "declaration",
                        "version": "1",
                        "payload": {"symbol": "Product", "role": "base-type"},
                    },
                    "invalid",
                ]
            }
        )


def test_malformed_semantic_relation_does_not_disappear_during_hydration() -> None:
    with pytest.raises(ValueError, match="semantic relation item 1 must be an object"):
        KnowledgeEvidence.from_mapping(
            {
                "relations": {
                    "semantic": [
                        {
                            "kind": "extends",
                            "target": "Product",
                            "resolution": "observed",
                            "evidence_basis": "source",
                        },
                        42,
                    ]
                }
            }
        )


def test_semantic_relation_rejects_invalid_required_shape() -> None:
    with pytest.raises(ValueError, match="semantic relation target"):
        SemanticRelationEvidence.from_mapping({"kind": "extends", "target": None})

    with pytest.raises(ValueError, match="semantic relation resolution is invalid"):
        SemanticRelationEvidence(
            kind="extends",
            target="Product",
            resolution="not valid",
        )
