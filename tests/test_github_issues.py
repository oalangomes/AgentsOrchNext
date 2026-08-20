from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Literal, Self

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextQuery,
    ContextReference,
    ContextResolutionRequest,
    _detect_conflicts,
    detect_references,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.context.providers.github_issues import (
    GitHubIssueClientError,
    GitHubIssuesProvider,
    GitHubRESTIssueClient,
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


class FakeHTTPResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        del args

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def _http_error(
    status: int,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"failure",
) -> urllib.error.HTTPError:
    response_headers = Message()
    for name, value in (headers or {}).items():
        response_headers[name] = value
    return urllib.error.HTTPError(
        "https://api.github.com/test",
        status,
        "failure",
        response_headers,
        io.BytesIO(body),
    )


def _issue(
    number: int,
    title: str,
    body: str,
    *,
    labels: list[str] | None = None,
) -> dict[str, object]:
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": "open",
        "updated_at": "2026-08-11T00:00:00Z",
        "html_url": f"https://github.com/owner/repo/issues/{number}",
        "labels": [{"name": item} for item in (labels if labels is not None else ["requirement"])],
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
        source_ref="github://owner/repo/issues/1387",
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
        "github://owner/repo/issues/12",
        "github://owner/other/issues/13",
        "github://acme/api/issues/14",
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
    assert candidate.source_ref == "github://owner/repo/issues/1387"
    assert candidate.source_type == "issue"
    assert candidate.exact_reference is True
    assert candidate.authority_hints == ("requirement",)
    assert [(item.type, item.target) for item in candidate.relationships] == [
        ("depends_on", "github://owner/repo/issues/1385"),
        ("depends_on", "github://owner/repo/issues/1386"),
        ("references", "github://owner/repo/issues/9999"),
    ]


def test_github_provider_discovers_issue_without_reference(tmp_path: Path) -> None:
    client = FakeGitHubClient()
    provider = GitHubIssuesProvider(lambda definition, request: client)

    result = provider.resolve(_definition(), _request(tmp_path, mode="discovery"))

    assert result.status == "success"
    assert result.candidates[0].source_ref == "github://owner/repo/issues/1387"
    assert result.candidates[0].exact_reference is False
    assert result.metadata["search_results"] == 1


def test_relationship_extraction_keeps_generic_references_low_confidence() -> None:
    relationships = extract_issue_relationships(
        "Depends on #1.\nFor background inspect #2.", repository="owner/repo"
    )

    assert relationships[0].confidence == 0.98
    assert relationships[1].confidence == 0.50


def test_relationship_extraction_uses_markdown_dependency_section() -> None:
    relationships = extract_issue_relationships(
        "## Dependências\n\n- #1385 — contrato canônico.\n- #1386 — autorização.",
        repository="owner/repo",
    )

    assert [(item.type, item.target, item.confidence) for item in relationships] == [
        ("depends_on", "github://owner/repo/issues/1385", 0.98),
        ("depends_on", "github://owner/repo/issues/1386", 0.98),
    ]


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


def test_github_issue_chunking_preserves_rule_at_end_and_slice_identity(tmp_path: Path) -> None:
    client = FakeGitHubClient()
    client.issues[1387] = _issue(
        1387,
        "Long issue",
        (
            "Background paragraph with enough text to require deterministic splitting. " * 4
            + "\n\n## Contract\n\nThe final normative rule is medications:read."
        ),
        labels=[],
    )
    definition = ContextProviderDefinition(
        id="github-issues",
        adapter="github-issues",
        capabilities=("reference",),
        settings={
            "repository": "owner/repo",
            "max_chunk_chars": 100,
            "max_chunks_per_issue": 10,
        },
    )

    result = GitHubIssuesProvider(lambda definition, request: client).resolve(
        definition,
        _request(tmp_path, mode="reference"),
    )

    assert len(result.candidates) > 1
    assert {item.source_ref for item in result.candidates} == {
        "github://owner/repo/issues/1387"
    }
    assert len({item.identity for item in result.candidates}) == len(result.candidates)
    assert len({item.checksum for item in result.candidates}) == len(result.candidates)
    assert _detect_conflicts(result.candidates) == ()
    final = next(item for item in result.candidates if "medications:read" in item.content)
    assert final.knowledge_type == "business_rules"
    assert final.authority_hints == ("requirement",)
    assert int(str(final.metadata["chunk_ordinal"])) > 0


@pytest.mark.parametrize(
    ("labels", "expected_type", "expected_hints"),
    [
        ([], "documentation", ()),
        (["requirement"], "business_rules", ("requirement",)),
        (["adr"], "decisions", ("decision",)),
        (["bug"], "documentation", ()),
        (["canonical-contract"], "business_rules", ("canonical_contract",)),
    ],
)
def test_issue_classification_uses_verifiable_signals(
    tmp_path: Path,
    labels: list[str],
    expected_type: str,
    expected_hints: tuple[str, ...],
) -> None:
    client = FakeGitHubClient()
    client.issues[1387] = _issue(1387, "Ordinary issue", "General notes", labels=labels)

    candidate = GitHubIssuesProvider(lambda definition, request: client).resolve(
        _definition(),
        _request(tmp_path, mode="reference"),
    ).candidates[0]

    assert candidate.source_type == "issue"
    assert candidate.knowledge_type == expected_type
    assert candidate.authority_hints == expected_hints


@pytest.mark.parametrize(
    ("status", "headers", "expected"),
    [
        (401, {}, "unauthorized"),
        (403, {}, "forbidden"),
        (403, {"X-RateLimit-Remaining": "0"}, "rate_limited"),
        (404, {}, "not_found"),
        (429, {}, "rate_limited"),
    ],
)
def test_github_http_errors_are_typed_without_persisting_headers(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    headers: dict[str, str],
    expected: str,
) -> None:
    def fail(request: object, *, timeout: float) -> object:
        del request, timeout
        response_headers = Message()
        for name, value in headers.items():
            response_headers[name] = value
        raise urllib.error.HTTPError(
            "https://api.github.com/test",
            status,
            "failure",
            response_headers,
            io.BytesIO(b"sensitive response"),
        )

    monkeypatch.setattr("urllib.request.urlopen", fail)
    client = GitHubRESTIssueClient(
        token=f"secret-token-{status}-{expected}",
        api_url=f"https://api.github.com/test/{status}/{expected}",
        max_rate_limit_retries=0,
        max_rate_limit_wait_seconds=0,
        rate_limit_jitter_seconds=0,
    )

    with pytest.raises(GitHubIssueClientError) as raised:
        client.get_issue("owner/repo", 12)

    assert raised.value.category == expected
    assert "secret-token" not in str(raised.value)
    assert "X-RateLimit" not in str(raised.value)


def test_github_rate_limit_retry_honors_retry_after_without_real_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    sleeps: list[float] = []

    def request(request: object, *, timeout: float) -> object:
        nonlocal calls
        del request, timeout
        calls += 1
        if calls == 1:
            raise _http_error(
                429,
                headers={"Retry-After": "2", "X-RateLimit-Resource": "core"},
            )
        return FakeHTTPResponse(_issue(12, "Recovered", "Body"))

    monkeypatch.setattr("urllib.request.urlopen", request)
    client = GitHubRESTIssueClient(
        token="retry-after-token",
        api_url="https://api.github.com/retry-after-test",
        max_rate_limit_retries=1,
        max_rate_limit_wait_seconds=10,
        rate_limit_jitter_seconds=0,
        sleeper=sleeps.append,
        clock=lambda: 100.0,
    )

    issue = client.get_issue("owner/repo", 12)

    assert issue["number"] == 12
    assert calls == 2
    assert sleeps == [2.0]
    assert client.rate_limit_metadata() == {
        "rate_limit": {"retries": 1, "waited_seconds": 2.0}
    }


def test_github_rate_limit_reset_beyond_wait_budget_fails_without_sleeping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    def fail(request: object, *, timeout: float) -> object:
        del request, timeout
        raise _http_error(
            403,
            headers={
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": "200",
                "X-RateLimit-Resource": "search",
            },
        )

    monkeypatch.setattr("urllib.request.urlopen", fail)
    client = GitHubRESTIssueClient(
        token="reset-budget-token",
        api_url="https://api.github.com/reset-budget-test",
        max_rate_limit_retries=2,
        max_rate_limit_wait_seconds=30,
        rate_limit_jitter_seconds=0,
        sleeper=sleeps.append,
        clock=lambda: 100.0,
    )

    with pytest.raises(GitHubIssueClientError) as raised:
        client.get_issue("owner/repo", 12)

    assert raised.value.category == "rate_limited"
    assert raised.value.metadata == {
        "rate_limit": {
            "remaining": 0,
            "reset_at": 200,
            "resource": "search",
            "source": "rate_limit_reset",
            "retries": 0,
            "waited_seconds": 0.0,
            "retry_after_seconds": 100.0,
            "retry_at": 200,
        }
    }
    assert sleeps == []


def test_github_secondary_rate_limit_body_uses_minimum_backoff_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(request: object, *, timeout: float) -> object:
        del request, timeout
        raise _http_error(403, body=b'You have exceeded a secondary rate limit.')

    monkeypatch.setattr("urllib.request.urlopen", fail)
    client = GitHubRESTIssueClient(
        token="secondary-limit-token",
        api_url="https://api.github.com/secondary-limit-test",
        max_rate_limit_retries=0,
        max_rate_limit_wait_seconds=0,
        rate_limit_jitter_seconds=0,
        clock=lambda: 500.0,
    )

    with pytest.raises(GitHubIssueClientError) as raised:
        client.get_issue("owner/repo", 12)

    rate_limit = raised.value.metadata["rate_limit"]
    assert isinstance(rate_limit, dict)
    assert rate_limit["source"] == "secondary_backoff"
    assert rate_limit["retry_after_seconds"] == 60.0
    assert rate_limit["retry_at"] == 560


def test_github_provider_audits_successful_rate_limit_retry(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0

    def request(request: object, *, timeout: float) -> object:
        nonlocal calls
        del request, timeout
        calls += 1
        if calls == 1:
            raise _http_error(429, headers={"Retry-After": "1"})
        return FakeHTTPResponse(_issue(1387, "Recovered", "Body"))

    monkeypatch.setattr("urllib.request.urlopen", request)
    client = GitHubRESTIssueClient(
        token="provider-audit-token",
        api_url="https://api.github.com/provider-audit-test",
        max_rate_limit_retries=1,
        max_rate_limit_wait_seconds=5,
        rate_limit_jitter_seconds=0,
        sleeper=lambda delay: None,
        clock=lambda: 100.0,
    )

    result = GitHubIssuesProvider(lambda definition, request: client).resolve(
        _definition(),
        _request(tmp_path, mode="reference"),
    )

    assert result.status == "success"
    assert result.metadata["rate_limit"] == {"retries": 1, "waited_seconds": 1.0}


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (TimeoutError(), "timeout"),
        (urllib.error.URLError(OSError("offline")), "unavailable"),
    ],
)
def test_github_transport_errors_are_typed(
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException,
    expected: str,
) -> None:
    def fail(request: object, *, timeout: float) -> object:
        del request, timeout
        raise error

    monkeypatch.setattr("urllib.request.urlopen", fail)

    with pytest.raises(GitHubIssueClientError) as raised:
        GitHubRESTIssueClient(token=None).get_issue("owner/repo", 12)

    assert raised.value.category == expected


def test_pull_request_payload_is_rejected_as_invalid_reference(tmp_path: Path) -> None:
    client = FakeGitHubClient()
    client.issues[1387] = {
        **_issue(1387, "Not an issue", "Body"),
        "pull_request": {"url": "https://api.github.com/pulls/1387"},
    }

    result = GitHubIssuesProvider(lambda definition, request: client).resolve(
        _definition(),
        _request(tmp_path, mode="reference"),
    )

    assert result.status == "invalid_reference"
    assert result.candidates == ()
    assert result.metadata["reference_failures"] == [
        {
            "source_ref": "github://owner/repo/issues/1387",
            "category": "invalid_reference",
        }
    ]


def test_builtin_github_provider_is_available_but_disabled_by_default(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    definition = config.context_providers["github-issues"]
    assert definition.enabled is False
    assert definition.requires_network is True
    assert definition.supports("reference") is True
    assert definition.supports("discovery") is True
    assert definition.settings["max_rate_limit_retries"] == 2
    assert definition.settings["max_rate_limit_wait_seconds"] == 120
    assert definition.settings["secondary_rate_limit_wait_seconds"] == 60
    assert definition.settings["rate_limit_jitter_seconds"] == 1
