"""Derived SAP Commerce project runtime views over canonical project/product evidence.

The runtime view does not copy or mutate indexed documents. It resolves one
project manifest/profile against independently indexed custom and SAP product
corpora, computes an exact extension dependency closure, and exposes a reusable
document scope for retrieval. Missing or ambiguous evidence remains explicit.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from agentsorch.knowledge.repository.indexing import KnowledgeDocument
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    SapCommerceExtensionPackEvidence,
    SapCommerceExtensionPathEvidence,
    SapCommerceExtensionSetEvidence,
    SapCommerceProjectManifestEvidence,
)
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    sap_commerce_evidence_from_document,
    sap_commerce_overlay_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    product_baseline_evidence_from_document,
)


SAP_COMMERCE_RUNTIME_VIEW_VERSION = "1"
_RUNTIME_RESOLUTION_SEMANTICS = "explicit-requires-plus-platform-foundation"


class SapCommerceRuntimeViewError(ValueError):
    """Raised when a project runtime view cannot be resolved authoritatively."""


@dataclass(frozen=True)
class SapCommerceRuntimeExtensionMember:
    """One exact extension selected into an effective runtime closure."""

    name: str
    activation: str
    distribution_kind: str
    source_kind: str
    source_repository: str
    source_ref: str
    root_path: str
    introduced_by: tuple[str, ...] = ()
    requires_extensions: tuple[str, ...] = ()

    def to_mapping(self) -> dict[str, object]:
        return {
            "name": self.name,
            "activation": self.activation,
            "distribution_kind": self.distribution_kind,
            "source_kind": self.source_kind,
            "source_repository": self.source_repository,
            "source_ref": self.source_ref,
            "root_path": self.root_path,
            "introduced_by": list(self.introduced_by),
            "requires_extensions": list(self.requires_extensions),
        }


@dataclass(frozen=True)
class SapCommerceRuntimeFoundation:
    """Always-required product scope that is not modeled as an extension."""

    name: str
    source_repository: str
    source_ref: str
    root_path: str
    product_version: str
    source_checksum: str

    def to_mapping(self) -> dict[str, object]:
        return {
            "name": self.name,
            "source_repository": self.source_repository,
            "source_ref": self.source_ref,
            "root_path": self.root_path,
            "product_version": self.product_version,
            "source_checksum": self.source_checksum,
        }


@dataclass(frozen=True)
class SapCommerceRuntimeResolutionIssue:
    """One unresolved runtime fact that prevents a complete authoritative view."""

    kind: str
    subject: str
    referenced_by: tuple[str, ...] = ()
    candidates: tuple[str, ...] = ()
    detail: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "subject": self.subject,
            "referenced_by": list(self.referenced_by),
            "candidates": list(self.candidates),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class SapCommerceProjectRuntimeView:
    """Project-specific scope over shared custom and SAP product canonical corpora."""

    project_repository: str
    profile: str
    product_version: str
    product_baseline_repository: str
    product_source_checksum: str
    extension_config_source_ref: str
    extension_config_path: str
    declared_extension_packs: tuple[SapCommerceExtensionPackEvidence, ...]
    extension_paths: tuple[SapCommerceExtensionPathEvidence, ...]
    direct_extensions: tuple[str, ...]
    effective_extensions: tuple[str, ...]
    members: tuple[SapCommerceRuntimeExtensionMember, ...]
    foundations: tuple[SapCommerceRuntimeFoundation, ...]
    issues: tuple[SapCommerceRuntimeResolutionIssue, ...]
    control_source_refs: tuple[str, ...]
    selected_document_count: int = 0
    selected_document_counts: tuple[tuple[str, int], ...] = ()
    version: str = SAP_COMMERCE_RUNTIME_VIEW_VERSION
    resolution_semantics: str = _RUNTIME_RESOLUTION_SEMANTICS

    @property
    def complete(self) -> bool:
        return not self.issues

    def to_mapping(self) -> dict[str, object]:
        return {
            "version": self.version,
            "resolution_semantics": self.resolution_semantics,
            "project_repository": self.project_repository,
            "profile": self.profile,
            "product": {
                "version": self.product_version,
                "baseline_repository": self.product_baseline_repository,
                "source_checksum": self.product_source_checksum,
            },
            "extension_config": {
                "source_ref": self.extension_config_source_ref,
                "path": self.extension_config_path,
                "paths": [item.to_mapping() for item in self.extension_paths],
            },
            "declared_extension_packs": [
                item.to_mapping() for item in self.declared_extension_packs
            ],
            "direct_extensions": list(self.direct_extensions),
            "effective_extensions": list(self.effective_extensions),
            "members": [item.to_mapping() for item in self.members],
            "foundations": [item.to_mapping() for item in self.foundations],
            "complete": self.complete,
            "issues": [item.to_mapping() for item in self.issues],
            "control_source_refs": list(self.control_source_refs),
            "selected_documents": {
                "total": self.selected_document_count,
                "by_repository": dict(self.selected_document_counts),
            },
        }


@dataclass(frozen=True)
class _ExtensionCandidate:
    name: str
    distribution_kind: str
    source_kind: str
    source_repository: str
    source_ref: str
    root_path: str
    requires_extensions: tuple[str, ...]


@dataclass(frozen=True)
class _SelectedExtensionSet:
    document: KnowledgeDocument
    evidence: SapCommerceExtensionSetEvidence


def build_sap_commerce_project_runtime_view(
    project_documents: Iterable[KnowledgeDocument],
    product_documents: Iterable[KnowledgeDocument],
    *,
    profile: str | None = None,
) -> SapCommerceProjectRuntimeView:
    """Resolve one project runtime scope from canonical project and product evidence.

    Resolution is deliberately exact. Explicit extension declarations are roots;
    only uniquely observed ``requires-extension`` targets are traversed. Autoload
    paths, missing extensions, duplicate extension identities, and product-version
    mismatches never trigger heuristic resolution.
    """

    project = tuple(project_documents)
    products = tuple(product_documents)
    project_repository = _single_repository(project, context="project corpus")
    manifest_document, manifest = _project_manifest(project)
    extension_set = _select_extension_set(
        project,
        manifest=manifest,
        requested_profile=profile,
    )
    baseline_documents, baseline_repository, baseline_checksum = _matching_product_baseline(
        products,
        product_version=manifest.commerce_suite_version,
    )

    candidates = _extension_candidate_index(project, baseline_documents)
    direct_extensions = _dedupe(extension_set.evidence.extensions)
    members, effective_extensions, issues = _resolve_extension_closure(
        direct_extensions,
        candidates,
    )
    issues.extend(_autoload_issues(extension_set.evidence.paths))

    foundations = _platform_foundations(
        baseline_documents,
        product_version=manifest.commerce_suite_version,
        product_repository=baseline_repository,
        source_checksum=baseline_checksum,
    )
    if not foundations:
        issues.append(
            SapCommerceRuntimeResolutionIssue(
                kind="platform-foundation-unavailable",
                subject="hybris/bin/platform",
                detail="matching SAP product baseline contains no canonical platform documents",
            )
        )

    view = SapCommerceProjectRuntimeView(
        project_repository=project_repository,
        profile=extension_set.evidence.profile,
        product_version=manifest.commerce_suite_version,
        product_baseline_repository=baseline_repository,
        product_source_checksum=baseline_checksum,
        extension_config_source_ref=extension_set.document.source_ref,
        extension_config_path=extension_set.document.path,
        declared_extension_packs=manifest.extension_packs,
        extension_paths=extension_set.evidence.paths,
        direct_extensions=direct_extensions,
        effective_extensions=effective_extensions,
        members=members,
        foundations=foundations,
        issues=tuple(issues),
        control_source_refs=_dedupe(
            (manifest_document.source_ref, extension_set.document.source_ref)
        ),
    )
    selected = select_sap_commerce_runtime_documents(view, project, baseline_documents)
    counts: dict[str, int] = defaultdict(int)
    for document in selected:
        counts[document.repository] += 1
    return replace(
        view,
        selected_document_count=len(selected),
        selected_document_counts=tuple(sorted(counts.items())),
    )


def select_sap_commerce_runtime_documents(
    view: SapCommerceProjectRuntimeView,
    project_documents: Iterable[KnowledgeDocument],
    product_documents: Iterable[KnowledgeDocument],
) -> tuple[KnowledgeDocument, ...]:
    """Select existing canonical documents without copying them into the runtime view."""

    roots = tuple(
        (member.source_repository, member.root_path) for member in view.members
    ) + tuple(
        (foundation.source_repository, foundation.root_path)
        for foundation in view.foundations
    )
    control_refs = frozenset(view.control_source_refs)
    selected: list[KnowledgeDocument] = []
    seen_ids: set[str] = set()
    for document in (*tuple(project_documents), *tuple(product_documents)):
        if document.id in seen_ids:
            continue
        if document.repository == view.product_baseline_repository:
            product_evidence = product_baseline_evidence_from_document(document)
            if (
                product_evidence is None
                or product_evidence.product_version != view.product_version
                or product_evidence.source_checksum != view.product_source_checksum
            ):
                continue
        include = document.source_ref in control_refs
        if not include:
            include = any(
                document.repository == repository and _path_is_within(document.path, root)
                for repository, root in roots
            )
        if not include and document.repository == view.project_repository:
            overlay = sap_commerce_overlay_evidence_from_document(document)
            if overlay is not None:
                target_path = f"hybris/bin/{overlay.target_bin_path.lstrip('/')}"
                include = any(_path_is_within(target_path, root) for _, root in roots)
        if include:
            seen_ids.add(document.id)
            selected.append(document)
    return tuple(selected)


def _project_manifest(
    documents: tuple[KnowledgeDocument, ...],
) -> tuple[KnowledgeDocument, SapCommerceProjectManifestEvidence]:
    observations: list[tuple[KnowledgeDocument, SapCommerceProjectManifestEvidence]] = []
    for document, evidence in _unique_sap_source_evidence(documents):
        if evidence.project_manifest is not None:
            observations.append((document, evidence.project_manifest))
    if not observations:
        raise SapCommerceRuntimeViewError("SAP Commerce project runtime view requires manifest.json")
    if len(observations) != 1:
        raise SapCommerceRuntimeViewError(
            "SAP Commerce project runtime view requires exactly one project manifest"
        )
    return observations[0]


def _select_extension_set(
    documents: tuple[KnowledgeDocument, ...],
    *,
    manifest: SapCommerceProjectManifestEvidence,
    requested_profile: str | None,
) -> _SelectedExtensionSet:
    sets: list[_SelectedExtensionSet] = []
    for document, evidence in _unique_sap_source_evidence(documents):
        if evidence.extension_set is not None:
            sets.append(_SelectedExtensionSet(document=document, evidence=evidence.extension_set))

    if requested_profile is not None:
        normalized = requested_profile.strip().casefold()
        if not normalized:
            raise SapCommerceRuntimeViewError("SAP Commerce runtime profile must not be empty")
        matches = [item for item in sets if item.evidence.profile.casefold() == normalized]
        return _single_extension_set(matches, f"profile {requested_profile!r}")

    configured = manifest.extension_config_location
    if configured:
        expected = _normalized_source_path(configured)
        matches = [
            item
            for item in sets
            if _normalized_source_path(item.document.path) == expected
        ]
        return _single_extension_set(matches, f"manifest extension config {configured!r}")

    if len(sets) == 1:
        return sets[0]
    raise SapCommerceRuntimeViewError(
        "SAP Commerce runtime profile is ambiguous without manifest useConfig.extensions"
    )


def _single_extension_set(
    matches: list[_SelectedExtensionSet],
    context: str,
) -> _SelectedExtensionSet:
    if not matches:
        raise SapCommerceRuntimeViewError(f"SAP Commerce extension set not found for {context}")
    if len(matches) != 1:
        raise SapCommerceRuntimeViewError(
            f"SAP Commerce extension set is ambiguous for {context}"
        )
    return matches[0]


def _matching_product_baseline(
    documents: tuple[KnowledgeDocument, ...],
    *,
    product_version: str,
) -> tuple[tuple[KnowledgeDocument, ...], str, str]:
    matched: list[KnowledgeDocument] = []
    repositories: set[str] = set()
    checksums: set[str] = set()
    for document in documents:
        evidence = product_baseline_evidence_from_document(document)
        if evidence is None or evidence.product_version != product_version:
            continue
        matched.append(document)
        repositories.add(document.repository)
        checksums.add(evidence.source_checksum)
    if not matched:
        raise SapCommerceRuntimeViewError(
            f"SAP Commerce product baseline {product_version!r} is not available"
        )
    if len(repositories) != 1:
        raise SapCommerceRuntimeViewError(
            f"SAP Commerce product baseline {product_version!r} resolves to multiple repositories"
        )
    if len(checksums) != 1:
        raise SapCommerceRuntimeViewError(
            f"SAP Commerce product baseline {product_version!r} has inconsistent source checksums"
        )
    return tuple(matched), next(iter(repositories)), next(iter(checksums))


def _extension_candidate_index(
    project_documents: tuple[KnowledgeDocument, ...],
    product_documents: tuple[KnowledgeDocument, ...],
) -> dict[str, tuple[_ExtensionCandidate, ...]]:
    values: dict[str, list[_ExtensionCandidate]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    for source_kind, documents in (
        ("project", project_documents),
        ("product-baseline", product_documents),
    ):
        for document, evidence in _unique_sap_source_evidence(documents):
            extension = evidence.extension
            if extension is None:
                continue
            key = (document.repository, document.source_ref, extension.name)
            if key in seen:
                continue
            seen.add(key)
            distribution_kind = extension.distribution_kind
            if source_kind == "product-baseline":
                product_evidence = product_baseline_evidence_from_document(document)
                if product_evidence is not None:
                    distribution_kind = product_evidence.distribution_kind
            values[extension.name].append(
                _ExtensionCandidate(
                    name=extension.name,
                    distribution_kind=distribution_kind,
                    source_kind=source_kind,
                    source_repository=document.repository,
                    source_ref=document.source_ref,
                    root_path=str(PurePosixPath(document.path).parent),
                    requires_extensions=_dedupe(extension.requires_extensions),
                )
            )
    return {name: tuple(items) for name, items in values.items()}


def _resolve_extension_closure(
    direct_extensions: tuple[str, ...],
    candidates: Mapping[str, tuple[_ExtensionCandidate, ...]],
) -> tuple[
    tuple[SapCommerceRuntimeExtensionMember, ...],
    tuple[str, ...],
    list[SapCommerceRuntimeResolutionIssue],
]:
    direct = frozenset(direct_extensions)
    queue: deque[str] = deque(direct_extensions)
    discovery_order: list[str] = list(direct_extensions)
    discovered: set[str] = set(direct_extensions)
    resolved: dict[str, _ExtensionCandidate] = {}
    parents: dict[str, set[str]] = defaultdict(set)
    issues: list[SapCommerceRuntimeResolutionIssue] = []
    attempted: set[str] = set()

    while queue:
        name = queue.popleft()
        if name in attempted:
            continue
        attempted.add(name)
        matches = candidates.get(name, ())
        referenced_by = tuple(sorted(parents.get(name, set())))
        if not matches:
            issues.append(
                SapCommerceRuntimeResolutionIssue(
                    kind="unresolved-extension",
                    subject=name,
                    referenced_by=referenced_by or ("extension-set",),
                )
            )
            continue
        if len(matches) != 1:
            issues.append(
                SapCommerceRuntimeResolutionIssue(
                    kind="ambiguous-extension",
                    subject=name,
                    referenced_by=referenced_by or ("extension-set",),
                    candidates=tuple(sorted(item.source_ref for item in matches)),
                )
            )
            continue

        candidate = matches[0]
        resolved[name] = candidate
        for dependency in candidate.requires_extensions:
            parents[dependency].add(name)
            if dependency not in discovered:
                discovered.add(dependency)
                discovery_order.append(dependency)
                queue.append(dependency)

    members: list[SapCommerceRuntimeExtensionMember] = []
    effective: list[str] = []
    for name in discovery_order:
        candidate = resolved.get(name)
        if candidate is None:
            continue
        effective.append(name)
        members.append(
            SapCommerceRuntimeExtensionMember(
                name=name,
                activation="direct" if name in direct else "transitive",
                distribution_kind=candidate.distribution_kind,
                source_kind=candidate.source_kind,
                source_repository=candidate.source_repository,
                source_ref=candidate.source_ref,
                root_path=candidate.root_path,
                introduced_by=tuple(sorted(parents.get(name, set()))),
                requires_extensions=candidate.requires_extensions,
            )
        )
    return tuple(members), tuple(effective), issues


def _autoload_issues(
    paths: tuple[SapCommerceExtensionPathEvidence, ...],
) -> list[SapCommerceRuntimeResolutionIssue]:
    issues: list[SapCommerceRuntimeResolutionIssue] = []
    for path in paths:
        if path.autoload is False:
            continue
        issues.append(
            SapCommerceRuntimeResolutionIssue(
                kind="autoload-path-unresolved",
                subject=path.directory,
                detail=(
                    "autoload path membership is not expanded without an explicit "
                    "materialized path-resolution contract"
                ),
            )
        )
    return issues


def _platform_foundations(
    documents: tuple[KnowledgeDocument, ...],
    *,
    product_version: str,
    product_repository: str,
    source_checksum: str,
) -> tuple[SapCommerceRuntimeFoundation, ...]:
    if not any(
        document.repository == product_repository
        and _path_is_within(document.path, "hybris/bin/platform")
        for document in documents
    ):
        return ()
    return (
        SapCommerceRuntimeFoundation(
            name="sap-commerce-platform",
            source_repository=product_repository,
            source_ref=f"sap-commerce://{product_version}",
            root_path="hybris/bin/platform",
            product_version=product_version,
            source_checksum=source_checksum,
        ),
    )


def _unique_sap_source_evidence(
    documents: tuple[KnowledgeDocument, ...],
) -> Iterator[tuple[KnowledgeDocument, SapCommerceEvidence]]:
    seen: set[tuple[str, str]] = set()
    for document in documents:
        evidence = sap_commerce_evidence_from_document(document)
        if evidence is None:
            continue
        key = (document.repository, document.source_ref)
        if key in seen:
            continue
        seen.add(key)
        yield document, evidence


def _single_repository(
    documents: tuple[KnowledgeDocument, ...],
    *,
    context: str,
) -> str:
    repositories = {item.repository for item in documents}
    if len(repositories) != 1:
        raise SapCommerceRuntimeViewError(f"{context} must contain exactly one repository")
    return next(iter(repositories))


def _path_is_within(path: str, root: str) -> bool:
    normalized_path = PurePosixPath(path).as_posix().strip("/")
    normalized_root = PurePosixPath(root).as_posix().strip("/")
    return normalized_path == normalized_root or normalized_path.startswith(normalized_root + "/")


def _normalized_source_path(value: str) -> str:
    return PurePosixPath(value.replace("\\", "/")).as_posix().lstrip("./")


def _dedupe(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item for item in values if item))
