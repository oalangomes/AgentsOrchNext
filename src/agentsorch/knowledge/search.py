"""Backend-neutral knowledge-search contracts and provider normalization."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextProviderResult,
    ContextResolutionRequest,
    EvidenceCandidate,
    EvidenceObservation,
    EvidenceRelationship,
    QueryMatchEvidence,
)
from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.retrieval import (
    RetrievalBackendCapabilities,
    RetrievalConfig,
    RetrievalConfigurationError,
    validate_backend_retrieval,
)


SearchMode = Literal["repository_source", "discovery", "targeted"]
SearchCapabilitySource = Literal[
    "provider_declared",
    "provider_classification",
    "legacy_metadata",
    "inferred_compatibility",
]


class KnowledgeSearchError(ValueError):
    """Backend failure with a stable provider-facing category."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "failed",
        metadata: dict[str, object] | None = None,
    ) -> None:
        """Initialize KnowledgeSearchError with its explicit dependencies."""
        super().__init__(message)
        self.category = category
        self.metadata = dict(metadata or {})


@dataclass(frozen=True)
class SearchIntent:
    """Backend-neutral query intent derived from the structured Query Plan."""

    exact_terms: tuple[str, ...] = ()
    semantic_terms: tuple[str, ...] = ()
    hints: tuple[str, ...] = ()
    signals: tuple[QuerySignal, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        """Return deduplicated query terms in stable order."""
        return tuple(dict.fromkeys((*self.exact_terms, *self.semantic_terms)))

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "exact_terms": list(self.exact_terms),
            "semantic_terms": list(self.semantic_terms),
            "hints": list(self.hints),
            "signals": [item.to_mapping() for item in self.signals],
        }


@dataclass(frozen=True)
class SearchRequirement:
    """Retrieval allocation hint; never a satisfaction or coverage decision."""

    id: str
    knowledge_type: str
    capabilities: tuple[str, ...] = ()
    required: bool = True
    minimum_relevant: int = 1
    target: int = 1
    priority: int = 0

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        data = asdict(self)
        data["capabilities"] = list(self.capabilities)
        return data


@dataclass(frozen=True)
class SearchScope:
    """Authorized corpus scope and retrieval candidate budget.

    ``max_results`` bounds candidates returned to the core. It is independent
    from Resolver evidence selection and the Projector's item/token budgets.
    """

    workspace: Path
    revision: str | None
    repository: str | None
    knowledge_types: tuple[str, ...]
    max_results: int
    mode: SearchMode = "discovery"
    repository_paths: tuple[str, ...] = ()
    result_namespace: str = "knowledge-search"
    settings: dict[str, object] = field(default_factory=dict)
    retrieval: RetrievalConfig | None = None

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "workspace": str(self.workspace),
            "revision": self.revision,
            "repository": self.repository,
            "knowledge_types": list(self.knowledge_types),
            "max_results": self.max_results,
            "mode": self.mode,
            "repository_paths": list(self.repository_paths),
            "result_namespace": self.result_namespace,
            **(
                {"retrieval": self.retrieval.to_mapping()}
                if self.retrieval is not None
                else {}
            ),
        }


@dataclass(frozen=True)
class SearchRelationship:
    """Normalized relationship evidence attached to a search result."""

    type: str
    target: str
    confidence: float = 1.0
    discovered_from: str | None = None


@dataclass(frozen=True)
class SearchResult:
    """Retrieval result before conversion to the core's EvidenceCandidate language."""

    id: str
    source: str
    source_ref: str
    knowledge_type: str
    content: str
    score: float
    query_alignment_score: float | None = None
    capabilities: tuple[str, ...] = ()
    capability_sources: dict[str, SearchCapabilitySource] = field(default_factory=dict)
    matched_terms: tuple[str, ...] = ()
    matched_signals: tuple[QuerySignal, ...] = ()
    reasons: tuple[str, ...] = ()
    line_start: int | None = None
    line_end: int | None = None
    revision: str | None = None
    checksum: str | None = None
    trust_level: str = "reviewed"
    source_type: str = "repository_file"
    authority_hints: tuple[str, ...] = ()
    observations: tuple[EvidenceObservation, ...] = ()
    relationships: tuple[SearchRelationship, ...] = ()
    query_matches: tuple[QueryMatchEvidence, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.query_alignment_score is not None and not 0.0 <= self.query_alignment_score <= 1.0:
            raise ValueError("query_alignment_score must be between 0 and 1")
        if set(self.capability_sources) != set(self.capabilities):
            raise ValueError("capability_sources must define exactly one source per capability")

    @property
    def source_identity(self) -> str:
        """Return the canonical source identity for this result."""
        return self.source_ref or self.source

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        data = asdict(self)
        data["capabilities"] = list(self.capabilities)
        data["matched_terms"] = list(self.matched_terms)
        data["matched_signals"] = [item.to_mapping() for item in self.matched_signals]
        data["observations"] = [item.to_mapping() for item in self.observations]
        data["query_matches"] = [item.to_mapping() for item in self.query_matches]
        data["reasons"] = list(self.reasons)
        return {key: value for key, value in data.items() if value not in (None, (), {}, [])}


@dataclass(frozen=True)
class KnowledgeSearchResponse:
    """Backend-neutral response returned by knowledge-search backends."""

    backend: str
    status: str
    results: tuple[SearchResult, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    duration_ms: int = 0

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "backend": self.backend,
            "status": self.status,
            "results": [item.to_mapping() for item in self.results],
            "metadata": self.metadata,
            "duration_ms": self.duration_ms,
        }


class KnowledgeSearchBackend(Protocol):
    """Protocol implemented by backend-neutral knowledge-search adapters."""

    backend_id: str
    retrieval_capabilities: RetrievalBackendCapabilities

    def search(
        self,
        intent: SearchIntent,
        scope: SearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        """Execute retrieval for the supplied intent, scope, and requirements."""
        ...


_SEARCH_BACKENDS: dict[str, KnowledgeSearchBackend] = {}


def register_knowledge_search_backend(
    backend: KnowledgeSearchBackend,
    *,
    replace: bool = False,
) -> None:
    """Register a knowledge-search backend under its stable backend identifier."""
    if not replace and backend.backend_id in _SEARCH_BACKENDS:
        raise ValueError(f"knowledge search backend {backend.backend_id!r} already registered")
    _SEARCH_BACKENDS[backend.backend_id] = backend


def get_knowledge_search_backend(backend_id: str) -> KnowledgeSearchBackend:
    """Return the registered knowledge-search backend for an identifier."""
    _ensure_builtin_backends(backend_id)
    try:
        return _SEARCH_BACKENDS[backend_id]
    except KeyError as exc:
        raise KnowledgeSearchError(
            f"unknown knowledge search backend {backend_id!r}",
            category="unavailable",
            metadata={"backend": backend_id},
        ) from exc


class KnowledgeSearchProvider:
    """Context provider that normalizes interchangeable backend results."""

    adapter_id = "knowledge-search"
    default_backend: str | None = None

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        """Resolve a provider request through acquisition and optional post-acquisition reranking."""
        if request.mode == "reference":
            return ContextProviderResult(
                provider=definition.id,
                status="not_found",
                metadata={
                    "adapter": self.adapter_id,
                    "reason": "reference_search_not_supported",
                    "external_call_performed": False,
                },
            )
        if request.mode == "repository_source" and not request.repository_sources:
            return ContextProviderResult(
                provider=definition.id,
                status="not_found",
                metadata={
                    "adapter": self.adapter_id,
                    "reason": "repository_source_required",
                    "external_call_performed": False,
                },
            )

        backend_id = _configured_backend(definition.settings, self.default_backend)
        backend_settings = _backend_settings(definition.settings)
        try:
            backend = get_knowledge_search_backend(backend_id)
        except KnowledgeSearchError as exc:
            raise ContextProviderError(
                str(exc), category=exc.category, metadata=exc.metadata
            ) from exc

        rerank_scorer = None
        try:
            retrieval = _configured_retrieval(definition.settings)
            declared_capabilities = _declared_retrieval_capabilities(backend)
            if retrieval is not None:
                if declared_capabilities is None:
                    requested = (
                        "hybrid"
                        if retrieval.hybrid.enabled
                        else "dense"
                        if retrieval.dense.enabled
                        else "lexical"
                    )
                    raise RetrievalConfigurationError(
                        f"backend {backend_id!r} does not declare retrieval capabilities",
                        category="unsupported_capability",
                        metadata={"backend": backend_id, "capability": requested},
                    )
                validate_backend_retrieval(
                    retrieval,
                    backend_id=backend_id,
                    capabilities=declared_capabilities,
                )
                if retrieval.reranking.enabled:
                    scorer_id = retrieval.reranking.scorer_id
                    scorer_version = retrieval.reranking.scorer_version
                    if scorer_id is None or scorer_version is None:
                        raise RetrievalConfigurationError(
                            "enabled reranking requires an explicit scorer identity",
                            category="unsupported_capability",
                            metadata={
                                "capability": "reranking",
                                "owner": "post_acquisition",
                            },
                        )
                    # Legacy in-tree reranking is compatibility-only; loading
                    # FetchCore serving must not import its kernel eagerly.
                    from agentsorch.knowledge.reranking_runtime import (
                        RerankScorerUnavailableError,
                        get_rerank_scorer,
                    )

                    try:
                        rerank_scorer = get_rerank_scorer(scorer_id, scorer_version)
                    except RerankScorerUnavailableError as exc:
                        raise ContextProviderError(
                            str(exc), category=exc.category, metadata=exc.metadata
                        ) from exc
        except RetrievalConfigurationError as exc:
            raise ContextProviderError(
                str(exc), category=exc.category, metadata=exc.metadata
            ) from exc

        intent = SearchIntent(
            exact_terms=request.query.exact_terms,
            semantic_terms=request.query.semantic_terms,
            hints=request.query.hints,
            signals=request.query.signals,
        )
        knowledge_types = (
            request.required_knowledge_types
            if request.required_knowledge_types
            else request.knowledge_types
        )
        requirements = tuple(
            SearchRequirement(
                id=item.id,
                knowledge_type=item.knowledge_type,
                capabilities=item.capabilities,
                required=item.required,
                minimum_relevant=item.minimum_relevant,
                target=item.target,
                priority=item.priority,
            )
            for item in request.evidence_requirements
        )
        scope = SearchScope(
            workspace=request.workspace,
            revision=(
                request.repository_sources[0].revision
                if request.repository_sources
                else request.revision
            ),
            repository=(
                request.repository_sources[0].repository
                if request.repository_sources
                else request.demand.repository
            ),
            knowledge_types=knowledge_types,
            max_results=request.max_candidates,
            mode=(
                "repository_source"
                if request.mode == "repository_source"
                else "targeted" if request.mode == "targeted" else "discovery"
            ),
            repository_paths=tuple(
                item.source_ref for item in request.repository_sources
            ),
            result_namespace=definition.id,
            settings=backend_settings,
            retrieval=retrieval,
        )
        started = time.monotonic()
        try:
            response = backend.search(intent, scope, requirements)
        except KnowledgeSearchError as exc:
            raise ContextProviderError(
                str(exc),
                category=exc.category,
                metadata={"backend": backend_id, **exc.metadata},
            ) from exc
        measured_duration_ms = int((time.monotonic() - started) * 1000)
        if response.backend != backend_id:
            raise ContextProviderError(
                "knowledge search backend returned a mismatched identity",
                category="failed",
                metadata={
                    "configured_backend": backend_id,
                    "reported_backend": response.backend,
                },
            )

        normalized_candidates = tuple(
            _normalize_search_result(definition.id, backend_id, item)
            for item in response.results
        )
        exact_candidates = _repository_source_candidates(
            normalized_candidates,
            scope.repository_paths,
        )
        candidate_pool = exact_candidates[: request.max_candidates]
        candidates = candidate_pool
        reranking_metadata: dict[str, object] | None = None
        if retrieval is not None and retrieval.reranking.enabled and rerank_scorer is not None:
            from agentsorch.knowledge.reranking import RerankingConfigurationError
            from agentsorch.knowledge.reranking_query import RerankQuerySerializer
            from agentsorch.knowledge.reranking_runtime import (
                RerankingApplicationError,
                apply_reranking,
            )

            try:
                query_serialization = RerankQuerySerializer().serialize(
                    exact_terms=intent.exact_terms,
                    semantic_terms=intent.semantic_terms,
                    hints=intent.hints,
                    signals=intent.signals,
                )
                application = apply_reranking(
                    candidate_pool,
                    scoring_query=query_serialization.text,
                    backend_id=backend_id,
                    config=retrieval.reranking,
                    scorer=rerank_scorer,
                )
            except RerankingConfigurationError as exc:
                raise ContextProviderError(
                    str(exc), category=exc.category, metadata=exc.metadata
                ) from exc
            except RerankingApplicationError as exc:
                raise ContextProviderError(
                    str(exc), category=exc.category, metadata=exc.metadata
                ) from exc
            candidates = application.candidates
            reranking_metadata = {
                **application.metadata,
                "scoring_query": query_serialization.to_mapping(),
            }

        status = response.status
        if request.mode == "repository_source" and not candidates:
            status = "not_found"
        return ContextProviderResult(
            provider=definition.id,
            status=status,
            candidates=candidates,
            duration_ms=max(response.duration_ms, measured_duration_ms),
            metadata={
                **response.metadata,
                "adapter": self.adapter_id,
                "search_backend": backend_id,
                "backend_status": response.status,
                "backend_candidates": len(response.results),
                "repository_source_mismatch_count": (
                    len(normalized_candidates) - len(exact_candidates)
                ),
                "backend_duration_ms": max(response.duration_ms, measured_duration_ms),
                "output_truncated": bool(response.metadata.get("output_truncated", False))
                or len(response.results) > request.max_candidates,
                "search_intent": intent.to_mapping(),
                "search_scope": scope.to_mapping(),
                "search_requirements": [item.to_mapping() for item in requirements],
                "retrieval": (
                    retrieval.to_mapping()
                    if retrieval is not None
                    else {"configuration": "legacy_compatible"}
                ),
                **({"reranking": reranking_metadata} if reranking_metadata is not None else {}),
                **(
                    {
                        "backend_retrieval_capabilities": declared_capabilities.to_mapping()
                    }
                    if declared_capabilities is not None
                    else {}
                ),
            },
        )


class LegacyLocalSemanticCodeProvider(KnowledgeSearchProvider):
    """Compatibility adapter; new configuration should use knowledge-search."""

    adapter_id = "local-semantic-code"
    default_backend = "local-semantic"


def _normalize_search_result(
    provider_id: str,
    backend_id: str,
    result: SearchResult,
) -> EvidenceCandidate:
    metadata = dict(result.metadata)
    metadata["matched_query_signals"] = [item.to_mapping() for item in result.matched_signals]
    metadata["search_backend"] = backend_id
    metadata["search_result_id"] = result.id
    return EvidenceCandidate(
        id=result.id,
        provider=provider_id,
        source=result.source,
        source_ref=result.source_ref,
        knowledge_type=result.knowledge_type,
        content=result.content,
        score=result.score,
        query_alignment_score=result.query_alignment_score,
        capabilities=result.capabilities,
        capability_sources=result.capability_sources,
        query_terms=result.matched_terms,
        selection_reasons=result.reasons,
        line_start=result.line_start,
        line_end=result.line_end,
        revision=result.revision,
        checksum=result.checksum,
        trust_level=result.trust_level,
        source_type=result.source_type,
        authority_hints=result.authority_hints,
        observations=result.observations,
        relationships=tuple(
            EvidenceRelationship(
                type=item.type,
                target=item.target,
                confidence=item.confidence,
                provider=provider_id,
                discovered_from=item.discovered_from,
            )
            for item in result.relationships
        ),
        query_matches=result.query_matches,
        metadata=metadata,
    )


def _repository_source_candidates(
    candidates: tuple[EvidenceCandidate, ...],
    requested_paths: tuple[str, ...],
) -> tuple[EvidenceCandidate, ...]:
    if not requested_paths:
        return candidates
    normalized = tuple(item.source.replace("\\", "/") for item in candidates)
    selected_indexes: set[int] = set()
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
    return tuple(
        item for index, item in enumerate(candidates) if index in selected_indexes
    )


def _configured_backend(settings: dict[str, object], default: str | None) -> str:
    raw = settings.get("backend", default)
    backend_id = str(raw or "").strip()
    if not backend_id:
        raise ContextProviderError(
            "knowledge search provider requires settings.backend",
            category="unavailable",
        )
    return backend_id


def _declared_retrieval_capabilities(
    backend: KnowledgeSearchBackend,
) -> RetrievalBackendCapabilities | None:
    value = getattr(backend, "retrieval_capabilities", None)
    return value if isinstance(value, RetrievalBackendCapabilities) else None


def _configured_retrieval(settings: dict[str, object]) -> RetrievalConfig | None:
    if "retrieval" not in settings:
        # Compatibility boundary: pre-#115 configurations retain their existing
        # backend behavior. New configurations should always express retrieval
        # intent through the neutral retrieval section.
        return None
    raw = settings.get("retrieval")
    if raw is None:
        return RetrievalConfig()
    if not isinstance(raw, dict):
        raise RetrievalConfigurationError("retrieval must be an object")
    return RetrievalConfig.from_mapping(raw)


def _backend_settings(settings: dict[str, object]) -> dict[str, object]:
    compatibility = {
        str(key): value
        for key, value in settings.items()
        if key not in {"backend", "backend_settings", "retrieval"}
    }
    nested = settings.get("backend_settings", {})
    if nested is None:
        return compatibility
    if not isinstance(nested, dict):
        raise ContextProviderError(
            "knowledge search provider settings.backend_settings must be an object",
            category="failed",
        )
    return {**compatibility, **{str(key): value for key, value in nested.items()}}


def _ensure_builtin_backends(backend_id: str) -> None:
    """Register only the requested builtin backend, preserving explicit legacy ids."""
    if backend_id in _SEARCH_BACKENDS:
        return

    if backend_id.startswith("fetchcore-"):
        from agentsorch.knowledge.fetchcore_adapter import builtin_fetchcore_backends

        for backend in builtin_fetchcore_backends():
            if backend.backend_id == backend_id:
                register_knowledge_search_backend(backend)
                return
    elif backend_id == "local-semantic":
        from agentsorch.knowledge.backends.local_semantic import LocalSemanticBackend

        register_knowledge_search_backend(LocalSemanticBackend())
    elif backend_id == "solr":
        from agentsorch.knowledge.backends.solr import SolrBackend

        register_knowledge_search_backend(SolrBackend())
    elif backend_id == "opensearch":
        from agentsorch.knowledge.backends.opensearch import OpenSearchBackend

        register_knowledge_search_backend(OpenSearchBackend())
    elif backend_id == "qdrant-vector":
        from agentsorch.knowledge.backends.qdrant_vector import QdrantVectorBackend

        register_knowledge_search_backend(QdrantVectorBackend())
