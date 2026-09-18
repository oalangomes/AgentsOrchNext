"""Calibrate S6 SAP Commerce Java/OCC evidence against generic canonical facts."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    KnowledgeDocument,
    RepositoryIndexConfig,
)
from agentsorch.knowledge.repository.sap_commerce_java_pack import (
    sap_commerce_java_role_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
    SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
    SapCommerceKnowledgePack,
)
from agentsorch.knowledge.repository.semantic_indexing import SemanticDocumentRepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors

FROZEN_REVISION = "e16c79ad3179a7286b014d8dde8fe53a134caffa"
CALIBRATION_SCHEMA = "agentsorch.sap-commerce-s6-calibration/v1"
_SCOPE_CUSTOM = "custom-only"
_SCOPE_FULL = "full-checkout"
_SCOPES = (_SCOPE_CUSTOM, _SCOPE_FULL)

_API_VERSION = "de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion"
_REQUEST_MAPPING_OVERRIDE = (
    "de.hybris.platform.commerceservices.request.mapping.annotation.RequestMappingOverride"
)
_SITE_CHANNEL_RESTRICTION = (
    "de.hybris.platform.commercewebservicescommons.annotation.SiteChannelRestriction"
)
_SPRING_CONTROLLER = "org.springframework.stereotype.Controller"
_SPRING_REST_CONTROLLER = "org.springframework.web.bind.annotation.RestController"
_LITERAL_API_VERSION = re.compile(r'^(?:value\\s*=\\s*)?"([^"\\\\]*)"

def _scope_include_patterns(scope: str) -> tuple[str, ...]:
    if scope == _SCOPE_FULL:
        return ("*.java",)
    if scope == _SCOPE_CUSTOM:
        return ("hybris/bin/custom/**/*.java",)
    raise ValueError(f"unsupported calibration scope: {scope!r}")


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
        include_patterns=_scope_include_patterns(scope),
        exclude_patterns=tuple(
            dict.fromkeys(
                (
                    *DEFAULT_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
                )
            )
        ),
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


def _matching_annotation(
    annotations: tuple[str, ...],
    fqcn: str,
    imports: tuple[str, ...],
) -> str | None:
    simple = fqcn.rsplit(".", 1)[-1]
    wildcard = fqcn.rsplit(".", 1)[0] + ".*"
    imported = fqcn in imports or wildcard in imports
    for annotation in annotations:
        head = annotation.split("(", 1)[0].strip()
        if head == fqcn or (imported and head == simple):
            return annotation
    return None


def _controller_basis(document: KnowledgeDocument) -> bool:
    if any(route.framework == "spring-mvc" for route in document.evidence.behavior.routes):
        return True
    symbol = document.evidence.symbol
    if symbol is None:
        return False
    imports = document.evidence.structure.import_sources
    return any(
        _matching_annotation(symbol.annotations, annotation, imports) is not None
        for annotation in (_SPRING_CONTROLLER, _SPRING_REST_CONTROLLER)
    )


def _expected_occ_payload(
    document: KnowledgeDocument,
) -> tuple[tuple[str, ...], str | None]:
    symbol = document.evidence.symbol
    if symbol is None:
        return (), None
    imports = document.evidence.structure.import_sources
    api_annotation = _matching_annotation(symbol.annotations, _API_VERSION, imports)
    values: list[str] = []
    if api_annotation is not None:
        values.append("api-version")
    if any(
        _matching_annotation(method.annotations, _REQUEST_MAPPING_OVERRIDE, imports)
        is not None
        for method in document.evidence.behavior.methods
    ):
        values.append("request-mapping-override")
    if any(
        _matching_annotation(method.annotations, _SITE_CHANNEL_RESTRICTION, imports)
        is not None
        for method in document.evidence.behavior.methods
    ):
        values.append("site-channel-restriction")
    return tuple(values), _expected_api_version(api_annotation)


def _expected_api_version(annotation: str | None) -> str | None:
    if annotation is None or "(" not in annotation or not annotation.endswith(")"):
        return None
    arguments = annotation.split("(", 1)[1][:-1].strip()
    match = _LITERAL_API_VERSION.fullmatch(arguments)
    return match.group(1) if match is not None else None


def _declaration_documents(
    documents: Iterable[KnowledgeDocument],
) -> tuple[KnowledgeDocument, ...]:
    values: dict[tuple[object, ...], KnowledgeDocument] = {}
    for document in documents:
        if document.language != "java":
            continue
        symbol = document.evidence.symbol
        if symbol is None or symbol.kind != "class":
            continue
        if not document.line_start <= symbol.line_start <= document.line_end:
            continue
        identity = (
            document.source_ref,
            symbol.line_start,
            symbol.line_end,
            symbol.qualified_name or symbol.name,
        )
        values.setdefault(identity, document)
    return tuple(values.values())


def classify_conformance(
    documents: Iterable[KnowledgeDocument],
) -> dict[str, object]:
    """Compare the full expected S6 payload with emitted canonical evidence."""

    declarations = _declaration_documents(documents)
    marker_counts: Counter[str] = Counter()
    expected = 0
    emitted = 0
    false_positive = 0
    false_negative = 0
    signal_mismatches = 0
    api_version_mismatches = 0
    duplicate_units = 0
    controller_candidates = 0
    unknown_controllers = 0
    api_version_literal = 0
    api_version_unknown = 0

    for document in declarations:
        basis = _controller_basis(document)
        signals, expected_api_version = _expected_occ_payload(document)
        if basis:
            controller_candidates += 1
        if basis and not signals:
            unknown_controllers += 1
        for signal in signals:
            marker_counts[signal] += 1

        should_emit = basis and bool(signals)
        units = sap_commerce_java_role_evidence_from_document(document) or ()
        did_emit = bool(units)
        expected += int(should_emit)
        emitted += int(did_emit)
        false_positive += int(did_emit and not should_emit)
        false_negative += int(should_emit and not did_emit)

        if len(units) > 1:
            duplicate_units += 1
            continue
        if not units:
            continue

        observed = units[0].evidence
        if observed.role != "occ-controller":
            raise ValueError(f"unexpected S6 role during calibration: {observed.role!r}")
        if should_emit and observed.signals != signals:
            signal_mismatches += 1
        if should_emit and observed.api_version != expected_api_version:
            api_version_mismatches += 1
        if observed.api_version is None:
            if "api-version" in observed.signals:
                api_version_unknown += 1
        else:
            api_version_literal += 1

    mismatch_total = (
        false_positive
        + false_negative
        + signal_mismatches
        + api_version_mismatches
        + duplicate_units
    )
    return {
        "summary": {
            "java_class_declarations": len(declarations),
            "structural_controller_candidates": controller_candidates,
            "expected_occ_roles": expected,
            "emitted_occ_roles": emitted,
            "unknown_structural_controllers": unknown_controllers,
            "false_positives": false_positive,
            "false_negatives": false_negative,
            "signal_mismatches": signal_mismatches,
            "api_version_mismatches": api_version_mismatches,
            "duplicate_units": duplicate_units,
            "mismatches": mismatch_total,
            "api_version_literal": api_version_literal,
            "api_version_unknown": api_version_unknown,
        },
        "signals": {
            signal: marker_counts.get(signal, 0)
            for signal in (
                "api-version",
                "request-mapping-override",
                "site-channel-restriction",
            )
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


def _indexed_source_bytes(documents: Iterable[KnowledgeDocument]) -> int:
    by_source: dict[str, int] = {}
    for document in documents:
        raw_size = document.metadata.get("source_size_bytes")
        if isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 0:
            continue
        previous = by_source.get(document.source_ref)
        if previous is None or raw_size > previous:
            by_source[document.source_ref] = raw_size
    return sum(by_source.values())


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
    """Run one Java-only S6 conformance scope and emit aggregate evidence only."""

    pack = SapCommerceKnowledgePack()
    if not pack.matches(workspace):
        raise ValueError("calibration corpus is not recognized as SAP Commerce")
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
            "calibration scan is incomplete; increase limits instead of accepting partial "\n            "evidence: "
            f"scope={scope}; reasons={telemetry.truncation_reasons!r}; "
            f"unvisited={telemetry.files_unvisited_due_to_truncation}"
        )
    return {
        "scope": scope,
        "documents": len(result.documents),
        "scan": {
            "files_discovered": telemetry.files_discovered,
            "files_evaluated": telemetry.files_evaluated,
            "files_eligible": telemetry.files_eligible,
            "files_read": telemetry.files_read,
            "bytes_read": _indexed_source_bytes(result.documents),
            "scan_truncated": telemetry.scan_truncated,
            "scan_traversal_complete": telemetry.scan_traversal_complete,
            "truncation_reasons": list(telemetry.truncation_reasons),
        },
        "conformance": classify_conformance(result.documents),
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
    """Run reproducible S6 conformance against a frozen SAP Commerce corpus."""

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
            "source_kinds": ["*.java"],
            "scope_order": list(scopes),
            "max_files": max_files,
            "max_file_bytes": max_file_bytes,
            "max_total_bytes": max_total_bytes,
        },
        "runs": runs,
        "mismatches": mismatches,
        "publishable": mismatches == 0,
        "interpretation": {
            "unknown_structural_controllers_are_not_false_negatives": True,
            "coverage_is_diagnostic_not_occ_ground_truth": True,
        },
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate SAP Commerce S6 Java/OCC evidence against frozen canonical facts."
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
    """Run the CLI and optionally persist deterministic aggregate JSON."""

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
)


def _scope_include_patterns(scope: str) -> tuple[str, ...]:
    if scope == _SCOPE_FULL:
        return ("*.java",)
    if scope == _SCOPE_CUSTOM:
        return ("hybris/bin/custom/**/*.java",)
    raise ValueError(f"unsupported calibration scope: {scope!r}")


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
        include_patterns=_scope_include_patterns(scope),
        exclude_patterns=tuple(
            dict.fromkeys(
                (
                    *DEFAULT_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
                )
            )
        ),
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


def _matching_annotation(
    annotations: tuple[str, ...],
    fqcn: str,
    imports: tuple[str, ...],
) -> bool:
    simple = fqcn.rsplit(".", 1)[-1]
    wildcard = fqcn.rsplit(".", 1)[0] + ".*"
    imported = fqcn in imports or wildcard in imports
    return any(
        annotation.split("(", 1)[0].strip() == fqcn
        or (imported and annotation.split("(", 1)[0].strip() == simple)
        for annotation in annotations
    )


def _controller_basis(document: KnowledgeDocument) -> bool:
    if any(route.framework == "spring-mvc" for route in document.evidence.behavior.routes):
        return True
    symbol = document.evidence.symbol
    if symbol is None:
        return False
    imports = document.evidence.structure.import_sources
    return any(
        _matching_annotation(symbol.annotations, annotation, imports)
        for annotation in (_SPRING_CONTROLLER, _SPRING_REST_CONTROLLER)
    )


def _signals(document: KnowledgeDocument) -> tuple[str, ...]:
    symbol = document.evidence.symbol
    if symbol is None:
        return ()
    imports = document.evidence.structure.import_sources
    values: list[str] = []
    if _matching_annotation(symbol.annotations, _API_VERSION, imports):
        values.append("api-version")
    if any(
        _matching_annotation(method.annotations, _REQUEST_MAPPING_OVERRIDE, imports)
        for method in document.evidence.behavior.methods
    ):
        values.append("request-mapping-override")
    if any(
        _matching_annotation(method.annotations, _SITE_CHANNEL_RESTRICTION, imports)
        for method in document.evidence.behavior.methods
    ):
        values.append("site-channel-restriction")
    return tuple(values)


def _declaration_documents(
    documents: Iterable[KnowledgeDocument],
) -> tuple[KnowledgeDocument, ...]:
    values: dict[tuple[object, ...], KnowledgeDocument] = {}
    for document in documents:
        if document.language != "java":
            continue
        symbol = document.evidence.symbol
        if symbol is None or symbol.kind != "class":
            continue
        if not document.line_start <= symbol.line_start <= document.line_end:
            continue
        identity = (
            document.source_ref,
            symbol.line_start,
            symbol.line_end,
            symbol.qualified_name or symbol.name,
        )
        values.setdefault(identity, document)
    return tuple(values.values())


def classify_conformance(
    documents: Iterable[KnowledgeDocument],
) -> dict[str, object]:
    """Compare expected S6 role specialization with emitted canonical evidence."""

    declarations = _declaration_documents(documents)
    marker_counts: Counter[str] = Counter()
    expected = 0
    emitted = 0
    false_positive = 0
    false_negative = 0
    controller_candidates = 0
    unknown_controllers = 0
    api_version_literal = 0
    api_version_unknown = 0

    for document in declarations:
        basis = _controller_basis(document)
        signals = _signals(document)
        if basis:
            controller_candidates += 1
        if basis and not signals:
            unknown_controllers += 1
        for signal in signals:
            marker_counts[signal] += 1

        should_emit = basis and bool(signals)
        units = sap_commerce_java_role_evidence_from_document(document) or ()
        did_emit = bool(units)
        expected += int(should_emit)
        emitted += int(did_emit)
        false_positive += int(did_emit and not should_emit)
        false_negative += int(should_emit and not did_emit)

        if units:
            if len(units) != 1:
                raise ValueError(\n                    "S6 calibration expected at most one Java role unit per declaration"\n                )
            observed = units[0].evidence
            if observed.role != "occ-controller":
                raise ValueError(f"unexpected S6 role during calibration: {observed.role!r}")
            if observed.api_version is None:
                if "api-version" in observed.signals:
                    api_version_unknown += 1
            else:
                api_version_literal += 1

    return {
        "summary": {
            "java_class_declarations": len(declarations),
            "structural_controller_candidates": controller_candidates,
            "expected_occ_roles": expected,
            "emitted_occ_roles": emitted,
            "unknown_structural_controllers": unknown_controllers,
            "false_positives": false_positive,
            "false_negatives": false_negative,
            "mismatches": false_positive + false_negative,
            "api_version_literal": api_version_literal,
            "api_version_unknown": api_version_unknown,
        },
        "signals": {
            signal: marker_counts.get(signal, 0)
            for signal in (
                "api-version",
                "request-mapping-override",
                "site-channel-restriction",
            )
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


def _indexed_source_bytes(documents: Iterable[KnowledgeDocument]) -> int:
    by_source: dict[str, int] = {}
    for document in documents:
        raw_size = document.metadata.get("source_size_bytes")
        if isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 0:
            continue
        previous = by_source.get(document.source_ref)
        if previous is None or raw_size > previous:
            by_source[document.source_ref] = raw_size
    return sum(by_source.values())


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
    """Run one Java-only S6 conformance scope and emit aggregate evidence only."""

    pack = SapCommerceKnowledgePack()
    if not pack.matches(workspace):
        raise ValueError("calibration corpus is not recognized as SAP Commerce")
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
            "calibration scan is incomplete; increase limits instead of accepting partial "\n            "evidence: "
            f"scope={scope}; reasons={telemetry.truncation_reasons!r}; "
            f"unvisited={telemetry.files_unvisited_due_to_truncation}"
        )
    return {
        "scope": scope,
        "documents": len(result.documents),
        "scan": {
            "files_discovered": telemetry.files_discovered,
            "files_evaluated": telemetry.files_evaluated,
            "files_eligible": telemetry.files_eligible,
            "files_read": telemetry.files_read,
            "bytes_read": _indexed_source_bytes(result.documents),
            "scan_truncated": telemetry.scan_truncated,
            "scan_traversal_complete": telemetry.scan_traversal_complete,
            "truncation_reasons": list(telemetry.truncation_reasons),
        },
        "conformance": classify_conformance(result.documents),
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
    """Run reproducible S6 conformance against a frozen SAP Commerce corpus."""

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
            "source_kinds": ["*.java"],
            "scope_order": list(scopes),
            "max_files": max_files,
            "max_file_bytes": max_file_bytes,
            "max_total_bytes": max_total_bytes,
        },
        "runs": runs,
        "mismatches": mismatches,
        "publishable": mismatches == 0,
        "interpretation": {
            "unknown_structural_controllers_are_not_false_negatives": True,
            "coverage_is_diagnostic_not_occ_ground_truth": True,
        },
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate SAP Commerce S6 Java/OCC evidence against frozen canonical facts."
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
    """Run the CLI and optionally persist deterministic aggregate JSON."""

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
