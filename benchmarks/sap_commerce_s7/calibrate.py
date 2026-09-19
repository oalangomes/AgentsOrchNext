"""Calibrate SAP Commerce S7 facet-search semantics against raw ImpEx structure.

The oracle in this module is deliberately independent from the production S7
parser. It recognizes only the declared S7 v1 item types and safe structural
fields, compares source-line observations with emitted canonical evidence, and
publishes aggregate counts only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    KnowledgeDocument,
    RepositoryIndexConfig,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource, scan_repository_text
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
    SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
    SapCommerceKnowledgePack,
)
from agentsorch.knowledge.repository.sap_commerce_solr_pack import (
    sap_commerce_solr_evidence_from_document,
)
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)

FROZEN_REVISION = "e16c79ad3179a7286b014d8dde8fe53a134caffa"
CALIBRATION_SCHEMA = "agentsorch.sap-commerce-s7-calibration/v1"

_SCOPE_PROJECT = "project-owned"
_SCOPE_FULL = "full-checkout"
_SCOPES = (_SCOPE_PROJECT, _SCOPE_FULL)
_PROJECT_PATTERNS = (
    "hybris/bin/custom/**/*.impex",
    "core-customize/hybris/bin/custom/**/*.impex",
    "hybris/config/impex/**/*.impex",
    "core-customize/hybris/config/impex/**/*.impex",
)
_FULL_PATTERNS = ("*.impex",)

_HEADER = re.compile(
    r"^\s*(?P<operation>INSERT_UPDATE|INSERT)\s+"
    r"(?P<item_type>SolrIndexedType|SolrIndexedProperty|SolrFacetSearchConfig)"
    r"\s*;",
    re.IGNORECASE,
)
_MACRO = re.compile(r"^\s*\$([A-Za-z_][A-Za-z0-9_.-]*)\s*=(.*)$")
_MACRO_REF = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_.-]*)$")
_IDENTIFIER = re.compile(r"[A-Za-z_@&][A-Za-z0-9_.@&-]*")
_SAFE_ATOM = re.compile(r"^[A-Za-z0-9_.:-]+$")
_DEFAULT = re.compile(r"\bdefault\s*=\s*([^,\]]+)", re.IGNORECASE)
_MAX_MACRO_DEPTH = 8


@dataclass(frozen=True)
class OracleObservation:
    """One independently observed S7 source-row payload."""

    source: str
    line: int
    kind: str
    symbol: str
    owner: str | None = None
    item_type: str | None = None
    provider: str | None = None
    indexed_types: tuple[str, ...] = ()

    @property
    def identity(self) -> tuple[object, ...]:
        """Return the exact observation identity used for conformance."""

        return (
            self.source,
            self.line,
            self.kind,
            self.symbol,
            self.owner,
            self.item_type,
            self.provider,
            self.indexed_types,
        )


@dataclass(frozen=True)
class _Column:
    name: str
    default: str | None = None


@dataclass(frozen=True)
class _ActiveHeader:
    item_type: str
    columns: tuple[_Column, ...]


def _scope_patterns(scope: str) -> tuple[str, ...]:
    if scope == _SCOPE_PROJECT:
        return _PROJECT_PATTERNS
    if scope == _SCOPE_FULL:
        return _FULL_PATTERNS
    raise ValueError(f"unsupported S7 calibration scope: {scope!r}")


def _excludes() -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            (
                *DEFAULT_EXCLUDE_PATTERNS,
                *SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
                *SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
            )
        )
    )


def _build_indexer(
    *,
    scope: str,
    repository: str,
    revision: str,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> SemanticDocumentRepositoryIndexer:
    pack = SapCommerceKnowledgePack()
    config = RepositoryIndexConfig(
        include_patterns=_scope_patterns(scope),
        exclude_patterns=_excludes(),
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
        repository=repository,
        branch=None,
        revision=revision,
    )
    return SemanticDocumentRepositoryIndexer(
        config,
        source_interpreters=pack.source_interpreters(),
        semantic_enrichers=pack.semantic_enrichers(),
        corpus_resolvers=pack.corpus_resolvers(),
    )


def _scan_sources(
    workspace: Path,
    *,
    scope: str,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> tuple[SafeSource, ...]:
    scan = scan_repository_text(
        workspace,
        include_patterns=_scope_patterns(scope),
        exclude_patterns=_excludes(),
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
    )
    if scan.truncated or scan.unvisited_files:
        raise RuntimeError(
            "S7 oracle scan is incomplete; increase limits instead of accepting "
            f"partial evidence: scope={scope}; reasons={scan.truncation_reasons!r}; "
            f"unvisited={scan.unvisited_files}"
        )
    return scan.sources


def oracle_observations(source: SafeSource) -> tuple[OracleObservation, ...]:
    """Return independent, fail-closed S7 observations from one raw ImpEx file."""

    macros: dict[str, str] = {}
    active: _ActiveHeader | None = None
    result: list[OracleObservation] = []

    for line_number, raw_line in enumerate(source.content.splitlines(), start=1):
        macro = _MACRO.match(raw_line)
        if macro is not None:
            macros[macro.group(1)] = macro.group(2).strip()
            continue

        header = _HEADER.match(raw_line)
        if header is not None:
            active = _oracle_header(
                item_type=_canonical_item_type(header.group("item_type")),
                raw_line=raw_line,
                macros=macros,
            )
            continue

        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if active is None:
            continue
        if not raw_line.lstrip().startswith(";"):
            active = None
            continue

        cells = _oracle_cells(active, raw_line, macros)
        observation = _oracle_payload(
            source=source.relative,
            line=line_number,
            item_type=active.item_type,
            cells=cells,
        )
        if observation is not None:
            result.append(observation)

    return tuple(result)


def _canonical_item_type(value: str) -> str:
    folded = value.casefold()
    return {
        "solrindexedtype": "SolrIndexedType",
        "solrindexedproperty": "SolrIndexedProperty",
        "solrfacetsearchconfig": "SolrFacetSearchConfig",
    }[folded]


def _oracle_header(
    *,
    item_type: str,
    raw_line: str,
    macros: dict[str, str],
) -> _ActiveHeader | None:
    fields = list(_split_top_level(raw_line, ";"))[1:]
    while fields and not fields[-1].strip():
        fields.pop()
    columns: list[_Column] = []
    for field in fields:
        columns.extend(_oracle_columns(field.strip(), macros, stack=()))
    if not columns:
        return None
    return _ActiveHeader(item_type=item_type, columns=tuple(columns))


def _oracle_columns(
    raw: str,
    macros: dict[str, str],
    *,
    stack: tuple[str, ...],
) -> tuple[_Column, ...]:
    macro = _MACRO_REF.fullmatch(raw)
    if macro is not None:
        name = macro.group(1)
        if name in stack or len(stack) >= _MAX_MACRO_DEPTH:
            return ()
        expanded = macros.get(name)
        if expanded is None:
            return ()
        columns: list[_Column] = []
        for field in _split_top_level(expanded.rstrip(";"), ";"):
            if field.strip():
                columns.extend(
                    _oracle_columns(field.strip(), macros, stack=(*stack, name))
                )
        return tuple(columns)

    expression, modifiers = _strip_brackets(raw)
    identifiers = tuple(_IDENTIFIER.findall(expression))
    if not identifiers:
        return ()
    return (
        _Column(
            name=identifiers[0].casefold(),
            default=_default_value(modifiers, macros),
        ),
    )


def _oracle_cells(
    header: _ActiveHeader,
    raw_line: str,
    macros: dict[str, str],
) -> dict[str, str | None]:
    fields = list(_split_top_level(raw_line, ";"))
    if fields and not fields[0].strip():
        fields = fields[1:]
    while fields and not fields[-1].strip():
        fields.pop()
    if len(fields) > len(header.columns):
        if any(value.strip() for value in fields[len(header.columns) :]):
            return {}
        fields = fields[: len(header.columns)]

    cells: dict[str, str | None] = {}
    for index, column in enumerate(header.columns):
        raw = fields[index].strip() if index < len(fields) else ""
        value = raw or (column.default or "")
        cells[column.name] = _safe_value(value, macros, stack=()) if value else None
    return cells


def _oracle_payload(
    *,
    source: str,
    line: int,
    item_type: str,
    cells: dict[str, str | None],
) -> OracleObservation | None:
    if item_type == "SolrIndexedType":
        identifier = _atom(cells.get("identifier"))
        if identifier is None:
            return None
        return OracleObservation(
            source=source,
            line=line,
            kind="indexed-type",
            symbol=identifier,
            item_type=_atom(cells.get("type")),
            provider=_atom(cells.get("defaultfieldvalueprovider")),
        )

    if item_type == "SolrIndexedProperty":
        name = _atom(cells.get("name"))
        if name is None:
            return None
        return OracleObservation(
            source=source,
            line=line,
            kind="indexed-property",
            symbol=name,
            owner=_atom(cells.get("solrindexedtype")),
            provider=_atom(cells.get("fieldvalueprovider")),
        )

    if item_type == "SolrFacetSearchConfig":
        name = _atom(cells.get("name"))
        if name is None:
            return None
        return OracleObservation(
            source=source,
            line=line,
            kind="facet-search-config",
            symbol=name,
            indexed_types=_atom_list(cells.get("solrindexedtypes")),
        )
    return None


def emitted_observations(
    documents: Iterable[KnowledgeDocument],
) -> tuple[OracleObservation, ...]:
    """Project emitted S7 canonical evidence onto the independent oracle surface."""

    values: list[OracleObservation] = []
    for document in documents:
        units = sap_commerce_solr_evidence_from_document(document) or ()
        for unit in units:
            evidence = unit.evidence
            if evidence.indexed_type is not None:
                item = evidence.indexed_type
                values.append(
                    OracleObservation(
                        source=document.path,
                        line=unit.line_start,
                        kind="indexed-type",
                        symbol=item.identifier,
                        item_type=item.item_type,
                        provider=item.default_field_value_provider,
                    )
                )
            elif evidence.indexed_property is not None:
                item = evidence.indexed_property
                values.append(
                    OracleObservation(
                        source=document.path,
                        line=unit.line_start,
                        kind="indexed-property",
                        symbol=item.name,
                        owner=item.indexed_type,
                        provider=item.field_value_provider,
                    )
                )
            elif evidence.facet_search_config is not None:
                item = evidence.facet_search_config
                values.append(
                    OracleObservation(
                        source=document.path,
                        line=unit.line_start,
                        kind="facet-search-config",
                        symbol=item.name,
                        indexed_types=item.indexed_types,
                    )
                )
    return tuple(values)


def classify_conformance(
    *,
    expected: Iterable[OracleObservation],
    emitted: Iterable[OracleObservation],
) -> dict[str, object]:
    """Compare exact source-line payload identities and return aggregate diagnostics."""

    expected_counter = Counter(item.identity for item in expected)
    emitted_counter = Counter(item.identity for item in emitted)
    missing = expected_counter - emitted_counter
    unexpected = emitted_counter - expected_counter

    expected_by_kind: Counter[str] = Counter()
    emitted_by_kind: Counter[str] = Counter()
    for identity, count in expected_counter.items():
        expected_by_kind[str(identity[2])] += count
    for identity, count in emitted_counter.items():
        emitted_by_kind[str(identity[2])] += count

    kinds = sorted(set(expected_by_kind) | set(emitted_by_kind))
    return {
        "summary": {
            "expected_units": sum(expected_counter.values()),
            "emitted_units": sum(emitted_counter.values()),
            "missing_units": sum(missing.values()),
            "unexpected_units": sum(unexpected.values()),
            "mismatches": sum(missing.values()) + sum(unexpected.values()),
        },
        "kinds": {
            kind: {
                "expected": expected_by_kind.get(kind, 0),
                "emitted": emitted_by_kind.get(kind, 0),
            }
            for kind in kinds
        },
    }


def run_scope(
    workspace: Path,
    *,
    scope: str,
    repository: str,
    revision: str,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> dict[str, object]:
    """Run one S7 conformance scope and emit aggregate evidence only."""

    pack = SapCommerceKnowledgePack()
    if not pack.matches(workspace):
        raise ValueError("calibration corpus is not recognized as SAP Commerce")

    oracle_sources = _scan_sources(
        workspace,
        scope=scope,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
    )
    expected = tuple(
        observation
        for source in oracle_sources
        for observation in oracle_observations(source)
    )

    indexer = _build_indexer(
        scope=scope,
        repository=repository,
        revision=revision,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
    )
    result = indexer.index(workspace)
    telemetry = result.telemetry
    if telemetry.scan_truncated or not telemetry.scan_traversal_complete:
        raise RuntimeError(
            "S7 product scan is incomplete; increase limits instead of accepting "
            f"partial evidence: scope={scope}; reasons={telemetry.truncation_reasons!r}; "
            f"unvisited={telemetry.files_unvisited_due_to_truncation}"
        )
    emitted = emitted_observations(result.documents)
    conformance = classify_conformance(expected=expected, emitted=emitted)

    return {
        "scope": scope,
        "documents": len(result.documents),
        "oracle_sources": len(oracle_sources),
        "scan": {
            "files_discovered": telemetry.files_discovered,
            "files_evaluated": telemetry.files_evaluated,
            "files_eligible": telemetry.files_eligible,
            "files_read": telemetry.files_read,
            "scan_truncated": telemetry.scan_truncated,
            "scan_traversal_complete": telemetry.scan_traversal_complete,
            "truncation_reasons": list(telemetry.truncation_reasons),
        },
        "conformance": conformance,
    }


def run_calibration(
    workspace: Path,
    *,
    scopes: tuple[str, ...],
    repository: str,
    expected_revision: str | None,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> dict[str, object]:
    """Run reproducible S7 conformance against a frozen SAP Commerce corpus."""

    root = workspace.resolve(strict=True)
    revision = _git_revision(root)
    if expected_revision is not None and revision != expected_revision:
        raise ValueError(
            "calibration corpus revision mismatch: "
            f"expected={expected_revision}; actual={revision}"
        )

    runs = [
        run_scope(
            root,
            scope=scope,
            repository=repository,
            revision=revision,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        )
        for scope in scopes
    ]
    mismatches = sum(
        int(run["conformance"]["summary"]["mismatches"])
        for run in runs
    )
    return {
        "schema": CALIBRATION_SCHEMA,
        "corpus": {"repository": repository, "revision": revision},
        "controlled_variables": {
            "source_kinds": ["*.impex"],
            "scope_order": list(scopes),
            "project_owned_patterns": list(_PROJECT_PATTERNS),
            "max_files": max_files,
            "max_file_bytes": max_file_bytes,
            "max_total_bytes": max_total_bytes,
        },
        "runs": runs,
        "mismatches": mismatches,
        "publishable": mismatches == 0,
        "interpretation": {
            "conformance_is_not_universal_solr_ground_truth": True,
            "resolution_quality_is_not_measured_by_this_harness": True,
            "retrieval_ranking_is_not_measured_by_this_harness": True,
        },
    }


def _git_revision(workspace: Path) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if completed.returncode != 0 or not completed.stdout.strip():
        raise ValueError("calibration corpus must expose a Git HEAD revision")
    return completed.stdout.strip()


def _strip_brackets(raw: str) -> tuple[str, str]:
    expression: list[str] = []
    modifiers: list[str] = []
    depth = 0
    quote: str | None = None
    for char in raw:
        if quote is not None:
            (modifiers if depth else expression).append(char)
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
            (modifiers if depth else expression).append(char)
            continue
        if char == "[":
            depth += 1
            continue
        if char == "]" and depth:
            depth -= 1
            continue
        (modifiers if depth else expression).append(char)
    if depth:
        return "", ""
    return "".join(expression), "".join(modifiers)


def _default_value(modifiers: str, macros: dict[str, str]) -> str | None:
    match = _DEFAULT.search(modifiers)
    if match is None:
        return None
    return _safe_value(match.group(1).strip(), macros, stack=())


def _safe_value(
    value: str,
    macros: dict[str, str],
    *,
    stack: tuple[str, ...],
) -> str | None:
    stripped = value.strip().rstrip(";").strip()
    macro = _MACRO_REF.fullmatch(stripped)
    if macro is not None:
        name = macro.group(1)
        if name in stack or len(stack) >= _MAX_MACRO_DEPTH:
            return None
        raw = macros.get(name)
        if raw is None:
            return None
        return _safe_value(raw, macros, stack=(*stack, name))

    if (
        len(stripped) >= 2
        and stripped[0] == stripped[-1]
        and stripped[0] in {"'", '"'}
    ):
        stripped = stripped[1:-1].strip()
    parts = tuple(item.strip() for item in stripped.split(",") if item.strip())
    if not parts or any(_SAFE_ATOM.fullmatch(item) is None for item in parts):
        return None
    return ",".join(parts)


def _atom(value: str | None) -> str | None:
    return value if value is not None and _SAFE_ATOM.fullmatch(value) else None


def _atom_list(value: str | None) -> tuple[str, ...]:
    if value is None:
        return ()
    items = tuple(item.strip() for item in value.split(",") if item.strip())
    if any(_SAFE_ATOM.fullmatch(item) is None for item in items):
        return ()
    return tuple(dict.fromkeys(items))


def _split_top_level(value: str, separator: str) -> tuple[str, ...]:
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
        if character == separator and square_depth == 0 and paren_depth == 0:
            fields.append("".join(current))
            current = []
            continue
        current.append(character)
    fields.append("".join(current))
    return tuple(fields)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate SAP Commerce S7 Solr facet-search semantic conformance."
    )
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--scope", choices=(*_SCOPES, "both"), default="both")
    parser.add_argument("--repository", default="oalangomes/sapcomm")
    parser.add_argument("--expected-revision", default=FROZEN_REVISION)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--max-files", type=int, default=100_000)
    parser.add_argument("--max-file-bytes", type=int, default=16_000_000)
    parser.add_argument("--max-total-bytes", type=int, default=1_500_000_000)
    return parser


def main() -> int:
    """Run the S7 calibration CLI and optionally persist aggregate JSON."""

    args = _parser().parse_args()
    scopes = _SCOPES if args.scope == "both" else (args.scope,)
    payload = run_calibration(
        args.workspace,
        scopes=scopes,
        repository=args.repository,
        expected_revision=args.expected_revision or None,
        max_files=args.max_files,
        max_file_bytes=args.max_file_bytes,
        max_total_bytes=args.max_total_bytes,
    )
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if payload["publishable"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
