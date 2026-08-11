"""Read-only GitHub Issues context provider for direct references and discovery."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Protocol

from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextProviderError,
    ContextProviderResult,
    ContextReference,
    ContextResolutionRequest,
    EvidenceCandidate,
    EvidenceRelationship,
    detect_references,
)
from agentsorch.contracts import content_checksum


class GitHubIssueClientError(RuntimeError):
    def __init__(self, message: str, *, category: str = "unavailable") -> None:
        super().__init__(message)
        self.category = category


class GitHubIssueClient(Protocol):
    def get_issue(self, repository: str, number: int) -> dict[str, object]: ...

    def search_issues(
        self, repository: str, query: str, *, limit: int
    ) -> tuple[dict[str, object], ...]: ...


class GitHubRESTIssueClient:
    """Small stdlib-only client; credentials are resolved outside configuration files."""

    def __init__(
        self,
        *,
        token: str | None,
        api_url: str = "https://api.github.com",
        timeout_seconds: float = 8.0,
    ) -> None:
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def get_issue(self, repository: str, number: int) -> dict[str, object]:
        payload = self._request_json(f"/repos/{repository}/issues/{number}")
        if not isinstance(payload, dict):
            raise GitHubIssueClientError("GitHub returned an invalid issue payload")
        return {str(key): value for key, value in payload.items()}

    def search_issues(
        self, repository: str, query: str, *, limit: int
    ) -> tuple[dict[str, object], ...]:
        search = f"repo:{repository} is:issue {query}".strip()
        params = urllib.parse.urlencode({"q": search, "per_page": limit})
        payload = self._request_json(f"/search/issues?{params}")
        if not isinstance(payload, dict):
            raise GitHubIssueClientError("GitHub returned an invalid issue search payload")
        items = payload.get("items", [])
        if not isinstance(items, list):
            raise GitHubIssueClientError("GitHub returned invalid issue search items")
        return tuple(
            {str(key): value for key, value in item.items()}
            for item in items[:limit]
            if isinstance(item, dict) and "pull_request" not in item
        )

    def _request_json(self, path: str) -> object:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "agentsorch-context-provider",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(f"{self.api_url}{path}", headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            category = (
                "not_found"
                if exc.code == 404
                else "rate_limited"
                if exc.code in {403, 429}
                else "unavailable"
            )
            raise GitHubIssueClientError(
                f"GitHub Issues request failed with HTTP {exc.code}",
                category=category,
            ) from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            category = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            raise GitHubIssueClientError(
                f"GitHub Issues request failed: {type(exc).__name__}",
                category=category,
            ) from exc
        except json.JSONDecodeError as exc:
            raise GitHubIssueClientError("GitHub returned invalid JSON") from exc


GitHubClientFactory = Callable[
    [ContextProviderDefinition, ContextResolutionRequest], GitHubIssueClient
]


class GitHubIssuesProvider:
    adapter_id = "github-issues"

    def __init__(self, client_factory: GitHubClientFactory | None = None) -> None:
        self.client_factory = client_factory or _default_client_factory

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        started = time.monotonic()
        repository = _resolve_repository(definition, request)
        if not repository:
            raise ContextProviderError(
                "GitHub Issues provider could not resolve owner/repository",
                category="unavailable",
            )
        client = self.client_factory(definition, request)
        max_content_chars = _positive_int(
            definition.settings.get("max_content_chars", 40_000), "max_content_chars"
        )
        max_content_chars = min(max_content_chars, 1_000_000)
        try:
            if request.mode == "reference":
                candidates, missing = self._resolve_references(
                    client=client,
                    definition=definition,
                    repository=repository,
                    references=request.references,
                    max_content_chars=max_content_chars,
                    depth=request.resolution_depth,
                )
                status = "success" if candidates else "not_found"
                metadata: dict[str, object] = {
                    "adapter": self.adapter_id,
                    "repository": repository,
                    "references_requested": [item.source_ref for item in request.references],
                    "references_missing": missing,
                    "read_only": True,
                }
            else:
                limit = min(
                    request.max_candidates,
                    _positive_int(definition.settings.get("search_results", 10), "search_results"),
                    100,
                )
                search_query = _search_query(request)
                issues = client.search_issues(repository, search_query, limit=limit)
                candidates = tuple(
                    _issue_candidate(
                        definition=definition,
                        repository=repository,
                        issue=item,
                        score=max(0.45, 0.90 - index * 0.04),
                        exact_reference=False,
                        max_content_chars=max_content_chars,
                        depth=request.resolution_depth,
                        query_terms=request.query_terms,
                    )
                    for index, item in enumerate(issues)
                )
                status = "success"
                metadata = {
                    "adapter": self.adapter_id,
                    "repository": repository,
                    "search_query": search_query,
                    "search_results": len(candidates),
                    "read_only": True,
                }
        except GitHubIssueClientError as exc:
            raise ContextProviderError(str(exc), category=exc.category) from exc
        return ContextProviderResult(
            provider=definition.id,
            status=status,
            candidates=candidates,
            metadata=metadata,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _resolve_references(
        self,
        *,
        client: GitHubIssueClient,
        definition: ContextProviderDefinition,
        repository: str,
        references: tuple[ContextReference, ...],
        max_content_chars: int,
        depth: int,
    ) -> tuple[tuple[EvidenceCandidate, ...], list[str]]:
        candidates: list[EvidenceCandidate] = []
        missing: list[str] = []
        for reference in references:
            target_repository = reference.repository or repository
            if reference.identifier is None:
                missing.append(reference.source_ref)
                continue
            try:
                issue = client.get_issue(target_repository, int(reference.identifier))
            except GitHubIssueClientError as exc:
                if exc.category == "not_found":
                    missing.append(reference.source_ref)
                    continue
                raise
            candidates.append(
                _issue_candidate(
                    definition=definition,
                    repository=target_repository,
                    issue=issue,
                    score=1.0,
                    exact_reference=True,
                    max_content_chars=max_content_chars,
                    depth=depth,
                    query_terms=(reference.raw,),
                )
            )
        return tuple(candidates), missing


def _issue_candidate(
    *,
    definition: ContextProviderDefinition,
    repository: str,
    issue: dict[str, object],
    score: float,
    exact_reference: bool,
    max_content_chars: int,
    depth: int,
    query_terms: tuple[str, ...],
) -> EvidenceCandidate:
    number = int(str(issue.get("number", 0)))
    if number < 1:
        raise GitHubIssueClientError("GitHub issue payload is missing a positive number")
    title = str(issue.get("title") or f"Issue #{number}")
    body = str(issue.get("body") or "")
    content = _redact(f"# {title}\n\n{body}".strip())[:max_content_chars]
    source_ref = f"{repository}#{number}"
    labels = _labels(issue.get("labels", []))
    authority_hints = ["requirement"]
    if any(label in {"adr", "decision", "architecture"} for label in labels):
        authority_hints.append("decision")
    relationships = extract_issue_relationships(body, repository=repository)
    updated_at = str(issue.get("updated_at") or issue.get("created_at") or "") or None
    checksum = content_checksum(
        {"source_ref": source_ref, "revision": updated_at, "content": content}
    )
    return EvidenceCandidate(
        id=f"candidate_{content_checksum({'source_ref': source_ref})[-20:]}",
        provider=definition.id,
        source=source_ref,
        source_ref=source_ref,
        source_type="issue",
        knowledge_type="business_rules",
        content=content,
        score=score,
        query_terms=query_terms,
        selection_reasons=("explicit_reference",) if exact_reference else ("github_search",),
        revision=updated_at,
        checksum=checksum,
        trust_level="reviewed",
        authority_hints=tuple(authority_hints),
        relationships=relationships,
        exact_reference=exact_reference,
        relationship_depth=depth,
        metadata={
            "url": str(issue.get("html_url") or ""),
            "state": str(issue.get("state") or "unknown"),
            "labels": labels,
            "repository": repository,
            "issue_number": number,
            "relationship_count": len(relationships),
        },
    )


def extract_issue_relationships(body: str, *, repository: str) -> tuple[EvidenceRelationship, ...]:
    relationships: list[EvidenceRelationship] = []
    for line in body.splitlines():
        references = detect_references(line, repository=repository)
        if not references:
            continue
        lowered = line.casefold()
        relation_type, confidence = _relationship_type(lowered)
        for reference in references:
            if reference.provider != "github-issues":
                continue
            relationships.append(
                EvidenceRelationship(
                    type=relation_type,
                    target=reference.source_ref,
                    confidence=confidence,
                    provider="github-issues",
                )
            )
    deduplicated: dict[tuple[str, str], EvidenceRelationship] = {}
    for item in relationships:
        key = (item.type, item.target)
        existing = deduplicated.get(key)
        if existing is None or item.confidence > existing.confidence:
            deduplicated[key] = item
    return tuple(deduplicated.values())


def _relationship_type(line: str) -> tuple[str, float]:
    if re.search(r"\b(depends?[-_ ]on|dependency|depende(?:ncia)?|depende de)\b", line):
        return "depends_on", 0.98
    if re.search(r"\b(implements?|implemented by|implementa|implementado por)\b", line):
        return "implements", 0.92
    if re.search(r"\b(related(?: to)?|relacionad[oa]|see also)\b", line):
        return "related_to", 0.86
    return "related_to", 0.50


def _search_query(request: ContextResolutionRequest) -> str:
    terms: list[str] = []
    for term in [*request.query.exact_terms, *request.query.semantic_terms]:
        rendered = f'"{term}"' if " " in term else term
        terms.append(rendered)
        if len(terms) >= 8:
            break
    query = " ".join(terms).strip()
    return query or request.demand.goal[:200]


def _resolve_repository(
    definition: ContextProviderDefinition, request: ContextResolutionRequest
) -> str | None:
    configured = str(definition.settings.get("repository", "current")).strip()
    if configured and configured != "current" and "/" in configured:
        return configured.removesuffix(".git")
    for reference in request.references:
        if reference.repository:
            return reference.repository
    if request.demand.repository != "current" and "/" in request.demand.repository:
        return request.demand.repository.removesuffix(".git")
    try:
        completed = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=request.workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    match = _REMOTE_RE.search(completed.stdout.strip())
    return match.group("repository").removesuffix(".git") if match else None


def _default_client_factory(
    definition: ContextProviderDefinition, request: ContextResolutionRequest
) -> GitHubIssueClient:
    del request
    token = _resolve_token(definition.settings)
    api_url = str(definition.settings.get("api_url", "https://api.github.com"))
    timeout = float(str(definition.settings.get("timeout_seconds", 8.0)))
    if timeout <= 0:
        raise ContextProviderError("GitHub Issues timeout must be positive")
    return GitHubRESTIssueClient(
        token=token,
        api_url=api_url,
        timeout_seconds=min(timeout, 60.0),
    )


def _resolve_token(settings: dict[str, object]) -> str | None:
    configured_env = str(settings.get("token_env", "")).strip()
    env_names = [configured_env] if configured_env else []
    env_names.extend(["AGENTSORCH_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"])
    for name in env_names:
        token = os.getenv(name, "").strip()
        if token:
            return token
    try:
        completed = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env={key: value for key, value in os.environ.items() if key not in set(env_names)},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _labels(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    labels: list[str] = []
    for item in value:
        if isinstance(item, dict):
            label = str(item.get("name", "")).strip()
        else:
            label = str(item).strip()
        if label:
            labels.append(label.casefold())
    return labels


def _positive_int(value: object, name: str) -> int:
    parsed = int(str(value))
    if parsed < 1:
        raise ContextProviderError(f"GitHub Issues {name} must be positive")
    return parsed


_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"(\b(?:ghp|github_pat)_)[A-Za-z0-9_]+\b"),
)


def _redact(value: str) -> str:
    result = value
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1[REDACTED]", result)
    return result


_REMOTE_RE = re.compile(
    r"(?:github\.com[:/])(?P<repository>[^/\s]+/[^/\s]+?)(?:\.git)?$",
    re.IGNORECASE,
)
