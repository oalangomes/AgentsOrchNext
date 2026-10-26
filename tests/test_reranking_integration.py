from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextQuery,
    ContextResolutionRequest,
)
from agentsorch.contracts import Demand
from agentsorch.knowledge.reranking import RerankCandidate, RerankScore
from agentsorch.knowledge import reranking_runtime
from agentsorch.knowledge.reranking_runtime import (
    RerankScorerExperimentalError,
    RerankScorerUnavailableError,
    get_rerank_scorer,
    register_rerank_scorer,
)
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


class FixtureRerankBackend:
    def __init__(self, backend_id: str) -> None:
        self.backend_id = backend_id
        self.retrieval_capabilities = RetrievalBackendCapabilities(
            lexical=True,
            reranking=False,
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
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="success",
            results=(
                _result("candidate-a", "src/a.py", 0.9, scope.revision),
                _result("candidate-b", "src/b.py", 0.8, scope.revision),
                _result("candidate-c", "src/c.py", 0.7, scope.revision),
            ),
            duration_ms=3,
        )


class FixtureRerankScorer:
    scorer_id = "fixture-neutral-reranker"
    scorer_version = "v1"

    def __init__(self) -> None:
        self.calls: list[
            tuple[
                str,
                tuple[RerankCandidate, ...],
                tuple[tuple[str, str | int | float | bool], ...],
            ]
        ] = []

    def score(
        self,
        *,
        query: str,
        candidates: tuple[RerankCandidate, ...],
        parameters: tuple[tuple[str, str | int | float | bool], ...],
    ) -> tuple[RerankScore, ...]:
        self.calls.append((query, candidates, parameters))
        return tuple(
            RerankScore(candidate_id=item.candidate_id, score=float(index))
            for index, item in enumerate(candidates, start=1)
        )


def _result(
    candidate_id: str,
    source: str,
    score: float,
    revision: str | None,
) -> SearchResult:
    return SearchResult(
        id=candidate_id,
        source=source,
        source_ref=source,
        knowledge_type="code",
        content=f"# {candidate_id}\nvalue = True",
        score=score,
        revision=revision,
        checksum=f"sha256:{candidate_id}",
    )


def _request(root: Path) -> ContextResolutionRequest:
    return ContextResolutionRequest(
        demand=Demand(id="demand-reranking", goal="Find NeedleIdentifier"),
        workspace=root,
        revision="fixture-revision",
        query=ContextQuery(exact_terms=("NeedleIdentifier",)),
        knowledge_types=("code",),
        max_candidates=3,
    )


def _definition(
    backend_id: str,
    *,
    reranking: dict[str, object],
) -> ContextProviderDefinition:
    return ContextProviderDefinition(
        id="search",
        adapter="knowledge-search",
        capabilities=("discovery", "code"),
        settings={
            "backend": backend_id,
            "retrieval": {"reranking": reranking},
        },
    )


def test_enabled_reranking_requires_explicit_scorer_identity_and_window() -> None:
    with pytest.raises(RetrievalConfigurationError) as exc_info:
        RetrievalConfig.from_mapping({"reranking": {"enabled": True}})

    assert exc_info.value.category == "unsupported_capability"
    assert exc_info.value.metadata == {
        "capability": "reranking",
        "owner": "post_acquisition",
        "missing": ["scorer.id", "scorer.version", "window_size"],
    }


def test_reranking_config_round_trips_without_vendor_defaults() -> None:
    config = RetrievalConfig.from_mapping(
        {
            "reranking": {
                "enabled": True,
                "scorer": {
                    "id": "fixture-neutral-reranker",
                    "version": "v1",
                },
                "window_size": 2,
                "parameters": {"alpha": 0.5, "instruction": "code relevance"},
            }
        }
    )

    assert config.reranking.scorer_id == "fixture-neutral-reranker"
    assert config.reranking.scorer_version == "v1"
    assert config.reranking.window_size == 2
    assert config.reranking.parameters == (
        ("alpha", 0.5),
        ("instruction", "code relevance"),
    )
    assert config.to_mapping()["reranking"] == {
        "enabled": True,
        "scorer": {"id": "fixture-neutral-reranker", "version": "v1"},
        "window_size": 2,
        "parameters": {"alpha": 0.5, "instruction": "code relevance"},
    }


def test_product_provider_fails_closed_before_acquisition_for_experimental_reranking(
    tmp_path: Path,
) -> None:
    backend = FixtureRerankBackend("fixture-rerank-experimental")
    scorer = FixtureRerankScorer()
    register_knowledge_search_backend(backend, replace=True)
    register_rerank_scorer(scorer, replace=True)
    definition = _definition(
        backend.backend_id,
        reranking={
            "enabled": True,
            "scorer": {"id": scorer.scorer_id, "version": scorer.scorer_version},
            "window_size": 2,
        },
    )

    with pytest.raises(ContextProviderError) as exc_info:
        KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert exc_info.value.category == "unsupported_capability"
    assert exc_info.value.metadata == {
        "capability": "reranking",
        "owner": "post_acquisition",
        "scorer_id": scorer.scorer_id,
        "scorer_version": scorer.scorer_version,
        "state": "experimental_not_promoted",
    }
    assert backend.calls == []
    assert scorer.calls == []


def test_experimental_registry_requires_explicit_benchmark_opt_in() -> None:
    scorer = FixtureRerankScorer()
    register_rerank_scorer(scorer, replace=True)

    with pytest.raises(RerankScorerExperimentalError):
        get_rerank_scorer(scorer.scorer_id, scorer.scorer_version)

    assert (
        get_rerank_scorer(
            scorer.scorer_id,
            scorer.scorer_version,
            allow_experimental=True,
        )
        is scorer
    )


def test_experimental_registry_still_fails_explicitly_for_missing_binding() -> None:
    with pytest.raises(RerankScorerUnavailableError) as exc_info:
        get_rerank_scorer(
            "not-registered",
            "v404",
            allow_experimental=True,
        )

    assert exc_info.value.category == "unavailable"
    assert exc_info.value.metadata == {
        "capability": "reranking",
        "owner": "post_acquisition",
        "scorer_id": "not-registered",
        "scorer_version": "v404",
    }


def test_disabled_reranking_preserves_baseline_order_and_does_not_call_scorer(
    tmp_path: Path,
) -> None:
    backend = FixtureRerankBackend("fixture-rerank-disabled")
    scorer = FixtureRerankScorer()
    register_knowledge_search_backend(backend, replace=True)
    register_rerank_scorer(scorer, replace=True)
    definition = _definition(
        backend.backend_id,
        reranking={
            "enabled": False,
            "scorer": {"id": scorer.scorer_id, "version": scorer.scorer_version},
            "window_size": 2,
        },
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert [item.id for item in result.candidates] == [
        "candidate-a",
        "candidate-b",
        "candidate-c",
    ]
    assert scorer.calls == []
    assert "reranking" not in result.metadata


def test_provider_lazily_applies_bound_scorer_without_changing_candidate_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise deferred application with a test binding, without product promotion."""
    backend = FixtureRerankBackend("fixture-rerank-bound")
    scorer = FixtureRerankScorer()
    register_knowledge_search_backend(backend, replace=True)
    register_rerank_scorer(scorer, replace=True)
    bindings: list[tuple[str, str]] = []

    def resolve_test_scorer(scorer_id: str, scorer_version: str) -> FixtureRerankScorer:
        bindings.append((scorer_id, scorer_version))
        assert get_rerank_scorer(
            scorer_id, scorer_version, allow_experimental=True
        ) is scorer
        return scorer

    # Only this test supplies a binding. The production registry continues to
    # reject experimental scorers before acquisition, as the negative test proves.
    monkeypatch.setattr(reranking_runtime, "get_rerank_scorer", resolve_test_scorer)
    definition = _definition(
        backend.backend_id,
        reranking={
            "enabled": True,
            "scorer": {"id": scorer.scorer_id, "version": scorer.scorer_version},
            "window_size": 2,
        },
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert bindings == [(scorer.scorer_id, scorer.scorer_version)]
    assert len(backend.calls) == 1
    assert len(scorer.calls) == 1
    assert [item.candidate_id for item in scorer.calls[0][1]] == [
        "candidate-a", "candidate-b"
    ]
    assert [item.id for item in result.candidates] == [
        "candidate-b", "candidate-a", "candidate-c"
    ]
    for candidate in result.candidates:
        original = {
            "candidate-a": ("src/a.py", 0.9),
            "candidate-b": ("src/b.py", 0.8),
            "candidate-c": ("src/c.py", 0.7),
        }[candidate.id]
        assert candidate.source_ref == original[0]
        assert candidate.score == original[1]
        assert candidate.content == f"# {candidate.id}\nvalue = True"
        assert candidate.revision == "fixture-revision"
        assert candidate.checksum == f"sha256:{candidate.id}"
    assert result.metadata["reranking"]["applied"] is True
    assert result.metadata["reranking"]["effective_window_size"] == 2

    # The test binding does not grant callers a product promotion afterward.
    with pytest.raises(RerankScorerExperimentalError):
        get_rerank_scorer(scorer.scorer_id, scorer.scorer_version)
