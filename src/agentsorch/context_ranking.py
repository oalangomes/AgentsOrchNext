"""Governed candidate evaluation, kept separate from provider facts."""

from __future__ import annotations

import fnmatch
from dataclasses import asdict, dataclass
from typing import Protocol


class CandidateFacts(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def source(self) -> str: ...

    @property
    def source_type(self) -> str: ...

    @property
    def knowledge_type(self) -> str: ...

    @property
    def score(self) -> float: ...

    @property
    def trust_level(self) -> str: ...

    @property
    def authority_hints(self) -> tuple[str, ...]: ...

    @property
    def exact_reference(self) -> bool: ...

    @property
    def relationship_depth(self) -> int: ...

    @property
    def metadata(self) -> dict[str, object]: ...

    @property
    def source_identity(self) -> str: ...

    @property
    def identity(self) -> str: ...


class RankingPolicy(Protocol):
    @property
    def source_policies(self) -> tuple[dict[str, object], ...]: ...

    @property
    def knowledge_type_weights(self) -> dict[str, float]: ...

    @property
    def source_type_penalties(self) -> dict[str, float]: ...

    @property
    def authority_hint_weights(self) -> dict[str, float]: ...

    @property
    def relationship_max_depth(self) -> int: ...

    @property
    def min_discovery_relevance(self) -> float: ...


@dataclass(frozen=True)
class CandidatePenalty:
    """A deterministic penalty applied by resolution governance."""

    reason: str
    value: float

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class CandidateEvaluation:
    """How AgentsOrch evaluated a candidate without mutating provider facts."""

    candidate_id: str
    source_ref: str
    relevance: float
    relevance_eligible: bool
    reference_priority: int
    authority: float
    trust: int
    relationship_priority: int
    penalties: tuple[CandidatePenalty, ...] = ()
    excluded: bool = False
    knowledge_type: str = "documentation"
    rank: int | None = None
    reasons: tuple[str, ...] = ()

    @property
    def penalty_total(self) -> float:
        return sum(item.value for item in self.penalties)

    def to_mapping(self) -> dict[str, object]:
        return {
            "candidate_id": self.candidate_id,
            "source_ref": self.source_ref,
            "relevance": self.relevance,
            "relevance_eligible": self.relevance_eligible,
            "reference_priority": self.reference_priority,
            "authority": self.authority,
            "trust": self.trust,
            "relationship_priority": self.relationship_priority,
            "penalties": [item.to_mapping() for item in self.penalties],
            "penalty_total": self.penalty_total,
            "excluded": self.excluded,
            "knowledge_type": self.knowledge_type,
            "rank": self.rank,
            "reasons": list(self.reasons),
            "ordering": {
                "dimensions": [
                    "reference_priority",
                    "authority",
                    "relationship_priority",
                    "relevance",
                    "trust",
                    "penalty_total",
                    "source_ref",
                    "candidate_id",
                ],
                "direction": ["desc", "desc", "desc", "desc", "desc", "asc", "asc", "asc"],
            },
        }


def evaluate_candidate(
    candidate: CandidateFacts,
    policy: RankingPolicy,
) -> CandidateEvaluation:
    """Evaluate provider facts without mutating the candidate."""

    trust_level = candidate.trust_level
    knowledge_type = candidate.knowledge_type
    reasons: list[str] = []
    penalties: list[CandidatePenalty] = []
    excluded = False
    authority = 0.0
    for hint in candidate.authority_hints:
        hint_value = policy.authority_hint_weights.get(hint, 0.0)
        if hint_value < 0:
            penalties.append(CandidatePenalty(reason=f"authority_hint:{hint}", value=-hint_value))
        else:
            authority = max(authority, hint_value)
    authority = max(authority, policy.knowledge_type_weights.get(knowledge_type, 0.0))
    if authority:
        reasons.append("authority:provider_or_knowledge_hint")
    for rule in policy.source_policies:
        pattern = str(rule.get("pattern", "")).strip()
        if not pattern or not fnmatch.fnmatch(candidate.source, pattern):
            continue
        if rule.get("trust") is not None or rule.get("trust_level") is not None:
            trust_level = str(rule.get("trust", rule.get("trust_level")))
        if rule.get("knowledge_type") is not None:
            knowledge_type = str(rule["knowledge_type"])
        if rule.get("authority") is not None:
            authority = max(authority, _float_value(rule["authority"]))
        if rule.get("penalty") is not None:
            penalties.append(
                CandidatePenalty(
                    reason=f"source_policy:{pattern}",
                    value=max(0.0, _float_value(rule["penalty"])),
                )
            )
        if rule.get("score_delta") is not None:
            delta = _float_value(rule["score_delta"])
            if delta < 0:
                penalties.append(
                    CandidatePenalty(reason=f"legacy_score_delta:{pattern}", value=-delta)
                )
            elif rule.get("authority") is None:
                authority = max(authority, delta)
                reasons.append(f"legacy_authority_compatibility:{pattern}")
        if bool(rule.get("exclude", False)):
            excluded = True
        reasons.append(f"source_policy:{pattern}")
    source_type_penalty = policy.source_type_penalties.get(candidate.source_type, 0.0)
    if source_type_penalty > 0:
        penalties.append(
            CandidatePenalty(
                reason=f"source_type:{candidate.source_type}", value=source_type_penalty
            )
        )
    direct_reference = candidate.exact_reference and candidate.relationship_depth == 0
    relationship_priority = (
        max(1, policy.relationship_max_depth - candidate.relationship_depth + 1)
        if candidate.relationship_depth > 0
        else 0
    )
    relevance_eligible = (
        direct_reference
        or candidate.relationship_depth > 0
        or candidate.score >= policy.min_discovery_relevance
    )
    if excluded:
        relevance_eligible = False
        reasons.append("source_policy_excluded")
    elif not relevance_eligible:
        reasons.append("below_min_discovery_relevance")
    elif direct_reference:
        reasons.append("eligible:explicit_reference")
    elif candidate.relationship_depth > 0:
        reasons.append("eligible:relationship")
    else:
        reasons.append("eligible:discovery_relevance")
    trust = {"trusted": 3, "reviewed": 2, "untrusted": 0}.get(trust_level, 1)
    return CandidateEvaluation(
        candidate_id=candidate.id,
        source_ref=candidate.source_identity,
        relevance=candidate.score,
        relevance_eligible=relevance_eligible,
        reference_priority=1 if direct_reference else 0,
        authority=authority,
        trust=trust,
        relationship_priority=relationship_priority,
        penalties=tuple(penalties),
        excluded=excluded,
        knowledge_type=knowledge_type,
        reasons=tuple(_unique(reasons)),
    )


def evaluation_ordering_key(
    candidate: CandidateFacts,
    evaluation: CandidateEvaluation,
) -> tuple[float | int | str, ...]:
    """Return the normative structural ordering; authority is not a relevance delta."""

    return (
        -evaluation.reference_priority,
        -evaluation.authority,
        -evaluation.relationship_priority,
        -evaluation.relevance,
        -evaluation.trust,
        evaluation.penalty_total,
        candidate.source_identity.casefold(),
        _candidate_ordinal(candidate),
        candidate.identity.casefold(),
        candidate.id,
    )


def _candidate_ordinal(candidate: CandidateFacts) -> int:
    try:
        return int(str(candidate.metadata.get("chunk_ordinal", 0)))
    except ValueError:
        return 0


def _float_value(value: object) -> float:
    return float(str(value))


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in values if item.strip()))
