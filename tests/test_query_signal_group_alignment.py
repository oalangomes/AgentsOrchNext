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


def test_alternative_observation_branches_do_not_grant_need_alignment() -> None:
    plan = _plan(separate_branches=True)

    decision = _evaluate(_candidate("BetaLookup"), plan)

    assert decision.satisfied is False
    assert decision.alignment_score == 0.0
    assert decision.alignment_source == "query_signal_groups"


def test_conjunctive_observation_group_remains_non_authoritative_when_complete() -> None:
    plan = _plan(operator="all")

    partial = _evaluate(_candidate("AlphaLookup"), plan)
    complete = _evaluate(_candidate("AlphaLookup", "BetaLookup"), plan)

    assert partial.satisfied is False
    assert partial.alignment_score == 0.0
    assert partial.rejection_reason == "insufficient_alignment"
    assert complete.satisfied is False
    assert complete.alignment_score == 0.0
    assert complete.rejection_reason == "insufficient_alignment"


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


def _plan_with_observed_pivot_and_need_support() -> ContextQueryPlan:
    observed = _signal("ObservedLookup")
    need_signal = QuerySignal(
        value="catalog implementation",
        type="semantic",
        classification="semantic_phrase",
        priority=80,
        weight=0.8,
        origin="context_need.objective",
        source="context-need:implementation",
        section="context_need",
    )
    return ContextQueryPlan(
        id="query-plan-with-need-support",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="typed observed repository evidence with Need support",
        ),
        query=ContextQuery(
            exact_terms=(observed.value,),
            semantic_terms=(need_signal.value,),
            signals=(observed, need_signal),
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="observed_repository",
                grounding="grounded",
                source_ref="repository-source:observer",
                grounding_evidence_ref="repository-source:observer",
                pass_index=0,
            ),
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="planner_inferred_alias",
                grounding="ungrounded",
                source_ref="context-need:implementation",
                pass_index=1,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:query-input-with-need-support",
        signal_groups=(
            QuerySignalGroup(
                id="observed-branch",
                operator="any",
                signal_indexes=(0,),
                source_refs=("repository-source:observer",),
                pass_index=1,
            ),
            QuerySignalGroup(
                id="need-branch",
                operator="any",
                signal_indexes=(1,),
                source_refs=("context-need:implementation",),
                pass_index=1,
            ),
        ),
        schema_version=2,
    )


def _candidate_with_observed_pivot(*, need_support: bool) -> EvidenceCandidate:
    source_ref = "repository-source:independent-candidate"
    plan = _plan_with_observed_pivot_and_need_support()
    observed, need_signal = plan.query.signals
    matches = [
        QueryMatchEvidence(
            signal=observed,
            match_type="exact_structural",
            channels=("identifier_symbol",),
            matched_values=(observed.value,),
            source_ref=source_ref,
            strength=0.95,
            normalized_contribution=0.95,
        )
    ]
    if need_support:
        matches.append(
            QueryMatchEvidence(
                signal=need_signal,
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=(need_signal.value,),
                source_ref=source_ref,
                strength=0.8,
                normalized_contribution=0.8,
            )
        )
    return EvidenceCandidate(
        id="candidate-with-observed-pivot",
        provider="fixture",
        source="src/catalog.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="def ObservedLookup(): pass",
        score=0.9,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=observed.value,
                source_ref=source_ref,
            ),
        ),
        query_matches=tuple(matches),
    )


def test_observed_exact_pivot_does_not_replace_need_alignment() -> None:
    plan = _plan_with_observed_pivot_and_need_support()

    pivot_only = _evaluate(
        _candidate_with_observed_pivot(need_support=False),
        plan,
    )
    supported = _evaluate(
        _candidate_with_observed_pivot(need_support=True),
        plan,
    )

    assert pivot_only.grounded is True
    assert pivot_only.grounding_reason == "grounded_query_signal_observed"
    assert pivot_only.satisfied is False
    assert pivot_only.alignment_score == 0.0
    assert pivot_only.rejection_reason == "insufficient_alignment"

    assert supported.grounded is True
    assert supported.satisfied is False
    assert supported.alignment_score == 0.0
    assert supported.alignment_source == "query_signal_groups"


def _protected_need_plan() -> ContextQueryPlan:
    observed = _signal("ObservedLookup")
    medication = QuerySignal(
        value="medication",
        type="semantic",
        classification="semantic_term",
        priority=72,
        weight=0.72,
        origin="context_need_subject",
        source="identifier_derived",
        section="functional_objective",
        protected=True,
        derived_from="get_medication_history",
    )
    history = QuerySignal(
        value="history",
        type="semantic",
        classification="semantic_term",
        priority=72,
        weight=0.72,
        origin="context_need_subject",
        source="identifier_derived",
        section="functional_objective",
        protected=True,
        derived_from="get_medication_history",
    )
    broad = QuerySignal(
        value="be reused",
        type="semantic",
        classification="semantic_phrase",
        priority=95,
        weight=0.95,
        origin="context_need_question",
        source="user",
        section="functional_objective",
    )
    signals = (observed, medication, history, broad)
    return ContextQueryPlan(
        id="protected-need-plan",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="protected Need grouping fixture",
        ),
        query=ContextQuery(
            exact_terms=(observed.value,),
            semantic_terms=(medication.value, history.value, broad.value),
            signals=signals,
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="observed_repository",
                grounding="grounded",
                source_ref="repository-source:observer",
                grounding_evidence_ref="repository-source:observer",
                pass_index=0,
            ),
            *tuple(
                ContextQuerySignalProvenance(
                    signal_index=index,
                    knowledge_kind="planner_inferred_alias",
                    grounding="ungrounded",
                    source_ref="context-need:implementation",
                    pass_index=1,
                )
                for index in (1, 2, 3)
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:protected-need-plan",
        signal_groups=(
            QuerySignalGroup(
                id="observed-branch",
                operator="any",
                signal_indexes=(0,),
                source_refs=("repository-source:observer",),
                pass_index=0,
            ),
            QuerySignalGroup(
                id="protected-identifier-branch",
                operator="all",
                signal_indexes=(1, 2),
                source_refs=("context-need:implementation",),
                pass_index=1,
                derived_from=("get_medication_history",),
            ),
            QuerySignalGroup(
                id="broad-need-branch",
                operator="any",
                signal_indexes=(3,),
                source_refs=("context-need:implementation",),
                pass_index=1,
            ),
        ),
        schema_version=2,
    )


def _candidate_for_protected_plan(
    *,
    include_protected: bool,
    include_broad: bool,
) -> EvidenceCandidate:
    plan = _protected_need_plan()
    observed, medication, history, broad = plan.query.signals
    source_ref = "repository-source:independent-protected-candidate"
    matches = [
        QueryMatchEvidence(
            signal=observed,
            match_type="exact_structural",
            channels=("identifier_symbol",),
            matched_values=(observed.value,),
            source_ref=source_ref,
            strength=0.98,
            normalized_contribution=0.98,
        )
    ]
    if include_protected:
        matches.extend(
            QueryMatchEvidence(
                signal=signal,
                match_type="structural",
                channels=("semantic_content",),
                matched_values=(signal.value,),
                source_ref=source_ref,
                strength=0.72,
                normalized_contribution=0.72,
            )
            for signal in (medication, history)
        )
    if include_broad:
        matches.append(
            QueryMatchEvidence(
                signal=broad,
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=(broad.value,),
                source_ref=source_ref,
                strength=0.95,
                normalized_contribution=0.95,
            )
        )
    return EvidenceCandidate(
        id="protected-candidate",
        provider="fixture",
        source="src/protected.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="def ObservedLookup(): pass",
        score=0.9,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=observed.value,
                source_ref=source_ref,
            ),
        ),
        query_matches=tuple(matches),
    )


def test_planner_semantics_cannot_authorize_observed_repository_grounding() -> None:
    plan = _protected_need_plan()

    broad_only = _evaluate(
        _candidate_for_protected_plan(
            include_protected=False,
            include_broad=True,
        ),
        plan,
    )
    protected_aliases = _evaluate(
        _candidate_for_protected_plan(
            include_protected=True,
            include_broad=False,
        ),
        plan,
    )

    assert broad_only.grounded is True
    assert broad_only.alignment_score == 0.0
    assert broad_only.satisfied is False
    assert broad_only.rejection_reason == "insufficient_alignment"

    assert protected_aliases.grounded is True
    assert protected_aliases.alignment_score == 0.0
    assert protected_aliases.satisfied is False
    assert protected_aliases.rejection_reason == "insufficient_alignment"


def test_requested_identifier_remains_authoritative_with_observed_grounding() -> None:
    observed = _signal("ObservedLookup")
    requested = QuerySignal(
        value="MedicationHistoryService",
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="requested_identifier",
        source="context-need:implementation",
        section="requested_identifier",
        protected=True,
        required=True,
    )
    plan = ContextQueryPlan(
        id="requested-identifier-plan",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="lifecycle requested identifier fixture",
        ),
        query=ContextQuery(
            exact_terms=(requested.value, observed.value),
            signals=(requested, observed),
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="requested_identifier",
                grounding="ungrounded",
                source_ref="context-need:implementation",
            ),
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="observed_repository",
                grounding="grounded",
                source_ref="repository-source:observer",
                grounding_evidence_ref="repository-source:observer",
                pass_index=0,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:requested-identifier-plan",
        signal_groups=(
            QuerySignalGroup(
                id="requested-identifier",
                operator="any",
                signal_indexes=(0,),
                source_refs=("context-need:implementation",),
            ),
            QuerySignalGroup(
                id="observed-branch",
                operator="any",
                signal_indexes=(1,),
                source_refs=("repository-source:observer",),
                pass_index=0,
            ),
        ),
        schema_version=2,
    )
    source_ref = "repository-source:requested-candidate"
    candidate = EvidenceCandidate(
        id="requested-candidate",
        provider="fixture",
        source="src/MedicationHistoryService.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="class MedicationHistoryService: pass\ndef ObservedLookup(): pass",
        score=0.9,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=requested.value,
                source_ref=source_ref,
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=observed.value,
                source_ref=source_ref,
            ),
        ),
        query_matches=(
            QueryMatchEvidence(
                signal=requested,
                match_type="exact_structural",
                channels=("identifier_symbol",),
                matched_values=(requested.value,),
                source_ref=source_ref,
                strength=1.0,
                normalized_contribution=1.0,
            ),
            QueryMatchEvidence(
                signal=observed,
                match_type="exact_structural",
                channels=("identifier_symbol",),
                matched_values=(observed.value,),
                source_ref=source_ref,
                strength=0.9,
                normalized_contribution=0.9,
            ),
        ),
    )

    decision = _evaluate(candidate, plan)

    assert decision.grounded is True
    assert decision.satisfied is True
    assert decision.alignment_score == 1.0
    assert decision.alignment_source == "query_signal_groups"
