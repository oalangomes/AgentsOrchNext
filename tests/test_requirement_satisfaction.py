from __future__ import annotations

import pytest

from agentsorch.context.ranking import CandidateEvaluation
from agentsorch.context.resolution import (
    CapabilitySource,
    ContextProviderDefinition,
    ContextQuery,
    EvidenceCandidate,
    EvidenceRelationship,
    QueryMatchEvidence,
    evaluate_requirement_satisfaction,
)
from agentsorch.models import EvidenceRequirement
from agentsorch.context.query.planning import QuerySignal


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
    direct_relationships: tuple[EvidenceRelationship, ...] = (),
    metadata: dict[str, object] | None = None,
    query_terms: tuple[str, ...] = (),
    query_matches: tuple[QueryMatchEvidence, ...] = (),
    source: str | None = None,
    source_ref: str | None = None,
    revision: str | None = None,
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id=candidate_id,
        provider="fixture",
        source=source or f"src/{candidate_id}.py",
        knowledge_type=knowledge_type,
        content=candidate_id,
        score=score,
        query_alignment_score=query_alignment_score,
        capabilities=capabilities,
        capability_sources={item: capability_source for item in capabilities},
        query_terms=query_terms,
        query_matches=query_matches,
        exact_reference=exact_reference,
        relationship_depth=1 if relationships else 0,
        relationships=direct_relationships,
        resolved_via_relationships=relationships,
        metadata=metadata or {},
        source_ref=source_ref,
        revision=revision,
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
    assert decision.supporting_evidence_refs == ()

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


def test_strong_capability_can_be_corroborated_from_same_source_snapshot() -> None:
    source_ref = "repository://acme/repo/src/controller.py"
    source_checksum = "sha256:source"
    target = _candidate(
        "aligned-chunk",
        capabilities=(),
        source="src/controller.py",
        source_ref=source_ref,
        revision="rev-1",
        metadata={"source_checksum": source_checksum},
    )
    sibling = _candidate(
        "executable-chunk",
        source="src/controller.py",
        source_ref=source_ref,
        revision="rev-1",
        metadata={"source_checksum": source_checksum},
    )

    decision = evaluate_requirement_satisfaction(
        target,
        _evaluation(target),
        _implementation_requirement(),
        corroborating_candidates=(target, sibling),
    )

    assert decision.satisfied is True
    assert decision.matched_capabilities == ("implementation",)
    assert decision.matched_capability_sources == {
        "implementation": "provider_classification"
    }
    assert (
        "capability_corroborated_same_source:implementation:executable-chunk"
        in decision.reasons
    )
    assert decision.supporting_evidence_refs == ("executable-chunk",)
    assert target.capabilities == ()


def test_unused_equivalent_capability_witness_does_not_force_retention() -> None:
    shared = {
        "source": "src/controller.py",
        "source_ref": "repository://acme/repo/src/controller.py",
        "revision": "rev-1",
        "metadata": {"source_checksum": "sha256:source"},
    }
    target = _candidate("aligned-chunk", capabilities=(), **shared)
    witness = _candidate("a-witness", **shared)
    unused = _candidate("z-unused", **shared)

    decision = evaluate_requirement_satisfaction(
        target,
        _evaluation(target),
        _implementation_requirement(),
        corroborating_candidates=(target, unused, witness),
    )

    assert decision.satisfied is True
    assert decision.supporting_evidence_refs == ("a-witness",)


@pytest.mark.parametrize(
    ("sibling_kwargs", "capability_source"),
    [
        ({"source_ref": "repository://acme/repo/src/other.py"}, "provider_classification"),
        ({"revision": "rev-2"}, "provider_classification"),
        ({"metadata": {"source_checksum": "sha256:other"}}, "provider_classification"),
        ({"knowledge_type": "tests"}, "provider_classification"),
        ({}, "legacy_metadata"),
        ({}, "inferred_compatibility"),
    ],
)
def test_sibling_capability_corroboration_fails_closed_outside_same_strong_snapshot(
    sibling_kwargs: dict[str, object],
    capability_source: CapabilitySource,
) -> None:
    source_ref = "repository://acme/repo/src/controller.py"
    source_checksum = "sha256:source"
    target = _candidate(
        "aligned-chunk",
        capabilities=(),
        source="src/controller.py",
        source_ref=source_ref,
        revision="rev-1",
        metadata={"source_checksum": source_checksum},
    )
    defaults: dict[str, object] = {
        "source": "src/controller.py",
        "source_ref": source_ref,
        "revision": "rev-1",
        "metadata": {"source_checksum": source_checksum},
        "capability_source": capability_source,
    }
    defaults.update(sibling_kwargs)
    sibling = _candidate("sibling", **defaults)  # type: ignore[arg-type]

    decision = evaluate_requirement_satisfaction(
        target,
        _evaluation(target),
        _implementation_requirement(),
        corroborating_candidates=(target, sibling),
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "capability_not_proven"
    assert decision.matched_capabilities == ()
    assert decision.supporting_evidence_refs == ()
    assert not any(
        reason.startswith("capability_corroborated_same_source:")
        for reason in decision.reasons
    )


def test_sibling_capability_requires_explicit_source_snapshot_identity() -> None:
    target = _candidate(
        "aligned-chunk",
        capabilities=(),
        source="src/controller.py",
        source_ref="repository://acme/repo/src/controller.py",
        revision="rev-1",
    )
    sibling = _candidate(
        "executable-chunk",
        source="src/controller.py",
        source_ref="repository://acme/repo/src/controller.py",
        revision="rev-1",
    )

    decision = evaluate_requirement_satisfaction(
        target,
        _evaluation(target),
        _implementation_requirement(),
        corroborating_candidates=(target, sibling),
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "capability_not_proven"


def test_direct_tests_relation_requires_canonical_target_corroboration() -> None:
    test_source = "repository://acme/repo/src/tests/historyService.test.js"
    production_source = "repository://acme/repo/src/services/historyService.js"
    candidate = _candidate(
        "test-chunk",
        knowledge_type="tests",
        capabilities=("tests",),
        query_alignment_score=0.0,
        direct_relationships=(
            EvidenceRelationship(
                "tests",
                "../services/historyService.js",
                1.0,
            ),
        ),
        source="src/tests/historyService.test.js",
        source_ref=test_source,
        revision="rev-1",
        metadata={"source_checksum": "sha256:test-source"},
    )
    production = _candidate(
        "production-chunk",
        source="src/services/historyService.js",
        source_ref=production_source,
        revision="rev-1",
        metadata={"source_checksum": "sha256:production-source"},
    )
    requirement = EvidenceRequirement("tests", "tests", minimum_relevant=1)

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        requirement,
        causally_associated=True,
        corroborating_candidates=(candidate, production),
        native_need_evaluation=True,
    )

    assert decision.satisfied is True
    assert decision.alignment_score == 1.0
    assert decision.alignment_source == "corroborated_relationship:tests"
    assert decision.grounded is True
    assert decision.grounding_reason == "corroborated_canonical_relationship"
    assert decision.grounding_sources == (production_source,)
    assert decision.supporting_evidence_refs == ("production-chunk",)
    assert (
        "relationship_corroborated_canonical_target:tests:"
        + production_source
        in decision.reasons
    )


@pytest.mark.parametrize(
    "production_kwargs",
    [
        {"source_ref": "repository://acme/repo/src/services/other.js"},
        {"revision": "rev-2"},
        {"metadata": {}},
        {"knowledge_type": "tests"},
    ],
)
def test_direct_tests_relation_fails_closed_without_matching_target_snapshot(
    production_kwargs: dict[str, object],
) -> None:
    candidate = _candidate(
        "test-chunk",
        knowledge_type="tests",
        capabilities=("tests",),
        query_alignment_score=0.0,
        direct_relationships=(
            EvidenceRelationship("tests", "../services/historyService.js", 1.0),
        ),
        source="src/tests/historyService.test.js",
        source_ref="repository://acme/repo/src/tests/historyService.test.js",
        revision="rev-1",
        metadata={"source_checksum": "sha256:test-source"},
    )
    defaults: dict[str, object] = {
        "source": "src/services/historyService.js",
        "source_ref": "repository://acme/repo/src/services/historyService.js",
        "revision": "rev-1",
        "metadata": {"source_checksum": "sha256:production-source"},
    }
    defaults.update(production_kwargs)
    production = _candidate("production-chunk", **defaults)  # type: ignore[arg-type]

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        EvidenceRequirement("tests", "tests", minimum_relevant=1),
        causally_associated=True,
        corroborating_candidates=(candidate, production),
        native_need_evaluation=True,
    )

    assert decision.satisfied is False
    assert decision.grounded is False
    assert decision.rejection_reason == "insufficient_grounding"
    assert decision.supporting_evidence_refs == ()


def test_direct_non_test_relationship_does_not_gain_corroborated_authority() -> None:
    candidate = _candidate(
        "code-chunk",
        query_alignment_score=0.0,
        direct_relationships=(
            EvidenceRelationship("implements", "../contracts/history.js", 1.0),
        ),
        source_ref="repository://acme/repo/src/services/history.js",
        revision="rev-1",
        metadata={"source_checksum": "sha256:code-source"},
    )
    contract = _candidate(
        "contract",
        source_ref="repository://acme/repo/src/contracts/history.js",
        revision="rev-1",
        metadata={"source_checksum": "sha256:contract-source"},
    )

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
        causally_associated=True,
        corroborating_candidates=(candidate, contract),
        native_need_evaluation=True,
    )

    assert decision.satisfied is False
    assert decision.grounded is False
    assert decision.rejection_reason == "insufficient_grounding"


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


def _identifier_query(identifier: str, *concepts: str) -> ContextQuery:
    signals = [
        QuerySignal(
            value=identifier,
            type="exact",
            classification="exact_identifier",
            priority=96,
            weight=0.96,
            origin="user",
            source="user",
            section="objective",
            protected=True,
            required=True,
        )
    ]
    signals.extend(
        QuerySignal(
            value=concept,
            type="semantic",
            classification="semantic_term",
            priority=90,
            weight=0.9,
            origin="user",
            source="identifier_derived",
            section="objective",
            signals=("identifier_derived",),
            derived_from=identifier,
            protected=True,
        )
        for concept in concepts
    )
    return ContextQuery(signals=tuple(signals))


def test_generic_concept_cannot_close_mandatory_identifier_requirement() -> None:
    query = _identifier_query("get_order_history", "order", "history")
    generic = _candidate("generic-history", query_terms=("history",))

    decision = evaluate_requirement_satisfaction(
        generic,
        _evaluation(generic),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_query_support"
    assert decision.query_support is not None
    assert decision.query_support.matched_signals == ("history",)
    assert decision.query_support.missing_signals == ("order",)
    assert decision.query_support.coverage_ratio == 0.5


@pytest.mark.parametrize(
    "query_terms, exact, reason",
    [
        (("get_order_history",), True, "exact_structural_match"),
        (("order", "history"), False, "protected_concepts_structurally_co_located"),
    ],
)
def test_exact_or_complete_protected_support_can_close_requirement(
    query_terms: tuple[str, ...], exact: bool, reason: str
) -> None:
    query = _identifier_query("get_order_history", "order", "history")
    candidate = _candidate(
        "supported",
        query_terms=query_terms,
        query_matches=(
            tuple(
                QueryMatchEvidence(
                    signal=signal,
                    match_type="path_structural",
                    channels=("path_filename",),
                    matched_values=(signal.value,),
                    source_ref="src/supported.py",
                    strength=0.9,
                )
                for signal in query.signals
                if signal.value in query_terms
            )
            if not exact
            else ()
        ),
    )

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is True
    assert decision.query_support is not None
    assert decision.query_support.exact_structural_match is exact
    assert decision.query_support.reason == reason


def test_single_identifier_concept_requires_an_exact_match() -> None:
    query = _identifier_query("OrderHistory", "history")
    generic = _candidate("generic-history", query_terms=("history",))

    decision = evaluate_requirement_satisfaction(
        generic,
        _evaluation(generic),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is False
    assert decision.query_support is not None
    assert decision.query_support.reason == "single_concept_requires_exact_match"


def test_local_filename_and_content_matches_do_not_fake_compound_structure() -> None:
    query = _identifier_query("get_order_history", "order", "history")
    mixed = _candidate(
        "mixed",
        query_terms=("order", "history"),
        query_matches=(
            QueryMatchEvidence(
                signal=query.signals[1],
                match_type="path_structural",
                channels=("path_filename",),
                matched_values=("order",),
                source_ref="src/mixed.py",
                strength=0.9,
            ),
            QueryMatchEvidence(
                signal=query.signals[2],
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=("history",),
                source_ref="src/mixed.py",
                strength=0.9,
            ),
        ),
    )

    decision = evaluate_requirement_satisfaction(
        mixed,
        _evaluation(mixed),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_query_support"
    assert decision.query_support is not None
    assert decision.query_support.coverage_ratio == 1.0
    assert decision.query_support.reason == (
        "protected_concepts_not_structurally_co_located"
    )


def test_missing_provider_match_telemetry_is_fail_closed() -> None:
    query = _identifier_query("get_order_history", "order", "history")
    candidate = _candidate("opaque-provider")

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_query_support"
    assert decision.query_support is not None
    assert decision.query_support.applicable is True
    assert decision.query_support.sufficient is False
    assert decision.query_support.missing_signals == ("order", "history")
    assert decision.query_support.missing_structural_anchors == (
        "get_order_history",
    )
    assert decision.query_support.reason == "provider_match_telemetry_unavailable"


def test_protected_explicit_path_is_strong_structural_support() -> None:
    path = "src/order_history.py"
    query = ContextQuery(
        signals=(
            QuerySignal(
                value=path,
                type="exact",
                classification="path",
                priority=94,
                weight=0.94,
                origin="user",
                source="user",
                section="exact_reference",
                protected=True,
            ),
        )
    )
    candidate = _candidate("order_history")

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is True
    assert decision.query_support is not None
    assert decision.query_support.exact_structural_match is True
    assert decision.query_support.matched_structural_anchors == (path,)
    assert decision.query_support.structural_anchors_matched == 1
    assert decision.query_support.reason == "explicit_path_match"


def test_unmatched_protected_path_cannot_close_mandatory_requirement() -> None:
    query = ContextQuery(
        signals=(
            QuerySignal(
                value="src/order_history.py",
                type="exact",
                classification="path",
                priority=94,
                weight=0.94,
                origin="user",
                source="user",
                section="exact_reference",
                protected=True,
            ),
        )
    )
    candidate = _candidate("another_file", query_terms=("order",))

    decision = evaluate_requirement_satisfaction(
        candidate,
        _evaluation(candidate),
        _implementation_requirement(),
        query=query,
    )

    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_query_support"
    assert decision.query_support is not None
    assert decision.query_support.missing_structural_anchors == (
        "src/order_history.py",
    )
    assert decision.query_support.reason == "protected_structural_anchor_missing"
