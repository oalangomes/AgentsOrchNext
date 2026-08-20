from __future__ import annotations

import pytest

from agentsorch.context.resolution import build_context_query
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.context.query.planning import QueryPlanningPolicy


def _state() -> CanonicalContextState:
    return CanonicalContextState(
        run_id="run-query",
        demand_id="demand-query",
        plan_id="plan-query",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()


def test_query_planner_selects_by_value_and_explains_discards() -> None:
    generic = " ".join(["implemente seguindo as instruções e preserve o comportamento"] * 8)
    demand = Demand(
        id="demand-query",
        repository="owner/NeuroTrack",
        goal=(
            f"{generic}. External assistants precisam consultar medication history pelo "
            "identifier tardio get_medication_history conforme #1387."
        ),
    )

    query = build_context_query(
        demand=demand,
        state=_state(),
        repository="owner/NeuroTrack",
        repository_identity_terms=("NeuroTrack",),
        domain_terms=("medication", "history"),
        limit=5,
    )

    assert "get_medication_history" in query.exact_terms
    assert any("medication history" == item.casefold() for item in query.semantic_terms)
    assert "NeuroTrack" not in query.terms
    assert "NeuroTrack" in query.hints
    assert query.references[0].source_ref == "github://owner/NeuroTrack/issues/1387"
    assert query.planning is not None
    by_value = {item.value.casefold(): item for item in query.planning.considered}
    assert by_value["implemente"].reason == "low_information"
    assert by_value["implemente"].selected is False
    assert by_value["get_medication_history"].classification == "exact_identifier"


def test_query_planner_is_deterministic_and_stable_under_generic_rewording() -> None:
    first = Demand(
        id="demand-query",
        goal="Please implement external assistants medication history via get_medication_history",
    )
    second = Demand(
        id="demand-query",
        goal="Ensure external assistants medication history using get_medication_history",
    )

    query_a = build_context_query(demand=first, state=_state(), limit=6)
    query_b = build_context_query(demand=second, state=_state(), limit=6)
    query_repeat = build_context_query(demand=first, state=_state(), limit=6)

    assert query_a.exact_terms == query_b.exact_terms
    assert query_a.semantic_terms == query_b.semantic_terms
    assert query_a.to_mapping() == query_repeat.to_mapping()


@pytest.mark.parametrize(
    "identifier",
    ("get_medication_history", "getMedicationHistory", "GetMedicationHistory"),
)
def test_identifier_concepts_receive_bounded_protected_slots(identifier: str) -> None:
    query = build_context_query(
        demand=Demand(
            id="demand-query",
            goal=(
                f"Implement {identifier} with broad architectural orchestration, "
                "delivery governance, observability, compatibility, and documentation"
            ),
        ),
        state=_state(),
        limit=3,
    )

    assert query.exact_terms == (identifier,)
    assert {item.casefold() for item in query.semantic_terms} == {
        "medication",
        "history",
    }
    assert query.planning is not None
    by_value = {item.value.casefold(): item for item in query.planning.considered}
    assert by_value[identifier.casefold()].budget_decision == (
        "protected_exact_identifier_slot"
    )
    for concept in ("medication", "history"):
        consideration = by_value[concept]
        assert consideration.protected is True
        assert consideration.required is False
        assert consideration.derived_from == identifier
        assert consideration.budget_decision == "protected_identifier_concept_slot"
    assert any(
        item.budget_decision == "query_budget_exhausted"
        for item in query.planning.considered
        if not item.selected and item.destination == "semantic"
    )
    signals = {item.value.casefold(): item for item in query.signals}
    assert signals[identifier.casefold()].required is True
    assert signals["medication"].weight == 0.72
    assert signals["history"].protected is True


def test_generic_repository_scope_is_a_hint_not_a_competing_lexical_term() -> None:
    query = build_context_query(
        demand=Demand(
            id="demand-query",
            goal=(
                "Search this repository/project and repositório/projeto codebase"
            ),
        ),
        state=_state(),
        limit=4,
    )

    scope_terms = {"repository", "project", "repositório", "projeto", "codebase"}
    assert not scope_terms.intersection(item.casefold() for item in query.terms)
    assert scope_terms <= {item.casefold() for item in query.hints}
    assert query.planning is not None
    considerations = {
        item.value.casefold(): item for item in query.planning.considered
    }
    for term in scope_terms:
        assert considerations[term].classification == "scope_hint"
        assert considerations[term].destination == "hint"
        assert considerations[term].weight == 0.3
    scope_signals = {
        item.value.casefold(): item
        for item in query.signals
        if item.classification == "scope_hint"
    }
    assert set(scope_signals) == scope_terms


@pytest.mark.parametrize("term", ("project", "projeto"))
def test_ambiguous_project_term_remains_a_functional_concept(term: str) -> None:
    query = build_context_query(
        demand=Demand(
            id="demand-query",
            goal=f"Implement {term} history",
        ),
        state=_state(),
        limit=4,
    )

    assert term in {item.casefold() for item in query.semantic_terms}
    assert term not in {item.casefold() for item in query.hints}
    assert query.planning is not None
    consideration = next(
        item for item in query.planning.considered if item.value.casefold() == term
    )
    assert consideration.destination == "semantic"
    assert consideration.classification != "scope_hint"


def test_structural_path_precedes_bounded_identifier_concepts() -> None:
    demand = Demand(
        id="demand-query",
        goal="Implement get_medication_history in src/medication/history.py",
    )

    bounded = build_context_query(demand=demand, state=_state(), limit=3)
    expanded = build_context_query(demand=demand, state=_state(), limit=4)

    assert bounded.exact_terms == (
        "get_medication_history",
        "src/medication/history.py",
    )
    assert len(bounded.semantic_terms) == 1
    assert bounded.semantic_terms[0].casefold() in {"medication", "history"}
    assert {item.casefold() for item in expanded.semantic_terms} == {
        "medication",
        "history",
    }
    bounded_signals = {item.value: item for item in bounded.signals}
    assert bounded_signals["get_medication_history"].protected is True
    assert bounded_signals["src/medication/history.py"].protected is True
    assert bounded.planning is not None
    by_value = {item.value: item for item in bounded.planning.considered}
    assert by_value["src/medication/history.py"].budget_decision == (
        "protected_explicit_path_slot"
    )
    derived = [
        item
        for item in bounded.planning.considered
        if item.source == "identifier_derived"
    ]
    assert sum(item.protected for item in derived) == 1
    assert any(item.budget_decision == "query_budget_exhausted" for item in derived)


def test_identifier_budget_policy_is_configurable_and_bounded() -> None:
    policy = QueryPlanningPolicy.from_mapping(
        {
            "identifier_budget": {
                "max_structural_signals": 3,
                "max_exact_identifiers": 2,
                "max_derived_concepts": 3,
                "max_concepts_per_identifier": 1,
            }
        }
    )

    assert policy.identifier_budget.max_exact_identifiers == 2
    assert policy.identifier_budget.max_structural_signals == 3
    assert policy.identifier_budget.max_derived_concepts == 3
    assert policy.identifier_budget.max_concepts_per_identifier == 1
    with pytest.raises(ValueError, match="max_derived_concepts must be between 0 and 64"):
        QueryPlanningPolicy.from_mapping(
            {"identifier_budget": {"max_derived_concepts": 65}}
        )


def test_user_occurrence_does_not_erase_identifier_derived_provenance() -> None:
    query = build_context_query(
        demand=Demand(
            id="demand-query",
            goal="Implement get_order_history and preserve history records",
        ),
        state=_state(),
        limit=8,
    )

    history = next(item for item in query.signals if item.value.casefold() == "history")
    assert history.source == "identifier_derived"
    assert history.derived_from == "get_order_history"
    assert history.protected is True
    assert "also_from_user" in history.signals
    assert sum(
        item.protected and item.source == "identifier_derived"
        for item in query.signals
    ) == 2
