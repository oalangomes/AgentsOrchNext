from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextQuery,
    ContextResolutionRequest,
    EvidenceObservation,
    QueryMatchEvidence,
)
from agentsorch.contracts import Demand
from agentsorch.knowledge.fetchcore_adapter import (
    FetchCoreBackendAdapter,
    InstalledFetchCoreRuntime,
    _retrieval_mode_from_mapping,
)
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchProvider,
    SearchIntent,
    SearchRequirement,
    SearchScope,
    get_knowledge_search_backend,
    register_knowledge_search_backend,
)
from agentsorch.models import EvidenceRequirement


class FixtureRuntime:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.capability_override: Mapping[str, bool] | None = None

    def capabilities(self, backend_id: str) -> Mapping[str, bool]:
        if self.capability_override is not None:
            return self.capability_override
        if backend_id == "qdrant-vector":
            return {
                "lexical": False,
                "dense": True,
                "hybrid": True,
                "reranking": False,
                "ltr": False,
            }
        if backend_id == "local-semantic":
            return {
                "lexical": True,
                "dense": False,
                "hybrid": False,
                "reranking": False,
                "ltr": False,
            }
        return {
            "lexical": True,
            "dense": True,
            "hybrid": True,
            "reranking": False,
            "ltr": False,
        }

    def search(
        self,
        *,
        backend_id: str,
        intent: Mapping[str, object],
        scope: Mapping[str, object],
        requirements: tuple[Mapping[str, object], ...],
    ) -> Mapping[str, object]:
        self.calls.append(
            {
                "backend_id": backend_id,
                "intent": dict(intent),
                "scope": dict(scope),
                "requirements": tuple(dict(item) for item in requirements),
            }
        )
        signal = dict(intent["signals"][0])  # type: ignore[index]
        return {
            "backend": backend_id,
            "status": "success",
            "results": [
                {
                    "id": "fetchcore-hit-1",
                    "source": "src/needle.py",
                    "source_ref": "src/needle.py",
                    "knowledge_type": "code",
                    "content": "class NeedleIdentifier: pass",
                    "score": 0.91,
                    "query_alignment_score": 0.91,
                    "capabilities": ["implementation"],
                    "capability_sources": {
                        "implementation": "provider_classification"
                    },
                    "matched_terms": ["NeedleIdentifier"],
                    "matched_signals": [signal],
                    "reasons": ["identifier_symbol"],
                    "revision": "fixture-revision",
                    "checksum": "sha256:fixture",
                    "observations": [
                        {
                            "category": "identifier",
                            "subtype": "symbol",
                            "value": "NeedleIdentifier",
                            "source_ref": "src/needle.py",
                            "revision": "fixture-revision",
                            "checksum": "sha256:fixture",
                            "provenance": "canonical_repository_knowledge",
                        }
                    ],
                    "relationships": [
                        {
                            "type": "calls",
                            "target": "NeedleDependency",
                            "confidence": 0.8,
                            "discovered_from": "canonical_relation",
                        }
                    ],
                    "query_matches": [
                        {
                            "signal": signal,
                            "match_type": "exact_structural",
                            "channels": ["identifier_symbol"],
                            "matched_values": ["NeedleIdentifier"],
                            "source_ref": "src/needle.py",
                            "strength": 1.0,
                            "normalized_contribution": 1.0,
                            "provenance": "fetchcore_fixture",
                            "derivation": [],
                        }
                    ],
                    "metadata": {
                        "pre_cutoff_rank": 1,
                        "returned": True,
                    },
                }
            ],
            "metadata": {"output_truncated": False},
            "duration_ms": 5,
        }


def _signal() -> QuerySignal:
    return QuerySignal(
        value="NeedleIdentifier",
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="demand.goal",
        source="exact_identifier",
        section="goal",
        protected=True,
        required=True,
    )


def _scope(tmp_path: Path) -> SearchScope:
    return SearchScope(
        workspace=tmp_path,
        revision="fixture-revision",
        repository="owner/repo",
        knowledge_types=("code",),
        max_results=10,
        settings={"collection": "fixture"},
    )


def test_builtin_fetchcore_backend_registration_is_late_bound() -> None:
    before = {name for name in sys.modules if name.startswith("fetchcore")}
    backend = get_knowledge_search_backend("fetchcore-solr")
    after = {name for name in sys.modules if name.startswith("fetchcore")}

    assert backend.backend_id == "fetchcore-solr"
    assert before == after


def test_fetchcore_adapter_round_trips_typed_evidence(tmp_path: Path) -> None:
    runtime = FixtureRuntime()
    adapter = FetchCoreBackendAdapter("solr", runtime=runtime)
    response = adapter.search(
        SearchIntent(
            exact_terms=("NeedleIdentifier",),
            signals=(_signal(),),
        ),
        _scope(tmp_path),
        (
            SearchRequirement(
                id="implementation",
                knowledge_type="code",
                capabilities=("implementation",),
                priority=100,
            ),
        ),
    )

    assert response.backend == "fetchcore-solr"
    assert response.metadata["fetchcore_adapter"] is True
    assert response.metadata["fetchcore_backend"] == "solr"
    hit = response.results[0]
    assert isinstance(hit.matched_signals[0], QuerySignal)
    assert isinstance(hit.observations[0], EvidenceObservation)
    assert isinstance(hit.query_matches[0], QueryMatchEvidence)
    assert hit.relationships[0].type == "calls"
    assert hit.relationships[0].target == "NeedleDependency"
    assert runtime.calls[0]["backend_id"] == "solr"
    assert runtime.calls[0]["scope"]["settings"] == {"collection": "fixture"}  # type: ignore[index]


def test_fetchcore_adapter_fails_closed_on_capability_drift(tmp_path: Path) -> None:
    runtime = FixtureRuntime()
    runtime.capability_override = {
        "lexical": True,
        "dense": False,
        "hybrid": False,
        "reranking": False,
        "ltr": False,
    }
    adapter = FetchCoreBackendAdapter("solr", runtime=runtime)

    with pytest.raises(KnowledgeSearchError) as exc:
        adapter.search(
            SearchIntent(exact_terms=("NeedleIdentifier",)),
            _scope(tmp_path),
            (),
        )

    assert exc.value.category == "schema_mismatch"


def test_installed_runtime_fails_closed_when_fetchcore_is_unavailable(
    tmp_path: Path,
) -> None:
    def unavailable(_name: str):
        raise ModuleNotFoundError("missing FetchCore", name="fetchcore")

    adapter = FetchCoreBackendAdapter(
        "solr",
        runtime=InstalledFetchCoreRuntime(module_loader=unavailable),
    )

    with pytest.raises(KnowledgeSearchError) as exc:
        adapter.search(
            SearchIntent(exact_terms=("NeedleIdentifier",)),
            _scope(tmp_path),
            (),
        )

    assert exc.value.category == "unavailable"
    assert exc.value.metadata["integration"] == "fetchcore"


def test_existing_provider_normalizes_fetchcore_adapter_results(
    tmp_path: Path,
) -> None:
    runtime = FixtureRuntime()
    adapter = FetchCoreBackendAdapter("solr", runtime=runtime)
    register_knowledge_search_backend(adapter, replace=True)
    signal = _signal()
    request = ContextResolutionRequest(
        demand=Demand(id="demand-fetchcore", goal="Implement NeedleIdentifier"),
        workspace=tmp_path,
        revision="fixture-revision",
        query=ContextQuery(exact_terms=(signal.value,), signals=(signal,)),
        knowledge_types=("code",),
        max_candidates=10,
        evidence_requirements=(
            EvidenceRequirement(
                id="implementation",
                knowledge_type="code",
                minimum_relevant=1,
                target=1,
                priority=100,
                capabilities=("implementation",),
            ),
        ),
    )
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code", "implementation"),
        settings={"backend": "fetchcore-solr"},
    )

    result = KnowledgeSearchProvider().resolve(definition, request)

    assert result.status == "success"
    assert result.metadata["search_backend"] == "fetchcore-solr"
    assert result.candidates[0].source_ref == "src/needle.py"
    assert result.candidates[0].observations[0].subtype == "symbol"
    assert result.candidates[0].query_matches[0].channels == (
        "identifier_symbol",
    )
    assert result.candidates[0].relationships[0].provider == "search"


def test_fetchcore_retrieval_mode_mapping_is_derived() -> None:
    mapping = {
        "dense": {"enabled": True, "embedding": {"provider": "ollama", "model": "embeddinggemma"}},
        "hybrid": {"enabled": True, "strategy": "rrf"},
        "reranking": {"enabled": False},
        "ltr": {"enabled": False},
    }

    assert _retrieval_mode_from_mapping(mapping) == "hybrid"


def test_fetchcore_retrieval_mode_mapping_rejects_invalid_toggle_shapes() -> None:
    with pytest.raises(KnowledgeSearchError, match="retrieval toggles"):
        _retrieval_mode_from_mapping({"dense": True})


def test_builtin_solr_provider_selects_fetchcore_without_changing_local_default(
    tmp_path: Path,
) -> None:
    """The explicit Solr provider migrates without changing the local bootstrap."""
    from agentsorch.configuration import load_config

    config = load_config(tmp_path, include_global=False)
    assert config.context_providers["solr-knowledge"].settings["backend"] == "fetchcore-solr"
    assert config.context_providers["local-semantic-code"].settings["backend"] == "local-semantic"
    assert get_knowledge_search_backend("fetchcore-solr").backend_id == "fetchcore-solr"


def test_fetchcore_selection_does_not_register_legacy_backends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Loading the FetchCore consumer never registers unrelated in-tree engines."""
    from agentsorch.knowledge import search as search_module

    monkeypatch.setattr(search_module, "_SEARCH_BACKENDS", {})
    selected = search_module.get_knowledge_search_backend("fetchcore-solr")
    assert selected.backend_id == "fetchcore-solr"
    assert set(search_module._SEARCH_BACKENDS) == {"fetchcore-solr"}


def test_internal_solr_backend_remains_explicit_compatibility_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Frozen historical clients can still request the in-tree Solr backend."""
    from agentsorch.knowledge import search as search_module

    monkeypatch.setattr(search_module, "_SEARCH_BACKENDS", {})
    selected = search_module.get_knowledge_search_backend("solr")
    assert selected.backend_id == "solr"
    assert set(search_module._SEARCH_BACKENDS) == {"solr"}


def test_builtin_solr_provider_fails_closed_without_fetchcore(
    tmp_path: Path,
) -> None:
    """The migration must never silently fall back to the in-tree Solr engine."""
    from agentsorch.configuration import load_config
    from agentsorch.context.resolution import ContextProviderError

    def missing(_name: str):
        raise ModuleNotFoundError("FetchCore unavailable", name="fetchcore")

    backend = FetchCoreBackendAdapter(
        "solr",
        runtime=InstalledFetchCoreRuntime(module_loader=missing),
    )
    register_knowledge_search_backend(backend, replace=True)
    definition = load_config(tmp_path, include_global=False).context_providers[
        "solr-knowledge"
    ]
    request = ContextResolutionRequest(
        demand=Demand(id="fetchcore-unavailable", goal="Find NeedleIdentifier"),
        workspace=tmp_path,
        revision="fixture-revision",
        query=ContextQuery(exact_terms=("NeedleIdentifier",)),
        knowledge_types=("code",),
        max_candidates=10,
    )

    with pytest.raises(ContextProviderError) as exc:
        KnowledgeSearchProvider().resolve(definition, request)

    assert exc.value.category == "unavailable"
    assert exc.value.metadata["integration"] == "fetchcore"
    assert exc.value.metadata["backend"] == "fetchcore-solr"
