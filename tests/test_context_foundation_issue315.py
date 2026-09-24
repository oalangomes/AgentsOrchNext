"""Foundation invariants discovered by the #315 Context Resolution audit.

These tests are deliberately about governed semantic properties, not benchmark
ground truth or backend ranking.  Known contract gaps are strict xfails so this
audit PR can stay green while making the missing guarantee executable.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.query.strategies import (
    DeterministicQueryPlanningConfig,
    DeterministicQueryPlanningStrategy,
)
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSatisfactionRequirements,
    ContextNeedSemantics,
    QueryPlanningInput,
)
from agentsorch.knowledge.embedding import ProjectionV3EmbeddingSerializer
from agentsorch.knowledge.projection_semantics import typed_query_entries
from agentsorch.knowledge.search import SearchIntent


def _planning_input(
    subject: str,
    *,
    need_id: str = "need-foundation",
    question: str | None = None,
) -> QueryPlanningInput:
    return QueryPlanningInput(
        context_need_ref=need_id,
        need_semantics=ContextNeedSemantics(
            subject=subject,
            question=question or f"Find governed evidence for {subject}",
            scope=ContextNeedScope(scope_ref="stage:foundation"),
            satisfaction=ContextNeedSatisfactionRequirements(
                minimum_relevant=1,
                target=1,
                priority=100,
                min_alignment_score=0.45,
            ),
        ),
    )


def _need_owned_semantic_values(subject: str) -> tuple[str, ...]:
    plan = DeterministicQueryPlanningStrategy().plan(_planning_input(subject))
    return tuple(
        plan.query.signals[item.signal_index].value
        for item in plan.signal_provenance
        if item.knowledge_kind == "context_need_semantic"
    )


@pytest.mark.parametrize(
    "subject",
    (
        "checkout authorization",
        "medication usage history",
        pytest.param(
            "read-only medication usage history",
            marks=pytest.mark.xfail(
                strict=True,
                reason="#315 F-018: qualified natural-language Need loses its semantic basis",
            ),
        ),
        pytest.param(
            "existing read-only medication usage history",
            marks=pytest.mark.xfail(
                strict=True,
                reason="#315 F-018: longer natural-language Need loses its semantic basis",
            ),
        ),
        pytest.param(
            "identify components that depend on the checkout policy contract",
            marks=pytest.mark.xfail(
                strict=True,
                reason="#315 F-018: sentence-shaped Need loses its semantic basis",
            ),
        ),
    ),
)
def test_natural_language_subject_never_loses_all_need_owned_semantic_basis(
    subject: str,
) -> None:
    """Adding ordinary semantic detail must not erase the governed Need meaning."""

    assert _need_owned_semantic_values(subject)


def test_default_batch_planning_preserves_need_owned_semantic_basis_for_short_needs() -> None:
    """Sibling Needs may share retrieval budget without erasing canonical meaning."""

    strategy = DeterministicQueryPlanningStrategy()
    inputs = (
        _planning_input("checkout authorization", need_id="need-checkout"),
        _planning_input("order history", need_id="need-order-history"),
    )

    alone = tuple(strategy.plan(item) for item in inputs)
    together = strategy.plan_many(inputs)

    for independent, batched in zip(alone, together, strict=True):
        independent_values = {
            independent.query.signals[item.signal_index].value.casefold()
            for item in independent.signal_provenance
            if item.knowledge_kind == "context_need_semantic"
        }
        batched_values = {
            batched.query.signals[item.signal_index].value.casefold()
            for item in batched.signal_provenance
            if item.knowledge_kind == "context_need_semantic"
        }
        assert independent_values
        assert batched_values
        assert batched_values.issubset(independent_values)


def test_query_planning_input_keeps_full_need_semantics_outside_query_signals() -> None:
    """The canonical Need snapshot remains lossless even when its retrieval plan is lossy."""

    planning_input = _planning_input(
        "existing read-only medication usage history",
        need_id="need-rich-natural-language",
    )
    restored = QueryPlanningInput.from_mapping(planning_input.to_mapping())

    assert restored.need_semantics == planning_input.need_semantics
    assert restored.need_semantics.subject == "existing read-only medication usage history"


def _search_intent_from_plan(plan) -> SearchIntent:
    return SearchIntent(
        exact_terms=plan.query.exact_terms,
        semantic_terms=plan.query.semantic_terms,
        hints=plan.query.hints,
        signals=plan.query.signals,
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "#315 F-001/F-002: provider-facing acquisition currently flattens "
        "ContextQueryPlan signal-group semantics"
    ),
)
def test_provider_facing_acquisition_distinguishes_query_group_semantics() -> None:
    """Conjunctive and alternative investigation branches must not be silently identical."""

    plan = DeterministicQueryPlanningStrategy().plan(
        _planning_input("get_order_history", need_id="need-group-fidelity")
    )
    group_index = next(
        index for index, group in enumerate(plan.signal_groups) if group.operator == "all"
    )
    alternative_groups = list(plan.signal_groups)
    alternative_groups[group_index] = replace(
        alternative_groups[group_index],
        operator="any",
    )
    alternative = replace(plan, signal_groups=tuple(alternative_groups))

    assert plan.query == alternative.query
    assert plan.signal_groups != alternative.signal_groups

    original_intent = _search_intent_from_plan(plan)
    alternative_intent = _search_intent_from_plan(alternative)

    assert original_intent.to_mapping() != alternative_intent.to_mapping()


@pytest.mark.xfail(
    strict=True,
    reason=(
        "#315: retrieval signal budget/question expansion can currently erase "
        "the Need-owned semantic basis used by Satisfaction"
    ),
)
def test_retrieval_budget_cannot_erase_need_owned_semantic_proof_basis() -> None:
    """Acquisition budget may reduce breadth, never the semantic fact to be proved."""

    planning_input = _planning_input(
        "checkout authorization",
        need_id="need-budget-invariance",
        question=(
            "Locate authorization enforcement boundaries and checkout command "
            "integration behavior"
        ),
    )
    plan = DeterministicQueryPlanningStrategy(
        config=DeterministicQueryPlanningConfig(max_query_signals=1)
    ).plan(planning_input)

    assert any(
        item.knowledge_kind == "context_need_semantic"
        for item in plan.signal_provenance
    )


def test_dense_and_lexical_channels_currently_interpret_signal_weighting_differently() -> None:
    """Record the current backend-neutral fidelity asymmetry without prescribing a fix."""

    baseline_signal = QuerySignal(
        value="medication usage history",
        type="semantic",
        classification="functional_objective",
        priority=60,
        weight=0.60,
        origin="context_need_subject",
        source="user",
        section="functional_objective",
    )
    preferred_signal = replace(
        baseline_signal,
        priority=95,
        weight=0.95,
        protected=True,
    )
    baseline = SearchIntent(
        semantic_terms=(baseline_signal.value,),
        signals=(baseline_signal,),
    )
    preferred = SearchIntent(
        semantic_terms=(preferred_signal.value,),
        signals=(preferred_signal,),
    )

    serializer = ProjectionV3EmbeddingSerializer()

    # Dense query text preserves value/type ordering, not priority/weight/protection.
    assert serializer.serialize_query(baseline) == serializer.serialize_query(preferred)

    # Lexical typed-query compilation uses those fields as ranking multipliers.
    baseline_entry = typed_query_entries(baseline)[0]
    preferred_entry = typed_query_entries(preferred)[0]
    assert baseline_entry[:2] == preferred_entry[:2]
    assert baseline_entry[2] != preferred_entry[2]
