from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.query.durability import (
    persist_context_query_plan,
    replay_context_query_plan,
)
from agentsorch.context.query.followup import (
    GovernedInferencePlanningConfiguration,
    GovernedQueryPlanningCoordinator,
)
from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextFollowUpPolicy,
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextQuerySignalProvenance,
    ContextNeedSatisfactionRequirements,
    ContextNeedScope,
    ContextNeedSemantics,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionInput,
    ContextResolutionRequest,
    ContextResolutionRequirement,
    ContextResolver,
    EvidenceCandidate,
    EvidenceObservation,
    EvidenceRelationship,
    QueryPlanningInput,
    QueryPlanningObservedSignal,
    QueryPlanningStrategySelection,
    QuerySignalGroup,
    ReusableEvidenceNeedAssociation,
    register_context_provider_adapter,
)
from agentsorch.contracts import Demand
from agentsorch.execution.adapters import CoderResult
from agentsorch.execution.governed import (
    GovernedExecutionRuntime,
    InferenceAdapterCompatibility,
    InferenceExecutionPolicy,
    InferenceInvocation,
    ResolvedInferencePermissions,
)
from agentsorch.execution.inference import INFERENCE_PERMISSIONS
from agentsorch.lifecycle.configured import ExecutionPolicy
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.definitions import CapabilityBinding
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.models import CoderDefinition
from agentsorch.schemas import validate


class _EvidenceProvider:
    adapter_id = "p6-evidence-fixture"

    def __init__(
        self,
        responses: dict[tuple[str, str, int], tuple[EvidenceCandidate, ...]],
    ) -> None:
        self.responses = responses
        self.calls: list[ContextResolutionRequest] = []
        self.counts: dict[tuple[str, str], int] = {}

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls.append(request)
        need_id = request.evidence_requirements[0].id
        key = (need_id, request.mode)
        index = self.counts.get(key, 0)
        self.counts[key] = index + 1
        candidates = self.responses.get((need_id, request.mode, index), ())
        if request.mode == "targeted":
            requested_identifiers = tuple(
                signal.value
                for signal in request.query.signals
                if signal.type == "exact"
                and signal.origin == "requested_identifier"
            )
            candidates = tuple(
                _with_requested_identifier_proof(item, requested_identifiers)
                for item in candidates
            )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            mode=request.mode,
            candidates=candidates,
        )


class _FakeInferenceAdapter:
    def __init__(
        self,
        adapter_id: str,
        payload: str,
        *,
        status: str = "succeeded",
        timed_out: bool = False,
    ) -> None:
        self.adapter_id = adapter_id
        self.payload = payload
        self.status = status
        self.timed_out = timed_out
        self.build_calls = 0
        self.run_calls = 0
        self.inference_compatibility = InferenceAdapterCompatibility(
            profile="restricted-inference-v1",
            enforced_permission_denials=INFERENCE_PERMISSIONS,
        )

    def build_inference_invocation(
        self,
        *,
        execution_id: str,
        executor_id: str,
        command: str,
        model: str,
        prompt: str,
        workspace: Path,
        timeout_seconds: int,
        permissions: ResolvedInferencePermissions,
        environment: dict[str, str],
        cancel_file: Path | None,
    ) -> InferenceInvocation:
        self.build_calls += 1
        return InferenceInvocation(
            execution_id=execution_id,
            executor=executor_id,
            adapter=self.adapter_id,
            model=model,
            argv=(command, "--structured"),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=timeout_seconds,
            effective_permissions=permissions,
            environment=environment,
            cancel_file=cancel_file,
        )

    def run(self, invocation: InferenceInvocation) -> CoderResult:
        del invocation
        self.run_calls += 1
        return CoderResult(
            status=self.status,
            returncode=0 if self.status == "succeeded" else 1,
            stdout="raw output is not accepted semantics",
            stderr="",
            final_message=self.payload,
            timed_out=self.timed_out,
        )


class _IncompatibleInferenceAdapter:
    def __init__(self, adapter_id: str) -> None:
        self.adapter_id = adapter_id


class _CountingCoordinator:
    def __init__(self, delegate: GovernedQueryPlanningCoordinator) -> None:
        self.delegate = delegate
        self.calls = 0

    def plan_follow_up(self, **kwargs: object):
        self.calls += 1
        return self.delegate.plan_follow_up(**kwargs)  # type: ignore[arg-type]


class _FailingFollowUpStore:
    def __init__(self, delegate: DemandRepository) -> None:
        self.delegate = delegate

    def write_context_query_plan_audit(self, **kwargs: object) -> None:
        del kwargs
        raise OSError("follow-up plan store unavailable")

    def read_context_query_plan_audit(self, **kwargs: object) -> dict[str, object]:
        return self.delegate.read_context_query_plan_audit(**kwargs)  # type: ignore[arg-type]

    def write_inference_execution_audit(self, **kwargs: object) -> None:
        self.delegate.write_inference_execution_audit(**kwargs)  # type: ignore[arg-type]

    def read_inference_execution_audit(self, **kwargs: object) -> dict[str, object]:
        return self.delegate.read_inference_execution_audit(**kwargs)  # type: ignore[arg-type]


def _semantics(
    need_id: str,
    *,
    requested_subject: str = "checkout authorization enforcement",
) -> ContextNeedSemantics:
    return ContextNeedSemantics(
        subject=requested_subject,
        question=f"Locate repository implementation evidence for {need_id}",
        scope=ContextNeedScope(scope_ref="stage:p6", repository_refs=("current",)),
        satisfaction=ContextNeedSatisfactionRequirements(
            minimum_relevant=1,
            target=1,
            priority=100,
            min_alignment_score=0.7,
            required_capabilities=("implementation",),
        ),
    )


def _planning_input(
    need_id: str,
    *,
    requested_identifiers: tuple[str, ...] | None = None,
    observed: tuple[QueryPlanningObservedSignal, ...] = (),
    pass_index: int = 0,
) -> QueryPlanningInput:
    lifecycle_identifiers = (
        requested_identifiers
        if requested_identifiers is not None
        else (need_id.replace("need-", "").replace("-", "_") + "_requested",)
    )
    return QueryPlanningInput(
        context_need_ref=need_id,
        need_semantics=_semantics(need_id),
        requested_identifiers=lifecycle_identifiers,
        observed_signals=observed,
        prior_pass_evidence_refs=tuple(item.source_ref for item in observed),
        pass_index=pass_index,
    )


def _requirement(planning_input: QueryPlanningInput) -> ContextResolutionRequirement:
    semantics = planning_input.need_semantics
    return ContextResolutionRequirement(
        id=planning_input.context_need_ref,
        knowledge_type="code",
        required=True,
        need_semantics=semantics,
        resolution_requirement=semantics.satisfaction.evidence_requirement(
            requirement_id=planning_input.context_need_ref,
            knowledge_type="code",
            required=True,
        ),
    )


def _candidate(
    candidate_id: str,
    *,
    symbol: str | None = None,
    content: str | None = None,
    metadata: dict[str, object] | None = None,
    capability: str = "implementation",
    query_terms: tuple[str, ...] = (),
    provider: str = "fixture",
    source_ref: str | None = None,
) -> EvidenceCandidate:
    bounded_content = content or (
        f"bounded repository evidence defines {symbol} for {candidate_id}"
        if symbol
        else f"bounded repository evidence for {candidate_id}"
    )
    canonical_source = source_ref or f"repository-source:{candidate_id}"
    observation_values = tuple(
        dict.fromkeys(
            item
            for item in ((symbol,) if symbol else ()) + query_terms
            if item.isidentifier()
        )
    )
    return EvidenceCandidate(
        id=candidate_id,
        provider=provider,
        source=f"src/{candidate_id}.py",
        knowledge_type="code",
        content=bounded_content,
        score=0.95,
        query_alignment_score=0.95,
        capabilities=(capability,),
        capability_sources={capability: "provider_classification"},
        query_terms=query_terms,
        source_ref=canonical_source,
        observations=tuple(
            EvidenceObservation(
                category="identifier",
                subtype="symbol" if value == symbol else "content_identifier",
                value=value,
                source_ref=canonical_source,
                provenance="test_source_fact",
            )
            for value in observation_values
        ),
        metadata=(
            metadata
            if metadata is not None
            else ({"symbols": [symbol]} if symbol else {})
        ),
    )


def _with_requested_identifier_proof(
    candidate: EvidenceCandidate,
    requested_identifiers: tuple[str, ...],
) -> EvidenceCandidate:
    if not requested_identifiers:
        return candidate
    existing = {item.value.casefold() for item in candidate.observations}
    additions = tuple(
        EvidenceObservation(
            category="identifier",
            subtype="content_identifier",
            value=value,
            source_ref=candidate.source_identity,
            provenance="targeted_fixture_source_fact",
        )
        for value in requested_identifiers
        if value.casefold() not in existing
    )
    return replace(
        candidate,
        content="\n".join((candidate.content, *requested_identifiers)),
        query_terms=tuple(
            dict.fromkeys((*candidate.query_terms, *requested_identifiers))
        ),
        observations=(*candidate.observations, *additions),
    )


def _selection(
    strategy: str = "deterministic",
    *,
    fallback: bool = False,
    fallback_on: tuple[str, ...] = (),
) -> QueryPlanningStrategySelection:
    allowed = fallback_on or (
        (
            "inference_disabled",
            "inference_unavailable",
            "inference_attempt_budget_exhausted",
            "incompatible_adapter",
            "timed_out",
            "cancelled",
            "execution_failed",
            "bounded_output_invalid",
            "declaration_invalid",
            "parse_invalid",
            "schema_invalid",
            "policy_invalid",
            "provenance_invalid",
        )
        if fallback
        else ()
    )
    return QueryPlanningStrategySelection(
        requested=strategy,  # type: ignore[arg-type]
        selected=strategy,  # type: ignore[arg-type]
        reason=f"configured {strategy} P6 fixture",
        deterministic_fallback_allowed=bool(allowed),
        inference_fallback_on=allowed,  # type: ignore[arg-type]
    )


def _coordinator(
    tmp_path: Path,
    store: object,
    *,
    inference: GovernedInferencePlanningConfiguration | None = None,
) -> GovernedQueryPlanningCoordinator:
    return GovernedQueryPlanningCoordinator(
        workspace=tmp_path,
        audit_store=store,  # type: ignore[arg-type]
        run_id="run-p6",
        demand_ref="demand-p6",
        inference=inference,
    )


def _inference_configuration(
    tmp_path: Path,
    adapter: _FakeInferenceAdapter,
) -> GovernedInferencePlanningConfiguration:
    return GovernedInferencePlanningConfiguration(
        runtime=GovernedExecutionRuntime(tmp_path),
        selection_policy=ExecutionPolicy(
            id="p6-inference-selection",
            selection="required",
            eligible_binding_refs=("binding-p6",),
            required_capabilities=("internal_inference",),
        ),
        binding=CapabilityBinding(
            id="binding-p6",
            capabilities=("internal_inference",),
            implementation_kind="fake_executor",
            availability_probe="p6-fixture",
        ),
        binding_available=True,
        executor=CoderDefinition(
            id="executor-p6",
            adapter=adapter.adapter_id,
            command=adapter.adapter_id,
            allowed_options={"model": ("model-p6",)},
        ),
        adapter=adapter,
        execution_policy=InferenceExecutionPolicy(
            id="p6-inference-policy",
            executor_ref="executor-p6",
            model="model-p6",
            compatibility_profile="restricted-inference-v1",
            allow_model_provider_transport=True,
        ),
        model="model-p6",
    )


def _resolver(
    tmp_path: Path,
    provider: _EvidenceProvider,
    *,
    max_targeted_passes: int,
) -> ContextResolver:
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    return ContextResolver(
        providers={
            "fixture": ContextProviderDefinition(
                id="fixture",
                adapter=provider.adapter_id,
                capabilities=(
                    "discovery",
                    "repository_source",
                    "code",
                    "implementation",
                ),
            )
        },
        policy=replace(
            config.context_resolution,
            providers=("fixture",),
            max_targeted_passes=max_targeted_passes,
        ),
    )


def _resolution_input(
    tmp_path: Path,
    planning_inputs: tuple[QueryPlanningInput, ...],
    provider: _EvidenceProvider,
    *,
    strategy: QueryPlanningStrategySelection | None = None,
    max_targeted_passes: int = 1,
    max_planning_signals: int = 8,
    max_inference_attempts: int = 1,
    coordinator: object | None = None,
    reusable: tuple[EvidenceCandidate, ...] = (),
    associations: tuple[ReusableEvidenceNeedAssociation, ...] = (),
) -> tuple[ContextResolver, ContextResolutionInput, DemandRepository]:
    store = DemandRepository(tmp_path, "demand-p6")
    plans = tuple(
        DeterministicQueryPlanningStrategy().plan(item) for item in planning_inputs
    )
    persisted = tuple(
        persist_context_query_plan(
            audit_store=store,
            run_id="run-p6",
            plan=plan,
        )
        for plan in plans
    )
    active_coordinator = coordinator or _coordinator(tmp_path, store)
    return (
        _resolver(
            tmp_path,
            provider,
            max_targeted_passes=max_targeted_passes,
        ),
        ContextResolutionInput(
            demand=Demand(
                id="demand-p6",
                goal="P6 fixture Demand text is not planning authority",
                repository="owner/repo",
            ),
            request_ref="resolution-p6",
            workspace=tmp_path,
            revision="fixture-revision",
            provider_ids=("fixture",),
            knowledge_types=("code",),
            requirements=tuple(_requirement(item) for item in planning_inputs),
            query_plans=plans,
            query_planning_inputs=planning_inputs,
            persisted_query_plans=persisted,
            query_plan_audit_store=store,
            query_plan_run_id="run-p6",
            reusable_evidence=reusable,
            reusable_evidence_associations=associations,
            follow_up_policy=ContextFollowUpPolicy(
                enabled=True,
                strategy=strategy or _selection(),
                max_observed_signals_per_pass=2,
                max_planning_signals=max_planning_signals,
                max_inference_attempts=max_inference_attempts,
            ),
            follow_up_planner=active_coordinator,  # type: ignore[arg-type]
        ),
        store,
    )


def test_relationship_navigation_gets_need_causal_opportunity_before_p6(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-order-history",
        requested_identifiers=("OrderHistoryService",),
    )
    root_source = "src/domain/tests/orderHistoryProbe.py"
    root = EvidenceCandidate(
        id="relationship-root",
        provider="fixture",
        source=root_source,
        source_ref=root_source,
        knowledge_type="code",
        content="def inspectOrderHistory(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="inspectOrderHistory",
                source_ref=root_source,
                provenance="test_source_fact",
            ),
        ),
        relationships=(
            EvidenceRelationship(
                type="depends_on",
                target="../services/orderHistoryService.py",
                confidence=0.95,
            ),
        ),
        revision="fixture-revision",
    )
    related_source = "src/domain/services/orderHistoryService.py"
    related = EvidenceCandidate(
        id="relationship-related",
        provider="fixture",
        source=related_source,
        source_ref=related_source,
        knowledge_type="code",
        content="class OrderHistoryService: pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        revision="fixture-revision",
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (root,),
            (planning_input.context_need_ref, "repository_source", 0): (related,),
            (planning_input.context_need_ref, "targeted", 0): (),
            (planning_input.context_need_ref, "discovery", 1): (),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    modes = [item.mode for item in provider.calls]
    assert "repository_source" in modes
    assert "targeted" in modes
    assert modes.index("repository_source") < modes.index("targeted")
    repository_call = provider.calls[modes.index("repository_source")]
    assert repository_call.repository_sources[0].source_ref == related_source

    recovered = next(
        item for item in report.candidates if item.id == related.id
    )
    assert recovered.resolved_via_relationships[0].type == "depends_on"
    assert recovered.resolved_via_relationships[0].discovered_from == root_source

    opportunities = report.need_resolution["allocator"]["opportunities"]
    navigation = next(
        item for item in opportunities
        if item["phase"] == "relationship_navigation"
    )
    follow_up = next(
        item for item in opportunities if item["phase"] == "follow_up"
    )
    assert opportunities.index(navigation) < opportunities.index(follow_up)
    assert navigation["actual_calls"] == 1
    assert navigation["actual_admitted"] == 1
    assert navigation["derivation_basis"]["hard_budget_reset"] is False
    assert follow_up["hard_budget_after"]["provider_used"] >= 1

    related_decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == related.id
        and item["requirement_id"] == planning_input.context_need_ref
    )
    assert related_decision["satisfied"] is False
    assert report.coverage.requirements[0].status == "gap"


def test_relationship_navigation_soft_shares_call_capacity_across_needs(
    tmp_path: Path,
) -> None:
    alpha = _planning_input(
        "need-alpha-history",
        requested_identifiers=("AlphaHistoryService",),
    )
    beta = _planning_input(
        "need-beta-history",
        requested_identifiers=("BetaHistoryService",),
    )
    alpha_source = "src/domain/controllers/alphaHistoryProbe.py"
    alpha_relationships = tuple(
        EvidenceRelationship(
            type="depends_on",
            target=f"../services/alpha{i:02d}.py",
            confidence=0.95,
        )
        for i in range(12)
    )
    alpha_root = EvidenceCandidate(
        id="alpha-root",
        provider="fixture",
        source=alpha_source,
        source_ref=alpha_source,
        knowledge_type="code",
        content="def inspectAlphaHistory(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="inspectAlphaHistory",
                source_ref=alpha_source,
                provenance="test_source_fact",
            ),
        ),
        relationships=alpha_relationships,
        revision="fixture-revision",
    )
    beta_source = "src/domain/tests/betaHistoryProbe.py"
    beta_root = EvidenceCandidate(
        id="beta-root",
        provider="fixture",
        source=beta_source,
        source_ref=beta_source,
        knowledge_type="code",
        content="def inspectBetaHistory(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="inspectBetaHistory",
                source_ref=beta_source,
                provenance="test_source_fact",
            ),
        ),
        relationships=(
            EvidenceRelationship(
                type="depends_on",
                target="../services/betaCritical.py",
                confidence=0.95,
            ),
        ),
        revision="fixture-revision",
    )
    responses: dict[
        tuple[str, str, int], tuple[EvidenceCandidate, ...]
    ] = {
        (alpha.context_need_ref, "discovery", 0): (alpha_root,),
        (beta.context_need_ref, "discovery", 0): (beta_root,),
        (alpha.context_need_ref, "targeted", 0): (),
        (beta.context_need_ref, "targeted", 0): (),
        (alpha.context_need_ref, "discovery", 1): (),
        (beta.context_need_ref, "discovery", 1): (),
    }
    for i in range(10):
        source = f"src/domain/services/alpha{i:02d}.py"
        responses[(alpha.context_need_ref, "repository_source", i)] = (
            EvidenceCandidate(
                id=f"alpha-related-{i:02d}",
                provider="fixture",
                source=source,
                source_ref=source,
                knowledge_type="code",
                content=f"class Alpha{i:02d}: pass",
                score=0.5,
                query_alignment_score=0.0,
                revision="fixture-revision",
            ),
        )
    beta_target = "src/domain/services/betaCritical.py"
    responses[(beta.context_need_ref, "repository_source", 0)] = (
        EvidenceCandidate(
            id="beta-critical",
            provider="fixture",
            source=beta_target,
            source_ref=beta_target,
            knowledge_type="code",
            content="class BetaCritical: pass",
            score=0.9,
            query_alignment_score=0.0,
            revision="fixture-revision",
        ),
    )
    provider = _EvidenceProvider(responses)
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (alpha, beta),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    navigation = [
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "relationship_navigation"
    ]
    assert [item["need"] for item in navigation] == [
        alpha.context_need_ref,
        beta.context_need_ref,
    ]
    assert navigation[0]["allowed_max_calls"] == 10
    assert navigation[0]["actual_calls"] == 10
    assert navigation[1]["actual_calls"] == 1
    assert navigation[1]["derivation_basis"]["hard_budget_reset"] is False

    assert any(item.id == "beta-critical" for item in report.candidates)
    beta_repository_call = next(
        item
        for item in provider.calls
        if item.mode == "repository_source"
        and item.evidence_requirements[0].id == beta.context_need_ref
    )
    assert beta_repository_call.repository_sources[0].source_ref == beta_target
    relationship_budget = report.need_resolution["budget"]
    assert relationship_budget["relationship_calls_used"] >= sum(
        item["actual_calls"] for item in navigation
    )
    assert relationship_budget["relationship_calls_used"] <= relationship_budget[
        "relationship_call_limit"
    ]
    assert relationship_budget["provider_candidate_budgets"][0][
        "used"
    ] < relationship_budget["provider_candidate_budgets"][0]["limit"]


def test_relationship_chunk_fanout_cannot_starve_a_later_canonical_target(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-structural-fairness",
        requested_identifiers=("RequiredArtifact",),
    )
    first_root_source = "src/domain/controllers/alphaProbe.py"
    second_root_source = "src/domain/tests/betaProbe.py"
    high_fanout_target = "src/domain/services/alphaHighFanout.py"
    critical_target = "src/domain/services/betaCritical.py"
    first_root = EvidenceCandidate(
        id="first-root",
        provider="fixture",
        source=first_root_source,
        source_ref=first_root_source,
        knowledge_type="code",
        content="def inspectAlpha(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        relationships=(
            EvidenceRelationship(
                type="depends_on",
                target="../services/alphaHighFanout.py",
                confidence=0.95,
            ),
        ),
        revision="fixture-revision",
    )
    second_root = replace(
        first_root,
        id="second-root",
        source=second_root_source,
        source_ref=second_root_source,
        content="def inspectBeta(): pass",
        relationships=(
            EvidenceRelationship(
                type="depends_on",
                target="../services/betaCritical.py",
                confidence=0.95,
            ),
        ),
    )
    high_fanout = tuple(
        EvidenceCandidate(
            id=f"high-fanout-{index}",
            provider="fixture",
            source=high_fanout_target,
            source_ref=high_fanout_target,
            knowledge_type="code",
            content=f"chunk {index}",
            score=0.8,
            query_alignment_score=0.0,
            capabilities=("tests",),
            capability_sources={"tests": "provider_classification"},
            revision="fixture-revision",
            checksum=f"sha256:high-fanout-{index}",
        )
        for index in range(12)
    )
    critical = EvidenceCandidate(
        id="critical-source",
        provider="fixture",
        source=critical_target,
        source_ref=critical_target,
        knowledge_type="code",
        content="class CriticalSource: pass",
        score=0.9,
        query_alignment_score=0.0,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        revision="fixture-revision",
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                first_root,
                second_root,
            ),
            (planning_input.context_need_ref, "repository_source", 0): high_fanout,
            (planning_input.context_need_ref, "repository_source", 1): (critical,),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )
    resolver.policy = replace(
        resolver.policy,
        max_candidates=8,
        max_candidates_per_provider=8,
    )

    report = resolver.resolve_input(resolution_input)

    repository_calls = [
        item for item in provider.calls if item.mode == "repository_source"
    ]
    assert [
        item.repository_sources[0].source_ref for item in repository_calls
    ] == [high_fanout_target, critical_target]
    assert [item.max_candidates for item in repository_calls] == [1, 2]
    assert any(item.id == critical.id for item in report.candidates)
    navigation = next(
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "relationship_navigation"
    )
    assert navigation["allowed_max_candidates"] == 3
    assert navigation["derivation_basis"]["protected_request_residual"] == 3
    first_navigation = next(
        item
        for item in report.relationships_followed
        if item["canonical_target"] == high_fanout_target
    )
    assert first_navigation["soft_capacity_granted"] == 1
    assert first_navigation["candidates_returned"] == len(high_fanout)
    assert first_navigation["candidates_admitted"] == 1
    budget = report.need_resolution["budget"]
    assert budget["candidates_admitted"] <= budget["request_candidate_limit"]
    assert budget["provider_candidate_budgets"][0]["used"] <= 8
    assert budget["relationship_calls_used"] == 2
    assert budget["provider_calls_used"] <= budget["provider_call_limit"]
    assert budget["relationship_nodes_used"] <= budget["relationship_node_limit"]


def test_equivalent_canonical_relationship_targets_share_one_call_and_keep_origins(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-canonical-target-deduplication")
    first_source = "src/domain/controllers/firstProbe.py"
    second_source = "src/domain/tests/secondProbe.py"
    canonical_target = "src/domain/shared/criticalSource.py"
    first_root = EvidenceCandidate(
        id="first-origin",
        provider="fixture",
        source=first_source,
        source_ref=first_source,
        knowledge_type="code",
        content="def inspectFirst(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        relationships=(
            EvidenceRelationship(
                type="depends_on",
                target="../shared/criticalSource.py",
                confidence=0.95,
            ),
        ),
        revision="fixture-revision",
    )
    second_root = replace(
        first_root,
        id="second-origin",
        source=second_source,
        source_ref=second_source,
        content="def inspectSecond(): pass",
    )
    related = EvidenceCandidate(
        id="canonical-related",
        provider="fixture",
        source=canonical_target,
        source_ref=canonical_target,
        knowledge_type="code",
        content="class CanonicalRelated: pass",
        score=0.8,
        query_alignment_score=0.0,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        revision="fixture-revision",
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                first_root,
                second_root,
            ),
            (planning_input.context_need_ref, "repository_source", 0): (related,),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    repository_calls = [
        item for item in provider.calls if item.mode == "repository_source"
    ]
    assert len(repository_calls) == 1
    assert repository_calls[0].repository_sources[0].source_ref == canonical_target
    recovered = next(item for item in report.candidates if item.id == related.id)
    assert {
        item.discovered_from for item in recovered.resolved_via_relationships
    } == {first_source, second_source}
    followed = next(
        item
        for item in report.relationships_followed
        if item["canonical_target"] == canonical_target
    )
    assert followed["duplicate_opportunities_collapsed"] == 1
    assert {item["from"] for item in followed["origins"]} == {
        first_source,
        second_source,
    }


def test_relationship_snapshot_stops_later_targets_after_gap_is_satisfied(
    tmp_path: Path,
) -> None:
    requested_identifier = "AlphaCriticalSource"
    planning_input = _planning_input(
        "need-incremental-relationship-snapshot",
        requested_identifiers=(requested_identifier,),
    )
    root_source = "src/domain/tests/structuralProbe.py"
    first_target = "src/domain/services/alphaCriticalSource.py"
    second_target = "src/domain/services/betaUnneededSource.py"
    root = EvidenceCandidate(
        id="snapshot-root",
        provider="fixture",
        source=root_source,
        source_ref=root_source,
        knowledge_type="code",
        content="def inspectCriticalSource(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        relationships=(
            EvidenceRelationship("depends_on", "../services/alphaCriticalSource.py"),
            EvidenceRelationship("depends_on", "../services/betaUnneededSource.py"),
        ),
        revision="fixture-revision",
    )
    satisfying = EvidenceCandidate(
        id="satisfying-structural-source",
        provider="fixture",
        source=first_target,
        source_ref=first_target,
        knowledge_type="code",
        content=f"class {requested_identifier}: pass",
        score=0.95,
        query_alignment_score=0.95,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value=requested_identifier,
                source_ref=first_target,
                provenance="test_source_fact",
            ),
        ),
        revision="fixture-revision",
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (root,),
            (planning_input.context_need_ref, "repository_source", 0): (
                satisfying,
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    repository_calls = [
        item for item in provider.calls if item.mode == "repository_source"
    ]
    assert [item.repository_sources[0].source_ref for item in repository_calls] == [
        first_target
    ]
    assert not any(item.mode == "targeted" for item in provider.calls)
    assert report.coverage.requirements[0].status == "satisfied"
    assert any(
        item["canonical_target"] == second_target
        and item["reason"] == "need_satisfied_after_relationship_opportunity"
        for item in report.relationships_not_followed
    )


def test_partial_relationship_use_releases_residual_capacity_to_p6(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-navigation-residual",
        requested_identifiers=("FinalRequiredSource",),
    )
    root_source = "src/domain/tests/residualProbe.py"
    related_target = "src/domain/services/structuralHint.py"
    root = EvidenceCandidate(
        id="residual-root",
        provider="fixture",
        source=root_source,
        source_ref=root_source,
        knowledge_type="code",
        content="def inspectResidual(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        relationships=(
            EvidenceRelationship("depends_on", "../services/structuralHint.py"),
        ),
        revision="fixture-revision",
    )
    structural_hint = EvidenceCandidate(
        id="structural-hint",
        provider="fixture",
        source=related_target,
        source_ref=related_target,
        knowledge_type="code",
        content="def resolveNavigationResidual(): pass",
        score=0.8,
        query_alignment_score=0.0,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="resolveNavigationResidual",
                source_ref=related_target,
                provenance="test_source_fact",
            ),
        ),
        revision="fixture-revision",
    )
    targeted = _candidate(
        "targeted-required-source",
        query_terms=("resolveNavigationResidual",),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (root,),
            (planning_input.context_need_ref, "repository_source", 0): (
                structural_hint,
            ),
            (planning_input.context_need_ref, "targeted", 0): (targeted,),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls[:3]] == [
        "discovery",
        "repository_source",
        "targeted",
    ]
    navigation = next(
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "relationship_navigation"
    )
    follow_up = next(
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "follow_up"
    )
    assert navigation["actual_admitted"] == 1
    assert navigation["unused_released"] > 0
    assert follow_up["actual_admitted"] == 1
    assert follow_up["hard_budget_after"]["provider_used"] == 3
    assert report.coverage.requirements[0].status == "satisfied"


def test_empty_relationship_target_releases_share_to_later_navigation_and_p6(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-empty-navigation-result",
        requested_identifiers=("FinalRequiredSource",),
    )
    root_source = "src/domain/tests/emptyResultProbe.py"
    missing_target = "src/domain/services/alphaMissingSource.py"
    hint_target = "src/domain/services/betaStructuralHint.py"
    root = EvidenceCandidate(
        id="empty-result-root",
        provider="fixture",
        source=root_source,
        source_ref=root_source,
        knowledge_type="code",
        content="def inspectEmptyResult(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        relationships=(
            EvidenceRelationship("depends_on", "../services/alphaMissingSource.py"),
            EvidenceRelationship("depends_on", "../services/betaStructuralHint.py"),
        ),
        revision="fixture-revision",
    )
    hint = EvidenceCandidate(
        id="post-empty-structural-hint",
        provider="fixture",
        source=hint_target,
        source_ref=hint_target,
        knowledge_type="code",
        content="def resolveEmptyFallback(): pass",
        score=0.8,
        query_alignment_score=0.0,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="resolveEmptyFallback",
                source_ref=hint_target,
                provenance="test_source_fact",
            ),
        ),
        revision="fixture-revision",
    )
    targeted = _candidate(
        "empty-result-targeted-source",
        query_terms=("resolveEmptyFallback",),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (root,),
            (planning_input.context_need_ref, "repository_source", 0): (),
            (planning_input.context_need_ref, "repository_source", 1): (hint,),
            (planning_input.context_need_ref, "targeted", 0): (targeted,),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
    )

    report = resolver.resolve_input(resolution_input)

    repository_calls = [
        item for item in provider.calls if item.mode == "repository_source"
    ]
    assert [item.repository_sources[0].source_ref for item in repository_calls] == [
        missing_target,
        hint_target,
    ]
    empty_audit = next(
        item
        for item in report.relationships_not_followed
        if item.get("canonical_target") == missing_target
        and item.get("reason") == "provider_returned_no_evidence"
    )
    assert empty_audit["candidates_admitted"] == 0
    assert empty_audit["unused_capacity_released"] == empty_audit[
        "soft_capacity_granted"
    ]
    assert any(item.mode == "targeted" for item in provider.calls)
    assert report.coverage.requirements[0].status == "satisfied"


def test_early_need_completion_preserves_later_targeted_candidate_capacity(
    tmp_path: Path,
) -> None:
    completed = _planning_input(
        "need-early-satisfied",
        requested_identifiers=("EarlyReadySource",),
    )
    remaining = _planning_input(
        "need-targeted-required",
        requested_identifiers=("FinalRequiredSource",),
    )
    root_source = "src/domain/probes/navigationSeed.py"
    first_target = "src/domain/services/firstNavigationBranch.py"
    second_target = "src/domain/services/secondNavigationBranch.py"
    navigation_root = EvidenceCandidate(
        id="navigation-seed",
        provider="fixture",
        source=root_source,
        source_ref=root_source,
        knowledge_type="code",
        content="def NavigationSeed(): pass",
        score=0.9,
        query_alignment_score=0.9,
        capabilities=("tests",),
        capability_sources={"tests": "provider_classification"},
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="NavigationSeed",
                source_ref=root_source,
                provenance="test_source_fact",
            ),
        ),
        relationships=(
            EvidenceRelationship("depends_on", "../services/firstNavigationBranch.py"),
            EvidenceRelationship("depends_on", "../services/secondNavigationBranch.py"),
        ),
        revision="fixture-revision",
    )

    def relationship_page(target: str, prefix: str) -> tuple[EvidenceCandidate, ...]:
        return tuple(
            replace(
                _candidate(
                    f"{prefix}-{index}",
                    capability="tests",
                    query_terms=("NavigationSeed",),
                    source_ref=target,
                ),
                source=target,
                revision="fixture-revision",
            )
            for index in range(5)
        )

    provider = _EvidenceProvider(
        {
            (completed.context_need_ref, "discovery", 0): (
                _candidate("early-ready", symbol="EarlyReadySource"),
            ),
            (remaining.context_need_ref, "discovery", 0): (navigation_root,),
            (remaining.context_need_ref, "repository_source", 0): relationship_page(
                first_target, "first-branch"
            ),
            (remaining.context_need_ref, "repository_source", 1): relationship_page(
                second_target, "second-branch"
            ),
            (remaining.context_need_ref, "targeted", 0): (
                _candidate(
                    "targeted-required-source",
                    query_terms=("NavigationSeed",),
                ),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (completed, remaining),
        provider,
        max_targeted_passes=1,
    )
    resolver.policy = replace(
        resolver.policy,
        max_candidates=12,
        max_candidates_per_provider=12,
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.status for item in report.coverage.requirements] == [
        "satisfied",
        "satisfied",
    ]
    targeted_calls = [item for item in provider.calls if item.mode == "targeted"]
    assert [item.evidence_requirements[0].id for item in targeted_calls] == [
        remaining.context_need_ref
    ]
    navigation = next(
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "relationship_navigation"
    )
    assert navigation["allowed_max_candidates"] == 5
    assert navigation["derivation_basis"]["future_candidate_consuming_phases"] == [
        "targeted_round_1"
    ]
    assert navigation["derivation_basis"]["protected_request_residual"] > 0
    assert navigation["derivation_basis"]["effective_phase_allowance"] == 5
    budget = report.need_resolution["budget"]
    assert budget["candidates_admitted"] <= budget["request_candidate_limit"]
    assert budget["provider_candidate_budgets"][0]["used"] <= 12


def test_deterministic_follow_up_preserves_prior_need_branch_and_adds_only_observed_refinement(
    tmp_path: Path,
) -> None:
    first = _planning_input("need-checkout-history")
    second = _planning_input("need-checkout-tests")
    prior_plan = DeterministicQueryPlanningStrategy().plan_many((first, second))[0]
    prior_identities = {
        (signal.value.casefold(), signal.type)
        for signal in prior_plan.query.signals
    }
    prior_protected = {
        (signal.value.casefold(), signal.type)
        for signal in prior_plan.query.signals
        if signal.protected or signal.required
    }
    observed = QueryPlanningObservedSignal(
        value="resolveCheckoutAuthorization",
        kind="observed_repository",
        source_ref="repository-source:checkout-observer",
        pass_index=0,
    )
    follow_input = replace(
        first,
        observed_signals=(observed,),
        prior_pass_evidence_refs=(observed.source_ref,),
        pass_index=1,
    )
    store = DemandRepository(tmp_path, "demand-p6")
    outcome = _coordinator(tmp_path, store).plan_follow_up(
        planning_input=follow_input,
        prior_plan=prior_plan,
        selection=_selection(),
        max_new_signals=4,
        inference_allowed=False,
    )

    assert outcome.persisted_plan is not None
    successor = outcome.persisted_plan.plan
    successor_identities = {
        (signal.value.casefold(), signal.type)
        for signal in successor.query.signals
    }
    assert prior_identities.issubset(successor_identities)
    assert prior_protected.issubset(successor_identities)
    assert successor_identities - prior_identities == {
        ("resolvecheckoutauthorization", "exact")
    }
    assert len(successor.query.signals) == len(prior_plan.query.signals) + 1

    observed_indexes = {
        index
        for index, provenance in enumerate(successor.signal_provenance)
        if provenance.knowledge_kind == "observed_repository"
    }
    assert len(observed_indexes) == 1
    observed_index = next(iter(observed_indexes))
    observed_group = next(
        group
        for group in successor.signal_groups
        if group.signal_indexes == (observed_index,)
    )
    assert observed_group.operator == "any"
    assert observed_group.source_refs == (observed.source_ref,)

    prior_need_values = {
        signal.value.casefold()
        for group in prior_plan.signal_groups
        if any(
            prior_plan.signal_provenance[index].knowledge_kind
            != "observed_repository"
            for index in group.signal_indexes
        )
        for index in group.signal_indexes
        for signal in (prior_plan.query.signals[index],)
    }
    successor_need_values = {
        successor.query.signals[index].value.casefold()
        for group in successor.signal_groups
        if any(
            successor.signal_provenance[index].knowledge_kind
            != "observed_repository"
            for index in group.signal_indexes
        )
        for index in group.signal_indexes
    }
    assert prior_need_values.issubset(successor_need_values)


def test_p6_rejects_casefolded_query_echo_and_keeps_compound_need_affine_symbol(
    tmp_path: Path,
) -> None:
    base_input = _planning_input("need-catalog-history")
    planning_input = replace(
        base_input,
        need_semantics=_semantics(
            base_input.context_need_ref,
            requested_subject="catalog history",
        ),
    )
    source_ref = "repository-source:casefolded-lead"
    lead = replace(
        _candidate(
            "casefolded-lead",
            symbol="getcataloghistory",
            capability="tests",
            source_ref=source_ref,
            content=(
                "const catalog = {};\n"
                "const logger = {};\n"
                "const _id = 'fixture';\n"
                "const __testables = {};\n"
                "function getcataloghistory() {}"
            ),
            query_terms=("catalog", "logger", "_id", "__testables"),
        ),
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="catalog",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="logger",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="_id",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="__testables",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="getcataloghistory",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
        ),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (lead,),
            (planning_input.context_need_ref, "targeted", 0): (),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    resolver.resolve_input(resolution_input)

    targeted_terms = set(provider.calls[1].query.exact_terms)
    assert "getcataloghistory" in targeted_terms
    assert "catalog" not in targeted_terms
    assert "logger" not in targeted_terms
    assert "_id" not in targeted_terms
    assert "__testables" not in targeted_terms


def test_p6_prefers_declared_symbols_and_rejects_plain_lexical_content_noise(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-high-signal-observation")
    lead = _candidate(
        "structural-lead",
        symbol="resolveCatalogHistory",
        capability="tests",
        query_terms=("async", "await", "catch", "body"),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (lead,),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "implementation-hit",
                    symbol="resolveCatalogHistory",
                    query_terms=("resolveCatalogHistory",),
                ),
            ),
        }
    )
    resolver, resolution_input, store = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "targeted"]
    targeted_query = provider.calls[1].query
    assert "resolveCatalogHistory" in targeted_query.exact_terms
    assert not {"async", "await", "catch", "body"}.intersection(
        targeted_query.exact_terms
    )
    persisted = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=report.need_resolution["follow_up"]["passes"][0][
            "accepted_follow_up_plan_ref"
        ],
    )
    observed_values = {
        signal.value
        for signal, provenance in zip(
            persisted.plan.query.signals,
            persisted.plan.signal_provenance,
            strict=True,
        )
        if provenance.knowledge_kind == "observed_repository"
    }
    assert observed_values == {"resolveCatalogHistory"}


def test_p6_ranks_declared_symbols_by_need_affinity_before_bounded_selection(
    tmp_path: Path,
) -> None:
    base_input = _planning_input("need-catalog-history")
    planning_input = replace(
        base_input,
        need_semantics=_semantics(
            base_input.context_need_ref,
            requested_subject="catalog history",
        ),
    )
    source_ref = "repository-source:multi-symbol-lead"
    lead = replace(
        _candidate(
            "multi-symbol-lead",
            symbol="buildGenericPrompt",
            capability="tests",
            source_ref=source_ref,
            content=(
                "function buildGenericPrompt() {}\n"
                "function createCatalog() {}\n"
                "function getCatalogHistory() {}"
            ),
        ),
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="buildGenericPrompt",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="createCatalog",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="getCatalogHistory",
                source_ref=source_ref,
                provenance="test_source_fact",
            ),
        ),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (lead,),
            (planning_input.context_need_ref, "targeted", 0): (),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    resolver.resolve_input(resolution_input)

    targeted_terms = set(provider.calls[1].query.exact_terms)
    assert "getCatalogHistory" in targeted_terms
    assert "createCatalog" in targeted_terms
    assert "buildGenericPrompt" not in targeted_terms


def test_content_only_identifier_does_not_gain_observed_repository_authority(
    tmp_path: Path,
) -> None:
    canonical_identifier = "listcatalogentries"
    source_identifier = "listCatalogEntries"
    planning_input = _planning_input(
        "need-content-identifier-observation",
        requested_identifiers=(),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "test-pattern-lead",
                    content=f"service.{source_identifier}(filters)",
                    query_terms=(canonical_identifier,),
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "implementation-hit",
                    symbol=source_identifier,
                    query_terms=(canonical_identifier,),
                ),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "discovery"]
    follow_up = report.need_resolution["follow_up"]
    assert follow_up["budget"]["observed_signals_used"] == 0
    assert (
        follow_up["stop_reasons"][planning_input.context_need_ref]
        == "no_new_grounded_observations"
    )


def test_p6_prefers_higher_query_alignment_before_identifier_length(
    tmp_path: Path,
) -> None:
    base_input = _planning_input("need-catalog")
    planning_input = replace(
        base_input,
        need_semantics=_semantics(
            base_input.context_need_ref,
            requested_subject="catalog",
        ),
    )
    low_alignment = replace(
        _candidate(
            "low-alignment",
            symbol="buildExtremelyLongCatalogSnapshotRepresentation",
            capability="tests",
        ),
        query_alignment_score=0.2,
        score=0.95,
    )
    high_alignment = replace(
        _candidate(
            "high-alignment",
            symbol="loadCatalogData",
            capability="tests",
        ),
        query_alignment_score=0.9,
        score=0.95,
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                low_alignment,
                high_alignment,
            ),
            (planning_input.context_need_ref, "targeted", 0): (),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )
    resolution_input = replace(
        resolution_input,
        follow_up_policy=replace(
            resolution_input.follow_up_policy,
            max_observed_signals_per_pass=1,
        ),
    )

    resolver.resolve_input(resolution_input)

    targeted_terms = set(provider.calls[1].query.exact_terms)
    assert "loadCatalogData" in targeted_terms
    assert "buildExtremelyLongCatalogSnapshotRepresentation" not in targeted_terms


def test_observed_vocabulary_drives_persisted_targeted_follow_up(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-checkout-authorization")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "structural-lead",
                    symbol="authorizeCheckoutCommand",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "implementation-hit",
                    symbol="authorizeCheckoutCommand",
                    query_terms=("authorizeCheckoutCommand",),
                ),
            ),
        }
    )
    resolver, resolution_input, store = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "targeted"]
    assert "authorizeCheckoutCommand" in provider.calls[1].query.exact_terms
    assert report.coverage.gaps == ()
    follow_up = report.need_resolution["follow_up"]
    assert follow_up["budget"]["passes_used"] == 1
    audit = follow_up["passes"][0]
    assert audit["pass"] == 1
    assert audit["need"] == planning_input.context_need_ref
    assert audit["observed_evidence_refs"] == [
        "repository-source:structural-lead"
    ]
    assert audit["stop_reason"] == "satisfied"
    persisted = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=audit["accepted_follow_up_plan_ref"],
    )
    index = next(
        index
        for index, signal in enumerate(persisted.plan.query.signals)
        if signal.value == "authorizeCheckoutCommand"
    )
    provenance = persisted.plan.signal_provenance[index]
    assert provenance.knowledge_kind == "observed_repository"
    assert provenance.grounding == "grounded"
    assert provenance.source_ref == "repository-source:structural-lead"
    assert provenance.pass_index == 0
    validate_canonical_contract(
        "context-query-plan.schema.json",
        persisted.plan.to_mapping(),
        version=persisted.plan.schema_version,
    )
    validate("context-resolution.schema.json", report.to_mapping())


def test_follow_up_reevaluation_does_not_upgrade_observed_signal_to_need_authority(
    tmp_path: Path,
) -> None:
    observed_symbol = "ExistingRepositoryHandler"
    planning_input = _planning_input(
        "need-existing-implementation",
        requested_identifiers=(),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "repository-observer-a",
                    symbol=observed_symbol,
                    capability="tests",
                    source_ref="repository-source:observer-a",
                ),
                _candidate(
                    "existing-implementation-b",
                    query_terms=(observed_symbol,),
                    source_ref="repository-source:implementation-b",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "must-not-be-retrieved",
                    symbol=observed_symbol,
                    query_terms=(observed_symbol,),
                ),
            ),
        }
    )
    resolver, resolution_input, store = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == [
        "discovery",
        "targeted",
        "discovery",
    ]
    assert len(report.coverage.gaps) == 1
    pass_facts = report.need_resolution["follow_up"]["passes"][0]
    assert pass_facts["existing_evidence_reevaluated"] is True
    assert pass_facts["satisfied_before_reevaluation"] is False
    assert pass_facts["satisfied_after_reevaluation"] is False
    assert pass_facts["provider_retrieval_required"] is True
    assert pass_facts["targeted_call_count"] == 1
    assert pass_facts["provider"] == "fixture"
    persisted = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=pass_facts["accepted_follow_up_plan_ref"],
    )
    observed = next(
        provenance
        for provenance in persisted.plan.signal_provenance
        if provenance.knowledge_kind == "observed_repository"
    )
    assert observed.grounding == "grounded"
    assert observed.source_ref == "repository-source:observer-a"
    decisions = {
        item["candidate_id"]: item
        for item in report.need_resolution["candidate_need_evaluations"]
    }
    assert decisions["repository-observer-a"]["grounded"] is False
    assert (
        decisions["repository-observer-a"]["grounding_reason"]
        == "observed_repository_self_grounding_rejected"
    )
    assert decisions["existing-implementation-b"]["grounded"] is True
    assert (
        decisions["existing-implementation-b"]["grounding_reason"]
        == "grounded_query_signal_observed"
    )
    assert decisions["existing-implementation-b"]["satisfied"] is False


def test_follow_up_reevaluation_keeps_capability_insufficient_evidence_unresolved(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-capability-boundary")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "structural-only",
                    symbol="ObservedStructuralHelper",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == [
        "discovery",
        "targeted",
        "discovery",
    ]
    pass_facts = report.need_resolution["follow_up"]["passes"][0]
    assert pass_facts["existing_evidence_reevaluated"] is True
    assert pass_facts["satisfied_after_reevaluation"] is False
    assert pass_facts["provider_retrieval_required"] is True
    assert pass_facts["targeted_call_count"] == 1
    decision = next(
        item
        for item in report.need_resolution["candidate_need_evaluations"]
        if item["candidate_id"] == "structural-only"
    )
    assert decision["grounded"] is False
    assert (
        decision["grounding_reason"]
        == "observed_repository_self_grounding_rejected"
    )
    assert decision["capability_compatible"] is False
    assert decision["satisfied"] is False


@pytest.mark.parametrize(
    "metadata",
    [
        {"symbols": ["InventedHandler"]},
        {"observed_identifiers": ["EchoedRequestHandler"]},
    ],
)
def test_metadata_identifier_without_source_native_proof_is_not_observed(
    tmp_path: Path,
    metadata: dict[str, object],
) -> None:
    planning_input = _planning_input("need-no-metadata-authority")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "metadata-echo",
                    content="bounded source evidence with no matching declaration",
                    metadata=metadata,
                    capability="tests",
                ),
            )
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "discovery"]
    assert report.need_resolution["skipped_need_reasons"] == {
        planning_input.context_need_ref: "no_new_grounded_observations"
    }
    assert report.need_resolution["follow_up"]["passes"] == []


def test_source_native_symbol_proof_preserves_evidence_source_and_pass(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-real-handler")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "real-handler-source",
                    symbol="RealHandler",
                    content="class RealHandler:\n    pass",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "real-handler-implementation",
                    symbol="RealHandler",
                    query_terms=("RealHandler",),
                ),
            ),
        }
    )
    resolver, resolution_input, store = _resolution_input(
        tmp_path, (planning_input,), provider
    )

    report = resolver.resolve_input(resolution_input)
    pass_facts = report.need_resolution["follow_up"]["passes"][0]
    persisted = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=pass_facts["accepted_follow_up_plan_ref"],
    )
    index = next(
        index
        for index, signal in enumerate(persisted.plan.query.signals)
        if signal.value == "RealHandler"
    )
    provenance = persisted.plan.signal_provenance[index]

    assert provenance.knowledge_kind == "observed_repository"
    assert provenance.grounding == "grounded"
    assert provenance.source_ref == "repository-source:real-handler-source"
    assert provenance.pass_index == 0


def test_requested_identifier_and_observed_repository_identifier_do_not_rewrite(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-usage-history", requested_identifiers=("get_future_history",)
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "usage-lead",
                    symbol="loadUsageHistory",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "usage-hit",
                    symbol="loadUsageHistory",
                    query_terms=("loadUsageHistory",),
                ),
            ),
        }
    )
    resolver, resolution_input, store = _resolution_input(
        tmp_path, (planning_input,), provider
    )
    report = resolver.resolve_input(resolution_input)
    plan_ref = report.need_resolution["follow_up"]["passes"][0][
        "accepted_follow_up_plan_ref"
    ]
    plan = replay_context_query_plan(
        audit_store=store, run_id="run-p6", plan_ref=plan_ref
    ).plan
    facts = {
        signal.value: provenance
        for signal, provenance in zip(
            plan.query.signals, plan.signal_provenance, strict=True
        )
    }

    assert facts["get_future_history"].knowledge_kind == "requested_identifier"
    assert facts["get_future_history"].grounding == "ungrounded"
    assert facts["loadUsageHistory"].knowledge_kind == "observed_repository"
    assert facts["loadUsageHistory"].grounding == "grounded"


def test_no_structural_observation_stops_without_planner_or_targeted_call(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-generic-distractor")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate("semantic-only", capability="tests"),
            )
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    counting = _CountingCoordinator(_coordinator(tmp_path, store))
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        coordinator=counting,
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "discovery"]
    assert counting.calls == 0
    assert report.need_resolution["skipped_need_reasons"] == {
        planning_input.context_need_ref: "no_new_grounded_observations"
    }
    assert report.coverage.gaps


def test_follow_up_input_cannot_replace_lifecycle_owned_need_semantics(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-owned-semantics")
    provider = _EvidenceProvider({})
    resolver, resolution_input, _ = _resolution_input(
        tmp_path, (planning_input,), provider
    )
    changed = replace(
        planning_input,
        need_semantics=_semantics(
            planning_input.context_need_ref,
            requested_subject="different semantics",
        ),
    )

    with pytest.raises(ValueError, match="lifecycle-owned Need semantics"):
        resolver.resolve_input(
            replace(resolution_input, query_planning_inputs=(changed,))
        )

    assert provider.calls == []


def test_refinement_round_bound_has_no_planner_or_provider_n_plus_one(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-bounded-passes")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate("lead-zero", symbol="RepositorySignalZero", capability="tests"),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate("lead-one", symbol="RepositorySignalOne", capability="tests"),
            ),
            (planning_input.context_need_ref, "targeted", 1): (
                _candidate("lead-two", symbol="RepositorySignalTwo", capability="tests"),
            ),
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    counting = _CountingCoordinator(_coordinator(tmp_path, store))
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        max_targeted_passes=2,
        coordinator=counting,
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == [
        "discovery",
        "targeted",
        "targeted",
        "discovery",
    ]
    assert counting.calls == 2
    assert report.need_resolution["follow_up"]["budget"]["passes_used"] == 2
    assert report.need_resolution["skipped_need_reasons"] == {
        planning_input.context_need_ref: "targeted_pass_budget_exhausted"
    }


def test_already_satisfied_reuse_has_zero_follow_up_effects(tmp_path: Path) -> None:
    planning_input = _planning_input("need-reused")
    plan = DeterministicQueryPlanningStrategy().plan(planning_input)
    reusable = _candidate(
        "reused",
        provider="reuse",
        query_terms=tuple(item.value for item in plan.query.signals),
    )
    provider = _EvidenceProvider({})
    store = DemandRepository(tmp_path, "demand-p6")
    counting = _CountingCoordinator(_coordinator(tmp_path, store))
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        coordinator=counting,
        reusable=(reusable,),
        associations=(
            ReusableEvidenceNeedAssociation(
                candidate_id=reusable.id,
                context_need_ref=planning_input.context_need_ref,
                grounding_evidence_refs=("evidence:reuse:need-reused",),
            ),
        ),
    )

    report = resolver.resolve_input(resolution_input)

    assert report.coverage.gaps == ()
    assert provider.calls == []
    assert counting.calls == 0
    assert report.need_resolution["follow_up"]["budget"]["passes_used"] == 0


def test_single_refinement_round_visits_each_unresolved_need_deterministically(
    tmp_path: Path,
) -> None:
    first = _planning_input("need-alpha")
    second = _planning_input("need-beta")
    provider = _EvidenceProvider(
        {
            (first.context_need_ref, "discovery", 0): (
                _candidate("alpha-lead", symbol="AlphaRepositorySignal", capability="tests"),
            ),
            (second.context_need_ref, "discovery", 0): (
                _candidate("beta-lead", symbol="BetaRepositorySignal", capability="tests"),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (first, second),
        provider,
        max_targeted_passes=1,
    )

    report = resolver.resolve_input(resolution_input)

    targeted = [item for item in provider.calls if item.mode == "targeted"]
    assert [item.evidence_requirements[0].id for item in targeted] == [
        "need-alpha",
        "need-beta",
    ]
    assert report.need_resolution["follow_up"]["budget"]["passes_used"] == 1
    assert report.need_resolution["follow_up"]["budget"][
        "round_need_attempts"
    ] == {"1": ["need-alpha", "need-beta"]}
    assert report.need_resolution["skipped_need_reasons"] == {
        "need-alpha": "targeted_pass_budget_exhausted",
        "need-beta": "targeted_pass_budget_exhausted",
    }


def test_progressive_candidate_staging_preserves_refinement_without_budget_reset(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-progressive-retrieval")
    discovery = tuple(
        _candidate(
            f"discovery-{index}",
            symbol=f"RepositorySignal{index}",
            capability="tests",
        )
        for index in range(80)
    )
    targeted = tuple(
        _candidate(
            f"targeted-{index}",
            query_terms=("RepositorySignal0",),
        )
        for index in range(80)
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): discovery,
            (planning_input.context_need_ref, "targeted", 0): targeted,
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        max_targeted_passes=1,
    )

    report = resolver.resolve_input(resolution_input)

    assert [(item.mode, item.max_candidates) for item in provider.calls] == [
        ("discovery", 40),
        ("targeted", 40),
    ]
    budget = report.need_resolution["budget"]
    assert budget["candidates_admitted"] == 80
    assert budget["candidates_by_provider"] == {"fixture": 80}
    assert budget["request_candidate_limit"] == 100
    assert budget["provider_candidate_budgets"] == [
        {"provider": "fixture", "limit": 80, "used": 80, "remaining": 0}
    ]
    allocator = report.need_resolution["allocator"]
    assert allocator["progressive_stage_enabled"] is True
    assert allocator["initial_provider_stages"] == [
        {
            "provider": "fixture",
            "limit": 40,
            "used": 40,
            "unused_released": 0,
            "hard_remaining_after_initial": 40,
        }
    ]
    assert [item["phase"] for item in allocator["opportunities"]] == [
        "initial_required",
        "relationship_navigation",
        "follow_up",
    ]


def test_progressive_staging_reclaims_residual_when_refinement_cannot_start(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-reclaim-discovery")
    first_page = tuple(
        _candidate(
            f"initial-{index}",
            capability="tests",
        )
        for index in range(40)
    )
    second_page = tuple(
        _candidate(
            f"reclaim-{index}",
            capability="tests",
        )
        for index in range(40)
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): first_page,
            (planning_input.context_need_ref, "discovery", 1): second_page,
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        max_targeted_passes=1,
    )

    report = resolver.resolve_input(resolution_input)

    assert [(item.mode, item.max_candidates) for item in provider.calls] == [
        ("discovery", 40),
        ("discovery", 40),
    ]
    assert not any(item.mode == "targeted" for item in provider.calls)
    budget = report.need_resolution["budget"]
    assert budget["candidates_admitted"] == 80
    assert budget["candidates_by_provider"] == {"fixture": 80}
    assert budget["provider_candidate_budgets"] == [
        {"provider": "fixture", "limit": 80, "used": 80, "remaining": 0}
    ]
    assert report.need_resolution["skipped_need_reasons"][
        planning_input.context_need_ref
    ] == "no_new_grounded_observations"
    assert any(
        item["phase"] == "reclaim_discovery"
        and item["need"] == planning_input.context_need_ref
        for item in report.need_resolution["scheduling"]["decisions"]
    )
    assert [item["phase"] for item in report.need_resolution["allocator"]["opportunities"]] == [
        "initial_required",
        "relationship_navigation",
        "reclaim_discovery",
    ]


def test_refinement_round_soft_shares_preserve_each_unresolved_need_opportunity(
    tmp_path: Path,
) -> None:
    first = _planning_input("need-alpha")
    second = _planning_input("need-beta")
    provider = _EvidenceProvider(
        {
            (first.context_need_ref, "discovery", 0): (
                _candidate(
                    "alpha-lead",
                    symbol="AlphaRepositorySignal",
                    capability="tests",
                ),
            ),
            (second.context_need_ref, "discovery", 0): (
                _candidate(
                    "beta-lead",
                    symbol="BetaRepositorySignal",
                    capability="tests",
                ),
            ),
            (first.context_need_ref, "targeted", 0): tuple(
                _candidate(
                    f"alpha-targeted-{index}",
                    capability="tests",
                    query_terms=("AlphaRepositorySignal",),
                )
                for index in range(80)
            ),
            (second.context_need_ref, "targeted", 0): tuple(
                _candidate(
                    f"beta-targeted-{index}",
                    capability="tests",
                    query_terms=("BetaRepositorySignal",),
                )
                for index in range(80)
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (first, second),
        provider,
        max_targeted_passes=1,
    )

    report = resolver.resolve_input(resolution_input)

    targeted = [item for item in provider.calls if item.mode == "targeted"]
    assert [item.evidence_requirements[0].id for item in targeted] == [
        first.context_need_ref,
        second.context_need_ref,
    ]
    assert [item.max_candidates for item in targeted] == [39, 39]

    navigation = [
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "relationship_navigation"
    ]
    assert [item["need"] for item in navigation] == [
        first.context_need_ref,
        second.context_need_ref,
    ]
    assert all(item["actual_calls"] == 0 for item in navigation)
    assert all(item["actual_admitted"] == 0 for item in navigation)
    assert all(item["unused_released"] > 0 for item in navigation)
    assert {
        item["hard_budget_after"]["provider_used"] for item in navigation
    } == {2}

    assert report.need_resolution["budget"]["candidates_by_provider"] == {
        "fixture": 80
    }


def test_first_targeted_round_preserves_capacity_for_a_later_configured_round(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-multi-round-refinement",
        requested_identifiers=("FinalRequiredSource",),
    )
    first_round = (
        _candidate(
            "round-two-pivot",
            symbol="RoundTwoPivot",
            capability="tests",
            query_terms=("RoundOnePivot",),
        ),
        *tuple(
            _candidate(
                f"round-one-noise-{index}",
                capability="tests",
                query_terms=("RoundOnePivot",),
            )
            for index in range(10)
        ),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "round-one-root",
                    symbol="RoundOnePivot",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): first_round,
            (planning_input.context_need_ref, "targeted", 1): (
                _candidate(
                    "final-required-source",
                    query_terms=("RoundTwoPivot",),
                ),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        max_targeted_passes=2,
    )
    resolver.policy = replace(
        resolver.policy,
        max_candidates=12,
        max_candidates_per_provider=12,
    )

    report = resolver.resolve_input(resolution_input)

    targeted_calls = [item for item in provider.calls if item.mode == "targeted"]
    assert [item.max_candidates for item in targeted_calls] == [5, 6]
    assert report.coverage.requirements[0].status == "satisfied"
    follow_up_opportunities = [
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "follow_up"
    ]
    assert follow_up_opportunities[0]["derivation_basis"][
        "future_candidate_consuming_phases"
    ] == ["targeted_round_2"]
    assert follow_up_opportunities[0]["derivation_basis"][
        "protected_request_residual"
    ] > 0
    assert follow_up_opportunities[1]["derivation_basis"][
        "future_candidate_consuming_phases"
    ] == []
    assert report.need_resolution["budget"]["candidates_admitted"] == 7


def test_satisfying_first_targeted_round_skips_later_round_and_releases_capacity(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input(
        "need-first-round-satisfaction",
        requested_identifiers=("FirstRoundRequiredSource",),
    )
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "first-round-root",
                    symbol="FirstRoundPivot",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "first-round-required-source",
                    query_terms=("FirstRoundPivot",),
                ),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        max_targeted_passes=2,
    )
    resolver.policy = replace(
        resolver.policy,
        max_candidates=12,
        max_candidates_per_provider=12,
    )

    report = resolver.resolve_input(resolution_input)

    targeted_calls = [item for item in provider.calls if item.mode == "targeted"]
    assert len(targeted_calls) == 1
    assert report.coverage.requirements[0].status == "satisfied"
    follow_up = next(
        item
        for item in report.need_resolution["allocator"]["opportunities"]
        if item["phase"] == "follow_up"
    )
    assert follow_up["actual_admitted"] == 1
    assert follow_up["unused_released"] > 0
    assert report.need_resolution["budget"]["provider_candidate_budgets"][0][
        "remaining"
    ] > 0


def test_observation_bound_is_fairly_shared_across_needs_in_one_round(
    tmp_path: Path,
) -> None:
    first = _planning_input("need-alpha")
    second = _planning_input("need-beta")
    provider = _EvidenceProvider(
        {
            (first.context_need_ref, "discovery", 0): (
                _candidate(
                    "alpha-lead-one",
                    symbol="AlphaRepositorySignal",
                    capability="tests",
                ),
                _candidate(
                    "alpha-lead-two",
                    symbol="AlphaSecondarySignal",
                    capability="tests",
                ),
            ),
            (second.context_need_ref, "discovery", 0): (
                _candidate(
                    "beta-lead",
                    symbol="BetaRepositorySignal",
                    capability="tests",
                ),
            ),
        }
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (first, second),
        provider,
        max_targeted_passes=1,
    )

    report = resolver.resolve_input(resolution_input)

    follow_up_budget = report.need_resolution["follow_up"]["budget"]
    assert follow_up_budget["observed_signals_used"] == 2
    assert follow_up_budget["round_observed_signals"] == {"1": 2}
    assert [
        item.evidence_requirements[0].id
        for item in provider.calls
        if item.mode == "targeted"
    ] == [first.context_need_ref, second.context_need_ref]
    assert (
        report.need_resolution["skipped_need_reasons"][first.context_need_ref]
        == "targeted_pass_budget_exhausted"
    )
    assert (
        report.need_resolution["skipped_need_reasons"][second.context_need_ref]
        == "targeted_pass_budget_exhausted"
    )


def test_follow_up_plan_persistence_failure_has_zero_targeted_provider_call(
    tmp_path: Path,
) -> None:
    planning_input = _planning_input("need-persistence-failure")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate("persistence-lead", symbol="PersistedOnlySignal", capability="tests"),
            )
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    failing = _FailingFollowUpStore(store)
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        coordinator=_coordinator(tmp_path, failing),
    )

    report = resolver.resolve_input(resolution_input)

    assert [item.mode for item in provider.calls] == ["discovery", "discovery"]
    assert report.need_resolution["skipped_need_reasons"] == {
        planning_input.context_need_ref: "plan_persistence_failed"
    }


@pytest.mark.parametrize(
    ("payload", "fallback", "expected_targeted", "expected_source"),
    [
        (
            json.dumps(
                {
                    "observed_terms": ["authorizeCheckoutCommand"],
                    "semantic_aliases": ["checkout authorization"],
                }
            ),
            False,
            True,
            "internal_inference",
        ),
        (
            json.dumps(
                {
                    "observed_terms": ["inventedRepositoryIdentifier"],
                    "semantic_aliases": [],
                }
            ),
            True,
            True,
            "deterministic_fallback",
        ),
        ("not-json", False, False, None),
    ],
)
def test_inference_acceptance_or_fallback_is_durable_before_targeted_retrieval(
    tmp_path: Path,
    payload: str,
    fallback: bool,
    expected_targeted: bool,
    expected_source: str | None,
) -> None:
    planning_input = _planning_input("need-inference-integration")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "inference-lead",
                    symbol="authorizeCheckoutCommand",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "inference-hit",
                    symbol="authorizeCheckoutCommand",
                    query_terms=("authorizeCheckoutCommand",),
                ),
            ),
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter("fake-inference-integration", payload)
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        strategy=_selection("internal_inference", fallback=fallback),
        coordinator=coordinator,
    )

    report = resolver.resolve_input(resolution_input)

    assert adapter.run_calls == 1
    assert any(item.mode == "targeted" for item in provider.calls) is expected_targeted
    passes = report.need_resolution["follow_up"]["passes"]
    assert len(passes) == 1
    plan_ref = passes[0].get("accepted_follow_up_plan_ref")
    if expected_source is None:
        assert plan_ref is None
        assert report.coverage.gaps
    else:
        assert isinstance(plan_ref, str)
        persisted = replay_context_query_plan(
            audit_store=store,
            run_id="run-p6",
            plan_ref=plan_ref,
        )
        assert persisted.plan.provenance.source == expected_source
        assert report.coverage.gaps == ()


@pytest.mark.parametrize(
    ("fallback_on", "expected_targeted"),
    [(("policy_invalid",), True), (("schema_invalid",), False)],
)
def test_aggregate_budget_rejection_reaches_provider_only_via_durable_fallback(
    tmp_path: Path,
    fallback_on: tuple[str, ...],
    expected_targeted: bool,
) -> None:
    planning_input = _planning_input("need-aggregate-budget-integration")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "aggregate-budget-lead",
                    symbol="authorizeCheckoutCommand",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "aggregate-budget-hit",
                    symbol="authorizeCheckoutCommand",
                    query_terms=("authorizeCheckoutCommand",),
                ),
            ),
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter(
        "fake-aggregate-budget",
        json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["checkout authorization", "payment guard"],
            }
        ),
    )
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        strategy=_selection(
            "internal_inference",
            fallback_on=fallback_on,
        ),
        max_planning_signals=2,
        coordinator=coordinator,
    )

    report = resolver.resolve_input(resolution_input)

    assert adapter.run_calls == 1
    targeted = [item for item in provider.calls if item.mode == "targeted"]
    assert bool(targeted) is expected_targeted
    plan_ref = report.need_resolution["follow_up"]["passes"][0].get(
        "accepted_follow_up_plan_ref"
    )
    if expected_targeted:
        assert isinstance(plan_ref, str)
        persisted = replay_context_query_plan(
            audit_store=store,
            run_id="run-p6",
            plan_ref=plan_ref,
        )
        assert persisted.plan.provenance.source == "deterministic_fallback"
        assert persisted.plan.strategy.fallback_cause == "policy_invalid"
    else:
        assert plan_ref is None


@pytest.mark.parametrize(
    ("fallback_on", "expected_targeted"),
    [(("timed_out",), True), (("schema_invalid",), False)],
)
def test_timeout_reaches_targeted_provider_only_when_reason_policy_allows_fallback(
    tmp_path: Path,
    fallback_on: tuple[str, ...],
    expected_targeted: bool,
) -> None:
    planning_input = _planning_input("need-timeout-integration")
    provider = _EvidenceProvider(
        {
            (planning_input.context_need_ref, "discovery", 0): (
                _candidate(
                    "timeout-lead",
                    symbol="authorizeCheckoutCommand",
                    capability="tests",
                ),
            ),
            (planning_input.context_need_ref, "targeted", 0): (
                _candidate(
                    "timeout-hit",
                    symbol="authorizeCheckoutCommand",
                    query_terms=("authorizeCheckoutCommand",),
                ),
            ),
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter(
        "fake-timeout-integration",
        "",
        status="failed",
        timed_out=True,
    )
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (planning_input,),
        provider,
        strategy=_selection(
            "internal_inference",
            fallback_on=fallback_on,
        ),
        coordinator=coordinator,
    )

    report = resolver.resolve_input(resolution_input)

    targeted = [item for item in provider.calls if item.mode == "targeted"]
    assert bool(targeted) is expected_targeted
    pass_facts = report.need_resolution["follow_up"]["passes"][0]
    assert pass_facts["stop_reason"] == (
        "satisfied" if expected_targeted else "timed_out"
    )
    if expected_targeted:
        persisted = replay_context_query_plan(
            audit_store=store,
            run_id="run-p6",
            plan_ref=pass_facts["accepted_follow_up_plan_ref"],
        )
        assert persisted.plan.strategy.fallback_cause == "timed_out"
    else:
        assert pass_facts["accepted_follow_up_plan_ref"] is None


def test_inference_attempt_budget_exhaustion_is_explicit_and_does_not_invoke_adapter(
    tmp_path: Path,
) -> None:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="evidence-candidate:fixture:lead",
        pass_index=0,
    )
    initial = _planning_input("need-inference-budget")
    follow_up = _planning_input(
        "need-inference-budget", observed=(observed,), pass_index=1
    )
    prior = DeterministicQueryPlanningStrategy().plan(initial)
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter(
        "fake-inference-budget",
        json.dumps({"observed_terms": [], "semantic_aliases": []}),
    )
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )

    outcome = coordinator.plan_follow_up(
        planning_input=follow_up,
        prior_plan=prior,
        selection=_selection("internal_inference", fallback=False),
        max_new_signals=2,
        inference_allowed=False,
    )

    assert outcome.persisted_plan is None
    assert outcome.reason == "inference_attempt_budget_exhausted"
    assert outcome.inference_attempted is False
    assert adapter.build_calls == adapter.run_calls == 0


@pytest.mark.parametrize(
    ("fallback_on", "expected_second_targeted"),
    [
        (("inference_attempt_budget_exhausted",), True),
        (("schema_invalid",), False),
    ],
)
def test_global_inference_attempt_budget_is_reason_specific_across_needs(
    tmp_path: Path,
    fallback_on: tuple[str, ...],
    expected_second_targeted: bool,
) -> None:
    first = _planning_input("need-inference-budget-alpha")
    second = _planning_input("need-inference-budget-beta")
    observed_symbol = "SharedRepositorySignal"
    provider = _EvidenceProvider(
        {
            (first.context_need_ref, "discovery", 0): (
                _candidate(
                    "inference-budget-alpha-lead",
                    symbol=observed_symbol,
                    capability="tests",
                ),
            ),
            (second.context_need_ref, "discovery", 0): (
                _candidate(
                    "inference-budget-beta-lead",
                    symbol=observed_symbol,
                    capability="tests",
                ),
            ),
            (first.context_need_ref, "targeted", 0): (
                _candidate(
                    "inference-budget-alpha-hit",
                    symbol=observed_symbol,
                    query_terms=(observed_symbol,),
                ),
            ),
            (second.context_need_ref, "targeted", 0): (
                _candidate(
                    "inference-budget-beta-hit",
                    symbol=observed_symbol,
                    query_terms=(observed_symbol,),
                ),
            ),
        }
    )
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter(
        "fake-inference-budget-global",
        json.dumps(
            {"observed_terms": [observed_symbol], "semantic_aliases": []}
        ),
    )
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )
    resolver, resolution_input, _ = _resolution_input(
        tmp_path,
        (first, second),
        provider,
        strategy=_selection("internal_inference", fallback_on=fallback_on),
        max_targeted_passes=2,
        max_inference_attempts=1,
        coordinator=coordinator,
    )

    report = resolver.resolve_input(resolution_input)

    assert adapter.build_calls == adapter.run_calls == 1
    budget = report.need_resolution["follow_up"]["budget"]
    assert budget["inference_attempt_limit"] == 1
    assert budget["inference_attempts_used"] == 1
    targeted_needs = [
        item.evidence_requirements[0].id
        for item in provider.calls
        if item.mode == "targeted"
    ]
    assert targeted_needs == (
        [first.context_need_ref, second.context_need_ref]
        if expected_second_targeted
        else [first.context_need_ref]
    )
    passes = {
        item["need"]: item
        for item in report.need_resolution["follow_up"]["passes"]
    }
    second_pass = passes[second.context_need_ref]
    if expected_second_targeted:
        assert second_pass["stop_reason"] == "satisfied"
        persisted = replay_context_query_plan(
            audit_store=store,
            run_id="run-p6",
            plan_ref=second_pass["accepted_follow_up_plan_ref"],
        )
        assert persisted.plan.strategy.fallback_cause == (
            "inference_attempt_budget_exhausted"
        )
        assert second_pass["fallback_status"] == "deterministic_pre_execution"
    else:
        assert second_pass["accepted_follow_up_plan_ref"] is None
        assert second_pass["stop_reason"] == (
            "inference_attempt_budget_exhausted"
        )
        assert report.need_resolution["skipped_need_reasons"][
            second.context_need_ref
        ] == "inference_attempt_budget_exhausted"


def test_pre_execution_inference_unavailability_uses_explicit_durable_fallback(
    tmp_path: Path,
) -> None:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="evidence-candidate:fixture:lead",
        pass_index=0,
    )
    initial = _planning_input("need-pre-execution-fallback")
    follow_up = _planning_input(
        "need-pre-execution-fallback", observed=(observed,), pass_index=1
    )
    coordinator = _coordinator(
        tmp_path,
        DemandRepository(tmp_path, "demand-p6"),
    )

    outcome = coordinator.plan_follow_up(
        planning_input=follow_up,
        prior_plan=DeterministicQueryPlanningStrategy().plan(initial),
        selection=_selection("internal_inference", fallback=True),
        max_new_signals=2,
        inference_allowed=True,
    )

    assert outcome.persisted_plan is not None
    assert outcome.fallback_status == "deterministic_pre_execution"
    assert outcome.reason == "inference_disabled"
    assert outcome.persisted_plan.plan.provenance.source == "deterministic"
    assert outcome.persisted_plan.plan.strategy.requested == "internal_inference"
    assert outcome.persisted_plan.plan.strategy.selected == "deterministic"


def test_incompatible_adapter_fails_before_model_and_can_use_explicit_fallback(
    tmp_path: Path,
) -> None:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="evidence-candidate:fixture:lead",
        pass_index=0,
    )
    initial = _planning_input("need-incompatible-adapter")
    follow_up = _planning_input(
        "need-incompatible-adapter", observed=(observed,), pass_index=1
    )
    adapter = _FakeInferenceAdapter(
        "fake-incompatible",
        json.dumps({"observed_terms": [], "semantic_aliases": []}),
    )
    configuration = replace(
        _inference_configuration(tmp_path, adapter),
        adapter=_IncompatibleInferenceAdapter(adapter.adapter_id),
    )
    coordinator = _coordinator(
        tmp_path,
        DemandRepository(tmp_path, "demand-p6"),
        inference=configuration,
    )

    outcome = coordinator.plan_follow_up(
        planning_input=follow_up,
        prior_plan=DeterministicQueryPlanningStrategy().plan(initial),
        selection=_selection("hybrid", fallback=True),
        max_new_signals=2,
        inference_allowed=True,
    )

    assert outcome.persisted_plan is not None
    assert outcome.reason == "incompatible_adapter"
    assert outcome.fallback_status == "deterministic_pre_execution"
    assert adapter.build_calls == adapter.run_calls == 0


def test_incompatible_adapter_denied_by_reason_policy_fails_closed_before_model(
    tmp_path: Path,
) -> None:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="repository-source:lead",
        pass_index=0,
    )
    initial = _planning_input("need-incompatible-adapter-denied")
    follow_up = _planning_input(
        "need-incompatible-adapter-denied", observed=(observed,), pass_index=1
    )
    adapter = _FakeInferenceAdapter(
        "fake-incompatible-denied",
        json.dumps({"observed_terms": [], "semantic_aliases": []}),
    )
    configuration = replace(
        _inference_configuration(tmp_path, adapter),
        adapter=_IncompatibleInferenceAdapter(adapter.adapter_id),
    )
    coordinator = _coordinator(
        tmp_path,
        DemandRepository(tmp_path, "demand-p6"),
        inference=configuration,
    )

    outcome = coordinator.plan_follow_up(
        planning_input=follow_up,
        prior_plan=DeterministicQueryPlanningStrategy().plan(initial),
        selection=_selection(
            "internal_inference",
            fallback_on=("inference_unavailable",),
        ),
        max_new_signals=2,
        inference_allowed=True,
    )

    assert outcome.persisted_plan is None
    assert outcome.reason == "incompatible_adapter"
    assert adapter.build_calls == adapter.run_calls == 0


def test_security_invariant_error_is_not_reclassified_as_inference_unavailable(
    tmp_path: Path,
) -> None:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="repository-source:lead",
        pass_index=0,
    )
    initial = _planning_input("need-security-fail-closed")
    follow_up = _planning_input(
        "need-security-fail-closed", observed=(observed,), pass_index=1
    )
    adapter = _FakeInferenceAdapter(
        "fake-security-fail-closed",
        json.dumps({"observed_terms": [], "semantic_aliases": []}),
    )
    configuration = _inference_configuration(tmp_path, adapter)
    configuration = replace(
        configuration,
        binding=replace(configuration.binding, id="binding-not-eligible"),
        binding_available=False,
    )
    coordinator = _coordinator(
        tmp_path,
        DemandRepository(tmp_path, "demand-p6"),
        inference=configuration,
    )

    with pytest.raises(ValueError, match="inference_binding_not_eligible"):
        coordinator.plan_follow_up(
            planning_input=follow_up,
            prior_plan=DeterministicQueryPlanningStrategy().plan(initial),
            selection=_selection(
                "internal_inference",
                fallback_on=("inference_unavailable", "incompatible_adapter"),
            ),
            max_new_signals=2,
            inference_allowed=True,
        )

    assert adapter.build_calls == adapter.run_calls == 0


def test_backend_specific_model_alias_is_policy_invalid_and_falls_back(
    tmp_path: Path,
) -> None:
    outcome, _, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["symbol:authorizeCheckoutCommand"],
            }
        ),
        strategy="hybrid",
        fallback=True,
    )

    assert outcome.persisted_plan is not None
    assert outcome.fallback_status == "deterministic"
    assert outcome.reason == "policy_invalid"


def test_follow_up_contract_guards_reject_identity_and_unbounded_configuration(
    tmp_path: Path,
) -> None:
    adapter = _FakeInferenceAdapter(
        "fake-contract-guards",
        json.dumps({"observed_terms": [], "semantic_aliases": []}),
    )
    configuration = _inference_configuration(tmp_path, adapter)
    with pytest.raises(ValueError, match="model must be explicit"):
        replace(configuration, model="")
    with pytest.raises(ValueError, match="must match execution policy"):
        replace(configuration, model="other-model")
    with pytest.raises(ValueError, match="output bound"):
        replace(configuration, max_output_bytes=0)
    with pytest.raises(ValueError, match="timeout"):
        replace(configuration, timeout_seconds=0)
    with pytest.raises(ValueError, match="demand/run refs"):
        GovernedQueryPlanningCoordinator(
            workspace=tmp_path,
            audit_store=DemandRepository(tmp_path, "demand-p6"),
            run_id="",
            demand_ref="demand-p6",
        )

    first = _planning_input("need-first")
    second = _planning_input("need-second")
    coordinator = _coordinator(
        tmp_path, DemandRepository(tmp_path, "demand-p6")
    )
    with pytest.raises(ValueError, match="same ContextNeed"):
        coordinator.plan_follow_up(
            planning_input=second,
            prior_plan=DeterministicQueryPlanningStrategy().plan(first),
            selection=_selection(),
            max_new_signals=1,
            inference_allowed=True,
        )
    with pytest.raises(ValueError, match="pass_index"):
        coordinator.plan_follow_up(
            planning_input=first,
            prior_plan=DeterministicQueryPlanningStrategy().plan(first),
            selection=_selection(),
            max_new_signals=1,
            inference_allowed=True,
        )
    no_budget = coordinator.plan_follow_up(
        planning_input=replace(first, pass_index=1),
        prior_plan=DeterministicQueryPlanningStrategy().plan(first),
        selection=_selection(),
        max_new_signals=0,
        inference_allowed=True,
    )
    assert no_budget.persisted_plan is None
    assert no_budget.reason == "planning_signal_budget_exhausted"


def _standalone_follow_up(
    tmp_path: Path,
    *,
    payload: str,
    strategy: str,
    fallback: bool,
    adapter_id: str = "fake-inference-p6",
    status: str = "succeeded",
    timed_out: bool = False,
    max_new_signals: int = 4,
    fallback_on: tuple[str, ...] = (),
) -> tuple[
    object,
    _FakeInferenceAdapter,
    GovernedQueryPlanningCoordinator,
    DemandRepository,
]:
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="evidence-candidate:fixture:lead",
        pass_index=0,
    )
    initial_input = _planning_input("need-inference")
    follow_up_input = _planning_input(
        "need-inference", observed=(observed,), pass_index=1
    )
    prior = DeterministicQueryPlanningStrategy().plan(initial_input)
    store = DemandRepository(tmp_path, "demand-p6")
    adapter = _FakeInferenceAdapter(
        adapter_id,
        payload,
        status=status,
        timed_out=timed_out,
    )
    coordinator = _coordinator(
        tmp_path,
        store,
        inference=_inference_configuration(tmp_path, adapter),
    )
    outcome = coordinator.plan_follow_up(
        planning_input=follow_up_input,
        prior_plan=prior,
        selection=_selection(
            strategy,
            fallback=fallback,
            fallback_on=fallback_on,
        ),
        max_new_signals=max_new_signals,
        inference_allowed=True,
    )
    return outcome, adapter, coordinator, store


@pytest.mark.parametrize("strategy", ["internal_inference", "hybrid"])
def test_inference_and_hybrid_use_existing_runtime_and_persist_plan(
    tmp_path: Path, strategy: str
) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["checkout command authorization"],
            }
        ),
        strategy=strategy,
        fallback=False,
    )

    assert adapter.build_calls == adapter.run_calls == 1
    assert outcome.persisted_plan is not None
    assert outcome.inference_attempted is True
    plan = outcome.persisted_plan.plan
    assert plan.provenance.source == "internal_inference"
    assert plan.schema_version == 3
    assert plan.strategy.selected == strategy
    facts = {
        signal.value: provenance
        for signal, provenance in zip(
            plan.query.signals, plan.signal_provenance, strict=True
        )
    }
    assert facts["authorizeCheckoutCommand"].knowledge_kind == (
        "observed_repository"
    )
    assert facts["checkout command authorization"].knowledge_kind == (
        "planner_inferred_alias"
    )
    assert facts["checkout command authorization"].grounding == "ungrounded"


def test_internal_inference_retains_need_semantic_provenance_and_replays_exactly(
    tmp_path: Path,
) -> None:
    outcome, adapter, _, store = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["checkout command authorization"],
            }
        ),
        strategy="internal_inference",
        fallback=False,
    )

    assert outcome.persisted_plan is not None
    prior_plan = DeterministicQueryPlanningStrategy().plan(
        _planning_input("need-inference")
    )
    plan = outcome.persisted_plan.plan
    prior_semantic = tuple(
        (signal, provenance)
        for signal, provenance in zip(
            prior_plan.query.signals, prior_plan.signal_provenance, strict=True
        )
        if provenance.knowledge_kind == "context_need_semantic"
    )
    retained_semantic = tuple(
        (signal, provenance)
        for signal, provenance in zip(
            plan.query.signals, plan.signal_provenance, strict=True
        )
        if provenance.knowledge_kind == "context_need_semantic"
    )

    assert prior_semantic
    assert tuple(signal for signal, _ in retained_semantic) == tuple(
        signal for signal, _ in prior_semantic
    )
    assert tuple(
        replace(provenance, signal_index=0)
        for _, provenance in retained_semantic
    ) == tuple(
        replace(provenance, signal_index=0)
        for _, provenance in prior_semantic
    )
    assert all(
        provenance.grounding == "ungrounded"
        and provenance.grounding_evidence_ref is None
        for _, provenance in retained_semantic
    )
    assert tuple(
        (group.operator, group.source_refs, group.pass_index, group.derived_from)
        for group in plan.signal_groups
        if all(
            plan.signal_provenance[index].knowledge_kind == "context_need_semantic"
            for index in group.signal_indexes
        )
    ) == tuple(
        (group.operator, group.source_refs, group.pass_index, group.derived_from)
        for group in prior_plan.signal_groups
        if all(
            prior_plan.signal_provenance[index].knowledge_kind
            == "context_need_semantic"
            for index in group.signal_indexes
        )
    )

    replayed = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=outcome.persisted_plan.plan_ref,
    )
    assert replayed == outcome.persisted_plan
    assert replayed.plan == plan
    assert adapter.run_calls == 1


def test_deterministic_follow_up_preserves_singleton_need_anchor_before_observed_refinement(
    tmp_path: Path,
) -> None:
    need_ref = "need-singleton-semantic-anchor"
    need_source = f"context-need:{need_ref}"
    subject = "checkout authorization"
    semantic_signal = QuerySignal(
        value=subject,
        type="semantic",
        classification="semantic_phrase",
        priority=80,
        weight=0.8,
        origin="context_need_subject",
        source=need_source,
        section="functional_objective",
        derived_from=subject,
    )
    optional_signal = QuerySignal(
        value="find existing implementation",
        type="semantic",
        classification="semantic_phrase",
        priority=70,
        weight=0.7,
        origin="context_need_question",
        source=need_source,
        section="functional_objective",
    )
    semantic_provenance = ContextQuerySignalProvenance(
        signal_index=0,
        knowledge_kind="context_need_semantic",
        grounding="ungrounded",
        source_ref=need_source,
        pass_index=0,
    )
    prior_plan = ContextQueryPlan(
        id="singleton-need-anchor-prior",
        context_need_ref=need_ref,
        strategy=_selection(),
        query=ContextQuery(
            semantic_terms=(semantic_signal.value, optional_signal.value),
            signals=(semantic_signal, optional_signal),
        ),
        signal_provenance=(
            semantic_provenance,
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="planner_inferred_alias",
                grounding="ungrounded",
                source_ref=need_source,
                pass_index=0,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic", input_refs=(need_source,)
        ),
        input_digest="sha256:singleton-need-anchor-prior",
        signal_groups=(
            QuerySignalGroup(
                id="need-semantic-singleton",
                operator="any",
                signal_indexes=(0,),
                source_refs=(need_source,),
                pass_index=0,
                derived_from=(subject,),
            ),
            QuerySignalGroup(
                id="optional-broad-support",
                operator="any",
                signal_indexes=(1,),
                source_refs=(need_source,),
                pass_index=0,
            ),
        ),
        schema_version=3,
    )
    observed = QueryPlanningObservedSignal(
        value="authorizeCheckoutCommand",
        kind="observed_repository",
        source_ref="repository-source:checkout-observer",
        pass_index=0,
    )
    planning_input = replace(
        _planning_input(need_ref),
        observed_signals=(observed,),
        prior_pass_evidence_refs=(observed.source_ref,),
        pass_index=1,
    )
    store = DemandRepository(tmp_path, "demand-p6")
    outcome = GovernedQueryPlanningCoordinator(
        workspace=tmp_path,
        audit_store=store,
        run_id="run-p6",
        demand_ref="demand-p6",
        max_query_signals=2,
    ).plan_follow_up(
        planning_input=planning_input,
        prior_plan=prior_plan,
        selection=_selection(),
        max_new_signals=1,
        inference_allowed=False,
    )

    assert outcome.persisted_plan is not None
    successor = outcome.persisted_plan.plan
    assert tuple(signal.value for signal in successor.query.signals) == (
        subject,
        observed.value,
    )
    assert successor.signal_provenance[0] == semantic_provenance
    assert successor.signal_provenance[0].grounding == "ungrounded"
    assert successor.signal_groups[0] == prior_plan.signal_groups[0]
    assert successor.signal_provenance[1].knowledge_kind == "observed_repository"
    assert successor.signal_provenance[1].source_ref == observed.source_ref


def test_invalid_inference_persists_linked_deterministic_fallback(
    tmp_path: Path,
) -> None:
    outcome, adapter, _, store = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["inventedRepositoryIdentifier"],
                "semantic_aliases": [],
            }
        ),
        strategy="internal_inference",
        fallback=True,
    )

    assert adapter.run_calls == 1
    assert outcome.persisted_plan is not None
    assert outcome.fallback_status == "deterministic"
    plan = outcome.persisted_plan.plan
    assert plan.provenance.source == "deterministic_fallback"
    assert plan.schema_version == 3
    replayed = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=outcome.persisted_plan.plan_ref,
    )
    assert replayed == outcome.persisted_plan
    assert adapter.run_calls == 1
    inference_record = store.read_inference_execution_audit(
        run_id="run-p6",
        execution_id=plan.provenance.inference_result_ref,
    )
    assert inference_record["inference_audit"]["fallback"] == "deterministic"
    assert inference_record["inference_audit"]["fallback_plan_ref"] == (
        outcome.persisted_plan.plan_ref
    )
    assert plan.strategy.fallback_cause == "policy_invalid"


@pytest.mark.parametrize(
    ("allowed", "expect_fallback"),
    [(True, True), (False, False)],
)
def test_timeout_fallback_is_reason_specific_and_preserves_terminal_status(
    tmp_path: Path,
    allowed: bool,
    expect_fallback: bool,
) -> None:
    outcome, adapter, _, store = _standalone_follow_up(
        tmp_path,
        payload="",
        strategy="internal_inference",
        fallback=False,
        fallback_on=(("timed_out",) if allowed else ("schema_invalid",)),
        status="failed",
        timed_out=True,
    )

    assert adapter.run_calls == 1
    assert (outcome.persisted_plan is not None) is expect_fallback
    assert outcome.reason == "timed_out"
    if expect_fallback:
        assert outcome.persisted_plan is not None
        assert outcome.persisted_plan.plan.strategy.fallback_cause == "timed_out"
        inference_record = store.read_inference_execution_audit(
            run_id="run-p6",
            execution_id=(
                outcome.persisted_plan.plan.provenance.inference_result_ref
            ),
        )
        assert inference_record["result"]["status"] == "timed_out"


def test_cancelled_result_is_not_misclassified_as_parse_invalid(tmp_path: Path) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload="",
        strategy="internal_inference",
        fallback=False,
        fallback_on=("cancelled",),
        status="cancelled",
    )

    assert adapter.run_calls == 1
    assert outcome.persisted_plan is not None
    assert outcome.reason == "cancelled"
    assert outcome.persisted_plan.plan.strategy.fallback_cause == "cancelled"


@pytest.mark.parametrize(
    ("allowed", "expect_fallback"),
    [(True, True), (False, False)],
)
def test_schema_invalid_fallback_is_reason_specific(
    tmp_path: Path,
    allowed: bool,
    expect_fallback: bool,
) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {"observed_terms": ["authorizeCheckoutCommand"]}
        ),
        strategy="internal_inference",
        fallback=False,
        fallback_on=(("schema_invalid",) if allowed else ("policy_invalid",)),
    )

    assert adapter.run_calls == 1
    assert (outcome.persisted_plan is not None) is expect_fallback
    assert outcome.reason == "schema_invalid"
    if expect_fallback:
        assert outcome.persisted_plan is not None
        assert outcome.persisted_plan.plan.strategy.fallback_cause == "schema_invalid"


def test_inference_proposal_within_aggregate_new_signal_budget_is_accepted(
    tmp_path: Path,
) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["checkout authorization"],
            }
        ),
        strategy="internal_inference",
        fallback=False,
        max_new_signals=2,
    )

    assert adapter.run_calls == 1
    assert outcome.persisted_plan is not None
    assert outcome.persisted_plan.plan.provenance.source == "internal_inference"


@pytest.mark.parametrize(
    ("fallback_on", "expect_fallback"),
    [(('policy_invalid',), True), (('schema_invalid',), False)],
)
def test_inference_proposal_over_aggregate_new_signal_budget_is_rejected(
    tmp_path: Path,
    fallback_on: tuple[str, ...],
    expect_fallback: bool,
) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["checkout authorization", "payment guard"],
            }
        ),
        strategy="internal_inference",
        fallback=False,
        fallback_on=fallback_on,
        max_new_signals=2,
    )

    assert adapter.run_calls == 1
    assert (outcome.persisted_plan is not None) is expect_fallback
    assert outcome.reason == "policy_invalid"
    if expect_fallback:
        assert outcome.persisted_plan is not None
        assert outcome.persisted_plan.plan.provenance.source == (
            "deterministic_fallback"
        )
        assert outcome.persisted_plan.plan.strategy.fallback_cause == (
            "policy_invalid"
        )


def test_invalid_inference_without_fallback_has_no_plan(tmp_path: Path) -> None:
    outcome, adapter, _, _ = _standalone_follow_up(
        tmp_path,
        payload="not-json",
        strategy="internal_inference",
        fallback=False,
    )

    assert adapter.run_calls == 1
    assert outcome.persisted_plan is None
    assert outcome.reason == "parse_invalid"


def test_invented_model_identifier_can_only_remain_semantic_ungrounded(
    tmp_path: Path,
) -> None:
    outcome, _, _, _ = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": ["InventedExactHandler"],
            }
        ),
        strategy="internal_inference",
        fallback=False,
    )

    assert outcome.persisted_plan is not None
    plan = outcome.persisted_plan.plan
    index = next(
        index
        for index, signal in enumerate(plan.query.signals)
        if signal.value == "InventedExactHandler"
    )
    assert plan.query.signals[index].type == "semantic"
    assert plan.signal_provenance[index].knowledge_kind == "planner_inferred_alias"
    assert plan.signal_provenance[index].grounding == "ungrounded"


def test_equivalent_fake_adapters_produce_same_plan_semantics(tmp_path: Path) -> None:
    payload = json.dumps(
        {
            "observed_terms": ["authorizeCheckoutCommand"],
            "semantic_aliases": ["checkout authorization"],
        }
    )
    first, _, _, _ = _standalone_follow_up(
        tmp_path / "first",
        payload=payload,
        strategy="hybrid",
        fallback=False,
        adapter_id="fake-inference-a",
    )
    second, _, _, _ = _standalone_follow_up(
        tmp_path / "second",
        payload=payload,
        strategy="hybrid",
        fallback=False,
        adapter_id="fake-inference-b",
    )

    assert first.persisted_plan is not None
    assert second.persisted_plan is not None
    assert first.persisted_plan.plan.query == second.persisted_plan.plan.query
    assert (
        first.persisted_plan.plan.signal_provenance
        == second.persisted_plan.plan.signal_provenance
    )


def test_replay_has_zero_strategy_inference_adapter_or_provider_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcome, adapter, coordinator, store = _standalone_follow_up(
        tmp_path,
        payload=json.dumps(
            {
                "observed_terms": ["authorizeCheckoutCommand"],
                "semantic_aliases": [],
            }
        ),
        strategy="internal_inference",
        fallback=False,
    )
    assert outcome.persisted_plan is not None
    before = (adapter.build_calls, adapter.run_calls)

    def forbidden(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("replay must have zero effects")

    monkeypatch.setattr(DeterministicQueryPlanningStrategy, "plan", forbidden)
    monkeypatch.setattr(adapter, "run", forbidden)
    replayed_inference = coordinator.inference.runtime.replay_inference(  # type: ignore[union-attr]
        audit_store=store,
        run_id="run-p6",
        execution_id=outcome.persisted_plan.plan.provenance.inference_result_ref,
    )
    replayed_plan = replay_context_query_plan(
        audit_store=store,
        run_id="run-p6",
        plan_ref=outcome.persisted_plan.plan_ref,
    )

    assert replayed_inference.accepted_proposal is not None
    assert replayed_plan == outcome.persisted_plan
    assert (adapter.build_calls, adapter.run_calls) == before
