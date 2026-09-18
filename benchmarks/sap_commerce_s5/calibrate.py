"""Calibrate SAP Commerce S5 exact resolution against a frozen repository corpus.

The harness measures exact / ambiguous / absent outcomes from canonical evidence
without changing the product runtime. It builds an independent declaration oracle
from typed canonical evidence, then checks whether the S5 resolver emitted an
``exact-unique`` relation exactly when the oracle sees one distinct declaration.

Only structural source kinds needed by S5 are admitted: Java, XML and ImpEx.
Raw source content is never written to the result artifact.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    KnowledgeDocument,
    RepositoryIndexConfig,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
    SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
    SapCommerceKnowledgePack,
    sap_commerce_topology_evidence_from_document,
    sap_commerce_type_system_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_impex_pack import (
    sap_commerce_impex_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_spring_pack import (
    sap_commerce_spring_evidence_from_document,
)
from agentsorch.knowledge.repository import sap_commerce_resolution as _sap_resolution
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


SAPCOMM_FROZEN_REVISION = "e16c79ad3179a7286b014d8dde8fe53a134caffa"
CALIBRATION_SCHEMA = "agentsorch.sap-commerce-s5-calibration/v1"
_CALIBRATION_SOURCE_PATTERNS = ("*.java", "*.xml", "*.impex")
_SCOPE_FULL = "full-checkout"
_SCOPE_CUSTOM = "custom-only"
_SCOPES = (_SCOPE_CUSTOM, _SCOPE_FULL)

_TYPE_KINDS = frozenset(
    {
        "extends",
        "typed_as",
        "source_type",
        "target_type",
        "element_type",
        "argument_type",
        "return_type",
    }
)
_SPRING_BEAN_KINDS = frozenset(
    {"parent_bean", "factory_bean", "depends_on", "references", "alias_of"}
)
_SPRING_JAVA_KINDS = frozenset({"implemented_by"})
_IMPEX_TYPE_KINDS = frozenset({"targets_type"})
_IMPEX_JAVA_KINDS = frozenset({"uses_processor", "uses_translator"})
_JAVA_DECLARATION_KINDS = frozenset({"class", "interface", "enum", "record"})
_TYPE_DECLARATION_KINDS = frozenset(
    {"item-type", "enum-type", "collection-type", "map-type"}
)


@dataclass(frozen=True)
class Observation:
    """One deduplicated source-level relationship to classify."""

    family: str
    kind: str
    target: str
    source_ref: str
    line_start: int
    line_end: int

    @property
    def identity(self) -> tuple[object, ...]:
        """Return a stable relation-observation identity across chunk overlap."""

        return (
            self.family,
            self.source_ref,
            self.line_start,
            self.line_end,
            self.kind,
            self.target,
        )


DeclarationIndex = dict[str, set[tuple[object, ...]]]


def _scope_include_patterns(
    scope: str,
    source_patterns: tuple[str, ...] = _CALIBRATION_SOURCE_PATTERNS,
) -> tuple[str, ...]:
    if scope == _SCOPE_FULL:
        return source_patterns
    if scope == _SCOPE_CUSTOM:
        return tuple(
            f"hybris/bin/custom/**/{pattern}" for pattern in source_patterns
        )
    raise ValueError(f"unsupported calibration scope: {scope!r}")


def _build_indexer(
    *,
    scope: str,
    repository: str,
    revision: str,
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
    source_patterns: tuple[str, ...] = _CALIBRATION_SOURCE_PATTERNS,
) -> SemanticDocumentRepositoryIndexer:
    pack = SapCommerceKnowledgePack()
    config = RepositoryIndexConfig(
        include_patterns=_scope_include_patterns(scope, source_patterns),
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


def _type_observations(document: KnowledgeDocument) -> tuple[Observation, ...]:
    units = sap_commerce_type_system_evidence_from_document(document) or ()
    values: list[Observation] = []
    for unit in units:
        evidence = unit.evidence
        relations: list[tuple[str, str]] = []
        if evidence.item_type is not None and evidence.item_type.extends:
            relations.append(("extends", evidence.item_type.extends))
        if evidence.attribute is not None and evidence.attribute.declared_type:
            relations.append(("typed_as", evidence.attribute.declared_type))
        if evidence.relation is not None:
            if evidence.relation.source.type_name:
                relations.append(("source_type", evidence.relation.source.type_name))
            if evidence.relation.target.type_name:
                relations.append(("target_type", evidence.relation.target.type_name))
        if evidence.collection_type is not None and evidence.collection_type.element_type:
            relations.append(("element_type", evidence.collection_type.element_type))
        if evidence.map_type is not None:
            if evidence.map_type.argument_type:
                relations.append(("argument_type", evidence.map_type.argument_type))
            if evidence.map_type.return_type:
                relations.append(("return_type", evidence.map_type.return_type))
        values.extend(
            Observation(
                family="type-system",
                kind=kind,
                target=target,
                source_ref=document.source_ref,
                line_start=unit.line_start,
                line_end=unit.line_end,
            )
            for kind, target in relations
        )
    return tuple(values)


def _spring_observations(document: KnowledgeDocument) -> tuple[Observation, ...]:
    units = sap_commerce_spring_evidence_from_document(document) or ()
    values: list[Observation] = []
    for unit in units:
        evidence = unit.evidence
        relations: list[tuple[str, str, str]] = []
        if evidence.bean is not None:
            bean = evidence.bean
            if bean.class_name:
                relations.append(("spring-java", "implemented_by", bean.class_name))
            if bean.parent:
                relations.append(("spring-bean", "parent_bean", bean.parent))
            if bean.factory_bean:
                relations.append(("spring-bean", "factory_bean", bean.factory_bean))
            relations.extend(("spring-bean", "depends_on", target) for target in bean.depends_on)
            explicit_refs: list[str] = []
            for property_reference in bean.property_references:
                explicit_refs.extend(property_reference.targets)
            explicit_refs.extend(bean.constructor_references)
            explicit_refs.extend(reference.target for reference in bean.namespace_references)
            relations.extend(
                ("spring-bean", "references", target)
                for target in dict.fromkeys(explicit_refs)
                if target
            )
        elif evidence.alias is not None:
            relations.append(("spring-bean", "alias_of", evidence.alias.name))
        elif evidence.namespace_wiring is not None:
            relations.extend(
                ("spring-bean", "references", target)
                for target in evidence.namespace_wiring.referenced_beans
            )
        elif evidence.collection_wiring is not None:
            relations.extend(
                ("spring-bean", "references", target)
                for target in evidence.collection_wiring.referenced_beans
            )
        values.extend(
            Observation(
                family=family,
                kind=kind,
                target=target,
                source_ref=document.source_ref,
                line_start=unit.line_start,
                line_end=unit.line_end,
            )
            for family, kind, target in relations
            if target
        )
    return tuple(values)


def _impex_observations(document: KnowledgeDocument) -> tuple[Observation, ...]:
    unit = sap_commerce_impex_evidence_from_document(document)
    if unit is None:
        return ()
    evidence = unit.evidence
    relations: list[tuple[str, str, str]] = [
        ("impex-type", "targets_type", evidence.item_type)
    ]
    if evidence.processor:
        relations.append(("impex-java", "uses_processor", evidence.processor))
    relations.extend(
        ("impex-java", "uses_translator", column.translator)
        for column in evidence.columns
        if column.translator
    )
    return tuple(
        Observation(
            family=family,
            kind=kind,
            target=target,
            source_ref=document.source_ref,
            line_start=unit.line_start,
            line_end=unit.line_end,
        )
        for family, kind, target in relations
        if target
    )


def _extension_observations(document: KnowledgeDocument) -> tuple[Observation, ...]:
    topology = sap_commerce_topology_evidence_from_document(document)
    if topology is None or topology.extension is None:
        return ()
    return tuple(
        Observation(
            family="extension",
            kind="depends_on",
            target=target,
            source_ref=document.source_ref,
            line_start=document.line_start,
            line_end=document.line_end,
        )
        for target in topology.extension.requires_extensions
        if target
    )


def collect_observations(documents: Iterable[KnowledgeDocument]) -> tuple[Observation, ...]:
    """Collect deduplicated source-level observations from typed canonical evidence."""

    by_identity: dict[tuple[object, ...], Observation] = {}
    for document in documents:
        for observation in (
            *_type_observations(document),
            *_spring_observations(document),
            *_impex_observations(document),
            *_extension_observations(document),
        ):
            by_identity.setdefault(observation.identity, observation)
    return tuple(by_identity[key] for key in sorted(by_identity, key=repr))


def _declaration_indexes(
    documents: Iterable[KnowledgeDocument],
) -> dict[str, DeclarationIndex]:
    type_index: DeclarationIndex = defaultdict(set)
    bean_index: DeclarationIndex = defaultdict(set)
    java_index: DeclarationIndex = defaultdict(set)
    extension_index: DeclarationIndex = defaultdict(set)
    explicit_aliases: set[tuple[str, str]] = set()

    for document in documents:
        for unit in sap_commerce_type_system_evidence_from_document(document) or ():
            evidence = unit.evidence
            symbol = evidence.symbol_name
            if evidence.kind in _TYPE_DECLARATION_KINDS and symbol and symbol != "unknown":
                type_index[symbol].add(
                    (
                        "sap-type",
                        document.source_ref,
                        unit.line_start,
                        unit.line_end,
                        evidence.kind,
                        symbol,
                    )
                )

        for unit in sap_commerce_spring_evidence_from_document(document) or ():
            evidence = unit.evidence
            if evidence.bean is not None and evidence.bean.identity_kind == "named":
                bean = evidence.bean
                identity = (
                    "spring-bean",
                    document.source_ref,
                    unit.line_start,
                    unit.line_end,
                    bean.name,
                )
                bean_index[bean.name].add(identity)
                for alias in bean.aliases:
                    bean_index[alias].add(identity)
            elif evidence.alias is not None:
                explicit_aliases.add((evidence.alias.alias, evidence.alias.name))

        symbol = document.evidence.symbol
        if document.language == "java" and symbol is not None:
            if symbol.kind in _JAVA_DECLARATION_KINDS:
                names: list[str] = []
                if symbol.qualified_name:
                    names.append(symbol.qualified_name)
                package = document.evidence.structure.package
                if package and symbol.name:
                    names.append(f"{package}.{symbol.name}")
                for name in dict.fromkeys(names):
                    java_index[name].add(
                        (
                            "java-type",
                            document.source_ref,
                            symbol.line_start,
                            symbol.line_end,
                            symbol.kind,
                            name,
                        )
                    )

        topology = sap_commerce_topology_evidence_from_document(document)
        if topology is not None and topology.extension is not None:
            name = topology.extension.name
            if name:
                extension_index[name].add(("sap-extension", document.source_ref, name))

    # Compute a monotonic alias closure independently from the product resolver.
    # Every declaration reachable through an alias chain remains a candidate;
    # uniqueness is decided only after the closure reaches a fixed point.
    for _ in range(len(explicit_aliases) + 1):
        changed = False
        for alias, target in sorted(explicit_aliases):
            candidates = bean_index.get(target, set())
            before = len(bean_index[alias])
            bean_index[alias].update(candidates)
            changed = changed or len(bean_index[alias]) != before
        if not changed:
            break

    return {
        "type-system": type_index,
        "spring-bean": bean_index,
        "spring-java": java_index,
        "impex-type": type_index,
        "impex-java": java_index,
        "extension": extension_index,
    }


def _resolver_emitted_exact(
    documents: Iterable[KnowledgeDocument],
    observation: Observation,
) -> bool:
    for document in documents:
        if document.source_ref != observation.source_ref:
            continue
        for relation in document.evidence.relations.semantic:
            if (
                relation.kind == observation.kind
                and relation.target == observation.target
                and relation.resolution == "exact-unique"
                and relation.evidence_basis == "canonical-corpus"
                and relation.target_document_id
                and relation.target_source_ref
                and relation.target_path
            ):
                return True
    return False


def _empty_bucket() -> dict[str, int]:
    return {
        "observations": 0,
        "exact": 0,
        "ambiguous": 0,
        "absent": 0,
        "resolver_mismatches": 0,
        "resolver_false_positives": 0,
        "resolver_false_negatives": 0,
    }


def classify_resolution(
    documents: tuple[KnowledgeDocument, ...],
) -> dict[str, object]:
    """Classify S5 observations with an independent declaration-count oracle."""

    observations = collect_observations(documents)
    indexes = _declaration_indexes(documents)
    resolver_bean_index = _sap_resolution._spring_bean_index(documents)
    total = _empty_bucket()
    families: dict[str, dict[str, object]] = {}
    mismatch_breakdown: Counter[str] = Counter()

    for observation in observations:
        candidates = indexes[observation.family].get(observation.target, set())
        if len(candidates) == 1:
            status = "exact"
        elif len(candidates) > 1:
            status = "ambiguous"
        else:
            status = "absent"

        emitted_exact = _resolver_emitted_exact(documents, observation)
        mismatch = emitted_exact != (status == "exact")
        false_positive = mismatch and emitted_exact
        false_negative = mismatch and not emitted_exact
        if mismatch and observation.family == "spring-bean":
            resolver_candidates = resolver_bean_index.get(observation.target, ())
            if len(resolver_candidates) == 1:
                resolver_index_status = "exact"
            elif len(resolver_candidates) > 1:
                resolver_index_status = "ambiguous"
            else:
                resolver_index_status = "absent"
            mismatch_breakdown[
                f"oracle={status};resolver_index={resolver_index_status}"
            ] += 1

        total["observations"] += 1
        total[status] += 1
        total["resolver_mismatches"] += int(mismatch)
        total["resolver_false_positives"] += int(false_positive)
        total["resolver_false_negatives"] += int(false_negative)

        family = families.setdefault(
            observation.family,
            {"summary": _empty_bucket(), "kinds": {}},
        )
        family_summary = family["summary"]
        assert isinstance(family_summary, dict)
        family_summary["observations"] += 1
        family_summary[status] += 1
        family_summary["resolver_mismatches"] += int(mismatch)
        family_summary["resolver_false_positives"] += int(false_positive)
        family_summary["resolver_false_negatives"] += int(false_negative)

        kinds = family["kinds"]
        assert isinstance(kinds, dict)
        kind_bucket = kinds.setdefault(observation.kind, _empty_bucket())
        kind_bucket["observations"] += 1
        kind_bucket[status] += 1
        kind_bucket["resolver_mismatches"] += int(mismatch)
        kind_bucket["resolver_false_positives"] += int(false_positive)
        kind_bucket["resolver_false_negatives"] += int(false_negative)

    return {
        "summary": total,
        "families": {
            family: {
                "summary": payload["summary"],
                "kinds": dict(sorted(payload["kinds"].items())),
            }
            for family, payload in sorted(families.items())
        },
        "mismatch_breakdown": dict(sorted(mismatch_breakdown.items())),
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
    """Return indexed source bytes once per canonical source, never once per chunk."""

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
    source_patterns: tuple[str, ...] = _CALIBRATION_SOURCE_PATTERNS,
) -> dict[str, object]:
    """Run one controlled corpus scope and return aggregate evidence only."""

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
        source_patterns=source_patterns,
    )
    result = indexer.index(workspace)
    telemetry = result.telemetry
    if telemetry.scan_truncated or not telemetry.scan_traversal_complete:
        raise RuntimeError(
            "calibration scan is incomplete; increase limits instead of publishing partial evidence: "
            f"scope={scope}; reasons={telemetry.truncation_reasons!r}; "
            f"unvisited={telemetry.files_unvisited_due_to_truncation}"
        )
    classified = classify_resolution(result.documents)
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
        "resolution": classified,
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
    source_patterns: tuple[str, ...] = _CALIBRATION_SOURCE_PATTERNS,
    diagnostic_only: bool = False,
) -> dict[str, object]:
    """Run reproducible S5 calibration for one or more controlled corpus scopes."""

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
            source_patterns=source_patterns,
        )
        for scope in scopes
    ]
    mismatch_total = sum(
        int(run["resolution"]["summary"]["resolver_mismatches"])
        for run in runs
    )
    return {
        "schema": CALIBRATION_SCHEMA,
        "corpus": {
            "repository": repository,
            "revision": revision,
        },
        "controlled_variables": {
            "source_kinds": list(source_patterns),
            "scope_order": list(scopes),
            "max_files": max_files,
            "max_file_bytes": max_file_bytes,
            "max_total_bytes": max_total_bytes,
        },
        "runs": runs,
        "resolver_mismatches": mismatch_total,
        "diagnostic_only": diagnostic_only,
        "publishable": mismatch_total == 0 and not diagnostic_only,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate SAP Commerce S5 exact resolution against a frozen corpus."
    )
    parser.add_argument("workspace", type=Path)
    parser.add_argument(
        "--scope",
        choices=(*_SCOPES, "both"),
        default="both",
    )
    parser.add_argument("--repository", default="oalangomes/sapcomm")
    parser.add_argument(
        "--expected-revision",
        default=SAPCOMM_FROZEN_REVISION,
        help="fail closed when corpus HEAD differs; pass an empty string to disable",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--max-files", type=int, default=100_000)
    parser.add_argument("--max-file-bytes", type=int, default=16_000_000)
    parser.add_argument("--max-total-bytes", type=int, default=1_500_000_000)
    parser.add_argument(
        "--spring-only-diagnostic",
        action="store_true",
        help="admit only XML to diagnose Spring resolver mismatches; never publish this run",
    )
    return parser


def main() -> int:
    """Run the CLI and optionally persist deterministic aggregate JSON."""

    args = _parser().parse_args()
    scopes = _SCOPES if args.scope == "both" else (args.scope,)
    expected_revision = args.expected_revision or None
    source_patterns = ("*.xml",) if args.spring_only_diagnostic else _CALIBRATION_SOURCE_PATTERNS
    payload = run_calibration(
        args.workspace,
        scopes=scopes,
        repository=args.repository,
        expected_revision=expected_revision,
        max_files=args.max_files,
        max_file_bytes=args.max_file_bytes,
        max_total_bytes=args.max_total_bytes,
        source_patterns=source_patterns,
        diagnostic_only=args.spring_only_diagnostic,
    )
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    if payload["diagnostic_only"]:
        return 0
    return 0 if payload["publishable"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
