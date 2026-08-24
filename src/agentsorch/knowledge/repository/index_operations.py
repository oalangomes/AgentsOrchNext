"""Read-only operational views over repository indexing state.

Part 7 exposes status, inspection, and dry-run behavior without creating a
parallel indexing runtime. The operations reuse the repository-local policy,
canonical indexer, indexing fingerprint, Git delta detector, and persisted Solr
snapshot established by the previous indexing deliveries.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from agentsorch.knowledge.search import KnowledgeSearchError
from agentsorch.knowledge.repository.corpus_diagnostics import analyze_corpus_duplication
from agentsorch.knowledge.repository.document_incremental import (
    DocumentAwareGitSolrSynchronizer,
)
from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.document_policy import (
    RepositoryDocumentIndexPolicy,
    load_repository_document_index_policy,
)
from agentsorch.knowledge.repository.html import HtmlStructuralExtractor
from agentsorch.knowledge.repository.incremental import (
    GitDeltaPlan,
    GitRepositoryChangeDetector,
)
from agentsorch.knowledge.repository.index_contract import (
    bind_indexing_contract_store,
    indexing_contract_fingerprint,
    snapshot_indexing_fingerprint,
    snapshot_mapping,
)
from agentsorch.knowledge.repository.index_policy import (
    RepositoryIndexPolicy,
    load_repository_index_policy,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexResult, RepositoryIndexer
from agentsorch.knowledge.repository.sap_commerce_detection import is_sap_commerce_workspace
from agentsorch.knowledge.repository.sap_commerce_indexing import SapCommerceRepositoryIndexer
from agentsorch.knowledge.repository.shell import ShellStructuralExtractor
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors
from agentsorch.knowledge.backends.solr import SolrIndexSnapshot, SolrIndexStore


_REBUILDABLE_SNAPSHOT_ERRORS = frozenset(
    {"snapshot_missing", "schema_mismatch", "response_parsing_failure"}
)
_SAP_COMMERCE_DEFAULT_INCLUDE_PATTERNS = ("*.impex",)
_SAP_COMMERCE_DEFAULT_MAX_FILES = 10_000
_SAP_COMMERCE_DEFAULT_MAX_TOTAL_BYTES = 128_000_000


@dataclass(frozen=True)
class RepositoryIndexRuntime:
    """Resolved indexing runtime for one materialized repository snapshot."""

    workspace: Path
    repository: str
    branch: str | None
    revision: str | None
    policy: RepositoryIndexPolicy
    document_policy: RepositoryDocumentIndexPolicy
    indexer: RepositoryIndexer
    fingerprint: str

    def to_mapping(self) -> dict[str, object]:
        document_extractors = getattr(self.indexer, "document_extractors", {})
        return {
            "repository": {
                "id": self.repository,
                "workspace": str(self.workspace),
                "branch": self.branch,
                "revision": self.revision,
            },
            "indexing": {
                "fingerprint": self.fingerprint,
                "extractors": sorted(self.indexer.symbol_extractors),
                "document_extractors": sorted(document_extractors),
            },
            "policy": self.policy.to_mapping(),
            "document_policy": self.document_policy.to_mapping(),
        }


def _sap_commerce_default_config(config: RepositoryIndexConfig) -> RepositoryIndexConfig:
    """Apply bounded SAP defaults when no repository-local policy overrides them."""

    include_patterns = tuple(
        dict.fromkeys((*config.include_patterns, *_SAP_COMMERCE_DEFAULT_INCLUDE_PATTERNS))
    )
    return replace(
        config,
        include_patterns=include_patterns,
        max_files=max(config.max_files, _SAP_COMMERCE_DEFAULT_MAX_FILES),
        max_total_bytes=max(config.max_total_bytes, _SAP_COMMERCE_DEFAULT_MAX_TOTAL_BYTES),
    )


def prepare_repository_index_runtime(
    workspace: Path,
    *,
    repository: str,
    branch: str | None,
    revision: str | None,
) -> RepositoryIndexRuntime:
    """Resolve repository-local policy and construct the canonical indexer."""

    root = workspace.resolve(strict=True)
    policy = load_repository_index_policy(root)
    document_policy = load_repository_document_index_policy(root)
    registry = default_structural_symbol_extractors()
    registry["shell"] = ShellStructuralExtractor()
    registry["html"] = HtmlStructuralExtractor()
    extractors = policy.select_extractors(registry)
    sap_commerce = is_sap_commerce_workspace(root)
    indexer_type = SapCommerceRepositoryIndexer if sap_commerce else DocumentRepositoryIndexer
    config = policy.config_for(
        repository=repository,
        branch=branch,
        revision=revision,
    )
    if sap_commerce and policy.source is None:
        config = _sap_commerce_default_config(config)
    indexer = indexer_type(
        config,
        symbol_extractors=extractors,
        document_policy=document_policy,
    )
    if policy.enabled_extractors is not None:
        # RepositoryIndexer keeps a legacy Python fallback when callers do not
        # provide a registry. A repository policy is an explicit registry, so
        # it must be authoritative even when Python is intentionally disabled.
        indexer.symbol_extractors = dict(extractors)
    return RepositoryIndexRuntime(
        workspace=root,
        repository=repository,
        branch=branch,
        revision=revision,
        policy=policy,
        document_policy=document_policy,
        indexer=indexer,
        fingerprint=indexing_contract_fingerprint(indexer),
    )


def repository_index_status(
    store: SolrIndexStore,
    runtime: RepositoryIndexRuntime,
    *,
    detector: GitRepositoryChangeDetector | None = None,
) -> dict[str, object]:
    """Return a cheap repository/snapshot compatibility and freshness view."""

    bound = bind_indexing_contract_store(store, runtime.indexer)
    snapshot, snapshot_error = _load_snapshot_optional(bound, runtime.repository)
    payload = runtime.to_mapping()

    if snapshot is None:
        payload["snapshot"] = None
        payload["compatibility"] = {
            "status": "missing",
            "reason": snapshot_error.category if snapshot_error is not None else "snapshot_missing",
        }
        return payload

    expected_fingerprint = runtime.fingerprint
    observed_fingerprint = snapshot_indexing_fingerprint(snapshot)
    compatibility = (
        "compatible"
        if observed_fingerprint == expected_fingerprint
        else "stale_indexing_contract"
    )
    payload["snapshot"] = snapshot_mapping(snapshot)
    payload["compatibility"] = {
        "status": compatibility,
        "expected_fingerprint": expected_fingerprint,
        "observed_fingerprint": observed_fingerprint,
    }
    if detector is not None:
        payload["git_delta"] = detector.plan(
            runtime.workspace,
            previous_revision=snapshot.revision,
        ).to_mapping()
    return payload


def repository_index_inspect(
    runtime: RepositoryIndexRuntime,
    *,
    previous_documents: Iterable[object] = (),
) -> dict[str, object]:
    """Inspect canonical indexing output without persisting it."""

    previous = tuple(
        item for item in previous_documents if hasattr(item, "repository")
    )
    result = runtime.indexer.index(
        runtime.workspace,
        previous_documents=previous,  # type: ignore[arg-type]
    )
    return {
        **runtime.to_mapping(),
        "result": result.to_mapping(),
        "duplication": analyze_corpus_duplication(result.documents).to_mapping(),
    }


def repository_index_dry_run(
    runtime: RepositoryIndexRuntime,
    store: SolrIndexStore,
    *,
    detector: GitRepositoryChangeDetector | None = None,
) -> dict[str, object]:
    """Compute a repository indexing plan without writing to Solr."""

    bound = bind_indexing_contract_store(store, runtime.indexer)
    snapshot, snapshot_error = _load_snapshot_optional(bound, runtime.repository)
    previous_documents: tuple[object, ...] = ()
    if snapshot is not None:
        previous_documents = tuple(bound.load_repository_documents(runtime.repository))

    result = runtime.indexer.index(
        runtime.workspace,
        previous_documents=previous_documents,  # type: ignore[arg-type]
    )
    git_delta: GitDeltaPlan | None = None
    if snapshot is not None and detector is not None:
        git_delta = detector.plan(
            runtime.workspace,
            previous_revision=snapshot.revision,
        )

    payload = runtime.to_mapping()
    payload["snapshot"] = None if snapshot is None else snapshot_mapping(snapshot)
    payload["snapshot_error"] = (
        None if snapshot_error is None else snapshot_error.category
    )
    payload["git_delta"] = None if git_delta is None else git_delta.to_mapping()
    payload["changes"] = result.changes.to_mapping()
    payload["telemetry"] = result.telemetry.to_mapping()
    payload["duplication"] = analyze_corpus_duplication(result.documents).to_mapping()
    payload["would_persist"] = bool(
        result.changes.added or result.changes.updated or result.changes.removed
    )
    return payload


def _load_snapshot_optional(
    store: SolrIndexStore,
    repository: str,
) -> tuple[SolrIndexSnapshot | None, KnowledgeSearchError | None]:
    try:
        return store.load_snapshot(repository), None
    except KnowledgeSearchError as exc:
        if exc.category in _REBUILDABLE_SNAPSHOT_ERRORS:
            return None, exc
        raise
