"""Architectural invariants for ContextNeed and acquisition boundaries.

The current contract cannot yet express Need-owned proof predicates independently
from ``ContextQueryPlan``.  Satisfaction invariants that require that missing
contract belong to the acceptance criteria in the foundation review instead of
being encoded here through planner-specific assertions.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSatisfactionRequirements,
    ContextNeedSemantics,
    ContextQueryPlan,
    QueryPlanningInput,
)
from agentsorch.knowledge.search import SearchIntent
from agentsorch.lifecycle.configured import ContextNeed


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


def test_query_planning_input_round_trip_preserves_full_need_semantics() -> None:
    """Query planning receives a lossless snapshot of the canonical Need."""

    planning_input = _planning_input(
        "existing read-only medication usage history",
        need_id="need-rich-natural-language",
    )
    restored = QueryPlanningInput.from_mapping(planning_input.to_mapping())

    assert restored.need_semantics == planning_input.need_semantics


def test_resolution_requirement_preserves_full_need_semantics() -> None:
    """The lifecycle-to-Resolver boundary preserves canonical Need semantics."""

    semantics = _planning_input("checkout authorization").need_semantics
    need = ContextNeed(
        id="need-resolution-boundary",
        demand_id="demand-foundation",
        lifecycle_instance_id="lifecycle-foundation",
        stage_instance_id="stage-foundation",
        kind="repository_source",
        requirement="required",
        schema_version=3,
        semantics=semantics,
    )

    requirement = need.resolution_requirement()

    assert requirement.need_semantics == semantics
    assert requirement.scope_ref == semantics.scope.scope_ref


def _search_intent_from_plan(plan: ContextQueryPlan) -> SearchIntent:
    return SearchIntent(
        exact_terms=plan.query.exact_terms,
        semantic_terms=plan.query.semantic_terms,
        hints=plan.query.hints,
        signals=plan.query.signals,
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "provider-facing acquisition currently flattens ContextQueryPlan "
        "signal-group semantics"
    ),
)
def test_provider_facing_acquisition_distinguishes_query_group_semantics() -> None:
    """Conjunctive and alternative branches must not become the same request."""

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
    assert _search_intent_from_plan(plan).to_mapping() != _search_intent_from_plan(
        alternative
    ).to_mapping()
