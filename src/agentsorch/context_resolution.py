"""Deterministic context resolution before context projection."""

from __future__ import annotations

import fnmatch
import itertools
import json
import re
import subprocess
import time
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol
from collections.abc import Callable, Iterable

from agentsorch.contracts import (
    CanonicalContextState,
    Demand,
    Evidence,
    content_checksum,
    stable_id,
)
from agentsorch.models import ContextProfileDefinition, PlanStep


class ContextResolutionError(ValueError):
    pass


class ContextProviderError(ContextResolutionError):
    def __init__(self, message: str, *, category: str = "failed") -> None:
        super().__init__(message)
        self.category = category


ResolutionMode = Literal["reference", "discovery"]


@dataclass(frozen=True)
class ContextReference:
    """Structured, provider-routable reference detected in a demand or evidence."""

    provider: str
    source_type: str
    source_ref: str
    raw: str
    repository: str | None = None
    identifier: str | None = None
    confidence: float = 1.0

    def to_mapping(self) -> dict[str, object]:
        return {
            key: value for key, value in asdict(self).items() if value not in (None, "", (), {}, [])
        }


@dataclass(frozen=True)
class EvidenceRelationship:
    """Typed edge emitted by a provider, without granting it ranking authority."""

    type: str
    target: str
    confidence: float = 1.0
    provider: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            key: value for key, value in asdict(self).items() if value not in (None, "", (), {}, [])
        }


@dataclass(frozen=True)
class ContextQuery:
    """Weighted query intent; exact identifiers never become an untyped token bag."""

    exact_terms: tuple[str, ...] = ()
    semantic_terms: tuple[str, ...] = ()
    references: tuple[ContextReference, ...] = ()
    hints: tuple[str, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        return tuple(_unique([*self.exact_terms, *self.semantic_terms]))

    def to_mapping(self) -> dict[str, object]:
        return {
            "exact_terms": list(self.exact_terms),
            "semantic_terms": list(self.semantic_terms),
            "references": [item.to_mapping() for item in self.references],
            "hints": list(self.hints),
        }


@dataclass(frozen=True)
class ContextProviderDefinition:
    id: str
    adapter: str
    enabled: bool = True
    capabilities: tuple[str, ...] = ()
    settings: dict[str, object] = field(default_factory=dict)

    def supports(self, mode: ResolutionMode) -> bool:
        declared_modes = {item for item in self.capabilities if item in {"reference", "discovery"}}
        return mode in declared_modes if declared_modes else mode == "discovery"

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
    source_type_weights: dict[str, float]
    authority_hint_weights: dict[str, float]
    exact_reference_weight: float
    relationship_weight: float
    relationship_max_depth: int
    relationship_max_nodes: int
    relationship_min_confidence: float
    allowed_relationship_types: tuple[str, ...]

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
        raw_source_weights = data.get("source_type_weights", {})
        if not isinstance(raw_source_weights, dict):
            raise ValueError("context_resolution.source_type_weights must be an object")
        raw_authority_weights = data.get("authority_hint_weights", {})
        if not isinstance(raw_authority_weights, dict):
            raise ValueError("context_resolution.authority_hint_weights must be an object")
        raw_relationship_types = data.get(
            "allowed_relationship_types", ["depends_on", "implements", "related_to"]
        )
        if not isinstance(raw_relationship_types, list):
            raise ValueError("context_resolution.allowed_relationship_types must be a list")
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
            knowledge_type_weights={
                str(key): _float_value(value) for key, value in raw_weights.items()
            },
            source_type_weights={
                str(key): _float_value(value) for key, value in raw_source_weights.items()
            },
            authority_hint_weights={
                str(key): _float_value(value) for key, value in raw_authority_weights.items()
            },
            exact_reference_weight=_float_value(data.get("exact_reference_weight", 0.75)),
            relationship_weight=_float_value(data.get("relationship_weight", 0.25)),
            relationship_max_depth=_non_negative_int(data, "relationship_max_depth", 2),
            relationship_max_nodes=_positive_int(data, "relationship_max_nodes", 20),
            relationship_min_confidence=_bounded_float(
                data.get("relationship_min_confidence", 0.75),
                "relationship_min_confidence",
            ),
            allowed_relationship_types=tuple(
                str(item) for item in raw_relationship_types if str(item).strip()
            ),
        )


@dataclass(frozen=True)
class ContextResolutionRequest:
    demand: Demand
    step: PlanStep
    state: CanonicalContextState
    workspace: Path
    revision: str | None
    query: ContextQuery
    knowledge_types: tuple[str, ...]
    max_candidates: int
    mode: ResolutionMode = "discovery"
    references: tuple[ContextReference, ...] = ()
    resolution_depth: int = 0

    @property
    def query_terms(self) -> tuple[str, ...]:
        return self.query.terms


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
    source_type: str = "repository_file"
    source_ref: str | None = None
    authority_hints: tuple[str, ...] = ()
    relationships: tuple[EvidenceRelationship, ...] = ()
    exact_reference: bool = False
    relationship_depth: int = 0
    metadata: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        data = asdict(self)
        data["relationships"] = [item.to_mapping() for item in self.relationships]
        return {key: value for key, value in data.items() if value not in (None, (), {}, [])}

    @property
    def identity(self) -> str:
        return self.source_ref or self.source


@dataclass(frozen=True)
class ContextProviderResult:
    provider: str
    status: str
    candidates: tuple[EvidenceCandidate, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    duration_ms: int = 0
    error: str | None = None
    mode: ResolutionMode | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "status": self.status,
            "candidates": [item.to_mapping() for item in self.candidates],
            "metadata": self.metadata,
            "duration_ms": self.duration_ms,
            **({"mode": self.mode} if self.mode else {}),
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
    request: dict[str, object] = field(default_factory=dict)
    query: ContextQuery = field(default_factory=ContextQuery)
    relationships_followed: tuple[dict[str, object], ...] = ()
    relationships_not_followed: tuple[dict[str, object], ...] = ()
    telemetry: dict[str, object] = field(default_factory=dict)
    conflicts: tuple[dict[str, object], ...] = ()

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": 2,
            "step_id": self.step_id,
            "request": self.request,
            "query": self.query.to_mapping(),
            "references_detected": [item.to_mapping() for item in self.query.references],
            "queries": list(self.queries),
            "providers": [item.to_mapping() for item in self.provider_results],
            "selected": [item.to_mapping() for item in self.selected],
            "discarded": list(self.discarded),
            "relationships_followed": list(self.relationships_followed),
            "relationships_not_followed": list(self.relationships_not_followed),
            "metrics": self.metrics,
            "telemetry": self.telemetry,
            "conflicts": list(self.conflicts),
            "generated_at": self.generated_at,
        }

    def state_event_data(self) -> dict[str, object]:
        evidence = [_candidate_to_evidence(item).to_mapping() for item in self.selected]
        relevant_files = _unique(
            item.source
            for item in self.selected
            if item.source_type in {"repository_file", "code", "test", "configuration"}
        )
        symbols = _unique(
            symbol
            for item in self.selected
            for symbol in _string_values(item.metadata.get("symbols", []))
        )
        business_rules = _unique(
            _source_ref(item) for item in self.selected if item.knowledge_type == "business_rules"
        )
        relevant_tests = _unique(
            item.source for item in self.selected if item.knowledge_type == "tests"
        )
        relationships = [
            relation.to_mapping() for item in self.selected for relation in item.relationships
        ]
        relationships.extend(self.conflicts)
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
                        "mode": item.mode,
                        "status": item.status,
                        "candidate_count": len(item.candidates),
                        "duration_ms": item.duration_ms,
                    }
                    for item in self.provider_results
                ],
                "selected_count": len(self.selected),
                "discarded_count": len(self.discarded),
                "references_detected": len(self.query.references),
                "relationships_followed": len(self.relationships_followed),
                "conflicts": len(self.conflicts),
            },
        }


@dataclass(frozen=True)
class ContextQualityMetrics:
    """Offline quality metrics computed only when benchmark ground truth exists."""

    precision: float
    recall: float
    escape_rate: float
    selected_total: int
    relevant_total: int
    selected_relevant: int
    executor_escaped: int

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


def evaluate_context_quality(
    report: ContextResolutionReport,
    *,
    relevant_sources: Iterable[str],
    executor_discovered_sources: Iterable[str] = (),
) -> ContextQualityMetrics:
    """Evaluate a report without pretending the runtime knows benchmark truth."""

    selected = {item.identity for item in report.selected}
    relevant = {str(item) for item in relevant_sources}
    executor = {str(item) for item in executor_discovered_sources}
    selected_relevant = selected & relevant
    executor_relevant = executor & relevant
    escaped = executor_relevant - selected
    used_relevant = selected_relevant | executor_relevant
    precision = len(selected_relevant) / len(selected) if selected else 1.0
    recall = len(selected_relevant) / len(relevant) if relevant else 1.0
    escape_rate = len(escaped) / len(used_relevant) if used_relevant else 0.0
    return ContextQualityMetrics(
        precision=precision,
        recall=recall,
        escape_rate=escape_rate,
        selected_total=len(selected),
        relevant_total=len(relevant),
        selected_relevant=len(selected_relevant),
        executor_escaped=len(escaped),
    )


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
        repository_hint = _repository_hint(demand.repository, workspace)
        query = build_context_query(
            demand=demand,
            state=state,
            repository=repository_hint,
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
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        metadata={"reason": "disabled"},
                    )
                )
                continue
            adapter = get_context_provider_adapter(definition.adapter)
            compatible_references = tuple(
                item for item in query.references if _provider_accepts_reference(definition, item)
            )
            if compatible_references and definition.supports("reference"):
                result = self._invoke_provider(
                    adapter=adapter,
                    definition=definition,
                    request=ContextResolutionRequest(
                        demand=demand,
                        step=step,
                        state=state,
                        workspace=workspace,
                        revision=revision,
                        query=query,
                        knowledge_types=profile.knowledge_types,
                        max_candidates=self.policy.max_candidates_per_provider,
                        mode="reference",
                        references=compatible_references,
                    ),
                )
                provider_results.append(result)
                candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])
            elif compatible_references:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        mode="reference",
                        metadata={"reason": "reference_capability_not_declared"},
                    )
                )

            if definition.supports("discovery"):
                result = self._invoke_provider(
                    adapter=adapter,
                    definition=definition,
                    request=ContextResolutionRequest(
                        demand=demand,
                        step=step,
                        state=state,
                        workspace=workspace,
                        revision=revision,
                        query=query,
                        knowledge_types=profile.knowledge_types,
                        max_candidates=self.policy.max_candidates_per_provider,
                        mode="discovery",
                    ),
                )
                provider_results.append(result)
                candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])
            else:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        mode="discovery",
                        metadata={"reason": "discovery_capability_not_declared"},
                    )
                )

        expanded, expansion_results, followed, not_followed = self._expand_relationships(
            initial=tuple(candidates),
            query=query,
            demand=demand,
            step=step,
            state=state,
            profile=profile,
            workspace=workspace,
            revision=revision,
            provider_ids=provider_ids,
            repository_hint=repository_hint,
        )
        provider_results.extend(expansion_results)
        candidates.extend(expanded)
        normalized, composition_discarded = self._compose(candidates)
        conflicts = _detect_conflicts(normalized)
        selected, selection_discarded = self._select(normalized)
        discarded = (*composition_discarded, *selection_discarded)
        duration_ms = int((time.monotonic() - started) * 1000)
        return ContextResolutionReport(
            step_id=step.id,
            queries=query.terms,
            provider_results=tuple(provider_results),
            selected=selected,
            discarded=tuple(discarded),
            generated_at=_utc_now(),
            metrics={
                "provider_count": len(provider_results),
                "provider_executed_count": sum(
                    item.status != "skipped" for item in provider_results
                ),
                "provider_skipped_count": sum(
                    item.status == "skipped" for item in provider_results
                ),
                "candidate_count": len(candidates),
                "normalized_candidate_count": len(normalized),
                "selected_count": len(selected),
                "discarded_count": len(discarded),
                "reference_count": len(query.references),
                "relationship_expansion_count": len(followed),
                "relationship_not_followed_count": len(not_followed),
                "conflict_count": len(conflicts),
                "selected_content_chars": sum(len(item.content) for item in selected),
                "duration_ms": duration_ms,
            },
            request={
                "demand_id": demand.id,
                "goal": demand.goal,
                "repository": demand.repository,
                "repository_hint": repository_hint,
                "step_id": step.id,
                "revision": revision,
            },
            query=query,
            relationships_followed=followed,
            relationships_not_followed=not_followed,
            telemetry={
                "candidate_count_by_provider": _count_by(candidates, lambda item: item.provider),
                "selected_count_by_provider": _count_by(selected, lambda item: item.provider),
                "provider_latency_ms": {
                    f"{item.provider}:{item.mode or 'none'}:{index}": item.duration_ms
                    for index, item in enumerate(provider_results)
                },
                "context_tokens_by_source_type": _sum_by(
                    selected,
                    key=lambda item: item.source_type,
                    value=lambda item: max(1, len(item.content) // 4),
                ),
            },
            conflicts=conflicts,
        )

    def _invoke_provider(
        self,
        *,
        adapter: ContextProvider,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        provider_started = time.monotonic()
        try:
            result = adapter.resolve(definition, request)
        except ContextProviderError as exc:
            duration_ms = int((time.monotonic() - provider_started) * 1000)
            failed = ContextProviderResult(
                provider=definition.id,
                status=exc.category,
                duration_ms=duration_ms,
                error=str(exc),
                mode=request.mode,
                metadata={"failure_isolated": exc.category in self.policy.fallback_on},
            )
            if exc.category not in self.policy.fallback_on:
                raise
            return failed
        duration_ms = int((time.monotonic() - provider_started) * 1000)
        return replace(
            result,
            provider=definition.id,
            mode=request.mode,
            duration_ms=max(result.duration_ms, duration_ms),
        )

    def _expand_relationships(
        self,
        *,
        initial: tuple[EvidenceCandidate, ...],
        query: ContextQuery,
        demand: Demand,
        step: PlanStep,
        state: CanonicalContextState,
        profile: ContextProfileDefinition,
        workspace: Path,
        revision: str | None,
        provider_ids: tuple[str, ...],
        repository_hint: str | None,
    ) -> tuple[
        list[EvidenceCandidate],
        list[ContextProviderResult],
        tuple[dict[str, object], ...],
        tuple[dict[str, object], ...],
    ]:
        if self.policy.relationship_max_depth == 0:
            return [], [], (), ()
        unique_initial: dict[str, EvidenceCandidate] = {}
        for item in initial:
            unique_initial.setdefault(item.identity, item)
        queue: deque[tuple[EvidenceCandidate, int]] = deque(
            (item, 0) for item in unique_initial.values()
        )
        visited = {item.identity for item in initial}
        expanded: list[EvidenceCandidate] = []
        results: list[ContextProviderResult] = []
        followed: list[dict[str, object]] = []
        not_followed: list[dict[str, object]] = []
        while queue:
            candidate, depth = queue.popleft()
            for relationship in candidate.relationships:
                audit: dict[str, object] = {
                    "from": candidate.identity,
                    "type": relationship.type,
                    "target": relationship.target,
                    "confidence": relationship.confidence,
                    "depth": depth + 1,
                }
                if depth >= self.policy.relationship_max_depth:
                    not_followed.append({**audit, "reason": "max_depth"})
                    continue
                if len(expanded) >= self.policy.relationship_max_nodes:
                    not_followed.append({**audit, "reason": "max_nodes"})
                    continue
                if relationship.type not in self.policy.allowed_relationship_types:
                    not_followed.append({**audit, "reason": "relationship_type_not_allowed"})
                    continue
                if relationship.confidence < self.policy.relationship_min_confidence:
                    not_followed.append({**audit, "reason": "low_confidence"})
                    continue
                references = detect_references(relationship.target, repository=repository_hint)
                if not references:
                    not_followed.append({**audit, "reason": "target_not_resolvable"})
                    continue
                reference = references[0]
                if reference.source_ref in visited:
                    not_followed.append({**audit, "reason": "already_resolved_or_cycle"})
                    continue
                resolved_provider: tuple[ContextProviderDefinition, ContextProvider] | None = None
                for provider_id in provider_ids:
                    definition = self.providers.get(provider_id)
                    if (
                        definition is not None
                        and definition.enabled
                        and definition.supports("reference")
                        and _provider_accepts_reference(definition, reference)
                    ):
                        resolved_provider = (
                            definition,
                            get_context_provider_adapter(definition.adapter),
                        )
                        break
                if resolved_provider is None:
                    not_followed.append({**audit, "reason": "no_authorized_provider"})
                    continue
                definition, adapter = resolved_provider
                result = self._invoke_provider(
                    adapter=adapter,
                    definition=definition,
                    request=ContextResolutionRequest(
                        demand=demand,
                        step=step,
                        state=state,
                        workspace=workspace,
                        revision=revision,
                        query=query,
                        knowledge_types=profile.knowledge_types,
                        max_candidates=self.policy.max_candidates_per_provider,
                        mode="reference",
                        references=(reference,),
                        resolution_depth=depth + 1,
                    ),
                )
                results.append(result)
                if not result.candidates:
                    not_followed.append(
                        {
                            **audit,
                            "reason": result.status if result.status != "success" else "not_found",
                        }
                    )
                    visited.add(reference.source_ref)
                    continue
                added = 0
                for item in result.candidates:
                    if item.identity in visited:
                        continue
                    enriched = replace(
                        item,
                        relationship_depth=depth + 1,
                        selection_reasons=tuple(
                            _unique(
                                [
                                    *item.selection_reasons,
                                    f"relationship:{relationship.type}",
                                    f"relationship_from:{candidate.identity}",
                                ]
                            )
                        ),
                    )
                    visited.add(enriched.identity)
                    expanded.append(enriched)
                    queue.append((enriched, depth + 1))
                    added += 1
                    if len(expanded) >= self.policy.relationship_max_nodes:
                        break
                followed.append(
                    {
                        **audit,
                        "provider": definition.id,
                        "resolved": [item.identity for item in result.candidates[:added]],
                    }
                )
        return expanded, results, tuple(followed), tuple(not_followed)

    def _compose(
        self, candidates: list[EvidenceCandidate]
    ) -> tuple[tuple[EvidenceCandidate, ...], tuple[dict[str, object], ...]]:
        merged: dict[tuple[str, int | None, int | None, str], EvidenceCandidate] = {}
        discarded: list[dict[str, object]] = []
        for candidate in candidates:
            item = self._apply_source_policy(candidate)
            checksum = item.checksum or content_checksum(item.content)
            key = (item.identity, item.line_start, item.line_end, checksum)
            existing = merged.get(key)
            if existing is None:
                merged[key] = replace(item, checksum=checksum)
                continue
            discarded.append({"candidate": item.to_mapping(), "reason": "deduplicated"})
            merged[key] = replace(
                existing,
                score=max(existing.score, item.score),
                query_terms=tuple(_unique([*existing.query_terms, *item.query_terms])),
                selection_reasons=tuple(
                    _unique([*existing.selection_reasons, *item.selection_reasons])
                ),
                metadata=_merge_metadata(existing.metadata, item.metadata),
            )
        scored = [
            replace(
                item,
                metadata={**item.metadata, "ranking": self._score_candidate(item)},
            )
            for item in merged.values()
        ]
        ranked = sorted(scored, key=self._ranking_key)
        for item in ranked[self.policy.max_candidates :]:
            discarded.append({"candidate": item.to_mapping(), "reason": "max_candidates"})
        return tuple(ranked[: self.policy.max_candidates]), tuple(discarded)

    def _apply_source_policy(self, candidate: EvidenceCandidate) -> EvidenceCandidate:
        score = candidate.score
        trust_level = candidate.trust_level
        knowledge_type = candidate.knowledge_type
        reasons = list(candidate.selection_reasons)
        excluded = False
        source_policy_delta = 0.0
        for rule in self.policy.source_policies:
            pattern = str(rule.get("pattern", "")).strip()
            if not pattern or not fnmatch.fnmatch(candidate.source, pattern):
                continue
            if rule.get("trust_level") is not None:
                trust_level = str(rule["trust_level"])
            if rule.get("knowledge_type") is not None:
                knowledge_type = str(rule["knowledge_type"])
            if rule.get("score_delta") is not None:
                delta = _float_value(rule["score_delta"])
                score += delta
                source_policy_delta += delta
            if bool(rule.get("exclude", False)):
                excluded = True
            reasons.append(f"source_policy:{pattern}")
        return replace(
            candidate,
            score=max(0.0, score),
            trust_level=trust_level,
            knowledge_type=knowledge_type,
            selection_reasons=tuple(_unique(reasons)),
            metadata={
                **candidate.metadata,
                "source_policy_delta": source_policy_delta,
                "source_policy_excluded": excluded,
            },
        )

    def _score_candidate(self, candidate: EvidenceCandidate) -> dict[str, object]:
        trust = {"trusted": 0.20, "reviewed": 0.05, "untrusted": -0.25}.get(
            candidate.trust_level, 0.0
        )
        knowledge = self.policy.knowledge_type_weights.get(candidate.knowledge_type, 0.0)
        source_type = self.policy.source_type_weights.get(candidate.source_type, 0.0)
        authority = max(
            (
                self.policy.authority_hint_weights.get(item, 0.0)
                for item in candidate.authority_hints
            ),
            default=0.0,
        )
        exact_reference = self.policy.exact_reference_weight if candidate.exact_reference else 0.0
        relationship = (
            self.policy.relationship_weight / candidate.relationship_depth
            if candidate.relationship_depth > 0
            else 0.0
        )
        source_policy = _float_value(candidate.metadata.get("source_policy_delta", 0.0))
        excluded = bool(candidate.metadata.get("source_policy_excluded", False))
        final = (
            candidate.score
            + trust
            + knowledge
            + source_type
            + authority
            + exact_reference
            + relationship
        )
        if excluded:
            final = -1_000.0
        return {
            "raw_relevance": candidate.score - source_policy,
            "trust_contribution": trust,
            "knowledge_type_contribution": knowledge,
            "source_type_contribution": source_type,
            "authority_contribution": authority,
            "exact_reference_contribution": exact_reference,
            "relationship_contribution": relationship,
            "source_policy_contribution": source_policy,
            "penalties": min(0.0, source_policy),
            "excluded": excluded,
            "final_score": final,
        }

    def _ranking_key(self, candidate: EvidenceCandidate) -> tuple[float, str, int]:
        ranking = candidate.metadata.get("ranking", {})
        mapping = ranking if isinstance(ranking, dict) else {}
        total = _float_value(mapping.get("final_score", candidate.score))
        return (-total, candidate.identity, candidate.line_start or 0)

    def _select(
        self, candidates: tuple[EvidenceCandidate, ...]
    ) -> tuple[tuple[EvidenceCandidate, ...], tuple[dict[str, object], ...]]:
        selected: list[EvidenceCandidate] = []
        discarded: list[dict[str, object]] = []
        per_source: dict[str, int] = {}
        for item in candidates:
            ranking = item.metadata.get("ranking", {})
            if isinstance(ranking, dict) and bool(ranking.get("excluded", False)):
                discarded.append(
                    {"candidate": item.to_mapping(), "reason": "source_policy_excluded"}
                )
                continue
            if len(selected) >= self.policy.max_evidence:
                discarded.append({"candidate": item.to_mapping(), "reason": "max_evidence"})
                continue
            used = per_source.get(item.identity, 0)
            if used >= self.policy.max_evidence_per_source:
                discarded.append(
                    {"candidate": item.to_mapping(), "reason": "max_evidence_per_source"}
                )
                continue
            selected.append(item)
            per_source[item.identity] = used + 1
        return tuple(selected), tuple(discarded)


def build_context_query(
    *,
    demand: Demand,
    state: CanonicalContextState,
    repository: str | None = None,
    limit: int = 16,
) -> ContextQuery:
    """Build a deterministic V2 query while preserving references and identifiers."""

    values = [demand.goal, demand.intent or "", demand.target or "", *demand.constraints]
    values.extend(state.symbols)
    values.extend(state.relevant_files)
    combined = "\n".join(str(item) for item in values if str(item).strip())
    references = detect_references(combined, repository=repository)
    exact: list[str] = []
    semantic: list[str] = []
    for value in values:
        raw_tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ./-]{2,}", str(value))
        meaningful_words: list[str] = []
        for raw in raw_tokens:
            cleaned = raw.strip("./-")
            if not cleaned:
                continue
            if _looks_like_identifier(cleaned):
                exact.append(cleaned)
            pieces = _split_identifier(cleaned)
            for piece in pieces:
                normalized = piece.casefold()
                if (
                    len(piece) >= 3
                    and normalized not in _STOP_WORDS
                    and normalized not in _GENERIC_QUERY_TERMS
                ):
                    semantic.append(piece)
                    meaningful_words.append(piece)
        for left, right in itertools.pairwise(meaningful_words):
            phrase = f"{left} {right}"
            if len(left) >= 4 and len(right) >= 4:
                semantic.append(phrase)
    exact = _unique(exact)
    semantic = _unique(semantic)
    exact_limited = exact[:limit]
    semantic_limited = semantic[: max(0, limit - len(exact_limited))]
    hints = _unique(
        item
        for item in (demand.intent, demand.target, repository)
        if item not in (None, "", "current")
    )
    return ContextQuery(
        exact_terms=tuple(exact_limited),
        semantic_terms=tuple(semantic_limited),
        references=references,
        hints=tuple(hints),
    )


def build_query_terms(
    *, demand: Demand, state: CanonicalContextState, limit: int = 16
) -> tuple[str, ...]:
    """Compatibility wrapper for callers that only consume flattened terms."""

    repository = demand.repository if demand.repository != "current" else None
    return build_context_query(
        demand=demand,
        state=state,
        repository=repository,
        limit=limit,
    ).terms


def detect_references(text: str, *, repository: str | None = None) -> tuple[ContextReference, ...]:
    """Detect supported direct references without binding the resolver to source APIs."""

    located: list[tuple[int, int, ContextReference]] = []
    occupied: list[tuple[int, int]] = []

    def add(start: int, end: int, reference: ContextReference) -> None:
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            return
        occupied.append((start, end))
        located.append((start, end, reference))

    for match in _GITHUB_ISSUE_URL_RE.finditer(text):
        repo = match.group("repository")
        number = match.group("number")
        add(match.start(), match.end(), _github_reference(match.group(0), repo, number))
    for match in _GITHUB_ISSUE_QUALIFIED_RE.finditer(text):
        repo = match.group("repository")
        number = match.group("number")
        add(match.start(), match.end(), _github_reference(match.group(0), repo, number))
    if repository:
        for match in _GITHUB_ISSUE_SHORT_RE.finditer(text):
            add(
                match.start(),
                match.end(),
                _github_reference(match.group(0), repository, match.group("number")),
            )
    for match in _ADR_REFERENCE_RE.finditer(text):
        number = match.group("number")
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="local-code",
                source_type="decision",
                source_ref=f"ADR-{int(number):03d}",
                raw=match.group(0),
                identifier=str(int(number)),
            ),
        )
    for match in _CONFLUENCE_REFERENCE_RE.finditer(text):
        number = match.group("number")
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="confluence",
                source_type="document",
                source_ref=f"CONFLUENCE:{number}",
                raw=match.group(0),
                identifier=number,
            ),
        )
    for match in _JIRA_REFERENCE_RE.finditer(text):
        raw = match.group(0)
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="jira",
                source_type="issue",
                source_ref=raw.upper(),
                raw=raw,
                identifier=raw.upper(),
            ),
        )
    deduplicated: dict[tuple[str, str], ContextReference] = {}
    for _, _, item in sorted(located, key=lambda entry: entry[0]):
        deduplicated.setdefault((item.provider, item.source_ref), item)
    return tuple(deduplicated.values())


def _github_reference(raw: str, repository: str, number: str) -> ContextReference:
    normalized_repository = repository.removesuffix(".git")
    normalized_number = str(int(number))
    return ContextReference(
        provider="github-issues",
        source_type="issue",
        source_ref=f"{normalized_repository}#{normalized_number}",
        raw=raw,
        repository=normalized_repository,
        identifier=normalized_number,
    )


def _repository_hint(configured: str, workspace: Path) -> str | None:
    if configured and configured != "current" and "/" in configured:
        return configured.removesuffix(".git")
    try:
        completed = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    match = _GITHUB_REMOTE_RE.search(completed.stdout.strip())
    return match.group("repository").removesuffix(".git") if match else None


def _provider_accepts_reference(
    definition: ContextProviderDefinition, reference: ContextReference
) -> bool:
    return reference.provider in {definition.id, definition.adapter}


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
        "source_type": candidate.source_type,
        "source_ref": candidate.source_ref or candidate.source,
        "authority_hints": list(candidate.authority_hints),
        "relationships": [item.to_mapping() for item in candidate.relationships],
        "exact_reference": candidate.exact_reference,
        "relationship_depth": candidate.relationship_depth,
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
    canonical = candidate.source_ref or candidate.source
    if candidate.line_start is None:
        return canonical
    if candidate.line_end is None or candidate.line_end == candidate.line_start:
        return f"{canonical}:{candidate.line_start}"
    return f"{canonical}:{candidate.line_start}-{candidate.line_end}"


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


def _non_negative_int(data: dict[str, object], key: str, default: int) -> int:
    value = int(str(data.get(key, default)))
    if value < 0:
        raise ValueError(f"{key} must be non-negative")
    return value


def _bounded_float(value: object, name: str) -> float:
    parsed = _float_value(value)
    if not 0.0 <= parsed <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return parsed


def _unique(values: Iterable[object] | str) -> list[str]:
    iterable: Iterable[object] = [values] if isinstance(values, str) else values
    return list(dict.fromkeys(str(item) for item in iterable if str(item).strip()))


def _count_by(
    values: Iterable[EvidenceCandidate], key: Callable[[EvidenceCandidate], str]
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in values:
        rendered = key(item)
        counts[rendered] = counts.get(rendered, 0) + 1
    return counts


def _sum_by(
    values: Iterable[EvidenceCandidate],
    *,
    key: Callable[[EvidenceCandidate], str],
    value: Callable[[EvidenceCandidate], int],
) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in values:
        rendered = key(item)
        totals[rendered] = totals.get(rendered, 0) + value(item)
    return totals


def _detect_conflicts(
    candidates: Iterable[EvidenceCandidate],
) -> tuple[dict[str, object], ...]:
    grouped: dict[str, list[EvidenceCandidate]] = {}
    for item in candidates:
        canonical_key = str(item.metadata.get("canonical_key") or item.identity)
        grouped.setdefault(canonical_key, []).append(item)
    conflicts: list[dict[str, object]] = []
    for canonical_key, items in grouped.items():
        variants = {item.checksum or content_checksum(item.content) for item in items}
        if len(variants) < 2:
            continue
        conflicts.append(
            {
                "type": "potential_conflict",
                "canonical_key": canonical_key,
                "source_refs": [item.identity for item in items],
                "variants": [
                    {
                        "provider": item.provider,
                        "source_ref": item.identity,
                        "revision": item.revision,
                        "checksum": item.checksum or content_checksum(item.content),
                    }
                    for item in items
                ],
            }
        )
    return tuple(conflicts)


def _ensure_builtin_adapters() -> None:
    from agentsorch.local_semantic import LocalSemanticCodeProvider
    from agentsorch.github_issues import GitHubIssuesProvider

    if "local-semantic-code" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(LocalSemanticCodeProvider())
    if "github-issues" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(GitHubIssuesProvider())


def _utc_now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


_STOP_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "be",
    "by",
    "do",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "with",
    "without",
    "should",
    "de",
    "da",
    "das",
    "dos",
    "e",
    "em",
    "na",
    "nas",
    "no",
    "nos",
    "o",
    "os",
    "para",
    "por",
    "que",
    "com",
    "sem",
    "uma",
    "um",
    "este",
    "esta",
    "existente",
    "projeto",
    "repository",
    "repositório",
    "implemente",
    "implement",
    "respeite",
}

_GENERIC_QUERY_TERMS = {
    "consultar",
    "consulta",
    "deve",
    "deverá",
    "get",
    "implemente",
    "implement",
    "only",
    "permitir",
    "permite",
    "read",
    "readonly",
    "should",
}

_GITHUB_ISSUE_URL_RE = re.compile(
    r"https?://github\.com/(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/(?P<number>\d+)",
    re.IGNORECASE,
)
_GITHUB_ISSUE_QUALIFIED_RE = re.compile(
    r"(?<![\w/])(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>\d+)"
)
_GITHUB_ISSUE_SHORT_RE = re.compile(r"(?<![\w/])#(?P<number>\d+)\b")
_JIRA_REFERENCE_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,15}-\d+\b")
_ADR_REFERENCE_RE = re.compile(r"\bADR[- :]?(?P<number>\d+)\b", re.IGNORECASE)
_CONFLUENCE_REFERENCE_RE = re.compile(r"\bCONFLUENCE:(?P<number>\d+)\b", re.IGNORECASE)
_GITHUB_REMOTE_RE = re.compile(
    r"(?:github\.com[:/])(?P<repository>[^/\s]+/[^/\s]+?)(?:\.git)?$",
    re.IGNORECASE,
)
