"""Calibrate S8 SAP Commerce Java extension-point semantics against raw Java.

The oracle here is deliberately independent from the production S8 parser. It
recognizes only exact direct declarations from the S8 v1 allowlist. One-hop
indirect inheritance is reported as diagnostic evidence only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    KnowledgeDocument,
    RepositoryIndexConfig,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource, scan_repository_text
from agentsorch.knowledge.repository.sap_commerce_java_pack import (
    sap_commerce_java_extension_point_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
    SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
    SapCommerceKnowledgePack,
)
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


CALIBRATION_SCHEMA = "agentsorch.sap-commerce-s8-calibration/v1"
_SCOPE_PROJECT = "project-owned"
_SCOPE_FULL = "full-checkout"
_SCOPES = (_SCOPE_PROJECT, _SCOPE_FULL)
_PROJECT_PATTERNS = (
    "hybris/bin/custom/**/*.java",
    "core-customize/hybris/bin/custom/**/*.java",
)
_FULL_PATTERNS = ("*.java",)

_CONTRACTS = {
    "de.hybris.platform.converters.Populator": ("populator", 2),
    "de.hybris.platform.servicelayer.dto.converter.Converter": ("converter", 2),
    "de.hybris.platform.servicelayer.interceptor.ValidateInterceptor": (
        "validate-interceptor",
        1,
    ),
    "de.hybris.platform.servicelayer.interceptor.PrepareInterceptor": (
        "prepare-interceptor",
        1,
    ),
    "de.hybris.platform.servicelayer.interceptor.InitDefaultsInterceptor": (
        "init-defaults-interceptor",
        1,
    ),
    "de.hybris.platform.servicelayer.interceptor.RemoveInterceptor": (
        "remove-interceptor",
        1,
    ),
    "de.hybris.platform.servicelayer.interceptor.LoadInterceptor": (
        "load-interceptor",
        1,
    ),
    "de.hybris.platform.servicelayer.event.impl.AbstractEventListener": (
        "event-listener",
        1,
    ),
}
_EVENT_LISTENER = "de.hybris.platform.servicelayer.event.impl.AbstractEventListener"
_IDENTIFIER = r"[A-Za-z_$][A-Za-z0-9_$]*"
_QUALIFIED = re.compile(rf"{_IDENTIFIER}(?:\.{_IDENTIFIER})*")
_TYPE_START = re.compile(
    rf"(?m)^[ \t]*(?:(?:public|protected|private|abstract|static|final|"
    rf"sealed|non-sealed|strictfp)\s+)*(?P<kind>class|interface)\s+"
    rf"(?P<name>{_IDENTIFIER})\b"
)
_PACKAGE = re.compile(
    rf"(?m)^\s*package\s+({_IDENTIFIER}(?:\.{_IDENTIFIER})*)\s*;"
)
_IMPORT = re.compile(
    rf"(?m)^\s*import\s+(?:static\s+)?"
    rf"({_IDENTIFIER}(?:\.{_IDENTIFIER})*(?:\.\*)?)\s*;"
)


@dataclass(frozen=True)
class OracleObservation:
    """One exact direct S8 observation from raw Java."""

    source: str
    line: int
    symbol: str
    role: str
    contract: str
    declaration: str
    type_arguments: tuple[str, ...]

    @property
    def identity(self) -> tuple[object, ...]:
        return (
            self.source,
            self.line,
            self.symbol,
            self.role,
            self.contract,
            self.declaration,
            self.type_arguments,
        )


@dataclass(frozen=True)
class RawJavaDeclaration:
    """One top-level class/interface declaration observed by the oracle."""

    source: str
    line: int
    symbol: str
    simple_name: str
    kind: str
    package: str | None
    imports: tuple[str, ...]
    direct_types: tuple[tuple[str, str], ...]


def _scope_patterns(scope: str) -> tuple[str, ...]:
    if scope == _SCOPE_PROJECT:
        return _PROJECT_PATTERNS
    if scope == _SCOPE_FULL:
        return _FULL_PATTERNS
    raise ValueError(f"unsupported S8 calibration scope: {scope!r}")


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
        symbol_extractors=default_structural_symbol_extractors(),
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
            "S8 oracle scan is incomplete; increase limits instead of accepting "
            f"partial evidence: scope={scope}; reasons={scan.truncation_reasons!r}; "
            f"unvisited={scan.unvisited_files}"
        )
    return scan.sources


def raw_declarations(source: SafeSource) -> tuple[RawJavaDeclaration, ...]:
    """Parse bounded top-level Java declaration headers without product S8 code."""

    masked = _mask_java_non_code(source.content)
    depths = _brace_depths(masked)
    package_match = _PACKAGE.search(masked)
    package = package_match.group(1) if package_match else None
    imports = tuple(sorted(set(_IMPORT.findall(masked))))

    values: list[RawJavaDeclaration] = []
    for match in _TYPE_START.finditer(masked):
        if depths[match.start()] != 0:
            continue
        header_end = _header_open_brace(masked, match.end())
        if header_end is None:
            continue
        header = " ".join(masked[match.start():header_end].strip().split())
        clauses = _direct_type_clauses(header)
        if clauses is None:
            continue
        declaration_line = _line_number(source.content, match.start())
        simple_name = match.group("name")
        values.append(
            RawJavaDeclaration(
                source=source.relative,
                line=_decorated_line_start(source.content, declaration_line),
                symbol=f"{package}.{simple_name}" if package else simple_name,
                simple_name=simple_name,
                kind=match.group("kind"),
                package=package,
                imports=imports,
                direct_types=clauses,
            )
        )
    return tuple(values)


def oracle_observations(source: SafeSource) -> tuple[OracleObservation, ...]:
    """Return independently proven direct S8 extension points."""

    return tuple(
        observation
        for declaration in raw_declarations(source)
        for observation in _direct_observations(declaration)
    )


def _direct_observations(
    declaration: RawJavaDeclaration,
) -> tuple[OracleObservation, ...]:
    values: list[OracleObservation] = []
    for relation, raw_type in declaration.direct_types:
        parsed = _java_type_reference(raw_type)
        if parsed is None:
            continue
        type_name, arguments = parsed
        contract = _resolve_contract(type_name, declaration.imports)
        if contract is None:
            continue
        role, arity = _CONTRACTS[contract]
        if not _valid_direct_shape(
            symbol_kind=declaration.kind,
            contract=contract,
            relation=relation,
        ):
            continue
        if len(arguments) not in {0, arity}:
            continue
        values.append(
            OracleObservation(
                source=declaration.source,
                line=declaration.line,
                symbol=declaration.symbol,
                role=role,
                contract=contract,
                declaration=relation,
                type_arguments=arguments,
            )
        )
    return tuple(values)


def emitted_observations(
    documents: Iterable[KnowledgeDocument],
) -> tuple[OracleObservation, ...]:
    """Project emitted S8 evidence onto the oracle identity."""

    values: list[OracleObservation] = []
    for document in documents:
        units = sap_commerce_java_extension_point_evidence_from_document(document) or ()
        for unit in units:
            evidence = unit.evidence
            values.append(
                OracleObservation(
                    source=document.path,
                    line=unit.line_start,
                    symbol=evidence.symbol,
                    role=evidence.role,
                    contract=evidence.contract,
                    declaration=evidence.declaration,
                    type_arguments=evidence.type_arguments,
                )
            )
    return tuple(values)


def classify_conformance(
    *,
    expected: Iterable[OracleObservation],
    emitted: Iterable[OracleObservation],
) -> dict[str, object]:
    """Compare exact identities and expose aggregate counts only."""

    expected_counter = Counter(item.identity for item in expected)
    emitted_counter = Counter(item.identity for item in emitted)
    missing = expected_counter - emitted_counter
    unexpected = emitted_counter - expected_counter

    expected_roles: Counter[str] = Counter()
    emitted_roles: Counter[str] = Counter()
    for identity, count in expected_counter.items():
        expected_roles[str(identity[3])] += count
    for identity, count in emitted_counter.items():
        emitted_roles[str(identity[3])] += count

    roles = sorted(set(expected_roles) | set(emitted_roles))
    return {
        "summary": {
            "expected_units": sum(expected_counter.values()),
            "emitted_units": sum(emitted_counter.values()),
            "missing_units": sum(missing.values()),
            "unexpected_units": sum(unexpected.values()),
            "mismatches": sum(missing.values()) + sum(unexpected.values()),
        },
        "roles": {
            role: {
                "expected": expected_roles.get(role, 0),
                "emitted": emitted_roles.get(role, 0),
            }
            for role in roles
        },
    }


def indirect_candidate_diagnostics(
    declarations: Iterable[RawJavaDeclaration],
) -> dict[str, object]:
    """Count one-hop local inheritance from a direct S8 extension point."""

    declarations = tuple(declarations)
    by_symbol: dict[str, list[RawJavaDeclaration]] = defaultdict(list)
    by_authority_symbol: dict[
        tuple[str, str], list[RawJavaDeclaration]
    ] = defaultdict(list)
    direct_by_symbol: dict[
        tuple[str, str], tuple[OracleObservation, ...]
    ] = {}
    for declaration in declarations:
        authority = _source_authority(declaration.source)
        by_symbol[declaration.symbol].append(declaration)
        by_authority_symbol[(authority, declaration.symbol)].append(declaration)
        direct = _direct_observations(declaration)
        if direct:
            direct_by_symbol[(authority, declaration.symbol)] = direct

    counts: Counter[str] = Counter()
    seen: set[tuple[object, ...]] = set()
    for declaration in declarations:
        own_contracts = {
            item.contract for item in _direct_observations(declaration)
        }
        for _, raw_type in declaration.direct_types:
            parsed = _java_type_reference(raw_type)
            if parsed is None:
                continue
            type_name, _ = parsed
            if _resolve_contract(type_name, declaration.imports) is not None:
                continue
            target = _resolve_local_type(
                type_name,
                declaration=declaration,
                by_symbol=by_symbol,
                by_authority_symbol=by_authority_symbol,
            )
            if target is None:
                continue
            target_key = (_source_authority(target.source), target.symbol)
            for inherited in direct_by_symbol.get(target_key, ()):
                if inherited.contract in own_contracts:
                    continue
                identity = (
                    declaration.source,
                    declaration.line,
                    declaration.symbol,
                    inherited.role,
                    target.symbol,
                )
                if identity in seen:
                    continue
                seen.add(identity)
                counts[inherited.role] += 1

    return {
        "one_hop_candidates": len(seen),
        "roles": {role: counts[role] for role in sorted(counts)},
    }


def _resolve_local_type(
    type_name: str,
    *,
    declaration: RawJavaDeclaration,
    by_symbol: dict[str, list[RawJavaDeclaration]],
    by_authority_symbol: dict[
        tuple[str, str], list[RawJavaDeclaration]
    ],
) -> RawJavaDeclaration | None:
    authority = _source_authority(declaration.source)
    candidate_symbols: list[str] = []
    if "." in type_name:
        candidate_symbols.append(type_name)
    else:
        if declaration.package:
            candidate_symbols.append(f"{declaration.package}.{type_name}")
        for imported in declaration.imports:
            if imported.endswith(".*"):
                candidate_symbols.append(f"{imported[:-2]}.{type_name}")
            elif imported.rsplit(".", 1)[-1] == type_name:
                candidate_symbols.append(imported)

    local_candidates: list[RawJavaDeclaration] = []
    global_candidates: list[RawJavaDeclaration] = []
    for symbol in dict.fromkeys(candidate_symbols):
        local_candidates.extend(
            by_authority_symbol.get((authority, symbol), ())
        )
        global_candidates.extend(by_symbol.get(symbol, ()))

    local_unique = {
        (item.source, item.line, item.symbol): item
        for item in local_candidates
    }
    if len(local_unique) == 1:
        return next(iter(local_unique.values()))

    global_unique = {
        (item.source, item.line, item.symbol): item
        for item in global_candidates
    }
    return next(iter(global_unique.values())) if len(global_unique) == 1 else None


def _source_authority(source: str) -> str:
    if source.startswith("core-customize/"):
        return "core-customize"
    if source.startswith("hybris/"):
        return "hybris"
    return source.split("/", 1)[0]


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
    """Run one direct-conformance scope with separate indirect diagnostics."""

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
    declarations = tuple(
        declaration
        for source in oracle_sources
        for declaration in raw_declarations(source)
    )
    expected = tuple(
        observation
        for declaration in declarations
        for observation in _direct_observations(declaration)
    )

    result = _build_indexer(
        scope=scope,
        repository=repository,
        revision=revision,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        max_total_bytes=max_total_bytes,
    ).index(workspace)
    telemetry = result.telemetry
    if telemetry.scan_truncated or not telemetry.scan_traversal_complete:
        raise RuntimeError(
            "S8 product scan is incomplete; increase limits instead of accepting "
            f"partial evidence: scope={scope}; reasons={telemetry.truncation_reasons!r}; "
            f"unvisited={telemetry.files_unvisited_due_to_truncation}"
        )

    return {
        "scope": scope,
        "documents": len(result.documents),
        "oracle_sources": len(oracle_sources),
        "java_declarations": len(declarations),
        "scan": {
            "files_discovered": telemetry.files_discovered,
            "files_evaluated": telemetry.files_evaluated,
            "files_eligible": telemetry.files_eligible,
            "files_read": telemetry.files_read,
            "scan_truncated": telemetry.scan_truncated,
            "scan_traversal_complete": telemetry.scan_traversal_complete,
            "truncation_reasons": list(telemetry.truncation_reasons),
        },
        "conformance": classify_conformance(
            expected=expected,
            emitted=emitted_observations(result.documents),
        ),
        "diagnostics": {
            "indirect_inheritance": indirect_candidate_diagnostics(declarations),
        },
    }


def run_calibration(
    workspace: Path,
    *,
    scopes: tuple[str, ...],
    repository: str,
    expected_revision: str,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
) -> dict[str, object]:
    """Run reproducible S8 direct conformance on one frozen corpus."""

    if not repository.strip():
        raise ValueError("calibration repository identity must be explicit")
    if not expected_revision.strip():
        raise ValueError("expected revision must be explicit")

    root = workspace.resolve(strict=True)
    revision = _git_revision(root)
    if revision != expected_revision:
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
            "source_kinds": ["*.java"],
            "scope_order": list(scopes),
            "project_owned_patterns": list(_PROJECT_PATTERNS),
            "direct_contracts": sorted(_CONTRACTS),
            "indirect_diagnostic": "one-hop-local-direct-base",
            "max_files": max_files,
            "max_file_bytes": max_file_bytes,
            "max_total_bytes": max_total_bytes,
        },
        "runs": runs,
        "mismatches": mismatches,
        "publishable": mismatches == 0,
        "interpretation": {
            "direct_declaration_conformance_only": True,
            "indirect_candidates_are_diagnostic_only": True,
            "transitive_inheritance_is_not_measured": True,
            "runtime_extension_registration_is_not_measured": True,
            "retrieval_ranking_is_not_measured": True,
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


def _valid_direct_shape(
    *,
    symbol_kind: str,
    contract: str,
    relation: str,
) -> bool:
    if symbol_kind == "interface":
        return relation == "extends" and contract != _EVENT_LISTENER
    if symbol_kind == "class":
        expected = "extends" if contract == _EVENT_LISTENER else "implements"
        return relation == expected
    return False


def _resolve_contract(type_name: str, imports: tuple[str, ...]) -> str | None:
    if type_name in _CONTRACTS:
        return type_name
    for contract in _CONTRACTS:
        simple = contract.rsplit(".", 1)[-1]
        wildcard = contract.rsplit(".", 1)[0] + ".*"
        if type_name == simple and (contract in imports or wildcard in imports):
            return contract
    return None


def _java_type_reference(value: str) -> tuple[str, tuple[str, ...]] | None:
    normalized = " ".join(value.split())
    if not normalized:
        return None
    opening = normalized.find("<")
    if opening < 0:
        return (normalized, ()) if _QUALIFIED.fullmatch(normalized) else None
    if not normalized.endswith(">"):
        return None
    base = normalized[:opening].strip()
    if _QUALIFIED.fullmatch(base) is None:
        return None
    arguments = _split_java_types(normalized[opening + 1:-1])
    if not arguments or any(
        not _well_formed_type_argument(item) for item in arguments
    ):
        return None
    return base, arguments


def _well_formed_type_argument(value: str) -> bool:
    normalized = " ".join(value.split())
    if not normalized or normalized != value:
        return False
    angle = square = round_depth = 0
    for character in normalized:
        if character == "<":
            angle += 1
        elif character == ">":
            angle -= 1
        elif character == "[":
            square += 1
        elif character == "]":
            square -= 1
        elif character == "(":
            round_depth += 1
        elif character == ")":
            round_depth -= 1
        if min(angle, square, round_depth) < 0:
            return False
    return angle == square == round_depth == 0


def _split_java_types(value: str) -> tuple[str, ...]:
    parts: list[str] = []
    start = 0
    angle = square = round_depth = 0
    for index, character in enumerate(value):
        if character == "<":
            angle += 1
        elif character == ">":
            angle -= 1
        elif character == "[":
            square += 1
        elif character == "]":
            square -= 1
        elif character == "(":
            round_depth += 1
        elif character == ")":
            round_depth -= 1
        elif character == "," and not any((angle, square, round_depth)):
            parts.append(" ".join(value[start:index].split()))
            start = index + 1
        if min(angle, square, round_depth) < 0:
            return ()
    if any((angle, square, round_depth)):
        return ()
    parts.append(" ".join(value[start:].split()))
    return tuple(parts)


def _direct_type_clauses(
    header: str,
) -> tuple[tuple[str, str], ...] | None:
    keywords = _top_level_keywords(header)
    if not keywords:
        return ()
    values: list[tuple[str, str]] = []
    for index, (_, end, keyword) in enumerate(keywords):
        if keyword == "permits":
            continue
        terminal = (
            keywords[index + 1][0]
            if index + 1 < len(keywords)
            else len(header)
        )
        raw = header[end:terminal].strip()
        if not raw:
            return None
        items = _split_java_types(raw)
        if not items or any(not item for item in items):
            return None
        values.extend((keyword, item) for item in items)
    return tuple(values)


def _top_level_keywords(header: str) -> tuple[tuple[int, int, str], ...]:
    values: list[tuple[int, int, str]] = []
    for match in re.finditer(r"\b(extends|implements|permits)\b", header):
        if _angle_depth_until(header, match.start()) == 0:
            values.append((match.start(), match.end(), match.group(1)))
    return tuple(values)


def _angle_depth_until(value: str, terminal: int) -> int:
    depth = 0
    for character in value[:terminal]:
        if character == "<":
            depth += 1
        elif character == ">":
            depth -= 1
            if depth < 0:
                return -1
    return depth


def _header_open_brace(masked: str, start: int) -> int | None:
    angle = square = round_depth = 0
    for index in range(start, len(masked)):
        character = masked[index]
        if character == "<":
            angle += 1
        elif character == ">":
            angle -= 1
        elif character == "[":
            square += 1
        elif character == "]":
            square -= 1
        elif character == "(":
            round_depth += 1
        elif character == ")":
            round_depth -= 1
        elif character == "{" and not any((angle, square, round_depth)):
            return index
        elif character == ";" and not any((angle, square, round_depth)):
            return None
        if min(angle, square, round_depth) < 0:
            return None
    return None


def _brace_depths(masked: str) -> list[int]:
    values = [0] * (len(masked) + 1)
    depth = 0
    for index, character in enumerate(masked):
        values[index] = depth
        if character == "{":
            depth += 1
        elif character == "}":
            depth = max(0, depth - 1)
    values[len(masked)] = depth
    return values


def _mask_java_non_code(content: str) -> str:
    chars = list(content)
    index = 0
    state = "code"
    while index < len(chars):
        current = content[index]
        following = content[index + 1] if index + 1 < len(chars) else ""

        if state == "code":
            if content.startswith('"""', index):
                chars[index:index + 3] = [" ", " ", " "]
                index += 3
                state = "text-block"
                continue
            if current == "/" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "line-comment"
                continue
            if current == "/" and following == "*":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "block-comment"
                continue
            if current == '"':
                chars[index] = " "
                index += 1
                state = "string"
                continue
            if current == "'":
                chars[index] = " "
                index += 1
                state = "char"
                continue
            index += 1
            continue

        if state == "line-comment":
            if current == "\n":
                state = "code"
            else:
                chars[index] = " "
            index += 1
            continue

        if state == "block-comment":
            if current == "*" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "code"
            else:
                if current != "\n":
                    chars[index] = " "
                index += 1
            continue

        if state == "text-block":
            if content.startswith('"""', index):
                chars[index:index + 3] = [" ", " ", " "]
                index += 3
                state = "code"
            else:
                if current != "\n":
                    chars[index] = " "
                index += 1
            continue

        quote = '"' if state == "string" else "'"
        if current == "\\":
            chars[index] = " "
            if index + 1 < len(chars):
                if content[index + 1] != "\n":
                    chars[index + 1] = " "
                index += 2
            else:
                index += 1
            continue
        if current == quote:
            chars[index] = " "
            index += 1
            state = "code"
            continue
        if current != "\n":
            chars[index] = " "
        index += 1

    return "".join(chars)


def _line_number(content: str, index: int) -> int:
    return content.count("\n", 0, max(0, index)) + 1


def _decorated_line_start(content: str, declaration_line: int) -> int:
    lines = content.splitlines()
    annotations = 0
    index = declaration_line - 2
    while index >= 0:
        stripped = lines[index].strip()
        if not stripped or not stripped.startswith("@"):
            break
        annotations += 1
        index -= 1
    return declaration_line - annotations


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate SAP Commerce S8 Java extension-point conformance."
    )
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--scope", choices=(*_SCOPES, "both"), default="both")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--expected-revision", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--max-files", type=int, default=100_000)
    parser.add_argument("--max-file-bytes", type=int, default=16_000_000)
    parser.add_argument("--max-total-bytes", type=int, default=1_500_000_000)
    return parser


def main() -> int:
    """Run the S8 calibration CLI and optionally persist aggregate JSON."""

    args = _parser().parse_args()
    scopes = _SCOPES if args.scope == "both" else (args.scope,)
    payload = run_calibration(
        args.workspace,
        scopes=scopes,
        repository=args.repository,
        expected_revision=args.expected_revision,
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
