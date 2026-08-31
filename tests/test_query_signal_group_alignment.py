from __future__ import annotations

from typing import Literal

from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.ranking import CandidateEvaluation
from agentsorch.context.resolution import (
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextQuerySignalProvenance,
    EvidenceCandidate,
    EvidenceObservation,
    QueryMatchEvidence,
    QueryPlanningStrategySelection,
    QuerySignalGroup,
    evaluate_requirement_satisfaction,
)
from agentsorch.models import EvidenceRequirement


def _signal(value: str) -> QuerySignal:
    return QuerySignal(
        value=value,
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="prior_pass.evidence",
        source="observed_repository",
        section="repository",
        protected=True,
        required=True,
    )


def _plan(
    *,
    operator: Literal["all", "any"] = "any",
    separate_branches: bool = False,
) -> ContextQueryPlan:
    signals = (_signal("AlphaLookup"), _signal("BetaLookup"))
    if separate_branches:
        groups = (
            QuerySignalGroup(
                id="branch-alpha",
                operator="any",
                signal_indexes=(0,),
                source_refs=("repository-source:observer-alpha",),
                pass_index=1,
                derived_from=("need-implementation",),
            ),
            QuerySignalGroup(
                id="branch-beta",
                operator="any",
                signal_indexes=(1,),
                source_refs=("repository-source:observer-beta",),
                pass_index=1,
                derived_from=("need-implementation",),
            ),
        )
    else:
        groups = (
            QuerySignalGroup(
                id="joint-branch",
                operator=operator,
                signal_indexes=(0, 1),
                source_refs=(
                    "repository-source:observer-alpha",
                    "repository-source:observer-beta",
                ),
                pass_index=1,
                derived_from=("need-implementation",),
            ),
        )
    return ContextQueryPlan(
        id="query-plan",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="typed observed repository evidence",
        ),
        query=ContextQuery(
            exact_terms=tuple(item.value for item in signals),
            signals=signals,
        ),
        signal_provenance=tuple(
            ContextQuerySignalProvenance(
                signal_index=index,
                knowledge_kind="observed_repository",
                grounding="grounded",
                source_ref=f"repository-source:observer-{name}",
                grounding_evidence_ref=f"repository-source:observer-{name}",
                pass_index=0,
            )
            for index, name in enumerate(("alpha", "beta"))
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:query-input",
        signal_groups=groups,
        schema_version=2,
    )


def _candidate(*values: str) -> EvidenceCandidate:
    source_ref = "repository-source:independent-candidate"
    signals = tuple(_signal(value) for value in values)
    return EvidenceCandidate(
        id="independent-candidate",
        provider="fixture",
        source="src/independent.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="\n".join(f"def {value}(): pass" for value in values),
        score=0.9,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=tuple(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=value,
                source_ref=source_ref,
            )
            for value in values
        ),
        query_matches=tuple(
            QueryMatchEvidence(
                signal=signal,
                match_type="exact_structural",
                channels=("identifier_symbol",),
                matched_values=(signal.value,),
                source_ref=source_ref,
                strength=0.9,
                normalized_contribution=0.9,
            )
            for signal in signals
        ),
    )


def _evaluate(candidate: EvidenceCandidate, plan: ContextQueryPlan):
    evaluation = CandidateEvaluation(
        candidate_id=candidate.id,
        source_ref=candidate.source_identity,
        relevance=candidate.score,
        relevance_eligible=True,
        reference_priority=0,
        authority=0.0,
        trust=2,
        relationship_priority=0,
        knowledge_type="code",
    )
    requirement = EvidenceRequirement(
        id="need-implementation",
        knowledge_type="code",
        minimum_relevant=1,
        capabilities=("implementation",),
        min_alignment_score=0.45,
    )
    return evaluate_requirement_satisfaction(
        candidate,
        evaluation,
        requirement,
        query=plan.query,
        query_plan=plan,
        retrieved_for_need=True,
        causally_associated=True,
        native_need_evaluation=True,
    )


def test_alternative_observation_branches_do_not_dilute_a_strong_match() -> None:
    plan = _plan(separate_branches=True)

    decision = _evaluate(_candidate("BetaLookup"), plan)

    assert decision.satisfied is True
    assert decision.alignment_score == 0.9
    assert decision.alignment_source == "query_signal_groups"


def test_conjunctive_group_requires_every_signal_to_match_coherently() -> None:
    plan = _plan(operator="all")

    partial = _evaluate(_candidate("AlphaLookup"), plan)
    complete = _evaluate(_candidate("AlphaLookup", "BetaLookup"), plan)

    assert partial.satisfied is False
    assert partial.alignment_score == 0.0
    assert partial.rejection_reason == "insufficient_alignment"
    assert complete.satisfied is True
    assert complete.alignment_score == 0.9


def test_query_plan_round_trip_preserves_grouping_and_alignment_semantics() -> None:
    plan = _plan(separate_branches=True)
    candidate = _candidate("BetaLookup")

    replayed = ContextQueryPlan.from_mapping(plan.to_mapping())

    assert replayed.signal_groups == plan.signal_groups
    assert _evaluate(candidate, replayed) == _evaluate(candidate, plan)


def test_legacy_flat_query_plan_remains_readable_without_invented_groups() -> None:
    grouped = _plan(separate_branches=True)
    mapping = grouped.to_mapping()
    mapping["schema_version"] = 1
    mapping.pop("signal_groups")

    legacy = ContextQueryPlan.from_mapping(mapping)

    assert legacy.schema_version == 1
    assert legacy.signal_groups == ()
