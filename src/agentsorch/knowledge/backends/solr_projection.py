"""Deterministic canonical Repository Knowledge projection for Apache Solr."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import cast

from agentsorch.knowledge.repository.evidence import KnowledgeEvidence
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, KnowledgeProvenance
from agentsorch.knowledge.repository.lexical import (
    extract_lexical_code_identifiers,
    supports_lexical_analysis,
)
from agentsorch.knowledge.search import KnowledgeSearchError


SOLR_PROJECTION_VERSION = "3"
_IDENTIFIER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_$])[A-Za-z_$][A-Za-z0-9_$]*(?![A-Za-z0-9_$])"
)
_KNOWN_EVIDENCE_FIELDS = frozenset(
    {
        "symbol",
        "structure",
        "section",
        "behavior",
        "relations",
        "manifest",
        "documentation",
    }
)


def extract_identifiers(document: KnowledgeDocument) -> tuple[str, ...]:
    """Extract whole programming identifiers without domain-specific vocabulary."""

    content_identifiers = extract_content_identifiers(document)
    return _aggregate_identifiers(document, content_identifiers)


def _aggregate_identifiers(
    document: KnowledgeDocument,
    content_identifiers: tuple[str, ...],
) -> tuple[str, ...]:
    candidates: list[str] = [*document.symbols, document.filename]
    candidates.extend(Path(document.path).parts)
    structural_identifiers = _identifiers_from_values(candidates)
    return tuple(dict.fromkeys((*structural_identifiers, *content_identifiers)))


def _identifiers_from_values(values: Iterable[str]) -> tuple[str, ...]:
    result: dict[str, str] = {}
    for candidate in values:
        for match in _IDENTIFIER_PATTERN.finditer(candidate):
            identifier = match.group(0)
            result.setdefault(identifier.casefold(), identifier.casefold())
    return tuple(result.values())


def extract_content_identifiers(document: KnowledgeDocument) -> tuple[str, ...]:
    """Extract identifiers whose provenance is the chunk content itself."""

    if supports_lexical_analysis(document.language):
        if document.line_start != 1:
            # A non-initial chunk without the transient full-source observation
            # cannot prove its opening lexical state.
            return ()
        observed = extract_lexical_code_identifiers(
            document.language,
            document.content,
        )
        return _casefold_identifiers(observed or ())
    return _identifiers_from_values((document.content,))


def _casefold_identifiers(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value.casefold() for value in values if value))


@dataclass(frozen=True)
class ProjectedKnowledgeRecord:
    """Immutable deterministic values for one rebuildable Solr record."""

    fields: Mapping[str, object]

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ProjectedKnowledgeRecord:
        frozen = MappingProxyType(
            {
                key: tuple(item) if isinstance(item, list) else item
                for key, item in sorted(value.items())
            }
        )
        return cls(fields=frozen)

    def to_solr(self) -> dict[str, object]:
        return {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in self.fields.items()
        }


class SolrProjectionCompiler:
    """Compile canonical knowledge into a deterministic, derived Solr record."""

    def __init__(self, projection_version: str = SOLR_PROJECTION_VERSION) -> None:
        if not projection_version.strip():
            raise ValueError("projection_version must not be empty")
        self.projection_version = projection_version

    def compile(
        self,
        document: KnowledgeDocument,
        *,
        lexical_identifiers: tuple[str, ...] | None = None,
    ) -> ProjectedKnowledgeRecord:
        content_identifiers = (
            _casefold_identifiers(lexical_identifiers)
            if lexical_identifiers is not None
            else extract_content_identifiers(document)
        )
        identifiers = _aggregate_identifiers(document, content_identifiers)
        canonical_payload = json.dumps(
            document.to_mapping(),
            sort_keys=True,
            separators=(",", ":"),
        )
        return ProjectedKnowledgeRecord.from_mapping(
            {
                "id": document.id,
                "record_kind": "knowledge",
                "source_type": document.source_type,
                "source_ref": document.source_ref,
                "chunk_ref": document.chunk_ref,
                "repository": document.repository,
                "branch": document.branch,
                "document_revision": document.revision,
                "path": document.path,
                "filename": document.filename,
                "language": document.language,
                "knowledge_type": document.knowledge_type,
                "technical_role": document.technical_role,
                "symbols": list(document.symbols),
                "symbol_types": list(document.symbol_types),
                "content": document.content,
                "line_start": document.line_start,
                "line_end": document.line_end,
                "checksum": document.checksum,
                "source_checksum": document.provenance.source_checksum,
                "identifiers_exact": list(identifiers),
                "content_identifiers_exact": list(content_identifiers),
                "filename_exact": document.filename.casefold(),
                "path_text": document.path,
                "canonical_payload": canonical_payload,
                "projection_version": self.projection_version,
            }
        )


class SolrCanonicalDocumentReader:
    """Hydrate current canonical documents without granting projection authority."""

    def __init__(self, projection_version: str = SOLR_PROJECTION_VERSION) -> None:
        self.projection_version = projection_version

    def read(self, value: Mapping[str, object]) -> KnowledgeDocument:
        if value.get("record_kind") != "knowledge":
            raise KnowledgeSearchError(
                "Solr control record cannot be reconstructed as knowledge",
                category="response_parsing_failure",
            )
        actual_projection_version = value.get("projection_version")
        if actual_projection_version != self.projection_version:
            raise KnowledgeSearchError(
                "Solr knowledge projection version is incompatible",
                category="schema_mismatch",
                metadata={
                    "expected_projection_version": self.projection_version,
                    "actual_projection_version": actual_projection_version,
                },
            )
        payload = value.get("canonical_payload")
        if not isinstance(payload, str):
            raise KnowledgeSearchError(
                "Solr knowledge record has no canonical payload",
                category="response_parsing_failure",
            )
        try:
            data = json.loads(payload)
            if not isinstance(data, dict):
                raise TypeError("canonical payload must be an object")
            provenance_data = data["provenance"]
            if not isinstance(provenance_data, Mapping):
                raise TypeError("provenance must be an object")
            provenance = KnowledgeProvenance(
                source_ref=str(provenance_data["source_ref"]),
                chunk_ref=str(provenance_data["chunk_ref"]),
                repository=str(provenance_data["repository"]),
                revision=str(provenance_data["revision"]),
                path=str(provenance_data["path"]),
                line_start=int(provenance_data["line_start"]),
                line_end=int(provenance_data["line_end"]),
                source_checksum=str(provenance_data["source_checksum"]),
            )
            metadata = data.get("metadata", {})
            if not isinstance(metadata, dict):
                raise TypeError("metadata must be an object")

            raw_evidence: object | None
            if "evidence" in data:
                raw_evidence = data["evidence"]
            else:
                raw_evidence = metadata.get("evidence")

            if raw_evidence is not None and not isinstance(raw_evidence, Mapping):
                raise TypeError("evidence must be an object")
            if isinstance(raw_evidence, Mapping):
                unknown_fields = sorted(
                    str(key) for key in raw_evidence if key not in _KNOWN_EVIDENCE_FIELDS
                )
                if unknown_fields:
                    raise KnowledgeSearchError(
                        "Solr canonical payload contains unsupported evidence fields",
                        category="response_parsing_failure",
                        metadata={"unknown_evidence_fields": unknown_fields},
                    )

            evidence = (
                KnowledgeEvidence.from_mapping(raw_evidence)
                if isinstance(raw_evidence, Mapping)
                else KnowledgeEvidence()
            )

            return KnowledgeDocument(
                id=str(data["id"]),
                source_type=str(data["source_type"]),
                source_ref=str(data["source_ref"]),
                chunk_ref=str(data["chunk_ref"]),
                repository=str(data["repository"]),
                branch=None if data.get("branch") is None else str(data["branch"]),
                revision=str(data["revision"]),
                path=str(data["path"]),
                filename=str(data["filename"]),
                language=None if data.get("language") is None else str(data["language"]),
                knowledge_type=str(data["knowledge_type"]),
                technical_role=(
                    None if data.get("technical_role") is None else str(data["technical_role"])
                ),
                symbols=tuple(str(item) for item in data.get("symbols", [])),
                symbol_types=tuple(str(item) for item in data.get("symbol_types", [])),
                content=str(data["content"]),
                line_start=int(data["line_start"]),
                line_end=int(data["line_end"]),
                checksum=str(data["checksum"]),
                provenance=provenance,
                metadata=cast(dict[str, object], metadata),
                indexed_at=str(data["indexed_at"]),
                evidence=evidence,
                corpus_purpose=str(data.get("corpus_purpose", "unknown")),
                source_origin=str(data.get("source_origin", "unknown")),
            )
        except KnowledgeSearchError:
            raise
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise KnowledgeSearchError(
                "Solr canonical payload is invalid",
                category="response_parsing_failure",
            ) from exc
