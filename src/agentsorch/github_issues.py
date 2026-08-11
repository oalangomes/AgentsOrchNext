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
from email.message import Message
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
        if "pull_request" in payload:
            raise GitHubIssueClientError(
                "GitHub reference points to a pull request, not an issue",
                category="invalid_reference",
            )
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
            response_headers: Message = exc.headers or Message()
            rate_limited = exc.code == 429 or (
                exc.code == 403
                and (
                    str(response_headers.get("X-RateLimit-Remaining", "")) == "0"
                    or bool(response_headers.get("Retry-After"))
                )
            )
            category = {
                401: "unauthorized",
                404: "not_found",
                422: "invalid_reference",
            }.get(exc.code, "rate_limited" if rate_limited else "forbidden" if exc.code == 403 else "unavailable")
            raise GitHubIssueClientError(
                f"GitHub Issues request failed with HTTP {exc.code}",
                category=category,
            ) from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            category = "timeout" if isinstance(reason, TimeoutError) else "unavailable"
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
        max_chunk_chars = _positive_int(
            definition.settings.get(
                "max_chunk_chars",
                definition.settings.get("max_content_chars", 40_000),
            ),
            "max_chunk_chars",
        )
        max_chunk_chars = min(max_chunk_chars, 1_000_000)
        max_chunks_per_issue = min(
            _positive_int(
                definition.settings.get("max_chunks_per_issue", 20),
                "max_chunks_per_issue",
            ),
            100,
        )
        try:
            if request.mode == "reference":
                candidates, failures = self._resolve_references(
                    client=client,
                    definition=definition,
                    repository=repository,
                    references=request.references,
                    max_chunk_chars=max_chunk_chars,
                    max_chunks_per_issue=max_chunks_per_issue,
                    max_candidates=request.max_candidates,
                    depth=request.resolution_depth,
                )
                status = (
                    "partial"
                    if candidates and failures
                    else "success"
                    if candidates
                    else str(failures[0]["category"])
                    if failures
                    else "not_found"
                )
                metadata: dict[str, object] = {
                    "adapter": self.adapter_id,
                    "repository": repository,
                    "references_requested": [item.source_ref for item in request.references],
                    "reference_failures": failures,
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
                discovered: list[EvidenceCandidate] = []
                for index, item in enumerate(issues):
                    discovered.extend(
                        _issue_candidates(
                            definition=definition,
                            repository=repository,
                            issue=item,
                            score=max(0.0, 0.90 - index * 0.04),
                            exact_reference=False,
                            max_chunk_chars=max_chunk_chars,
                            max_chunks_per_issue=max_chunks_per_issue,
                            depth=request.resolution_depth,
                            query_terms=request.query_terms,
                        )
                    )
                    if len(discovered) >= request.max_candidates:
                        break
                candidates = tuple(discovered[: request.max_candidates])
                status = "success"
                metadata = {
                    "adapter": self.adapter_id,
                    "repository": repository,
                    "search_query": search_query,
                    "search_results": len(candidates),
                    "relevance_semantics": (
                        "deterministic initial relevance estimate derived from GitHub search order; "
                        "it is not an authority signal"
                    ),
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
        max_chunk_chars: int,
        max_chunks_per_issue: int,
        max_candidates: int,
        depth: int,
    ) -> tuple[tuple[EvidenceCandidate, ...], list[dict[str, object]]]:
        candidates: list[EvidenceCandidate] = []
        failures: list[dict[str, object]] = []
        for reference in references:
            target_repository = reference.repository or repository
            if reference.identifier is None:
                failures.append(
                    {"source_ref": reference.source_ref, "category": "invalid_reference"}
                )
                continue
            try:
                issue = client.get_issue(target_repository, int(reference.identifier))
                candidates.extend(
                    _issue_candidates(
                        definition=definition,
                        repository=target_repository,
                        issue=issue,
                        score=1.0,
                        exact_reference=True,
                        max_chunk_chars=max_chunk_chars,
                        max_chunks_per_issue=max_chunks_per_issue,
                        depth=depth,
                        query_terms=(reference.raw,),
                    )
                )
            except GitHubIssueClientError as exc:
                failures.append(
                    {"source_ref": reference.source_ref, "category": exc.category}
                )
            if len(candidates) >= max_candidates:
                break
        return tuple(candidates[:max_candidates]), failures


def _issue_candidates(
    *,
    definition: ContextProviderDefinition,
    repository: str,
    issue: dict[str, object],
    score: float,
    exact_reference: bool,
    max_chunk_chars: int,
    max_chunks_per_issue: int,
    depth: int,
    query_terms: tuple[str, ...],
) -> tuple[EvidenceCandidate, ...]:
    number = int(str(issue.get("number", 0)))
    if number < 1:
        raise GitHubIssueClientError("GitHub issue payload is missing a positive number")
    if "pull_request" in issue:
        raise GitHubIssueClientError(
            "GitHub reference points to a pull request, not an issue",
            category="invalid_reference",
        )
    title = str(issue.get("title") or f"Issue #{number}")
    body = str(issue.get("body") or "")
    source_ref = f"github://{repository}/issues/{number}"
    labels = _labels(issue.get("labels", []))
    updated_at = str(issue.get("updated_at") or issue.get("created_at") or "") or None
    normalized_issue_checksum = content_checksum(
        {
            "repository": repository,
            "number": number,
            "title": title,
            "body": _redact(body),
            "state": str(issue.get("state") or "unknown"),
            "labels": labels,
            "updated_at": updated_at,
        }
    )
    chunks, issue_truncated = _chunk_markdown_issue(
        title,
        _redact(body),
        max_chunk_chars=max_chunk_chars,
        max_chunks=max_chunks_per_issue,
    )
    candidates: list[EvidenceCandidate] = []
    for ordinal, (section, content) in enumerate(chunks):
        knowledge_type, authority_hints = _classify_issue_chunk(
            definition,
            title=title,
            section=section,
            labels=labels,
        )
        relationships = extract_issue_relationships(content, repository=repository)
        slice_ref = f"{source_ref}#chunk={ordinal}"
        checksum = content_checksum(
            {
                "source_ref": source_ref,
                "revision": updated_at,
                "ordinal": ordinal,
                "content": content,
            }
        )
        candidates.append(
            EvidenceCandidate(
                id=f"candidate_{content_checksum({'slice_ref': slice_ref})[-20:]}",
                provider=definition.id,
                source=source_ref,
                source_ref=source_ref,
                source_type="issue",
                knowledge_type=knowledge_type,
                content=content,
                score=score,
                query_terms=query_terms,
                selection_reasons=(
                    ("explicit_reference",) if exact_reference else ("github_search",)
                ),
                revision=updated_at,
                checksum=checksum,
                trust_level="reviewed",
                authority_hints=authority_hints,
                relationships=relationships,
                exact_reference=exact_reference,
                relationship_depth=depth,
                metadata={
                    "url": str(issue.get("html_url") or ""),
                    "state": str(issue.get("state") or "unknown"),
                    "labels": labels,
                    "repository": repository,
                    "issue_number": number,
                    "title": title,
                    "created_at": str(issue.get("created_at") or ""),
                    "updated_at": str(issue.get("updated_at") or ""),
                    "section": section,
                    "chunk_ordinal": ordinal,
                    "chunk_count": len(chunks),
                    "slice_ref": slice_ref,
                    "issue_checksum": normalized_issue_checksum,
                    "truncated": issue_truncated,
                    "relationship_count": len(relationships),
                },
            )
        )
    return tuple(candidates)


def extract_issue_relationships(body: str, *, repository: str) -> tuple[EvidenceRelationship, ...]:
    relationships: list[EvidenceRelationship] = []
    section = ""
    for line in body.splitlines():
        heading = _MARKDOWN_SECTION_RE.match(line)
        if heading:
            section = heading.group("title").strip()
            continue
        references = detect_references(line, repository=repository)
        if not references:
            continue
        lowered = f"{section} {line}".casefold()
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
    if re.search(
        r"\b(depends?[-_ ]on|dependenc(?:y|ies)|depend[eê]ncias?|depende de)\b",
        line,
    ):
        return "depends_on", 0.98
    if re.search(r"\b(blocked by|bloquead[oa] por)\b", line):
        return "blocked_by", 0.98
    if re.search(r"\b(implements?|implemented by|implementa|implementado por)\b", line):
        return "implements", 0.92
    if re.search(r"\b(related(?: to)?|relacionad[oa]|see also)\b", line):
        return "related_to", 0.86
    return "references", 0.50


def _chunk_markdown_issue(
    title: str,
    body: str,
    *,
    max_chunk_chars: int,
    max_chunks: int,
) -> tuple[list[tuple[str, str]], bool]:
    """Split H2/H3 sections deterministically, then use paragraph boundaries."""

    sections: list[tuple[str, str]] = []
    current_heading = "Overview"
    current_lines = [f"# {title}"]
    for line in body.splitlines():
        heading = _MARKDOWN_SECTION_RE.match(line)
        if heading:
            rendered = "\n".join(current_lines).strip()
            if rendered and rendered != f"# {title}":
                sections.append((current_heading, rendered))
                current_lines = []
            current_heading = heading.group("title").strip()
        current_lines.append(line)
    rendered = "\n".join(current_lines).strip()
    if rendered:
        sections.append((current_heading, rendered))
    if not sections:
        sections = [(title, f"# {title}")]

    chunks: list[tuple[str, str]] = []
    for section, content in sections:
        chunks.extend(
            (section, chunk)
            for chunk in _split_markdown_section(
                content,
                section=section,
                max_chunk_chars=max_chunk_chars,
            )
        )
    truncated = len(chunks) > max_chunks
    return chunks[:max_chunks], truncated


def _split_markdown_section(
    content: str,
    *,
    section: str,
    max_chunk_chars: int,
) -> list[str]:
    remaining = content.strip()
    chunks: list[str] = []
    continuation = 0
    while remaining:
        prefix = "" if continuation == 0 else f"## {section} (continued {continuation})\n\n"
        budget = max(1, max_chunk_chars - len(prefix))
        if len(remaining) <= budget:
            chunks.append((prefix + remaining).strip())
            break
        cut = remaining.rfind("\n\n", 0, budget + 1)
        if cut < max(1, budget // 3):
            cut = remaining.rfind("\n", 0, budget + 1)
        if cut < max(1, budget // 3):
            cut = budget
        chunks.append((prefix + remaining[:cut].rstrip()).strip())
        remaining = remaining[cut:].lstrip()
        continuation += 1
    return chunks


def _classify_issue_chunk(
    definition: ContextProviderDefinition,
    *,
    title: str,
    section: str,
    labels: list[str],
) -> tuple[str, tuple[str, ...]]:
    classification = definition.settings.get("classification", {})
    settings = classification if isinstance(classification, dict) else {}
    canonical_labels = _label_set(
        settings,
        "canonical_labels",
        {"canonical", "canonical-contract", "contract", "api-contract"},
    )
    decision_labels = _label_set(
        settings,
        "decision_labels",
        {"adr", "architecture-decision", "decision"},
    )
    requirement_labels = _label_set(
        settings,
        "requirement_labels",
        {"acceptance-criteria", "business-rule", "business-rules", "requirement", "requirements"},
    )
    normalized_labels = set(labels)
    if normalized_labels & canonical_labels:
        return "business_rules", ("canonical_contract",)
    if normalized_labels & decision_labels:
        return "decisions", ("decision",)
    if normalized_labels & requirement_labels:
        return "business_rules", ("requirement",)

    title_prefixes = settings.get("title_prefixes", {})
    prefixes = title_prefixes if isinstance(title_prefixes, dict) else {}
    normalized_title = title.casefold().strip()
    if _matches_prefix(normalized_title, prefixes.get("canonical", [])):
        return "business_rules", ("canonical_contract",)
    if _matches_prefix(normalized_title, prefixes.get("decision", [])):
        return "decisions", ("decision",)
    if _matches_prefix(normalized_title, prefixes.get("requirement", [])):
        return "business_rules", ("requirement",)

    heading = section.casefold()
    if _DECISION_HEADING_RE.search(heading):
        return "decisions", ("decision",)
    if _NORMATIVE_HEADING_RE.search(heading):
        return "business_rules", ("requirement",)
    return "documentation", ()


def _label_set(
    settings: dict[str, object], key: str, default: set[str]
) -> set[str]:
    value = settings.get(key)
    if value is None:
        return default
    if not isinstance(value, list):
        raise ContextProviderError(f"GitHub Issues classification.{key} must be a list")
    return {str(item).strip().casefold() for item in value if str(item).strip()}


def _matches_prefix(title: str, value: object) -> bool:
    if not isinstance(value, list):
        return False
    return any(title.startswith(str(item).strip().casefold()) for item in value if str(item).strip())


def _search_query(request: ContextResolutionRequest) -> str:
    if request.query.exact_terms:
        return max(request.query.exact_terms, key=_exact_term_priority)
    phrases = [item for item in request.query.semantic_terms if " " in item]
    if phrases:
        return f'"{phrases[0]}"'
    if request.query.semantic_terms:
        return request.query.semantic_terms[0]
    return request.demand.goal[:200]


def _exact_term_priority(term: str) -> tuple[int, int, str]:
    structural = (
        3
        if "_" in term or bool(re.search(r"[a-z][A-Z]", term))
        else 2
        if "/" in term or "." in term
        else 1
        if "-" in term
        else 0
    )
    return structural, len(term), term


def _resolve_repository(
    definition: ContextProviderDefinition, request: ContextResolutionRequest
) -> str | None:
    for reference in request.references:
        if reference.repository:
            return reference.repository
    configured = str(definition.settings.get("repository", "current")).strip()
    if configured and configured != "current" and "/" in configured:
        return configured.removesuffix(".git")
    for env_name in ("AGENTSORCH_GITHUB_REPO", "GITHUB_REPOSITORY"):
        repository = os.getenv(env_name, "").strip()
        if "/" in repository:
            return repository.removesuffix(".git")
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
    api_url = str(
        definition.settings.get(
            "api_url",
            os.getenv("AGENTSORCH_GITHUB_API", "https://api.github.com"),
        )
    )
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
        if token and not _is_placeholder_token(token):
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
    token = completed.stdout.strip() if completed.returncode == 0 else ""
    return token if token and not _is_placeholder_token(token) else None


def _is_placeholder_token(token: str) -> bool:
    normalized = token.strip().casefold()
    return normalized in {
        "changeme",
        "placeholder",
        "replace-me",
        "your-token",
        "your_token_here",
    } or normalized.startswith("${")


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
_MARKDOWN_SECTION_RE = re.compile(r"^#{2,3}\s+(?P<title>.+?)\s*$")
_NORMATIVE_HEADING_RE = re.compile(
    r"\b(regras?|princ[ií]pios?|crit[eé]rios? de aceite|contrato|contracts?|limites?|requirements?|acceptance criteria)\b"
)
_DECISION_HEADING_RE = re.compile(r"\b(adr|architectur(?:e|al) decision|decis[aã]o)\b")
