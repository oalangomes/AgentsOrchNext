"""Typed, syntax-observed import evidence for canonical repository knowledge.

This module deliberately resolves only what import syntax itself proves. It does
not attempt module resolution, symbol lookup, type inference, or call-graph
construction. Those are later relational-evidence concerns.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ImportEvidence:
    """One import binding directly observed in source syntax."""

    name: str
    source: str
    kind: str
    line: int | None
    alias: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "name": self.name,
            "source": self.source,
            "alias": self.alias,
            "kind": self.kind,
            "line": self.line,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ImportEvidence:
        raw_line = value.get("line")
        line = (
            raw_line
            if isinstance(raw_line, int) and not isinstance(raw_line, bool)
            else None
        )
        raw_alias = value.get("alias")
        alias = str(raw_alias) if isinstance(raw_alias, str) and raw_alias else None
        return cls(
            name=str(value.get("name", "")),
            source=str(value.get("source", "")),
            kind=str(value.get("kind", "unknown")),
            line=line,
            alias=alias,
        )

    @classmethod
    def legacy(cls, source: str) -> ImportEvidence:
        """Hydrate pre-9.1 string imports without inventing unavailable facts."""

        return cls(
            name=source,
            source=source,
            kind="legacy",
            line=None,
        )


def extract_import_evidence(language: str, content: str) -> tuple[ImportEvidence, ...]:
    """Extract deterministic import bindings for the supported rich languages."""

    if language == "python":
        return _python_imports(content)
    if language in {"javascript", "typescript"}:
        return _javascript_imports(content)
    if language == "java":
        return _java_imports(content)
    return ()


def _python_imports(content: str) -> tuple[ImportEvidence, ...]:
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return ()

    values: list[ImportEvidence] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for item in node.names:
                values.append(
                    ImportEvidence(
                        name=item.name,
                        source=item.name,
                        alias=item.asname,
                        kind="module",
                        line=node.lineno,
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            source = ("." * node.level) + (node.module or "")
            for item in node.names:
                values.append(
                    ImportEvidence(
                        name=item.name,
                        source=source,
                        alias=item.asname,
                        kind="wildcard" if item.name == "*" else "named",
                        line=node.lineno,
                    )
                )
    return _ordered(values)


def _javascript_imports(content: str) -> tuple[ImportEvidence, ...]:
    values: list[ImportEvidence] = []
    occupied: list[tuple[int, int]] = []

    from_pattern = re.compile(
        r"(?ms)^[ \t]*import\s+(?P<type>type\s+)?"
        r"(?P<clause>(?:[^;\n{}]+|\{[^}]*\})+?)\s+from\s+"
        r"(?P<quote>[\"'])(?P<source>[^\"']+)(?P=quote)\s*;?"
    )
    for match in from_pattern.finditer(content):
        occupied.append(match.span())
        source = match.group("source")
        line = _line_number(content, match.start())
        type_only = bool(match.group("type"))
        values.extend(
            _javascript_clause(
                match.group("clause").strip(),
                source=source,
                line=line,
                type_only=type_only,
            )
        )

    side_effect_pattern = re.compile(
        r"(?m)^[ \t]*import\s+(?P<quote>[\"'])(?P<source>[^\"']+)(?P=quote)\s*;?"
    )
    for match in side_effect_pattern.finditer(content):
        if _inside_any(match.start(), occupied):
            continue
        source = match.group("source")
        values.append(
            ImportEvidence(
                name=source,
                source=source,
                kind="side-effect",
                line=_line_number(content, match.start()),
            )
        )

    require_pattern = re.compile(
        r"(?m)^[ \t]*(?:(?:const|let|var)\s+"
        r"(?P<binding>[A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*)?"
        r"require\(\s*(?P<quote>[\"'])(?P<source>[^\"']+)(?P=quote)\s*\)"
    )
    for match in require_pattern.finditer(content):
        source = match.group("source")
        binding = match.group("binding")
        values.append(
            ImportEvidence(
                name=binding or source,
                source=source,
                kind="require",
                line=_line_number(content, match.start()),
            )
        )

    dynamic_pattern = re.compile(
        r"\bimport\(\s*(?P<quote>[\"'])(?P<source>[^\"']+)(?P=quote)\s*\)"
    )
    for match in dynamic_pattern.finditer(content):
        source = match.group("source")
        values.append(
            ImportEvidence(
                name=source,
                source=source,
                kind="dynamic",
                line=_line_number(content, match.start()),
            )
        )

    return _ordered(values)


def _javascript_clause(
    clause: str,
    *,
    source: str,
    line: int,
    type_only: bool,
) -> list[ImportEvidence]:
    values: list[ImportEvidence] = []
    remaining = clause.strip()

    if remaining and not remaining.startswith(("{", "*")):
        default, separator, tail = remaining.partition(",")
        name = default.strip()
        if name:
            values.append(
                ImportEvidence(
                    name=name,
                    source=source,
                    kind="type-default" if type_only else "default",
                    line=line,
                )
            )
        remaining = tail.strip() if separator else ""

    if remaining.startswith("*"):
        match = re.match(r"\*\s+as\s+([A-Za-z_$][A-Za-z0-9_$]*)", remaining)
        if match:
            values.append(
                ImportEvidence(
                    name="*",
                    source=source,
                    alias=match.group(1),
                    kind="type-namespace" if type_only else "namespace",
                    line=line,
                )
            )
        return values

    if remaining.startswith("{") and "}" in remaining:
        body = remaining[1 : remaining.rfind("}")]
        for raw in body.split(","):
            token = raw.strip()
            if not token:
                continue
            inline_type = False
            if token.startswith("type "):
                inline_type = True
                token = token.removeprefix("type ").strip()
            parts = re.split(r"\s+as\s+", token, maxsplit=1)
            name = parts[0].strip()
            alias = parts[1].strip() if len(parts) == 2 else None
            if not name:
                continue
            values.append(
                ImportEvidence(
                    name=name,
                    source=source,
                    alias=alias,
                    kind="type-named" if type_only or inline_type else "named",
                    line=line,
                )
            )
    return values


def _java_imports(content: str) -> tuple[ImportEvidence, ...]:
    pattern = re.compile(
        r"(?m)^\s*import\s+(?P<static>static\s+)?"
        r"(?P<source>[A-Za-z_][A-Za-z0-9_]*"
        r"(?:\.[A-Za-z_][A-Za-z0-9_]*)*(?:\.\*)?)\s*;"
    )
    values: list[ImportEvidence] = []
    for match in pattern.finditer(content):
        source = match.group("source")
        static = bool(match.group("static"))
        wildcard = source.endswith(".*")
        name = "*" if wildcard else source.rsplit(".", 1)[-1]
        if static and wildcard:
            kind = "static-wildcard"
        elif static:
            kind = "static"
        elif wildcard:
            kind = "wildcard"
        else:
            kind = "type"
        values.append(
            ImportEvidence(
                name=name,
                source=source,
                kind=kind,
                line=_line_number(content, match.start()),
            )
        )
    return _ordered(values)


def _inside_any(index: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= index < end for start, end in spans)


def _line_number(content: str, index: int) -> int:
    return content.count("\n", 0, max(0, index)) + 1


def _ordered(values: list[ImportEvidence]) -> tuple[ImportEvidence, ...]:
    unique: dict[tuple[object, ...], ImportEvidence] = {}
    for item in values:
        key = (item.line, item.source, item.name, item.alias, item.kind)
        unique[key] = item
    return tuple(
        sorted(
            unique.values(),
            key=lambda item: (
                item.line if item.line is not None else 0,
                item.source,
                item.name,
                item.alias or "",
                item.kind,
            ),
        )
    )
