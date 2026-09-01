"""Apache Solr projection, index lifecycle, and knowledge-search backend."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn, Protocol, TypedDict, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchResponse,
    SearchIntent,
    SearchRequirement,
    SearchRelationship,
    SearchResult,
)
from agentsorch.knowledge.search import SearchScope as KnowledgeSearchScope
from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.resolution import EvidenceObservation, QueryMatchEvidence
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexer,
    RepositoryIndexResult,
)
from agentsorch.knowledge.backends.solr_projection import (
    SOLR_PROJECTION_VERSION,
    SolrCanonicalDocumentReader,
    SolrProjectionCompiler,
    _identifiers_from_values,
    extract_content_identifiers as _extract_content_identifiers,
    extract_identifiers as _extract_identifiers,
    projection_contract_fingerprint,
)


_COLLECTION_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_SEMANTIC_TOKEN_PATTERN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+")
_EXECUTABLE_SYMBOL_TYPES = frozenset(
    {"class", "constructor", "function", "method", "procedure"}
)
_EXECUTABLE_DECLARATION_PATTERNS = (
    (
        "function_declaration",
        re.compile(r"\b(?:async\s+)?function\s+[A-Za-z_$][A-Za-z0-9_$]*\s*\("),
    ),
    (
        "class_declaration",
        re.compile(r"\bclass\s+[A-Za-z_$][A-Za-z0-9_$]*\b"),
    ),
    (
        "arrow_function_declaration",
        re.compile(
            r"\b(?:const|let|var)\s+[A-Za-z_$][A-Za-z0-9_$]*\s*=\s*"
            r"(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>"
        ),
    ),
    (
        "python_function_declaration",
        re.compile(r"(?m)^\s*(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*\s*\("),
    ),
    (
        "go_or_rust_function_declaration",
        re.compile(r"(?m)^\s*(?:func|fn)\s+[A-Za-z_][A-Za-z0-9_]*\s*\("),
    ),
)
_IMPLEMENTATION_TECHNICAL_ROLES = frozenset(
    {
        "adapter",
        "client",
        "command",
        "controller",
        "converter",
        "dao",
        "facade",
        "factory",
        "gateway",
        "handler",
        "interceptor",
        "job",
        "listener",
        "mapper",
        "process",
        "provider",
        "repository",
        "service",
        "strategy",
        "validator",
        "workflow",
    }
)
_MATCH_CHANNELS_BY_SIGNAL_TYPE = {
    "exact": frozenset(
        {
            "identifier_exact_content",
            "identifier_exact_filename",
            "identifier_exact_path",
            "symbol",
            "filename",
            "content",
        }
    ),
    "reference": frozenset(
        {
            "identifier_exact_content",
            "identifier_exact_filename",
            "identifier_exact_path",
            "symbol",
            "filename",
            "path",
            "content",
            "technical_role",
            "path_segment",
            "route_method",
            "route_path",
            "route_mechanism",
            "import_target",
            "dependency_target",
            "relation_target",
        }
    ),
    "semantic": frozenset({"content", "documentation", "path", "technical_role"}),
    "hint": frozenset(
        {"content", "path", "technical_role", "route_method", "route_mechanism"}
    ),
}
_STRUCTURAL_CHANNEL_STRENGTH = {
    "identifier_exact_content": 1.0,
    "symbol": 1.0,
    "content": 0.8,
    "identifier_exact_filename": 0.3,
    "filename": 0.3,
    "identifier_exact_path": 0.2,
    "path": 0.2,
    "technical_role": 0.2,
    "path_segment": 0.3,
    "route_method": 0.7,
    "route_path": 0.9,
    "route_mechanism": 0.7,
    "import_target": 0.9,
    "dependency_target": 0.9,
    "relation_target": 1.0,
}
_SEMANTIC_CHANNEL_STRENGTH = {
    "content": 1.0,
    "documentation": 0.75,
    "path": 0.25,
    "technical_role": 0.2,
    "route_method": 0.4,
    "route_mechanism": 0.4,
}
_SEMANTIC_REUSE_MAX = 0.8
_HINT_ALIGNMENT_MAX = 0.2
_MAX_DIAGNOSTIC_SIGNAL_MATCHES = 32
_MAX_DIAGNOSTIC_VALUES_PER_CHANNEL = 8
_MAX_DIAGNOSTIC_RELATION_EDGES = 16
_MAX_DIAGNOSTIC_VALUE_CHARS = 256
_ALLOWED_BOOST_FIELDS = frozenset(
    {
        "identifiers_exact",
        "content_identifiers_exact",
        "symbols",
        "filename_exact",
        "path_text",
        "technical_role",
        "content",
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "relation_targets",
        "documentation_text",
    }
)
DEFAULT_SOLR_FIELD_BOOSTS: dict[str, float] = {
    "identifiers_exact": 10.0,
    "content_identifiers_exact": 16.0,
    "symbols": 16.0,
    "filename_exact": 6.0,
    "path_text": 3.0,
    "technical_role": 2.0,
    "content": 1.0,
    "path_segments": 3.0,
    "route_methods": 4.0,
    "route_paths": 8.0,
    "route_mechanisms": 4.0,
    "import_targets": 8.0,
    "dependency_targets": 8.0,
    "relation_targets": 12.0,
    "documentation_text": 0.75,
}
DEFAULT_SOLR_SIGNAL_TYPE_BOOSTS: dict[str, float] = {
    "exact": 1.0,
    "reference": 1.0,
    "semantic": 1.0,
    "hint": 1.0,
}
_SIGNAL_FIELD_FACTORS: dict[str, dict[str, float]] = {
    "exact": {
        "content_identifiers_exact": 1.0,
        "symbols": 1.0,
        "identifiers_exact": 0.75,
        "filename_exact": 0.5,
        "content": 0.5,
    },
    "reference": {
        "filename_exact": 1.0,
        "path_text": 1.0,
        "symbols": 0.75,
        "identifiers_exact": 0.5,
        "technical_role": 0.4,
        "content": 0.25,
    },
    "semantic": {
        "content": 1.0,
        "path_text": 0.2,
        "technical_role": 0.25,
    },
    "hint": {
        "content": 0.25,
        "path_text": 0.1,
        "technical_role": 0.15,
    },
}
_V3_QUERY_FIELDS_BY_SIGNAL_TYPE: dict[str, tuple[str, ...]] = {
    "exact": (),
    "reference": (
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "relation_targets",
    ),
    "semantic": ("documentation_text",),
    "hint": (
        "route_methods",
        "route_mechanisms",
    ),
}
_V3_SIGNAL_FIELD_FACTORS: dict[str, dict[str, float]] = {
    "exact": {},
    "reference": {
        "path_segments": 0.5,
        "route_methods": 0.75,
        "route_paths": 1.0,
        "route_mechanisms": 0.75,
        "import_targets": 1.0,
        "dependency_targets": 1.0,
        "relation_targets": 1.0,
    },
    "semantic": {"documentation_text": 1.0},
    "hint": {
        "route_methods": 0.25,
        "route_mechanisms": 0.25,
    },
}
_CHANNEL_QUERY_FIELDS = {
    "identifier_exact_content": ("content_identifiers_exact", "identifiers_exact"),
    "symbol": ("symbols",),
    "identifier_exact_filename": ("filename_exact",),
    "identifier_exact_path": ("identifiers_exact",),
    "filename": ("filename_exact",),
    "path": ("path_text",),
    "content": ("content",),
    "technical_role": ("technical_role",),
    "path_segment": ("path_segments",),
    "route_method": ("route_methods",),
    "route_path": ("route_paths",),
    "route_mechanism": ("route_mechanisms",),
    "import_target": ("import_targets",),
    "dependency_target": ("dependency_targets",),
    "relation_target": ("relation_targets",),
    "documentation": ("documentation_text",),
}
_KEYWORD_MATCH_CHANNELS = frozenset(
    {
        "identifier_exact_content",
        "symbol",
        "identifier_exact_filename",
        "identifier_exact_path",
        "filename",
        "technical_role",
        "path_segment",
        "route_method",
        "route_path",
        "route_mechanism",
        "import_target",
        "dependency_target",
        "relation_target",
    }
)
_REQUIRED_SCHEMA_FIELDS = frozenset(
    {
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
        "content",
        "line_start",
        "line_end",
        "checksum",
        "source_checksum",
        "identifiers_exact",
        "content_identifiers_exact",
        "filename_exact",
        "path_text",
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "relation_types",
        "relation_targets",
        "relation_tokens",
        "documentation_text",
        "structural_tokens",
        "canonical_payload",
        "projection_fingerprint",
        "projection_version",
        "snapshot_revision",
        "corpus_checksum",
        "document_count",
        "snapshot_indexed_at",
        "snapshot_status",
    }
)
_CRITICAL_SCHEMA_FIELD_PROPERTIES: dict[str, dict[str, object]] = {
    "id": {"type": "string"},
    "record_kind": {"type": "string"},
    "repository": {"type": "string"},
    "identifiers_exact": {"type": "identifier_ci"},
    "content_identifiers_exact": {"type": "identifier_ci"},
    "filename_exact": {"type": "identifier_ci"},
    "symbols": {"type": "identifier_ci"},
    "symbol_tokens": {"type": "identifier_ci"},
    "content": {"type": "text_general"},
    "path_text": {"type": "text_general"},
    "path_segments": {"type": "identifier_ci"},
    "route_methods": {"type": "identifier_ci"},
    "route_paths": {"type": "identifier_ci"},
    "route_mechanisms": {"type": "identifier_ci"},
    "import_targets": {"type": "identifier_ci"},
    "dependency_targets": {"type": "identifier_ci"},
    "relation_types": {"type": "identifier_ci"},
    "relation_targets": {"type": "identifier_ci"},
    "relation_tokens": {"type": "identifier_ci"},
    "documentation_text": {"type": "text_general"},
    "structural_tokens": {"type": "identifier_ci"},
    "canonical_payload": {"type": "string", "indexed": False, "stored": True},
    "projection_fingerprint": {"type": "string"},
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def extract_identifiers(document: KnowledgeDocument) -> tuple[str, ...]:
    """Compatibility export for the projection compiler identifier policy."""

    return _extract_identifiers(document)


def extract_content_identifiers(document: KnowledgeDocument) -> tuple[str, ...]:
    """Compatibility export for source-aware exact identifier extraction."""

    return _extract_content_identifiers(document)


@dataclass(frozen=True)
class SolrSettings:
    """Validated backend settings kept outside business and governance logic."""

    url: str = "http://localhost:8983/solr"
    collection: str = "agentsorch-knowledge"
    timeout_seconds: float = 10.0
    projection_version: str = SOLR_PROJECTION_VERSION
    field_boosts: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SOLR_FIELD_BOOSTS))
    signal_type_boosts: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_SOLR_SIGNAL_TYPE_BOOSTS)
    )
    batch_size: int = 200
    diagnostic_candidate_window: int | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> SolrSettings:
        data = dict(value or {})
        url = str(data.get("url", cls.url)).rstrip("/")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise KnowledgeSearchError(
                "Solr URL must be an absolute HTTP(S) URL",
                category="schema_mismatch",
            )
        collection = str(data.get("collection", cls.collection)).strip()
        if not _COLLECTION_PATTERN.fullmatch(collection):
            raise KnowledgeSearchError(
                "Solr collection contains unsupported characters",
                category="schema_mismatch",
            )
        try:
            timeout = float(
                cast(float | int | str, data.get("timeout_seconds", cls.timeout_seconds))
            )
            batch_size = int(cast(float | int | str, data.get("batch_size", cls.batch_size)))
        except (TypeError, ValueError) as exc:
            raise KnowledgeSearchError(
                "Solr timeout_seconds and batch_size must be numeric",
                category="schema_mismatch",
            ) from exc
        if not 0.05 <= timeout <= 300:
            raise KnowledgeSearchError(
                "Solr timeout_seconds must be between 0.05 and 300",
                category="schema_mismatch",
            )
        if not 1 <= batch_size <= 5_000:
            raise KnowledgeSearchError(
                "Solr batch_size must be between 1 and 5000",
                category="schema_mismatch",
            )
        raw_diagnostic_window = data.get("diagnostic_candidate_window")
        diagnostic_candidate_window: int | None = None
        if raw_diagnostic_window is not None:
            try:
                diagnostic_candidate_window = int(
                    cast(float | int | str, raw_diagnostic_window)
                )
            except (TypeError, ValueError) as exc:
                raise KnowledgeSearchError(
                    "Solr diagnostic_candidate_window must be an integer",
                    category="schema_mismatch",
                ) from exc
            if not 1 <= diagnostic_candidate_window <= 5_000:
                raise KnowledgeSearchError(
                    "Solr diagnostic_candidate_window must be between 1 and 5000",
                    category="schema_mismatch",
                )
        projection_version = str(data.get("projection_version", SOLR_PROJECTION_VERSION)).strip()
        if not projection_version:
            raise KnowledgeSearchError(
                "Solr projection_version must not be empty",
                category="schema_mismatch",
            )
        raw_boosts = data.get("field_boosts", DEFAULT_SOLR_FIELD_BOOSTS)
        if not isinstance(raw_boosts, Mapping):
            raise KnowledgeSearchError(
                "Solr field_boosts must be an object",
                category="schema_mismatch",
            )
        boosts = dict(DEFAULT_SOLR_FIELD_BOOSTS)
        for raw_name, raw_boost in raw_boosts.items():
            name = str(raw_name)
            if name not in _ALLOWED_BOOST_FIELDS:
                raise KnowledgeSearchError(
                    f"unsupported Solr boost field {name!r}",
                    category="schema_mismatch",
                )
            try:
                boost = float(raw_boost)
            except (TypeError, ValueError) as exc:
                raise KnowledgeSearchError(
                    f"Solr boost for {name!r} must be numeric",
                    category="schema_mismatch",
                ) from exc
            if not 0 < boost <= 100:
                raise KnowledgeSearchError(
                    f"Solr boost for {name!r} must be between 0 and 100",
                    category="schema_mismatch",
                )
            boosts[name] = boost
        raw_signal_boosts = data.get(
            "signal_type_boosts", DEFAULT_SOLR_SIGNAL_TYPE_BOOSTS
        )
        if not isinstance(raw_signal_boosts, Mapping):
            raise KnowledgeSearchError(
                "Solr signal_type_boosts must be an object",
                category="schema_mismatch",
            )
        signal_boosts = dict(DEFAULT_SOLR_SIGNAL_TYPE_BOOSTS)
        for raw_name, raw_boost in raw_signal_boosts.items():
            name = str(raw_name)
            if name not in DEFAULT_SOLR_SIGNAL_TYPE_BOOSTS:
                raise KnowledgeSearchError(
                    f"unsupported Solr query signal type {name!r}",
                    category="schema_mismatch",
                )
            try:
                boost = float(raw_boost)
            except (TypeError, ValueError) as exc:
                raise KnowledgeSearchError(
                    f"Solr signal boost for {name!r} must be numeric",
                    category="schema_mismatch",
                ) from exc
            if not 0 < boost <= 10:
                raise KnowledgeSearchError(
                    f"Solr signal boost for {name!r} must be between 0 and 10",
                    category="schema_mismatch",
                )
            signal_boosts[name] = boost
        return cls(
            url=url,
            collection=collection,
            timeout_seconds=timeout,
            projection_version=projection_version,
            field_boosts=boosts,
            signal_type_boosts=signal_boosts,
            batch_size=batch_size,
            diagnostic_candidate_window=diagnostic_candidate_window,
        )


class SolrTransport(Protocol):
    """Small transport seam used by both the backend and index lifecycle."""

    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]: ...

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]: ...


class UrllibSolrTransport:
    """Dependency-free JSON transport with stable error categorization."""

    def __init__(self, settings: SolrSettings) -> None:
        self.settings = settings
        self.base_url = f"{settings.url}/{quote(settings.collection, safe='')}"

    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        return self._request("GET", path, params=params)

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        return self._request("POST", path, payload=payload, params=params)

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: object | None = None,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        query = urlencode(params or {}, doseq=True)
        url = f"{self.base_url}/{path.lstrip('/')}"
        if query:
            url = f"{url}?{query}"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            url,
            data=body,
            method=method,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=self.settings.timeout_seconds) as response:
                raw = response.read()
        except HTTPError as exc:
            if exc.code == 404:
                category = "collection_missing"
            elif exc.code in {400, 409, 422}:
                category = "schema_mismatch"
            elif path.lstrip("/") == "update":
                category = "index_update_failure"
            else:
                category = "unavailable"
            raise KnowledgeSearchError(
                f"Solr request failed with HTTP {exc.code}",
                category=category,
                metadata={"http_status": exc.code, "operation": path.lstrip("/")},
            ) from exc
        except TimeoutError as exc:
            raise KnowledgeSearchError(
                "Solr request timed out",
                category="timeout",
                metadata={"operation": path.lstrip("/")},
            ) from exc
        except URLError as exc:
            category = "timeout" if isinstance(exc.reason, TimeoutError) else "unavailable"
            raise KnowledgeSearchError(
                "Solr is unavailable",
                category=category,
                metadata={"operation": path.lstrip("/")},
            ) from exc
        try:
            decoded = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise KnowledgeSearchError(
                "Solr returned an invalid JSON response",
                category="response_parsing_failure",
                metadata={"operation": path.lstrip("/")},
            ) from exc
        if not isinstance(decoded, dict):
            raise KnowledgeSearchError(
                "Solr returned an unexpected response shape",
                category="response_parsing_failure",
                metadata={"operation": path.lstrip("/")},
            )
        return cast(dict[str, object], decoded)


class SolrDocumentMapper:
    """Compatibility facade over the explicit compiler and canonical reader."""

    def __init__(self, projection_version: str = SOLR_PROJECTION_VERSION) -> None:
        self.projection_version = projection_version
        self.compiler = SolrProjectionCompiler(projection_version)
        self.reader = SolrCanonicalDocumentReader(projection_version)

    def to_solr(
        self,
        document: KnowledgeDocument,
    ) -> dict[str, object]:
        return self.compiler.compile(document).to_solr()

    def from_solr(self, value: Mapping[str, object]) -> KnowledgeDocument:
        return self.reader.read(value)


@dataclass(frozen=True)
class SolrIndexSnapshot:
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
        digest = hashlib.sha256(self.repository.encode("utf-8")).hexdigest()
        return f"snapshot:{digest}"

    def to_solr(self) -> dict[str, object]:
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
    def from_solr(cls, value: Mapping[str, object]) -> SolrIndexSnapshot:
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
                "Solr snapshot record is invalid",
                category="response_parsing_failure",
            ) from exc


@dataclass(frozen=True)
class SolrIndexSyncResult:
    mode: str
    snapshot: SolrIndexSnapshot
    added: int
    updated: int
    deleted: int
    unchanged: int
    duration_ms: int

    def to_mapping(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "snapshot": self.snapshot.to_solr(),
            "added": self.added,
            "updated": self.updated,
            "deleted": self.deleted,
            "unchanged": self.unchanged,
            "duration_ms": self.duration_ms,
        }


class _SelectResult(TypedDict):
    docs: list[dict[str, object]]
    num_found: int


@dataclass(frozen=True)
class _StoredProjection:
    records: tuple[dict[str, object], ...]
    snapshot: SolrIndexSnapshot | None
    documents: tuple[KnowledgeDocument, ...]


class SolrIndexStore:
    """Persistent projection lifecycle over one standalone Solr collection."""

    def __init__(
        self,
        transport: SolrTransport,
        settings: SolrSettings,
        *,
        clock: Callable[[], str] = _utc_now,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport = transport
        self.settings = settings
        self.mapper = SolrDocumentMapper(settings.projection_version)
        self.compiler = self.mapper.compiler
        self.projection_fingerprint = projection_contract_fingerprint(
            settings.projection_version
        )
        self.clock = clock
        self.timer = timer

    def health(self) -> dict[str, object]:
        return self.transport.get("admin/ping", {"wt": "json"})

    def validate_schema(self) -> None:
        response = self.transport.get("schema", {"wt": "json"})
        schema = response.get("schema")
        if not isinstance(schema, dict) or schema.get("uniqueKey") != "id":
            raise KnowledgeSearchError(
                "Solr schema has an incompatible unique key",
                category="schema_mismatch",
            )
        raw_fields = schema.get("fields", [])
        if not isinstance(raw_fields, list):
            raise KnowledgeSearchError(
                "Solr schema field response is invalid",
                category="schema_mismatch",
            )
        fields = {
            str(item.get("name")): cast(dict[str, object], item)
            for item in raw_fields
            if isinstance(item, dict) and item.get("name") is not None
        }
        missing = sorted(_REQUIRED_SCHEMA_FIELDS - fields.keys())
        incompatible: list[dict[str, object]] = []
        for name, expected in _CRITICAL_SCHEMA_FIELD_PROPERTIES.items():
            actual = fields.get(name)
            if actual is None:
                continue
            mismatches = {
                property_name: {
                    "expected": expected_value,
                    "actual": actual.get(property_name),
                }
                for property_name, expected_value in expected.items()
                if actual.get(property_name) != expected_value
            }
            if mismatches:
                incompatible.append({"field": name, "properties": mismatches})
        if missing or incompatible:
            raise KnowledgeSearchError(
                "Solr schema is incompatible with the knowledge projection",
                category="schema_mismatch",
                metadata={
                    "missing_fields": missing,
                    "incompatible_fields": incompatible,
                },
            )

    def load_snapshot(self, repository: str) -> SolrIndexSnapshot:
        if not repository.strip():
            raise KnowledgeSearchError(
                "Solr snapshot lookup requires a repository identity",
                category="schema_mismatch",
            )
        filters = ["record_kind:snapshot", _term_filter("repository", repository)]
        response = self._select(
            {"q": "*:*", "fq": filters, "rows": 2, "fl": "*", "sort": "id asc"}
        )
        docs = response["docs"]
        if not docs:
            raise KnowledgeSearchError(
                "Solr has no active index snapshot",
                category="snapshot_missing",
                metadata={"repository": repository},
            )
        if len(docs) != 1:
            raise KnowledgeSearchError(
                "Solr repository scope does not select exactly one snapshot",
                category="snapshot_missing",
                metadata={"repository": repository, "snapshot_count": len(docs)},
            )
        snapshot = SolrIndexSnapshot.from_solr(docs[0])
        self._ensure_snapshot_compatible(snapshot)
        if snapshot.status != "ready":
            raise KnowledgeSearchError(
                "Solr snapshot is not ready",
                category="index_stale",
                metadata={"snapshot_status": snapshot.status},
            )
        return snapshot

    def inspect_projection(self, repository: str) -> dict[str, object]:
        """Expose persisted projection compatibility without accepting it as ready."""

        filters = ["record_kind:snapshot", _term_filter("repository", repository)]
        response = self._select({"q": "*:*", "fq": filters, "rows": 2, "fl": "*", "sort": "id asc"})
        docs = response["docs"]
        actual_version: str | None = None
        actual_fingerprint: str | None = None
        status: str | None = None
        if len(docs) == 1:
            snapshot = SolrIndexSnapshot.from_solr(docs[0])
            actual_version = snapshot.projection_version
            actual_fingerprint = snapshot.projection_fingerprint
            status = snapshot.status
        compatible = (
            len(docs) == 1
            and actual_version == self.settings.projection_version
            and actual_fingerprint == self.projection_fingerprint
            and status == "ready"
        )
        return {
            "expected_projection_version": self.settings.projection_version,
            "actual_projection_version": actual_version,
            "expected_projection_fingerprint": self.projection_fingerprint,
            "actual_projection_fingerprint": actual_fingerprint,
            "snapshot_status": status,
            "rebuild_required": not compatible,
        }

    def _ensure_snapshot_compatible(self, snapshot: SolrIndexSnapshot) -> None:
        version_matches = snapshot.projection_version == self.settings.projection_version
        fingerprint_matches = snapshot.projection_fingerprint == self.projection_fingerprint
        if version_matches and fingerprint_matches:
            return
        raise KnowledgeSearchError(
            "Solr snapshot projection contract is incompatible",
            category="schema_mismatch",
            metadata={
                "expected_projection_version": self.settings.projection_version,
                "actual_projection_version": snapshot.projection_version,
                "expected_projection_fingerprint": self.projection_fingerprint,
                "actual_projection_fingerprint": snapshot.projection_fingerprint,
                "rebuild_required": True,
            },
        )

    def load_documents(self, repository: str) -> tuple[KnowledgeDocument, ...]:
        docs: list[KnowledgeDocument] = []
        start = 0
        while True:
            response = self._select(
                {
                    "q": "*:*",
                    "fq": ["record_kind:knowledge", _term_filter("repository", repository)],
                    "rows": self.settings.batch_size,
                    "start": start,
                    "fl": (
                        "record_kind,projection_version,projection_fingerprint,canonical_payload"
                    ),
                    "sort": "id asc",
                }
            )
            page = response["docs"]
            docs.extend(self.mapper.from_solr(item) for item in page)
            start += len(page)
            if not page or start >= response["num_found"]:
                break
        return tuple(docs)

    def _load_projection_records(self, repository: str) -> tuple[dict[str, object], ...]:
        records: list[dict[str, object]] = []
        start = 0
        while True:
            response = self._select(
                {
                    "q": "*:*",
                    "fq": [_term_filter("repository", repository)],
                    "rows": self.settings.batch_size,
                    "start": start,
                    "fl": "*",
                    "sort": "id asc",
                }
            )
            page = response["docs"]
            records.extend(_without_solr_internal_fields(item) for item in page)
            start += len(page)
            if not page or start >= response["num_found"]:
                break
        return tuple(records)

    def full_rebuild(self, result: RepositoryIndexResult) -> SolrIndexSyncResult:
        self._ensure_complete(result)
        started = self.timer()
        snapshot = self._snapshot(result)
        # A prior process may have stopped after commit=false staging. Solr's
        # update log must be clean before deriving the active replacement set.
        self._rollback()
        previous = self._load_stored_projection(result.repository)
        projected_documents = tuple(
            self.compiler.compile(document).to_solr() for document in result.documents
        )
        staged_records = (*projected_documents, snapshot.to_solr())
        try:
            self._delete_ids(record["id"] for record in previous.records)
            self._upsert_records(projected_documents)
            self._stage_snapshot(snapshot)
            self._validate_staged_projection(
                expected_records=staged_records,
                previous_records=previous.records,
                expected_snapshot=snapshot,
            )
        except Exception as exc:  # noqa: BLE001 - discard must cover partial staging
            self._discard_staged_after_failure(
                repository=result.repository,
                previous=previous,
                operation="full_rebuild",
                cause=exc,
            )
        try:
            self._commit()
            self._validate_projected_state(result.documents, snapshot)
        except Exception as exc:  # noqa: BLE001 - compensation must cover any failed mutation
            self._restore_after_failure(
                repository=result.repository,
                previous=previous,
                operation="full_rebuild",
                cause=exc,
            )
        return SolrIndexSyncResult(
            mode="full_rebuild",
            snapshot=snapshot,
            added=len(result.documents),
            updated=0,
            deleted=0,
            unchanged=0,
            duration_ms=max(0, round((self.timer() - started) * 1_000)),
        )

    def incremental_sync(self, result: RepositoryIndexResult) -> SolrIndexSyncResult:
        self._ensure_complete(result)
        # Direct store callers must not bypass the coordinator's rebuild gate.
        self.load_snapshot(result.repository)
        started = self.timer()
        changes = result.changes
        upserts = (*changes.added, *(item.document for item in changes.updated))
        snapshot = self._snapshot(result)
        previous = self._load_stored_projection(result.repository)
        try:
            self._upsert_documents(upserts)
            if changes.removed:
                self.transport.post(
                    "update",
                    {"delete": [{"id": item.id} for item in changes.removed]},
                    {"commit": "false", "wt": "json"},
                )
            self._stage_snapshot(snapshot)
            self._commit()
            self._validate_projected_state(result.documents, snapshot)
        except Exception as exc:  # noqa: BLE001 - compensation must cover any failed mutation
            self._restore_after_failure(
                repository=result.repository,
                previous=previous,
                operation="incremental_sync",
                cause=exc,
            )
        return SolrIndexSyncResult(
            mode="incremental",
            snapshot=snapshot,
            added=len(changes.added),
            updated=len(changes.updated),
            deleted=len(changes.removed),
            unchanged=len(changes.unchanged),
            duration_ms=max(0, round((self.timer() - started) * 1_000)),
        )

    def reset(self, repository: str | None = None) -> None:
        query = "*:*" if repository is None else _term_filter("repository", repository)
        self.transport.post(
            "update", {"delete": {"query": query}}, {"commit": "true", "wt": "json"}
        )

    def _upsert_documents(
        self,
        documents: Iterable[KnowledgeDocument],
    ) -> None:
        batch: list[dict[str, object]] = []
        for document in documents:
            batch.append(self.compiler.compile(document).to_solr())
            if len(batch) == self.settings.batch_size:
                self.transport.post("update", batch, {"commit": "false", "wt": "json"})
                batch = []
        if batch:
            self.transport.post("update", batch, {"commit": "false", "wt": "json"})

    def _upsert_records(self, records: Iterable[Mapping[str, object]]) -> None:
        batch: list[dict[str, object]] = []
        for record in records:
            batch.append(dict(record))
            if len(batch) == self.settings.batch_size:
                self.transport.post("update", batch, {"commit": "false", "wt": "json"})
                batch = []
        if batch:
            self.transport.post("update", batch, {"commit": "false", "wt": "json"})

    def _delete_repository(self, repository: str) -> None:
        self.transport.post(
            "update",
            {"delete": {"query": _repository_query(repository)}},
            {"commit": "false", "wt": "json"},
        )

    def _delete_ids(self, ids: Iterable[object]) -> None:
        unique = tuple(sorted({str(item) for item in ids}))
        if not unique:
            return
        for offset in range(0, len(unique), self.settings.batch_size):
            batch = unique[offset : offset + self.settings.batch_size]
            self.transport.post(
                "update",
                {"delete": [{"id": item} for item in batch]},
                {"commit": "false", "wt": "json"},
            )

    def _stage_snapshot(self, snapshot: SolrIndexSnapshot) -> None:
        self.transport.post(
            "update",
            [snapshot.to_solr()],
            {"commit": "false", "wt": "json"},
        )

    def _commit(self) -> None:
        self.transport.post("update", {"commit": {}}, {"wt": "json"})

    def _rollback(self) -> None:
        self.transport.post("update", {"rollback": {}}, {"wt": "json"})

    def _validate_staged_projection(
        self,
        *,
        expected_records: tuple[dict[str, object], ...],
        previous_records: tuple[dict[str, object], ...],
        expected_snapshot: SolrIndexSnapshot,
    ) -> None:
        expected_by_id = {
            str(record["id"]): _comparable_projection_record(record) for record in expected_records
        }
        inspected_ids = tuple(
            sorted(
                {
                    *expected_by_id,
                    *(str(record["id"]) for record in previous_records),
                }
            )
        )
        actual_records = self._load_realtime_records(inspected_ids)
        actual_by_id = {
            str(record["id"]): _comparable_projection_record(record) for record in actual_records
        }
        if actual_by_id != expected_by_id:
            raise KnowledgeSearchError(
                "Solr staged projection does not match the complete compiled corpus",
                category="index_update_failure",
                metadata={
                    "expected_record_count": len(expected_by_id),
                    "actual_record_count": len(actual_by_id),
                    "missing_ids": sorted(expected_by_id.keys() - actual_by_id.keys()),
                    "unexpected_ids": sorted(actual_by_id.keys() - expected_by_id.keys()),
                    "mismatched_ids": sorted(
                        record_id
                        for record_id in expected_by_id.keys() & actual_by_id.keys()
                        if expected_by_id[record_id] != actual_by_id[record_id]
                    ),
                },
            )
        snapshot_type = type(expected_snapshot)
        staged_snapshot = snapshot_type.from_solr(actual_by_id[expected_snapshot.id])
        self._ensure_snapshot_compatible(staged_snapshot)
        if staged_snapshot != expected_snapshot or staged_snapshot.status != "ready":
            raise KnowledgeSearchError(
                "Solr staged snapshot does not describe a complete ready projection",
                category="index_update_failure",
            )

    def _load_realtime_records(
        self,
        ids: tuple[str, ...],
    ) -> tuple[dict[str, object], ...]:
        records: list[dict[str, object]] = []
        realtime_batch_size = min(50, self.settings.batch_size)
        for offset in range(0, len(ids), realtime_batch_size):
            batch = ids[offset : offset + realtime_batch_size]
            payload = self.transport.get(
                "get",
                {"ids": ",".join(batch), "fl": "*", "wt": "json"},
            )
            response = payload.get("response")
            if not isinstance(response, dict) or not isinstance(response.get("docs"), list):
                raise KnowledgeSearchError(
                    "Solr realtime-get response is invalid",
                    category="response_parsing_failure",
                )
            for item in cast(list[object], response["docs"]):
                if not isinstance(item, dict):
                    raise KnowledgeSearchError(
                        "Solr realtime-get returned a non-object record",
                        category="response_parsing_failure",
                    )
                records.append(_without_solr_internal_fields(item))
        return tuple(records)

    def _discard_staged_after_failure(
        self,
        *,
        repository: str,
        previous: _StoredProjection,
        operation: str,
        cause: Exception,
    ) -> NoReturn:
        try:
            self._rollback()
            restored = self._load_projection_records(repository)
            if _projection_records_checksum(restored) != _projection_records_checksum(
                previous.records
            ):
                raise KnowledgeSearchError(
                    "Solr rollback did not preserve the prior ready projection",
                    category="index_update_failure",
                )
        except Exception as rollback_error:
            raise KnowledgeSearchError(
                "Solr rebuild staging failed and rollback could not preserve the prior projection",
                category="index_update_failure",
                metadata={
                    "operation": operation,
                    "rollback": "failed",
                    "activation": "not_attempted",
                    "cause_category": _error_category(cause),
                    "rollback_category": _error_category(rollback_error),
                },
            ) from rollback_error
        raise KnowledgeSearchError(
            "Solr rebuild staging failed; the prior ready projection remains active",
            category="index_update_failure",
            metadata={
                "operation": operation,
                "rollback": "succeeded",
                "activation": "not_attempted",
                "prior_ready_snapshot_preserved": previous.snapshot is not None,
                "cause_category": _error_category(cause),
            },
        ) from cause

    def _validate_projected_state(
        self,
        expected_documents: tuple[KnowledgeDocument, ...],
        expected_snapshot: SolrIndexSnapshot,
    ) -> None:
        persisted_documents = self.load_documents(expected_snapshot.repository)
        persisted_snapshot = self.load_snapshot(expected_snapshot.repository)
        actual_checksum = corpus_checksum(persisted_documents)
        if len(persisted_documents) != len(expected_documents):
            raise KnowledgeSearchError(
                "Solr projected document count does not match the canonical corpus",
                category="index_update_failure",
                metadata={
                    "expected": len(expected_documents),
                    "actual": len(persisted_documents),
                },
            )
        expected_checksum = corpus_checksum(expected_documents)
        if actual_checksum != expected_checksum:
            raise KnowledgeSearchError(
                "Solr projected corpus checksum does not match the canonical corpus",
                category="index_update_failure",
                metadata={
                    "expected_corpus_checksum": expected_checksum,
                    "actual_corpus_checksum": actual_checksum,
                },
            )
        if persisted_snapshot != expected_snapshot:
            raise KnowledgeSearchError(
                "Solr active snapshot does not describe the persisted corpus",
                category="index_update_failure",
                metadata={
                    "expected_snapshot_revision": expected_snapshot.revision,
                    "actual_snapshot_revision": persisted_snapshot.revision,
                },
            )

    def _load_stored_projection(self, repository: str) -> _StoredProjection:
        records = self._load_projection_records(repository)
        raw_snapshot = next(
            (
                SolrIndexSnapshot.from_solr(record)
                for record in records
                if record.get("record_kind") == "snapshot"
            ),
            None,
        )
        try:
            snapshot: SolrIndexSnapshot | None = self.load_snapshot(repository)
        except KnowledgeSearchError as exc:
            if exc.category not in {
                "snapshot_missing",
                "schema_mismatch",
                "response_parsing_failure",
                "index_stale",
            }:
                raise
            snapshot = raw_snapshot
        try:
            documents = self.load_documents(repository)
        except KnowledgeSearchError as exc:
            if exc.category not in {"schema_mismatch", "response_parsing_failure"}:
                raise
            documents = ()
        return _StoredProjection(
            records=records,
            snapshot=snapshot,
            documents=documents,
        )

    def _restore_after_failure(
        self,
        *,
        repository: str,
        previous: _StoredProjection,
        operation: str,
        cause: Exception,
    ) -> NoReturn:
        try:
            self._delete_repository(repository)
            self._upsert_records(previous.records)
            self._commit()
            if previous.snapshot is not None and previous.documents:
                self._validate_projected_state(previous.documents, previous.snapshot)
            elif _projection_records_checksum(
                self._load_projection_records(repository)
            ) != _projection_records_checksum(previous.records):
                raise KnowledgeSearchError(
                    "Solr rollback did not restore the previous raw projection",
                    category="index_update_failure",
                )
        except Exception as rollback_error:
            raise KnowledgeSearchError(
                "Solr index update failed and rollback could not restore the previous projection",
                category="index_update_failure",
                metadata={
                    "operation": operation,
                    "rollback": "failed",
                    "cause_category": _error_category(cause),
                    "rollback_category": _error_category(rollback_error),
                },
            ) from rollback_error
        raise KnowledgeSearchError(
            "Solr index update failed; the previous projection was restored",
            category="index_update_failure",
            metadata={
                "operation": operation,
                "rollback": "succeeded",
                "cause_category": _error_category(cause),
            },
        ) from cause

    def _snapshot(self, result: RepositoryIndexResult) -> SolrIndexSnapshot:
        return SolrIndexSnapshot(
            repository=result.repository,
            branch=result.branch,
            revision=result.revision,
            corpus_checksum=corpus_checksum(result.documents),
            document_count=len(result.documents),
            projection_version=self.settings.projection_version,
            indexed_at=self.clock(),
            projection_fingerprint=self.projection_fingerprint,
        )

    @staticmethod
    def _ensure_complete(result: RepositoryIndexResult) -> None:
        if (
            not result.changes.removal_detection_complete
            or not result.telemetry.scan_traversal_complete
        ):
            raise KnowledgeSearchError(
                "repository observation is incomplete; active Solr snapshot was not changed",
                category="unsafe_snapshot",
                metadata={
                    "removal_detection_complete": (result.changes.removal_detection_complete),
                    "scan_traversal_complete": result.telemetry.scan_traversal_complete,
                    "blockers": list(result.telemetry.removal_detection_blockers),
                },
            )

    def _select(self, params: Mapping[str, object]) -> _SelectResult:
        payload = self.transport.get("select", {**params, "wt": "json"})
        response = payload.get("response")
        if not isinstance(response, dict):
            raise KnowledgeSearchError(
                "Solr select response is missing response metadata",
                category="response_parsing_failure",
            )
        raw_docs = response.get("docs", [])
        raw_num_found = response.get("numFound", 0)
        if not isinstance(raw_docs, list):
            raise KnowledgeSearchError(
                "Solr select documents have an invalid shape",
                category="response_parsing_failure",
            )
        docs: list[dict[str, object]] = []
        for item in raw_docs:
            if not isinstance(item, dict):
                raise KnowledgeSearchError(
                    "Solr select returned a non-object document",
                    category="response_parsing_failure",
                )
            docs.append(cast(dict[str, object], item))
        try:
            num_found = int(raw_num_found)
        except (TypeError, ValueError) as exc:
            raise KnowledgeSearchError(
                "Solr select numFound is invalid",
                category="response_parsing_failure",
            ) from exc
        return _SelectResult(docs=docs, num_found=num_found)


class SolrKnowledgeIndex:
    """Coordinates RepositoryIndexer with persisted Solr previous state."""

    def __init__(self, store: SolrIndexStore, indexer: RepositoryIndexer) -> None:
        self.store = store
        self.indexer = indexer

    def sync(self, workspace: Path) -> SolrIndexSyncResult:
        repository = self.indexer.resolve_repository_identity(workspace)
        try:
            snapshot = self.store.load_snapshot(repository)
            previous = self.store.load_documents(snapshot.repository)
        except KnowledgeSearchError as exc:
            if exc.category not in {
                "snapshot_missing",
                "schema_mismatch",
                "response_parsing_failure",
            }:
                raise
            result = self.indexer.index(workspace)
            return self.store.full_rebuild(result)
        result = self.indexer.index(workspace, previous_documents=previous)
        if result.repository != snapshot.repository:
            raise KnowledgeSearchError(
                "repository identity differs from the active Solr snapshot",
                category="snapshot_revision_mismatch",
            )
        return self.store.incremental_sync(result)

    def rebuild(self, workspace: Path) -> SolrIndexSyncResult:
        return self.store.full_rebuild(self.indexer.index(workspace))


@dataclass(frozen=True)
class _MatchEvidence:
    channels: tuple[str, ...]
    channel_values: dict[str, tuple[str, ...]]
    channel_boosts: dict[str, float]
    matched_terms: tuple[str, ...]
    matched_signals: tuple[QuerySignal, ...]
    signal_matches: tuple[dict[str, object], ...]
    relation_edges: tuple[str, ...]
    diagnostics_truncated: bool
    alignment: float
    structural_alignment: float
    auxiliary_alignment: float
    semantic_alignment: float
    hint_alignment: float
    protected_semantic_alignment: float
    protected_identity_alignment: float
    semantic_reuse_alignment: float
    structural_candidate_confidence: float
    implementation_evidence: tuple[str, ...]
    channels_by_signal_type: dict[str, tuple[str, ...]]


class SolrBackend:
    """BM25 + structured-fields implementation of KnowledgeSearchBackend."""

    backend_id = "solr"

    def __init__(
        self,
        *,
        transport_factory: Callable[[SolrSettings], SolrTransport] = UrllibSolrTransport,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport_factory = transport_factory
        self.timer = timer

    def search(
        self,
        intent: SearchIntent,
        scope: KnowledgeSearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        started = self.timer()
        if scope.max_results < 1:
            raise KnowledgeSearchError(
                "Solr candidate budget must be positive", category="schema_mismatch"
            )
        settings = SolrSettings.from_mapping(scope.settings)
        transport = self.transport_factory(settings)
        store = SolrIndexStore(transport, settings)
        repository = scope.repository or RepositoryIndexer().resolve_repository_identity(
            scope.workspace
        )
        snapshot = store.load_snapshot(repository)
        if scope.revision is not None and scope.revision != snapshot.revision:
            raise KnowledgeSearchError(
                "requested revision does not match the active Solr snapshot",
                category="snapshot_revision_mismatch",
                metadata={
                    "requested_revision": scope.revision,
                    "snapshot_revision": snapshot.revision,
                    "repository": snapshot.repository,
                },
            )
        if snapshot.document_count == 0:
            raise KnowledgeSearchError(
                "active Solr snapshot contains no knowledge documents",
                category="empty_index",
                metadata={"repository": snapshot.repository},
            )
        params = _search_params(intent, scope, snapshot, settings)
        payload = transport.get("select", params)
        docs, num_found = _search_documents(payload)
        if scope.repository_paths:
            docs = _repository_source_documents(docs, scope.repository_paths)
        max_raw_score = max((_float_value(item.get("score")) for item in docs), default=0.0)
        matches = tuple(_matches(intent, item, settings) for item in docs)
        provider_scores = _provider_relevance_scores(docs, matches, max_raw_score)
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
            raw_score = _float_value(item.get("score"))
            knowledge_type = str(item.get("knowledge_type", "unknown"))
            capabilities = _capabilities(knowledge_type, match)
            source_ref = str(item.get("source_ref", ""))
            observations = _solr_structural_observations(
                item,
                source_ref=source_ref,
                revision=snapshot.revision,
            )
            relationships = _solr_relationships(item)
            query_matches = _solr_query_matches(
                match,
                source_ref=source_ref,
            )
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
                        capability: "provider_classification" for capability in capabilities
                    },
                    matched_terms=match.matched_terms,
                    matched_signals=match.matched_signals,
                    reasons=tuple(f"solr_match:{channel}" for channel in match.channels),
                    line_start=_optional_int(item.get("line_start")),
                    line_end=_optional_int(item.get("line_end")),
                    revision=snapshot.revision,
                    checksum=_optional_str(item.get("checksum")),
                    source_type=str(item.get("source_type", "repository")),
                    observations=observations,
                    relationships=relationships,
                    query_matches=query_matches,
                    metadata={
                        "raw_solr_score": raw_score,
                        "document_revision": item.get("document_revision"),
                        "snapshot_revision": snapshot.revision,
                        "snapshot_corpus_checksum": snapshot.corpus_checksum,
                        "projection_version": snapshot.projection_version,
                        "chunk_ref": item.get("chunk_ref"),
                        "branch": item.get("branch"),
                        "path": item.get("path"),
                        "filename": item.get("filename"),
                        "technical_role": item.get("technical_role"),
                        "symbols": item.get("symbols", []),
                        "source_checksum": item.get("source_checksum"),
                        "matched_channels": list(match.channels),
                        "matched_channel_values": {
                            key: list(value) for key, value in match.channel_values.items()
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
                        "implementation_evidence": list(match.implementation_evidence),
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
                "query_type_counts": _query_type_counts(intent),
                "query_signals": [item.to_mapping() for item in intent.signals],
                "typed_query_mapping": _typed_query_mapping_telemetry(intent, settings),
                "solr_query": _safe_query_telemetry(params),
                "candidates_found": num_found,
                "candidates_considered": len(docs),
                "candidates_returned": len(results),
                "output_limit": scope.max_results,
                "output_truncated": output_truncated,
                "raw_score_distribution": _score_distribution(
                    [_float_value(item.get("score")) for item in docs]
                ),
                "normalized_score_distribution": _score_distribution(
                    [item.score for item in results]
                ),
                "matched_channels": _distribution(
                    channel
                    for result in results
                    for channel in cast(list[str], result.metadata["matched_channels"])
                ),
                "knowledge_type_distribution": _distribution(
                    item.knowledge_type for item in results
                ),
                "technical_role_distribution": {
                    "observed": _distribution(
                        _technical_role_value(item.get("technical_role")) for item in docs
                    ),
                    "returned": _distribution(
                        _technical_role_value(item.metadata.get("technical_role"))
                        for item in results
                    ),
                },
                "search_requirements": [item.to_mapping() for item in requirements],
                "requirement_allocation": "disabled_v1",
                **_diagnostic_metadata(
                    docs=docs,
                    matches=matches,
                    provider_scores=provider_scores,
                    output_limit=scope.max_results,
                    max_raw_score=max_raw_score,
                    settings=settings,
                    num_found=num_found,
                ),
            },
        )


def corpus_checksum(documents: Iterable[KnowledgeDocument]) -> str:
    digest = hashlib.sha256()
    for document in sorted(documents, key=lambda item: item.id):
        digest.update(document.id.encode("utf-8"))
        digest.update(b"\0")
        digest.update(document.checksum.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _without_solr_internal_fields(value: Mapping[str, object]) -> dict[str, object]:
    return {str(key): item for key, item in value.items() if key != "_version_"}


def _comparable_projection_record(value: Mapping[str, object]) -> dict[str, object]:
    return {
        str(key): list(item) if isinstance(item, tuple) else item
        for key, item in value.items()
        if key != "_version_" and item is not None and item != [] and item != ()
    }


def _projection_records_checksum(records: Iterable[Mapping[str, object]]) -> str:
    normalized = sorted(
        (_without_solr_internal_fields(item) for item in records),
        key=lambda item: str(item.get("id", "")),
    )
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _repository_source_documents(
    documents: list[dict[str, object]],
    requested_paths: tuple[str, ...],
) -> list[dict[str, object]]:
    selected_indexes: set[int] = set()
    normalized = tuple(
        str(item.get("path", "")).replace("\\", "/") for item in documents
    )
    for requested in requested_paths:
        canonical = requested.replace("\\", "/")
        exact = tuple(index for index, path in enumerate(normalized) if path == canonical)
        folded = tuple(
            index
            for index, path in enumerate(normalized)
            if path.casefold() == canonical.casefold()
        )
        eligible = exact or folded
        if not exact and len({normalized[index] for index in eligible}) > 1:
            continue
        selected_indexes.update(eligible)
    return [item for index, item in enumerate(documents) if index in selected_indexes]


def _search_params(
    intent: SearchIntent,
    scope: KnowledgeSearchScope,
    snapshot: SolrIndexSnapshot,
    settings: SolrSettings,
) -> dict[str, object]:
    typed_entries = _typed_query_entries(intent)
    typed_clauses = [
        _typed_query_clause(signal_type, value, multiplier, settings)
        for signal_type, value, multiplier in typed_entries
    ]
    q = (
        "*:*"
        if scope.repository_paths
        else " OR ".join(item for item in typed_clauses if item) or "*:*"
    )
    filters = ["record_kind:knowledge", _term_filter("repository", snapshot.repository)]
    if scope.repository_paths:
        filters.append(
            "path_text:("
            + " OR ".join(_quote_query(item.casefold()) for item in scope.repository_paths)
            + ")"
        )
    if scope.knowledge_types:
        filters.append(
            "knowledge_type:("
            + " OR ".join(_quote_query(item) for item in scope.knowledge_types)
            + ")"
        )
    for field_name in ("language", "source_type"):
        values = _configured_filter_values(scope.settings.get(field_name), field_name)
        if values:
            filters.append(
                f"{field_name}:(" + " OR ".join(_quote_query(item) for item in values) + ")"
            )
    params: dict[str, object] = {
        "defType": "edismax",
        "q": q,
        "q.op": "OR",
        # Every query term is already fielded by signal type. Keeping qf lexical-only
        # avoids granting structural boosts to semantic or hint values.
        "qf": f'content^{settings.field_boosts["content"]:g}',
        "fq": filters,
        "rows": max(
            scope.max_results,
            settings.diagnostic_candidate_window or scope.max_results,
        ),
        "fl": (
            "id,source_type,source_ref,chunk_ref,repository,branch,document_revision,"
            "path,filename,language,knowledge_type,technical_role,symbols,symbol_types,"
            "content,line_start,line_end,checksum,source_checksum,identifiers_exact,"
            "content_identifiers_exact,filename_exact,path_text,path_segments,route_methods,"
            "route_paths,route_mechanisms,import_targets,dependency_targets,relation_types,"
            "relation_targets,relation_tokens,documentation_text,projection_version,score"
        ),
        "sort": "score desc,id asc",
        "wt": "json",
    }
    return params


def _typed_query_entries(intent: SearchIntent) -> tuple[tuple[str, str, float], ...]:
    entries: dict[tuple[str, str], tuple[str, str, float]] = {}
    for signal in intent.signals:
        key = (signal.type, signal.value.casefold())
        multiplier = _query_signal_multiplier(signal)
        entries.setdefault(key, (signal.type, signal.value, multiplier))
    for signal_type, values in (
        ("exact", intent.exact_terms),
        ("semantic", intent.semantic_terms),
        ("hint", intent.hints),
    ):
        for value in values:
            stripped = value.strip()
            if stripped:
                entries.setdefault(
                    (signal_type, stripped.casefold()),
                    (signal_type, stripped, 1.0),
                )
    return tuple(entries.values())


def _query_signal_multiplier(signal: QuerySignal) -> float:
    multiplier = max(0.1, signal.weight)
    multiplier *= 1.0 + (max(0, signal.priority) / 100.0)
    if signal.protected:
        multiplier *= 1.25
    if signal.required:
        multiplier *= 1.15
    return multiplier


def _typed_query_clause(
    signal_type: str,
    value: str,
    multiplier: float,
    settings: SolrSettings,
) -> str:
    field_factors = _SIGNAL_FIELD_FACTORS[signal_type]
    escaped = _escape_query(value.casefold())
    clauses = []
    for field_name in field_factors:
        boost = _query_field_boost(
            signal_type,
            field_name,
            multiplier,
            settings,
        )
        clauses.append(f'{field_name}:"{escaped}"^{boost:g}')
    for field_name in _V3_QUERY_FIELDS_BY_SIGNAL_TYPE[signal_type]:
        boost = _query_field_boost(
            signal_type,
            field_name,
            multiplier,
            settings,
        )
        clauses.append(f'{field_name}:"{escaped}"^{boost:g}')
    return "(" + " OR ".join(clauses) + ")"


def _query_field_boost(
    signal_type: str,
    field_name: str,
    multiplier: float,
    settings: SolrSettings,
) -> float:
    field_factor = _SIGNAL_FIELD_FACTORS[signal_type].get(
        field_name,
        _V3_SIGNAL_FIELD_FACTORS[signal_type].get(field_name, 0.0),
    )
    return (
        settings.field_boosts[field_name]
        * field_factor
        * settings.signal_type_boosts[signal_type]
        * multiplier
    )


def _typed_query_mapping_telemetry(
    intent: SearchIntent,
    settings: SolrSettings,
) -> dict[str, object]:
    entries = _typed_query_entries(intent)
    return {
        "signal_type_counts": _distribution(signal_type for signal_type, _, _ in entries),
        "fields_by_signal_type": {
            signal_type: list(
                dict.fromkeys(
                    (*field_factors, *_V3_QUERY_FIELDS_BY_SIGNAL_TYPE[signal_type])
                )
            )
            for signal_type, field_factors in _SIGNAL_FIELD_FACTORS.items()
        },
        "signal_type_boosts": dict(settings.signal_type_boosts),
        "field_boosts": {
            field_name: settings.field_boosts[field_name]
            for field_name in sorted(
                {
                    *(
                        field_name
                        for fields in _SIGNAL_FIELD_FACTORS.values()
                        for field_name in fields
                    ),
                    *(
                        field_name
                        for fields in _V3_SIGNAL_FIELD_FACTORS.values()
                        for field_name in fields
                    ),
                }
            )
        },
        "field_factors_by_signal_type": {
            signal_type: {
                **_SIGNAL_FIELD_FACTORS[signal_type],
                **_V3_SIGNAL_FIELD_FACTORS[signal_type],
            }
            for signal_type in _SIGNAL_FIELD_FACTORS
        },
    }


def _search_documents(payload: Mapping[str, object]) -> tuple[list[dict[str, object]], int]:
    response = payload.get("response")
    if not isinstance(response, dict):
        raise KnowledgeSearchError(
            "Solr search response is missing response metadata",
            category="response_parsing_failure",
        )
    raw_docs = response.get("docs", [])
    if not isinstance(raw_docs, list):
        raise KnowledgeSearchError(
            "Solr search documents have an invalid shape",
            category="response_parsing_failure",
        )
    docs: list[dict[str, object]] = []
    for item in raw_docs:
        if not isinstance(item, dict):
            raise KnowledgeSearchError(
                "Solr search returned a non-object document",
                category="response_parsing_failure",
            )
        if item.get("record_kind") == "snapshot":
            raise KnowledgeSearchError(
                "Solr search leaked a snapshot control record",
                category="schema_mismatch",
            )
        docs.append(cast(dict[str, object], item))
    try:
        return docs, int(response.get("numFound", len(docs)))
    except (TypeError, ValueError) as exc:
        raise KnowledgeSearchError(
            "Solr search numFound is invalid",
            category="response_parsing_failure",
        ) from exc


_NEUTRAL_MATCH_CHANNELS = {
    "identifier_exact_content": "identifier_content",
    "symbol": "identifier_symbol",
    "identifier_exact_filename": "identifier_filename",
    "identifier_exact_path": "path_file",
    "filename": "path_filename",
    "path": "path_file",
    "content": "semantic_content",
    "technical_role": "technical_role",
    "path_segment": "path_segment",
    "route_method": "route_method",
    "route_path": "route_path",
    "route_mechanism": "route_mechanism",
    "import_target": "reference_import",
    "dependency_target": "dependency_target",
    "relation_target": "reference_relation_target",
    "documentation": "semantic_documentation",
}


def _solr_structural_observations(
    document: Mapping[str, object],
    *,
    source_ref: str,
    revision: str,
) -> tuple[EvidenceObservation, ...]:
    """Translate Projection v3 fields derived from canonical knowledge."""

    slice_ref = _optional_str(document.get("chunk_ref"))
    checksum = _optional_str(document.get("source_checksum"))
    line_start = _optional_int(document.get("line_start"))
    line_end = _optional_int(document.get("line_end"))
    observations: dict[tuple[str, str, str], EvidenceObservation] = {}

    def add(
        category: str,
        subtype: str,
        values: tuple[str, ...],
        *,
        attributes: dict[str, object] | None = None,
    ) -> None:
        for value in values:
            if not value.strip():
                continue
            key = (category, subtype, value.casefold())
            observations.setdefault(
                key,
                EvidenceObservation(
                    category=category,  # type: ignore[arg-type]
                    subtype=subtype,  # type: ignore[arg-type]
                    value=value,
                    source_ref=source_ref,
                    slice_ref=slice_ref,
                    revision=revision,
                    checksum=checksum,
                    line_start=line_start,
                    line_end=line_end,
                    provenance="canonical_repository_projection_v3",
                    attributes=dict(attributes or {}),
                ),
            )

    symbols = _string_values(document.get("symbols"))
    symbol_types = _string_values(document.get("symbol_types"))
    for index, symbol in enumerate(symbols):
        add(
            "identifier",
            "symbol",
            (symbol,),
            attributes=(
                {"symbol_type": symbol_types[index]}
                if index < len(symbol_types)
                else None
            ),
        )
    add(
        "identifier",
        "content_identifier",
        _string_values(document.get("content_identifiers_exact")),
    )
    add("path", "filename", _string_values(document.get("filename_exact")))
    add("path", "file", _string_values(document.get("path_text")))
    add("path", "segment", _string_values(document.get("path_segments")))
    add(
        "technical_role",
        "technical_role",
        _string_values(document.get("technical_role")),
    )
    add("route", "method", _string_values(document.get("route_methods")))
    add("route", "path", _string_values(document.get("route_paths")))
    add("route", "mechanism", _string_values(document.get("route_mechanisms")))
    add("reference", "import", _string_values(document.get("import_targets")))
    add(
        "dependency",
        "dependency_target",
        _string_values(document.get("dependency_targets")),
    )
    add(
        "reference",
        "relation_target",
        _string_values(document.get("relation_targets")),
    )
    return tuple(observations.values())


def _solr_relationships(
    document: Mapping[str, object],
) -> tuple[SearchRelationship, ...]:
    relationships: dict[tuple[str, str], SearchRelationship] = {}
    for token in _string_values(document.get("relation_tokens")):
        relationship_type, separator, target = token.partition(":")
        if not separator or not relationship_type.strip() or not target.strip():
            continue
        key = (relationship_type.casefold(), target.casefold())
        relationships.setdefault(
            key,
            SearchRelationship(
                type=relationship_type,
                target=target,
                discovered_from=_optional_str(document.get("source_ref")),
            ),
        )
    return tuple(relationships.values())


def _solr_query_match_contribution(
    signal: QuerySignal,
    raw_channels: Mapping[str, object],
) -> float:
    """Normalize native Solr channel strength without flattening all structure to 1.0."""

    field_factors = {
        **_SIGNAL_FIELD_FACTORS.get(signal.type, {}),
        **_V3_SIGNAL_FIELD_FACTORS.get(signal.type, {}),
    }
    factors: list[float] = []
    for raw_channel in raw_channels:
        query_fields = _CHANNEL_QUERY_FIELDS.get(str(raw_channel), ())
        factor = max(
            (field_factors.get(field_name, 0.0) for field_name in query_fields),
            default=0.0,
        )
        if factor > 0.0:
            factors.append(factor)
    channel_strength = max(factors, default=0.0)
    signal_strength = max(0.0, min(1.0, signal.weight))
    return max(0.0, min(1.0, channel_strength * signal_strength))


def _solr_query_matches(
    match: _MatchEvidence,
    *,
    source_ref: str,
) -> tuple[QueryMatchEvidence, ...]:
    raw_by_signal: dict[tuple[str, str], Mapping[str, object]] = {}
    for raw in match.signal_matches:
        raw_signal = raw.get("query_signal")
        if not isinstance(raw_signal, Mapping):
            continue
        raw_by_signal[
            (
                str(raw_signal.get("type", "")),
                str(raw_signal.get("value", "")).casefold(),
            )
        ] = raw
    evidence: list[QueryMatchEvidence] = []
    for signal in match.matched_signals:
        match_data: Mapping[str, object] = raw_by_signal.get(
            (signal.type, signal.value.casefold()), {}
        )
        raw_channels = match_data.get("channels", {})
        if not isinstance(raw_channels, Mapping):
            continue
        channels: list[str] = []
        matched_values: list[str] = []
        for raw_channel, raw_values in raw_channels.items():
            neutral = _NEUTRAL_MATCH_CHANNELS.get(str(raw_channel))
            if neutral is None:
                continue
            channels.append(neutral)
            matched_values.extend(_string_values(raw_values))
        if not channels or not matched_values:
            continue
        structural = any(
            item.startswith(("identifier_", "path_", "route_", "reference_", "dependency_"))
            or item == "technical_role"
            for item in channels
        )
        strength = _solr_query_match_contribution(signal, raw_channels)
        evidence.append(
            QueryMatchEvidence(
                signal=signal,
                match_type=(
                    "exact_structural"
                    if structural and signal.type in {"exact", "reference"}
                    else "structural"
                    if structural
                    else "semantic"
                ),
                channels=tuple(dict.fromkeys(channels)),
                matched_values=tuple(dict.fromkeys(matched_values)),
                source_ref=source_ref,
                strength=strength,
                normalized_contribution=strength,
                provenance="solr_projection_v3_match",
                derivation=("canonical_repository_projection_v3",),
            )
        )
    return tuple(evidence)


def _matches(
    intent: SearchIntent,
    document: Mapping[str, object],
    settings: SolrSettings,
) -> _MatchEvidence:
    filename_values = _string_values(document.get("filename"))
    path_values = _string_values(document.get("path"))
    fields = {
        "identifier_exact_content": _string_values(
            document.get("content_identifiers_exact")
        ),
        "symbol": _string_values(document.get("symbols")),
        "identifier_exact_filename": _identifiers_from_values(filename_values),
        "identifier_exact_path": _identifiers_from_values(path_values),
        "filename": filename_values,
        "path": path_values,
        "content": _string_values(document.get("content")),
        "technical_role": _string_values(document.get("technical_role")),
        "path_segment": _string_values(document.get("path_segments")),
        "route_method": _string_values(document.get("route_methods")),
        "route_path": _string_values(document.get("route_paths")),
        "route_mechanism": _string_values(document.get("route_mechanisms")),
        "import_target": _string_values(document.get("import_targets")),
        "dependency_target": _string_values(document.get("dependency_targets")),
        "relation_target": _string_values(document.get("relation_targets")),
        "documentation": _string_values(document.get("documentation_text")),
    }
    relation_tokens = _string_values(document.get("relation_tokens"))
    channels: set[str] = set()
    channel_values: dict[str, tuple[str, ...]] = {}
    channel_boosts: dict[str, float] = {}
    channels_by_signal_type: dict[str, set[str]] = {}
    signal_matches: list[dict[str, object]] = []
    relation_edges: list[str] = []
    diagnostics_truncated = False
    structural_candidate_confidence, implementation_evidence = (
        _structural_candidate_evidence(document)
    )
    matched_terms: list[str] = []

    def matched(
        term: str,
        signal_type: str,
        multiplier: float,
        weighted_signal: QuerySignal | None,
    ) -> set[str]:
        nonlocal diagnostics_truncated
        needle = term.casefold()
        term_channels: set[str] = set()
        term_channel_values: dict[str, tuple[str, ...]] = {}
        term_channel_boosts: dict[str, float] = {}
        allowed_channels = _MATCH_CHANNELS_BY_SIGNAL_TYPE[signal_type]
        for channel, values in fields.items():
            if channel not in allowed_channels:
                continue
            matching_values = tuple(
                value
                for value in values
                if (
                    needle == value
                    if channel in _KEYWORD_MATCH_CHANNELS
                    else needle in value
                )
            )
            if matching_values:
                channels.add(channel)
                term_channels.add(channel)
                bounded_values = tuple(
                    _bounded_diagnostic_value(value)
                    for value in matching_values[:_MAX_DIAGNOSTIC_VALUES_PER_CHANNEL]
                )
                if len(matching_values) > len(bounded_values):
                    diagnostics_truncated = True
                if bounded_values != matching_values[: len(bounded_values)]:
                    diagnostics_truncated = True
                term_channel_values[channel] = bounded_values
                combined_values = tuple(
                    dict.fromkeys((*channel_values.get(channel, ()), *bounded_values))
                )
                if len(combined_values) > _MAX_DIAGNOSTIC_VALUES_PER_CHANNEL:
                    diagnostics_truncated = True
                channel_values[channel] = combined_values[
                    :_MAX_DIAGNOSTIC_VALUES_PER_CHANNEL
                ]
                query_fields = {
                    *_SIGNAL_FIELD_FACTORS[signal_type],
                    *_V3_SIGNAL_FIELD_FACTORS[signal_type],
                }
                field_name = next(
                    item
                    for item in _CHANNEL_QUERY_FIELDS[channel]
                    if item in query_fields
                )
                boost = _query_field_boost(
                    signal_type,
                    field_name,
                    multiplier,
                    settings,
                )
                term_channel_boosts[channel] = boost
                channel_boosts[channel] = max(channel_boosts.get(channel, 0.0), boost)
        if term_channels:
            matched_terms.append(term)
            channels_by_signal_type.setdefault(signal_type, set()).update(term_channels)
            matched_edges: tuple[str, ...] = ()
            if "relation_target" in term_channels:
                raw_matched_edges = tuple(
                    token
                    for token in relation_tokens
                    if (parts := token.partition(":"))[1] and parts[2] == needle
                )
                if len(raw_matched_edges) > _MAX_DIAGNOSTIC_RELATION_EDGES:
                    diagnostics_truncated = True
                matched_edges = tuple(
                    _bounded_diagnostic_value(value)
                    for value in raw_matched_edges[:_MAX_DIAGNOSTIC_RELATION_EDGES]
                )
                if matched_edges != raw_matched_edges[: len(matched_edges)]:
                    diagnostics_truncated = True
                combined_edges = tuple(dict.fromkeys((*relation_edges, *matched_edges)))
                if len(combined_edges) > _MAX_DIAGNOSTIC_RELATION_EDGES:
                    diagnostics_truncated = True
                relation_edges[:] = combined_edges[:_MAX_DIAGNOSTIC_RELATION_EDGES]
            if len(signal_matches) < _MAX_DIAGNOSTIC_SIGNAL_MATCHES:
                if len(term) > _MAX_DIAGNOSTIC_VALUE_CHARS or (
                    weighted_signal is not None
                    and len(weighted_signal.classification) > _MAX_DIAGNOSTIC_VALUE_CHARS
                ):
                    diagnostics_truncated = True
                signal_matches.append(
                    {
                        "query_signal": {
                            "type": signal_type,
                            "value": _bounded_diagnostic_value(term),
                            **(
                                {
                                    "classification": _bounded_diagnostic_value(
                                        weighted_signal.classification
                                    ),
                                    "protected": weighted_signal.protected,
                                    "required": weighted_signal.required,
                                }
                                if weighted_signal is not None
                                else {}
                            ),
                        },
                        "channels": {
                            key: list(value)
                            for key, value in sorted(term_channel_values.items())
                        },
                        "channel_boosts": dict(sorted(term_channel_boosts.items())),
                        "relation_edges": list(matched_edges),
                    }
                )
            else:
                diagnostics_truncated = True
        return term_channels

    weighted: list[tuple[str, str, float, float, QuerySignal | None]] = []
    seen: set[tuple[str, str]] = set()
    for signal in intent.signals:
        key = (signal.type, signal.value.casefold())
        if key in seen:
            continue
        seen.add(key)
        weight = max(0.1, signal.weight) * (1.25 if signal.protected else 1.0)
        if signal.required:
            weight *= 1.15
        weighted.append(
            (
                signal.type,
                signal.value,
                weight,
                _query_signal_multiplier(signal),
                signal,
            )
        )
    for signal_type, terms, weight in (
        ("exact", intent.exact_terms, 3.0),
        ("semantic", intent.semantic_terms, 1.0),
        ("hint", intent.hints, 0.5),
    ):
        for term in terms:
            term_key = (signal_type, term.casefold())
            if term_key not in seen:
                seen.add(term_key)
                weighted.append((signal_type, term, weight, 1.0, None))
    structural_total = 0.0
    structural_matched = 0.0
    semantic_total = 0.0
    semantic_matched = 0.0
    protected_semantic_total = 0.0
    protected_semantic_matched = 0.0
    protected_identity_matched = 0.0
    hint_total = 0.0
    hint_matched = 0.0
    matched_semantic_concepts: set[str] = set()
    matched_signals: list[QuerySignal] = []
    for signal_type, term, weight, multiplier, weighted_signal in weighted:
        is_structural = signal_type in {"exact", "reference"}
        if is_structural:
            structural_total += weight
        elif signal_type == "semantic":
            semantic_total += weight
            if weighted_signal is not None and weighted_signal.protected:
                protected_semantic_total += weight
        else:
            hint_total += weight
        term_channels = matched(term, signal_type, multiplier, weighted_signal)
        if term_channels:
            if is_structural:
                structural_matched += weight * _channel_strength(
                    term_channels, _STRUCTURAL_CHANNEL_STRENGTH
                )
            elif signal_type == "semantic":
                match_strength = _channel_strength(
                    term_channels, _SEMANTIC_CHANNEL_STRENGTH
                )
                semantic_matched += weight * match_strength
                if weighted_signal is not None and weighted_signal.protected:
                    protected_semantic_matched += weight * match_strength
                    if "path" in term_channels or _matches_structural_identity(
                        term, fields
                    ):
                        protected_identity_matched += weight
                matched_semantic_concepts.update(_semantic_concepts(term))
            else:
                hint_matched += weight * _channel_strength(
                    term_channels, _SEMANTIC_CHANNEL_STRENGTH
                )
            if weighted_signal is not None:
                matched_signals.append(weighted_signal)
    structural_alignment = (
        _clamp(structural_matched / structural_total) if structural_total else 0.0
    )
    semantic_alignment = _clamp(semantic_matched / semantic_total) if semantic_total else 0.0
    protected_semantic_alignment = 0.0
    protected_identity_alignment = 0.0
    if protected_semantic_total:
        protected_semantic_alignment = _clamp(
            protected_semantic_matched / protected_semantic_total
        )
        protected_identity_alignment = _clamp(
            protected_identity_matched / protected_semantic_total
        )
        semantic_alignment = min(
            protected_semantic_alignment,
            protected_identity_alignment,
        )
    if len(matched_semantic_concepts) < 2:
        semantic_alignment = min(semantic_alignment, 0.5)
    hint_alignment = _clamp(hint_matched / hint_total) if hint_total else 0.0
    auxiliary_alignment = max(semantic_alignment, hint_alignment)
    semantic_reuse_alignment = _clamp(
        semantic_alignment
        * structural_candidate_confidence
        * _SEMANTIC_REUSE_MAX
    )
    hint_support_alignment = _clamp(hint_alignment * _HINT_ALIGNMENT_MAX)
    if structural_total or semantic_total or hint_total:
        alignment = max(
            structural_alignment,
            semantic_reuse_alignment,
            hint_support_alignment,
        )
    else:
        alignment = 1.0
    return _MatchEvidence(
        channels=tuple(sorted(channels)),
        channel_values={key: value for key, value in sorted(channel_values.items())},
        channel_boosts=dict(sorted(channel_boosts.items())),
        matched_terms=_dedupe(matched_terms)[:_MAX_DIAGNOSTIC_SIGNAL_MATCHES],
        matched_signals=tuple(matched_signals[:_MAX_DIAGNOSTIC_SIGNAL_MATCHES]),
        signal_matches=tuple(signal_matches),
        relation_edges=tuple(relation_edges),
        diagnostics_truncated=(
            diagnostics_truncated
            or len(_dedupe(matched_terms)) > _MAX_DIAGNOSTIC_SIGNAL_MATCHES
            or len(matched_signals) > _MAX_DIAGNOSTIC_SIGNAL_MATCHES
        ),
        alignment=alignment,
        structural_alignment=structural_alignment,
        auxiliary_alignment=auxiliary_alignment,
        semantic_alignment=semantic_alignment,
        hint_alignment=hint_alignment,
        protected_semantic_alignment=protected_semantic_alignment,
        protected_identity_alignment=protected_identity_alignment,
        semantic_reuse_alignment=semantic_reuse_alignment,
        structural_candidate_confidence=structural_candidate_confidence,
        implementation_evidence=implementation_evidence,
        channels_by_signal_type={
            key: tuple(sorted(value)) for key, value in sorted(channels_by_signal_type.items())
        },
    )


def _capabilities(knowledge_type: str, match: _MatchEvidence) -> tuple[str, ...]:
    if not match.channels:
        return ()
    if knowledge_type == "code" and match.implementation_evidence:
        return ("implementation",)
    if knowledge_type == "tests":
        return ("tests",)
    return ()


def _structural_candidate_evidence(
    document: Mapping[str, object],
) -> tuple[float, tuple[str, ...]]:
    knowledge_type = str(document.get("knowledge_type", "unknown"))
    if knowledge_type == "tests":
        return 1.0, ("test_classification",)
    if knowledge_type != "code":
        return 0.0, ()

    symbols = _string_values(document.get("symbols"))
    symbol_types = _string_values(document.get("symbol_types"))
    evidence: set[str] = set()
    if symbols and any(item in _EXECUTABLE_SYMBOL_TYPES for item in symbol_types):
        evidence.add("executable_symbol")

    content = "\n".join(_string_values(document.get("content")))
    for evidence_name, pattern in _EXECUTABLE_DECLARATION_PATTERNS:
        if pattern.search(content):
            evidence.add(evidence_name)

    if not evidence:
        return 0.0, ()
    confidence = 0.9
    technical_role = _technical_role_value(document.get("technical_role"))
    if "executable_symbol" in evidence or technical_role in _IMPLEMENTATION_TECHNICAL_ROLES:
        confidence = 1.0
    return confidence, tuple(sorted(evidence))


def _channel_strength(channels: set[str], strengths: Mapping[str, float]) -> float:
    return max((strengths.get(channel, 0.0) for channel in channels), default=0.0)


def _semantic_concepts(term: str) -> set[str]:
    return {
        token.casefold()
        for token in _SEMANTIC_TOKEN_PATTERN.findall(term)
        if token.strip()
    }


def _matches_structural_identity(
    term: str,
    fields: Mapping[str, tuple[str, ...]],
) -> bool:
    needle = term.casefold()
    return any(
        needle in value
        for channel in ("symbol", "filename", "path")
        for value in fields[channel]
    )


def _provider_relevance_scores(
    docs: list[dict[str, object]],
    matches: tuple[_MatchEvidence, ...],
    max_raw_score: float,
) -> tuple[float, ...]:
    scores: list[float] = []
    previous_score = 1.0
    for document, match in zip(docs, matches, strict=True):
        raw_score = _float_value(document.get("score"))
        relative = raw_score / max_raw_score if max_raw_score > 0 else 0.0
        proposed = _clamp((0.7 * relative) + (0.3 * match.alignment))
        normalized = min(previous_score, proposed)
        scores.append(normalized)
        previous_score = normalized
    return tuple(scores)


def _diagnostic_metadata(
    *,
    docs: list[dict[str, object]],
    matches: tuple[_MatchEvidence, ...],
    provider_scores: tuple[float, ...],
    output_limit: int,
    max_raw_score: float,
    settings: SolrSettings,
    num_found: int,
) -> dict[str, object]:
    window = settings.diagnostic_candidate_window
    if window is None:
        return {"diagnostic_candidate_window": "disabled"}
    order = [
        {
            "id": str(document.get("id", "")),
            "source": str(document.get("path", document.get("source_ref", ""))),
            "source_ref": str(document.get("source_ref", "")),
            "pre_cutoff_rank": rank,
            "raw_score": _float_value(document.get("score")),
            "normalized_diagnostic_score": (
                _float_value(document.get("score")) / max_raw_score
                if max_raw_score > 0
                else 0.0
            ),
            "provider_relevance_score": provider_score,
            "query_alignment_score": match.alignment,
            "knowledge_type": str(document.get("knowledge_type", "unknown")),
            "technical_role": _technical_role_value(document.get("technical_role")),
            "matched_channels": list(match.channels),
            "matched_channel_values": {
                key: list(value) for key, value in match.channel_values.items()
            },
            "matched_channel_boosts": dict(match.channel_boosts),
            "matched_query_signal_channels": list(match.signal_matches),
            "matched_relation_edges": list(match.relation_edges),
            "diagnostics_truncated": match.diagnostics_truncated,
            "returned": rank <= output_limit,
        }
        for rank, (document, match, provider_score) in enumerate(
            zip(docs, matches, provider_scores, strict=True),
            start=1,
        )
    ]
    diagnostics_truncated = num_found > len(order) or any(
        match.diagnostics_truncated for match in matches
    )
    return {
        "diagnostic_candidate_window": window,
        "diagnostic_signal_match_limit": _MAX_DIAGNOSTIC_SIGNAL_MATCHES,
        "diagnostic_values_per_channel_limit": _MAX_DIAGNOSTIC_VALUES_PER_CHANNEL,
        "diagnostic_relation_edge_limit": _MAX_DIAGNOSTIC_RELATION_EDGES,
        "diagnostic_value_character_limit": _MAX_DIAGNOSTIC_VALUE_CHARS,
        "diagnostics_truncated": diagnostics_truncated,
        "diagnostic_truncation_reasons": [
            reason
            for condition, reason in (
                (num_found > len(order), "candidate_window"),
                (
                    any(match.diagnostics_truncated for match in matches),
                    "candidate_match_detail",
                ),
            )
            if condition
        ],
        "candidates_found_before_cutoff": num_found,
        "candidates_observed_before_cutoff": len(order),
        "candidate_sources_before_cutoff": [item["source"] for item in order],
        "candidate_order_before_cutoff": order,
    }


def _safe_query_telemetry(params: Mapping[str, object]) -> dict[str, object]:
    q = str(params.get("q", ""))
    filters = params.get("fq", [])
    filter_names = [_filter_field_name(item) for item in cast(list[str], filters)]
    return {
        "q": "<redacted>",
        "query_sha256": hashlib.sha256(q.encode("utf-8")).hexdigest(),
        "qf": params.get("qf"),
        "filter_fields": filter_names,
        "rows": params.get("rows"),
        "sort": params.get("sort"),
    }


def _filter_field_name(value: str) -> str:
    if value.startswith("{!term f=") and "}" in value:
        return value.removeprefix("{!term f=").split("}", 1)[0]
    return value.split(":", 1)[0]


def _query_type_counts(intent: SearchIntent) -> dict[str, int]:
    return {
        "exact": len(intent.exact_terms),
        "semantic": len(intent.semantic_terms),
        "hint": len(intent.hints),
        "signals": len(intent.signals),
    }


def _configured_filter_values(value: object, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return _dedupe((value,))
    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise KnowledgeSearchError(
                f"Solr {field_name} filter values must be strings",
                category="schema_mismatch",
            )
        return _dedupe(cast(list[str], value))
    raise KnowledgeSearchError(
        f"Solr {field_name} filter must be a string or list",
        category="schema_mismatch",
    )


def _score_distribution(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0, "min": 0.0, "max": 0.0, "mean": 0.0}
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": sum(values) / len(values),
    }


def _distribution(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _technical_role_value(value: object) -> str:
    if value is None:
        return "unknown"
    rendered = str(value).strip()
    return rendered or "unknown"


def _term_filter(field_name: str, value: str) -> str:
    return f"{{!term f={field_name}}}{value}"


def _repository_query(repository: str) -> str:
    return f'repository:"{_escape_query(repository)}"'


def _quote_query(value: str) -> str:
    return f'"{_escape_query(value)}"'


def _escape_query(value: str) -> str:
    return re.sub(r'([+\-!(){}\[\]^"~*?:\\/])', r"\\\1", value)


def _string_values(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(str(item).casefold() for item in value)
    return (str(value).casefold(),)


def _dedupe(values: Iterable[str]) -> tuple[str, ...]:
    result: dict[str, str] = {}
    for value in values:
        stripped = value.strip()
        if stripped:
            result.setdefault(stripped.casefold(), stripped)
    return tuple(result.values())


def _bounded_diagnostic_value(value: str) -> str:
    if len(value) <= _MAX_DIAGNOSTIC_VALUE_CHARS:
        return value
    return value[: _MAX_DIAGNOSTIC_VALUE_CHARS - 3] + "..."


def _float_value(value: object) -> float:
    try:
        return float(cast(float | int | str, value))
    except (TypeError, ValueError):
        return 0.0


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(cast(int | str, value))
    except (TypeError, ValueError):
        return None


def _optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def _error_category(error: Exception) -> str:
    if isinstance(error, KnowledgeSearchError):
        return error.category
    return type(error).__name__


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))
