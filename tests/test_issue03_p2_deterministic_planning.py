from __future__ import annotations

import inspect
import json
import subprocess

import pytest

from agentsorch.context import resolution as resolution_module
from agentsorch.context.query.planning import QueryPlanningPolicy
from agentsorch.context.query.strategies import (
    DeterministicQueryPlanningConfig,
    DeterministicQueryPlanningStrategy,
    QueryPlanningStrategyProtocol,
)
from agentsorch.context.resolution import (
    ContextNeedSatisfactionRequirements,
    ContextNeedScope,
    ContextNeedSemantics,
    ContextQueryPlan,
    QueryPlanningInput,
    QueryPlanningObservedSignal,
)
from agentsorch.execution import adapters as adapter_module
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.definitions import LifecycleDefinition
from agentsorch.lifecycle.state import DemandStateReducer


def _semantics(
    *,
    subject: str,
    question: str,
    path_refs: tuple[str, ...] = (),
) -> ContextNeedSemantics:
    return ContextNeedSemantics(
        subject=subject,
        question=question,
        scope=ContextNeedScope(
            scope_ref="stage:implementation",
            repository_refs=("current",),
            path_refs=path_refs,
        ),
        satisfaction=ContextNeedSatisfactionRequirements(
            minimum_relevant=1,
            target=2,
            priority=90,
            min_alignment_score=0.7,
            required_capabilities=("semantic",),
        ),
    )


def _input(
    *,
    need_id: str,
    subject: str,
    question: str,
    requested_identifiers: tuple[str, ...] = (),
    explicit_references: tuple[str, ...] = (),
    allowed_governed_context_refs: tuple[str, ...] = (),
    observed_signals: tuple[QueryPlanningObservedSignal, ...] = (),
    prior_pass_evidence_refs: tuple[str, ...] = (),
    scope_path_refs: tuple[str, ...] = (),
    pass_index: int = 0,
) -> QueryPlanningInput:
    return QueryPlanningInput(
        context_need_ref=need_id,
        need_semantics=_semantics(
            subject=subject,
            question=question,
            path_refs=scope_path_refs,
        ),
        requested_identifiers=requested_identifiers,
        explicit_references=explicit_references,
        allowed_governed_context_refs=allowed_governed_context_refs,
        observed_signals=observed_signals,
        prior_pass_evidence_refs=prior_pass_evidence_refs,
        pass_index=pass_index,
    )


def _validated_plan(
    strategy: DeterministicQueryPlanningStrategy,
    planning_input: QueryPlanningInput,
) -> ContextQueryPlan:
    plan = strategy.plan(planning_input)
    validate_canonical_contract(
        "context-query-plan.schema.json",
        plan.to_mapping(),
        version=plan.schema_version,
    )
    assert ContextQueryPlan.from_mapping(plan.to_mapping()) == plan
    assert len(plan.query.signals) == len(plan.signal_provenance)
    return plan


def test_new_requested_identifier_stays_exact_requested_and_ungrounded() -> None:
    strategy = DeterministicQueryPlanningStrategy()
    plan = _validated_plan(
        strategy,
        _input(
            need_id="need-shipment-audit",
            subject="shipment audit",
            question="Find existing implementation suitable for adding shipment audit history",
            requested_identifiers=("fetch_shipment_audit",),
        ),
    )

    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "fetch_shipment_audit"
    )
    signal = plan.query.signals[index]
    provenance = plan.signal_provenance[index]

    assert signal.type == "exact"
    assert provenance.knowledge_kind == "requested_identifier"
    assert provenance.grounding == "ungrounded"
    assert provenance.grounding_evidence_ref is None
    assert provenance.knowledge_kind != "observed_repository"


def test_generic_semantic_need_does_not_invent_exact_identifiers_and_is_deterministic() -> None:
    planning_input = _input(
        need_id="need-checkout-authorization",
        subject="checkout authorization",
        question="Identify authorization enforcement for checkout commands",
    )
    strategy = DeterministicQueryPlanningStrategy()

    first = _validated_plan(strategy, planning_input)
    second = _validated_plan(strategy, planning_input)

    assert first == second
    assert first.to_mapping() == second.to_mapping()
    assert first.id == second.id
    assert first.input_digest == second.input_digest
    assert first.query.exact_terms == ()
    semantic = " ".join(first.query.semantic_terms).casefold()
    assert "authorization" in semantic
    assert "checkout" in semantic
    subject_owned = tuple(
        (first.query.signals[item.signal_index], item)
        for item in first.signal_provenance
        if item.knowledge_kind == "context_need_semantic"
    )
    assert subject_owned
    assert all(item.grounding == "ungrounded" for _, item in subject_owned)
    assert all(
        signal.origin == "context_need_subject"
        and (
            signal.derived_from == planning_input.need_semantics.subject
            or signal.value.casefold()
            == planning_input.need_semantics.subject.casefold()
        )
        for signal, _ in subject_owned
    )
    subject_indexes = {
        provenance.signal_index
        for _, provenance in subject_owned
    }
    subject_groups = tuple(
        group
        for group in first.signal_groups
        if subject_indexes.intersection(group.signal_indexes)
    )
    assert len(subject_groups) == 1
    assert set(subject_groups[0].signal_indexes) == subject_indexes
    assert all(
        item.knowledge_kind == "planner_inferred_alias"
        for item in first.signal_provenance
        if first.query.signals[item.signal_index].origin
        in {"context_need_question", "context_need_objective"}
    )


def test_explicit_reference_remains_structural_and_not_semantic() -> None:
    reference = "source://repository/src/checkout/policy.py"
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-explicit-policy",
            subject="checkout authorization",
            question="Locate the enforcement policy",
            explicit_references=(reference,),
        ),
    )

    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == reference
    )
    assert plan.query.signals[index].type == "reference"
    assert plan.signal_provenance[index].knowledge_kind == "explicit_reference"
    assert plan.signal_provenance[index].grounding == "ungrounded"
    assert reference not in plan.query.semantic_terms
    assert tuple(item.source_ref for item in plan.query.references) == (reference,)


def test_same_literal_preserves_distinct_signal_modalities_and_dedupes_equivalents() -> None:
    literal = "loadShipmentLedger"
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-shipment-ledger-modalities",
            subject="shipment ledger",
            question="Locate the requested identifier and structural reference",
            requested_identifiers=(literal,),
            explicit_references=(literal,),
            scope_path_refs=(literal,),
        ),
    )

    matching = [
        (signal, plan.signal_provenance[index])
        for index, signal in enumerate(plan.query.signals)
        if signal.value.casefold() == literal.casefold()
    ]

    assert len(matching) == 2
    assert {
        (signal.type, provenance.knowledge_kind)
        for signal, provenance in matching
    } == {
        ("exact", "requested_identifier"),
        ("reference", "explicit_reference"),
    }
    assert plan.query.exact_terms == (literal,)
    assert tuple(item.source_ref for item in plan.query.references) == (literal,)
    assert sum(signal.type == "exact" for signal, _ in matching) == 1
    assert sum(signal.type == "reference" for signal, _ in matching) == 1


def test_observed_follow_up_identifier_is_exact_grounded_and_pass_indexed() -> None:
    observed = QueryPlanningObservedSignal(
        value="loadShipmentLedger",
        kind="observed_repository",
        source_ref="evidence:repository-symbol-7",
        pass_index=0,
    )
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-shipment-ledger",
            subject="shipment ledger",
            question="Find the existing implementation vocabulary",
            observed_signals=(observed,),
            prior_pass_evidence_refs=(observed.source_ref,),
            pass_index=1,
        ),
    )

    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "loadShipmentLedger"
    )
    provenance = plan.signal_provenance[index]
    assert plan.query.signals[index].type == "exact"
    assert provenance.knowledge_kind == "observed_repository"
    assert provenance.grounding == "grounded"
    assert provenance.source_ref == observed.source_ref
    assert provenance.grounding_evidence_ref == observed.source_ref
    assert provenance.pass_index == 0


def test_observation_grounds_requested_identifier_without_erasing_its_origin() -> None:
    observed = QueryPlanningObservedSignal(
        value="loadShipmentLedger",
        kind="observed_repository",
        source_ref="evidence:repository-symbol-7",
        pass_index=0,
    )
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-requested-shipment-ledger",
            subject="shipment ledger",
            question="Find the existing implementation vocabulary",
            requested_identifiers=("loadShipmentLedger",),
            observed_signals=(observed,),
            prior_pass_evidence_refs=(observed.source_ref,),
            pass_index=1,
        ),
    )

    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "loadShipmentLedger"
    )
    provenance = plan.signal_provenance[index]
    assert provenance.knowledge_kind == "requested_identifier"
    assert provenance.grounding == "grounded"
    assert provenance.grounding_evidence_ref == observed.source_ref
    assert provenance.pass_index == 0


def test_deterministic_identifier_expansion_stays_semantic_and_ungrounded() -> None:
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-order-history",
            subject="order history",
            question="Find behavior related to order history",
            requested_identifiers=("get_order_history",),
        ),
    )

    aliases = [
        (signal, plan.signal_provenance[index])
        for index, signal in enumerate(plan.query.signals)
        if signal.derived_from == "get_order_history"
    ]
    assert aliases
    assert all(signal.type == "semantic" for signal, _ in aliases)
    assert all(
        provenance.knowledge_kind == "planner_inferred_alias"
        and provenance.grounding == "ungrounded"
        and provenance.grounding_evidence_ref is None
        for _, provenance in aliases
    )


def test_protected_identifier_concepts_form_conjunctive_need_branch() -> None:
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-order-history-protected-branch",
            subject="get_order_history",
            question="Find existing services that implement the requested behavior",
        ),
    )

    raw_index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "get_order_history"
    )
    assert (
        plan.signal_provenance[raw_index].knowledge_kind
        == "planner_inferred_alias"
    )

    protected_indexes = tuple(
        index
        for index, provenance in enumerate(plan.signal_provenance)
        if provenance.knowledge_kind == "context_need_semantic"
    )
    assert len(protected_indexes) >= 2
    assert all(
        plan.query.signals[index].source == "identifier_derived"
        and plan.query.signals[index].derived_from == "get_order_history"
        for index in protected_indexes
    )

    protected_group = next(
        group
        for group in plan.signal_groups
        if set(group.signal_indexes) == set(protected_indexes)
    )
    assert protected_group.operator == "all"
    assert protected_group.derived_from == ("get_order_history",)

    broad_indexes = {
        index
        for group in plan.signal_groups
        if group.id.startswith("need-broad:")
        for index in group.signal_indexes
    }
    assert raw_index in broad_indexes
    assert not broad_indexes.intersection(protected_indexes)


def test_partial_identifier_decomposition_stays_fail_closed_under_tight_budget() -> None:
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(
            config=DeterministicQueryPlanningConfig(max_query_signals=2)
        ),
        _input(
            need_id="need-order-history-tight-budget",
            subject="get_order_history",
            question="Find existing services that implement the requested behavior",
        ),
    )

    raw_index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "get_order_history"
    )
    assert (
        plan.signal_provenance[raw_index].knowledge_kind
        == "context_need_semantic"
    )
    assert any(
        provenance.knowledge_kind == "context_need_semantic"
        and plan.query.signals[index].source == "identifier_derived"
        for index, provenance in enumerate(plan.signal_provenance)
        if index != raw_index
    )


def test_natural_language_subject_remains_need_semantic_authority() -> None:
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-checkout-authorization-natural-language",
            subject="checkout authorization",
            question="Find existing checkout authorization behavior",
        ),
    )

    subject_indexes = tuple(
        index
        for index, provenance in enumerate(plan.signal_provenance)
        if provenance.knowledge_kind == "context_need_semantic"
    )
    assert subject_indexes
    assert any(
        plan.query.signals[index].value.casefold() == "checkout authorization"
        for index in subject_indexes
    )


def test_broad_governed_context_does_not_become_need_semantics() -> None:
    distractor = "artifact:enterprise-platform-overview"
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(),
        _input(
            need_id="need-checkout-command-authorization",
            subject="checkout command authorization",
            question="Identify authorization enforcement for checkout commands",
            allowed_governed_context_refs=(distractor,),
        ),
    )

    assert distractor not in plan.query.exact_terms
    assert distractor not in plan.query.semantic_terms
    semantic = " ".join(plan.query.semantic_terms).casefold()
    assert "checkout" in semantic
    assert "authorization" in semantic


def test_selected_governed_context_preserves_grounded_provenance() -> None:
    governed_ref = "artifact:checkout-policy"
    plan = _validated_plan(
        DeterministicQueryPlanningStrategy(
            config=DeterministicQueryPlanningConfig(max_query_signals=2)
        ),
        _input(
            need_id="need-policy",
            subject="policy",
            question="Policy?",
            allowed_governed_context_refs=(governed_ref,),
        ),
    )

    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == governed_ref
    )
    assert plan.query.signals[index].type == "hint"
    assert plan.signal_provenance[index].knowledge_kind == "governed_artifact"
    assert plan.signal_provenance[index].grounding == "grounded"
    assert plan.signal_provenance[index].grounding_evidence_ref == governed_ref


def test_batch_planning_uses_one_global_signal_budget() -> None:
    strategy = DeterministicQueryPlanningStrategy(
        config=DeterministicQueryPlanningConfig(max_query_signals=5)
    )
    inputs = (
        _input(
            need_id="need-checkout",
            subject="checkout authorization",
            question="Identify authorization enforcement for checkout commands",
            requested_identifiers=("authorize_checkout",),
        ),
        _input(
            need_id="need-order-history",
            subject="order history",
            question="Find the order history implementation",
            requested_identifiers=("get_order_history",),
        ),
    )

    first = strategy.plan_many(inputs)
    second = strategy.plan_many(inputs)

    assert first == second
    assert tuple(len(plan.query.signals) for plan in first) == (3, 2)
    assert sum(len(plan.query.signals) for plan in first) == 5
    assert tuple(plan.to_mapping() for plan in first) == tuple(
        plan.to_mapping() for plan in second
    )
    assert all(
        len(plan.query.signals) == len(plan.signal_provenance) for plan in first
    )


def test_batch_planning_fails_closed_when_global_budget_cannot_cover_each_need() -> None:
    strategy = DeterministicQueryPlanningStrategy(
        config=DeterministicQueryPlanningConfig(max_query_signals=2)
    )
    inputs = tuple(
        _input(
            need_id=f"need-{index}",
            subject=f"subject {index}",
            question=f"Find implementation {index}",
            requested_identifiers=(f"identifier_{index}",),
        )
        for index in range(3)
    )

    with pytest.raises(ValueError) as first:
        strategy.plan_many(inputs)
    with pytest.raises(ValueError) as second:
        strategy.plan_many(inputs)

    assert str(first.value) == str(second.value)
    assert str(first.value) == (
        "global signal budget cannot allocate at least one signal per ContextNeed"
    )


def test_strategy_boundary_is_need_driven_and_has_no_external_or_lifecycle_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {
        "provider": 0,
        "adapter": 0,
        "subprocess": 0,
        "transition": 0,
        "state": 0,
    }

    def forbidden(kind: str):
        def invoke(*args: object, **kwargs: object) -> object:
            calls[kind] += 1
            raise AssertionError(f"forbidden P2 side effect: {kind}")

        return invoke

    monkeypatch.setattr(
        resolution_module, "get_context_provider_adapter", forbidden("provider")
    )
    monkeypatch.setattr(
        adapter_module.CodexCliAdapter, "build_invocation", forbidden("adapter")
    )
    monkeypatch.setattr(subprocess, "run", forbidden("subprocess"))
    monkeypatch.setattr(
        LifecycleDefinition, "transition_for", forbidden("transition")
    )
    monkeypatch.setattr(DemandStateReducer, "reduce", forbidden("state"))

    strategy: QueryPlanningStrategyProtocol = DeterministicQueryPlanningStrategy()
    plan = strategy.plan(
        _input(
            need_id="need-checkout",
            subject="checkout authorization",
            question="Identify authorization enforcement for checkout commands",
        )
    )

    assert calls == {key: 0 for key in calls}
    assert tuple(inspect.signature(strategy.plan).parameters) == ("planning_input",)
    encoded = json.dumps(plan.to_mapping(), sort_keys=True).casefold()
    assert "{!graph" not in encoded
    assert "edismax" not in encoded
    assert "fq=" not in encoded
    assert "github search" not in encoded


def test_deterministic_strategy_rejects_translation_side_effects() -> None:
    with pytest.raises(ValueError, match="translation must be disabled"):
        DeterministicQueryPlanningStrategy(
            planner_policy=QueryPlanningPolicy.from_mapping(
                {"translation": {"enabled": True}}
            )
        )
