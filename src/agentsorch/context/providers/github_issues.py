"""Read-only GitHub Issues context provider for direct references and discovery."""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Protocol

from agentsorch.context.resolution import (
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
    def __init__(
        self,
        message: str,
        *,
        category: str = "unavailable",
        metadata: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.metadata = dict(metadata or {})


class _GitHubRequestGovernor:
    """Serialize requests and share server-directed cooldowns within one process."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.blocked_until = 0.0


_GOVERNORS_LOCK = threading.Lock()
_GOVERNORS: dict[str, _GitHubRequestGovernor] = {}


def _request_governor(api_url: str, token: str | None) -> _GitHubRequestGovernor:
    credential = hashlib.sha256((token or "anonymous").encode("utf-8")).hexdigest()
    key = f"{api_url.rstrip('/')}:{credential}"
    with _GOVERNORS_LOCK:
        return _GOVERNORS.setdefault(key, _GitHubRequestGovernor())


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
        max_rate_limit_retries: int = 2,
        max_rate_limit_wait_seconds: float = 120.0,
        secondary_rate_limit_wait_seconds: float = 60.0,
        rate_limit_jitter_seconds: float = 1.0,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        jitter: Callable[[float, float], float] = random.uniform,
    ) -> None:
        if max_rate_limit_retries < 0:
            raise ValueError("max_rate_limit_retries must not be negative")
        wait_settings = (
            max_rate_limit_wait_seconds,
            secondary_rate_limit_wait_seconds,
            rate_limit_jitter_seconds,
        )
        if any(not math.isfinite(value) or value < 0 for value in wait_settings):
            raise ValueError("GitHub rate limit wait settings must not be negative")
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_rate_limit_retries = max_rate_limit_retries
        self.max_rate_limit_wait_seconds = max_rate_limit_wait_seconds
        self.secondary_rate_limit_wait_seconds = secondary_rate_limit_wait_seconds
        self.rate_limit_jitter_seconds = rate_limit_jitter_seconds
        self._sleep = sleeper
        self._clock = clock
        self._jitter = jitter
        self._governor = _request_governor(self.api_url, token)
        self._rate_limit_retries = 0
        self._rate_limit_wait_seconds = 0.0

    def rate_limit_metadata(self) -> dict[str, object]:
        if self._rate_limit_retries == 0 and self._rate_limit_wait_seconds == 0:
            return {}
        return {
            "rate_limit": {
                "retries": self._rate_limit_retries,
                "waited_seconds": round(self._rate_limit_wait_seconds, 3),
            }
        }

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
        queue_started = self._clock()
        acquired = self._governor.lock.acquire(timeout=self.max_rate_limit_wait_seconds)
        if not acquired:
            delay = max(0.0, self._governor.blocked_until - self._clock())
            raise GitHubIssueClientError(
                "GitHub Issues request exceeded the shared rate limit queue budget",
                category="rate_limited",
                metadata=self._rate_limit_failure_metadata(
                    details={"source": "shared_queue"},
                    delay=delay,
                    retries=0,
                    waited=self.max_rate_limit_wait_seconds,
                ),
            )
        queue_wait = max(0.0, self._clock() - queue_started)
        self._rate_limit_wait_seconds += queue_wait
        try:
            self._wait_for_shared_cooldown()
            waited = self._rate_limit_wait_seconds
            retries = 0
            while True:
                try:
                    with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                        return json.loads(response.read().decode("utf-8"))
                except urllib.error.HTTPError as exc:
                    response_headers: Message = exc.headers or Message()
                    response_excerpt = exc.read(4096).decode("utf-8", errors="replace")
                    rate_limited = _is_rate_limited(
                        exc.code,
                        response_headers,
                        response_excerpt,
                    )
                    category = {
                        401: "unauthorized",
                        404: "not_found",
                        422: "invalid_reference",
                    }.get(
                        exc.code,
                        "rate_limited"
                        if rate_limited
                        else "forbidden"
                        if exc.code == 403
                        else "unavailable",
                    )
                    if not rate_limited:
                        raise GitHubIssueClientError(
                            f"GitHub Issues request failed with HTTP {exc.code}",
                            category=category,
                        ) from exc
                    delay, details = self._rate_limit_delay(response_headers, retries)
                    self._governor.blocked_until = max(
                        self._governor.blocked_until,
                        self._clock() + delay,
                    )
                    metadata = self._rate_limit_failure_metadata(
                        details=details,
                        delay=delay,
                        retries=retries,
                        waited=waited,
                    )
                    if (
                        retries >= self.max_rate_limit_retries
                        or self._rate_limit_wait_seconds + delay
                        > self.max_rate_limit_wait_seconds
                    ):
                        raise GitHubIssueClientError(
                            f"GitHub Issues request failed with HTTP {exc.code}",
                            category="rate_limited",
                            metadata=metadata,
                        ) from exc
                    self._sleep(delay)
                    waited += delay
                    retries += 1
                    self._rate_limit_retries += 1
                    self._rate_limit_wait_seconds += delay
                    self._governor.blocked_until = min(
                        self._governor.blocked_until,
                        self._clock(),
                    )
                except (TimeoutError, urllib.error.URLError) as exc:
                    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
                    category = "timeout" if isinstance(reason, TimeoutError) else "unavailable"
                    raise GitHubIssueClientError(
                        f"GitHub Issues request failed: {type(exc).__name__}",
                        category=category,
                    ) from exc
                except json.JSONDecodeError as exc:
                    raise GitHubIssueClientError("GitHub returned invalid JSON") from exc
        finally:
            self._governor.lock.release()

    def _wait_for_shared_cooldown(self) -> None:
        delay = max(0.0, self._governor.blocked_until - self._clock())
        if delay == 0:
            return
        metadata = self._rate_limit_failure_metadata(
            details={"source": "shared_cooldown"},
            delay=delay,
            retries=0,
            waited=self._rate_limit_wait_seconds,
        )
        if self._rate_limit_wait_seconds + delay > self.max_rate_limit_wait_seconds:
            raise GitHubIssueClientError(
                "GitHub Issues request deferred by a shared rate limit cooldown",
                category="rate_limited",
                metadata=metadata,
            )
        self._sleep(delay)
        self._rate_limit_wait_seconds += delay
        self._governor.blocked_until = min(self._governor.blocked_until, self._clock())

    def _rate_limit_delay(
        self,
        headers: Message,
        retry: int,
    ) -> tuple[float, dict[str, object]]:
        remaining = _header_int(headers, "X-RateLimit-Remaining")
        reset_at = _header_float(headers, "X-RateLimit-Reset")
        retry_after = _retry_after_seconds(headers.get("Retry-After"), self._clock())
        resource = str(headers.get("X-RateLimit-Resource", "")).strip()
        details: dict[str, object] = {}
        if remaining is not None:
            details["remaining"] = remaining
        if reset_at is not None:
            details["reset_at"] = int(reset_at)
        if resource:
            details["resource"] = resource
        if retry_after is not None:
            base_delay = retry_after
            details["source"] = "retry_after"
        elif remaining == 0 and reset_at is not None:
            base_delay = max(0.0, reset_at - self._clock())
            details["source"] = "rate_limit_reset"
        else:
            base_delay = self.secondary_rate_limit_wait_seconds * (2**retry)
            details["source"] = "secondary_backoff"
        jitter = (
            self._jitter(0.0, self.rate_limit_jitter_seconds)
            if self.rate_limit_jitter_seconds
            else 0.0
        )
        return base_delay + jitter, details

    def _rate_limit_failure_metadata(
        self,
        *,
        details: dict[str, object],
        delay: float,
        retries: int,
        waited: float,
    ) -> dict[str, object]:
        return {
            "rate_limit": {
                **details,
                "retries": retries,
                "waited_seconds": round(waited, 3),
                "retry_after_seconds": round(delay, 3),
                "retry_at": math.ceil(self._clock() + delay),
            }
        }


def _is_rate_limited(status: int, headers: Message, response_excerpt: str) -> bool:
    if status == 429:
        return True
    if status != 403:
        return False
    if str(headers.get("X-RateLimit-Remaining", "")).strip() == "0":
        return True
    if headers.get("Retry-After"):
        return True
    normalized = response_excerpt.casefold()
    return any(
        marker in normalized
        for marker in (
            "rate limit exceeded",
            "secondary rate limit",
            "abuse detection mechanism",
        )
    )


def _header_int(headers: Message, name: str) -> int | None:
    value = str(headers.get(name, "")).strip()
    try:
        return int(value) if value else None
    except ValueError:
        return None


def _header_float(headers: Message, name: str) -> float | None:
    value = str(headers.get(name, "")).strip()
    try:
        parsed = float(value) if value else None
        return parsed if parsed is None or math.isfinite(parsed) else None
    except ValueError:
        return None


def _retry_after_seconds(value: str | None, now: float) -> float | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed_seconds = float(raw)
        return max(0.0, parsed_seconds) if math.isfinite(parsed_seconds) else None
    except ValueError:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        return max(0.0, parsed.timestamp() - now)


GitHubClientFactory = Callable[
    [ContextProviderDefinition, ContextResolutionRequest], GitHubIssueClient
]


def _client_rate_limit_metadata(client: GitHubIssueClient) -> dict[str, object]:
    metadata_method = getattr(client, "rate_limit_metadata", None)
    if not callable(metadata_method):
        return {}
    value = metadata_method()
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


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
            raise ContextProviderError(
                str(exc),
                category=exc.category,
                metadata=exc.metadata,
            ) from exc
        metadata.update(_client_rate_limit_metadata(client))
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
                    {
                        "source_ref": reference.source_ref,
                        "category": exc.category,
                        **exc.metadata,
                    }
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
                query_alignment_score=None if exact_reference else score,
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
    max_rate_limit_retries = min(
        _non_negative_int(
            definition.settings.get("max_rate_limit_retries", 2),
            "max_rate_limit_retries",
        ),
        5,
    )
    max_rate_limit_wait_seconds = min(
        _non_negative_float(
            definition.settings.get("max_rate_limit_wait_seconds", 120),
            "max_rate_limit_wait_seconds",
        ),
        3600.0,
    )
    secondary_rate_limit_wait_seconds = min(
        max(
            _non_negative_float(
                definition.settings.get("secondary_rate_limit_wait_seconds", 60),
                "secondary_rate_limit_wait_seconds",
            ),
            60.0,
        ),
        900.0,
    )
    rate_limit_jitter_seconds = min(
        _non_negative_float(
            definition.settings.get("rate_limit_jitter_seconds", 1),
            "rate_limit_jitter_seconds",
        ),
        30.0,
    )
    return GitHubRESTIssueClient(
        token=token,
        api_url=api_url,
        timeout_seconds=min(timeout, 60.0),
        max_rate_limit_retries=max_rate_limit_retries,
        max_rate_limit_wait_seconds=max_rate_limit_wait_seconds,
        secondary_rate_limit_wait_seconds=secondary_rate_limit_wait_seconds,
        rate_limit_jitter_seconds=rate_limit_jitter_seconds,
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


def _non_negative_int(value: object, name: str) -> int:
    parsed = int(str(value))
    if parsed < 0:
        raise ContextProviderError(f"GitHub Issues {name} must not be negative")
    return parsed


def _non_negative_float(value: object, name: str) -> float:
    parsed = float(str(value))
    if not math.isfinite(parsed) or parsed < 0:
        raise ContextProviderError(f"GitHub Issues {name} must not be negative")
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
