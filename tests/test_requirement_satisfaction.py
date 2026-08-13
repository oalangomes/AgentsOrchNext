from __future__ import annotations

import pytest

from agentsorch.context_ranking import CandidateEvaluation
from agentsorch.context_resolution import (
    CapabilitySource,
    ContextProviderDefinition,
    EvidenceCandidate,
    EvidenceRelationship,
    evaluate_requirement_satisfaction,
)
from agentsorch.models import EvidenceRequirement


def _candidate(
    candidate_id: str = "candidate",
    *,
    score: float = 0.9,
    query_alignment_score: float | None = 0.9,
    knowledge_type: str = "code",
    capabilities: tuple[str, ...] = ("implementation",),
    capability_source: CapabilitySource = "provider_classification",
    exact_reference: bool = False,
    relationships: tuple[EvidenceRelationship, ...] = (),
    metadata: dict[str, object] | None = None,
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id=candidate_id,
        provider="fixture",
        source=f"src/{candidate_id}.py",
        knowledge_type=knowledge_type,
        content=candidate_id,
        score=score,
        query_alignment_score=query_alignment_score,
        capabilities=capabilities,
        capability_sources={item: capability_source for item in capabilities},
        exact_reference=exact_reference,
        relationship_depth=1 if relationships else 0,
        resolved_via_relationships=relationships,
        metadata=metadata or {},
    )


def _evaluation(candidate: EvidenceCandidate, *, eligible: bool = True) -> CandidateEvaluation:
    return CandidateEvaluation(
        candidate_id=candidate.id,
        source_ref=candidate.source_identity,
        relevance=candidate.score,
        relevance_eligible=eligible,
        reference_priority=int(candidate.exact_reference),
        authority=0.0,
        trust=2,
        relationship_priority=int(bool(candidate.resolved_via_relationships)),
        knowledge_type=candidate.knowledge_type,
    )


def _implementation_requirement(
    *, min_alignment_score: float = 0.45
) -> EvidenceRequirement:
    return EvidenceRequirement(
        "implementation",
        "code",
        minimum_relevant=1,
        capabilities=("implementation",),
        min_alignment_score=min_alignment_score,
    )


def test_type_alignment_and_capability_are_conjunctive() -> None:
    no_capability = _candidate(capabilities=())
    decision = evaluate_requirement_satisfaction(
        no_capability,
        _evaluation(no_capability),
        _implementation_requirement(),
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "capability_not_proven"

    irrelevant_test = _candidate(
        knowledge_type="tests",
        capabilities=(),
        query_alignment_score=0.18,
    )
    test_requirement = EvidenceRequirement("tests", "tests", minimum_relevant=1)
    test_decision = evaluate_requirement_satisfaction(
        irrelevant_test,
        _evaluation(irrelevant_test),
        test_requirement,
    )

    assert test_decision.satisfied is False
    assert test_decision.rejection_reason == "insufficient_alignment"


def test_native_score_never_silently_becomes_query_alignment() -> None:
    candidate = _candidate(score=0.99, query_alignment_score=None)
    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
    )

    assert decision.satisfied is False
    assert decision.alignment_score is None
    assert decision.rejection_reason == "insufficient_alignment"
    mapping = candidate.to_mapping()
    assert mapping["score"] == 0.99
    assert "query_alignment_score" not in mapping


def test_provider_native_scales_can_normalize_to_comparable_query_alignment() -> None:
    lexical = _candidate("lexical", score=0.2, query_alignment_score=0.7)
    remote = _candidate("remote", score=12.5, query_alignment_score=0.7)

    lexical_decision = evaluate_requirement_satisfaction(
        lexical,
        _evaluation(lexical),
        _implementation_requirement(),
    )
    remote_decision = evaluate_requirement_satisfaction(
        remote,
        _evaluation(remote),
        _implementation_requirement(),
    )

    assert lexical_decision.satisfied is True
    assert remote_decision.satisfied is True
    assert lexical_decision.alignment_score == remote_decision.alignment_score == 0.7
    assert lexical.to_mapping()["score"] != remote.to_mapping()["score"]


def test_structural_alignment_is_explicit_and_relationship_specific() -> None:
    explicit = _candidate(query_alignment_score=None, exact_reference=True)
    explicit_decision = evaluate_requirement_satisfaction(
        explicit,
        _evaluation(explicit),
        _implementation_requirement(),
    )
    assert explicit_decision.satisfied is True
    assert explicit_decision.alignment_score == 1.0
    assert explicit_decision.alignment_source == "explicit_reference"

    related = _candidate(
        "related",
        query_alignment_score=None,
        relationships=(EvidenceRelationship("related_to", "repo://target", 0.99),),
    )
    related_decision = evaluate_requirement_satisfaction(
        related,
        _evaluation(related),
        _implementation_requirement(),
    )
    assert related_decision.satisfied is False
    assert related_decision.rejection_reason == "insufficient_alignment"

    implementation = _candidate(
        "implementation",
        query_alignment_score=None,
        relationships=(EvidenceRelationship("implements", "repo://target", 0.92),),
    )
    implementation_decision = evaluate_requirement_satisfaction(
        implementation,
        _evaluation(implementation),
        _implementation_requirement(),
    )
    assert implementation_decision.satisfied is True
    assert implementation_decision.alignment_score == 0.92
    assert implementation_decision.alignment_source == "relationship:implements"


def test_capability_provenance_is_deterministic_and_legacy_metadata_is_a_fallback() -> None:
    candidate = _candidate()
    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
    )
    assert decision.matched_capability_sources == {
        "implementation": "provider_classification"
    }

    legacy = _candidate(
        "legacy",
        capabilities=(),
        metadata={"capabilities": ["implementation"]},
    )
    legacy_decision = evaluate_requirement_satisfaction(
        legacy,
        _evaluation(legacy),
        _implementation_requirement(),
    )
    assert legacy_decision.satisfied is True
    assert legacy_decision.matched_capability_sources == {
        "implementation": "legacy_metadata"
    }

    provider = ContextProviderDefinition(
        id="provider",
        adapter="fixture",
        capabilities=("discovery", "code", "implementation"),
    )
    no_capability = _candidate("no-capability", capabilities=())
    assert "implementation" in provider.capabilities
    assert no_capability.capabilities == ()

    with pytest.raises(ValueError, match="exactly one source"):
        EvidenceCandidate(
            id="invalid",
            provider="fixture",
            source="src/invalid.py",
            knowledge_type="code",
            content="invalid",
            score=0.9,
            capabilities=("implementation", "tests"),
            capability_sources={"implementation": "provider_classification"},
        )


def test_requirement_alignment_threshold_is_configurable() -> None:
    candidate = _candidate(query_alignment_score=0.4)
    default_decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
    )
    relaxed_decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(min_alignment_score=0.35),
    )

    assert default_decision.satisfied is False
    assert relaxed_decision.satisfied is True

    parsed = EvidenceRequirement.from_mapping(
        "implementation",
        {
            "knowledge_type": "code",
            "capabilities": ["implementation"],
            "min_alignment_score": 0.35,
        },
    )
    assert parsed.min_alignment_score == 0.35
    assert parsed.to_mapping()["min_alignment_score"] == 0.35
    with pytest.raises(ValueError, match="between 0 and 1"):
        EvidenceRequirement.from_mapping(
            "implementation",
            {"knowledge_type": "code", "min_alignment_score": 1.1},
        )


def test_candidate_serializes_native_score_alignment_and_capability_provenance_separately() -> None:
    candidate = _candidate(score=8.0, query_alignment_score=0.8)
    mapping = candidate.to_mapping()

    assert mapping["score"] == 8.0
    assert mapping["query_alignment_score"] == 0.8
    assert mapping["capabilities"] == ["implementation"]
    assert mapping["capability_sources"] == {
        "implementation": "provider_classification"
    }
