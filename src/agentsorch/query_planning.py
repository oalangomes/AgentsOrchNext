"""Deterministic, auditable planning of bounded context queries."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Literal

from agentsorch.query_translation import QueryTranslationUnavailableError, QueryTranslator


QueryClassification = Literal[
    "direct_reference",
    "exact_identifier",
    "path",
    "architecture_concept",
    "domain_concept",
    "semantic_phrase",
    "semantic_term",
    "repository_identity",
    "product_identity",
    "generic_instruction",
]


@dataclass(frozen=True)
class QueryConsideration:
    value: str
    classification: QueryClassification
    selected: bool
    reason: str
    priority: int
    destination: str
    source: str = "user"

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueryPlanningReport:
    schema_version: int
    limit: int
    considered: tuple[QueryConsideration, ...]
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
        }


@dataclass(frozen=True)
class QueryTranslationPolicy:
    enabled: bool = False
    provider: str = "argos"
    source_language: str = "pt"
    target_languages: tuple[str, ...] = ("en",)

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
        )


@dataclass(frozen=True)
class QueryPlanningPolicy:
    translation: QueryTranslationPolicy = QueryTranslationPolicy()

    @classmethod
    def from_mapping(cls, data: object) -> QueryPlanningPolicy:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("query_planning must be an object")
        return cls(translation=QueryTranslationPolicy.from_mapping(data.get("translation")))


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
            **({"reason": self.reason} if self.reason else {}),
        }


@dataclass(frozen=True)
class PlannedQueryTerms:
    exact_terms: tuple[str, ...]
    semantic_terms: tuple[str, ...]
    hints: tuple[str, ...]
    report: QueryPlanningReport


@dataclass(frozen=True)
class _Candidate:
    value: str
    classification: QueryClassification
    priority: int
    destination: str
    reason: str = "high_information"
    source: str = "user"

    @property
    def key(self) -> tuple[str, str]:
        return self.destination, self.value.casefold()


_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ./-]{2,}")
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
}

_ARCHITECTURE_WORDS = {
    "architecture",
    "architectural",
    "arquitetura",
    "arquitetural",
    "authority",
    "canonical",
    "contract",
    "contrato",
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


def plan_query_terms(
    values: Iterable[str],
    *,
    limit: int,
    repository_identity_terms: Iterable[str] = (),
    domain_terms: Iterable[str] = (),
    aliases: dict[str, tuple[str, ...]] | None = None,
    hints: Iterable[str] = (),
    direct_references: Iterable[str] = (),
    translation: QueryTranslationPolicy | None = None,
    translator: QueryTranslator | None = None,
) -> PlannedQueryTerms:
    """Rank query information by retrieval value instead of encounter position."""

    if limit <= 0:
        raise ValueError("query term limit must be positive")
    translation = translation or QueryTranslationPolicy()
    hint_values = tuple(item for item in hints if item and item.strip())
    hint_keys = {item.casefold() for item in hint_values}
    identities = {item.casefold() for item in repository_identity_terms if item.strip()}
    domains = {item.casefold() for item in domain_terms if item.strip()}
    candidates: dict[tuple[str, str], _Candidate] = {}
    discarded: dict[tuple[str, str], _Candidate] = {}

    def offer(candidate: _Candidate) -> None:
        current = candidates.get(candidate.key)
        if current is None or _candidate_order(candidate) < _candidate_order(current):
            candidates[candidate.key] = candidate

    for reference in direct_references:
        offer(_Candidate(reference, "direct_reference", 100, "reference", "explicit_reference"))
    for identity in repository_identity_terms:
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

    for value in values:
        text = str(value).strip()
        if not text:
            continue
        semantic_source = "product_hint" if text.casefold() in hint_keys else "user"
        protected_spans = [match.span() for match in _URL_RE.finditer(text)]
        for match in _PATH_RE.finditer(text):
            path = match.group(1).strip(".,:;)")
            offer(_Candidate(path, "path", 94, "exact", "path_preserved"))
            protected_spans.append(match.span(1))

        meaningful: list[str] = []
        for token_match in _TOKEN_RE.finditer(text):
            if any(_spans_overlap(token_match.span(), span) for span in protected_spans):
                continue
            raw = token_match.group(0)
            cleaned = raw.strip("./-")
            if len(cleaned) < 3:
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
                    )
                )
                continue
            if _is_path(raw):
                offer(_Candidate(raw, "path", 94, "exact", "path_preserved"))
                continue
            if _is_identifier(cleaned):
                offer(
                    _Candidate(
                        cleaned,
                        "exact_identifier",
                        96,
                        "exact",
                        "identifier_preserved",
                    )
                )
                for part in _identifier_parts(cleaned):
                    part_classification: QueryClassification = (
                        "domain_concept" if part.casefold() in domains else "semantic_term"
                    )
                    offer(
                        _Candidate(
                            part,
                            part_classification,
                            78 if part_classification == "domain_concept" else 72,
                            "semantic",
                            "identifier_concept",
                            "identifier_derived",
                        )
                    )
                continue
            if normalized in _FUNCTION_WORDS or normalized in _GENERIC_INSTRUCTIONS:
                discarded.setdefault(
                    ("discarded", normalized),
                    _Candidate(
                        cleaned,
                        "generic_instruction",
                        0,
                        "discarded",
                        "low_information",
                    ),
                )
                continue
            meaningful.append(cleaned)
            semantic_classification: QueryClassification
            priority: int
            if normalized in _ARCHITECTURE_WORDS:
                semantic_classification, priority = "architecture_concept", 78
            elif normalized in domains:
                semantic_classification, priority = "domain_concept", 74
            else:
                semantic_classification, priority = "semantic_term", 58
            offer(
                _Candidate(
                    cleaned,
                    semantic_classification,
                    priority,
                    "semantic",
                    source=semantic_source,
                )
            )

        phrase_words = _unique_casefold(meaningful)
        for size in (3, 2):
            for start in range(len(phrase_words) - size + 1):
                words = phrase_words[start : start + size]
                if any(word.casefold() in _GENERIC_INSTRUCTIONS for word in words):
                    continue
                phrase = " ".join(words)
                phrase_classification: QueryClassification = (
                    "architecture_concept"
                    if any(word.casefold() in _ARCHITECTURE_WORDS for word in words)
                    else "domain_concept"
                    if any(word.casefold() in domains for word in words)
                    else "semantic_phrase"
                )
                base_priority = (
                    90
                    if phrase_classification == "architecture_concept"
                    else 88
                    if phrase_classification == "domain_concept"
                    else 82
                )
                priority = base_priority + (2 if size == 2 else 0)
                offer(
                    _Candidate(
                        phrase,
                        phrase_classification,
                        priority,
                        "semantic",
                        source=semantic_source,
                    )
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
                )
            )

    translatable = sorted(
        (
            item
            for item in candidates.values()
            if item.destination == "semantic"
            and item.source == "user"
            and _is_translatable_semantic(item.value)
        ),
        key=_candidate_order,
    )[:limit]
    translation_attempts: list[tuple[str, str, str, bool]] = []
    translation_failures: list[QueryTranslationFailure] = []
    unavailable_reason: str | None = None
    if translation.enabled and translator is None:
        unavailable_reason = "provider_unavailable"
    elif translation.enabled and translator is not None:
        for candidate in translatable:
            if unavailable_reason:
                break
            for target_language in translation.target_languages:
                try:
                    translated = translator.translate(
                        candidate.value,
                        source_language=translation.source_language,
                        target_language=target_language,
                    ).strip()
                except QueryTranslationUnavailableError as exc:
                    unavailable_reason = exc.reason
                    translation_failures.append(
                        QueryTranslationFailure(candidate.value, target_language, exc.reason)
                    )
                    break
                except Exception:  # noqa: BLE001 - translation is deliberately fail-open
                    translation_failures.append(
                        QueryTranslationFailure(candidate.value, target_language, "translation_failed")
                    )
                    continue
                if not translated or translated.casefold() == candidate.value.casefold():
                    continue
                key = ("semantic", translated.casefold())
                added = key not in candidates
                translation_attempts.append(
                    (candidate.value, translated, target_language, added)
                )
                offer(
                    _Candidate(
                        translated,
                        "semantic_phrase" if " " in translated else "semantic_term",
                        48,
                        "semantic",
                        "translation_expansion",
                        "translation_expansion",
                    )
                )

    for value in hint_values:
        if value and value.casefold() not in identities:
            offer(_Candidate(value, "product_identity", 45, "hint", "scope_hint"))

    lexical = sorted(
        (item for item in candidates.values() if item.destination in {"exact", "semantic"}),
        key=_candidate_order,
    )
    chosen = _bounded_lexical_selection(
        lexical,
        limit=limit,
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
        reason = item.reason if selected or item.destination == "discarded" else "lower_priority"
        considered.append(
            QueryConsideration(
                value=item.value,
                classification=item.classification,
                selected=selected,
                reason=reason,
                priority=item.priority,
                destination=item.destination,
                source=item.source,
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
    )
    return PlannedQueryTerms(
        exact_terms=tuple(item.value for item in chosen if item.destination == "exact"),
        semantic_terms=tuple(item.value for item in chosen if item.destination == "semantic"),
        hints=tuple(item.value for item in selected_hints),
        report=QueryPlanningReport(
            schema_version=1,
            limit=limit,
            considered=tuple(considered),
            translation=translation_report,
        ),
    )


def _candidate_order(candidate: _Candidate) -> tuple[int, int, str, str]:
    return (-candidate.priority, -len(candidate.value), candidate.value.casefold(), candidate.destination)


def _bounded_lexical_selection(
    lexical: list[_Candidate],
    *,
    limit: int,
    translation_enabled: bool,
    translation_attempts: list[tuple[str, str, str, bool]],
) -> list[_Candidate]:
    chosen = list(lexical[:limit])
    if not translation_enabled or not translation_attempts:
        return chosen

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
    selected_translation_count = sum(
        item.source == "translation_expansion" for item in chosen
    )
    protected_sources: set[tuple[str, str]] = set()
    for translation_candidate in translation_candidates:
        if selected_translation_count >= quota:
            break
        chosen_keys = {item.key for item in chosen}
        source_key = translation_sources[translation_candidate.key]
        if source_key not in chosen_keys or translation_candidate.key in chosen_keys:
            continue
        protected_sources.add(source_key)
        replacement_index = next(
            (
                index
                for index in range(len(chosen) - 1, -1, -1)
                if chosen[index].source == "user"
                and chosen[index].classification in {"semantic_phrase", "semantic_term"}
                and chosen[index].key not in protected_sources
            ),
            None,
        )
        if replacement_index is None:
            continue
        chosen[replacement_index] = translation_candidate
        selected_translation_count += 1
    return sorted(chosen, key=_candidate_order)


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
    )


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
