from __future__ import annotations

from pathlib import Path
from typing import Literal

from agentsorch.configuration import load_config
from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextQuery,
    ContextReference,
    ContextResolutionRequest,
    detect_references,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.github_issues import (
    GitHubIssuesProvider,
    extract_issue_relationships,
)
from agentsorch.models import PlanStep


class FakeGitHubClient:
    def __init__(self) -> None:
        self.issues = {
            1385: _issue(1385, "Canonical contract", "Scope medications:read."),
            1386: _issue(1386, "Authorization", "Authorization uses an active grant."),
            1387: _issue(
                1387,
                "Read capabilities",
                "Depends on #1385 and owner/repo#1386.\nBackground reference #9999.",
            ),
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


def _request(
    tmp_path: Path, *, mode: Literal["reference", "discovery"]
) -> ContextResolutionRequest:
    demand = Demand(id="demand", goal="Implement get_medication_history", repository="owner/repo")
    state = CanonicalContextState(
        run_id="run",
        demand_id=demand.id,
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={"repositories": ["owner/repo"]},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="Implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    reference = ContextReference(
        provider="github-issues",
        source_type="issue",
        source_ref="owner/repo#1387",
        raw="#1387",
        repository="owner/repo",
        identifier="1387",
    )
    return ContextResolutionRequest(
        demand=demand,
        step=step,
        state=state,
        workspace=tmp_path,
        revision="abc123",
        query=ContextQuery(
            exact_terms=("get_medication_history",),
            semantic_terms=("external assistants",),
            references=(reference,),
        ),
        knowledge_types=("business_rules",),
        max_candidates=10,
        mode=mode,
        references=(reference,) if mode == "reference" else (),
    )


def _definition() -> ContextProviderDefinition:
    return ContextProviderDefinition(
        id="github-issues",
        adapter="github-issues",
        capabilities=("reference", "discovery", "relationships"),
        settings={"repository": "owner/repo"},
    )


def test_reference_detector_normalizes_supported_reference_forms() -> None:
    references = detect_references(
        "Use #12, owner/other#13 and https://github.com/acme/api/issues/14 plus JIRA-9, ADR-42",
        repository="owner/repo",
    )

    assert [item.source_ref for item in references] == [
        "owner/repo#12",
        "owner/other#13",
        "acme/api#14",
        "JIRA-9",
        "ADR-042",
    ]


def test_github_provider_resolves_direct_issue_and_normalizes_relationships(
    tmp_path: Path,
) -> None:
    client = FakeGitHubClient()
    provider = GitHubIssuesProvider(lambda definition, request: client)

    result = provider.resolve(_definition(), _request(tmp_path, mode="reference"))

    assert result.status == "success"
    candidate = result.candidates[0]
    assert candidate.source_ref == "owner/repo#1387"
    assert candidate.source_type == "issue"
    assert candidate.exact_reference is True
    assert candidate.authority_hints == ("requirement",)
    assert [(item.type, item.target) for item in candidate.relationships] == [
        ("depends_on", "owner/repo#1385"),
        ("depends_on", "owner/repo#1386"),
        ("related_to", "owner/repo#9999"),
    ]


def test_github_provider_discovers_issue_without_reference(tmp_path: Path) -> None:
    client = FakeGitHubClient()
    provider = GitHubIssuesProvider(lambda definition, request: client)

    result = provider.resolve(_definition(), _request(tmp_path, mode="discovery"))

    assert result.status == "success"
    assert result.candidates[0].source_ref == "owner/repo#1387"
    assert result.candidates[0].exact_reference is False
    assert result.metadata["search_results"] == 1


def test_relationship_extraction_keeps_generic_references_low_confidence() -> None:
    relationships = extract_issue_relationships(
        "Depends on #1.\nFor background inspect #2.", repository="owner/repo"
    )

    assert relationships[0].confidence == 0.98
    assert relationships[1].confidence == 0.50


def test_github_provider_redacts_secrets_before_candidate_persistence(tmp_path: Path) -> None:
    client = FakeGitHubClient()
    client.issues[1387] = _issue(
        1387,
        "Secret example",
        "token=github_pat_this-must-not-be-persisted",
    )
    provider = GitHubIssuesProvider(lambda definition, request: client)

    candidate = provider.resolve(_definition(), _request(tmp_path, mode="reference")).candidates[0]

    assert "this-must-not-be-persisted" not in candidate.content
    assert "[REDACTED]" in candidate.content


def test_builtin_github_provider_is_available_but_disabled_by_default(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    definition = config.context_providers["github-issues"]
    assert definition.enabled is False
    assert definition.supports("reference") is True
    assert definition.supports("discovery") is True
