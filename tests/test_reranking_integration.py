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
from agentsorch.knowledge.reranking_runtime import register_rerank_scorer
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
        scores = {
            "candidate-a": 0.1,
            "candidate-b": 0.95,
            "candidate-c": 0.5,
        }
        return tuple(
            RerankScore(candidate_id=item.candidate_id, score=scores[item.candidate_id])
            for item in candidates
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


def test_provider_applies_neutral_reranking_after_bounded_acquisition(
    tmp_path: Path,
) -> None:
    backend = FixtureRerankBackend("fixture-rerank-backend")
    scorer = FixtureRerankScorer()
    register_knowledge_search_backend(backend, replace=True)
    register_rerank_scorer(scorer, replace=True)
    definition = _definition(
        backend.backend_id,
        reranking={
            "enabled": True,
            "scorer": {"id": scorer.scorer_id, "version": scorer.scorer_version},
            "window_size": 2,
            "parameters": {"alpha": 0.5},
        },
    )

    result = KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert len(backend.calls) == 1
    assert len(scorer.calls) == 1
    query, scored_candidates, parameters = scorer.calls[0]
    assert query == (
        '{"contract":"agentsorch.rerank-query","version":"1","groups":{'
        '"exact":["NeedleIdentifier"],"reference":[],"semantic":[],"hint":[]}}'
    )
    assert [item.candidate_id for item in scored_candidates] == [
        "candidate-a",
        "candidate-b",
    ]
    assert parameters == (("alpha", 0.5),)

    assert [item.id for item in result.candidates] == [
        "candidate-b",
        "candidate-a",
        "candidate-c",
    ]
    assert {item.id: item.score for item in result.candidates} == {
        "candidate-a": 0.9,
        "candidate-b": 0.8,
        "candidate-c": 0.7,
    }
    assert backend.retrieval_capabilities.reranking is False

    reranking = result.metadata["reranking"]
    assert reranking["enabled"] is True
    assert reranking["applied"] is True
    assert reranking["configured_window_size"] == 2
    assert reranking["effective_window_size"] == 2
    assert str(reranking["candidate_set_fingerprint"]).startswith("sha256:")
    assert str(reranking["input_fingerprint"]).startswith("sha256:")
    assert str(reranking["output_fingerprint"]).startswith("sha256:")
    scoring_query = reranking["scoring_query"]
    assert scoring_query["serializer_id"] == "agentsorch.rerank-query"
    assert scoring_query["serializer_version"] == "1"
    assert str(scoring_query["fingerprint"]).startswith("sha256:")
    assert scoring_query["groups"] == {
        "exact": ["NeedleIdentifier"],
        "reference": [],
        "semantic": [],
        "hint": [],
    }
    assert scoring_query["text"] == query
    ordering = reranking["ordering"]
    assert [
        (item["candidate_id"], item["original_rank"], item["reranked_rank"])
        for item in ordering
    ] == [
        ("candidate-b", 2, 1),
        ("candidate-a", 1, 2),
        ("candidate-c", 3, 3),
    ]
    assert ordering[-1]["rerank_score"] is None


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


def test_missing_rerank_scorer_fails_before_candidate_acquisition(tmp_path: Path) -> None:
    backend = FixtureRerankBackend("fixture-rerank-missing-scorer")
    register_knowledge_search_backend(backend, replace=True)
    definition = _definition(
        backend.backend_id,
        reranking={
            "enabled": True,
            "scorer": {"id": "not-registered", "version": "v404"},
            "window_size": 2,
        },
    )

    with pytest.raises(ContextProviderError) as exc_info:
        KnowledgeSearchProvider().resolve(definition, _request(tmp_path))

    assert exc_info.value.category == "unavailable"
    assert exc_info.value.metadata == {
        "capability": "reranking",
        "owner": "post_acquisition",
        "scorer_id": "not-registered",
        "scorer_version": "v404",
    }
    assert backend.calls == []
