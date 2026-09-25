from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path
from typing import cast

import pytest

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextQuery,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceObservation,
    QueryMatchEvidence,
    RepositorySourceReference,
)
from agentsorch.contracts import CanonicalContextState, Demand, RunEvent
from agentsorch.knowledge.retrieval import (
    RetrievalBackendCapabilities,
    RetrievalConfig,
    RetrievalConfigurationError,
)
from agentsorch.knowledge.search import (
    KnowledgeSearchProvider,
    KnowledgeSearchResponse,
    SearchIntent,
    SearchRequirement,
    SearchResult,
    SearchScope,
    register_knowledge_search_backend,
)
from agentsorch.knowledge.backends.local_semantic import LocalSemanticBackend, LocalSemanticCodeProvider
from agentsorch.knowledge.backends.opensearch import OpenSearchBackend
from agentsorch.knowledge.backends.qdrant_vector import QdrantVectorBackend
from agentsorch.knowledge.backends.solr import SolrBackend
from agentsorch.models import (
    ContextProfileDefinition,
    EvidenceRequirement,
    ExecutionPlan,
    PlanStep,
)
from agentsorch.context.query.planning import QuerySignal
from agentsorch.state import StateReducer


class LegacyFixtureSearchBackend:
    """Pre-#115 backend shape used to prove compatibility without declarations."""

    def __init__(self, backend_id: str) -> None:
        self.backend_id = backend_id
        self.calls: list[
            tuple[SearchIntent, SearchScope, tuple[SearchRequirement, ...]]
        ] = []

    def search(
        self,
        intent: SearchIntent,
        scope: SearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        self.calls.append((intent, scope, requirements))
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="success",
            results=(),
        )


class FixtureSearchBackend:
    def __init__(
        self,
        backend_id: str,
        *,
        retrieval_capabilities: RetrievalBackendCapabilities | None = None,
    ) -> None:
        self.backend_id = backend_id
        self.retrieval_capabilities = (
            retrieval_capabilities or RetrievalBackendCapabilities(lexical=True)
        )
        self.calls: list[
            tuple[SearchIntent, SearchScope, tuple[SearchRequirement, ...]]
        ] = []

    def search(
        self,
        intent: SearchIntent,
        scope: SearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        self.calls.append((intent, scope, requirements))
        result = SearchResult(
            id="search_result_fixture",
            source="src/needle.py",
            source_ref="src/needle.py",
            knowledge_type="code",
            content="def NeedleIdentifier(): return True",
            score=0.9,
            query_alignment_score=0.9,
            capabilities=("implementation",),
            capability_sources={"implementation": "provider_classification"},
            matched_terms=intent.terms,
            matched_signals=intent.signals,
            observations=(
                EvidenceObservation(
                    category="identifier",
                    subtype="symbol",
                    value="NeedleIdentifier",
                    source_ref="src/needle.py",
                    revision=scope.revision,
                    checksum="sha256:fixture",
                    provenance="canonical_repository_knowledge",
                ),
            ),
            query_matches=tuple(
                QueryMatchEvidence(
                    signal=signal,
                    match_type="exact_structural",
                    channels=("identifier_symbol",),
                    matched_values=("NeedleIdentifier",),
                    source_ref="src/needle.py",
                    strength=1.0,
                    normalized_contribution=1.0,
                )
                for signal in intent.signals
            ),
            reasons=("symbol:NeedleIdentifier",),
            revision=scope.revision,
            checksum="sha256:fixture",
            metadata={
                "symbols": ["NeedleIdentifier"],
                "matched_query_signal_channels": [
                    {
                        "query_signal": {"type": "exact", "value": "NeedleIdentifier"},
                        "channels": {"symbol": ["needleidentifier"]},
                    }
                ],
                "pre_cutoff_rank": 1,
                "returned": True,
            },
        )
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="success",
            results=(result,),
            metadata={"output_truncated": False},
            duration_ms=7,
        )


def _contracts() -> tuple[Demand, PlanStep, ExecutionPlan, CanonicalContextState]:
    demand = Demand(id="demand-search", goal="Implement NeedleIdentifier")
    step = PlanStep(
        id="execute",
        objective="implement the requested identifier",
        profile="search-profile",
        executor="codex",
        max_context_tokens=4_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    plan = ExecutionPlan(
        id="plan-search",
        demand_id=demand.id,
        steps=(step,),
        requires_confirmation=False,
    )
    state = CanonicalContextState.initial(run_id="run-search", demand=demand, plan=plan)
    return demand, step, plan, state


def _request(root: Path) -> ContextResolutionRequest:
    demand, _, _, _ = _contracts()
    signal = QuerySignal(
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
    requirement = EvidenceRequirement(
        id="implementation",
        knowledge_type="code",
        minimum_relevant=1,
        target=1,
        priority=100,
        capabilities=("implementation",),
    )
    return ContextResolutionRequest(
        demand=demand,
        workspace=root,
        revision="fixture-revision",
        query=ContextQuery(exact_terms=(signal.value,), signals=(signal,)),
        knowledge_types=("code",),
        max_candidates=10,
        evidence_requirements=(requirement,),
    )


def test_knowledge_search_provider_normalizes_backend_results(tmp_path: Path) -> None:
    backend = FixtureSearchBackend("fixture-search")
    register_knowledge_search_backend(backend, replace=True)
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code", "implementation"),
        settings={"backend": backend.backend_id},
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert result.status == "success"
    assert result.metadata["search_backend"] == backend.backend_id
    assert result.metadata["backend_candidates"] == 1
    assert result.metadata["backend_duration_ms"] == 7
    assert result.metadata["output_truncated"] is False
    assert result.candidates[0].provider == definition.id
    assert result.candidates[0].source_identity == "src/needle.py"
    assert result.candidates[0].metadata["search_result_id"] == "search_result_fixture"
    assert result.candidates[0].metadata["matched_query_signals"]
    assert result.candidates[0].metadata["matched_query_signal_channels"]
    assert result.candidates[0].metadata["pre_cutoff_rank"] == 1
    assert result.candidates[0].metadata["returned"] is True
    assert result.candidates[0].observations[0].subtype == "symbol"
    assert result.candidates[0].query_matches[0].channels == (
        "identifier_symbol",
    )
    search_requirement = backend.calls[0][2][0]
    assert search_requirement.id == "implementation"
    assert search_requirement.knowledge_type == "code"
    assert search_requirement.capabilities == ("implementation",)
    assert search_requirement.priority == 100
    assert search_requirement.target == 1
    assert "min_alignment_score" not in search_requirement.to_mapping()
    assert not {"satisfied_requirements", "coverage"}.intersection(
        result.metadata
    )


def test_search_requirement_contains_only_retrieval_allocation_hints() -> None:
    assert {item.name for item in fields(SearchRequirement)} == {
        "id",
        "knowledge_type",
        "capabilities",
        "required",
        "minimum_relevant",
        "target",
        "priority",
    }
    assert not {"satisfied_requirements", "coverage"}.intersection(
        {item.name for item in fields(SearchResult)}
    )


def test_knowledge_search_provider_routes_exact_repository_source_neutrally(
    tmp_path: Path,
) -> None:
    backend = FixtureSearchBackend("fixture-repository-source")
    register_knowledge_search_backend(backend, replace=True)
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "repository_source", "code"),
        settings={"backend": backend.backend_id},
    )
    reference = RepositorySourceReference(
        repository="owner/repo",
        source_ref="src/needle.py",
        raw="../needle.py",
        origin_source_ref="src/controllers/controller.py",
        revision="fixture-revision",
    )
    request = replace(
        _request(tmp_path),
        mode="repository_source",
        repository_sources=(reference,),
    )

    result = KnowledgeSearchProvider().resolve(definition, request)

    scope = backend.calls[0][1]
    assert scope.mode == "repository_source"
    assert scope.repository == "owner/repo"
    assert scope.revision == "fixture-revision"
    assert scope.repository_paths == ("src/needle.py",)
    assert [item.source for item in result.candidates] == ["src/needle.py"]
    assert result.metadata["repository_source_mismatch_count"] == 0


def test_provider_passes_code_and_tests_as_distinct_allocation_hints(
    tmp_path: Path,
) -> None:
    backend = FixtureSearchBackend("requirement-aware")
    register_knowledge_search_backend(backend, replace=True)
    request = replace(
        _request(tmp_path),
        evidence_requirements=(
            EvidenceRequirement(
                id="tests",
                knowledge_type="tests",
                minimum_relevant=1,
                target=2,
                priority=90,
            ),
            EvidenceRequirement(
                id="implementation",
                knowledge_type="code",
                minimum_relevant=1,
                target=3,
                priority=100,
                capabilities=("implementation",),
            ),
        ),
    )

    KnowledgeSearchProvider().resolve(
        ContextProviderDefinition(
            id="search",
            adapter="knowledge-search",
            capabilities=("discovery", "code", "tests", "implementation"),
            settings={"backend": backend.backend_id},
        ),
        request,
    )

    requirements = backend.calls[0][2]
    assert [(item.id, item.knowledge_type, item.target, item.priority) for item in requirements] == [
        ("tests", "tests", 2, 90),
        ("implementation", "code", 3, 100),
    ]


def test_same_search_intent_can_be_sent_to_multiple_backends(tmp_path: Path) -> None:
    intent = SearchIntent(exact_terms=("NeedleIdentifier",))
    scope = SearchScope(
        workspace=tmp_path,
        revision="fixture-revision",
        repository=None,
        knowledge_types=("code",),
        max_results=10,
    )
    requirements = (SearchRequirement(id="implementation", knowledge_type="code"),)
    left = FixtureSearchBackend("left")
    right = FixtureSearchBackend("right")

    left_result = left.search(intent, scope, requirements)
    right_result = right.search(intent, scope, requirements)

    assert left.calls[0][0] is intent
    assert right.calls[0][0] is intent
    assert left_result.results == right_result.results


def test_compatible_backend_swap_preserves_neutral_structural_evidence(
    tmp_path: Path,
) -> None:
    left = FixtureSearchBackend("structural-left")
    right = FixtureSearchBackend("structural-right")
    register_knowledge_search_backend(left, replace=True)
    register_knowledge_search_backend(right, replace=True)
    provider = KnowledgeSearchProvider()
    request = _request(tmp_path)

    candidates = []
    for backend in (left, right):
        result = provider.resolve(
            ContextProviderDefinition(
                id="search",
                adapter="knowledge-search",
                capabilities=("discovery", "code", "implementation"),
                settings={"backend": backend.backend_id},
            ),
            request,
        )
        candidates.append(result.candidates[0])

    assert candidates[0].observations == candidates[1].observations
    assert candidates[0].query_matches == candidates[1].query_matches
    assert candidates[0].relationships == candidates[1].relationships


def test_local_semantic_implements_backend_contract_without_legacy_provider(
    tmp_path: Path,
) -> None:
    (tmp_path / "needle.py").write_text(
        "def NeedleIdentifier():\n    return True\n", encoding="utf-8"
    )
    settings = {
        "file_patterns": ["*.py"],
        "exclude_dirs": [".git"],
        "max_files_scanned": 10,
        "max_file_bytes": 100_000,
        "max_total_bytes": 1_000_000,
        "max_matches": 10,
        "context_lines": 0,
        "merge_adjacent_lines": 1,
        "default_knowledge_type": "code",
    }
    intent = SearchIntent(exact_terms=("NeedleIdentifier",))
    scope = SearchScope(
        workspace=tmp_path,
        revision="fixture-revision",
        repository=None,
        knowledge_types=("code",),
        max_results=10,
        result_namespace="local-semantic-code",
        settings=settings,
    )

    backend_result = LocalSemanticBackend().search(intent, scope, ())
    provider_result = LocalSemanticCodeProvider().resolve(
        ContextProviderDefinition(
            id="local-semantic-code",
            adapter="local-semantic-code",
            capabilities=("discovery", "code"),
            settings=settings,
        ),
        _request(tmp_path),
    )

    assert backend_result.backend == "local-semantic"
    assert backend_result.results[0].source == "needle.py"
    assert provider_result.candidates[0].source == "needle.py"
    assert provider_result.metadata["search_backend"] == "local-semantic"


def test_backend_swap_preserves_governance_and_projected_evidence(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    requirement = EvidenceRequirement(
        id="implementation",
        knowledge_type="code",
        minimum_relevant=1,
        target=1,
        priority=100,
        capabilities=("implementation",),
    )
    profile = ContextProfileDefinition(
        id="search-profile",
        knowledge_types=("code",),
        state_include=("evidence",),
        providers=("search",),
        evidence_requirements=(requirement,),
        max_items=10,
        max_input_tokens=4_000,
    )
    demand, step, plan, state = _contracts()

    def run(backend_id: str) -> tuple[object, tuple[tuple[str, str, str], ...]]:
        register_knowledge_search_backend(FixtureSearchBackend(backend_id), replace=True)
        definition = ContextProviderDefinition(
            id="search",
            adapter="knowledge-search",
            capabilities=("discovery", "code", "implementation"),
            settings={"backend": backend_id},
        )
        report = ContextResolver(
            providers={"search": definition},
            policy=replace(config.context_resolution, providers=("search",)),
        ).resolve(
            demand=demand,
            step=step,
            state=state,
            profile=profile,
            workspace=tmp_path,
            revision="fixture-revision",
        )
        search_calls = cast(
            list[dict[str, object]], report.telemetry["knowledge_search_calls"]
        )
        search_call = search_calls[0]
        assert search_call["backend"] == backend_id
        assert search_call["candidate_count"] == 1
        assert search_call["output_truncated"] is False
        assert search_call["duration_ms"] == 7
        event = RunEvent.create(
            sequence=1,
            run_id=state.run_id,
            event_type="context.resolution.completed",
            state_version=state.version + 1,
            data=report.state_event_data(),
        )
        resolved_state = StateReducer().reduce(state, event)
        view = ContextBuilder(tmp_path, {profile.id: profile}).build(
            demand=demand,
            step=step,
            plan=plan,
            state=resolved_state,
        )
        projected = tuple(
            (item.knowledge_type, item.source, item.content)
            for item in view.items
            if item.metadata.get("evidence_id")
        )
        return report.coverage.to_mapping(), projected

    left_coverage, left_view = run("fixture-left")
    right_coverage, right_view = run("fixture-right")

    assert left_coverage == right_coverage
    assert left_view == right_view
    assert left_view == (("code", "src/needle.py", "def NeedleIdentifier(): return True"),)


def test_builtin_configuration_selects_local_backend_declaratively(
    tmp_path: Path,
) -> None:
    definition = load_config(tmp_path, include_global=False).context_providers[
        "local-semantic-code"
    ]

    assert definition.adapter == "knowledge-search"
    assert "repository_source" in definition.capabilities
    assert definition.settings["backend"] == "local-semantic"
    assert "max_matches" not in definition.settings
    assert load_config(
        tmp_path, include_global=False
    ).context_resolution.max_candidates_per_provider == 80


def test_explicit_candidate_budget_overrides_builtin_default(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        "context_resolution:\n  max_candidates_per_provider: 7\n",
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    assert config.context_resolution.max_candidates_per_provider == 7


def test_local_backend_never_exceeds_scope_and_reports_stable_pre_cutoff_order(
    tmp_path: Path,
) -> None:
    for index in range(6):
        (tmp_path / f"candidate-{index}.py").write_text(
            "needle = True\n", encoding="utf-8"
        )
    settings = {
        "file_patterns": ["*.py"],
        "exclude_dirs": [".git"],
        "max_files_scanned": 10,
        "max_file_bytes": 100_000,
        "max_total_bytes": 1_000_000,
        "max_matches": 10,
        "context_lines": 0,
        "merge_adjacent_lines": 1,
        "default_knowledge_type": "code",
    }
    scope = SearchScope(
        workspace=tmp_path,
        revision="fixture-revision",
        repository=None,
        knowledge_types=("code",),
        max_results=3,
        settings=settings,
    )

    response = LocalSemanticBackend().search(
        SearchIntent(semantic_terms=("needle",)), scope, ()
    )

    assert len(response.results) == 3
    assert response.metadata["candidates_found_before_cutoff"] == 6
    assert response.metadata["candidates_returned"] == 3
    assert response.metadata["output_limit"] == 3
    assert response.metadata["output_truncated"] is True
    assert response.metadata["cutoff_score"] == response.results[-1].score
    ordered = cast(
        list[dict[str, object]],
        response.metadata["candidate_order_before_cutoff"],
    )
    assert [item["pre_cutoff_rank"] for item in ordered] == list(range(1, 7))
    assert [item["source"] for item in ordered[:3]] == [
        item.source for item in response.results
    ]
    assert [item["returned"] for item in ordered] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]

    explicit_lower_cap = LocalSemanticBackend().search(
        SearchIntent(semantic_terms=("needle",)),
        replace(scope, max_results=5, settings={**settings, "max_matches": 2}),
        (),
    )
    assert len(explicit_lower_cap.results) == 2
    assert explicit_lower_cap.metadata["output_limit"] == 2



def test_retrieval_config_defaults_to_current_lexical_behavior() -> None:
    config = RetrievalConfig.from_mapping(None)

    assert config.mode == "lexical"
    assert config.dense.enabled is False
    assert config.hybrid.enabled is False
    assert config.reranking.enabled is False
    assert config.ltr.enabled is False
    assert config.dense.embedding.provider == "ollama"
    assert config.dense.embedding.model == "embeddinggemma"
    assert config.dense.embedding.timeout_seconds is None
    assert config.dense.embedding.request_batch_size is None


def test_hybrid_requires_dense() -> None:
    with pytest.raises(
        RetrievalConfigurationError,
        match="requires retrieval.dense.enabled",
    ):
        RetrievalConfig.from_mapping(
            {
                "dense": {"enabled": False},
                "hybrid": {"enabled": True, "strategy": "rrf"},
            }
        )


def test_provider_rejects_unsupported_dense_before_backend_execution(
    tmp_path: Path,
) -> None:
    backend = FixtureSearchBackend("fixture-lexical")
    register_knowledge_search_backend(backend, replace=True)
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code", "implementation"),
        settings={
            "backend": backend.backend_id,
            "retrieval": {
                "dense": {
                    "enabled": True,
                    "embedding": {
                        "provider": "ollama",
                        "model": "embeddinggemma",
                    },
                },
                "hybrid": {"enabled": False, "strategy": "rrf"},
            },
        },
    )

    with pytest.raises(ContextProviderError) as exc_info:
        KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert exc_info.value.category == "unsupported_capability"
    assert exc_info.value.metadata == {
        "backend": backend.backend_id,
        "capability": "dense",
    }
    assert backend.calls == []


def test_provider_passes_neutral_dense_intent_without_leaking_it_to_backend_settings(
    tmp_path: Path,
) -> None:
    backend = FixtureSearchBackend(
        "fixture-dense",
        retrieval_capabilities=RetrievalBackendCapabilities(dense=True),
    )
    register_knowledge_search_backend(backend, replace=True)
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code", "implementation"),
        settings={
            "backend": backend.backend_id,
            "retrieval": {
                "dense": {
                    "enabled": True,
                    "embedding": {
                        "provider": "ollama",
                        "model": "embeddinggemma",
                    },
                }
            },
            "backend_settings": {"endpoint": "fixture"},
        },
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    scope = backend.calls[0][1]
    assert scope.retrieval is not None
    assert scope.retrieval.mode == "dense"
    assert scope.retrieval.dense.embedding.provider == "ollama"
    assert scope.retrieval.dense.embedding.model == "embeddinggemma"
    assert scope.settings == {"endpoint": "fixture"}
    assert result.metadata["retrieval"]["mode"] == "dense"


def test_legacy_provider_configuration_remains_unmodified(tmp_path: Path) -> None:
    backend = FixtureSearchBackend("fixture-legacy")
    register_knowledge_search_backend(backend, replace=True)
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code", "implementation"),
        settings={
            "backend": backend.backend_id,
            "backend_settings": {"endpoint": "fixture"},
        },
    )

    KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    scope = backend.calls[0][1]
    assert scope.retrieval is None
    assert scope.settings == {"endpoint": "fixture"}



def test_legacy_backend_without_capability_declaration_keeps_old_config_behavior(
    tmp_path: Path,
) -> None:
    backend = LegacyFixtureSearchBackend("legacy-no-declaration")
    register_knowledge_search_backend(cast(object, backend), replace=True)  # type: ignore[arg-type]
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code"),
        settings={"backend": backend.backend_id},
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert result.status == "success"
    assert len(backend.calls) == 1
    assert "backend_retrieval_capabilities" not in result.metadata


def test_new_retrieval_config_requires_backend_capability_declaration(
    tmp_path: Path,
) -> None:
    backend = LegacyFixtureSearchBackend("legacy-no-declaration-new-config")
    register_knowledge_search_backend(cast(object, backend), replace=True)  # type: ignore[arg-type]
    definition = ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code"),
        settings={
            "backend": backend.backend_id,
            "retrieval": {
                "dense": {"enabled": True},
                "hybrid": {"enabled": False},
            },
        },
    )

    with pytest.raises(ContextProviderError) as exc_info:
        KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert exc_info.value.category == "unsupported_capability"
    assert exc_info.value.metadata == {
        "backend": backend.backend_id,
        "capability": "dense",
    }
    assert backend.calls == []



def test_builtin_backends_declare_current_retrieval_capabilities() -> None:
    assert LocalSemanticBackend.retrieval_capabilities.to_mapping() == {
        "lexical": True,
        "dense": False,
        "hybrid": False,
        "reranking": False,
        "ltr": False,
    }
    assert SolrBackend.retrieval_capabilities.to_mapping() == {
        "lexical": True,
        "dense": True,
        "hybrid": True,
        "reranking": False,
        "ltr": False,
    }
    assert OpenSearchBackend.retrieval_capabilities.to_mapping() == {
        "lexical": True,
        "dense": True,
        "hybrid": True,
        "reranking": False,
        "ltr": False,
    }
    assert QdrantVectorBackend.retrieval_capabilities.to_mapping() == {
        "lexical": False,
        "dense": True,
        "hybrid": True,
        "reranking": False,
        "ltr": False,
    }



@pytest.mark.parametrize(
    ("dense_enabled", "hybrid_enabled", "expected_mode"),
    [
        (False, False, "lexical"),
        (True, False, "dense"),
        (True, True, "hybrid"),
    ],
)
def test_retrieval_mode_matrix_for_valid_combinations(
    dense_enabled: bool,
    hybrid_enabled: bool,
    expected_mode: str,
) -> None:
    config = RetrievalConfig.from_mapping(
        {
            "dense": {"enabled": dense_enabled},
            "hybrid": {"enabled": hybrid_enabled, "strategy": "rrf"},
        }
    )

    assert config.mode == expected_mode



def test_qdrant_hybrid_does_not_claim_standalone_lexical_capability() -> None:
    capabilities = QdrantVectorBackend.retrieval_capabilities

    assert capabilities.lexical is False
    assert capabilities.dense is True
    assert capabilities.hybrid is True



def test_invalid_hybrid_mode_fails_during_configuration_load(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        (
            "context_providers:\n"
            "  local-semantic-code:\n"
            "    settings:\n"
            "      retrieval:\n"
            "        dense:\n"
            "          enabled: false\n"
            "        hybrid:\n"
            "          enabled: true\n"
            "          strategy: rrf\n"
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        RetrievalConfigurationError,
        match="requires retrieval.dense.enabled",
    ):
        load_config(tmp_path, include_global=False)


def test_backend_support_is_not_confused_with_configuration_semantics(
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        (
            "context_providers:\n"
            "  local-semantic-code:\n"
            "    settings:\n"
            "      retrieval:\n"
            "        dense:\n"
            "          enabled: true\n"
            "        hybrid:\n"
            "          enabled: false\n"
        ),
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    retrieval = config.context_providers["local-semantic-code"].settings["retrieval"]
    assert isinstance(retrieval, dict)
    assert retrieval["dense"]["enabled"] is True

def test_retrieval_embedding_transport_controls_round_trip_without_backend_leakage() -> None:
    config = RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "ollama",
                    "model": "embeddinggemma",
                    "request_batch_size": 32,
                    "timeout_seconds": 120,
                },
            }
        }
    )

    embedding = config.dense.embedding
    assert embedding.provider == "ollama"
    assert embedding.model == "embeddinggemma"
    assert embedding.request_batch_size == 32
    assert embedding.timeout_seconds == 120.0
    assert embedding.to_mapping() == {
        "provider": "ollama",
        "model": "embeddinggemma",
        "timeout_seconds": 120.0,
        "request_batch_size": 32,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("request_batch_size", 0),
        ("timeout_seconds", 0),
        ("timeout_seconds", float("inf")),
    ],
)
def test_retrieval_embedding_transport_controls_fail_closed(
    field: str,
    value: object,
) -> None:
    with pytest.raises(RetrievalConfigurationError):
        RetrievalConfig.from_mapping(
            {
                "dense": {
                    "enabled": True,
                    "embedding": {
                        "provider": "ollama",
                        "model": "embeddinggemma",
                        field: value,
                    },
                }
            }
        )
