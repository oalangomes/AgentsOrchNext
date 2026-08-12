"""Deterministic, auditable planning of bounded context queries."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Literal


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

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueryPlanningReport:
    schema_version: int
    limit: int
    considered: tuple[QueryConsideration, ...]

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "limit": self.limit,
            "considered": [item.to_mapping() for item in self.considered],
            "selected_count": sum(item.selected for item in self.considered),
            "discarded_count": sum(not item.selected for item in self.considered),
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

    @property
    def key(self) -> tuple[str, str]:
        return self.destination, self.value.casefold()


_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][\wÀ-ÖØ-öø-ÿ./-]{2,}")
_PATH_RE = re.compile(r"(?:^|[\s`'\"])([\w.-]+(?:/[\w.*{}-]+)+)")
_CAMEL_RE = re.compile(r"[a-z0-9][A-Z]")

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
) -> PlannedQueryTerms:
    """Rank query information by retrieval value instead of encounter position."""

    if limit <= 0:
        raise ValueError("query term limit must be positive")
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
        for match in _PATH_RE.finditer(text):
            path = match.group(1).strip(".,:;)")
            offer(_Candidate(path, "path", 94, "exact", "path_preserved"))

        meaningful: list[str] = []
        for raw in _TOKEN_RE.findall(text):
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
            offer(_Candidate(cleaned, semantic_classification, priority, "semantic"))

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
                offer(_Candidate(phrase, phrase_classification, priority, "semantic"))

    for raw, raw_aliases in sorted((aliases or {}).items()):
        if ("semantic", raw.casefold()) not in candidates:
            continue
        for alias in raw_aliases:
            offer(_Candidate(alias, "domain_concept", 70, "semantic", "repository_alias"))

    for value in hints:
        if value and value.casefold() not in identities:
            offer(_Candidate(value, "product_identity", 45, "hint", "scope_hint"))

    lexical = sorted(
        (item for item in candidates.values() if item.destination in {"exact", "semantic"}),
        key=_candidate_order,
    )
    selected_keys = {item.key for item in lexical[:limit]}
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
            )
        )
    chosen = lexical[:limit]
    return PlannedQueryTerms(
        exact_terms=tuple(item.value for item in chosen if item.destination == "exact"),
        semantic_terms=tuple(item.value for item in chosen if item.destination == "semantic"),
        hints=tuple(item.value for item in selected_hints),
        report=QueryPlanningReport(schema_version=1, limit=limit, considered=tuple(considered)),
    )


def _candidate_order(candidate: _Candidate) -> tuple[int, int, str, str]:
    return (-candidate.priority, -len(candidate.value), candidate.value.casefold(), candidate.destination)


def _is_path(value: str) -> bool:
    return "/" in value and not value.startswith(("http://", "https://", "github://"))


def _is_identifier(value: str) -> bool:
    return "_" in value or bool(_CAMEL_RE.search(value))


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
