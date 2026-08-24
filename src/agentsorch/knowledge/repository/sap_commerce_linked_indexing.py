"""Full-corpus SAP Commerce indexer with deterministic cross-source resolution."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexResult,
    _IndexedSource,
    _diff_documents,
    _validate_document_uniqueness,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.sap_commerce_impex import (
    SapCommerceImpexUnit,
    extract_sap_commerce_impex_units,
)
from agentsorch.knowledge.repository.sap_commerce_indexing import SapCommerceRepositoryIndexer
from agentsorch.knowledge.repository.sap_commerce_linking import (
    SAP_COMMERCE_PRELINK_METADATA_KEY,
    link_sap_commerce_documents,
    observe_impex_reference_hashes,
)


_IMPEX_MACRO_FIELD_RE = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_.-]*)$")


class LinkedSapCommerceRepositoryIndexer(SapCommerceRepositoryIndexer):
    """Resolve exact SAP links after complete source extraction and before diffing."""

    def _documents_for_impex(
        self,
        source: SafeSource,
        *,
        repository: str,
        branch: str | None,
        revision: str,
        indexed_at: str,
    ) -> _IndexedSource:
        indexed = super()._documents_for_impex(
            source,
            repository=repository,
            branch=branch,
            revision=revision,
            indexed_at=indexed_at,
        )
        if not indexed.documents:
            return indexed
        units = extract_sap_commerce_impex_units(source.content)
        observations = observe_impex_reference_hashes(source.content, units)
        if not observations:
            return indexed

        lines = source.content.splitlines()
        proven_lines = {
            unit.line_start
            for unit in units
            if 1 <= unit.line_start <= len(lines)
            and _header_positions_are_proven(lines[unit.line_start - 1], unit)
        }
        observations = {
            line: values
            for line, values in observations.items()
            if line in proven_lines
        }
        if not observations:
            return indexed

        documents: list[KnowledgeDocument] = []
        for document in indexed.documents:
            observed = observations.get(document.line_start, ())
            if not observed:
                documents.append(document)
                continue
            metadata = dict(document.metadata)
            metadata[SAP_COMMERCE_PRELINK_METADATA_KEY] = [
                item.to_mapping() for item in observed
            ]
            documents.append(replace(document, metadata=metadata))
        return _IndexedSource(
            documents=tuple(documents),
            lexical_identifier_observations=indexed.lexical_identifier_observations,
        )

    def index(
        self,
        workspace: Path,
        *,
        previous_documents: Iterable[KnowledgeDocument] = (),
    ) -> RepositoryIndexResult:
        previous = tuple(previous_documents)
        base = super().index(workspace, previous_documents=())
        linked_documents = link_sap_commerce_documents(base.documents)

        foreign = sorted(
            {item.repository for item in previous if item.repository != base.repository}
        )
        if foreign:
            raise ValueError(f"previous documents belong to another repository: {foreign}")
        _validate_document_uniqueness(
            previous,
            repository=base.repository,
            corpus="previous",
        )
        _validate_document_uniqueness(
            linked_documents,
            repository=base.repository,
            corpus="current",
        )
        changes = _diff_documents(
            linked_documents,
            previous,
            removal_detection_complete=base.changes.removal_detection_complete,
        )
        telemetry = replace(
            base.telemetry,
            added=len(changes.added),
            updated=len(changes.updated),
            removed=len(changes.removed),
            unchanged=len(changes.unchanged),
            removal_detection_complete=changes.removal_detection_complete,
        )
        return replace(
            base,
            documents=linked_documents,
            changes=changes,
            telemetry=telemetry,
        )

    def requires_full_scan_for_paths(
        self,
        changed_paths: Sequence[str],
        removed_paths: Sequence[str],
    ) -> bool:
        """Any source change can alter exact links in otherwise unchanged documents."""

        return bool(changed_paths or removed_paths)


def _header_positions_are_proven(raw_header: str, unit: SapCommerceImpexUnit) -> bool:
    """Reject row linking unless canonical columns retain exact source positions."""

    evidence = unit.evidence
    if any(not column.resolved for column in evidence.columns):
        return False
    fields = _split_header_fields(raw_header)
    if len(fields) < 2:
        return False
    raw_columns = list(fields[1:])
    while raw_columns and not raw_columns[-1].strip():
        raw_columns.pop()
    if not raw_columns:
        return not evidence.columns

    macro_counts = Counter(
        column.source_macro
        for column in evidence.columns
        if column.source_macro is not None
    )
    seen_macros: set[str] = set()
    expected_positions = 0
    for raw_field in raw_columns:
        field = raw_field.strip()
        if not field:
            return False
        macro = _IMPEX_MACRO_FIELD_RE.fullmatch(field)
        if macro is None:
            expected_positions += 1
            continue
        name = macro.group(1)
        if name in seen_macros:
            return False
        seen_macros.add(name)
        expanded_count = macro_counts.get(name, 0)
        if expanded_count <= 0:
            return False
        expected_positions += expanded_count
    return expected_positions == len(evidence.columns)


def _split_header_fields(value: str) -> tuple[str, ...]:
    fields: list[str] = []
    current: list[str] = []
    square_depth = 0
    paren_depth = 0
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
        if character == "[":
            square_depth += 1
            current.append(character)
            continue
        if character == "]":
            square_depth = max(0, square_depth - 1)
            current.append(character)
            continue
        if character == "(":
            paren_depth += 1
            current.append(character)
            continue
        if character == ")":
            paren_depth = max(0, paren_depth - 1)
            current.append(character)
            continue
        if character == ";" and square_depth == 0 and paren_depth == 0:
            fields.append("".join(current))
            current = []
            continue
        current.append(character)
    fields.append("".join(current))
    return tuple(fields)
