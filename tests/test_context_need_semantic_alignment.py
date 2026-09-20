"""Fixed-candidate proof for ContextNeed-owned semantic alignment."""

from __future__ import annotations

from dataclasses import replace

import pytest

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
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.models import EvidenceRequirement


def _semantic_signal(value: str, *, origin: str = "context_need_subject") -> QuerySignal:
    return QuerySignal(
        value=value,
        type="semantic",
        classification="semantic_term",
        priority=80,
        weight=0.8,
        origin=origin,
        source="identifier_derived",
        section="functional_objective",
        derived_from="get_medication_history",
        protected=True,
    )


def _observed_signal() -> QuerySignal:
    return QuerySignal(
        value="listMedicationUsages",
        type="exact",
        classification="exact_identifier",
        priority=98,
        weight=0.98,
        origin="observed_repository",
        source="repository-source:observer",
        section="observed",
        protected=True,
    )


def _plan(*, semantic_kind: str = "context_need_semantic") -> ContextQueryPlan:
    observed = _observed_signal()
    medication = _semantic_signal("medication")
    history = _semantic_signal("history")
    signals = (observed, medication, history)
    return ContextQueryPlan(
        id="fixed-candidate-need-semantic-plan",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="fixed candidate semantic alignment proof",
        ),
        query=ContextQuery(
            exact_terms=(observed.value,),
            semantic_terms=(medication.value, history.value),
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
                    knowledge_kind=semantic_kind,  # type: ignore[arg-type]
                    grounding="ungrounded",
                    source_ref="context-need:implementation",
                    pass_index=0,
                )
                for index in (1, 2)
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:fixed-candidate",
        signal_groups=(
            QuerySignalGroup(
                id="observed-repository-branch",
                operator="any",
                signal_indexes=(0,),
                source_refs=("repository-source:observer",),
                pass_index=0,
            ),
            QuerySignalGroup(
                id="context-need-semantic-branch",
                operator="all",
                signal_indexes=(1, 2),
                source_refs=("context-need:implementation",),
                pass_index=0,
                derived_from=("get_medication_history",),
            ),
        ),
        schema_version=3,
    )


def _candidate(
    *,
    source_ref: str,
    subject_match_evidence: bool = True,
    include_observation: bool = True,
    query_alignment_score: float | None = None,
) -> EvidenceCandidate:
    plan = _plan()
    observed, medication, history = plan.query.signals
    matched = [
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
    if subject_match_evidence:
        matched.extend(
            QueryMatchEvidence(
                signal=signal,
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=(signal.value,),
                source_ref=source_ref,
                strength=0.8,
                normalized_contribution=0.8,
            )
            for signal in (medication, history)
        )
    observations = (
        (
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=observed.value,
                source_ref=source_ref,
            ),
        )
        if include_observation
        else ()
    )
    return EvidenceCandidate(
        id=f"candidate:{source_ref}",
        provider="fixed-fixture",
        source="src/medication.py",
        source_ref=source_ref,
        knowledge_type="code",
        content="medication history implementation",
        score=0.95,
        query_alignment_score=query_alignment_score,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=observations,
        query_matches=tuple(matched),
    )


def _evaluate(
    candidate: EvidenceCandidate,
    plan: ContextQueryPlan,
    *,
    requirement: EvidenceRequirement | None = None,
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
        requirement
        or EvidenceRequirement(
            id="need-implementation",
            knowledge_type="code",
            minimum_relevant=1,
            capabilities=("implementation",),
            min_alignment_score=0.45,
        ),
        query=plan.query,
        query_plan=plan,
        retrieved_for_need=True,
        causally_associated=True,
        native_need_evaluation=True,
    )


def test_independent_grounding_and_subject_provenance_change_only_alignment_path() -> None:
    plan = _plan()
    controller = _evaluate(
        _candidate(source_ref="repository-source:controller"), plan
    )

    assert controller.grounded is True
    assert controller.grounding_reason == "grounded_query_signal_observed"
    assert controller.alignment_score == 0.8
    assert controller.alignment_source == "query_signal_groups"
    assert controller.satisfied is True


def test_need_semantic_provenance_round_trips_only_in_context_query_plan_v3() -> None:
    plan = _plan()
    mapping = plan.to_mapping()

    validate_canonical_contract(
        "context-query-plan.schema.json", mapping, version=3
    )
    restored = ContextQueryPlan.from_mapping(mapping)

    assert restored == plan
    assert all(
        item.knowledge_kind == "context_need_semantic"
        for item in restored.signal_provenance[1:]
    )

    legacy_mapping = mapping
    legacy_mapping["schema_version"] = 2
    with pytest.raises(
        ValueError,
        match="ContextNeed semantic provenance requires ContextQueryPlan v3",
    ):
        ContextQueryPlan.from_mapping(legacy_mapping)


def test_need_semantic_provenance_rejects_grounding_claims() -> None:
    with pytest.raises(ValueError, match="ContextNeed semantic signal must remain ungrounded"):
        ContextQuerySignalProvenance(
            signal_index=0,
            knowledge_kind="context_need_semantic",
            grounding="grounded",
            source_ref="context-need:implementation",
            grounding_evidence_ref="repository-source:controller",
        )


def test_need_semantic_provenance_rejects_non_subject_lineage() -> None:
    plan = _plan()
    semantic = _semantic_signal("medication", origin="context_need_question")

    with pytest.raises(
        ValueError,
        match="ContextNeed semantic provenance must be a subject signal",
    ):
        ContextQueryPlan(
            **{
                **plan.__dict__,
                "query": ContextQuery(
                    exact_terms=plan.query.exact_terms,
                    semantic_terms=(semantic.value, plan.query.signals[2].value),
                    signals=(plan.query.signals[0], semantic, plan.query.signals[2]),
                ),
            }
        )


def test_subject_alignment_does_not_bypass_observed_repository_self_grounding() -> None:
    plan = _plan()
    service = _evaluate(
        _candidate(source_ref="repository-source:observer"), plan
    )

    assert service.alignment_score == 0.8
    assert service.grounded is False
    assert service.grounding_reason == "observed_repository_self_grounding_rejected"
    assert service.satisfied is False
    assert service.rejection_reason == "insufficient_grounding"


def test_subject_alignment_does_not_create_test_need_grounding_or_relationships(
) -> None:
    plan = _plan()
    controller = _evaluate(
        _candidate(source_ref="repository-source:controller"), plan
    )
    service = _evaluate(
        _candidate(source_ref="repository-source:observer"), plan
    )
    test_candidate = replace(
        _candidate(
            source_ref="repository-source:tests",
            include_observation=False,
        ),
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
    )
    tests = _evaluate(
        test_candidate,
        plan,
        requirement=EvidenceRequirement(
            id="need-tests",
            knowledge_type="code",
            minimum_relevant=1,
            capabilities=("tests",),
            min_alignment_score=0.45,
        ),
    )

    assert controller.alignment_score == 0.8
    assert controller.satisfied is True
    assert service.grounded is False
    assert service.grounding_reason == "observed_repository_self_grounding_rejected"
    assert tests.alignment_score == 0.8
    assert tests.grounded is False
    assert tests.satisfied is False
    assert tests.rejection_reason == "insufficient_grounding"
    assert test_candidate.relationships == ()
    assert test_candidate.resolved_via_relationships == ()


def test_subject_alignment_requires_candidate_specific_query_match_evidence() -> None:
    decision = _evaluate(
        _candidate(
            source_ref="repository-source:controller",
            subject_match_evidence=False,
            query_alignment_score=1.0,
        ),
        _plan(),
    )

    assert decision.grounded is True
    assert decision.alignment_score == 0.0
    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_alignment"


def test_subject_alignment_without_grounding_remains_unsatisfied() -> None:
    decision = _evaluate(
        _candidate(
            source_ref="repository-source:controller",
            include_observation=False,
        ),
        _plan(),
    )

    assert decision.alignment_score == 0.8
    assert decision.grounded is False
    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_grounding"


@pytest.mark.parametrize(
    "origin",
    ("context_need_question", "context_need_objective", "repository_alias", "planner"),
)
def test_non_subject_semantic_origins_cannot_gain_need_alignment(origin: str) -> None:
    plan = _plan(semantic_kind="planner_inferred_alias")
    aliases = tuple(
        _semantic_signal(signal.value, origin=origin)
        for signal in plan.query.signals[1:]
    )
    plan = ContextQueryPlan(
        **{
            **plan.__dict__,
            "query": ContextQuery(
                exact_terms=plan.query.exact_terms,
                semantic_terms=tuple(signal.value for signal in aliases),
                signals=(plan.query.signals[0], *aliases),
            ),
        }
    )
    decision = _evaluate(_candidate(source_ref="repository-source:controller"), plan)

    assert decision.grounded is True
    assert decision.alignment_score == 0.0
    assert decision.satisfied is False


def _decomposed_identifier_plan() -> ContextQueryPlan:
    observed = _observed_signal()
    raw = QuerySignal(
        value="get_medication_history",
        type="semantic",
        classification="semantic_term",
        priority=96,
        weight=0.96,
        origin="context_need_subject",
        source="user",
        section="functional_objective",
        signals=("explicit_identifier",),
    )
    medication = _semantic_signal("medication")
    history = _semantic_signal("history")
    signals = (observed, raw, medication, history)
    return ContextQueryPlan(
        id="fixed-candidate-decomposed-identifier-plan",
        context_need_ref="need-implementation",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="decomposed identifier semantic alignment proof",
        ),
        query=ContextQuery(
            exact_terms=(observed.value,),
            semantic_terms=(raw.value, medication.value, history.value),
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
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="planner_inferred_alias",
                grounding="ungrounded",
                source_ref="context-need:implementation",
                pass_index=0,
            ),
            ContextQuerySignalProvenance(
                signal_index=2,
                knowledge_kind="context_need_semantic",
                grounding="ungrounded",
                source_ref="context-need:implementation",
                pass_index=0,
            ),
            ContextQuerySignalProvenance(
                signal_index=3,
                knowledge_kind="context_need_semantic",
                grounding="ungrounded",
                source_ref="context-need:implementation",
                pass_index=0,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:implementation",),
        ),
        input_digest="sha256:fixed-candidate-decomposed-identifier",
        signal_groups=(
            QuerySignalGroup(
                id="observed-repository-branch",
                operator="any",
                signal_indexes=(0,),
                source_refs=("repository-source:observer",),
                pass_index=0,
            ),
            QuerySignalGroup(
                id="context-need-semantic-branch",
                operator="all",
                signal_indexes=(2, 3),
                source_refs=("context-need:implementation",),
                pass_index=0,
                derived_from=("get_medication_history",),
            ),
            QuerySignalGroup(
                id="need-broad",
                operator="any",
                signal_indexes=(1,),
                source_refs=("context-need:implementation",),
                pass_index=0,
            ),
        ),
        schema_version=3,
    )


def _decomposed_candidate(*, match_raw: bool, match_components: bool) -> EvidenceCandidate:
    plan = _decomposed_identifier_plan()
    observed, raw, medication, history = plan.query.signals
    matches = [
        QueryMatchEvidence(
            signal=observed,
            match_type="exact_structural",
            channels=("identifier_symbol",),
            matched_values=(observed.value,),
            source_ref="repository-source:controller",
            strength=0.95,
            normalized_contribution=0.95,
        )
    ]
    if match_raw:
        matches.append(
            QueryMatchEvidence(
                signal=raw,
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=(raw.value,),
                source_ref="repository-source:controller",
                strength=0.9,
                normalized_contribution=0.9,
            )
        )
    if match_components:
        matches.extend(
            QueryMatchEvidence(
                signal=signal,
                match_type="semantic",
                channels=("semantic_content",),
                matched_values=(signal.value,),
                source_ref="repository-source:controller",
                strength=0.8,
                normalized_contribution=0.8,
            )
            for signal in (medication, history)
        )
    return EvidenceCandidate(
        id="candidate:repository-source:controller",
        provider="fixed-fixture",
        source="src/medication.py",
        source_ref="repository-source:controller",
        knowledge_type="code",
        content="medication history implementation",
        score=0.95,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=observed.value,
                source_ref="repository-source:controller",
            ),
        ),
        query_matches=tuple(matches),
    )


def test_decomposed_need_components_can_align_without_raw_identifier_match() -> None:
    decision = _evaluate(
        _decomposed_candidate(match_raw=False, match_components=True),
        _decomposed_identifier_plan(),
    )

    assert decision.grounded is True
    assert decision.alignment_score == 0.8
    assert decision.alignment_source == "query_signal_groups"
    assert decision.satisfied is True


def test_raw_identifier_match_alone_cannot_grant_decomposed_need_alignment() -> None:
    decision = _evaluate(
        _decomposed_candidate(match_raw=True, match_components=False),
        _decomposed_identifier_plan(),
    )

    assert decision.grounded is True
    assert decision.alignment_score == 0.0
    assert decision.satisfied is False
    assert decision.rejection_reason == "insufficient_alignment"
