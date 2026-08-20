from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextProviderResult,
    ContextResolutionReport,
    ContextResolutionRequest,
    ContextResolutionPolicy,
    ContextResolver,
    CrossRepositoryPolicy,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.context.ranking import evaluate_candidate, evaluation_ordering_key
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.context.providers.github_issues import GitHubIssuesProvider
from agentsorch.models import ContextProfileDefinition, PlanStep
from agentsorch.schemas import validate


class LocalFixtureProvider:
    adapter_id = "governance-local"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        del request
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="local-candidate",
                    provider=definition.id,
                    source="src/service.py",
                    knowledge_type="code",
                    content="def service(): ...",
                    score=0.8,
                ),
            ),
        )


class ThresholdProvider:
    adapter_id = "governance-threshold"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        if request.mode == "reference":
            source_ref = request.references[0].source_ref
            exact_reference = True
        else:
            source_ref = "repo://owner/repo/docs/low-relevance"
            exact_reference = False
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id=f"threshold-{request.mode}",
                    provider=definition.id,
                    source=source_ref,
                    source_ref=source_ref,
                    source_type="document",
                    knowledge_type="documentation",
                    content="weak lexical match",
                    score=0.05,
                    exact_reference=exact_reference,
                ),
            ),
        )


class UnauthorizedProvider:
    adapter_id = "governance-unauthorized"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        del definition, request
        raise ContextProviderError("GitHub authorization failed", category="unauthorized")


class RecordingGitHubClient:
    def __init__(self, body: str = "Issue body") -> None:
        self.body = body
        self.calls: list[tuple[str, int]] = []

    def get_issue(self, repository: str, number: int) -> dict[str, object]:
        self.calls.append((repository, number))
        return {
            "number": number,
            "title": f"Issue {number}",
            "body": self.body,
            "state": "open",
            "labels": [],
            "updated_at": "2026-08-11T00:00:00Z",
            "html_url": f"https://github.com/{repository}/issues/{number}",
        }

    def search_issues(
        self, repository: str, query: str, *, limit: int
    ) -> tuple[dict[str, object], ...]:
        del repository, query, limit
        return ()


class RecordingReferenceProvider:
    adapter_id = "governance-reference-discovery"

    def __init__(self, *, resolve_reference: bool = True) -> None:
        self.resolve_reference = resolve_reference
        self.modes: list[str] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.modes.append(request.mode)
        if request.mode == "reference" and not self.resolve_reference:
            return ContextProviderResult(provider=definition.id, status="not_found")
        source_ref = (
            request.references[0].source_ref
            if request.mode == "reference"
            else f"repo://{definition.id}/discovered"
        )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id=f"{definition.id}-{request.mode}",
                    provider=definition.id,
                    source=source_ref,
                    source_ref=source_ref,
                    content=request.mode,
                    knowledge_type="documentation",
                    score=0.8,
                    exact_reference=request.mode == "reference",
                ),
            ),
        )


def _contracts(goal: str) -> tuple[Demand, CanonicalContextState, PlanStep]:
    demand = Demand(id="demand-governance", goal=goal, repository="owner/repo")
    state = CanonicalContextState(
        run_id="run-governance",
        demand_id=demand.id,
        plan_id="plan-governance",
        plan_version=1,
        version=0,
        scope={"repositories": ["owner/repo"]},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="Implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    return demand, state, step


def _resolve(
    tmp_path: Path,
    *,
    goal: str,
    definitions: dict[str, ContextProviderDefinition],
    providers: tuple[str, ...],
    allow_network: bool = False,
    cross_repository: CrossRepositoryPolicy | None = None,
    min_discovery_relevance: float | None = None,
) -> ContextResolutionReport:
    config = load_config(tmp_path, include_global=False)
    policy = replace(
        config.context_resolution,
        providers=providers,
        allow_network=allow_network,
        cross_repository=cross_repository or config.context_resolution.cross_repository,
        min_discovery_relevance=(
            min_discovery_relevance
            if min_discovery_relevance is not None
            else config.context_resolution.min_discovery_relevance
        ),
    )
    demand, state, step = _contracts(goal)
    return ContextResolver(providers=definitions, policy=policy).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=ContextProfileDefinition(id="developer", providers=providers),
        workspace=tmp_path,
        revision="abc123",
    )


def test_context_network_policy_blocks_external_factory_but_keeps_local_provider(
    tmp_path: Path,
) -> None:
    factory_calls = 0

    def factory(
        definition: ContextProviderDefinition, request: ContextResolutionRequest
    ) -> RecordingGitHubClient:
        nonlocal factory_calls
        del definition, request
        factory_calls += 1
        return RecordingGitHubClient()

    external = GitHubIssuesProvider(factory)
    external.adapter_id = "governance-external"
    register_context_provider_adapter(external, replace=True)
    register_context_provider_adapter(LocalFixtureProvider(), replace=True)
    definitions = {
        "github-issues": ContextProviderDefinition(
            id="github-issues",
            adapter="governance-external",
            requires_network=True,
            capabilities=("reference", "discovery"),
        ),
        "local": ContextProviderDefinition(
            id="local",
            adapter="governance-local",
            capabilities=("discovery",),
        ),
    }

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions=definitions,
        providers=("github-issues", "local"),
    )

    assert factory_calls == 0
    assert any(item.source == "src/service.py" for item in report.selected)
    blocked = [item for item in report.provider_results if item.provider == "github-issues"]
    assert blocked
    assert all(item.status == "blocked" for item in blocked)
    assert all(item.metadata["reason"] == "network_not_allowed" for item in blocked)
    assert report.unresolved_references[0]["reason"] == "network_not_allowed"


@pytest.mark.parametrize(
    ("reference", "cross_policy", "allowed"),
    [
        ("#12", CrossRepositoryPolicy(), True),
        ("other/repo#12", CrossRepositoryPolicy(), False),
        ("other/repo#12", CrossRepositoryPolicy(enabled=True), False),
        (
            "other/repo#12",
            CrossRepositoryPolicy(enabled=True, allowed_repositories=("other/repo",)),
            True,
        ),
        (
            "other/repo#12",
            CrossRepositoryPolicy(enabled=True, allowed_owners=("other",)),
            True,
        ),
        (
            "other/repo#12",
            CrossRepositoryPolicy(
                enabled=True,
                allowed_repositories=("acme/contracts",),
                allowed_owners=("other",),
            ),
            True,
        ),
        (
            "https://github.com/other/repo/issues/12",
            CrossRepositoryPolicy(),
            False,
        ),
        (
            "other/repo#12",
            CrossRepositoryPolicy(enabled=True, allow_any_repository=True),
            True,
        ),
    ],
)
def test_cross_repository_policy_is_explicit_and_auditable(
    tmp_path: Path,
    reference: str,
    cross_policy: CrossRepositoryPolicy,
    allowed: bool,
) -> None:
    client = RecordingGitHubClient()
    provider = GitHubIssuesProvider(lambda definition, request: client)
    provider.adapter_id = "governance-cross-repo"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="governance-cross-repo",
        requires_network=True,
        capabilities=("reference",),
        settings={"repository": "current"},
    )

    report = _resolve(
        tmp_path,
        goal=f"Implement according to {reference}",
        definitions={"github-issues": definition},
        providers=("github-issues",),
        allow_network=True,
        cross_repository=cross_policy,
    )

    assert bool(client.calls) is allowed
    if allowed:
        assert report.unresolved_references == ()
    else:
        assert report.unresolved_references[0]["reason"] == "cross_repository_not_allowed"
        assert report.provider_results[0].metadata["external_call_performed"] is False


def test_relationship_cannot_escape_cross_repository_policy(tmp_path: Path) -> None:
    client = RecordingGitHubClient(body="Depends on other/repo#13")
    provider = GitHubIssuesProvider(lambda definition, request: client)
    provider.adapter_id = "governance-relationship-cross-repo"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="governance-relationship-cross-repo",
        requires_network=True,
        capabilities=("reference", "relationships"),
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
        allow_network=True,
    )

    assert client.calls == [("owner/repo", 12)]
    assert any(
        item["reason"] == "cross_repository_not_allowed"
        for item in report.relationships_not_followed
    )


def test_discovery_threshold_does_not_remove_explicit_reference(tmp_path: Path) -> None:
    register_context_provider_adapter(ThresholdProvider(), replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="governance-threshold",
        capabilities=("reference", "discovery"),
    )

    discovery = _resolve(
        tmp_path,
        goal="Implement a weak lexical match",
        definitions={"github-issues": definition},
        providers=("github-issues",),
        min_discovery_relevance=0.50,
    )
    direct = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
        min_discovery_relevance=0.50,
    )

    assert discovery.selected == ()
    assert any(item["reason"] == "below_min_discovery_relevance" for item in discovery.discarded)
    assert any(item.exact_reference for item in direct.selected)


def test_direct_reference_success_skips_same_provider_discovery(tmp_path: Path) -> None:
    direct = RecordingReferenceProvider()
    register_context_provider_adapter(direct, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter=direct.adapter_id,
        capabilities=("reference", "discovery"),
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
    )

    assert direct.modes == ["reference"]
    skipped = next(item for item in report.provider_results if item.mode == "discovery")
    assert skipped.status == "skipped"
    assert skipped.metadata["reason"] == "direct_reference_resolved"


@pytest.mark.parametrize("discovery_on_failure", [False, True])
def test_reference_failure_discovery_requires_explicit_opt_in(
    tmp_path: Path, discovery_on_failure: bool
) -> None:
    provider = RecordingReferenceProvider(resolve_reference=False)
    provider.adapter_id = f"governance-reference-failure-{discovery_on_failure}"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter=provider.adapter_id,
        capabilities=("reference", "discovery"),
        settings={"discovery_on_reference_failure": discovery_on_failure},
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
    )

    assert provider.modes == (
        ["reference", "discovery"] if discovery_on_failure else ["reference"]
    )
    if not discovery_on_failure:
        skipped = next(item for item in report.provider_results if item.mode == "discovery")
        assert skipped.metadata["reason"] == "direct_reference_unresolved"


def test_partial_reference_result_does_not_discover_by_default(tmp_path: Path) -> None:
    provider = RecordingReferenceProvider()
    provider.adapter_id = "governance-reference-partial"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter=provider.adapter_id,
        capabilities=("reference", "discovery"),
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12 and #13",
        definitions={"github-issues": definition},
        providers=("github-issues",),
    )

    assert provider.modes == ["reference"]
    skipped = next(item for item in report.provider_results if item.mode == "discovery")
    assert skipped.metadata["reason"] == "direct_reference_unresolved"
    assert [item["source_ref"] for item in report.unresolved_references] == [
        "github://owner/repo/issues/13"
    ]


def test_reference_does_not_suppress_discovery_for_other_provider(tmp_path: Path) -> None:
    direct = RecordingReferenceProvider()
    direct.adapter_id = "governance-reference-owner"
    discovery = RecordingReferenceProvider()
    discovery.adapter_id = "governance-reference-other"
    register_context_provider_adapter(direct, replace=True)
    register_context_provider_adapter(discovery, replace=True)
    definitions = {
        "github-issues": ContextProviderDefinition(
            id="github-issues",
            adapter=direct.adapter_id,
            capabilities=("reference", "discovery"),
        ),
        "local": ContextProviderDefinition(
            id="local",
            adapter=discovery.adapter_id,
            capabilities=("discovery",),
        ),
    }

    _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions=definitions,
        providers=("github-issues", "local"),
    )

    assert direct.modes == ["reference"]
    assert discovery.modes == ["discovery"]


def test_negative_authority_hint_is_an_explainable_penalty(tmp_path: Path) -> None:
    policy = load_config(tmp_path, include_global=False).context_resolution
    current = EvidenceCandidate(
        id="current",
        provider="fixture",
        source="src/current.py",
        knowledge_type="documentation",
        content="current",
        score=0.70,
        authority_hints=("implementation",),
    )
    legacy = replace(
        current,
        id="legacy",
        source="src/legacy.py",
        content="legacy",
        score=0.95,
        authority_hints=("legacy",),
    )

    current_evaluation = evaluate_candidate(current, policy)
    legacy_evaluation = evaluate_candidate(legacy, policy)

    assert legacy_evaluation.penalty_total == 0.35
    assert legacy_evaluation.penalties[0].reason == "authority_hint:legacy"
    assert evaluation_ordering_key(current, current_evaluation) < evaluation_ordering_key(
        legacy, legacy_evaluation
    )


def test_source_type_penalties_are_explicit_and_legacy_positive_weights_are_ignored() -> None:
    policy = ContextResolutionPolicy.from_mapping(
        {
            "source_type_penalties": {"template": 0.40},
            "source_type_weights": {"issue": 0.99, "process": -0.15},
            "exact_reference_weight": 999,
            "relationship_weight": 999,
        }
    )
    baseline = ContextResolutionPolicy.from_mapping(
        {"source_type_penalties": {"template": 0.40, "process": 0.15}}
    )
    issue = EvidenceCandidate(
        id="issue",
        provider="fixture",
        source="github://owner/repo/issues/1",
        source_ref="github://owner/repo/issues/1",
        source_type="issue",
        knowledge_type="documentation",
        content="issue",
        score=0.8,
    )
    template = replace(issue, id="template", source="template.md", source_type="template")
    process = replace(issue, id="process", source="process.md", source_type="process")

    assert evaluate_candidate(issue, policy) == evaluate_candidate(issue, baseline)
    assert evaluate_candidate(template, policy).penalty_total == 0.40
    assert evaluate_candidate(process, policy).penalty_total == 0.15


def test_explicit_reference_failure_is_reported_and_projectable(tmp_path: Path) -> None:
    register_context_provider_adapter(UnauthorizedProvider(), replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="governance-unauthorized",
        capabilities=("reference",),
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
    )

    assert report.provider_results[0].status == "unauthorized"
    assert report.unresolved_references[0]["reason"] == "unauthorized"
    relationships = report.state_event_data()["relationships"]
    assert isinstance(relationships, list)
    assert any(
        item["type"] == "unresolved_reference"
        for item in relationships
    )
    validate("context-resolution.schema.json", report.to_mapping())


def test_disabled_provider_keeps_explicit_reference_in_audit(tmp_path: Path) -> None:
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="governance-unauthorized",
        enabled=False,
        capabilities=("reference",),
    )

    report = _resolve(
        tmp_path,
        goal="Implement according to #12",
        definitions={"github-issues": definition},
        providers=("github-issues",),
    )

    assert report.provider_results[0].status == "skipped"
    assert report.unresolved_references[0]["reason"] == "disabled"
