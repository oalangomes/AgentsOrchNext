"""Deterministic context resolution before context projection."""

from __future__ import annotations

import fnmatch
import json
import re
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Protocol
from collections.abc import Iterable

from agentsorch.contracts import CanonicalContextState, Demand, Evidence, content_checksum, stable_id
from agentsorch.models import ContextProfileDefinition, PlanStep


class ContextResolutionError(ValueError):
    pass


class ContextProviderError(ContextResolutionError):
    def __init__(self, message: str, *, category: str = "failed") -> None:
        super().__init__(message)
        self.category = category


@dataclass(frozen=True)
class ContextProviderDefinition:
    id: str
    adapter: str
    enabled: bool = True
    capabilities: tuple[str, ...] = ()
    settings: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, provider_id: str, data: dict[str, object]) -> ContextProviderDefinition:
        adapter = data.get("adapter")
        if not isinstance(adapter, str) or not adapter.strip():
            raise ValueError(f"context provider {provider_id!r} requires adapter")
        raw_capabilities = data.get("capabilities", [])
        if not isinstance(raw_capabilities, list):
            raise ValueError(f"context provider {provider_id!r} capabilities must be a list")
        settings = data.get("settings", {})
        if not isinstance(settings, dict):
            raise ValueError(f"context provider {provider_id!r} settings must be an object")
        return cls(
            id=provider_id,
            adapter=adapter.strip(),
            enabled=bool(data.get("enabled", True)),
            capabilities=tuple(str(item) for item in raw_capabilities),
            settings={str(key): value for key, value in settings.items()},
        )


@dataclass(frozen=True)
class ContextResolutionPolicy:
    enabled: bool
    providers: tuple[str, ...]
    max_query_terms: int
    max_candidates_per_provider: int
    max_candidates: int
    max_evidence: int
    max_evidence_per_source: int
    fallback_on: tuple[str, ...]
    source_policies: tuple[dict[str, object], ...]
    knowledge_type_weights: dict[str, float]

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> ContextResolutionPolicy:
        raw_providers = data.get("providers", [])
        if not isinstance(raw_providers, list):
            raise ValueError("context_resolution.providers must be a list")
        raw_fallback = data.get("fallback_on", [])
        if not isinstance(raw_fallback, list):
            raise ValueError("context_resolution.fallback_on must be a list")
        raw_source_policies = data.get("source_policies", [])
        if not isinstance(raw_source_policies, list):
            raise ValueError("context_resolution.source_policies must be a list")
        source_policies: list[dict[str, object]] = []
        for item in raw_source_policies:
            if not isinstance(item, dict):
                raise ValueError("context_resolution.source_policies entries must be objects")
            source_policies.append({str(key): value for key, value in item.items()})
        raw_weights = data.get("knowledge_type_weights", {})
        if not isinstance(raw_weights, dict):
            raise ValueError("context_resolution.knowledge_type_weights must be an object")
        return cls(
            enabled=bool(data.get("enabled", True)),
            providers=tuple(str(item) for item in raw_providers if str(item).strip()),
            max_query_terms=_positive_int(data, "max_query_terms", 16),
            max_candidates_per_provider=_positive_int(data, "max_candidates_per_provider", 60),
            max_candidates=_positive_int(data, "max_candidates", 100),
            max_evidence=_positive_int(data, "max_evidence", 24),
            max_evidence_per_source=_positive_int(data, "max_evidence_per_source", 3),
            fallback_on=tuple(str(item) for item in raw_fallback if str(item).strip()),
            source_policies=tuple(source_policies),
            knowledge_type_weights={str(key): _float_value(value) for key, value in raw_weights.items()},
        )


@dataclass(frozen=True)
class ContextResolutionRequest:
    demand: Demand
    step: PlanStep
    state: CanonicalContextState
    workspace: Path
    revision: str | None
    query_terms: tuple[str, ...]
    knowledge_types: tuple[str, ...]
    max_candidates: int


@dataclass(frozen=True)
class EvidenceCandidate:
    id: str
    provider: str
    source: str
    knowledge_type: str
    content: str
    score: float
    query_terms: tuple[str, ...] = ()
    selection_reasons: tuple[str, ...] = ()
    line_start: int | None = None
    line_end: int | None = None
    revision: str | None = None
    checksum: str | None = None
    trust_level: str = "reviewed"
    metadata: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        data = asdict(self)
        return {key: value for key, value in data.items() if value not in (None, (), {}, [])}


@dataclass(frozen=True)
class ContextProviderResult:
    provider: str
    status: str
    candidates: tuple[EvidenceCandidate, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    duration_ms: int = 0
    error: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "status": self.status,
            "candidates": [item.to_mapping() for item in self.candidates],
            "metadata": self.metadata,
            "duration_ms": self.duration_ms,
            **({"error": self.error} if self.error else {}),
        }


@dataclass(frozen=True)
class ContextResolutionReport:
    step_id: str
    queries: tuple[str, ...]
    provider_results: tuple[ContextProviderResult, ...]
    selected: tuple[EvidenceCandidate, ...]
    discarded: tuple[dict[str, object], ...]
    generated_at: str
    metrics: dict[str, int]

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "step_id": self.step_id,
            "queries": list(self.queries),
            "providers": [item.to_mapping() for item in self.provider_results],
            "selected": [item.to_mapping() for item in self.selected],
            "discarded": list(self.discarded),
            "metrics": self.metrics,
            "generated_at": self.generated_at,
        }

    def state_event_data(self) -> dict[str, object]:
        evidence = [_candidate_to_evidence(item).to_mapping() for item in self.selected]
        relevant_files = _unique(item.source for item in self.selected)
        symbols = _unique(
            symbol
            for item in self.selected
            for symbol in _string_values(item.metadata.get("symbols", []))
        )
        business_rules = _unique(
            _source_ref(item)
            for item in self.selected
            if item.knowledge_type == "business_rules"
        )
        relevant_tests = _unique(
            item.source for item in self.selected if item.knowledge_type == "tests"
        )
        relationships = [
            relation
            for item in self.selected
            for relation in _mapping_values(item.metadata.get("relationships", []))
        ]
        return {
            "step_id": self.step_id,
            "evidence": evidence,
            "relevant_files": relevant_files,
            "symbols": symbols,
            "business_rules": business_rules,
            "relevant_tests": relevant_tests,
            "relationships": relationships,
            "resolution": {
                "queries": list(self.queries),
                "providers": [
                    {
                        "provider": item.provider,
                        "status": item.status,
                        "candidate_count": len(item.candidates),
                        "duration_ms": item.duration_ms,
                    }
                    for item in self.provider_results
                ],
                "selected_count": len(self.selected),
                "discarded_count": len(self.discarded),
            },
        }


class ContextProvider(Protocol):
    adapter_id: str

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult: ...


_PROVIDER_ADAPTERS: dict[str, ContextProvider] = {}


def register_context_provider_adapter(adapter: ContextProvider, *, replace: bool = False) -> None:
    if not replace and adapter.adapter_id in _PROVIDER_ADAPTERS:
        raise ValueError(f"context provider adapter {adapter.adapter_id!r} already registered")
    _PROVIDER_ADAPTERS[adapter.adapter_id] = adapter


def get_context_provider_adapter(adapter_id: str) -> ContextProvider:
    _ensure_builtin_adapters()
    try:
        return _PROVIDER_ADAPTERS[adapter_id]
    except KeyError as exc:
        raise ContextResolutionError(f"unknown context provider adapter {adapter_id!r}") from exc


class ContextResolver:
    def __init__(
        self,
        *,
        providers: dict[str, ContextProviderDefinition],
        policy: ContextResolutionPolicy,
    ) -> None:
        self.providers = providers
        self.policy = policy

    def resolve(
        self,
        *,
        demand: Demand,
        step: PlanStep,
        state: CanonicalContextState,
        profile: ContextProfileDefinition,
        workspace: Path,
        revision: str | None,
    ) -> ContextResolutionReport:
        started = time.monotonic()
        query_terms = build_query_terms(
            demand=demand,
            state=state,
            limit=self.policy.max_query_terms,
        )
        provider_ids = profile.providers or self.policy.providers
        if not self.policy.enabled:
            provider_ids = ()
        provider_results: list[ContextProviderResult] = []
        candidates: list[EvidenceCandidate] = []
        for provider_id in provider_ids:
            definition = self.providers.get(provider_id)
            if definition is None:
                raise ContextResolutionError(f"unknown configured context provider {provider_id!r}")
            if not definition.enabled:
                continue
            adapter = get_context_provider_adapter(definition.adapter)
            request = ContextResolutionRequest(
                demand=demand,
                step=step,
                state=state,
                workspace=workspace,
                revision=revision,
                query_terms=query_terms,
                knowledge_types=profile.knowledge_types,
                max_candidates=self.policy.max_candidates_per_provider,
            )
            provider_started = time.monotonic()
            try:
                result = adapter.resolve(definition, request)
            except ContextProviderError as exc:
                duration_ms = int((time.monotonic() - provider_started) * 1000)
                failed = ContextProviderResult(
                    provider=provider_id,
                    status=exc.category,
                    duration_ms=duration_ms,
                    error=str(exc),
                )
                provider_results.append(failed)
                if exc.category in self.policy.fallback_on:
                    continue
                raise
            provider_results.append(result)
            candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])

        normalized = self._compose(candidates)
        selected, discarded = self._select(normalized)
        duration_ms = int((time.monotonic() - started) * 1000)
        return ContextResolutionReport(
            step_id=step.id,
            queries=query_terms,
            provider_results=tuple(provider_results),
            selected=selected,
            discarded=discarded,
            generated_at=_utc_now(),
            metrics={
                "provider_count": len(provider_results),
                "candidate_count": len(candidates),
                "normalized_candidate_count": len(normalized),
                "selected_count": len(selected),
                "discarded_count": len(discarded),
                "duration_ms": duration_ms,
            },
        )

    def _compose(self, candidates: list[EvidenceCandidate]) -> tuple[EvidenceCandidate, ...]:
        merged: dict[tuple[str, int | None, int | None, str], EvidenceCandidate] = {}
        for candidate in candidates:
            item = self._apply_source_policy(candidate)
            checksum = item.checksum or content_checksum(item.content)
            key = (item.source, item.line_start, item.line_end, checksum)
            existing = merged.get(key)
            if existing is None:
                merged[key] = replace(item, checksum=checksum)
                continue
            merged[key] = replace(
                existing,
                score=max(existing.score, item.score),
                query_terms=tuple(_unique([*existing.query_terms, *item.query_terms])),
                selection_reasons=tuple(
                    _unique([*existing.selection_reasons, *item.selection_reasons])
                ),
                metadata=_merge_metadata(existing.metadata, item.metadata),
            )
        ranked = sorted(merged.values(), key=self._ranking_key)
        return tuple(ranked[: self.policy.max_candidates])

    def _apply_source_policy(self, candidate: EvidenceCandidate) -> EvidenceCandidate:
        score = candidate.score
        trust_level = candidate.trust_level
        knowledge_type = candidate.knowledge_type
        reasons = list(candidate.selection_reasons)
        for rule in self.policy.source_policies:
            pattern = str(rule.get("pattern", "")).strip()
            if not pattern or not fnmatch.fnmatch(candidate.source, pattern):
                continue
            if rule.get("trust_level") is not None:
                trust_level = str(rule["trust_level"])
            if rule.get("knowledge_type") is not None:
                knowledge_type = str(rule["knowledge_type"])
            if rule.get("score_delta") is not None:
                score += _float_value(rule["score_delta"])
            reasons.append(f"source_policy:{pattern}")
        return replace(
            candidate,
            score=max(0.0, score),
            trust_level=trust_level,
            knowledge_type=knowledge_type,
            selection_reasons=tuple(_unique(reasons)),
        )

    def _ranking_key(self, candidate: EvidenceCandidate) -> tuple[float, str, int]:
        trust_weight = {"trusted": 0.20, "reviewed": 0.05, "untrusted": -0.25}.get(
            candidate.trust_level, 0.0
        )
        knowledge_weight = self.policy.knowledge_type_weights.get(candidate.knowledge_type, 0.0)
        total = candidate.score + trust_weight + knowledge_weight
        return (-total, candidate.source, candidate.line_start or 0)

    def _select(
        self, candidates: tuple[EvidenceCandidate, ...]
    ) -> tuple[tuple[EvidenceCandidate, ...], tuple[dict[str, object], ...]]:
        selected: list[EvidenceCandidate] = []
        discarded: list[dict[str, object]] = []
        per_source: dict[str, int] = {}
        for item in candidates:
            if len(selected) >= self.policy.max_evidence:
                discarded.append({"candidate": item.to_mapping(), "reason": "max_evidence"})
                continue
            used = per_source.get(item.source, 0)
            if used >= self.policy.max_evidence_per_source:
                discarded.append({"candidate": item.to_mapping(), "reason": "max_evidence_per_source"})
                continue
            selected.append(item)
            per_source[item.source] = used + 1
        return tuple(selected), tuple(discarded)


def build_query_terms(
    *, demand: Demand, state: CanonicalContextState, limit: int = 16
) -> tuple[str, ...]:
    values = [demand.goal, demand.intent or "", demand.target or "", *demand.constraints]
    values.extend(state.symbols)
    values.extend(state.relevant_files)
    terms: list[str] = []
    for value in values:
        for raw in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ./-]{2,}", str(value)):
            cleaned = raw.strip("./-")
            if not cleaned:
                continue
            pieces = _split_identifier(cleaned)
            if _looks_like_identifier(cleaned):
                terms.append(cleaned)
            terms.extend(piece for piece in pieces if piece.casefold() not in _STOP_WORDS)
    return tuple(_unique(term for term in terms if len(term) >= 3)[:limit])


def _split_identifier(value: str) -> list[str]:
    normalized = re.sub(r"[_./-]+", " ", value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", normalized)
    return [piece for piece in normalized.split() if piece]


def _looks_like_identifier(value: str) -> bool:
    return any(char in value for char in "_./-") or bool(re.search(r"[a-z][A-Z]", value))


def _candidate_to_evidence(candidate: EvidenceCandidate) -> Evidence:
    metadata = {
        "provider": candidate.provider,
        "score": candidate.score,
        "query_terms": list(candidate.query_terms),
        "selection_reasons": list(candidate.selection_reasons),
        **candidate.metadata,
    }
    if candidate.line_start is not None:
        metadata["line_start"] = candidate.line_start
    if candidate.line_end is not None:
        metadata["line_end"] = candidate.line_end
    return Evidence(
        id=stable_id("evidence", candidate.to_mapping()),
        kind=candidate.knowledge_type,
        source=candidate.source,
        content=candidate.content,
        revision=candidate.revision,
        checksum=candidate.checksum or content_checksum(candidate.content),
        trust_level=candidate.trust_level,
        title=_source_ref(candidate),
        selected_by="context-resolver",
        metadata=metadata,
    )


def _source_ref(candidate: EvidenceCandidate) -> str:
    if candidate.line_start is None:
        return candidate.source
    if candidate.line_end is None or candidate.line_end == candidate.line_start:
        return f"{candidate.source}:{candidate.line_start}"
    return f"{candidate.source}:{candidate.line_start}-{candidate.line_end}"


def _merge_metadata(left: dict[str, object], right: dict[str, object]) -> dict[str, object]:
    merged = dict(left)
    for key, value in right.items():
        if key in {"symbols", "categories", "semantic_types", "relationships"}:
            existing = merged.get(key, [])
            values = [*_list_values(existing), *_list_values(value)]
            merged[key] = _dedupe_json_values(values)
        else:
            merged.setdefault(key, value)
    return merged


def _dedupe_json_values(values: list[object]) -> list[object]:
    seen: set[str] = set()
    result: list[object] = []
    for value in values:
        key = json.dumps(value, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _string_values(value: object) -> list[str]:
    return [str(item) for item in _list_values(value)]


def _mapping_values(value: object) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for item in _list_values(value):
        if isinstance(item, dict):
            result.append({str(key): nested for key, nested in item.items()})
    return result


def _list_values(value: object) -> list[object]:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _float_value(value: object) -> float:
    return float(str(value))


def _positive_int(data: dict[str, object], key: str, default: int) -> int:
    value = int(str(data.get(key, default)))
    if value < 1:
        raise ValueError(f"{key} must be positive")
    return value


def _unique(values: Iterable[object] | str) -> list[str]:
    iterable: Iterable[object] = [values] if isinstance(values, str) else values
    return list(dict.fromkeys(str(item) for item in iterable if str(item).strip()))


def _ensure_builtin_adapters() -> None:
    if "local-semantic-code" in _PROVIDER_ADAPTERS:
        return
    from agentsorch.local_semantic import LocalSemanticCodeProvider

    register_context_provider_adapter(LocalSemanticCodeProvider(), replace=True)


def _utc_now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


_STOP_WORDS = {
    "a", "an", "and", "as", "at", "be", "by", "do", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "the", "this", "to", "with", "without", "should",
    "de", "da", "das", "dos", "e", "em", "na", "nas", "no", "nos", "o", "os",
    "para", "por", "que", "com", "sem", "uma", "um", "este", "esta",
    "existente", "projeto", "repository", "repositório", "implemente", "implement", "respeite",
}
