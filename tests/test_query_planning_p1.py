from __future__ import annotations

from agentsorch.context_resolution import build_context_query
from agentsorch.contracts import CanonicalContextState, Demand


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
