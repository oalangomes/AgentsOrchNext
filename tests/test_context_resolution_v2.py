from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextProviderResult,
    ContextResolutionReport,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    _detect_conflicts,
    build_context_query,
    evaluate_context_quality,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.context.providers.github_issues import GitHubIssuesProvider
from agentsorch.models import ContextProfileDefinition, PlanStep


BENCHMARK_003_EXPLICIT_PRECISION_BASELINE = 3 / 7
BENCHMARK_003_DISCOVERY_PRECISION_BASELINE = 1 / 3


class FakeGitHubClient:
    def __init__(self) -> None:
        self.issues = {
            1385: self._issue(1385, "Canonical contract", "Scope medications:read."),
            1386: self._issue(1386, "Authorization", "Authorization uses an active grant."),
            1387: self._issue(
                1387,
                "Read capabilities",
                "Depends on #1385 and owner/repo#1386.\nBackground reference #9999.",
            ),
        }

    @staticmethod
    def _issue(number: int, title: str, body: str) -> dict[str, object]:
        return {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "updated_at": "2026-08-11T00:00:00Z",
            "html_url": f"https://github.com/owner/repo/issues/{number}",
            "labels": [{"name": "requirement"}],
        }

    def get_issue(self, repository: str, number: int) -> dict[str, object]:
        assert repository == "owner/repo"
        return self.issues[number]

    def search_issues(
        self, repository: str, query: str, *, limit: int
    ) -> tuple[dict[str, object], ...]:
        assert repository == "owner/repo"
        assert "get_medication_history" in query
        return (self.issues[1387],)[:limit]


class Benchmark003GitHubClient:
    """Frozen NeuroTrack-shaped issue graph with no network dependency."""

    def __init__(self) -> None:
        self.issues = {
            1385: FakeGitHubClient._issue(
                1385,
                "Canonical medication history contract",
                (
                    "Medication history uses medications:read. Default period is 30 days and "
                    "maximum period is 180 days. Pagination defaults to 20 and is limited to 50. "
                    "The cursor is opaque.\nDepends on #1389 and #1390."
                ),
            ),
            1386: FakeGitHubClient._issue(
                1386,
                "Governed authorization",
                "Authorization requires an active grant.\nDepends on #1391 and #1393.",
            ),
            1387: FakeGitHubClient._issue(
                1387,
                "Read-only get_medication_history capability",
                "External assistants use a read-only capability.\nDepends on #1385 and #1386.",
            ),
            1388: FakeGitHubClient._issue(
                1388,
                "Medication history observability",
                "Operational telemetry for the medication history capability.",
            ),
            1389: FakeGitHubClient._issue(
                1389,
                "Medication history response mapping",
                "Map the governed contract into the read-only response.",
            ),
            1390: FakeGitHubClient._issue(
                1390,
                "Medication history repository query",
                "Query medication history without mutating clinical data.",
            ),
            1391: FakeGitHubClient._issue(
                1391,
                "Grant validation",
                "Validate the grant before reading medication history.",
            ),
            1392: FakeGitHubClient._issue(
                1392,
                "Medication history audit trail",
                "Audit read-only medication history access.",
            ),
            1393: FakeGitHubClient._issue(
                1393,
                "External assistant authorization tests",
                "Test governed authorization for external assistants.",
            ),
        }
        self.get_calls: list[int] = []
        self.search_calls: list[str] = []

    def get_issue(self, repository: str, number: int) -> dict[str, object]:
        assert repository == "owner/repo"
        self.get_calls.append(number)
        return self.issues[number]

    def search_issues(
        self, repository: str, query: str, *, limit: int
    ) -> tuple[dict[str, object], ...]:
        assert repository == "owner/repo"
        assert "get_medication_history" in query
        self.search_calls.append(query)
        return tuple(self.issues[number] for number in (1387, 1388, 1392))[:limit]


class FixtureProvider:
    adapter_id = "fixture-v2"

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
                    id="noise",
                    provider=definition.id,
                    source=".github/CODE_OF_CONDUCT.md",
                    knowledge_type="documentation",
                    content="medication history",
                    score=1.0,
                ),
                EvidenceCandidate(
                    id="readme",
                    provider=definition.id,
                    source="README.md",
                    knowledge_type="documentation",
                    content="Use grants and medications:read",
                    score=0.98,
                ),
                EvidenceCandidate(
                    id="contract",
                    provider=definition.id,
                    source="docs/business-rules/medications.md",
                    knowledge_type="business_rules",
                    content="Use grants and medications:read",
                    score=0.30,
                    trust_level="trusted",
                    authority_hints=("canonical_contract",),
                ),
            ),
        )


class UnavailableProvider:
    adapter_id = "unavailable-v2"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        del definition, request
        raise ContextProviderError("provider is offline", category="unavailable")


class ConflictProvider:
    adapter_id = "conflict-v2"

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
                    id="contract-old",
                    provider=definition.id,
                    source="contract://medications",
                    source_ref="contract://medications",
                    source_type="document",
                    knowledge_type="business_rules",
                    content="Default period is 60 days",
                    revision="v1",
                    score=0.8,
                ),
                EvidenceCandidate(
                    id="contract-new",
                    provider=definition.id,
                    source="contract://medications",
                    source_ref="contract://medications",
                    source_type="document",
                    knowledge_type="business_rules",
                    content="Default period is 30 days",
                    revision="v2",
                    score=0.9,
                ),
            ),
        )


def _runtime_contracts() -> tuple[Demand, CanonicalContextState, PlanStep]:
    demand = Demand(
        id="demand-v2",
        goal=(
            "Implemente a capability read-only get_medication_history para external assistants "
            "conforme #1387"
        ),
        repository="owner/repo",
    )
    state = CanonicalContextState(
        run_id="run-v2",
        demand_id=demand.id,
        plan_id="plan-v2",
        plan_version=1,
        version=0,
        scope={"repositories": ["owner/repo"]},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="Implement the demand",
        profile="developer",
        executor="codex",
        max_context_tokens=24_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    return demand, state, step


def test_query_builder_v2_separates_identifiers_phrases_and_references() -> None:
    demand, state, _ = _runtime_contracts()

    query = build_context_query(
        demand=demand,
        state=state,
        repository="owner/repo",
        limit=16,
    )

    assert "get_medication_history" in query.exact_terms
    assert "external assistants" in query.semantic_terms
    assert "get" not in {item.casefold() for item in query.semantic_terms}
    assert query.references[0].source_ref == "github://owner/repo/issues/1387"


def test_authority_ranking_and_exclusions_beat_lexical_noise(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    definition = ContextProviderDefinition(
        id="fixture",
        adapter="fixture-v2",
        capabilities=("discovery",),
    )
    register_context_provider_adapter(FixtureProvider(), replace=True)
    resolver = ContextResolver(
        providers={"fixture": definition},
        policy=replace(
            config.context_resolution,
            providers=("fixture",),
            max_evidence=1,
        ),
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("fixture",),
        knowledge_types=("business_rules", "documentation"),
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )

    assert [item.source for item in report.selected] == ["docs/business-rules/medications.md"]
    assert any(item["reason"] == "source_policy_excluded" for item in report.discarded)
    evaluation = next(
        item for item in report.evaluations if item.candidate_id == report.selected[0].id
    )
    assert evaluation.authority == 0.80
    assert evaluation.relevance == 0.30
    assert "ranking" not in report.selected[0].metadata


def test_reference_expansion_is_bounded_deduplicated_and_audited(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    client = FakeGitHubClient()
    client.issues[1385]["body"] = "Depends on #1387."
    provider = GitHubIssuesProvider(lambda definition, request: client)
    provider.adapter_id = "fixture-github-v2"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="fixture-github-v2",
        capabilities=("reference", "discovery", "relationships"),
        settings={"repository": "owner/repo", "search_results": 10},
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("github-issues",),
        knowledge_types=("business_rules", "relationships"),
    )
    resolver = ContextResolver(
        providers={"github-issues": definition},
        policy=replace(
            config.context_resolution,
            providers=("github-issues",),
            relationship_max_depth=2,
            relationship_max_nodes=5,
        ),
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )

    identities = {item.source_identity for item in report.selected}
    assert {
        "github://owner/repo/issues/1385",
        "github://owner/repo/issues/1386",
        "github://owner/repo/issues/1387",
    } <= identities
    assert "github://owner/repo/issues/9999" not in identities
    assert len(report.relationships_followed) == 2
    assert any(
        item["reason"] == "relationship_type_not_allowed"
        for item in report.relationships_not_followed
    )
    assert any(
        item["reason"] == "already_resolved_or_cycle" for item in report.relationships_not_followed
    )
    assert report.to_mapping()["schema_version"] == 2
    assert report.metrics["relationship_expansion_count"] == 2


def _resolve_benchmark_003(
    tmp_path: Path,
    *,
    goal: str,
) -> tuple[ContextResolutionReport, Benchmark003GitHubClient, int]:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    demand = replace(demand, goal=goal)
    client = Benchmark003GitHubClient()
    provider = GitHubIssuesProvider(lambda definition, request: client)
    provider.adapter_id = "benchmark-github-v2"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="benchmark-github-v2",
        capabilities=("reference", "discovery", "relationships"),
        settings={"repository": "owner/repo"},
    )
    resolver = ContextResolver(
        providers={"github-issues": definition},
        policy=replace(config.context_resolution, providers=("github-issues",)),
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("github-issues",),
        knowledge_types=("business_rules",),
    )

    return (
        resolver.resolve(
            demand=demand,
            step=step,
            state=state,
            profile=profile,
            workspace=tmp_path,
            revision="benchmark-003-fixture",
        ),
        client,
        resolver.policy.relationship_max_nodes,
    )


def test_benchmark_003_explicit_reference_gate_is_offline_and_deterministic(
    tmp_path: Path,
) -> None:
    report, client, relationship_bound = _resolve_benchmark_003(
        tmp_path,
        goal="Implemente get_medication_history conforme #1387.",
    )

    selected_sources = {item.source_identity for item in report.selected}
    compiled = "\n".join(item.content for item in report.selected)
    assert report.metrics["reference_count"] == 1
    assert report.metrics["resolved_reference_count"] == 1
    assert report.metrics["unresolved_reference_count"] == 0
    assert report.metrics["relationship_expansion_count"] <= relationship_bound
    assert client.search_calls == []
    assert client.get_calls[0] == 1387
    assert len(set(client.get_calls)) <= relationship_bound + 1
    assert any(
        result.mode == "discovery"
        and result.status == "skipped"
        and result.metadata["reason"] == "direct_reference_resolved"
        for result in report.provider_results
    )
    for critical_rule in (
        "grant",
        "medications:read",
        "30 days",
        "180 days",
        "20",
        "50",
        "opaque",
    ):
        assert critical_rule in compiled

    relevant_sources = {
        "github://owner/repo/issues/1385",
        "github://owner/repo/issues/1386",
        "github://owner/repo/issues/1387",
    }
    assert relevant_sources <= selected_sources
    quality = evaluate_context_quality(report, relevant_sources=relevant_sources)
    assert quality.recall == 1.0
    assert quality.precision >= BENCHMARK_003_EXPLICIT_PRECISION_BASELINE


def test_benchmark_003_discovery_gate_is_offline_and_deterministic(
    tmp_path: Path,
) -> None:
    report, client, relationship_bound = _resolve_benchmark_003(
        tmp_path,
        goal=(
            "Implemente uma capability read-only get_medication_history para external "
            "assistants com autorização governada, paginação e limites de período."
        ),
    )

    selected_sources = {item.source_identity for item in report.selected}
    compiled = "\n".join(item.content for item in report.selected)
    assert report.metrics["reference_count"] == 0
    assert report.metrics["relationship_expansion_count"] <= relationship_bound
    assert len(client.search_calls) == 1
    assert len(set(client.get_calls)) <= relationship_bound
    for critical_rule in (
        "grant",
        "medications:read",
        "30 days",
        "180 days",
        "20",
        "50",
        "opaque",
    ):
        assert critical_rule in compiled
    relevant_sources = {
        "github://owner/repo/issues/1385",
        "github://owner/repo/issues/1386",
        "github://owner/repo/issues/1387",
    }
    assert relevant_sources <= selected_sources
    quality = evaluate_context_quality(report, relevant_sources=relevant_sources)
    assert quality.recall == 1.0
    assert quality.precision >= BENCHMARK_003_DISCOVERY_PRECISION_BASELINE


def test_relationship_depth_limit_is_recorded(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    client = FakeGitHubClient()
    client.issues[1385]["body"] = "Depends on #1400."
    client.issues[1400] = FakeGitHubClient._issue(1400, "Deep dependency", "Too deep")
    provider = GitHubIssuesProvider(lambda definition, request: client)
    provider.adapter_id = "depth-github-v2"
    register_context_provider_adapter(provider, replace=True)
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="depth-github-v2",
        capabilities=("reference", "discovery", "relationships"),
        settings={"repository": "owner/repo"},
    )
    resolver = ContextResolver(
        providers={"github-issues": definition},
        policy=replace(
            config.context_resolution,
            providers=("github-issues",),
            relationship_max_depth=1,
        ),
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("github-issues",),
        knowledge_types=("business_rules",),
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )

    assert "github://owner/repo/issues/1400" not in {
        item.source_identity for item in report.selected
    }
    assert any(item["reason"] == "max_depth" for item in report.relationships_not_followed)


def test_provider_unavailability_is_isolated_and_audited(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    register_context_provider_adapter(UnavailableProvider(), replace=True)
    definition = ContextProviderDefinition(
        id="offline",
        adapter="unavailable-v2",
        capabilities=("discovery",),
    )
    resolver = ContextResolver(
        providers={"offline": definition},
        policy=replace(config.context_resolution, providers=("offline",)),
    )
    profile = ContextProfileDefinition(id="developer", providers=("offline",))

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )

    assert report.selected == ()
    assert report.provider_results[0].status == "unavailable"
    assert report.provider_results[0].metadata["failure_isolated"] is True


def test_conflicting_revisions_are_exposed_to_state_and_artifact(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    demand, state, step = _runtime_contracts()
    register_context_provider_adapter(ConflictProvider(), replace=True)
    definition = ContextProviderDefinition(
        id="contracts",
        adapter="conflict-v2",
        capabilities=("discovery",),
    )
    resolver = ContextResolver(
        providers={"contracts": definition},
        policy=replace(config.context_resolution, providers=("contracts",)),
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("contracts",),
        knowledge_types=("business_rules",),
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )

    assert report.metrics["conflict_count"] == 1
    assert report.conflicts[0]["canonical_key"] == "contract://medications"
    relationships = report.state_event_data()["relationships"]
    assert isinstance(relationships, list)
    assert report.conflicts[0] in relationships


def test_distinct_slices_of_one_document_are_not_conflicts() -> None:
    candidates = (
        EvidenceCandidate(
            id="slice-a",
            provider="fixture",
            source="src/orders.py",
            source_ref="src/orders.py",
            knowledge_type="code",
            content="def get_order(): ...",
            score=0.8,
            checksum="sha256:slice-a",
            metadata={
                "slice_ref": "src/orders.py#L10-L12",
                "document_checksum": "sha256:document",
            },
        ),
        EvidenceCandidate(
            id="slice-b",
            provider="fixture",
            source="src/orders.py",
            source_ref="src/orders.py",
            knowledge_type="code",
            content="def get_order_history(): ...",
            score=0.9,
            checksum="sha256:slice-b",
            metadata={
                "slice_ref": "src/orders.py#L40-L44",
                "document_checksum": "sha256:document",
            },
        ),
    )

    assert _detect_conflicts(candidates) == ()


def test_same_logical_slice_with_competing_revisions_is_a_conflict() -> None:
    candidates = tuple(
        EvidenceCandidate(
            id=f"slice-{revision}",
            provider="fixture",
            source="src/orders.py",
            source_ref="src/orders.py",
            knowledge_type="code",
            content=content,
            score=0.9,
            revision=revision,
            checksum=f"sha256:{revision}",
            metadata={"slice_ref": "src/orders.py#L40-L44"},
        )
        for revision, content in (("v1", "return old"), ("v2", "return new"))
    )

    conflicts = _detect_conflicts(candidates)

    assert len(conflicts) == 1
    assert conflicts[0]["representation_key"] == "slice:src/orders.py#L40-L44"
