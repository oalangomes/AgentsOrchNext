"""Late-bound compatibility adapter from AgentsOrch retrieval to FetchCore."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.resolution import EvidenceObservation, QueryMatchEvidence
from agentsorch.knowledge.retrieval import RetrievalBackendCapabilities
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchResponse,
    SearchCapabilitySource,
    SearchIntent,
    SearchRelationship,
    SearchRequirement,
    SearchResult,
    SearchScope,
)


_FETCHCORE_BACKENDS: dict[str, tuple[str, str, RetrievalBackendCapabilities]] = {
    "local-semantic": (
        "fetchcore.backends.local_semantic",
        "LocalSemanticBackend",
        RetrievalBackendCapabilities(lexical=True),
    ),
    "solr": (
        "fetchcore.backends.solr",
        "SolrBackend",
        RetrievalBackendCapabilities(lexical=True, dense=True, hybrid=True),
    ),
    "opensearch": (
        "fetchcore.backends.opensearch",
        "OpenSearchBackend",
        RetrievalBackendCapabilities(lexical=True, dense=True, hybrid=True),
    ),
    "qdrant-vector": (
        "fetchcore.backends.qdrant_vector",
        "QdrantVectorBackend",
        RetrievalBackendCapabilities(dense=True, hybrid=True),
    ),
}


class FetchCoreRuntime(Protocol):
    """Mapping-level runtime seam used to keep FetchCore late-bound."""

    def capabilities(self, backend_id: str) -> Mapping[str, bool]:
        """Return the installed FetchCore backend capability contract."""
        ...

    def search(
        self,
        *,
        backend_id: str,
        intent: Mapping[str, object],
        scope: Mapping[str, object],
        requirements: tuple[Mapping[str, object], ...],
    ) -> Mapping[str, object]:
        """Execute one FetchCore search using mapping-level contracts."""
        ...


class InstalledFetchCoreRuntime:
    """Load the installed FetchCore package only when the adapter is executed."""

    def __init__(
        self,
        *,
        module_loader: Callable[[str], ModuleType] = importlib.import_module,
    ) -> None:
        """Initialize the runtime with an injectable module loader."""
        self._module_loader = module_loader

    def capabilities(self, backend_id: str) -> Mapping[str, bool]:
        """Read capabilities from the installed FetchCore backend."""
        backend = self._backend(backend_id)
        raw = getattr(backend, "retrieval_capabilities", None)
        to_mapping = getattr(raw, "to_mapping", None)
        if not callable(to_mapping):
            raise KnowledgeSearchError(
                "FetchCore backend does not expose retrieval capabilities",
                category="schema_mismatch",
                metadata={"backend": backend_id, "integration": "fetchcore"},
            )
        mapping = to_mapping()
        if not isinstance(mapping, Mapping):
            raise KnowledgeSearchError(
                "FetchCore backend capability mapping is invalid",
                category="schema_mismatch",
                metadata={"backend": backend_id, "integration": "fetchcore"},
            )
        return {str(key): bool(value) for key, value in mapping.items()}

    def search(
        self,
        *,
        backend_id: str,
        intent: Mapping[str, object],
        scope: Mapping[str, object],
        requirements: tuple[Mapping[str, object], ...],
    ) -> Mapping[str, object]:
        """Translate mapping contracts into the installed FetchCore package."""
        search_module = self._load_module("fetchcore.search")
        signals_module = self._load_module("fetchcore.signals")
        retrieval_module = self._load_module("fetchcore.retrieval")
        backend = self._backend(backend_id)

        signal_class = self._required_attribute(signals_module, "QuerySignal")
        search_intent_class = self._required_attribute(search_module, "SearchIntent")
        search_requirement_class = self._required_attribute(
            search_module, "SearchRequirement"
        )
        search_scope_class = self._required_attribute(search_module, "SearchScope")
        retrieval_config_class = self._required_attribute(
            retrieval_module, "RetrievalConfig"
        )
        retrieval_error_class = self._required_attribute(
            retrieval_module, "RetrievalConfigurationError"
        )
        search_error_class = self._required_attribute(search_module, "KnowledgeSearchError")

        raw_signals = intent.get("signals", [])
        if not isinstance(raw_signals, (list, tuple)):
            raise KnowledgeSearchError(
                "FetchCore adapter intent.signals must be a list",
                category="schema_mismatch",
            )
        fetchcore_signals = tuple(
            signal_class.from_mapping(item) for item in raw_signals
        )
        fetchcore_intent = search_intent_class(
            exact_terms=_string_tuple(intent.get("exact_terms", [])),
            semantic_terms=_string_tuple(intent.get("semantic_terms", [])),
            hints=_string_tuple(intent.get("hints", [])),
            signals=fetchcore_signals,
        )

        fetchcore_requirements = tuple(
            search_requirement_class(
                id=str(item.get("id", "")),
                knowledge_type=str(item.get("knowledge_type", "")),
                capabilities=_string_tuple(item.get("capabilities", [])),
                required=bool(item.get("required", True)),
                minimum_relevant=int(str(item.get("minimum_relevant", 1))),
                target=int(str(item.get("target", 1))),
                priority=int(str(item.get("priority", 0))),
            )
            for item in requirements
        )

        raw_retrieval = scope.get("retrieval")
        fetchcore_retrieval = None
        if raw_retrieval is not None:
            if not isinstance(raw_retrieval, Mapping):
                raise KnowledgeSearchError(
                    "FetchCore adapter retrieval scope must be an object",
                    category="schema_mismatch",
                )
            retrieval_mapping = {
                str(key): value for key, value in raw_retrieval.items()
            }
            serialized_mode = retrieval_mapping.pop("mode", None)
            effective_mode = _retrieval_mode_from_mapping(retrieval_mapping)
            if (
                serialized_mode is not None
                and str(serialized_mode) != effective_mode
            ):
                raise KnowledgeSearchError(
                    "FetchCore adapter retrieval mode does not match capability toggles",
                    category="schema_mismatch",
                    metadata={
                        "integration": "fetchcore",
                        "serialized_mode": str(serialized_mode),
                        "effective_mode": effective_mode,
                    },
                )
            try:
                fetchcore_retrieval = retrieval_config_class.from_mapping(
                    retrieval_mapping
                )
            except Exception as exc:
                if isinstance(exc, retrieval_error_class):
                    raise KnowledgeSearchError(
                        str(exc),
                        category=str(getattr(exc, "category", "schema_mismatch")),
                        metadata={
                            "integration": "fetchcore",
                            **_object_mapping(getattr(exc, "metadata", {})),
                        },
                    ) from exc
                raise

        raw_settings = scope.get("settings", {})
        if not isinstance(raw_settings, Mapping):
            raise KnowledgeSearchError(
                "FetchCore adapter scope.settings must be an object",
                category="schema_mismatch",
            )

        fetchcore_scope = search_scope_class(
            workspace=Path(str(scope.get("workspace", "."))),
            revision=_optional_string(scope.get("revision")),
            repository=_optional_string(scope.get("repository")),
            knowledge_types=_string_tuple(scope.get("knowledge_types", [])),
            max_results=int(str(scope.get("max_results", 0))),
            mode=str(scope.get("mode", "discovery")),
            repository_paths=_string_tuple(scope.get("repository_paths", [])),
            result_namespace=str(scope.get("result_namespace", "knowledge-search")),
            settings={str(key): value for key, value in raw_settings.items()},
            retrieval=fetchcore_retrieval,
        )

        try:
            response = backend.search(
                fetchcore_intent,
                fetchcore_scope,
                fetchcore_requirements,
            )
        except Exception as exc:
            if isinstance(exc, search_error_class):
                raise KnowledgeSearchError(
                    str(exc),
                    category=str(getattr(exc, "category", "failed")),
                    metadata=_object_mapping(getattr(exc, "metadata", {})),
                ) from exc
            raise

        to_mapping = getattr(response, "to_mapping", None)
        if not callable(to_mapping):
            raise KnowledgeSearchError(
                "FetchCore backend returned an invalid response contract",
                category="schema_mismatch",
                metadata={"backend": backend_id, "integration": "fetchcore"},
            )
        mapping = to_mapping()
        if not isinstance(mapping, Mapping):
            raise KnowledgeSearchError(
                "FetchCore response mapping is invalid",
                category="schema_mismatch",
                metadata={"backend": backend_id, "integration": "fetchcore"},
            )
        return {str(key): value for key, value in mapping.items()}

    def _backend(self, backend_id: str) -> Any:
        try:
            module_name, class_name, _capabilities = _FETCHCORE_BACKENDS[backend_id]
        except KeyError as exc:
            raise KnowledgeSearchError(
                f"unsupported FetchCore backend {backend_id!r}",
                category="unavailable",
                metadata={"backend": backend_id, "integration": "fetchcore"},
            ) from exc
        module = self._load_module(module_name)
        backend_class = self._required_attribute(module, class_name)
        return backend_class()

    def _load_module(self, name: str) -> ModuleType:
        try:
            return self._module_loader(name)
        except ModuleNotFoundError as exc:
            raise KnowledgeSearchError(
                "FetchCore is not available in the current environment",
                category="unavailable",
                metadata={
                    "integration": "fetchcore",
                    "module": name,
                    "missing_module": exc.name,
                },
            ) from exc

    @staticmethod
    def _required_attribute(module: ModuleType, name: str) -> Any:
        value = getattr(module, name, None)
        if value is None:
            raise KnowledgeSearchError(
                f"installed FetchCore is missing required contract {name!r}",
                category="schema_mismatch",
                metadata={"integration": "fetchcore", "module": module.__name__},
            )
        return value


class FetchCoreBackendAdapter:
    """Expose one FetchCore backend through AgentsOrch KnowledgeSearchBackend."""

    def __init__(
        self,
        target_backend_id: str,
        *,
        runtime: FetchCoreRuntime | None = None,
    ) -> None:
        """Initialize one late-bound backend adapter."""
        try:
            _module_name, _class_name, capabilities = _FETCHCORE_BACKENDS[
                target_backend_id
            ]
        except KeyError as exc:
            raise ValueError(
                f"unsupported FetchCore backend {target_backend_id!r}"
            ) from exc
        self.target_backend_id = target_backend_id
        self.backend_id = f"fetchcore-{target_backend_id}"
        self.retrieval_capabilities = capabilities
        self._runtime = runtime or InstalledFetchCoreRuntime()

    def search(
        self,
        intent: SearchIntent,
        scope: SearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        """Translate one AgentsOrch search call through FetchCore."""
        expected = self.retrieval_capabilities.to_mapping()
        actual = {
            str(key): bool(value)
            for key, value in self._runtime.capabilities(
                self.target_backend_id
            ).items()
        }
        if actual != expected:
            raise KnowledgeSearchError(
                "FetchCore backend capability contract does not match AgentsOrch adapter",
                category="schema_mismatch",
                metadata={
                    "integration": "fetchcore",
                    "backend": self.target_backend_id,
                    "expected": expected,
                    "actual": actual,
                },
            )

        scope_mapping = scope.to_mapping()
        scope_mapping["settings"] = dict(scope.settings)
        response = self._runtime.search(
            backend_id=self.target_backend_id,
            intent=intent.to_mapping(),
            scope=scope_mapping,
            requirements=tuple(item.to_mapping() for item in requirements),
        )
        return _response_from_mapping(self.backend_id, response)


def builtin_fetchcore_backends() -> tuple[FetchCoreBackendAdapter, ...]:
    """Return late-bound FetchCore adapters without importing FetchCore itself."""
    return tuple(FetchCoreBackendAdapter(backend_id) for backend_id in _FETCHCORE_BACKENDS)


def _response_from_mapping(
    adapter_backend_id: str,
    value: Mapping[str, object],
) -> KnowledgeSearchResponse:
    raw_results = value.get("results", [])
    if not isinstance(raw_results, (list, tuple)):
        raise KnowledgeSearchError(
            "FetchCore response.results must be a list",
            category="schema_mismatch",
            metadata={"integration": "fetchcore", "backend": adapter_backend_id},
        )
    metadata = _object_mapping(value.get("metadata", {}))
    metadata.setdefault("fetchcore_adapter", True)
    metadata.setdefault(
        "fetchcore_backend",
        adapter_backend_id.removeprefix("fetchcore-"),
    )
    return KnowledgeSearchResponse(
        backend=adapter_backend_id,
        status=str(value.get("status", "failed")),
        results=tuple(_result_from_mapping(item) for item in raw_results),
        metadata=metadata,
        duration_ms=int(str(value.get("duration_ms", 0))),
    )


def _result_from_mapping(value: object) -> SearchResult:
    if not isinstance(value, Mapping):
        raise KnowledgeSearchError(
            "FetchCore search result must be an object",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )
    raw_capability_sources = value.get("capability_sources", {})
    if not isinstance(raw_capability_sources, Mapping):
        raise KnowledgeSearchError(
            "FetchCore capability_sources must be an object",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )
    capability_sources = cast(
        dict[str, SearchCapabilitySource],
        {
            str(key): str(source)
            for key, source in raw_capability_sources.items()
        },
    )
    raw_signals = value.get("matched_signals", [])
    raw_observations = value.get("observations", [])
    raw_relationships = value.get("relationships", [])
    raw_matches = value.get("query_matches", [])
    if not all(
        isinstance(item, (list, tuple))
        for item in (
            raw_signals,
            raw_observations,
            raw_relationships,
            raw_matches,
        )
    ):
        raise KnowledgeSearchError(
            "FetchCore result evidence collections must be lists",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )

    return SearchResult(
        id=str(value.get("id", "")),
        source=str(value.get("source", "")),
        source_ref=str(value.get("source_ref", "")),
        knowledge_type=str(value.get("knowledge_type", "")),
        content=str(value.get("content", "")),
        score=float(str(value.get("score", 0.0))),
        query_alignment_score=_optional_float(value.get("query_alignment_score")),
        capabilities=_string_tuple(value.get("capabilities", [])),
        capability_sources=capability_sources,
        matched_terms=_string_tuple(value.get("matched_terms", [])),
        matched_signals=tuple(
            QuerySignal.from_mapping(item) for item in raw_signals
        ),
        reasons=_string_tuple(value.get("reasons", [])),
        line_start=_optional_int(value.get("line_start")),
        line_end=_optional_int(value.get("line_end")),
        revision=_optional_string(value.get("revision")),
        checksum=_optional_string(value.get("checksum")),
        trust_level=str(value.get("trust_level", "reviewed")),
        source_type=str(value.get("source_type", "repository_file")),
        authority_hints=_string_tuple(value.get("authority_hints", [])),
        observations=tuple(
            EvidenceObservation.from_mapping(item) for item in raw_observations
        ),
        relationships=tuple(
            _relationship_from_mapping(item) for item in raw_relationships
        ),
        query_matches=tuple(
            QueryMatchEvidence.from_mapping(item) for item in raw_matches
        ),
        metadata=_object_mapping(value.get("metadata", {})),
    )


def _relationship_from_mapping(value: object) -> SearchRelationship:
    if not isinstance(value, Mapping):
        raise KnowledgeSearchError(
            "FetchCore relationship must be an object",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )
    return SearchRelationship(
        type=str(value.get("type", "")),
        target=str(value.get("target", "")),
        confidence=float(str(value.get("confidence", 1.0))),
        discovered_from=_optional_string(value.get("discovered_from")),
    )


def _retrieval_mode_from_mapping(value: Mapping[str, object]) -> str:
    """Derive retrieval mode from serialized capability toggles.

    RetrievalConfig.to_mapping() includes a derived mode field while
    RetrievalConfig.from_mapping() reconstructs mode from dense/hybrid
    toggles. The adapter validates that derived field without making mode an
    independent source of truth.
    """
    enabled: dict[str, bool] = {}
    for capability in ("dense", "hybrid"):
        raw_toggle = value.get(capability)
        if raw_toggle is None:
            raw_toggle = {}
        if not isinstance(raw_toggle, Mapping):
            raise KnowledgeSearchError(
                "FetchCore adapter retrieval toggles must be objects",
                category="schema_mismatch",
                metadata={
                    "integration": "fetchcore",
                    "capability": capability,
                },
            )
        raw_enabled = raw_toggle.get("enabled", False)
        if not isinstance(raw_enabled, bool):
            raise KnowledgeSearchError(
                "FetchCore adapter retrieval toggles must expose boolean enabled values",
                category="schema_mismatch",
                metadata={
                    "integration": "fetchcore",
                    "capability": capability,
                },
            )
        enabled[capability] = raw_enabled

    if enabled["hybrid"]:
        return "hybrid"
    if enabled["dense"]:
        return "dense"
    return "lexical"

def _object_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise KnowledgeSearchError(
            "FetchCore mapping contract is invalid",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )
    return {str(key): item for key, item in value.items()}


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise KnowledgeSearchError(
            "FetchCore string collection must be a list",
            category="schema_mismatch",
            metadata={"integration": "fetchcore"},
        )
    return tuple(str(item) for item in value)


def _optional_string(value: object) -> str | None:
    return None if value is None else str(value)


def _optional_int(value: object) -> int | None:
    return None if value is None else int(str(value))


def _optional_float(value: object) -> float | None:
    return None if value is None else float(str(value))
