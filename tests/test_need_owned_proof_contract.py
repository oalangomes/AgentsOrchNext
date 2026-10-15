"""First bounded #315-A slice: governed proof is not QueryPlanning output.

This intentionally proves only ONE explicit proof expectation per v4 Need.
It does not certify free-form semantic evaluators or new native derivation.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from agentsorch.context.query.strategies import (
    DeterministicQueryPlanningConfig,
    DeterministicQueryPlanningStrategy,
)
from agentsorch.context.ranking import CandidateEvaluation
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSatisfactionRequirements,
    ContextNeedSemantics,
    EvidenceCandidate,
    EvidenceObservation,
    QueryPlanningInput,
    evaluate_requirement_satisfaction,
)
from agentsorch.lifecycle.configured import ContextNeed
from agentsorch.models import EvidenceProofExpectation, EvidenceRequirement


SOURCE = "repo://main/src/order_service.py"
IDENTIFIER = "get_order_history"


def _need(expectation: EvidenceProofExpectation | None = None, *, version: int = 4) -> ContextNeed:
    return ContextNeed(
        id="need-order-history",
        demand_id="demand-order",
        lifecycle_instance_id="lifecycle-order",
        stage_instance_id="stage-order",
        kind="code",
        requirement="required",
        schema_version=version,
        semantics=ContextNeedSemantics(
            subject="read existing order history implementation with authorization and pagination",
            question="Where is the existing order history implementation?",
            scope=ContextNeedScope(scope_ref="repo:shop"),
            satisfaction=ContextNeedSatisfactionRequirements(
                minimum_relevant=1,
                target=1,
                priority=100,
                min_alignment_score=0.45,
                proof_expectation=expectation,
            ),
        ),
    )


def _candidate(*, observed: bool = True, source_ref: str | None = SOURCE) -> EvidenceCandidate:
    return EvidenceCandidate(
        id="order-candidate",
        provider="fixture",
        source="src/order_service.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="def get_order_history(): ...",
        score=0.99,
        query_alignment_score=0.99,
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=IDENTIFIER,
                source_ref=source_ref or "src/order_service.py",
            ),
        ) if observed else (),
    )


def _decision(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
    *,
    query_plan=None,
):
    return evaluate_requirement_satisfaction(
        candidate,
        CandidateEvaluation(
            candidate_id=candidate.id,
            source_ref=candidate.source_identity,
            relevance=candidate.score,
            relevance_eligible=True,
            reference_priority=0,
            authority=0.0,
            trust=2,
            relationship_priority=0,
            knowledge_type="code",
        ),
        requirement,
        query=(query_plan.query if query_plan is not None else None),
        query_plan=query_plan,
        retrieved_for_need=True,
        causally_associated=True,
        native_need_evaluation=True,
    )


def test_v4_explicit_proof_round_trip_without_reinterpreting_v3() -> None:
    expectation = EvidenceProofExpectation(
        id="expect-order-identifier",
        kind="observed_identifier",
        value=IDENTIFIER,
    )
    need = _need(expectation)
    assert ContextNeed.from_mapping(need.to_mapping()) == need
    assert need.resolution_requirement().resolution_requirement.proof_expectation == expectation

    requirement = need.resolution_requirement().resolution_requirement
    assert requirement is not None
    restored = EvidenceRequirement.from_mapping(requirement.id, requirement.to_mapping())
    assert restored.proof_expectation == expectation

    with pytest.raises(ValueError, match="v2/v3 cannot carry v4"):
        _need(expectation, version=3)
    with pytest.raises(ValueError, match="v4 requires"):
        _need(None, version=4)

    # Historical v3 semantics and their persisted shape remain valid and unchanged.
    legacy = _need(None, version=3)
    assert ContextNeed.from_mapping(legacy.to_mapping()) == legacy
    assert "proof_expectation" not in legacy.to_mapping()["semantics"]["satisfaction"]


def test_fixed_governed_identifier_proof_survives_planner_budget_changes() -> None:
    expectation = EvidenceProofExpectation(
        id="proof-id",
        kind="observed_identifier",
        value=IDENTIFIER,
    )
    need = _need(expectation)
    requirement = need.resolution_requirement().resolution_requirement
    assert requirement is not None
    planning_input = QueryPlanningInput(
        context_need_ref=need.id,
        need_semantics=need.semantics,
    )
    narrow = DeterministicQueryPlanningStrategy(
        config=DeterministicQueryPlanningConfig(max_query_signals=2)
    ).plan(planning_input)
    broad = DeterministicQueryPlanningStrategy(
        config=DeterministicQueryPlanningConfig(max_query_signals=16)
    ).plan(planning_input)

    matched = _candidate()
    decisions = (
        _decision(matched, requirement, query_plan=narrow),
        _decision(matched, requirement, query_plan=broad),
        _decision(matched, requirement),
    )
    assert all(d.satisfied for d in decisions)
    assert all(d.proof_status == "proven" for d in decisions)
    assert all(d.alignment_source == "governed_need_proof" for d in decisions)
    assert all(d.matched_proof_expectation_ids == ("proof-id",) for d in decisions)
    assert all(d.supporting_evidence_refs == () for d in decisions)


def test_query_match_score_or_planner_expansion_cannot_fabricate_proof() -> None:
    expectation = EvidenceProofExpectation(
        id="proof-id",
        kind="observed_identifier",
        value=IDENTIFIER,
    )
    need = _need(expectation)
    requirement = need.resolution_requirement().resolution_requirement
    assert requirement is not None
    planning_input = QueryPlanningInput(
        context_need_ref=need.id,
        need_semantics=need.semantics,
    )
    plan = DeterministicQueryPlanningStrategy().plan(planning_input)

    missing_observation = _candidate(observed=False)
    decisions = (
        _decision(missing_observation, requirement, query_plan=plan),
        _decision(missing_observation, requirement),
    )
    assert all(not d.satisfied for d in decisions)
    assert all(d.rejection_reason == "proof_not_satisfied" for d in decisions)
    assert all(d.proof_status == "not_proven" for d in decisions)
    assert all(d.matched_proof_expectation_ids == () for d in decisions)

    # Proof changes with governed expectation, not query behavior.
    mismatched = replace(
        requirement,
        proof_expectation=replace(expectation, value="different_identifier"),
    )
    assert not _decision(_candidate(), mismatched, query_plan=plan).satisfied
    assert not _decision(_candidate(source_ref=None), requirement, query_plan=plan).satisfied


def test_explicit_governed_reference_uses_canonical_source_identity_only() -> None:
    proof = EvidenceProofExpectation(
        id="reference",
        kind="governed_reference",
        value=SOURCE,
    )
    requirement = _need(proof).resolution_requirement().resolution_requirement
    assert requirement is not None
    assert _decision(_candidate(observed=False), requirement).satisfied
    assert _decision(_candidate(source_ref=None), requirement).satisfied is False
    different = replace(proof, value="repo://old-revision/src/order_service.py")
    assert not _decision(
        _candidate(), replace(requirement, proof_expectation=different)
    ).satisfied


def test_legacy_evidence_requirement_does_not_acquire_proof_semantics() -> None:
    requirement = EvidenceRequirement(
        id="legacy",
        knowledge_type="code",
        minimum_relevant=1,
        min_alignment_score=0.45,
    )
    candidate = _candidate(observed=False)
    legacy = evaluate_requirement_satisfaction(
        candidate,
        CandidateEvaluation(
            candidate_id=candidate.id,
            source_ref=candidate.source_identity,
            relevance=candidate.score,
            relevance_eligible=True,
            reference_priority=0,
            authority=0.0,
            trust=2,
            relationship_priority=0,
            knowledge_type="code",
        ),
        requirement,
    )
    assert legacy.satisfied
    assert legacy.proof_status == "not_evaluated"
    assert "proof_expectation" not in requirement.to_mapping()
