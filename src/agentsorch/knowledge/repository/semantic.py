"""Domain-neutral semantic evidence extension contracts for Repository Knowledge.

Domain knowledge packs own their typed models and codecs.  The canonical core stores
only a schema-qualified, versioned envelope plus generic relationships.  This keeps
technology-specific semantics out of operational metadata without teaching the core
about SAP Commerce, Spring, Flutter, or any future domain.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, TypeVar, cast

_SEMANTIC_NAME = re.compile(r"^[a-z][a-z0-9._-]*$")
_RELATION_KIND = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class SemanticEvidenceEnvelope:
    """Versioned canonical payload produced by one domain semantic codec.

    ``payload_json`` is deliberately opaque to the Repository Knowledge core.  The
    domain codec is responsible for the payload's typed schema; the envelope makes
    that ownership/version explicit and preserves deterministic canonical bytes.
    """

    namespace: str
    kind: str
    version: str
    payload_json: str

    def __post_init__(self) -> None:
        namespace = self.namespace.strip().casefold()
        kind = self.kind.strip().casefold()
        version = self.version.strip()
        if not namespace or _SEMANTIC_NAME.fullmatch(namespace) is None:
            raise ValueError("semantic evidence namespace is invalid")
        if not kind or _SEMANTIC_NAME.fullmatch(kind) is None:
            raise ValueError("semantic evidence kind is invalid")
        if not version:
            raise ValueError("semantic evidence version must not be empty")
        try:
            payload = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise ValueError("semantic evidence payload must be valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("semantic evidence payload must be a JSON object")
        canonical = _canonical_json(cast(Mapping[str, object], payload))
        object.__setattr__(self, "namespace", namespace)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "payload_json", canonical)

    @classmethod
    def from_payload(
        cls,
        *,
        namespace: str,
        kind: str,
        version: str,
        payload: Mapping[str, object],
    ) -> SemanticEvidenceEnvelope:
        return cls(
            namespace=namespace,
            kind=kind,
            version=version,
            payload_json=_canonical_json(payload),
        )

    @property
    def schema_id(self) -> str:
        return f"{self.namespace}/{self.kind}@{self.version}"

    def payload(self) -> dict[str, object]:
        value = json.loads(self.payload_json)
        if not isinstance(value, dict):  # guarded by __post_init__; defensive for typing.
            raise ValueError("semantic evidence payload must be an object")
        return cast(dict[str, object], value)

    def to_mapping(self) -> dict[str, object]:
        return {
            "namespace": self.namespace,
            "kind": self.kind,
            "version": self.version,
            "payload": self.payload(),
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> SemanticEvidenceEnvelope:
        payload = value.get("payload")
        if not isinstance(payload, Mapping):
            raise ValueError("semantic evidence mapping requires an object payload")
        return cls.from_payload(
            namespace=str(value.get("namespace", "")),
            kind=str(value.get("kind", "")),
            version=str(value.get("version", "")),
            payload=cast(Mapping[str, object], payload),
        )


SemanticValue = TypeVar("SemanticValue")


class SemanticEvidenceCodec(Protocol[SemanticValue]):
    """Typed pack-owned codec for one canonical semantic evidence schema."""

    namespace: str
    kind: str
    version: str

    def to_payload(self, value: SemanticValue) -> Mapping[str, object]: ...

    def from_payload(self, value: Mapping[str, object]) -> SemanticValue: ...


def encode_semantic_evidence(
    codec: SemanticEvidenceCodec[SemanticValue],
    value: SemanticValue,
) -> SemanticEvidenceEnvelope:
    """Encode a typed domain value into its deterministic canonical envelope."""

    return SemanticEvidenceEnvelope.from_payload(
        namespace=codec.namespace,
        kind=codec.kind,
        version=codec.version,
        payload=codec.to_payload(value),
    )


def decode_semantic_evidence(
    codec: SemanticEvidenceCodec[SemanticValue],
    envelope: SemanticEvidenceEnvelope,
) -> SemanticValue:
    """Decode only an envelope owned by the supplied typed codec."""

    expected = (codec.namespace.casefold(), codec.kind.casefold(), codec.version)
    actual = (envelope.namespace, envelope.kind, envelope.version)
    if actual != expected:
        raise ValueError(
            f"semantic evidence schema mismatch: expected {expected!r}, got {actual!r}"
        )
    return codec.from_payload(envelope.payload())


@dataclass(frozen=True)
class SemanticRelationEvidence:
    """Generic canonical relationship observed or exactly resolved from evidence."""

    kind: str
    target: str
    resolution: str = "observed"
    evidence_basis: str = "source"
    target_document_id: str | None = None
    target_source_ref: str | None = None
    target_path: str | None = None

    def __post_init__(self) -> None:
        kind = self.kind.strip().casefold()
        target = self.target.strip()
        resolution = self.resolution.strip().casefold()
        evidence_basis = self.evidence_basis.strip().casefold()
        if not kind or _RELATION_KIND.fullmatch(kind) is None:
            raise ValueError("semantic relation kind is invalid")
        if not target:
            raise ValueError("semantic relation target must not be empty")
        if not resolution:
            raise ValueError("semantic relation resolution must not be empty")
        if not evidence_basis:
            raise ValueError("semantic relation evidence_basis must not be empty")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "resolution", resolution)
        object.__setattr__(self, "evidence_basis", evidence_basis)

    def to_mapping(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "target": self.target,
            "resolution": self.resolution,
            "evidence_basis": self.evidence_basis,
            "target_document_id": self.target_document_id,
            "target_source_ref": self.target_source_ref,
            "target_path": self.target_path,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> SemanticRelationEvidence:
        return cls(
            kind=str(value.get("kind", "")),
            target=str(value.get("target", "")),
            resolution=str(value.get("resolution", "observed")),
            evidence_basis=str(value.get("evidence_basis", "source")),
            target_document_id=_optional_string(value.get("target_document_id")),
            target_source_ref=_optional_string(value.get("target_source_ref")),
            target_path=_optional_string(value.get("target_path")),
        )


def semantic_evidence_from_mapping(value: object) -> tuple[SemanticEvidenceEnvelope, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    result: list[SemanticEvidenceEnvelope] = []
    for item in value:
        if isinstance(item, Mapping):
            result.append(SemanticEvidenceEnvelope.from_mapping(item))
    return tuple(result)


def semantic_relations_from_mapping(value: object) -> tuple[SemanticRelationEvidence, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    result: list[SemanticRelationEvidence] = []
    for item in value:
        if isinstance(item, Mapping):
            result.append(SemanticRelationEvidence.from_mapping(item))
    return tuple(result)


def _canonical_json(value: Mapping[str, object]) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("semantic evidence payload must be JSON-serializable") from exc


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    rendered = str(value)
    return rendered if rendered else None
