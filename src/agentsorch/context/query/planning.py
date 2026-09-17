"""Deterministic, auditable planning of bounded context queries."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from typing import Literal

from agentsorch.context.query.translation import (
    BatchQueryTranslator,
    QueryTranslationBatch,
    QueryTranslationBatchMetrics,
    QueryTranslationOutcome,
    QueryTranslationUnavailableError,
    QueryTranslator,
)


QueryClassification = Literal[
    "direct_reference",
    "exact_identifier",
    "path",
    "architecture_concept",
    "functional_objective",
    "behavioral_constraint",
    "completion_instruction",
    "domain_concept",
    "semantic_phrase",
    "semantic_term",
    "repository_identity",
    "scope_hint",
    "product_identity",
    "generic_instruction",
]
QuerySignalType = Literal["exact", "semantic", "reference", "hint"]


@dataclass(frozen=True)
class QueryInput:
    text: str
    origin: str = "user"


@dataclass(frozen=True)
class QueryConsideration:
    value: str
    classification: QueryClassification
    selected: bool
    reason: str
    priority: int
    destination: str
    source: str = "user"
    origin: str = "user"
    section: str = "unspecified"
    signals: tuple[str, ...] = ()
    derived_from: str | None = None
    weight: float = 0.0
    protected: bool = False
    required: bool = False
    budget_decision: str = "not_evaluated"

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QuerySignal:
    """Selected, typed search intent passed unchanged to retrieval providers."""

    value: str
    type: QuerySignalType
    classification: QueryClassification
    priority: int
    weight: float
    origin: str
    source: str
    section: str
    signals: tuple[str, ...] = ()
    derived_from: str | None = None
    protected: bool = False
    required: bool = False

    @classmethod
    def from_mapping(cls, data: object) -> QuerySignal:
        if not isinstance(data, dict):
            raise ValueError("QuerySignal must be an object")
        raw_signals = data.get("signals", [])
        if not isinstance(raw_signals, list):
            raise ValueError("QuerySignal signals must be a list")
        return cls(
            value=str(data.get("value", "")),
            type=str(data.get("type", "")),  # type: ignore[arg-type]
            classification=str(data.get("classification", "")),  # type: ignore[arg-type]
            priority=int(str(data.get("priority", 0))),
            weight=float(str(data.get("weight", 0.0))),
            origin=str(data.get("origin", "")),
            source=str(data.get("source", "")),
            section=str(data.get("section", "")),
            signals=tuple(str(item) for item in raw_signals),
            derived_from=(
                str(data["derived_from"])
                if data.get("derived_from") is not None
                else None
            ),
            protected=bool(data.get("protected", False)),
            required=bool(data.get("required", False)),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "value": self.value,
            "type": self.type,
            "classification": self.classification,
            "priority": self.priority,
            "weight": self.weight,
            "origin": self.origin,
            "source": self.source,
            "section": self.section,
            "signals": list(self.signals),
            "derived_from": self.derived_from,
            "protected": self.protected,
            "required": self.required,
        }


@dataclass(frozen=True)
class QueryPlanningReport:
    schema_version: int
    limit: int
    considered: tuple[QueryConsideration, ...]
    protection: dict[str, object] = field(default_factory=dict)
    translation: QueryTranslationReport = field(
        default_factory=lambda: QueryTranslationReport(
            enabled=False,
            provider="argos",
            source_language="pt",
            target_languages=("en",),
            status="disabled",
            reason="disabled_by_configuration",
        )
    )

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "limit": self.limit,
            "considered": [item.to_mapping() for item in self.considered],
            "selected_count": sum(item.selected for item in self.considered),
            "discarded_count": sum(not item.selected for item in self.considered),
            "protection": self.protection,
        }


@dataclass(frozen=True)
class QueryTranslationPolicy:
    enabled: bool = False
    provider: str = "argos"
    source_language: str = "pt"
    target_languages: tuple[str, ...] = ("en",)
    max_workers: int = 1
    cache_enabled: bool = True
    cache_max_entries: int = 512
    warm_up: bool = False

    @classmethod
    def from_mapping(cls, data: object) -> QueryTranslationPolicy:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("query_planning.translation must be an object")
        targets = data.get("target_languages", ["en"])
        if not isinstance(targets, list):
            raise ValueError("query_planning.translation.target_languages must be a list")
        provider = str(data.get("provider", "argos")).strip()
        source_language = str(data.get("source_language", "pt")).strip()
        target_languages = tuple(str(item).strip() for item in targets if str(item).strip())
        max_workers = _bounded_int(data.get("max_workers", 1), "max_workers", minimum=1, maximum=4)
        cache = data.get("cache", {})
        if not isinstance(cache, dict):
            raise ValueError("query_planning.translation.cache must be an object")
        cache_max_entries = _bounded_int(
            cache.get("max_entries", 512),
            "cache.max_entries",
            minimum=1,
            maximum=100_000,
        )
        if not provider:
            raise ValueError("query_planning.translation.provider must not be empty")
        if not source_language:
            raise ValueError("query_planning.translation.source_language must not be empty")
        if not target_languages:
            raise ValueError("query_planning.translation.target_languages must not be empty")
        return cls(
            enabled=bool(data.get("enabled", False)),
            provider=provider,
            source_language=source_language,
            target_languages=target_languages,
            max_workers=max_workers,
            cache_enabled=bool(cache.get("enabled", True)),
            cache_max_entries=cache_max_entries,
            warm_up=bool(data.get("warm_up", False)),
        )


@dataclass(frozen=True)
class QueryIdentifierBudgetPolicy:
    """Bounded slots that prevent identifier intent from being crowded out."""

    max_structural_signals: int = 8
    max_exact_identifiers: int = 4
    max_derived_concepts: int = 6
    max_concepts_per_identifier: int = 2

    @classmethod
    def from_mapping(cls, data: object) -> QueryIdentifierBudgetPolicy:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("query_planning.identifier_budget must be an object")
        return cls(
            max_structural_signals=_bounded_planning_int(
                data.get("max_structural_signals", 8),
                "identifier_budget.max_structural_signals",
                minimum=1,
                maximum=64,
            ),
            max_exact_identifiers=_bounded_planning_int(
                data.get("max_exact_identifiers", 4),
                "identifier_budget.max_exact_identifiers",
                minimum=1,
                maximum=32,
            ),
            max_derived_concepts=_bounded_planning_int(
                data.get("max_derived_concepts", 6),
                "identifier_budget.max_derived_concepts",
                minimum=0,
                maximum=64,
            ),
            max_concepts_per_identifier=_bounded_planning_int(
                data.get("max_concepts_per_identifier", 2),
                "identifier_budget.max_concepts_per_identifier",
                minimum=1,
                maximum=8,
            ),
        )


@dataclass(frozen=True)
class QueryPlanningPolicy:
    translation: QueryTranslationPolicy = QueryTranslationPolicy()
    identifier_budget: QueryIdentifierBudgetPolicy = QueryIdentifierBudgetPolicy()

    @classmethod
    def from_mapping(cls, data: object) -> QueryPlanningPolicy:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("query_planning must be an object")
        return cls(
            translation=QueryTranslationPolicy.from_mapping(data.get("translation")),
            identifier_budget=QueryIdentifierBudgetPolicy.from_mapping(
                data.get("identifier_budget")
            ),
        )


@dataclass(frozen=True)
class QueryTranslationExpansion:
    source_term: str
    translated_term: str
    target_language: str
    selected: bool
    reason: str

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueryTranslationFailure:
    source_term: str
    target_language: str
    reason: str

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueryTranslationReport:
    enabled: bool
    provider: str
    source_language: str
    target_languages: tuple[str, ...]
    status: str
    considered_terms: tuple[str, ...] = ()
    expansions: tuple[QueryTranslationExpansion, ...] = ()
    failures: tuple[QueryTranslationFailure, ...] = ()
    reason: str | None = None
    runtime: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "provider": self.provider,
            "source_language": self.source_language,
            "target_languages": list(self.target_languages),
            "status": self.status,
            "considered_terms": list(self.considered_terms),
            "expansions": [item.to_mapping() for item in self.expansions],
            "failures": [item.to_mapping() for item in self.failures],
            "runtime": self.runtime,
            **({"reason": self.reason} if self.reason else {}),
        }


@dataclass(frozen=True)
class PlannedQueryTerms:
    exact_terms: tuple[str, ...]
    semantic_terms: tuple[str, ...]
    hints: tuple[str, ...]
    signals: tuple[QuerySignal, ...]
    report: QueryPlanningReport


@dataclass(frozen=True)
class _Candidate:
    value: str
    classification: QueryClassification
    priority: int
    destination: str
    reason: str = "high_information"
    source: str = "user"
    origin: str = "user"
    section: str = "unspecified"
    signals: tuple[str, ...] = ()
    derived_from: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return self.destination, self.value.casefold()


@dataclass(frozen=True)
class _SegmentToken:
    value: str
    normalized: str
    informative: bool
    boundary: bool = False


_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ./-]*")
_PATH_RE = re.compile(r"(?:^|[\s`'\"])([\w.-]+(?:/[\w.*{}-]+)+)")
_URL_RE = re.compile(r"(?:https?|github)://[^\s`'\"]+")
_CAMEL_RE = re.compile(r"[a-z0-9][A-Z]")
_PASCAL_RE = re.compile(r"^[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+$")

_GENERIC_INSTRUCTIONS = {
    "add",
    "altere",
    "alterar",
    "change",
    "changing",
    "conforme",
    "consultar",
    "create",
    "criar",
    "deve",
    "devem",
    "do",
    "ensure",
    "faça",
    "fazer",
    "following",
    "garanta",
    "get",
    "implementar",
    "implemente",
    "implement",
    "implementation",
    "identifier",
    "inform",
    "informe",
    "melhore",
    "melhorar",
    "must",
    "need",
    "needs",
    "please",
    "precisa",
    "precisam",
    "preserve",
    "preservar",
    "execute",
    "executar",
    "existentes",
    "seguindo",
    "should",
    "update",
    "use",
    "using",
    "via",
    "tardio",
}

_FUNCTION_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "com",
    "como",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "for",
    "from",
    "in",
    "já",
    "no",
    "nos",
    "of",
    "on",
    "or",
    "para",
    "pelo",
    "pela",
    "por",
    "que",
    "sem",
    "the",
    "to",
    "um",
    "uma",
    "with",
    "without",
    "o",
    "os",
    "ao",
    "aos",
    "nem",
    "nor",
}

_ARCHITECTURE_WORDS = {
    "architecture",
    "architectural",
    "arquitetura",
    "arquitetural",
    "arquiteturais",
    "authority",
    "canonical",
    "contract",
    "contrato",
    "contratos",
    "dependency",
    "dependencies",
    "dependência",
    "interface",
    "provenance",
    "projection",
    "provider",
    "resolver",
    "transport",
}

_PHRASE_BOUNDARIES = {"and", "e", "nem", "nor", "or", "ou"}

# High-confidence repository scope is intentionally narrow. Ambiguous terms are
# demoted only when adjacent structure makes their scope meaning explicit.
_HIGH_CONFIDENCE_SCOPE_TERMS = {
    "codebase",
    "repository",
    "repositório",
}
_CONTEXTUAL_SCOPE_TERMS = {"project", "projeto"}


def _identity_keys(values: Iterable[str]) -> set[str]:
    keys: set[str] = set()
    for raw in values:
        value = raw.strip()
        if not value:
            continue
        keys.add(value.casefold())
        for component in re.split(r"[/_.-]+", value):
            if len(component) >= 3:
                keys.add(component.casefold())
    return keys


def _anchor_paragraphs(paragraphs: tuple[str, ...], identities: set[str]) -> set[int]:
    result: set[int] = set()
    for index, paragraph in enumerate(paragraphs):
        if any(
            _is_identifier(token.strip("./-"))
            and token.strip("./-").casefold() not in identities
            for token in _TOKEN_RE.findall(paragraph)
        ):
            result.add(index)
    return result


def _anchor_proximity(paragraph_index: int, anchors: set[int]) -> int | None:
    return min((abs(paragraph_index - anchor) for anchor in anchors), default=None)


def _section_for(
    origin: str,
    paragraph: str,
    *,
    paragraph_index: int,
    paragraph_count: int,
) -> str:
    if origin in {"demand_intent", "demand_target"}:
        return "functional_objective"
    if origin == "demand_constraint":
        return "behavioral_constraint"
    if origin.startswith("state_"):
        return "state_context"
    words = [item.casefold() for item in _TOKEN_RE.findall(paragraph)]
    generic_ratio = (
        sum(item in _GENERIC_INSTRUCTIONS for item in words) / len(words) if words else 0.0
    )
    if paragraph_index == 0:
        return "functional_objective"
    if paragraph_index == 1:
        return "domain_behavior"
    if paragraph_index >= max(2, paragraph_count - 2) and generic_ratio >= 0.12:
        return "completion_instruction"
    if any(item in _ARCHITECTURE_WORDS for item in words):
        return "architecture_constraint"
    return "behavioral_constraint"


def _offer_clause_candidates(
    clause: str,
    *,
    offer: Callable[[_Candidate], None],
    discarded: dict[tuple[str, str], _Candidate],
    identities: set[str],
    domains: set[str],
    semantic_source: str,
    origin: str,
    section: str,
    proximity: int | None,
) -> None:
    tokens: list[_SegmentToken] = []
    raw_tokens = _TOKEN_RE.findall(clause)
    for token_index, raw in enumerate(raw_tokens):
        cleaned = raw.strip("./-")
        if not cleaned:
            continue
        normalized = cleaned.casefold()
        if normalized in identities:
            offer(
                _Candidate(
                    cleaned,
                    "repository_identity",
                    52,
                    "hint",
                    "identity_is_scope_hint",
                    "repository_identity",
                    origin,
                    section,
                    ("repository_identity",),
                )
            )
            tokens.append(_SegmentToken(cleaned, normalized, False, True))
            continue
        scope_values = _scope_hint_values(raw_tokens, token_index)
        if scope_values:
            for scope_value in scope_values:
                offer(
                    _Candidate(
                        scope_value,
                        "scope_hint",
                        30,
                        "hint",
                        "generic_repository_scope",
                        "scope_hint",
                        origin,
                        section,
                        ("repository_scope", "low_information"),
                    )
                )
            tokens.append(_SegmentToken(cleaned, normalized, False, True))
            continue
        if _is_path(raw):
            offer(
                _Candidate(
                    raw,
                    "path",
                    94,
                    "exact",
                    "path_preserved",
                    origin=origin,
                    section="exact_reference",
                    signals=("explicit_path",),
                )
            )
            tokens.append(_SegmentToken(cleaned, normalized, False, True))
            continue
        if _is_identifier(cleaned):
            offer(
                _Candidate(
                    cleaned,
                    "exact_identifier",
                    96,
                    "exact",
                    "identifier_preserved",
                    origin=origin,
                    section="exact_reference",
                    signals=("explicit_identifier",),
                )
            )
            for part in _identifier_parts(cleaned):
                identifier_classification: QueryClassification = (
                    "domain_concept" if part.casefold() in domains else "semantic_term"
                )
                offer(
                    _Candidate(
                        part,
                        identifier_classification,
                        78 if identifier_classification == "domain_concept" else 72,
                        "semantic",
                        "identifier_concept",
                        "identifier_derived",
                        origin,
                        section,
                        ("identifier_derived",),
                        cleaned,
                    )
                )
            tokens.append(_SegmentToken(cleaned, normalized, False, True))
            continue
        if normalized in _GENERIC_INSTRUCTIONS:
            discarded.setdefault(
                ("discarded", normalized),
                _Candidate(
                    cleaned,
                    "generic_instruction",
                    0,
                    "discarded",
                    "low_information",
                    origin=origin,
                    section=section,
                    signals=("generic_instruction",),
                ),
            )
            tokens.append(_SegmentToken(cleaned, normalized, False, True))
            continue
        if normalized in _FUNCTION_WORDS:
            tokens.append(
                _SegmentToken(
                    cleaned,
                    normalized,
                    False,
                    normalized in _PHRASE_BOUNDARIES,
                )
            )
            continue

        if normalized in _ARCHITECTURE_WORDS:
            classification: QueryClassification = "architecture_concept"
        elif normalized in domains or section == "domain_behavior":
            classification = "domain_concept"
        elif section == "completion_instruction":
            classification = "completion_instruction"
        elif section in {"behavioral_constraint", "architecture_constraint"}:
            classification = "behavioral_constraint"
        else:
            classification = "semantic_term"
        signals = _importance_signals(section, proximity, phrase=False)
        offer(
            _Candidate(
                cleaned,
                classification,
                _semantic_priority(classification, section, proximity, phrase=False),
                "semantic",
                source=semantic_source,
                origin=origin,
                section=section,
                signals=signals,
            )
        )
        tokens.append(_SegmentToken(cleaned, normalized, True))

    for group in _token_groups(tokens):
        for start in range(len(group)):
            if not group[start].informative:
                continue
            informative_count = 0
            for end in range(start, min(len(group), start + 5)):
                if group[end].informative:
                    informative_count += 1
                if informative_count < 2 or not group[end].informative:
                    continue
                if informative_count > 3:
                    break
                phrase_tokens = group[start : end + 1]
                phrase = " ".join(item.value for item in phrase_tokens)
                informative_words = {
                    item.normalized for item in phrase_tokens if item.informative
                }
                if informative_words & _ARCHITECTURE_WORDS:
                    classification = "architecture_concept"
                elif informative_words & domains or section == "domain_behavior":
                    classification = "domain_concept"
                elif section == "functional_objective":
                    classification = "functional_objective"
                elif section == "completion_instruction":
                    classification = "completion_instruction"
                else:
                    classification = "behavioral_constraint"
                signals = _importance_signals(section, proximity, phrase=True)
                priority = _semantic_priority(
                    classification,
                    section,
                    proximity,
                    phrase=True,
                ) + max(0, 5 - len(phrase_tokens))
                offer(
                    _Candidate(
                        phrase,
                        classification,
                        min(95, priority),
                        "semantic",
                        source=semantic_source,
                        origin=origin,
                        section=section,
                        signals=signals,
                    )
                )


def _token_groups(tokens: list[_SegmentToken]) -> tuple[tuple[_SegmentToken, ...], ...]:
    groups: list[tuple[_SegmentToken, ...]] = []
    current: list[_SegmentToken] = []
    for token in tokens:
        if token.boundary:
            if current:
                groups.append(tuple(current))
                current = []
            continue
        current.append(token)
    if current:
        groups.append(tuple(current))
    return tuple(groups)


def _scope_hint_values(raw_tokens: list[str], token_index: int) -> tuple[str, ...]:
    components = tuple(
        item for item in re.split(r"[/_.-]+", raw_tokens[token_index]) if item
    )
    normalized = {item.casefold() for item in components}
    high_confidence = normalized & _HIGH_CONFIDENCE_SCOPE_TERMS
    contextual = normalized & _CONTEXTUAL_SCOPE_TERMS
    adjacent_high_confidence: set[str] = set()
    for adjacent_index in (token_index - 1, token_index + 1):
        if not 0 <= adjacent_index < len(raw_tokens):
            continue
        adjacent_high_confidence.update(
            item.casefold()
            for item in re.split(r"[/_.-]+", raw_tokens[adjacent_index])
            if item
        )
    contextual_scope = contextual if (
        high_confidence
        or adjacent_high_confidence.intersection(_HIGH_CONFIDENCE_SCOPE_TERMS)
    ) else set()
    selected = high_confidence | contextual_scope
    return tuple(item for item in components if item.casefold() in selected)


def _is_repository_scope_compound(value: str) -> bool:
    components = {
        item.casefold() for item in re.split(r"[/_.-]+", value) if item
    }
    allowed = _HIGH_CONFIDENCE_SCOPE_TERMS | _CONTEXTUAL_SCOPE_TERMS
    return (
        len(components) > 1
        and components <= allowed
        and bool(components & _HIGH_CONFIDENCE_SCOPE_TERMS)
    )


def _semantic_priority(
    classification: QueryClassification,
    section: str,
    proximity: int | None,
    *,
    phrase: bool,
) -> int:
    if phrase:
        base = {
            "functional_objective": 82,
            "domain_concept": 82,
            "architecture_concept": 76,
            "behavioral_constraint": 68,
            "completion_instruction": 42,
        }.get(classification, 76)
    else:
        base = {
            "domain_concept": 70,
            "architecture_concept": 68,
            "behavioral_constraint": 54,
            "completion_instruction": 30,
        }.get(classification, 56)
    section_boost = {
        "functional_objective": 8,
        "domain_behavior": 7,
        "state_context": 4,
        "architecture_constraint": 0,
        "behavioral_constraint": -2,
        "completion_instruction": -12,
    }.get(section, 0)
    proximity_boost = 5 if proximity == 0 else 3 if proximity == 1 else 0
    return min(92, base + section_boost + proximity_boost)


def _importance_signals(
    section: str,
    proximity: int | None,
    *,
    phrase: bool,
) -> tuple[str, ...]:
    signals = [section]
    if phrase:
        signals.append("multiword_concept")
    if proximity == 0:
        signals.append("same_paragraph_as_identifier")
    elif proximity == 1:
        signals.append("adjacent_to_identifier")
    return tuple(signals)


def plan_query_terms(
    values: Iterable[str | QueryInput],
    *,
    limit: int,
    repository_identity_terms: Iterable[str] = (),
    domain_terms: Iterable[str] = (),
    aliases: dict[str, tuple[str, ...]] | None = None,
    hints: Iterable[str] = (),
    direct_references: Iterable[str] = (),
    identifier_budget: QueryIdentifierBudgetPolicy | None = None,
    translation: QueryTranslationPolicy | None = None,
    translator: QueryTranslator | None = None,
) -> PlannedQueryTerms:
    """Rank query information by retrieval value instead of encounter position."""

    if limit <= 0:
        raise ValueError("query term limit must be positive")
    identifier_budget = identifier_budget or QueryIdentifierBudgetPolicy()
    translation = translation or QueryTranslationPolicy()
    identity_values = tuple(item for item in repository_identity_terms if item.strip())
    normalized_inputs = tuple(
        value if isinstance(value, QueryInput) else QueryInput(str(value)) for value in values
    )
    hint_values = tuple(item for item in hints if item and item.strip())
    hint_keys = {item.casefold() for item in hint_values}
    identities = _identity_keys(identity_values)
    domains = {item.casefold() for item in domain_terms if item.strip()}
    candidates: dict[tuple[str, str], _Candidate] = {}
    discarded: dict[tuple[str, str], _Candidate] = {}

    def offer(candidate: _Candidate) -> None:
        current = candidates.get(candidate.key)
        candidates[candidate.key] = (
            candidate if current is None else _merge_candidate_provenance(current, candidate)
        )

    for reference in direct_references:
        offer(_Candidate(reference, "direct_reference", 100, "reference", "explicit_reference"))
    for identity in identity_values:
        if identity.strip():
            offer(
                _Candidate(
                    identity,
                    "repository_identity",
                    52,
                    "hint",
                    "identity_is_scope_hint",
                )
            )

    for query_input in normalized_inputs:
        text = query_input.text.strip()
        if not text:
            continue
        semantic_source = (
            "product_hint"
            if query_input.origin == "demand_target" or text.casefold() in hint_keys
            else "user"
        )
        semantic_text = _URL_RE.sub(" ", text)
        for match in _PATH_RE.finditer(text):
            path = match.group(1).strip(".,:;)")
            if _is_repository_scope_compound(path):
                continue
            offer(
                _Candidate(
                    path,
                    "path",
                    94,
                    "exact",
                    "path_preserved",
                    origin=query_input.origin,
                    section="exact_reference",
                    signals=("explicit_path",),
                )
            )
            semantic_text = semantic_text.replace(match.group(1), " ")
        paragraphs = tuple(
            item.strip() for item in re.split(r"\n\s*\n", semantic_text) if item.strip()
        )
        anchor_paragraphs = _anchor_paragraphs(paragraphs, identities)
        for paragraph_index, paragraph in enumerate(paragraphs):
            section = _section_for(
                query_input.origin,
                paragraph,
                paragraph_index=paragraph_index,
                paragraph_count=len(paragraphs),
            )
            proximity = _anchor_proximity(paragraph_index, anchor_paragraphs)
            for clause in re.split(r"[,;.!?\n]+", paragraph):
                _offer_clause_candidates(
                    clause,
                    offer=offer,
                    discarded=discarded,
                    identities=identities,
                    domains=domains,
                    semantic_source=semantic_source,
                    origin=query_input.origin,
                    section=section,
                    proximity=proximity,
                )

    for raw, raw_aliases in sorted((aliases or {}).items()):
        if ("semantic", raw.casefold()) not in candidates:
            continue
        for alias in raw_aliases:
            offer(
                _Candidate(
                    alias,
                    "domain_concept",
                    70,
                    "semantic",
                    "repository_alias",
                    "repository_alias",
                    origin="repository_knowledge",
                    section="repository_alias",
                    signals=("repository_alias",),
                    derived_from=raw,
                )
            )

    translatable = sorted(
        (
            item
            for item in candidates.values()
            if item.destination == "semantic"
            and item.source == "user"
            and item.classification != "completion_instruction"
            and _is_translatable_semantic(item.value)
        ),
        key=_candidate_order,
    )[:limit]
    translation_attempts: list[tuple[str, str, str, bool]] = []
    translation_failures: list[QueryTranslationFailure] = []
    translation_runtime: dict[str, object] = {}
    identifier_concepts = {
        item.value.casefold()
        for item in candidates.values()
        if item.source == "identifier_derived"
    }
    unavailable_reason: str | None = None
    if translation.enabled and translator is None:
        unavailable_reason = "provider_unavailable"
    elif translation.enabled and translator is not None:
        runtime_by_target: dict[str, dict[str, object]] = {}
        for target_language in translation.target_languages:
            batch = _translate_many(
                translator,
                tuple(candidate.value for candidate in translatable),
                source_language=translation.source_language,
                target_language=target_language,
                policy=translation,
            )
            runtime_by_target[target_language] = batch.metrics.to_mapping()
            for candidate, outcome in zip(translatable, batch.outcomes, strict=True):
                if outcome.error is not None:
                    reason = (
                        outcome.error.reason
                        if isinstance(outcome.error, QueryTranslationUnavailableError)
                        else "translation_failed"
                    )
                    if isinstance(outcome.error, QueryTranslationUnavailableError):
                        unavailable_reason = reason
                    translation_failures.append(
                        QueryTranslationFailure(candidate.value, target_language, reason)
                    )
                    continue
                translated = (outcome.translated_text or "").strip()
                if not translated or translated.casefold() == candidate.value.casefold():
                    continue
                key = ("semantic", translated.casefold())
                added = key not in candidates
                translated_words = {
                    item.casefold() for item in _TOKEN_RE.findall(translated)
                }
                identifier_aligned = bool(translated_words & identifier_concepts)
                translation_attempts.append(
                    (candidate.value, translated, target_language, added)
                )
                offer(
                    _Candidate(
                        translated,
                        candidate.classification,
                        max(48, candidate.priority - 10 + (8 if identifier_aligned else 0)),
                        "semantic",
                        "translation_expansion",
                        "translation_expansion",
                        candidate.origin,
                        candidate.section,
                        (
                            *candidate.signals,
                            "translation_expansion",
                            *(("identifier_alignment",) if identifier_aligned else ()),
                        ),
                        candidate.value,
                    )
                )
        translation_runtime = (
            next(iter(runtime_by_target.values()))
            if len(runtime_by_target) == 1
            else {"targets": runtime_by_target}
        )

    for value in hint_values:
        if value and value.casefold() not in identities:
            offer(_Candidate(value, "product_identity", 45, "hint", "scope_hint"))

    lexical = sorted(
        (item for item in candidates.values() if item.destination in {"exact", "semantic"}),
        key=_candidate_order,
    )
    chosen, protections = _bounded_lexical_selection(
        lexical,
        limit=limit,
        identifier_budget=identifier_budget,
        translation_enabled=translation.enabled,
        translation_attempts=translation_attempts,
    )
    selected_keys = {item.key for item in chosen}
    selected_hints = sorted(
        (item for item in candidates.values() if item.destination == "hint"),
        key=_candidate_order,
    )
    selected_references = sorted(
        (item for item in candidates.values() if item.destination == "reference"),
        key=_candidate_order,
    )
    selected_keys.update(item.key for item in selected_hints)
    selected_keys.update(item.key for item in selected_references)

    considered: list[QueryConsideration] = []
    for item in sorted([*candidates.values(), *discarded.values()], key=_candidate_order):
        selected = item.key in selected_keys
        protection_reason = protections.get(item.key)
        if item.destination == "discarded":
            budget_decision = "discarded_low_information"
        elif protection_reason:
            budget_decision = protection_reason
        elif selected and item.destination in {"hint", "reference"}:
            budget_decision = "selected_outside_lexical_budget"
        elif selected:
            budget_decision = "selected_by_priority"
        else:
            budget_decision = "query_budget_exhausted"
        reason = (
            protection_reason
            if protection_reason
            else item.reason
            if selected or item.destination == "discarded"
            else "query_budget_exhausted"
        )
        protected = protection_reason is not None
        required = protected and item.classification == "exact_identifier"
        semantic_signals = (
            tuple(dict.fromkeys((*item.signals, "budget_protected")))
            if protected
            else item.signals
        )
        considered.append(
            QueryConsideration(
                value=item.value,
                classification=item.classification,
                selected=selected,
                reason=reason,
                priority=item.priority,
                destination=item.destination,
                source=item.source,
                origin=item.origin,
                section=item.section,
                signals=semantic_signals,
                derived_from=item.derived_from,
                weight=_priority_weight(item.priority),
                protected=protected,
                required=required,
                budget_decision=budget_decision,
            )
        )
    expansions = tuple(
        QueryTranslationExpansion(
            source_term=source_term,
            translated_term=translated_term,
            target_language=target_language,
            selected=("semantic", translated_term.casefold()) in selected_keys,
            reason=(
                "deduplicated"
                if not added
                else "selected"
                if ("semantic", translated_term.casefold()) in selected_keys
                else "lower_priority"
            ),
        )
        for source_term, translated_term, target_language, added in translation_attempts
    )
    translation_report = _translation_report(
        policy=translation,
        considered_terms=tuple(item.value for item in translatable),
        expansions=expansions,
        failures=tuple(translation_failures),
        unavailable_reason=unavailable_reason,
        runtime=translation_runtime,
    )
    selected_candidates = sorted(
        [*chosen, *selected_hints, *selected_references], key=_candidate_order
    )
    query_signals = tuple(
        QuerySignal(
            value=item.value,
            type=item.destination,  # type: ignore[arg-type]
            classification=item.classification,
            priority=item.priority,
            weight=_priority_weight(item.priority),
            origin=item.origin,
            source=item.source,
            section=item.section,
            signals=(
                tuple(dict.fromkeys((*item.signals, "budget_protected")))
                if item.key in protections
                else item.signals
            ),
            derived_from=item.derived_from,
            protected=item.key in protections,
            required=(
                item.key in protections and item.classification == "exact_identifier"
            ),
        )
        for item in selected_candidates
    )
    return PlannedQueryTerms(
        exact_terms=tuple(item.value for item in chosen if item.destination == "exact"),
        semantic_terms=tuple(item.value for item in chosen if item.destination == "semantic"),
        hints=tuple(item.value for item in selected_hints),
        signals=query_signals,
        report=QueryPlanningReport(
            schema_version=1,
            limit=limit,
            considered=tuple(considered),
            protection={
                "strategy": "structural_then_bounded_identifier_slots",
                "max_structural_signals": identifier_budget.max_structural_signals,
                "max_exact_identifiers": identifier_budget.max_exact_identifiers,
                "max_derived_concepts": identifier_budget.max_derived_concepts,
                "max_concepts_per_identifier": (
                    identifier_budget.max_concepts_per_identifier
                ),
                "protected_count": len(protections),
                "protected_exact_identifiers": sum(
                    reason == "protected_exact_identifier_slot"
                    for reason in protections.values()
                ),
                "protected_explicit_paths": sum(
                    reason == "protected_explicit_path_slot"
                    for reason in protections.values()
                ),
                "protected_identifier_concepts": sum(
                    reason == "protected_identifier_concept_slot"
                    for reason in protections.values()
                ),
            },
            translation=translation_report,
        ),
    )


def _translate_many(
    translator: QueryTranslator,
    texts: tuple[str, ...],
    *,
    source_language: str,
    target_language: str,
    policy: QueryTranslationPolicy,
) -> QueryTranslationBatch:
    if isinstance(translator, BatchQueryTranslator):
        return translator.translate_many(
            texts,
            source_language=source_language,
            target_language=target_language,
            max_workers=policy.max_workers,
            cache_enabled=policy.cache_enabled,
            cache_max_entries=policy.cache_max_entries,
            warm_up=policy.warm_up,
        )

    started = time.monotonic()

    def execute(text: str) -> QueryTranslationOutcome:
        try:
            translated = translator.translate(
                text,
                source_language=source_language,
                target_language=target_language,
            )
        except Exception as exc:  # noqa: BLE001 - planner translation is fail-open
            return QueryTranslationOutcome(text, error=exc)
        return QueryTranslationOutcome(text, translated_text=translated)

    workers = min(policy.max_workers, len(texts))
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="query-translation") as pool:
            outcomes = tuple(pool.map(execute, texts))
    else:
        outcomes = tuple(execute(text) for text in texts)
    return QueryTranslationBatch(
        outcomes=outcomes,
        metrics=QueryTranslationBatchMetrics(
            terms_requested=len(texts),
            unique_terms=len(set(texts)),
            cache_hits=0,
            cache_misses=len(set(texts)),
            session_cache_hit=False,
            max_workers=policy.max_workers,
            parallel_execution=workers > 1,
            warm_up_performed=False,
            duration_ms=int((time.monotonic() - started) * 1000),
        ),
    )


def _candidate_order(candidate: _Candidate) -> tuple[int, int, str, str]:
    return (-candidate.priority, -len(candidate.value), candidate.value.casefold(), candidate.destination)


def _merge_candidate_provenance(
    current: _Candidate,
    offered: _Candidate,
) -> _Candidate:
    """Merge relevance without allowing incidental text to erase structural intent."""

    dominant, secondary = sorted(
        (current, offered),
        key=lambda item: (_candidate_provenance_order(item), _candidate_order(item)),
    )
    signals = tuple(
        dict.fromkeys(
            (
                *dominant.signals,
                *secondary.signals,
                f"also_from_{secondary.source}",
            )
        )
    )
    return replace(
        dominant,
        priority=max(current.priority, offered.priority),
        signals=signals,
    )


def _candidate_provenance_order(candidate: _Candidate) -> tuple[int, int]:
    if candidate.source == "identifier_derived":
        return 0, 0
    if candidate.classification in {"exact_identifier", "path", "direct_reference"}:
        return 1, 0
    if candidate.source == "user":
        return 1, 1
    if candidate.source in {"repository_alias", "repository_knowledge"}:
        return 2, 0
    if candidate.source == "translation_expansion":
        return 3, 0
    return 2, 1


def _bounded_lexical_selection(
    lexical: list[_Candidate],
    *,
    limit: int,
    identifier_budget: QueryIdentifierBudgetPolicy,
    translation_enabled: bool,
    translation_attempts: list[tuple[str, str, str, bool]],
) -> tuple[list[_Candidate], dict[tuple[str, str], str]]:
    non_translation = [item for item in lexical if item.source != "translation_expansion"]
    protected, protections = _protected_query_slots(
        non_translation,
        limit=limit,
        policy=identifier_budget,
    )
    chosen = list(protected)
    chosen_keys = {item.key for item in chosen}
    for item in non_translation:
        if len(chosen) >= limit:
            break
        if item.key not in chosen_keys:
            chosen.append(item)
            chosen_keys.add(item.key)
    if not translation_enabled or not translation_attempts:
        return sorted(chosen, key=_candidate_order), protections

    by_key = {item.key: item for item in lexical}
    translation_sources: dict[tuple[str, str], tuple[str, str]] = {}
    for source_term, translated_term, _, added in translation_attempts:
        if added:
            translation_sources.setdefault(
                ("semantic", translated_term.casefold()),
                ("semantic", source_term.casefold()),
            )
    translation_candidates = sorted(
        (
            by_key[key]
            for key in translation_sources
            if key in by_key and by_key[key].source == "translation_expansion"
        ),
        key=_candidate_order,
    )
    quota = max(1, limit // 4)
    selected_translation_count = 0
    protected_sources: set[tuple[str, str]] = set()
    for translation_candidate in translation_candidates:
        if selected_translation_count >= quota:
            break
        chosen_keys = {item.key for item in chosen}
        source_key = translation_sources[translation_candidate.key]
        if source_key not in chosen_keys or translation_candidate.key in chosen_keys:
            continue
        protected_sources.add(source_key)
        if len(chosen) < limit:
            chosen.append(translation_candidate)
            selected_translation_count += 1
            continue
        replacement_index = next(
            (
                index
                for index in range(len(chosen) - 1, -1, -1)
                if chosen[index].source == "user"
                and chosen[index].destination == "semantic"
                and chosen[index].key not in protected_sources
                and chosen[index].key not in protections
            ),
            None,
        )
        if replacement_index is None:
            continue
        else:
            chosen[replacement_index] = translation_candidate
        selected_translation_count += 1
    return sorted(chosen, key=_candidate_order), protections


def _protected_query_slots(
    lexical: list[_Candidate],
    *,
    limit: int,
    policy: QueryIdentifierBudgetPolicy,
) -> tuple[list[_Candidate], dict[tuple[str, str], str]]:
    """Reserve structural signals, then bounded identifier-derived concepts."""

    identifiers = [
        item for item in lexical if item.classification == "exact_identifier"
    ]
    exact_slot_limit = min(
        policy.max_exact_identifiers,
        len(identifiers),
    )
    protected_identifiers = identifiers[:exact_slot_limit]
    protected_identifier_keys = {item.key for item in protected_identifiers}
    structural = sorted(
        (
            item
            for item in lexical
            if item.key in protected_identifier_keys or item.classification == "path"
        ),
        key=_candidate_order,
    )[: min(limit, policy.max_structural_signals)]
    protected = list(structural)
    protections = {
        item.key: (
            "protected_exact_identifier_slot"
            if item.classification == "exact_identifier"
            else "protected_explicit_path_slot"
        )
        for item in structural
    }
    protected_identifiers = [
        item for item in protected_identifiers if item.key in protections
    ]

    remaining_slots = limit - len(protected)
    concept_slot_limit = min(policy.max_derived_concepts, remaining_slots)
    if concept_slot_limit <= 0:
        return protected, protections

    concepts_by_identifier: dict[str, list[_Candidate]] = {}
    for item in lexical:
        if item.source != "identifier_derived" or not item.derived_from:
            continue
        concepts_by_identifier.setdefault(item.derived_from.casefold(), []).append(item)
    for concepts in concepts_by_identifier.values():
        concepts.sort(key=_candidate_order)

    selected_per_identifier: dict[str, int] = {}
    while concept_slot_limit > 0:
        made_progress = False
        for identifier in protected_identifiers:
            identifier_key = identifier.value.casefold()
            selected_count = selected_per_identifier.get(identifier_key, 0)
            if selected_count >= policy.max_concepts_per_identifier:
                continue
            concepts = concepts_by_identifier.get(identifier_key, [])
            if selected_count >= len(concepts):
                continue
            concept = concepts[selected_count]
            selected_per_identifier[identifier_key] = selected_count + 1
            if concept.key in protections:
                continue
            protected.append(concept)
            protections[concept.key] = "protected_identifier_concept_slot"
            concept_slot_limit -= 1
            made_progress = True
            if concept_slot_limit == 0:
                break
        if not made_progress:
            break
    return protected, protections


def _priority_weight(priority: int) -> float:
    return round(min(100, max(0, priority)) / 100, 2)


def _spans_overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    return first[0] < second[1] and second[0] < first[1]


def _is_path(value: str) -> bool:
    return "/" in value and not value.startswith(("http://", "https://", "github://"))


def _is_identifier(value: str) -> bool:
    return "_" in value or bool(_CAMEL_RE.search(value)) or bool(_PASCAL_RE.match(value))


def _is_translatable_semantic(value: str) -> bool:
    return not (
        _is_identifier(value)
        or _is_path(value)
        or value.startswith(("http://", "https://", "github://", "#"))
        or any(character in value for character in ("/", "\\", "@"))
    )


def _translation_report(
    *,
    policy: QueryTranslationPolicy,
    considered_terms: tuple[str, ...],
    expansions: tuple[QueryTranslationExpansion, ...],
    failures: tuple[QueryTranslationFailure, ...],
    unavailable_reason: str | None,
    runtime: dict[str, object],
) -> QueryTranslationReport:
    selected_expansions = tuple(item for item in expansions if item.selected)
    if not policy.enabled:
        status, reason = "disabled", "disabled_by_configuration"
    elif unavailable_reason and selected_expansions:
        status, reason = "partial", unavailable_reason
    elif unavailable_reason:
        status, reason = "unavailable", unavailable_reason
    elif failures and selected_expansions:
        status, reason = "partial", "translation_failed"
    elif failures:
        status, reason = "failed", "translation_failed"
    elif selected_expansions:
        status, reason = "applied", None
    elif expansions:
        status, reason = "no_expansion", "bounded_by_query_limit"
    else:
        status, reason = "no_expansion", "no_distinct_translation"
    return QueryTranslationReport(
        enabled=policy.enabled,
        provider=policy.provider,
        source_language=policy.source_language,
        target_languages=policy.target_languages,
        status=status,
        considered_terms=considered_terms if policy.enabled else (),
        expansions=expansions,
        failures=failures,
        reason=reason,
        runtime=runtime,
    )


def _bounded_int(
    value: object,
    name: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if isinstance(value, bool):
        raise ValueError(f"query_planning.translation.{name} must be an integer")
    try:
        parsed = int(str(value))
    except ValueError as exc:
        raise ValueError(
            f"query_planning.translation.{name} must be an integer"
        ) from exc
    if not minimum <= parsed <= maximum:
        raise ValueError(
            f"query_planning.translation.{name} must be between {minimum} and {maximum}"
        )
    return parsed


def _bounded_planning_int(
    value: object,
    name: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if isinstance(value, bool):
        raise ValueError(f"query_planning.{name} must be an integer")
    try:
        parsed = int(str(value))
    except ValueError as exc:
        raise ValueError(f"query_planning.{name} must be an integer") from exc
    if not minimum <= parsed <= maximum:
        raise ValueError(
            f"query_planning.{name} must be between {minimum} and {maximum}"
        )
    return parsed


def _identifier_parts(value: str) -> list[str]:
    normalized = re.sub(r"[_./-]+", " ", value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", normalized)
    return [
        part
        for part in normalized.split()
        if len(part) >= 3
        and part.casefold() not in _FUNCTION_WORDS
        and part.casefold() not in _GENERIC_INSTRUCTIONS
    ]


def _unique_casefold(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result
