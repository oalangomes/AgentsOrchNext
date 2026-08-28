from __future__ import annotations

import inspect
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.configuration import load_config
from agentsorch.context import resolution as resolution_module
from agentsorch.context.query.durability import (
    PersistedContextQueryPlan,
    persist_context_query_plan,
)
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextNeedSatisfactionRequirements,
    ContextNeedScope,
    ContextNeedSemantics,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextResolutionError,
    ContextResolutionInput,
    ContextResolutionReport,
    ContextResolutionRequest,
    ContextResolutionRequirement,
    ContextResolver,
    EvidenceCandidate,
    EvidenceRelationship,
    QueryPlanningInput,
    QueryPlanningObservedSignal,
    ReusableEvidenceNeedAssociation,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand, content_checksum
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, PlanStep
from agentsorch.schemas import validate


class NeedFixtureProvider:
    adapter_id = "issue03-p5-fixture"

    def __init__(
        self,
        candidates: dict[tuple[str, str], tuple[EvidenceCandidate, ...]],
    ) -> None:
        self.candidates = candidates
        self.calls: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls.append(request)
        need_id = request.evidence_requirements[0].id
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=self.candidates.get((need_id, request.mode), ()),
        )


def _semantics(
    need_id: str,
    *,
    required: bool = True,
    capability: str = "implementation",
    minimum_relevant: int = 1,
) -> ContextNeedSemantics:
    return ContextNeedSemantics(
        subject=need_id.replace("need-", "").replace("-", " "),
        question=f"Locate governed evidence for {need_id}",
        scope=ContextNeedScope(scope_ref="stage:fixture", repository_refs=("current",)),
        satisfaction=ContextNeedSatisfactionRequirements(
            minimum_relevant=minimum_relevant,
            target=minimum_relevant,
            priority=100 if required else 10,
            min_alignment_score=0.7,
            required_capabilities=(capability,),
        ),
    )


def _requirement(
    need_id: str,
    *,
    required: bool = True,
    capability: str = "implementation",
    minimum_relevant: int = 1,
) -> ContextResolutionRequirement:
    semantics = _semantics(
        need_id,
        required=required,
        capability=capability,
        minimum_relevant=minimum_relevant,
    )
    return ContextResolutionRequirement(
        id=need_id,
        knowledge_type="code",
        required=required,
        need_semantics=semantics,
        resolution_requirement=semantics.satisfaction.evidence_requirement(
            requirement_id=need_id,
            knowledge_type="code",
            required=required,
        ),
    )


def _plan(
    requirement: ContextResolutionRequirement,
    *,
    identifier: str | None = None,
    reference: str | None = None,
) -> ContextQueryPlan:
    assert requirement.need_semantics is not None
    observed = QueryPlanningObservedSignal(
        value=f"{requirement.id.replace('-', '_')}_anchor",
        kind="observed_repository",
        source_ref=f"evidence:{requirement.id}:anchor",
        pass_index=0,
    )
    return DeterministicQueryPlanningStrategy().plan(
        QueryPlanningInput(
            context_need_ref=requirement.id,
            need_semantics=requirement.need_semantics,
            requested_identifiers=(identifier,) if identifier else (),
            explicit_references=(reference,) if reference else (),
            observed_signals=(observed,),
            prior_pass_evidence_refs=(observed.source_ref,),
            pass_index=1,
        )
    )


def _candidate(
    candidate_id: str,
    *,
    provider: str = "reuse",
    knowledge_type: str = "code",
    content: str | None = None,
    query_terms: tuple[str, ...] = (),
    capability: str = "implementation",
    trust_level: str = "trusted",
    exact_reference: bool = False,
    source_ref: str | None = None,
    relationships: tuple[EvidenceRelationship, ...] = (),
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id=candidate_id,
        provider=provider,
        source=f"src/{candidate_id}.py",
        source_ref=source_ref,
        knowledge_type=knowledge_type,
        content=(
            content if content is not None else f"governed evidence for {candidate_id}"
        ),
        score=0.95,
        query_alignment_score=0.95,
        capabilities=(capability,),
        capability_sources={capability: "provider_classification"},
        query_terms=query_terms,
        trust_level=trust_level,
        exact_reference=exact_reference,
        relationships=relationships,
    )


def _resolver(
    tmp_path: Path,
    provider: NeedFixtureProvider | None = None,
    *,
    provider_id: str = "fixture",
    requires_network: bool = False,
    max_candidates: int = 100,
    max_candidates_per_provider: int = 80,
    max_evidence: int = 24,
    relationship_max_nodes: int = 20,
    max_targeted_passes: int = 0,
) -> ContextResolver:
    config = load_config(tmp_path, include_global=False)
    definitions: dict[str, ContextProviderDefinition] = {}
    provider_ids: tuple[str, ...] = ()
    if provider is not None:
        register_context_provider_adapter(provider, replace=True)
        definitions[provider_id] = ContextProviderDefinition(
            id=provider_id,
            adapter=provider.adapter_id,
            requires_network=requires_network,
            capabilities=("reference", "discovery", "code", "implementation", "tests"),
        )
        provider_ids = (provider_id,)
    return ContextResolver(
        providers=definitions,
        policy=replace(
            config.context_resolution,
            providers=provider_ids,
            max_candidates=max_candidates,
            max_candidates_per_provider=max_candidates_per_provider,
            max_evidence=max_evidence,
            max_targeted_passes=max_targeted_passes,
            relationship_max_nodes=relationship_max_nodes,
            allowed_relationship_types=("implements", "tests", "related_to"),
        ),
    )


def _input(
    tmp_path: Path,
    requirements: tuple[ContextResolutionRequirement, ...],
    *,
    plans: tuple[ContextQueryPlan, ...] = (),
    reusable: tuple[EvidenceCandidate, ...] = (),
    reusable_associations: tuple[ReusableEvidenceNeedAssociation, ...] = (),
    provider_ids: tuple[str, ...] = ("fixture",),
    persist_plans: bool = True,
    persisted_plans: tuple[PersistedContextQueryPlan, ...] | None = None,
    audit_store: DemandRepository | None = None,
) -> ContextResolutionInput:
    active_store = audit_store or DemandRepository(tmp_path, "demand-p5")
    durable_plans: tuple[PersistedContextQueryPlan, ...] = persisted_plans or ()
    if plans and persist_plans and persisted_plans is None:
        durable_plans = tuple(
            persist_context_query_plan(
                audit_store=active_store,
                run_id="run-p5",
                plan=plan,
            )
            for plan in plans
        )
    return ContextResolutionInput(
        demand=Demand(
            id="demand-p5",
            goal="This whole Demand must not become native Need query authority",
            repository="owner/repo",
        ),
        request_ref="p5-resolution",
        workspace=tmp_path,
        revision="fixture-revision",
        provider_ids=provider_ids,
        knowledge_types=("code",),
        requirements=requirements,
        query_plans=plans,
        persisted_query_plans=durable_plans,
        query_plan_audit_store=active_store,
        query_plan_run_id="run-p5",
        reusable_evidence=reusable,
        reusable_evidence_associations=reusable_associations,
    )


def _reuse_association(
    candidate_id: str,
    need_id: str,
    *,
    grounded: bool = True,
) -> ReusableEvidenceNeedAssociation:
    return ReusableEvidenceNeedAssociation(
        candidate_id=candidate_id,
        context_need_ref=need_id,
        grounding_evidence_refs=(f"evidence:reuse-association:{candidate_id}:{need_id}",)
        if grounded
        else (),
    )


def _need_terms(plan: ContextQueryPlan) -> tuple[str, ...]:
    return tuple(item.value for item in plan.query.signals)


def test_composition_preserves_distinct_typed_candidate_semantics(
    tmp_path: Path,
) -> None:
    shared = {
        "source_ref": "source-store://multi-kind",
        "content": "governed code and test evidence",
    }
    candidates = (
        _candidate("multi-code", knowledge_type="code", **shared),
        _candidate("multi-tests", knowledge_type="tests", **shared),
    )
    requirements = (
        EvidenceRequirement(id="need-code", knowledge_type="code"),
        EvidenceRequirement(id="need-tests", knowledge_type="tests"),
    )

    matrix = _resolver(tmp_path).evaluate_existing_evidence(
        candidates=candidates,
        requirements=requirements,
    )

    assert {candidate_id for candidate_id, _ in matrix} == {
        "multi-code",
        "multi-tests",
    }
    assert matrix[("multi-code", "need-code")].satisfied is True
    assert matrix[("multi-code", "need-tests")].satisfied is False
    assert matrix[("multi-tests", "need-code")].satisfied is False
    assert matrix[("multi-tests", "need-tests")].satisfied is True


def test_composition_still_deduplicates_equivalent_same_type_candidates(
    tmp_path: Path,
) -> None:
    shared = {
        "source_ref": "source-store://equivalent-code",
        "content": "equivalent governed code evidence",
    }
    candidates = (
        _candidate("equivalent-code-a", **shared),
        _candidate("equivalent-code-b", **shared),
    )

    matrix = _resolver(tmp_path).evaluate_existing_evidence(
        candidates=candidates,
        requirements=(EvidenceRequirement(id="need-code", knowledge_type="code"),),
    )

    assert {candidate_id for candidate_id, _ in matrix} == {"equivalent-code-a"}


def test_reuse_satisfies_all_before_any_planning_or_provider_effect(tmp_path: Path) -> None:
    need_a = _requirement("need-alpha")
    need_b = _requirement("need-beta")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)
    provider = NeedFixtureProvider({})
    resolver = _resolver(tmp_path, provider)

    report = resolver.resolve_input(
        _input(
            tmp_path,
            (need_a, need_b),
            plans=(plan_a, plan_b),
            reusable=(
                _candidate("alpha", query_terms=_need_terms(plan_a)),
                _candidate("beta", query_terms=_need_terms(plan_b)),
            ),
            reusable_associations=(
                _reuse_association("alpha", need_a.id),
                _reuse_association("beta", need_b.id),
            ),
        )
    )

    assert provider.calls == []
    assert report.coverage.gaps == ()
    assert report.need_resolution["satisfied_before_retrieval"] == [
        "need-alpha",
        "need-beta",
    ]
    assert report.need_resolution["sent_to_retrieval"] == []
    assert report.need_resolution["reused_evidence"] == ["alpha", "beta"]
    assert report.need_resolution["budget"]["provider_calls_used"] == 0
    validate("context-resolution.schema.json", report.to_mapping())


def test_partial_reuse_retrieves_only_the_unmet_need(tmp_path: Path) -> None:
    need_a = _requirement("need-alpha")
    need_b = _requirement("need-beta")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)
    provider = NeedFixtureProvider(
        {
            ("need-beta", "discovery"): (
                _candidate(
                    "beta-provider",
                    provider="fixture",
                    query_terms=_need_terms(plan_b),
                ),
            )
        }
    )
    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need_a, need_b),
            plans=(plan_a, plan_b),
            reusable=(_candidate("alpha", query_terms=_need_terms(plan_a)),),
            reusable_associations=(_reuse_association("alpha", need_a.id),),
        )
    )

    assert [call.evidence_requirements[0].id for call in provider.calls] == ["need-beta"]
    assert report.need_resolution["satisfied_before_retrieval"] == ["need-alpha"]
    assert report.need_resolution["sent_to_retrieval"] == ["need-beta"]
    assert report.need_resolution["budget"]["provider_calls_used"] == 1


def test_candidate_alignment_for_need_a_cannot_cover_need_b(tmp_path: Path) -> None:
    need_a = _requirement("need-alpha")
    need_b = _requirement("need-beta")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)
    provider = NeedFixtureProvider(
        {
            ("need-alpha", "discovery"): (
                _candidate(
                    "alpha-only",
                    provider="fixture",
                    query_terms=_need_terms(plan_a),
                ),
            )
        }
    )
    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need_a, need_b), plans=(plan_a, plan_b))
    )

    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    assert coverage["need-alpha"].status == "satisfied"
    assert coverage["need-beta"].status == "gap"
    beta_decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "alpha-only" and item["requirement_id"] == "need-beta"
    )
    assert beta_decision["relevance_eligible"] is False
    assert beta_decision["grounded"] is False
    assert beta_decision["satisfied"] is False


def test_requested_identifier_requires_observed_candidate_grounding(tmp_path: Path) -> None:
    need = _requirement("need-new-identifier")
    plan = _plan(need, identifier="BrandNewHandler")
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    "generic-domain",
                    provider="fixture",
                    query_terms=("new", "identifier"),
                ),
            )
        }
    )
    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )

    coverage = report.coverage.requirements[0]
    decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "generic-domain"
    )
    assert decision["relevance_eligible"] is True
    assert decision["grounded"] is False
    assert decision["rejection_reason"] == "insufficient_grounding"
    assert coverage.status == "gap"


def test_direct_reference_failure_remains_unresolved_after_discovery(tmp_path: Path) -> None:
    need = _requirement("need-reference")
    reference = "source://repository/src/contract.py"
    plan = _plan(need, reference=reference)
    discovered = _candidate(
        "discovered",
        provider="fixture",
        query_terms=_need_terms(plan),
    )
    provider = NeedFixtureProvider({(need.id, "discovery"): (discovered,)})
    resolver = _resolver(tmp_path, provider)
    resolver.providers["fixture"] = replace(
        resolver.providers["fixture"],
        settings={"discovery_on_reference_failure": True},
    )

    report = resolver.resolve_input(_input(tmp_path, (need,), plans=(plan,)))

    assert [call.mode for call in provider.calls] == ["reference", "discovery"]
    assert report.unresolved_references == (
        {
            "source_ref": reference,
            "raw": reference,
            "provider": "fixture",
            "reason": "not_found",
            "context_need_ref": need.id,
        },
    )


def test_provider_replacement_preserves_need_semantics(tmp_path: Path) -> None:
    need = _requirement("need-portable")
    plan = _plan(need)

    def run(provider_id: str) -> tuple[str, str, tuple[str, ...]]:
        provider = NeedFixtureProvider(
            {
                (need.id, "discovery"): (
                    _candidate(
                        "portable",
                        provider=provider_id,
                        query_terms=_need_terms(plan),
                    ),
                )
            }
        )
        report = _resolver(tmp_path, provider, provider_id=provider_id).resolve_input(
            _input(tmp_path, (need,), plans=(plan,), provider_ids=(provider_id,))
        )
        return (
            report.coverage.requirements[0].status,
            report.selected[0].provider,
            tuple(report.need_resolution["unresolved_required"]),
        )

    first = run("provider-a")
    second = run("provider-b")
    assert first[0] == second[0] == "satisfied"
    assert first[2] == second[2] == ()
    assert first[1] == "provider-a"
    assert second[1] == "provider-b"


def test_global_candidate_budget_is_not_multiplied_per_need(tmp_path: Path) -> None:
    needs = tuple(_requirement(f"need-{name}") for name in ("alpha", "beta", "gamma"))
    plans = tuple(_plan(item) for item in needs)
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    f"candidate-{need.id}",
                    provider="fixture",
                    query_terms=_need_terms(plan),
                ),
            )
            for need, plan in zip(needs, plans, strict=True)
        }
    )
    report = _resolver(
        tmp_path,
        provider,
        max_candidates=2,
        max_candidates_per_provider=2,
    ).resolve_input(_input(tmp_path, needs, plans=plans))

    assert report.need_resolution["budget"]["candidates_admitted"] == 2
    assert report.need_resolution["budget"]["candidate_budget_exhausted"] is True
    assert report.need_resolution["unresolved_required"] == ["need-gamma"]
    assert len(report.candidates) == 2


def test_global_provider_call_budget_is_not_multiplied_per_need(tmp_path: Path) -> None:
    needs = tuple(_requirement(f"need-{name}") for name in ("alpha", "beta", "gamma"))
    plans = tuple(_plan(item) for item in needs)
    provider = NeedFixtureProvider({})

    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, needs, plans=plans)
    )

    assert len(provider.calls) == 2
    assert report.need_resolution["budget"]["retrieval_call_limit"] == 2
    assert report.need_resolution["budget"]["provider_budget_exhausted"] is True
    assert report.need_resolution["unresolved_required"] == [
        "need-alpha",
        "need-beta",
        "need-gamma",
    ]


def test_global_candidate_output_budget_leaves_remaining_need_unresolved(
    tmp_path: Path,
) -> None:
    needs = (_requirement("need-alpha"), _requirement("need-beta"))
    plans = tuple(_plan(item) for item in needs)
    reusable = tuple(
        _candidate(name, query_terms=_need_terms(plan))
        for name, plan in zip(("alpha", "beta"), plans, strict=True)
    )

    report = _resolver(tmp_path, max_evidence=1).resolve_input(
        _input(
            tmp_path,
            needs,
            plans=plans,
            reusable=reusable,
            reusable_associations=tuple(
                _reuse_association(candidate.id, need.id)
                for candidate, need in zip(reusable, needs, strict=True)
            ),
            provider_ids=(),
        )
    )

    assert report.need_resolution["budget"]["candidate_output_limit"] == 1
    assert report.need_resolution["budget"]["candidate_output_used"] == 1
    assert report.need_resolution["unresolved_required"] == ["need-beta"]


def test_need_driven_outputs_and_budget_diagnostics_are_deterministic(
    tmp_path: Path,
) -> None:
    need_a = _requirement("need-alpha")
    need_b = _requirement("need-beta")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)

    def run() -> ContextResolutionReport:
        provider = NeedFixtureProvider(
            {
                (need_b.id, "discovery"): (
                    _candidate(
                        "beta-provider",
                        provider="fixture",
                        query_terms=_need_terms(plan_b),
                    ),
                )
            }
        )
        return _resolver(tmp_path, provider).resolve_input(
            _input(
                tmp_path,
                (need_a, need_b),
                plans=(plan_a, plan_b),
                reusable=(_candidate("alpha", query_terms=_need_terms(plan_a)),),
                reusable_associations=(_reuse_association("alpha", need_a.id),),
            )
        )

    first = run()
    second = run()
    assert [item.to_mapping() for item in first.selected] == [
        item.to_mapping() for item in second.selected
    ]
    assert first.coverage.to_mapping() == second.coverage.to_mapping()
    assert first.need_resolution == second.need_resolution
    assert first.unresolved_references == second.unresolved_references


def test_network_denial_has_zero_external_call_and_preserves_reason(tmp_path: Path) -> None:
    need = _requirement("need-network")
    plan = _plan(need)
    provider = NeedFixtureProvider({})
    report = _resolver(tmp_path, provider, requires_network=True).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )

    assert provider.calls == []
    assert report.need_resolution["unresolved_required"] == [need.id]
    assert any(
        item.status == "blocked" and item.metadata["reason"] == "network_not_allowed"
        for item in report.provider_results
    )
    assert report.need_resolution["budget"]["provider_calls_used"] == 0


def test_cross_repository_denial_has_zero_call_and_preserves_reason(tmp_path: Path) -> None:
    need = _requirement("need-cross-repository")
    plan = _plan(need)
    provider = NeedFixtureProvider({})
    resolver = _resolver(tmp_path, provider)
    resolver.providers["fixture"] = replace(
        resolver.providers["fixture"],
        settings={"repository": "other/repository"},
    )

    report = resolver.resolve_input(_input(tmp_path, (need,), plans=(plan,)))

    assert provider.calls == []
    assert report.need_resolution["unresolved_required"] == [need.id]
    assert any(
        item.status == "blocked"
        and item.metadata["reason"] == "cross_repository_not_allowed"
        for item in report.provider_results
    )


def test_required_and_optional_unresolved_needs_remain_distinct(tmp_path: Path) -> None:
    required = _requirement("need-required")
    optional = _requirement("need-optional", required=False)
    report = _resolver(tmp_path).resolve_input(
        _input(
            tmp_path,
            (required, optional),
            plans=(_plan(required), _plan(optional)),
            provider_ids=(),
        )
    )

    assert report.need_resolution["unresolved_required"] == [required.id]
    assert report.need_resolution["unresolved_optional"] == [optional.id]
    assert {item.status for item in report.coverage.requirements} == {
        "gap",
        "optional_gap",
    }


def test_targeted_compatibility_repeats_the_same_bounded_need_query(tmp_path: Path) -> None:
    need = _requirement("need-targeted")
    plan = _plan(need)
    provider = NeedFixtureProvider({})
    report = _resolver(
        tmp_path,
        provider,
        max_targeted_passes=1,
    ).resolve_input(_input(tmp_path, (need,), plans=(plan,)))

    assert [item.mode for item in provider.calls] == ["discovery", "targeted"]
    assert provider.calls[0].query == provider.calls[1].query == plan.query
    assert report.need_resolution["targeted_compatibility_used"] is True
    assert report.coverage.requirements[0].status == "gap"


def test_native_path_has_no_demand_query_derivation_inference_or_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    need = _requirement("need-negative-boundary")
    plan = _plan(need)

    def forbidden(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("forbidden compatibility/effectful path invoked")

    monkeypatch.setattr(resolution_module, "_build_context_query_from_inputs", forbidden)
    monkeypatch.setattr(resolution_module, "_follow_up_planning_input", forbidden)
    monkeypatch.setattr(resolution_module.subprocess, "run", forbidden)
    resolution_input = _input(
        tmp_path,
        (need,),
        plans=(plan,),
        reusable=(_candidate("negative", query_terms=_need_terms(plan)),),
        reusable_associations=(_reuse_association("negative", need.id),),
        provider_ids=(),
    )
    report = _resolver(tmp_path).resolve_input(
        replace(
            resolution_input,
            demand=Demand(
                id="demand-no-subprocess",
                goal="Whole Demand remains outside native query semantics",
                repository="current",
            ),
        )
    )

    source = inspect.getsource(ContextResolver._resolve_need_input)
    module_source = inspect.getsource(resolution_module)
    assert report.coverage.gaps == ()
    assert "_build_context_query_from_inputs" not in source
    assert "InferenceRequest" not in source
    assert "subprocess" not in source
    assert "class ContextResolverV2" not in module_source


def test_relationship_grounding_obeys_global_nodes_and_other_eligibility(tmp_path: Path) -> None:
    need = _requirement("need-relationship")
    plan = _plan(need)
    root = _candidate(
        "root",
        provider="fixture",
        query_terms=_need_terms(plan),
        capability="tests",
        relationships=(
            EvidenceRelationship(
                "implements",
                "https://github.com/owner/repo/issues/42",
                0.95,
            ),
            EvidenceRelationship(
                "implements",
                "https://github.com/owner/repo/issues/43",
                0.95,
            ),
        ),
    )
    related = _candidate(
        "related",
        provider="fixture",
        capability="tests",
        exact_reference=True,
        source_ref="github://owner/repo/issues/42",
    )
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (root,),
            (need.id, "reference"): (related,),
        }
    )
    report = _resolver(
        tmp_path,
        provider,
        provider_id="github-issues",
        relationship_max_nodes=1,
    ).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(plan,),
            provider_ids=("github-issues",),
        )
    )

    assert len(report.relationships_followed) == 1
    assert any(item["reason"] == "max_nodes" for item in report.relationships_not_followed)
    assert report.coverage.requirements[0].status == "gap"
    related_decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "related"
    )
    assert related_decision["grounded"] is True
    assert related_decision["capability_compatible"] is False
    assert related_decision["satisfied"] is False


def test_retrieval_membership_alone_does_not_ground_a_broad_candidate(
    tmp_path: Path,
) -> None:
    need = _requirement("need-checkout-authorization")
    plan = _plan(need)
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    "broad-high-score",
                    provider="fixture",
                    query_terms=(),
                ),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )

    decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "broad-high-score"
    )
    assert len(provider.calls) == 1
    assert decision["relevance_eligible"] is True
    assert decision["grounded"] is False
    assert decision["satisfied"] is False
    assert report.coverage.requirements[0].status == "gap"


def test_semantic_overlap_is_relevance_and_alignment_but_not_grounding(
    tmp_path: Path,
) -> None:
    need = _requirement("need-semantic-overlap")
    assert need.need_semantics is not None
    observed = QueryPlanningObservedSignal(
        value="StructuralCheckoutBoundary",
        kind="observed_repository",
        source_ref="evidence:structural-checkout-boundary",
        pass_index=0,
    )
    plan = DeterministicQueryPlanningStrategy().plan(
        QueryPlanningInput(
            context_need_ref=need.id,
            need_semantics=need.need_semantics,
            observed_signals=(observed,),
            prior_pass_evidence_refs=(observed.source_ref,),
            pass_index=1,
        )
    )
    semantic_terms = tuple(
        signal.value
        for signal, provenance in zip(
            plan.query.signals, plan.signal_provenance, strict=True
        )
        if provenance.grounding != "grounded"
    )
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    "semantic-only",
                    provider="fixture",
                    query_terms=semantic_terms,
                ),
                _candidate(
                    "structurally-grounded",
                    provider="fixture",
                    query_terms=(*semantic_terms, observed.value),
                ),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )
    decisions = {
        item["candidate_id"]: item
        for item in report.need_resolution["candidate_need_evaluations"]
    }

    semantic_only = decisions["semantic-only"]
    assert semantic_only["relevance_eligible"] is True
    assert semantic_only["alignment_score"] >= 0.7
    assert semantic_only["grounded"] is False
    assert semantic_only["satisfied"] is False
    grounded = decisions["structurally-grounded"]
    assert grounded["grounded"] is True
    assert grounded["grounding_reason"] == "grounded_query_signal_observed"
    assert grounded["satisfied"] is True


def test_grounded_repository_signal_can_support_an_unobserved_requested_identifier(
    tmp_path: Path,
) -> None:
    need = _requirement("need-medication-history")
    assert need.need_semantics is not None
    observed = QueryPlanningObservedSignal(
        value="getUsageHistory",
        kind="observed_repository",
        source_ref="evidence:repository-symbol-7",
        pass_index=0,
    )
    plan = DeterministicQueryPlanningStrategy().plan(
        QueryPlanningInput(
            context_need_ref=need.id,
            need_semantics=need.need_semantics,
            requested_identifiers=("get_medication_history",),
            observed_signals=(observed,),
            prior_pass_evidence_refs=(observed.source_ref,),
            pass_index=1,
        )
    )
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    "observed-implementation",
                    provider="fixture",
                    query_terms=("getUsageHistory",),
                ),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )

    decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "observed-implementation"
    )
    requested_index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "get_medication_history"
    )
    requested_provenance = plan.signal_provenance[requested_index]
    returned_candidate = provider.candidates[(need.id, "discovery")][0]
    assert requested_provenance.knowledge_kind == "requested_identifier"
    assert requested_provenance.grounding == "ungrounded"
    assert "get_medication_history" not in returned_candidate.query_terms
    assert decision["grounded"] is True
    assert decision["grounding_reason"] == "grounded_query_signal_observed"
    assert decision["satisfied"] is True


def test_relationship_expansion_preserves_originating_need_causality(
    tmp_path: Path,
) -> None:
    need_a = _requirement("need-checkout-authorization")
    need_b = _requirement("need-invoice-generation")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)
    root = _candidate(
        "checkout-root",
        provider="github-issues",
        query_terms=_need_terms(plan_a),
        relationships=(
            EvidenceRelationship(
                "implements",
                "https://github.com/owner/repo/issues/42",
                0.95,
            ),
        ),
    )
    related = _candidate(
        "checkout-related",
        provider="github-issues",
        query_terms=(),
        source_ref="github://owner/repo/issues/42",
    )
    provider = NeedFixtureProvider(
        {
            (need_a.id, "discovery"): (root,),
            (need_a.id, "reference"): (related,),
        }
    )

    report = _resolver(
        tmp_path,
        provider,
        provider_id="github-issues",
    ).resolve_input(
        _input(
            tmp_path,
            (need_a, need_b),
            plans=(plan_a, plan_b),
            provider_ids=("github-issues",),
        )
    )

    decisions = {
        item["requirement_id"]: item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "checkout-related"
    }
    assert decisions[need_a.id]["grounded"] is True
    assert decisions[need_a.id]["satisfied"] is True
    assert decisions[need_b.id]["grounded"] is False
    assert decisions[need_b.id]["satisfied"] is False
    assert next(
        item for item in report.coverage.requirements if item.requirement_id == need_b.id
    ).status == "gap"


def test_governed_reuse_relationship_propagates_only_its_need_association(
    tmp_path: Path,
) -> None:
    need_a = _requirement("need-reusable-origin")
    need_c = _requirement("need-unrelated")
    root = _candidate(
        "reusable-root",
        provider="governed-state",
        relationships=(
            EvidenceRelationship(
                "implements",
                "https://github.com/owner/repo/issues/91",
                0.95,
            ),
        ),
    )
    related = _candidate(
        "reusable-related",
        provider="github-issues",
        source_ref="github://owner/repo/issues/91",
    )
    provider = NeedFixtureProvider({(need_a.id, "reference"): (related,)})

    report = _resolver(
        tmp_path,
        provider,
        provider_id="github-issues",
    ).resolve_input(
        _input(
            tmp_path,
            (need_a, need_c),
            reusable=(root,),
            reusable_associations=(
                _reuse_association(root.id, need_a.id, grounded=False),
            ),
            provider_ids=("github-issues",),
        )
    )

    decisions = {
        item["requirement_id"]: item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == related.id
    }
    assert decisions[need_a.id]["grounded"] is True
    assert decisions[need_a.id]["satisfied"] is True
    assert decisions[need_c.id]["grounded"] is False
    assert decisions[need_c.id]["satisfied"] is False
    assert report.need_resolution["budget"]["relationship_nodes_used"] == 1
    assert report.need_resolution["budget"]["relationship_node_limit"] == 20


def test_reuse_ignores_retrieval_provider_cap_but_keeps_global_budget(
    tmp_path: Path,
) -> None:
    need_a = _requirement("need-alpha")
    need_b = _requirement("need-beta")
    plan_a = _plan(need_a)
    plan_b = _plan(need_b)
    provider = NeedFixtureProvider({})

    report = _resolver(
        tmp_path,
        provider,
        max_candidates=2,
        max_candidates_per_provider=1,
    ).resolve_input(
        _input(
            tmp_path,
            (need_a, need_b),
            plans=(plan_a, plan_b),
            reusable=(
                _candidate(
                    "reuse-alpha",
                    provider="governed-state",
                    query_terms=_need_terms(plan_a),
                ),
                _candidate(
                    "reuse-beta",
                    provider="governed-state",
                    query_terms=_need_terms(plan_b),
                ),
            ),
            reusable_associations=(
                _reuse_association("reuse-alpha", need_a.id),
                _reuse_association("reuse-beta", need_b.id),
            ),
        )
    )

    assert provider.calls == []
    assert report.coverage.gaps == ()
    assert {item.provider for item in report.selected} == {"governed-state"}
    assert report.need_resolution["reused_evidence"] == [
        "reuse-alpha",
        "reuse-beta",
    ]
    assert report.need_resolution["budget"]["candidates_admitted"] == 2


def test_raw_unpersisted_plan_cannot_trigger_provider_consumption(
    tmp_path: Path,
) -> None:
    need = _requirement("need-unpersisted")
    plan = _plan(need)
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate("forbidden-call", query_terms=_need_terms(plan)),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(plan,),
            reusable=(
                _candidate("transient-only", query_terms=_need_terms(plan)),
            ),
            persist_plans=False,
        )
    )

    assert provider.calls == []
    assert report.query.terms == ()
    assert report.coverage.requirements[0].status == "gap"
    assert report.need_resolution["sent_to_retrieval"] == []
    assert report.need_resolution["skipped_need_reasons"] == {
        need.id: "query_plan_not_persisted"
    }
    transient = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "transient-only"
    )
    assert transient["relevance_eligible"] is False
    assert transient["grounded"] is False
    assert transient["satisfied"] is False


def test_raw_internal_inference_plan_cannot_influence_reuse_or_provider(
    tmp_path: Path,
) -> None:
    need = _requirement("need-raw-inference")
    deterministic = _plan(need)
    raw_inference = replace(
        deterministic,
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=deterministic.provenance.input_refs,
            inference_request_ref="request-transient",
            inference_result_ref="execution-transient",
            validation_ref="validation-transient",
        ),
    )
    provider = NeedFixtureProvider({})

    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(raw_inference,),
            reusable=(
                _candidate("raw-inference-only", query_terms=_need_terms(raw_inference)),
            ),
            persist_plans=False,
        )
    )

    assert provider.calls == []
    assert report.query.terms == ()
    assert report.coverage.requirements[0].status == "gap"
    assert report.need_resolution["skipped_need_reasons"] == {
        need.id: "query_plan_not_persisted"
    }


def test_governed_reuse_can_satisfy_without_any_query_plan(tmp_path: Path) -> None:
    need = _requirement("need-governed-reuse")
    reusable = _candidate("governed-reuse")
    provider = NeedFixtureProvider({})

    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need,),
            reusable=(reusable,),
            reusable_associations=(_reuse_association(reusable.id, need.id),),
        )
    )

    assert provider.calls == []
    assert report.coverage.gaps == ()
    assert report.need_resolution["satisfied_before_retrieval"] == [need.id]
    assert report.need_resolution["budget"]["provider_calls_used"] == 0


def test_persisted_deterministic_plan_allows_provider_consumption(
    tmp_path: Path,
) -> None:
    need = _requirement("need-persisted")
    plan = _plan(need)
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate(
                    "durably-planned",
                    provider="fixture",
                    query_terms=_need_terms(plan),
                ),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(tmp_path, (need,), plans=(plan,))
    )

    assert len(provider.calls) == 1
    assert report.coverage.gaps == ()
    assert len(report.need_resolution["persisted_query_plan_refs"]) == 1


def test_manual_persisted_wrapper_without_durable_record_is_rejected(
    tmp_path: Path,
) -> None:
    need = _requirement("need-manual-wrapper")
    plan = _plan(need)
    manual = PersistedContextQueryPlan(
        plan_ref="context-query-plan-audit:manual",
        plan_digest=content_checksum(plan.to_mapping()),
        plan=plan,
    )
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate("must-not-run", query_terms=_need_terms(plan)),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(plan,),
            persisted_plans=(manual,),
            audit_store=DemandRepository(tmp_path, "demand-p5"),
        )
    )

    assert provider.calls == []
    assert report.query.terms == ()
    assert report.coverage.requirements[0].status == "gap"
    assert report.need_resolution["persisted_query_plan_refs"] == []
    assert report.need_resolution["skipped_need_reasons"] == {
        need.id: "query_plan_durability_unverified"
    }


def test_fabricated_internal_inference_plan_cannot_trigger_provider_consumption(
    tmp_path: Path,
) -> None:
    need = _requirement("need-fabricated-inference")
    deterministic = _plan(need)
    fabricated = replace(
        deterministic,
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=deterministic.provenance.input_refs,
            inference_request_ref="request-fabricated",
            inference_result_ref="execution-fabricated",
            validation_ref="validation-fabricated",
        ),
    )
    fabricated_wrapper = PersistedContextQueryPlan(
        plan_ref="context-query-plan-audit:fabricated-inference",
        plan_digest=content_checksum(fabricated.to_mapping()),
        plan=fabricated,
    )
    provider = NeedFixtureProvider(
        {
            (need.id, "discovery"): (
                _candidate("must-not-run", query_terms=_need_terms(fabricated)),
            )
        }
    )

    report = _resolver(tmp_path, provider).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(fabricated,),
            persisted_plans=(fabricated_wrapper,),
            audit_store=DemandRepository(tmp_path, "demand-p5"),
        )
    )

    assert provider.calls == []
    assert report.query.terms == ()
    assert report.coverage.requirements[0].status == "gap"
    assert report.need_resolution["skipped_need_reasons"] == {
        need.id: "query_plan_durability_unverified"
    }


def test_bootstrap_resolve_remains_on_the_legacy_demand_query_path(tmp_path: Path) -> None:
    provider = NeedFixtureProvider(
        {
            ("implementation", "discovery"): (
                _candidate("legacy", provider="fixture", query_terms=("legacy",)),
            )
        }
    )
    resolver = _resolver(tmp_path, provider)
    demand = Demand(id="legacy-demand", goal="Legacy goal remains searchable")
    state = CanonicalContextState(
        run_id="run",
        demand_id=demand.id,
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    step = PlanStep(
        id="implementation",
        objective="Implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1_000,
        sandbox="read-only",
        timeout_seconds=30,
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=ContextProfileDefinition(
            id="developer",
            providers=("fixture",),
            evidence_requirements=(
                EvidenceRequirement(
                    id="implementation",
                    knowledge_type="code",
                    capabilities=("implementation",),
                ),
            ),
        ),
        workspace=tmp_path,
        revision="fixture-revision",
    )

    assert provider.calls
    assert provider.calls[0].step is step
    assert "Legacy goal remains searchable" in " ".join(report.query.terms)
    assert report.need_resolution == {}


def test_native_need_path_rejects_an_input_without_needs(tmp_path: Path) -> None:
    resolver = _resolver(tmp_path)

    with pytest.raises(
        ContextResolutionError,
        match="requires at least one ContextResolutionRequirement",
    ):
        resolver.resolve_input(
            _input(
                tmp_path,
                (),
                reusable=(_candidate("orphan-reuse"),),
                provider_ids=(),
            )
        )


def test_empty_legacy_query_plan_requires_native_need_diagnostics(tmp_path: Path) -> None:
    need = _requirement("need-schema")
    plan = _plan(need)
    report = _resolver(tmp_path).resolve_input(
        _input(
            tmp_path,
            (need,),
            plans=(plan,),
            reusable=(_candidate("schema", query_terms=_need_terms(plan)),),
            reusable_associations=(_reuse_association("schema", need.id),),
            provider_ids=(),
        )
    )
    payload = report.to_mapping()
    payload.pop("need_resolution")

    with pytest.raises(ValidationError):
        validate("context-resolution.schema.json", payload)
