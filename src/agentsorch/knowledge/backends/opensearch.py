"""OpenSearch persistence and search over the canonical Projection v3 records."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from agentsorch.knowledge.retrieval import RetrievalBackendCapabilities
from agentsorch.knowledge.projection import (
    PROJECTION_VERSION,
    ProjectionV3CanonicalDocumentReader,
    ProjectionV3Compiler,
    corpus_checksum,
    projection_contract_fingerprint,
)
from agentsorch.knowledge.projection_semantics import (
    DEFAULT_FIELD_BOOSTS,
    DEFAULT_SIGNAL_TYPE_BOOSTS,
    QUERY_FIELDS_BY_SIGNAL_TYPE,
    SIGNAL_FIELD_FACTORS,
    bounded_diagnostic_metadata,
    classify_capabilities,
    distribution,
    float_value,
    match_projection_record,
    normalize_provider_scores,
    optional_int,
    optional_str,
    query_field_boost,
    query_match_evidence,
    query_type_counts,
    relationships,
    repository_source_documents,
    score_distribution,
    structural_observations,
    technical_role_value,
    typed_query_entries,
    typed_query_mapping_telemetry,
    validate_projection_v3_controls,
)
from agentsorch.knowledge.repository.indexing import (
    RepositoryIndexer,
    RepositoryIndexResult,
)
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchResponse,
    SearchIntent,
    SearchRequirement,
    SearchResult,
)
from agentsorch.knowledge.search import SearchScope as KnowledgeSearchScope


_EXACT_FIELDS = frozenset(
    {
        "identifiers_exact",
        "content_identifiers_exact",
        "symbols",
        "filename_exact",
        "technical_role",
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "relation_targets",
    }
)
_TEXT_FIELDS = frozenset({"content", "path_text", "documentation_text"})


@dataclass(frozen=True)
class OpenSearchSettings:
    """Validated OpenSearch settings with backend-neutral Projection v3 controls."""

    url: str = "http://localhost:9200"
    index: str = "agentsorch-knowledge"
    timeout_seconds: float = 10.0
    projection_version: str = PROJECTION_VERSION
    field_boosts: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_FIELD_BOOSTS)
    )
    signal_type_boosts: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_SIGNAL_TYPE_BOOSTS)
    )
    batch_size: int = 200
    diagnostic_candidate_window: int | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> OpenSearchSettings:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        url = str(data.get("url", cls.url)).rstrip("/")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise KnowledgeSearchError(
                "OpenSearch URL must be an absolute HTTP(S) URL",
                category="schema_mismatch",
            )
        index = str(data.get("index", data.get("collection", cls.index))).strip()
        if (
            not index
            or index != index.casefold()
            or index[0] in {"_", "-", "+"}
            or any(char in index for char in ' \\/*?"<>|,#:')
        ):
            raise KnowledgeSearchError(
                "OpenSearch index name is invalid",
                category="schema_mismatch",
            )

        try:
            timeout = float(
                cast(float | int | str, data.get("timeout_seconds", cls.timeout_seconds))
            )
            batch_size = int(
                cast(float | int | str, data.get("batch_size", cls.batch_size))
            )
        except (TypeError, ValueError) as exc:
            raise KnowledgeSearchError(
                "OpenSearch timeout_seconds and batch_size must be numeric",
                category="schema_mismatch",
            ) from exc
        if not 0.05 <= timeout <= 300:
            raise KnowledgeSearchError(
                "OpenSearch timeout_seconds must be between 0.05 and 300",
                category="schema_mismatch",
            )
        if not 1 <= batch_size <= 5_000:
            raise KnowledgeSearchError(
                "OpenSearch batch_size must be between 1 and 5000",
                category="schema_mismatch",
            )
        controls = validate_projection_v3_controls(data, backend_name="OpenSearch")
        return cls(
            url=url,
            index=index,
            timeout_seconds=timeout,
            projection_version=controls.projection_version,
            field_boosts=controls.field_boosts,
            signal_type_boosts=controls.signal_type_boosts,
            batch_size=batch_size,
            diagnostic_candidate_window=controls.diagnostic_candidate_window,
        )


class OpenSearchTransport(Protocol):
    """Transport contract used by OpenSearch search and index lifecycle operations."""
    def request(
        self,
        method: str,
        path: str,
        payload: object | bytes | None = None,
        *,
        content_type: str = "application/json",
    ) -> dict[str, object]:
        """Execute a backend request and return the decoded response."""
        ...


class UrllibOpenSearchTransport:
    """Dependency-free REST transport for local or remote OpenSearch."""

    def __init__(self, settings: OpenSearchSettings) -> None:
        """Initialize UrllibOpenSearchTransport with its explicit dependencies."""
        self.settings = settings

    def request(
        self,
        method: str,
        path: str,
        payload: object | bytes | None = None,
        *,
        content_type: str = "application/json",
    ) -> dict[str, object]:
        """Execute a backend request and return the decoded response."""
        url = f"{self.settings.url}/{path.lstrip('/')}"
        if isinstance(payload, bytes):
            body = payload
        elif payload is None:
            body = None
        else:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        request = Request(
            url,
            data=body,
            method=method,
            headers={"Accept": "application/json", "Content-Type": content_type},
        )
        try:
            with urlopen(request, timeout=self.settings.timeout_seconds) as response:
                raw = response.read()
        except HTTPError as exc:
            category = (
                "index_missing"
                if exc.code == 404
                else "schema_mismatch"
                if exc.code in {400, 409, 422}
                else "unavailable"
            )
            raise KnowledgeSearchError(
                f"OpenSearch request failed with HTTP {exc.code}",
                category=category,
                metadata={"http_status": exc.code, "operation": path},
            ) from exc
        except TimeoutError as exc:
            raise KnowledgeSearchError(
                "OpenSearch request timed out",
                category="timeout",
                metadata={"operation": path},
            ) from exc
        except URLError as exc:
            raise KnowledgeSearchError(
                "OpenSearch is unavailable",
                category="unavailable",
                metadata={"operation": path},
            ) from exc

        try:
            decoded = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise KnowledgeSearchError(
                "OpenSearch returned invalid JSON",
                category="response_parsing_failure",
                metadata={"operation": path},
            ) from exc
        if not isinstance(decoded, dict):
            raise KnowledgeSearchError(
                "OpenSearch returned an unexpected response shape",
                category="response_parsing_failure",
                metadata={"operation": path},
            )
        return cast(dict[str, object], decoded)


@dataclass(frozen=True)
class OpenSearchIndexSnapshot:
    """Persisted identity and compatibility metadata for an OpenSearch repository snapshot."""
    repository: str
    branch: str | None
    revision: str
    corpus_checksum: str
    document_count: int
    projection_version: str
    indexed_at: str
    status: str = "ready"
    projection_fingerprint: str | None = field(
        default_factory=projection_contract_fingerprint
    )

    @property
    def id(self) -> str:
        """Return the deterministic persisted snapshot identifier."""
        digest = hashlib.sha256(self.repository.encode("utf-8")).hexdigest()
        return f"snapshot:{digest}"

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "id": self.id,
            "record_kind": "snapshot",
            "repository": self.repository,
            "branch": self.branch,
            "snapshot_revision": self.revision,
            "corpus_checksum": self.corpus_checksum,
            "document_count": self.document_count,
            "projection_fingerprint": self.projection_fingerprint,
            "projection_version": self.projection_version,
            "snapshot_indexed_at": self.indexed_at,
            "snapshot_status": self.status,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> OpenSearchIndexSnapshot:
        """Build the value from a mapping while validating its public contract."""
        try:
            return cls(
                repository=str(value["repository"]),
                branch=None if value.get("branch") is None else str(value["branch"]),
                revision=str(value["snapshot_revision"]),
                corpus_checksum=str(value["corpus_checksum"]),
                document_count=int(cast(float | int | str, value["document_count"])),
                projection_version=str(value["projection_version"]),
                indexed_at=str(value["snapshot_indexed_at"]),
                status=str(value["snapshot_status"]),
                projection_fingerprint=(
                    None
                    if value.get("projection_fingerprint") is None
                    else str(value["projection_fingerprint"])
                ),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise KnowledgeSearchError(
                "OpenSearch snapshot record is invalid",
                category="response_parsing_failure",
            ) from exc


@dataclass(frozen=True)
class OpenSearchIndexSyncResult:
    """Observable result of an OpenSearch index synchronization."""
    mode: str
    snapshot: OpenSearchIndexSnapshot
    added: int
    updated: int
    deleted: int
    unchanged: int
    duration_ms: int

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "mode": self.mode,
            "snapshot": self.snapshot.to_mapping(),
            "added": self.added,
            "updated": self.updated,
            "deleted": self.deleted,
            "unchanged": self.unchanged,
            "duration_ms": self.duration_ms,
        }


def _index_mapping() -> dict[str, object]:
    keyword_fields = {
        "id",
        "record_kind",
        "source_type",
        "source_ref",
        "chunk_ref",
        "repository",
        "branch",
        "document_revision",
        "path",
        "filename",
        "language",
        "knowledge_type",
        "technical_role",
        "symbols",
        "symbol_types",
        "symbol_tokens",
        "checksum",
        "source_checksum",
        "identifiers_exact",
        "content_identifiers_exact",
        "filename_exact",
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "relation_types",
        "relation_targets",
        "relation_tokens",
        "structural_tokens",
        "projection_fingerprint",
        "projection_version",
        "snapshot_revision",
        "corpus_checksum",
        "snapshot_indexed_at",
        "snapshot_status",
    }
    properties: dict[str, object] = {
        name: {"type": "keyword"} for name in sorted(keyword_fields)
    }
    for name in sorted(_EXACT_FIELDS):
        properties[name] = {"type": "keyword", "normalizer": "agentsorch_identifier_ci"}
    for name in sorted(_TEXT_FIELDS):
        properties[name] = {"type": "text"}
    properties["line_start"] = {"type": "integer"}
    properties["line_end"] = {"type": "integer"}
    properties["document_count"] = {"type": "integer"}
    properties["canonical_payload"] = {"type": "text", "index": False}
    return {
        "settings": {
            "analysis": {
                "normalizer": {
                    "agentsorch_identifier_ci": {
                        "type": "custom",
                        "filter": ["lowercase"],
                    }
                }
            }
        },
        "mappings": {"dynamic": "strict", "properties": properties},
    }


def _repository_alias(settings: OpenSearchSettings, repository: str) -> str:
    digest = hashlib.sha256(repository.encode("utf-8")).hexdigest()[:12]
    return f"{settings.index}-{digest}"


def _concrete_index(
    settings: OpenSearchSettings,
    result: RepositoryIndexResult,
    build_ref: str,
) -> str:
    revision = hashlib.sha256(result.revision.encode("utf-8")).hexdigest()[:12]
    checksum = corpus_checksum(result.documents)[:12]
    build = hashlib.sha256(build_ref.encode("utf-8")).hexdigest()[:8]
    return (
        f"{_repository_alias(settings, result.repository)}-"
        f"{revision}-{checksum}-{build}"
    )


class OpenSearchIndexStore:
    """Blue/green repository projection store using atomic OpenSearch aliases."""

    def __init__(
        self,
        transport: OpenSearchTransport,
        settings: OpenSearchSettings,
        *,
        clock: Callable[[], str],
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize OpenSearchIndexStore with its explicit dependencies."""
        self.transport = transport
        self.settings = settings
        self.compiler = ProjectionV3Compiler(settings.projection_version)
        self.reader = ProjectionV3CanonicalDocumentReader(settings.projection_version)
        self.projection_fingerprint = projection_contract_fingerprint(
            settings.projection_version
        )
        self.clock = clock
        self.timer = timer

    def health(self) -> dict[str, object]:
        """Return backend health information required by the lifecycle."""
        return self.transport.request("GET", "_cluster/health")

    def load_snapshot(self, repository: str) -> OpenSearchIndexSnapshot:
        """Load and validate the active repository snapshot."""
        alias = _repository_alias(self.settings, repository)
        body = {
            "size": 2,
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"record_kind": "snapshot"}},
                        {"term": {"repository": repository}},
                    ]
                }
            },
        }
        try:
            payload = self.transport.request("POST", f"{alias}/_search", body)
        except KnowledgeSearchError as exc:
            if exc.category == "index_missing":
                raise KnowledgeSearchError(
                    "OpenSearch has no active index snapshot",
                    category="snapshot_missing",
                    metadata={"repository": repository},
                ) from exc
            raise
        docs, _ = _search_documents(payload)
        if len(docs) != 1:
            raise KnowledgeSearchError(
                "OpenSearch repository scope does not select exactly one snapshot",
                category="snapshot_missing",
                metadata={"repository": repository, "snapshot_count": len(docs)},
            )
        snapshot = OpenSearchIndexSnapshot.from_mapping(docs[0])
        self._ensure_snapshot_compatible(snapshot)
        if snapshot.status != "ready":
            raise KnowledgeSearchError(
                "OpenSearch snapshot is not ready",
                category="index_stale",
                metadata={"snapshot_status": snapshot.status},
            )
        return snapshot

    def full_rebuild(self, result: RepositoryIndexResult) -> OpenSearchIndexSyncResult:
        """Replace the repository projection with a complete rebuild."""
        self._ensure_complete(result)
        started = self.timer()
        indexed_at = self.clock()
        snapshot = OpenSearchIndexSnapshot(
            repository=result.repository,
            branch=result.branch,
            revision=result.revision,
            corpus_checksum=corpus_checksum(result.documents),
            document_count=len(result.documents),
            projection_version=self.settings.projection_version,
            indexed_at=indexed_at,
            projection_fingerprint=self.projection_fingerprint,
        )
        concrete = _concrete_index(self.settings, result, indexed_at)
        alias = _repository_alias(self.settings, result.repository)

        self._delete_index_if_present(concrete)
        self.transport.request("PUT", concrete, _index_mapping())
        projected = tuple(
            self.compiler.compile(document).to_mapping() for document in result.documents
        )
        self._bulk_upsert(concrete, (*projected, snapshot.to_mapping()))
        self.transport.request("POST", f"{concrete}/_refresh", {})
        self._validate_staged(concrete, snapshot)
        old_indexes = self._alias_indexes(alias)
        actions = [
            *(
                {"remove": {"index": old_index, "alias": alias}}
                for old_index in old_indexes
                if old_index != concrete
            ),
            {"add": {"index": concrete, "alias": alias}},
        ]
        self.transport.request("POST", "_aliases", {"actions": actions})
        loaded = self.load_snapshot(result.repository)
        if loaded != snapshot:
            raise KnowledgeSearchError(
                "OpenSearch alias activation did not expose the staged snapshot",
                category="index_update_failure",
            )

        for old_index in old_indexes:
            if old_index != concrete:
                self._delete_index_if_present(old_index)

        return OpenSearchIndexSyncResult(
            mode="full_rebuild",
            snapshot=snapshot,
            added=len(result.documents),
            updated=0,
            deleted=0,
            unchanged=0,
            duration_ms=max(0, round((self.timer() - started) * 1_000)),
        )

    def reset(self, repository: str) -> None:
        """Remove persisted projection state for the requested repository."""
        alias = _repository_alias(self.settings, repository)
        for index in self._alias_indexes(alias):
            self._delete_index_if_present(index)

    def _validate_staged(
        self,
        concrete: str,
        snapshot: OpenSearchIndexSnapshot,
    ) -> None:
        payload = self.transport.request(
            "POST",
            f"{concrete}/_search",
            {
                "size": 2,
                "query": {
                    "bool": {
                        "filter": [
                            {"term": {"record_kind": "snapshot"}},
                            {"term": {"repository": snapshot.repository}},
                        ]
                    }
                },
            },
        )
        docs, _ = _search_documents(payload)
        if len(docs) != 1:
            raise KnowledgeSearchError(
                "OpenSearch staged projection lacks exactly one snapshot",
                category="index_update_failure",
            )
        observed = OpenSearchIndexSnapshot.from_mapping(docs[0])
        self._ensure_snapshot_compatible(observed)
        if observed != snapshot:
            raise KnowledgeSearchError(
                "OpenSearch staged snapshot does not match compiled corpus",
                category="index_update_failure",
            )

        count_payload = self.transport.request(
            "POST",
            f"{concrete}/_count",
            {"query": {"term": {"record_kind": "knowledge"}}},
        )
        try:
            count = int(cast(float | int | str, count_payload["count"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise KnowledgeSearchError(
                "OpenSearch count response is invalid",
                category="response_parsing_failure",
            ) from exc
        if count != snapshot.document_count:
            raise KnowledgeSearchError(
                "OpenSearch staged projection document count is incomplete",
                category="index_update_failure",
                metadata={"expected": snapshot.document_count, "actual": count},
            )

    def _bulk_upsert(
        self,
        index: str,
        records: Iterable[Mapping[str, object]],
    ) -> None:
        batch: list[Mapping[str, object]] = []
        for record in records:
            batch.append(record)
            if len(batch) == self.settings.batch_size:
                self._write_bulk(index, batch)
                batch = []
        if batch:
            self._write_bulk(index, batch)

    def _write_bulk(
        self,
        index: str,
        records: Iterable[Mapping[str, object]],
    ) -> None:
        lines: list[str] = []
        for record in records:
            identifier = str(record["id"])
            lines.append(
                json.dumps(
                    {"index": {"_index": index, "_id": identifier}},
                    separators=(",", ":"),
                )
            )
            lines.append(json.dumps(dict(record), separators=(",", ":"), default=str))
        payload = ("\n".join(lines) + "\n").encode("utf-8")
        response = self.transport.request(
            "POST",
            "_bulk",
            payload,
            content_type="application/x-ndjson",
        )
        if response.get("errors") is True:
            raise KnowledgeSearchError(
                "OpenSearch bulk projection write failed",
                category="index_update_failure",
            )

    def _alias_indexes(self, alias: str) -> tuple[str, ...]:
        try:
            payload = self.transport.request("GET", f"_alias/{quote(alias, safe='')}")
        except KnowledgeSearchError as exc:
            if exc.category == "index_missing":
                return ()
            raise
        return tuple(sorted(str(name) for name in payload))

    def _delete_index_if_present(self, index: str) -> None:
        try:
            self.transport.request("DELETE", quote(index, safe=""))
        except KnowledgeSearchError as exc:
            if exc.category != "index_missing":
                raise

    def _ensure_snapshot_compatible(self, snapshot: OpenSearchIndexSnapshot) -> None:
        if (
            snapshot.projection_version == self.settings.projection_version
            and snapshot.projection_fingerprint == self.projection_fingerprint
        ):
            return
        raise KnowledgeSearchError(
            "OpenSearch snapshot Projection v3 contract is incompatible",
            category="schema_mismatch",
            metadata={
                "expected_projection_version": self.settings.projection_version,
                "actual_projection_version": snapshot.projection_version,
                "expected_projection_fingerprint": self.projection_fingerprint,
                "actual_projection_fingerprint": snapshot.projection_fingerprint,
                "rebuild_required": True,
            },
        )

    @staticmethod
    def _ensure_complete(result: RepositoryIndexResult) -> None:
        if (
            not result.changes.removal_detection_complete
            or not result.telemetry.scan_traversal_complete
        ):
            raise KnowledgeSearchError(
                "repository observation is incomplete; OpenSearch projection was not changed",
                category="unsafe_snapshot",
                metadata={
                    "removal_detection_complete": result.changes.removal_detection_complete,
                    "scan_traversal_complete": result.telemetry.scan_traversal_complete,
                    "blockers": list(result.telemetry.removal_detection_blockers),
                },
            )


class OpenSearchKnowledgeIndex:
    """RepositoryIndexer coordinator for the blue/green OpenSearch store."""

    def __init__(self, store: OpenSearchIndexStore, indexer: RepositoryIndexer) -> None:
        """Initialize OpenSearchKnowledgeIndex with its explicit dependencies."""
        self.store = store
        self.indexer = indexer

    def rebuild(self, workspace: Path) -> OpenSearchIndexSyncResult:
        """Rebuild the repository projection from canonical source state."""
        return self.store.full_rebuild(self.indexer.index(workspace))

    def sync(self, workspace: Path) -> OpenSearchIndexSyncResult:
        """Synchronize the repository projection with canonical source state."""
        # The parity slice intentionally prefers a safe full blue/green replacement
        # over duplicating Solr's incremental persistence before backend value is proven.
        return self.rebuild(workspace)


class OpenSearchBackend:
    """Projection v3 structured search implemented with OpenSearch BM25."""

    backend_id = "opensearch"
    retrieval_capabilities = RetrievalBackendCapabilities(lexical=True)

    def __init__(
        self,
        *,
        transport_factory: Callable[
            [OpenSearchSettings], OpenSearchTransport
        ] = UrllibOpenSearchTransport,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize OpenSearchBackend with its explicit dependencies."""
        self.transport_factory = transport_factory
        self.timer = timer

    def search(
        self,
        intent: SearchIntent,
        scope: KnowledgeSearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        """Execute retrieval for the supplied intent, scope, and requirements."""
        started = self.timer()
        if scope.max_results < 1:
            raise KnowledgeSearchError(
                "OpenSearch candidate budget must be positive",
                category="schema_mismatch",
            )
        settings = OpenSearchSettings.from_mapping(scope.settings)
        transport = self.transport_factory(settings)
        store = OpenSearchIndexStore(
            transport,
            settings,
            clock=lambda: "",
            timer=self.timer,
        )
        repository = scope.repository or RepositoryIndexer().resolve_repository_identity(
            scope.workspace
        )
        snapshot = store.load_snapshot(repository)
        if scope.revision is not None and scope.revision != snapshot.revision:
            raise KnowledgeSearchError(
                "requested revision does not match the active OpenSearch snapshot",
                category="snapshot_revision_mismatch",
                metadata={
                    "requested_revision": scope.revision,
                    "snapshot_revision": snapshot.revision,
                    "repository": snapshot.repository,
                },
            )
        if snapshot.document_count == 0:
            raise KnowledgeSearchError(
                "active OpenSearch snapshot contains no knowledge documents",
                category="empty_index",
                metadata={"repository": snapshot.repository},
            )

        body = _search_body(intent, scope, snapshot, settings)
        alias = _repository_alias(settings, repository)
        payload = transport.request("POST", f"{alias}/_search", body)
        docs, num_found = _search_documents(payload)
        if scope.repository_paths:
            docs = repository_source_documents(docs, scope.repository_paths)

        max_raw_score = max(
            (float_value(item.get("score")) for item in docs),
            default=0.0,
        )
        matches = tuple(match_projection_record(intent, item, settings) for item in docs)
        provider_scores = normalize_provider_scores(docs, matches, max_raw_score)
        results: list[SearchResult] = []
        output_truncated = num_found > min(len(docs), scope.max_results)

        for pre_cutoff_rank, (item, match, normalized) in enumerate(
            zip(
                docs[: scope.max_results],
                matches[: scope.max_results],
                provider_scores[: scope.max_results],
                strict=True,
            ),
            start=1,
        ):
            raw_score = float_value(item.get("score"))
            knowledge_type = str(item.get("knowledge_type", "unknown"))
            capabilities = classify_capabilities(knowledge_type, match)
            source_ref = str(item.get("source_ref", ""))
            results.append(
                SearchResult(
                    id=str(item["id"]),
                    source=str(item.get("path", item.get("source_ref", ""))),
                    source_ref=source_ref,
                    knowledge_type=knowledge_type,
                    content=str(item.get("content", "")),
                    score=normalized,
                    query_alignment_score=match.alignment,
                    capabilities=capabilities,
                    capability_sources={
                        capability: "provider_classification"
                        for capability in capabilities
                    },
                    matched_terms=match.matched_terms,
                    matched_signals=match.matched_signals,
                    reasons=tuple(
                        f"opensearch_match:{channel}" for channel in match.channels
                    ),
                    line_start=optional_int(item.get("line_start")),
                    line_end=optional_int(item.get("line_end")),
                    revision=snapshot.revision,
                    checksum=optional_str(item.get("checksum")),
                    source_type=str(item.get("source_type", "repository")),
                    observations=structural_observations(
                        item,
                        source_ref=source_ref,
                        revision=snapshot.revision,
                    ),
                    relationships=relationships(item),
                    query_matches=query_match_evidence(
                        match,
                        source_ref=source_ref,
                        provenance="opensearch_projection_v3_match",
                    ),
                    metadata={
                        "raw_opensearch_score": raw_score,
                        "document_revision": item.get("document_revision"),
                        "snapshot_revision": snapshot.revision,
                        "snapshot_corpus_checksum": snapshot.corpus_checksum,
                        "projection_version": snapshot.projection_version,
                        "projection_fingerprint": snapshot.projection_fingerprint,
                        "chunk_ref": item.get("chunk_ref"),
                        "branch": item.get("branch"),
                        "path": item.get("path"),
                        "filename": item.get("filename"),
                        "technical_role": item.get("technical_role"),
                        "symbols": item.get("symbols", []),
                        "source_checksum": item.get("source_checksum"),
                        "matched_channels": list(match.channels),
                        "matched_channel_values": {
                            key: list(value)
                            for key, value in match.channel_values.items()
                        },
                        "matched_channel_boosts": dict(match.channel_boosts),
                        "matched_query_signal_channels": list(match.signal_matches),
                        "matched_relation_edges": list(match.relation_edges),
                        "diagnostics_truncated": match.diagnostics_truncated,
                        "pre_cutoff_rank": pre_cutoff_rank,
                        "returned": True,
                        "output_limit": scope.max_results,
                        "output_truncated": output_truncated,
                        "provider_relevance_score": normalized,
                        "matched_channels_by_signal_type": {
                            key: list(value)
                            for key, value in match.channels_by_signal_type.items()
                        },
                        "implementation_evidence": list(
                            match.implementation_evidence
                        ),
                        "query_alignment": {
                            "score": match.alignment,
                            "structural": match.structural_alignment,
                            "auxiliary": match.auxiliary_alignment,
                            "semantic": match.semantic_alignment,
                            "hint": match.hint_alignment,
                            "protected_semantic": match.protected_semantic_alignment,
                            "protected_identity": match.protected_identity_alignment,
                            "semantic_reuse": match.semantic_reuse_alignment,
                            "structural_candidate_confidence": (
                                match.structural_candidate_confidence
                            ),
                        },
                    },
                )
            )

        duration_ms = max(0, round((self.timer() - started) * 1_000))
        diagnostic = bounded_diagnostic_metadata(
            docs=docs,
            matches=matches,
            provider_scores=provider_scores,
            output_limit=scope.max_results,
            max_raw_score=max_raw_score,
            settings=settings,
            num_found=num_found,
        )
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="found" if results else "not_found",
            results=tuple(results),
            duration_ms=duration_ms,
            metadata={
                "backend": self.backend_id,
                "repository": snapshot.repository,
                "snapshot_revision": snapshot.revision,
                "snapshot_status": snapshot.status,
                "projection_version": snapshot.projection_version,
                "projection_fingerprint": snapshot.projection_fingerprint,
                "query_type_counts": query_type_counts(intent),
                "query_signals": [item.to_mapping() for item in intent.signals],
                "typed_query_mapping": typed_query_mapping_telemetry(
                    intent,
                    settings,
                ),
                "opensearch_query": body,
                "candidates_found": num_found,
                "candidates_considered": len(docs),
                "candidates_returned": len(results),
                "output_limit": scope.max_results,
                "output_truncated": output_truncated,
                "raw_score_distribution": score_distribution(
                    [float_value(item.get("score")) for item in docs]
                ),
                "normalized_score_distribution": score_distribution(
                    [item.score for item in results]
                ),
                "matched_channels": distribution(
                    channel
                    for result in results
                    for channel in cast(
                        list[str],
                        result.metadata["matched_channels"],
                    )
                ),
                "knowledge_type_distribution": distribution(
                    item.knowledge_type for item in results
                ),
                "technical_role_distribution": {
                    "observed": distribution(
                        technical_role_value(item.get("technical_role"))
                        for item in docs
                    ),
                    "returned": distribution(
                        technical_role_value(item.metadata.get("technical_role"))
                        for item in results
                    ),
                },
                "search_requirements": [
                    item.to_mapping() for item in requirements
                ],
                "requirement_allocation": "disabled_v1",
                **diagnostic,
            },
        )


def _search_body(
    intent: SearchIntent,
    scope: KnowledgeSearchScope,
    snapshot: OpenSearchIndexSnapshot,
    settings: OpenSearchSettings,
) -> dict[str, object]:
    clauses: list[dict[str, object]] = []
    for signal_type, value, multiplier in typed_query_entries(intent):
        field_names = (
            *tuple(SIGNAL_FIELD_FACTORS[signal_type]),
            *QUERY_FIELDS_BY_SIGNAL_TYPE[signal_type],
        )
        field_clauses: list[dict[str, object]] = []
        for field_name in field_names:
            boost = query_field_boost(
                signal_type,
                field_name,
                multiplier,
                settings,
            )
            query_value = value.casefold()
            if field_name in _EXACT_FIELDS:
                field_clauses.append(
                    {"term": {field_name: {"value": query_value, "boost": boost}}}
                )
            else:
                field_clauses.append(
                    {
                        "match_phrase": {
                            field_name: {
                                "query": query_value,
                                "boost": boost,
                            }
                        }
                    }
                )
        if field_clauses:
            clauses.append(
                {
                    "bool": {
                        "should": field_clauses,
                        "minimum_should_match": 1,
                    }
                }
            )

    filters: list[dict[str, object]] = [
        {"term": {"record_kind": "knowledge"}},
        {"term": {"repository": snapshot.repository}},
    ]
    if scope.repository_paths:
        filters.append(
            {
                "bool": {
                    "minimum_should_match": 1,
                    "should": [
                        {
                            "match_phrase": {
                                "path_text": {
                                    "query": item.casefold(),
                                }
                            }
                        }
                        for item in scope.repository_paths
                    ],
                }
            }
        )
    if scope.knowledge_types:
        filters.append({"terms": {"knowledge_type": list(scope.knowledge_types)}})
    for field_name in ("language", "source_type"):
        raw = scope.settings.get(field_name)
        if raw is None:
            continue
        if isinstance(raw, str):
            values = [raw]
        elif isinstance(raw, (list, tuple)):
            values = [str(item) for item in raw if str(item).strip()]
        else:
            raise KnowledgeSearchError(
                f"OpenSearch filter {field_name!r} must be a string or list",
                category="schema_mismatch",
            )
        if values:
            filters.append({"terms": {field_name: values}})

    query: dict[str, object]
    if scope.repository_paths:
        query = {"bool": {"filter": filters}}
    else:
        query = {
            "bool": {
                "filter": filters,
                "should": clauses or [{"match_all": {}}],
                "minimum_should_match": 1,
            }
        }
    return {
        "size": max(
            scope.max_results,
            settings.diagnostic_candidate_window or scope.max_results,
        ),
        "query": query,
        "sort": [{"_score": {"order": "desc"}}, {"id": {"order": "asc"}}],
        "track_total_hits": True,
    }


def _search_documents(
    payload: Mapping[str, object],
) -> tuple[list[dict[str, object]], int]:
    raw_hits = payload.get("hits")
    if not isinstance(raw_hits, Mapping):
        raise KnowledgeSearchError(
            "OpenSearch response is missing hits",
            category="response_parsing_failure",
        )
    raw_items = raw_hits.get("hits", [])
    if not isinstance(raw_items, list):
        raise KnowledgeSearchError(
            "OpenSearch hits have an invalid shape",
            category="response_parsing_failure",
        )
    docs: list[dict[str, object]] = []
    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            raise KnowledgeSearchError(
                "OpenSearch hit is not an object",
                category="response_parsing_failure",
            )
        raw_source = raw_item.get("_source")
        if not isinstance(raw_source, Mapping):
            raise KnowledgeSearchError(
                "OpenSearch hit has no _source",
                category="response_parsing_failure",
            )
        document = {str(key): value for key, value in raw_source.items()}
        if document.get("record_kind") == "snapshot":
            # Snapshot queries intentionally use this parser too; the caller
            # determines whether control records are expected.
            pass
        document["score"] = float_value(raw_item.get("_score"))
        docs.append(document)

    raw_total = raw_hits.get("total", len(docs))
    if isinstance(raw_total, Mapping):
        raw_total = raw_total.get("value", len(docs))
    try:
        total = int(cast(float | int | str, raw_total))
    except (TypeError, ValueError) as exc:
        raise KnowledgeSearchError(
            "OpenSearch total hit count is invalid",
            category="response_parsing_failure",
        ) from exc
    return docs, total
