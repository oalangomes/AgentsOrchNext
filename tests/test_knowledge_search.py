from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import cast

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextQuery,
    ContextResolutionRequest,
    ContextResolver,
)
from agentsorch.contracts import CanonicalContextState, Demand, RunEvent
from agentsorch.knowledge_search import (
    KnowledgeSearchProvider,
    KnowledgeSearchResponse,
    SearchIntent,
    SearchRequirement,
    SearchResult,
    SearchScope,
    register_knowledge_search_backend,
)
from agentsorch.local_semantic import LocalSemanticBackend, LocalSemanticCodeProvider
from agentsorch.models import (
    ContextProfileDefinition,
    EvidenceRequirement,
    ExecutionPlan,
    PlanStep,
)
from agentsorch.query_planning import QuerySignal
from agentsorch.state import StateReducer


class FixtureSearchBackend:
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
            reasons=("symbol:NeedleIdentifier",),
            revision=scope.revision,
            checksum="sha256:fixture",
            metadata={"symbols": ["NeedleIdentifier"]},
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
    demand, step, _, state = _contracts()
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
        step=step,
        state=state,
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
    assert backend.calls[0][2][0].id == "implementation"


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
    assert definition.settings["backend"] == "local-semantic"
