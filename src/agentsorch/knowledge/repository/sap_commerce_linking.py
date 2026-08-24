"""Deterministic cross-source resolution for canonical SAP Commerce knowledge.

Links are derived only when independently observed canonical facts resolve to one
unique target in the same indexed corpus. No fuzzy/name-similarity resolution is
performed. Sensitive ImpEx row candidates are represented only as SHA-256 hashes
until they match a known Spring bean identity.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from agentsorch.knowledge.repository.indexing import KnowledgeDocument
from agentsorch.knowledge.repository.sap_commerce import SapCommerceEvidence
from agentsorch.knowledge.repository.sap_commerce_impex import (
    SAP_COMMERCE_IMPEX_METADATA_KEY,
    SapCommerceImpexHeaderEvidence,
    SapCommerceImpexUnit,
)
from agentsorch.knowledge.repository.sap_commerce_items import (
    SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY,
    SapCommerceTypeSystemEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_overlay import (
    SAP_COMMERCE_OVERLAY_METADATA_KEY,
    SapCommerceOverlayEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_spring import (
    SAP_COMMERCE_SPRING_METADATA_KEY,
    SapCommerceSpringEvidence,
)


SAP_COMMERCE_LINKS_METADATA_KEY = "sap_commerce_links"
SAP_COMMERCE_PRELINK_METADATA_KEY = "sap_commerce_prelink"
_SAP_COMMERCE_METADATA_KEY = "sap_commerce"
_IMPEX_PROVIDER_COLUMNS = frozenset(
    {
        "fieldValueProvider",
        "facetDisplayNameProvider",
        "customFacetSortProvider",
        "topValuesProvider",
    }
)
_SAFE_BEAN_ID = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$.-]*$")
_IGNORED_REFERENCE_VALUES = frozenset({"true", "false", "null", "none"})


@dataclass(frozen=True)
class SapCommerceHashedReferenceObservation:
    """One sensitive-row-safe reference candidate observed from an allowlisted column."""

    column: str
    value_sha256: str
    line: int

    def to_mapping(self) -> dict[str, object]:
        return {
            "column": self.column,
            "value_sha256": self.value_sha256,
            "line": self.line,
        }

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, object],
    ) -> SapCommerceHashedReferenceObservation:
        raw_line = value.get("line")
        return cls(
            column=str(value.get("column", "")),
            value_sha256=str(value.get("value_sha256", "")),
            line=raw_line if isinstance(raw_line, int) and not isinstance(raw_line, bool) else 1,
        )


@dataclass(frozen=True)
class SapCommerceResolvedLink:
    """One exact-unique cross-source resolution derived from canonical evidence."""

    kind: str
    target_symbol: str
    target_source_ref: str
    target_path: str
    target_document_id: str | None = None
    observed_via: str = "canonical-exact"
    resolution: str = "exact-unique"

    def to_mapping(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "target_symbol": self.target_symbol,
            "target_source_ref": self.target_source_ref,
            "target_path": self.target_path,
            "target_document_id": self.target_document_id,
            "observed_via": self.observed_via,
            "resolution": self.resolution,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> SapCommerceResolvedLink:
        raw_document_id = value.get("target_document_id")
        return cls(
            kind=str(value.get("kind", "unknown")),
            target_symbol=str(value.get("target_symbol", "")),
            target_source_ref=str(value.get("target_source_ref", "")),
            target_path=str(value.get("target_path", "")),
            target_document_id=(raw_document_id if isinstance(raw_document_id, str) else None),
            observed_via=str(value.get("observed_via", "canonical-exact")),
            resolution=str(value.get("resolution", "exact-unique")),
        )


def observe_impex_reference_hashes(
    content: str,
    units: tuple[SapCommerceImpexUnit, ...],
) -> dict[int, tuple[SapCommerceHashedReferenceObservation, ...]]:
    """Hash allowlisted provider references without retaining raw ImpEx row values."""

    if not units:
        return {}
    lines = content.splitlines()
    observations: dict[int, tuple[SapCommerceHashedReferenceObservation, ...]] = {}
    for index, unit in enumerate(units):
        evidence = unit.evidence
        if evidence.item_type != "SolrIndexedProperty":
            continue
        if any(not column.resolved for column in evidence.columns):
            # An unresolved header macro makes data-column positions ambiguous.
            continue
        positions = {
            column.name: position
            for position, column in enumerate(evidence.columns)
            if column.name in _IMPEX_PROVIDER_COLUMNS
        }
        if not positions:
            continue
        next_header_line = units[index + 1].line_start if index + 1 < len(units) else len(lines) + 1
        found: list[SapCommerceHashedReferenceObservation] = []
        for line_number in range(unit.line_start + 1, next_header_line):
            raw_line = lines[line_number - 1]
            stripped = raw_line.lstrip()
            if not stripped.startswith(";"):
                continue
            values = _split_impex_row(stripped[1:])
            for column_name, position in positions.items():
                if position >= len(values):
                    continue
                candidate = _normalize_reference_candidate(values[position])
                if candidate is None:
                    continue
                found.append(
                    SapCommerceHashedReferenceObservation(
                        column=column_name,
                        value_sha256=_sha256(candidate),
                        line=line_number,
                    )
                )
        if found:
            observations[unit.line_start] = tuple(
                dict.fromkeys(found)
            )
    return observations


def link_sap_commerce_documents(
    documents: Iterable[KnowledgeDocument],
) -> tuple[KnowledgeDocument, ...]:
    """Attach only exact-unique links derivable from the current canonical corpus."""

    source = tuple(documents)
    bean_index, bean_hash_index = _spring_bean_indexes(source)
    type_index = _type_index(source)
    java_index = _java_class_index(source)
    extension_index = _extension_source_index(source)
    path_index = _path_source_index(source)

    linked: list[KnowledgeDocument] = []
    for document in source:
        values: list[SapCommerceResolvedLink] = []
        type_evidence = _typed_metadata(
            document,
            SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY,
            SapCommerceTypeSystemEvidence.from_mapping,
        )
        if isinstance(type_evidence, SapCommerceTypeSystemEvidence):
            for target in type_evidence.referenced_types:
                resolved = _unique_document(type_index.get(target, ()))
                if resolved is not None and resolved.id != document.id:
                    values.append(_document_link("sap-type-reference", target, resolved))

        spring = _typed_metadata(
            document,
            SAP_COMMERCE_SPRING_METADATA_KEY,
            SapCommerceSpringEvidence.from_mapping,
        )
        if isinstance(spring, SapCommerceSpringEvidence):
            for target in spring.referenced_beans:
                resolved = _unique_document(bean_index.get(target, ()))
                if resolved is not None and resolved.id != document.id:
                    values.append(_document_link("spring-bean-reference", target, resolved))
            if spring.bean is not None and spring.bean.class_name:
                resolved = _unique_document(java_index.get(spring.bean.class_name, ()))
                if resolved is not None:
                    values.append(
                        _document_link("spring-bean-class", spring.bean.class_name, resolved)
                    )

        impex = _typed_metadata(
            document,
            SAP_COMMERCE_IMPEX_METADATA_KEY,
            SapCommerceImpexHeaderEvidence.from_mapping,
        )
        if isinstance(impex, SapCommerceImpexHeaderEvidence):
            for class_name in impex.referenced_classes:
                resolved = _unique_document(java_index.get(class_name, ()))
                if resolved is not None:
                    values.append(_document_link("impex-java-class", class_name, resolved))
            for observation in prelink_observations_from_document(document):
                resolved = _unique_document(bean_hash_index.get(observation.value_sha256, ()))
                if resolved is not None:
                    values.append(
                        _document_link(
                            "impex-spring-bean-reference",
                            resolved.symbols[0] if resolved.symbols else "spring-bean",
                            resolved,
                            observed_via=f"impex:{observation.column}",
                        )
                    )

        topology = _typed_metadata(
            document,
            _SAP_COMMERCE_METADATA_KEY,
            SapCommerceEvidence.from_mapping,
        )
        if isinstance(topology, SapCommerceEvidence) and topology.extension is not None:
            for target in topology.extension.requires_extensions:
                candidates = extension_index.get(target, ())
                source_ref = _unique_string(candidates)
                if source_ref is not None and source_ref != document.source_ref:
                    target_document = _first_document_for_source(source, source_ref)
                    if target_document is not None:
                        values.append(
                            SapCommerceResolvedLink(
                                kind="extension-dependency",
                                target_symbol=target,
                                target_source_ref=source_ref,
                                target_path=target_document.path,
                                target_document_id=None,
                            )
                        )

        overlay = _typed_metadata(
            document,
            SAP_COMMERCE_OVERLAY_METADATA_KEY,
            SapCommerceOverlayEvidence.from_mapping,
        )
        if isinstance(overlay, SapCommerceOverlayEvidence):
            candidate_paths = (
                f"hybris/bin/{overlay.target_bin_path}",
                overlay.target_bin_path,
            )
            target_source_refs = tuple(
                ref for path in candidate_paths for ref in path_index.get(path, ())
            )
            source_ref = _unique_string(tuple(dict.fromkeys(target_source_refs)))
            if source_ref is not None and source_ref != document.source_ref:
                target_document = _first_document_for_source(source, source_ref)
                if target_document is not None:
                    values.append(
                        SapCommerceResolvedLink(
                            kind="overlay-target",
                            target_symbol=overlay.target_bin_path,
                            target_source_ref=source_ref,
                            target_path=target_document.path,
                            target_document_id=None,
                        )
                    )

        metadata = dict(document.metadata)
        if values:
            unique_links = tuple(dict.fromkeys(values))
            metadata[SAP_COMMERCE_LINKS_METADATA_KEY] = [
                item.to_mapping() for item in unique_links
            ]
        else:
            metadata.pop(SAP_COMMERCE_LINKS_METADATA_KEY, None)
        linked.append(replace(document, metadata=metadata))
    return tuple(linked)


def links_from_document(document: KnowledgeDocument) -> tuple[SapCommerceResolvedLink, ...]:
    raw = document.metadata.get(SAP_COMMERCE_LINKS_METADATA_KEY)
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(
        SapCommerceResolvedLink.from_mapping(item)
        for item in raw
        if isinstance(item, Mapping)
    )


def prelink_observations_from_document(
    document: KnowledgeDocument,
) -> tuple[SapCommerceHashedReferenceObservation, ...]:
    raw = document.metadata.get(SAP_COMMERCE_PRELINK_METADATA_KEY)
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(
        SapCommerceHashedReferenceObservation.from_mapping(item)
        for item in raw
        if isinstance(item, Mapping)
    )


def _spring_bean_indexes(
    documents: tuple[KnowledgeDocument, ...],
) -> tuple[
    dict[str, tuple[KnowledgeDocument, ...]],
    dict[str, tuple[KnowledgeDocument, ...]],
]:
    direct: dict[str, list[KnowledgeDocument]] = defaultdict(list)
    aliases: list[tuple[str, str]] = []
    for document in documents:
        spring = _typed_metadata(
            document,
            SAP_COMMERCE_SPRING_METADATA_KEY,
            SapCommerceSpringEvidence.from_mapping,
        )
        if not isinstance(spring, SapCommerceSpringEvidence):
            continue
        if spring.bean is not None and spring.bean.identity_kind == "named":
            direct[spring.bean.name].append(document)
            for alias in spring.bean.aliases:
                direct[alias].append(document)
        if spring.alias is not None:
            aliases.append((spring.alias.alias, spring.alias.name))
    for alias, target in aliases:
        target_document = _unique_document(tuple(direct.get(target, ())))
        if target_document is not None:
            direct[alias].append(target_document)
    normalized = {key: tuple(dict.fromkeys(values)) for key, values in direct.items()}
    hashed: dict[str, list[KnowledgeDocument]] = defaultdict(list)
    for name, candidates in normalized.items():
        resolved = _unique_document(candidates)
        if resolved is not None:
            hashed[_sha256(name)].append(resolved)
    return normalized, {
        key: tuple(dict.fromkeys(values)) for key, values in hashed.items()
    }


def _type_index(documents: tuple[KnowledgeDocument, ...]) -> dict[str, tuple[KnowledgeDocument, ...]]:
    values: dict[str, list[KnowledgeDocument]] = defaultdict(list)
    for document in documents:
        evidence = _typed_metadata(
            document,
            SAP_COMMERCE_TYPE_SYSTEM_METADATA_KEY,
            SapCommerceTypeSystemEvidence.from_mapping,
        )
        if not isinstance(evidence, SapCommerceTypeSystemEvidence):
            continue
        if evidence.kind not in {"item-type", "enum-type", "collection-type", "map-type"}:
            continue
        values[evidence.symbol_name].append(document)
    return {key: tuple(items) for key, items in values.items()}


def _java_class_index(documents: tuple[KnowledgeDocument, ...]) -> dict[str, tuple[KnowledgeDocument, ...]]:
    values: dict[str, list[KnowledgeDocument]] = defaultdict(list)
    for document in documents:
        if document.language != "java" or document.evidence.symbol is None:
            continue
        symbol = document.evidence.symbol
        if symbol.kind not in {"class", "interface", "enum", "record"}:
            continue
        names: list[str] = []
        if symbol.qualified_name:
            names.append(symbol.qualified_name)
        if document.evidence.structure.package and symbol.name:
            names.append(f"{document.evidence.structure.package}.{symbol.name}")
        for name in dict.fromkeys(names):
            values[name].append(document)
    return {key: tuple(items) for key, items in values.items()}


def _extension_source_index(documents: tuple[KnowledgeDocument, ...]) -> dict[str, tuple[str, ...]]:
    values: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        evidence = _typed_metadata(
            document,
            _SAP_COMMERCE_METADATA_KEY,
            SapCommerceEvidence.from_mapping,
        )
        if isinstance(evidence, SapCommerceEvidence) and evidence.extension is not None:
            values[evidence.extension.name].append(document.source_ref)
    return {
        key: tuple(dict.fromkeys(source_refs))
        for key, source_refs in values.items()
    }


def _path_source_index(documents: tuple[KnowledgeDocument, ...]) -> dict[str, tuple[str, ...]]:
    values: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        values[document.path].append(document.source_ref)
    return {key: tuple(dict.fromkeys(items)) for key, items in values.items()}


def _typed_metadata(document: KnowledgeDocument, key: str, factory: object) -> object | None:
    raw = document.metadata.get(key)
    if not isinstance(raw, Mapping) or not callable(factory):
        return None
    return factory(raw)


def _document_link(
    kind: str,
    target_symbol: str,
    target: KnowledgeDocument,
    *,
    observed_via: str = "canonical-exact",
) -> SapCommerceResolvedLink:
    return SapCommerceResolvedLink(
        kind=kind,
        target_symbol=target_symbol,
        target_source_ref=target.source_ref,
        target_path=target.path,
        target_document_id=target.id,
        observed_via=observed_via,
    )


def _unique_document(candidates: Iterable[KnowledgeDocument]) -> KnowledgeDocument | None:
    values = tuple(dict.fromkeys(candidates))
    return values[0] if len(values) == 1 else None


def _unique_string(candidates: Iterable[str]) -> str | None:
    values = tuple(dict.fromkeys(candidates))
    return values[0] if len(values) == 1 else None


def _first_document_for_source(
    documents: tuple[KnowledgeDocument, ...],
    source_ref: str,
) -> KnowledgeDocument | None:
    return next((item for item in documents if item.source_ref == source_ref), None)


def _normalize_reference_candidate(raw: str) -> str | None:
    value = raw.strip().strip("\"'")
    if not value or value.casefold() in _IGNORED_REFERENCE_VALUES:
        return None
    if value.startswith("$") or _SAFE_BEAN_ID.fullmatch(value) is None:
        return None
    return value


def _split_impex_row(value: str) -> tuple[str, ...]:
    fields: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for character in value:
        if quote is not None:
            current.append(character)
            if character == quote:
                quote = None
            continue
        if character in {"'", '"'}:
            quote = character
            current.append(character)
            continue
        if character == ";":
            fields.append("".join(current).strip())
            current = []
            continue
        current.append(character)
    fields.append("".join(current).strip())
    return tuple(fields)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
