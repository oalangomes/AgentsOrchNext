"""P7 lifecycle integration over typed Needs, durable resolution, and projection."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.context import ContextProjector
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSatisfactionRequirements,
    ContextNeedSemantics,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextRequirementDefaults,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    ReusableEvidenceNeedAssociation,
    register_context_provider_adapter,
)
from agentsorch.lifecycle import SourceArtifact, StageInstance
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    LifecycleConfigurationCatalog,
    LifecycleContextView,
)
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor
from agentsorch.lifecycle.state import DemandRepository


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"


def _catalog() -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(PACK)


def _demand() -> Demand:
    return Demand(id="demand-p7", goal="generic lifecycle context integration")


def _source() -> SourceArtifact:
    return _source_for("requirements", "requirements")


def _valid_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="configured proposals",
        outputs={
            "artifacts": [
                {
                    "contract_id": "product-breakdown",
                    "contract_version": 1,
                    "payload": {
                        "items": [
                            {
                                "id": "item-1",
                                "requirement_refs": ["req-1"],
                                "outcome": "project",
                            }
                        ]
                    },
                    "provenance": {"producer": "p7-harness"},
                },
                {
                    "contract_id": "high-level-solution",
                    "contract_version": 1,
                    "payload": {
                        "summary": "governed boundary",
                        "components": ["service"],
                        "constraints": [],
                    },
                    "provenance": {"producer": "p7-harness"},
                    "relations": [
                        {
                            "type": "addresses",
                            "target_ref": "product-breakdown@1",
                        }
                    ],
                },
            ]
        },
    )


class RecordingProvider:
    adapter_id = "issue03-p7-recording-provider"

    def __init__(
        self,
        answers: dict[str, EvidenceCandidate | tuple[EvidenceCandidate, ...]],
    ) -> None:
        self.answers = answers
        self.calls = 0
        self.requests: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls += 1
        self.requests.append(request)
        candidates = tuple(
            candidate
            for item in request.evidence_requirements
            if item.knowledge_type in self.answers
            for candidate in (
                self.answers[item.knowledge_type]
                if isinstance(self.answers[item.knowledge_type], tuple)
                else (self.answers[item.knowledge_type],)
            )
        )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=candidates,
            mode=request.mode,
        )


class RejectingProvider:
    adapter_id = "issue03-p7-rejecting-provider"

    def __init__(self) -> None:
        self.calls = 0

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls += 1
        raise AssertionError(
            f"provider definition {definition.id!r} was not authorized by policy"
        )


class CountingProjector(ContextProjector):
    def __init__(self) -> None:
        self.calls = 0

    def compose(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        return super().compose(**kwargs)


class CountingPlanningStrategy:
    name = "deterministic"

    def __init__(self) -> None:
        self.delegate = DeterministicQueryPlanningStrategy()
        self.batches: list[int] = []

    def plan(self, planning_input):  # type: ignore[no-untyped-def]
        self.batches.append(1)
        return self.delegate.plan(planning_input)

    def plan_many(self, planning_inputs):  # type: ignore[no-untyped-def]
        self.batches.append(len(planning_inputs))
        return self.delegate.plan_many(planning_inputs)


def _catalog_with_kinds(kinds: tuple[str, ...]) -> LifecycleConfigurationCatalog:
    catalog = _catalog()
    entry = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    lifecycle = replace(
        catalog.lifecycle,
        stages=(
            replace(entry, context_need_kinds=kinds),
            *(item for item in catalog.lifecycle.stages if item.id != entry.id),
        ),
    )
    role = catalog.role(entry.role_profile_ref)
    roles = tuple(
        replace(item, context_need_kinds=kinds) if item.ref == role.ref else item
        for item in catalog.roles
    )
    return replace(catalog, lifecycle=lifecycle, roles=roles)


def _source_for(
    identifier: str,
    *kinds: str,
    content: object | None = None,
    context_need_refs: tuple[str, ...] = (),
) -> SourceArtifact:
    return SourceArtifact(
        id=identifier,
        type="requirement-gathering",
        contract_version=1,
        content=content if content is not None else {"fact": identifier},
        source=f"fixture://{identifier}",
        revision="r1",
        provenance={
            "origin": "p7-harness",
            "knowledge_types": list(kinds),
            **(
                {"context_need_refs": list(context_need_refs)}
                if context_need_refs
                else {}
            ),
        },
        media_type="text/plain",
        content_ref=f"source-store://{identifier}",
    ).with_checksum()


def _resolver(
    tmp_path: Path,
    *,
    kinds: tuple[str, ...],
    answers: dict[str, EvidenceCandidate | tuple[EvidenceCandidate, ...]] | None = None,
    max_candidates: int = 100,
    requirement_defaults: ContextRequirementDefaults | None = None,
) -> tuple[ContextResolver, RecordingProvider]:
    provider = RecordingProvider(answers or {})
    register_context_provider_adapter(provider, replace=True)
    configured_policy = load_config(tmp_path, include_global=False).context_resolution
    policy = replace(
        configured_policy,
        providers=("p7",),
        max_candidates=max_candidates,
        max_evidence=max_candidates,
        requirement_defaults=(
            requirement_defaults or configured_policy.requirement_defaults
        ),
    )
    resolver = ContextResolver(
        providers={
            "p7": ContextProviderDefinition(
                id="p7",
                adapter=provider.adapter_id,
                capabilities=("reference", "discovery", "implementation", *kinds),
            )
        },
        policy=policy,
    )
    return resolver, provider


def _resolver_with_unapproved_builtin_definitions(
    tmp_path: Path,
    *,
    kind: str,
) -> tuple[ContextResolver, RecordingProvider, RejectingProvider]:
    authorized = RecordingProvider(
        {
            kind: EvidenceCandidate(
                id=f"authorized-{kind}",
                provider="p7",
                source=f"fixture://authorized-{kind}",
                source_ref=f"fixture://authorized-{kind}",
                knowledge_type=kind,
                content=f"governed {kind} evidence",
                score=1.0,
                query_alignment_score=1.0,
                trust_level="trusted",
            )
        }
    )
    rejecting = RejectingProvider()
    register_context_provider_adapter(authorized, replace=True)
    register_context_provider_adapter(rejecting, replace=True)
    configured_policy = load_config(tmp_path, include_global=False).context_resolution
    policy = replace(
        configured_policy,
        providers=("p7",),
        max_candidates=100,
        max_evidence=100,
    )
    definitions = {
        "local-semantic-code": ContextProviderDefinition(
            id="local-semantic-code",
            adapter=rejecting.adapter_id,
            capabilities=("reference", "discovery", kind),
        ),
        "local": ContextProviderDefinition(
            id="local",
            adapter=rejecting.adapter_id,
            capabilities=("reference", "discovery", kind),
        ),
        "p7": ContextProviderDefinition(
            id="p7",
            adapter=authorized.adapter_id,
            capabilities=("reference", "discovery", kind),
        ),
    }
    return ContextResolver(providers=definitions, policy=policy), authorized, rejecting


def _seed_needs(
    tmp_path: Path,
    catalog: LifecycleConfigurationCatalog,
    specifications: tuple[tuple[str, str, str | None], ...],
    *,
    subjects: tuple[str, ...] = (),
    required_capabilities: tuple[tuple[str, ...], ...] = (),
) -> tuple[ContextNeed, ...]:
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.ensure(
        demand=_demand(),
        lifecycle=catalog.lifecycle,
        run_id="p7-seed",
        state_schema_version=4,
    )
    if not state.stage_instances:
        stage = StageInstance.create(
            state.lifecycle_instance,
            catalog.lifecycle.entry_stage,
            visit=1,
            scope_ref="",
        )
        state = repository.append(
            event_type="stage.created",
            payload={"stage_instance": stage.to_mapping()},
            run_id="p7-seed",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
    stage = state.stage_instances[0]
    needs: list[ContextNeed] = []
    for index, (kind, requirement, direct_ref) in enumerate(specifications):
        need = ContextNeed(
            id=f"p7-need-{kind}-{index}",
            demand_id=state.demand_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            kind=kind,
            requirement=requirement,
            derivation={
                "stage_definition": stage.stage_id,
                "configured_context_requirement": kind,
            },
            provenance={"derived_from": "p7-lifecycle-harness"},
            schema_version=3,
            semantics=ContextNeedSemantics(
                subject=subjects[index] if subjects else f"governed-{kind}",
                objective=(
                    f"Resolve {subjects[index]}"
                    if subjects
                    else f"Resolve governed {kind} context"
                ),
                scope=ContextNeedScope(
                    scope_ref=stage.id,
                    path_refs=(direct_ref,) if direct_ref else (),
                ),
                satisfaction=ContextNeedSatisfactionRequirements(
                    minimum_relevant=1,
                    target=1,
                    priority=100 if requirement == "required" else 0,
                    min_alignment_score=0.45,
                    required_capabilities=(
                        required_capabilities[index] if required_capabilities else ()
                    ),
                ),
            ),
        )
        state = repository.append(
            event_type="context.need.recorded",
            payload={"context_need": need.to_mapping()},
            run_id="p7-seed",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=stage.id,
        )
        needs.append(need)
    return tuple(needs)


def _seed_legacy_need(
    tmp_path: Path,
    catalog: LifecycleConfigurationCatalog,
    *,
    kind: str,
) -> ContextNeed:
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.ensure(
        demand=_demand(),
        lifecycle=catalog.lifecycle,
        run_id="p7-legacy-seed",
        state_schema_version=4,
    )
    if state.stage_instances:
        stage = state.stage_instances[0]
    else:
        stage = StageInstance.create(
            state.lifecycle_instance,
            catalog.lifecycle.entry_stage,
            visit=1,
            scope_ref="",
        )
        state = repository.append(
            event_type="stage.created",
            payload={"stage_instance": stage.to_mapping()},
            run_id="p7-legacy-seed",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
    need = ContextNeed(
        id=f"p7-legacy-{kind}",
        demand_id=state.demand_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        kind=kind,
        requirement="required",
        derivation={"configured_context_requirement": kind},
        provenance={"derived_from": "legacy-p7-harness"},
        schema_version=2,
    )
    repository.append(
        event_type="context.need.recorded",
        payload={"context_need": need.to_mapping()},
        run_id="p7-legacy-seed",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        causation_id=stage.id,
    )
    return need


def _runtime(
    tmp_path: Path,
    catalog: LifecycleConfigurationCatalog,
    *,
    projector: ContextProjector | None = None,
    planning: CountingPlanningStrategy | None = None,
) -> ConfiguredLifecycleRuntime:
    return ConfiguredLifecycleRuntime(
        tmp_path,
        catalog,
        projector=projector,
        query_planning_strategy=planning,
    )


def _advance(
    runtime: ConfiguredLifecycleRuntime,
    resolver: ContextResolver,
    executor: DeterministicFakeExecutor,
    sources: tuple[SourceArtifact, ...],
    *,
    run_id: str,
):  # type: ignore[no-untyped-def]
    return runtime.advance(
        demand=_demand(),
        sources=sources,
        run_id=run_id,
        executor=executor,
        binding_availability={"fake-design": True, "governed-agent": False},
        context_resolver=resolver,
    )


def _resolution_audit(
    tmp_path: Path, run_id: str
) -> tuple[str, dict[str, object]]:
    repository = DemandRepository(tmp_path, _demand().id)
    receipt_directory = repository.directory / "runs" / run_id / "receipts"
    receipt_path = next(
        path
        for path in receipt_directory.glob("context-resolution-audit_*.json")
    )
    resolution_ref = receipt_path.stem
    return resolution_ref, repository.read_context_resolution_audit(
        run_id=run_id,
        resolution_ref=resolution_ref,
    )


def _recorded_view(tmp_path: Path) -> LifecycleContextView:
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    recorded = next(item for item in events if item.type == "context.view.recorded")
    return LifecycleContextView.from_mapping(recorded.payload["context_view"])


def _execution_audits(tmp_path: Path, run_id: str) -> tuple[Path, ...]:
    directory = (
        DemandRepository(tmp_path, _demand().id).directory
        / "runs"
        / run_id
        / "executions"
    )
    return tuple(directory.glob("*.json")) if directory.is_dir() else ()


def test_all_required_needs_use_one_native_reuse_first_resolution(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://requirements"),
            ("tests", "required", None),
        ),
    )
    planning = CountingPlanningStrategy()
    runtime = _runtime(tmp_path, catalog, planning=planning)
    runtime.record_human_input(
        demand_id=_demand().id,
        run_id="p7-human-before-resolution",
        context_need_id=needs[1].id,
        content="governed test evidence",
        source_ref="human://reviewer/test-evidence",
        provenance={
            "knowledge_type": "tests",
            "relevance_score": 1.0,
            "alignment_score": 1.0,
            "trust_level": "reviewed",
        },
    )
    resolver, provider = _resolver(
        tmp_path, kinds=("architecture", "tests")
    )
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("requirements", "requirements", "architecture"),),
        run_id="p7-reuse",
    )

    assert advanced.state is not None
    assert provider.calls == 0
    assert executor.calls == 1
    assert len(_execution_audits(tmp_path, "p7-reuse")) == 1
    assert planning.batches == [2]
    plan_directory = (
        DemandRepository(tmp_path, _demand().id).directory
        / "runs"
        / "p7-reuse"
        / "context-query-plans"
    )
    assert len(tuple(plan_directory.glob("*.json"))) == 2
    assert all(item["schema_version"] == 3 for item in advanced.state.context_need_refs)
    assert all(item["status"] == "satisfied" for item in advanced.state.context_need_refs)
    resolution_ref, audit = _resolution_audit(tmp_path, "p7-reuse")
    receipt = audit["receipt"]
    assert isinstance(receipt, dict)
    assert receipt["context_need_refs"] == [needs[0].id, needs[1].id]
    report = audit["report"]
    assert isinstance(report, dict)
    assert report["need_resolution"]["lifecycle_refs"] == {
        key: receipt["correlation"][key]
        for key in (
            "lifecycle_instance_ref",
            "stage_instance_ref",
            "stage_ref",
            "scope_ref",
        )
    }
    assert report["need_resolution"]["satisfied_before_retrieval"] == [
        needs[0].id,
        needs[1].id,
    ]
    rendered_state = json.dumps(advanced.state.to_mapping(), sort_keys=True)
    assert "governed test evidence" not in rendered_state
    assert '"fact": "requirements"' not in rendered_state
    assert any(
        item["content"] == "governed test evidence"
        for item in audit["selected_evidence"]
    )
    view = _recorded_view(tmp_path)
    assert view.provenance["context_resolution_ref"] == resolution_ref
    assert view.provenance["context_resolution_checksum"]


def test_partial_reuse_retrieves_only_the_remaining_need_with_global_budget(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://architecture"),
            ("tests", "required", "fixture://test-contract"),
        ),
    )
    provider_candidate = EvidenceCandidate(
        id="provider-tests",
        provider="p7",
        source="fixture://test-contract",
        source_ref="fixture://test-contract",
        knowledge_type="tests",
        content="governed tests for the contract",
        score=1.0,
        query_alignment_score=1.0,
        trust_level="trusted",
        exact_reference=True,
    )
    resolver, provider = _resolver(
        tmp_path,
        kinds=("architecture", "tests"),
        answers={"tests": provider_candidate},
    )
    planning = CountingPlanningStrategy()
    runtime = _runtime(tmp_path, catalog, planning=planning)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-partial",
    )

    assert advanced.state is not None
    assert executor.calls == 1
    assert len(_execution_audits(tmp_path, "p7-partial")) == 1
    assert planning.batches == [2]
    assert provider.calls == 1
    assert all(
        request.evidence_requirements[0].knowledge_type == "tests"
        for request in provider.requests
    )
    _, audit = _resolution_audit(tmp_path, "p7-partial")
    report = audit["report"]
    assert isinstance(report, dict)
    need_resolution = report["need_resolution"]
    assert need_resolution["sent_to_retrieval"] == ["p7-need-tests-1"]
    assert need_resolution["budget"]["candidate_limit"] == resolver.policy.max_candidates


def test_native_lifecycle_uses_policy_not_available_provider_definitions(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code",))
    _seed_needs(tmp_path, catalog, (("code", "required", None),))
    resolver, authorized, rejecting = _resolver_with_unapproved_builtin_definitions(
        tmp_path,
        kind="code",
    )

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        DeterministicFakeExecutor(_valid_result()),
        (_source(),),
        run_id="p7-provider-policy-native",
    )

    assert advanced.state is not None
    assert authorized.calls >= 1
    assert rejecting.calls == 0
    _, audit = _resolution_audit(tmp_path, "p7-provider-policy-native")
    report = audit["report"]
    assert isinstance(report, dict)
    assert {item["provider"] for item in report["providers"]} == {"p7"}
    budget = report["need_resolution"]["budget"]
    assert set(budget["candidates_by_provider"]) == {"p7"}
    assert budget["candidates_admitted"] == budget["candidates_by_provider"]["p7"]
    assert budget["candidates_admitted"] > 0


def test_same_kind_reuse_does_not_manufacture_causal_association_or_coverage(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code",))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (
            ("code", "required", "source-store://checkout-code"),
            ("code", "required", None),
        ),
        subjects=("checkout authorization", "invoice calculation"),
    )
    resolver, _ = _resolver(tmp_path, kinds=("code",))
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        executor,
        (
            _source_for(
                "checkout-code",
                "requirements",
                "code",
                content={"code": "checkout authorization policy"},
            ),
        ),
        run_id="p7-same-kind-no-false-coverage",
    )

    assert advanced.state is not None
    by_id = {item["id"]: item for item in advanced.state.context_need_refs}
    assert by_id[needs[0].id]["status"] == "satisfied"
    assert by_id[needs[1].id]["status"] == "unresolved"
    assert executor.calls == 0
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    _, audit = _resolution_audit(tmp_path, "p7-same-kind-no-false-coverage")
    report = audit["report"]
    assert isinstance(report, dict)
    need_resolution = report["need_resolution"]
    assert need_resolution["candidate_need_associations"] == []
    assert len(need_resolution["reused_evidence"]) == 1
    candidate_id = need_resolution["reused_evidence"][0]
    assert any(item["id"] == candidate_id for item in audit["selected_evidence"])
    matrix = {
        (item["candidate_id"], item["requirement_id"]): item
        for item in need_resolution["candidate_need_evaluations"]
    }
    assert matrix[(candidate_id, needs[0].id)]["satisfied"] is True
    assert (
        matrix[(candidate_id, needs[0].id)]["grounding_reason"]
        == "explicit_reference_resolution"
    )
    assert matrix[(candidate_id, needs[1].id)]["satisfied"] is False
    assert matrix[(candidate_id, needs[1].id)]["grounded"] is False


def test_explicit_source_need_association_is_scoped_to_the_referenced_need(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code",))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", None), ("code", "optional", None)),
        subjects=("checkout authorization", "invoice calculation"),
    )
    resolver, _ = _resolver(tmp_path, kinds=("code",))

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        DeterministicFakeExecutor(_valid_result()),
        (
            _source_for(
                "checkout-code",
                "requirements",
                "code",
                content={"code": "checkout authorization policy"},
                context_need_refs=(needs[0].id,),
            ),
        ),
        run_id="p7-explicit-need-association",
    )

    assert advanced.state is not None
    by_id = {item["id"]: item for item in advanced.state.context_need_refs}
    assert by_id[needs[0].id]["status"] == "satisfied"
    assert by_id[needs[1].id]["status"] == "unresolved"
    _, audit = _resolution_audit(tmp_path, "p7-explicit-need-association")
    report = audit["report"]
    assert isinstance(report, dict)
    associations = report["need_resolution"]["candidate_need_associations"]
    assert len(associations) == 1
    assert associations[0]["context_need_ref"] == needs[0].id
    assert associations[0]["grounding_evidence_refs"] == [
        "source-store://checkout-code"
    ]


def test_multi_kind_source_preserves_typed_candidates_through_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog_with_kinds(("code", "tests"))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", None), ("tests", "required", None)),
        subjects=("checkout authorization", "checkout authorization tests"),
    )
    resolver, provider = _resolver(tmp_path, kinds=("code", "tests"))
    original_evaluate = resolver.evaluate_need_evidence
    reevaluated: list[
        tuple[
            tuple[EvidenceCandidate, ...],
            tuple[ReusableEvidenceNeedAssociation, ...],
        ]
    ] = []

    def record_evaluation(**kwargs):  # type: ignore[no-untyped-def]
        reevaluated.append((kwargs["candidates"], kwargs["associations"]))
        return original_evaluate(**kwargs)

    monkeypatch.setattr(resolver, "evaluate_need_evidence", record_evaluation)
    executor = DeterministicFakeExecutor(_valid_result())
    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        executor,
        (
            _source_for(
                "checkout-implementation",
                "requirements",
                "code",
                "tests",
                content={"implementation": "checkout authorization and tests"},
                context_need_refs=(needs[0].id, needs[1].id),
            ),
        ),
        run_id="p7-multi-kind-composition",
    )

    assert advanced.state is not None
    assert provider.calls == 0
    assert executor.calls == 1
    assert all(
        item["status"] == "satisfied" for item in advanced.state.context_need_refs
    )
    _, audit = _resolution_audit(tmp_path, "p7-multi-kind-composition")
    selected = audit["selected_evidence"]
    candidate_ids = {
        str(item["knowledge_type"]): str(item["id"])
        for item in selected
        if item["knowledge_type"] in {"code", "tests"}
    }
    assert set(candidate_ids) == {"code", "tests"}
    report = audit["report"]
    assert isinstance(report, dict)
    need_resolution = report["need_resolution"]
    associations = {
        (item["candidate_id"], item["context_need_ref"])
        for item in need_resolution["candidate_need_associations"]
    }
    assert associations == {
        (candidate_ids["code"], needs[0].id),
        (candidate_ids["tests"], needs[1].id),
    }
    matrix = {
        (item["candidate_id"], item["requirement_id"]): item
        for item in need_resolution["candidate_need_evaluations"]
    }
    assert matrix[(candidate_ids["code"], needs[0].id)]["satisfied"] is True
    assert matrix[(candidate_ids["code"], needs[1].id)]["satisfied"] is False
    assert matrix[(candidate_ids["tests"], needs[0].id)]["satisfied"] is False
    assert matrix[(candidate_ids["tests"], needs[1].id)]["satisfied"] is True
    assert len(reevaluated) == 1
    assert {item.knowledge_type for item in reevaluated[0][0]} == {"code", "tests"}
    assert {
        (item.candidate_id, item.context_need_ref) for item in reevaluated[0][1]
    } == associations
    view = _recorded_view(tmp_path)
    assert set(view.evidence_refs) == set(candidate_ids.values())


def test_multi_kind_projection_does_not_broaden_one_typed_association(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code", "tests"))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", None), ("tests", "required", None)),
        subjects=("checkout authorization", "invoice calculation tests"),
    )
    resolver, provider = _resolver(tmp_path, kinds=("code", "tests"))
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        executor,
        (
            _source_for(
                "checkout-implementation",
                "requirements",
                "code",
                "tests",
                content={"implementation": "checkout authorization only"},
                context_need_refs=(needs[0].id,),
            ),
        ),
        run_id="p7-multi-kind-no-broadening",
    )

    assert advanced.state is not None
    by_id = {item["id"]: item for item in advanced.state.context_need_refs}
    assert by_id[needs[0].id]["status"] == "satisfied"
    assert by_id[needs[1].id]["status"] == "unresolved"
    assert provider.calls > 0
    assert executor.calls == 0
    assert advanced.state.context_view_refs == ()
    _, audit = _resolution_audit(tmp_path, "p7-multi-kind-no-broadening")
    report = audit["report"]
    assert isinstance(report, dict)
    assert {
        item["knowledge_type"] for item in report["candidates"]
    } == {"code", "tests"}
    associations = report["need_resolution"]["candidate_need_associations"]
    assert len(associations) == 1
    assert associations[0]["context_need_ref"] == needs[0].id


def test_resolver_defaults_do_not_change_explicit_lifecycle_associations(
    tmp_path: Path,
) -> None:
    recorded_associations: list[list[dict[str, object]]] = []
    defaults = (
        ContextRequirementDefaults(),
        ContextRequirementDefaults(
            minimum_relevant=9,
            target=11,
            required_priority=1,
            optional_priority=999,
            min_alignment_score=1.0,
        ),
    )

    for index, requirement_defaults in enumerate(defaults):
        workspace = tmp_path / f"association-defaults-{index}"
        catalog = _catalog_with_kinds(("code",))
        needs = _seed_needs(
            workspace,
            catalog,
            (("code", "required", None), ("code", "optional", None)),
            subjects=("checkout authorization", "invoice calculation"),
        )
        resolver, _ = _resolver(
            workspace,
            kinds=("code",),
            requirement_defaults=requirement_defaults,
        )
        advanced = _advance(
            _runtime(workspace, catalog),
            resolver,
            DeterministicFakeExecutor(_valid_result()),
            (
                _source_for(
                    "checkout-code",
                    "requirements",
                    "code",
                    context_need_refs=(needs[0].id,),
                ),
            ),
            run_id=f"p7-association-defaults-{index}",
        )

        assert advanced.state is not None
        _, audit = _resolution_audit(
            workspace, f"p7-association-defaults-{index}"
        )
        report = audit["report"]
        assert isinstance(report, dict)
        recorded_associations.append(
            report["need_resolution"]["candidate_need_associations"]
        )

    assert recorded_associations[0] == recorded_associations[1]


def test_post_projection_preserves_exact_need_specific_associations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog_with_kinds(("code",))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", None), ("code", "optional", None)),
        subjects=("checkout authorization", "invoice calculation"),
    )
    resolver, _ = _resolver(tmp_path, kinds=("code",))
    original_evaluate = resolver.evaluate_need_evidence
    reevaluated_associations: list[tuple[ReusableEvidenceNeedAssociation, ...]] = []

    def record_evaluation(**kwargs):  # type: ignore[no-untyped-def]
        reevaluated_associations.append(kwargs["associations"])
        return original_evaluate(**kwargs)

    monkeypatch.setattr(resolver, "evaluate_need_evidence", record_evaluation)
    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        DeterministicFakeExecutor(_valid_result()),
        (
            _source_for(
                "checkout-code",
                "requirements",
                "code",
                context_need_refs=(needs[0].id,),
            ),
        ),
        run_id="p7-post-projection-associations",
    )

    assert advanced.state is not None
    assert len(reevaluated_associations) == 1
    assert len(reevaluated_associations[0]) == 1
    association = reevaluated_associations[0][0]
    assert association.context_need_ref == needs[0].id
    assert association.grounding_evidence_refs == (
        "source-store://checkout-code",
    )
    _, audit = _resolution_audit(tmp_path, "p7-post-projection-associations")
    report = audit["report"]
    assert isinstance(report, dict)
    persisted_associations = report["need_resolution"][
        "candidate_need_associations"
    ]
    assert persisted_associations == [
        {
            "candidate_id": association.candidate_id,
            "context_need_ref": association.context_need_ref,
            "grounding_evidence_refs": list(
                association.grounding_evidence_refs
            ),
        }
    ]
    by_id = {item["id"]: item for item in advanced.state.context_need_refs}
    assert by_id[needs[0].id]["status"] == "satisfied"
    assert by_id[needs[1].id]["status"] == "unresolved"


def test_required_unresolved_is_durable_and_never_reaches_envelope(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "fixture://missing-architecture"),),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("requirements", "requirements"),),
        run_id="p7-required-unresolved",
    )

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    assert executor.calls == 0
    assert _execution_audits(tmp_path, "p7-required-unresolved") == ()
    _, audit = _resolution_audit(tmp_path, "p7-required-unresolved")
    report = audit["report"]
    assert isinstance(report, dict)
    assert report["need_resolution"]["unresolved_required"] == [
        "p7-need-architecture-0"
    ]


def test_retrieved_and_selected_evidence_without_need_grounding_blocks_before_projection(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code",))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", None),),
        subjects=("export_shipment_status",),
    )
    candidate = EvidenceCandidate(
        id="shipment-status-adapter",
        provider="p7",
        source="src/shipping/shipment_status_adapter.py",
        source_ref="repository://warehouse/src/shipping/shipment_status_adapter.py",
        knowledge_type="code",
        content="def export_status(record): return record.status",
        score=1.0,
        query_alignment_score=1.0,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        trust_level="trusted",
    )
    resolver, provider = _resolver(
        tmp_path,
        kinds=("code",),
        answers={"code": candidate},
    )
    projector = CountingProjector()
    executor = DeterministicFakeExecutor(_valid_result())
    run_id = "retrieval-does-not-imply-need-satisfaction"

    advanced = _advance(
        _runtime(tmp_path, catalog, projector=projector),
        resolver,
        executor,
        (_source(),),
        run_id=run_id,
    )

    assert advanced.state is not None
    assert provider.calls > 0
    assert advanced.state.context_need_refs[0]["status"] == "unresolved"
    assert advanced.state.context_need_refs[0]["evidence_refs"] == []
    assert advanced.state.stage_instances[0].status == "blocked"
    assert projector.calls == 0
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    assert executor.calls == 0
    assert _execution_audits(tmp_path, run_id) == ()

    _, audit = _resolution_audit(tmp_path, run_id)
    assert any(
        item["id"] == candidate.id for item in audit["selected_evidence"]
    )
    report = audit["report"]
    assert isinstance(report, dict)
    coverage = report["coverage"]
    assert coverage["satisfied"] is False
    assert coverage["gaps"] == [needs[0].id]
    coverage_fact = coverage["requirements"][0]
    assert coverage_fact["selected"] == 0
    assert coverage_fact["found"] == 0
    assert coverage_fact["missing"] == 1
    matrix_row = next(
        item
        for item in report["need_resolution"]["candidate_need_evaluations"]
        if item["candidate_id"] == candidate.id
        and item["requirement_id"] == needs[0].id
    )
    assert matrix_row["satisfied"] is False
    assert matrix_row["grounded"] is False
    assert matrix_row["rejection_reason"] == "insufficient_grounding"
    assert report["need_resolution"]["unresolved_required"] == [needs[0].id]

    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert any(
        item.type == "stage.blocked"
        and item.payload.get("reason") == "unresolved_context"
        for item in events
    )
    forbidden = {
        "context.view.recorded",
        "execution.recorded",
        "stage.outcome.recorded",
        "transition.applied",
    }
    assert forbidden.isdisjoint(item.type for item in events)


def test_optional_unresolved_remains_an_explicit_view_limitation(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://architecture"),
            ("tests", "optional", None),
        ),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture", "tests"))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-optional-unresolved",
    )

    assert advanced.state is not None
    assert executor.calls == 1
    optional = next(
        item for item in advanced.state.context_need_refs if item["kind"] == "tests"
    )
    assert optional["status"] == "unresolved"
    assert optional["evidence_refs"] == []
    view = _recorded_view(tmp_path)
    assert view.provenance["optional_context_limitations"] == [
        "p7-need-tests-1"
    ]


def test_governed_required_waiver_is_preserved_without_claiming_satisfaction(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    needs = _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://architecture"),
            ("tests", "required", None),
        ),
    )
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    stage = state.stage_instances[0]
    repository.append(
        event_type="context.need.status.updated",
        payload={
            "context_need_id": needs[1].id,
            "status": "waived",
            "evidence_refs": [],
        },
        run_id="p7-governed-waiver",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        causation_id="governed-waiver-ref",
    )
    resolver, provider = _resolver(tmp_path, kinds=("architecture", "tests"))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-waiver-execution",
    )

    assert advanced.state is not None
    assert provider.calls == 0
    assert executor.calls == 1
    waived = next(
        item for item in advanced.state.context_need_refs if item["id"] == needs[1].id
    )
    assert waived["status"] == "waived"
    assert waived["evidence_refs"] == []
    _, audit = _resolution_audit(tmp_path, "p7-waiver-execution")
    receipt = audit["receipt"]
    assert isinstance(receipt, dict)
    assert receipt["context_need_refs"] == [needs[0].id]
    view = _recorded_view(tmp_path)
    view_need = next(
        item
        for item in view.provenance["context_needs"]
        if item["id"] == needs[1].id
    )
    assert view_need["status"] == "waived"
    assert view_need["evidence_refs"] == []
    assert needs[1].id not in view.requirement_refs


def test_projection_loss_of_required_evidence_blocks_before_view_and_executor(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://large-architecture"),),
    )
    role = catalog.role(catalog.lifecycle.stage(catalog.lifecycle.entry_stage).role_profile_ref)
    catalog = replace(
        catalog,
        roles=tuple(
            replace(item, default_budget=1) if item.ref == role.ref else item
            for item in catalog.roles
        ),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (
            _source_for(
                "large-architecture",
                "requirements",
                "architecture",
                content={"architecture": "A" * 400},
            ),
        ),
        run_id="p7-required-projection-loss",
    )

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert advanced.state.context_need_refs[0]["status"] == "unresolved"
    assert advanced.state.context_need_refs[0]["evidence_refs"] == []
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    assert executor.calls == 0
    assert _execution_audits(tmp_path, "p7-required-projection-loss") == ()
    blocked = next(
        item
        for item in reversed(
            DemandRepository(tmp_path, _demand().id).events.read_all()
        )
        if item.type == "stage.blocked"
    )
    assert blocked.payload["reason"] == "projection_coverage_lost"
    assert blocked.payload["context_need_refs"] == [
        advanced.state.context_need_refs[0]["id"]
    ]
    assert blocked.payload["context_resolution_ref"]


def test_projection_preserves_same_snapshot_capability_support_for_revalidation(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("code",))
    source_ref = "repository://acme/repo/src/controller.py"
    _seed_needs(
        tmp_path,
        catalog,
        (("code", "required", source_ref),),
        required_capabilities=(("implementation",),),
    )
    shared = {
        "provider": "p7",
        "source": "src/controller.py",
        "source_ref": source_ref,
        "knowledge_type": "code",
        "revision": "rev-1",
        "trust_level": "trusted",
        "metadata": {"source_checksum": "sha256:controller"},
    }
    aligned = EvidenceCandidate(
        id="aligned-controller-chunk",
        content="aligned controller behavior",
        score=1.0,
        query_alignment_score=1.0,
        exact_reference=True,
        **shared,
    )
    capability = EvidenceCandidate(
        id="capability-controller-chunk",
        content="implementation capability classification",
        score=0.1,
        query_alignment_score=0.0,
        capabilities=("implementation",),
        capability_sources={"implementation": "provider_classification"},
        **shared,
    )
    resolver, _ = _resolver(
        tmp_path,
        kinds=("code",),
        answers={"code": (aligned, capability)},
    )
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        executor,
        (_source(),),
        run_id="projection-capability-support",
    )

    assert advanced.state is not None
    _, audit = _resolution_audit(tmp_path, "projection-capability-support")
    coverage = audit["report"]["coverage"]["requirements"][0]
    assert coverage["status"] == "satisfied"
    assert [item["candidate_id"] for item in coverage["satisfied_by"]] == [
        "aligned-controller-chunk"
    ]
    assert coverage["satisfied_by"][0]["supporting_evidence_refs"] == [
        "capability-controller-chunk"
    ]
    assert advanced.state.context_need_refs[0]["status"] == "satisfied"
    assert executor.calls == 1
    view = _recorded_view(tmp_path)
    assert set(view.evidence_refs) >= {
        "aligned-controller-chunk",
        "capability-controller-chunk",
    }


def test_projection_loss_of_only_optional_evidence_can_execute(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://small-architecture"),
            ("tests", "optional", "source-store://large-tests"),
        ),
    )
    role = catalog.role(catalog.lifecycle.stage(catalog.lifecycle.entry_stage).role_profile_ref)
    catalog = replace(
        catalog,
        roles=tuple(
            replace(item, default_budget=25) if item.ref == role.ref else item
            for item in catalog.roles
        ),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture", "tests"))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (
            _source_for(
                "small-architecture",
                "requirements",
                "architecture",
                content={"fact": "bounded architecture"},
            ),
            _source_for(
                "large-tests",
                "tests",
                content={"tests": "T" * 600},
            ),
        ),
        run_id="p7-optional-projection-loss",
    )

    assert advanced.state is not None
    assert executor.calls == 1
    required = next(
        item
        for item in advanced.state.context_need_refs
        if item["kind"] == "architecture"
    )
    optional = next(
        item for item in advanced.state.context_need_refs if item["kind"] == "tests"
    )
    assert required["status"] == "satisfied"
    assert optional["status"] == "unresolved"
    view = _recorded_view(tmp_path)
    assert view.coverage_lost == ()
    assert view.provenance["optional_context_limitations"] == [optional["id"]]


def test_resolution_write_failure_prevents_projection_view_and_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    projector = CountingProjector()
    runtime = _runtime(tmp_path, catalog, projector=projector)
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    executor = DeterministicFakeExecutor(_valid_result())

    def fail_write(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise OSError("simulated resolution audit failure")

    monkeypatch.setattr(DemandRepository, "write_context_resolution_audit", fail_write)
    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-write-failure",
    )

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert projector.calls == 0
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    assert executor.calls == 0
    assert _execution_audits(tmp_path, "p7-write-failure") == ()


def test_unverifiable_resolution_prevents_projection_view_and_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    projector = CountingProjector()
    runtime = _runtime(tmp_path, catalog, projector=projector)
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    executor = DeterministicFakeExecutor(_valid_result())

    def fail_read(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise ValueError("simulated corrupted resolution Receipt")

    monkeypatch.setattr(DemandRepository, "read_context_resolution_audit", fail_read)
    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-read-failure",
    )

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert projector.calls == 0
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    assert executor.calls == 0
    assert _execution_audits(tmp_path, "p7-read-failure") == ()


def test_human_input_recovery_is_reuse_first_and_resolves_pending_action(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", None),),
    )
    resolver, provider = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())
    sources = (_source_for("requirements", "requirements"),)

    blocked = _advance(
        runtime,
        resolver,
        executor,
        sources,
        run_id="p7-human-blocked",
    )
    assert blocked.state is not None
    need_id = str(blocked.state.context_need_refs[0]["id"])
    provider_calls_before = provider.calls
    runtime.record_human_input(
        demand_id=_demand().id,
        run_id="p7-human-recorded",
        context_need_id=need_id,
        content="governed architecture supplied by a reviewer",
        source_ref="human://reviewer/architecture",
        provenance={
            "knowledge_type": "architecture",
            "relevance_score": 1.0,
            "alignment_score": 1.0,
            "trust_level": "reviewed",
        },
    )

    resumed = _advance(
        runtime,
        resolver,
        executor,
        sources,
        run_id="p7-human-resumed",
    )

    assert resumed.state is not None
    assert provider.calls == provider_calls_before
    assert executor.calls == 1
    need = next(item for item in resumed.state.context_need_refs if item["id"] == need_id)
    assert need["status"] == "satisfied"
    pending = next(
        item for item in resumed.state.pending_actions if item["context_need_id"] == need_id
    )
    assert pending["status"] == "resolved"
    _, audit = _resolution_audit(tmp_path, "p7-human-resumed")
    report = audit["report"]
    assert isinstance(report, dict)
    associations = report["need_resolution"]["candidate_need_associations"]
    assert len(associations) == 1
    assert associations[0]["context_need_ref"] == need_id
    assert associations[0]["grounding_evidence_refs"] == [
        "human://reviewer/architecture"
    ]


def test_multiple_native_needs_share_planning_and_candidate_budgets(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests", "documentation"))
    _seed_needs(
        tmp_path,
        catalog,
        (
            ("architecture", "required", "source-store://architecture"),
            ("tests", "required", "fixture://tests"),
            ("documentation", "optional", "fixture://documentation"),
        ),
    )
    answers = {
        kind: EvidenceCandidate(
            id=f"provider-{kind}",
            provider="p7",
            source=f"fixture://{kind}",
            source_ref=f"fixture://{kind}",
            knowledge_type=kind,
            content=f"governed {kind}",
            score=1.0,
            query_alignment_score=1.0,
            trust_level="trusted",
            exact_reference=True,
        )
        for kind in ("tests", "documentation")
    }
    resolver, _ = _resolver(
        tmp_path,
        kinds=("architecture", "tests", "documentation"),
        answers=answers,
        max_candidates=2,
    )
    planning = CountingPlanningStrategy()
    runtime = _runtime(tmp_path, catalog, planning=planning)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-global-budget",
    )

    assert advanced.state is not None
    assert planning.batches == [3]
    _, audit = _resolution_audit(tmp_path, "p7-global-budget")
    report = audit["report"]
    assert isinstance(report, dict)
    budget = report["need_resolution"]["budget"]
    assert budget["candidate_limit"] == 2
    assert budget["candidates_admitted"] <= 2
    assert budget["provider_call_limit"] == 27
    assert budget["provider_calls_used"] <= budget["provider_call_limit"]


def test_global_reuse_budget_is_deterministic_and_required_first(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("documentation", "architecture"))
    _seed_needs(
        tmp_path,
        catalog,
        (
            ("documentation", "optional", "source-store://documentation"),
            ("architecture", "required", "source-store://architecture"),
        ),
    )
    resolver, _ = _resolver(
        tmp_path,
        kinds=("documentation", "architecture"),
        max_candidates=1,
    )
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (
            _source_for("documentation", "requirements", "documentation"),
            _source_for("architecture", "requirements", "architecture"),
        ),
        run_id="p7-required-first-budget",
    )

    assert advanced.state is not None
    assert executor.calls == 1
    required = next(
        item
        for item in advanced.state.context_need_refs
        if item["kind"] == "architecture"
    )
    optional = next(
        item
        for item in advanced.state.context_need_refs
        if item["kind"] == "documentation"
    )
    assert required["status"] == "satisfied"
    assert optional["status"] == "unresolved"
    _, audit = _resolution_audit(tmp_path, "p7-required-first-budget")
    selected = audit["selected_evidence"]
    assert isinstance(selected, list)
    assert [item["knowledge_type"] for item in selected] == ["architecture"]


def test_resolution_replay_verification_has_zero_runtime_effects(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    planning = CountingPlanningStrategy()
    projector = CountingProjector()
    resolver, provider = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(
        tmp_path, catalog, projector=projector, planning=planning
    )
    executor = DeterministicFakeExecutor(_valid_result())
    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-replay",
    )
    assert advanced.state is not None
    resolution_ref, first = _resolution_audit(tmp_path, "p7-replay")
    counts = (tuple(planning.batches), provider.calls, projector.calls, executor.calls)
    repository = DemandRepository(tmp_path, _demand().id)

    replayed = repository.read_context_resolution_audit(
        run_id="p7-replay", resolution_ref=resolution_ref
    )

    assert replayed == first
    assert (tuple(planning.batches), provider.calls, projector.calls, executor.calls) == counts
    assert repository.events.read_all()[-1].type != "context.resolution.replayed"


def test_legacy_lifecycle_keeps_v2_compatibility_without_silent_upcast(
    tmp_path: Path,
) -> None:
    catalog = _catalog()
    _seed_legacy_need(tmp_path, catalog, kind="architecture")
    runtime = _runtime(tmp_path, catalog)
    resolver, _ = _resolver(
        tmp_path,
        kinds=("architecture",),
        answers={
            "architecture": EvidenceCandidate(
                id="legacy-architecture",
                provider="p7",
                source="fixture://legacy-architecture",
                source_ref="fixture://legacy-architecture",
                knowledge_type="architecture",
                content="legacy governed architecture",
                score=1.0,
                query_alignment_score=1.0,
                trust_level="trusted",
            )
        },
    )
    executor = DeterministicFakeExecutor(_valid_result())

    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source(),),
        run_id="p7-legacy-v2",
    )

    assert advanced.state is not None
    assert executor.calls == 1
    assert advanced.state.context_need_refs[0]["schema_version"] == 2
    assert "semantics" not in advanced.state.context_need_refs[0]
    receipt_directory = (
        DemandRepository(tmp_path, _demand().id).directory
        / "runs"
        / "p7-legacy-v2"
        / "receipts"
    )
    assert not list(receipt_directory.glob("context-resolution-audit_*.json"))


def test_legacy_lifecycle_uses_policy_without_catalog_provider_promotion(
    tmp_path: Path,
) -> None:
    catalog = _catalog()
    _seed_legacy_need(tmp_path, catalog, kind="architecture")
    resolver, authorized, rejecting = _resolver_with_unapproved_builtin_definitions(
        tmp_path,
        kind="architecture",
    )

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        DeterministicFakeExecutor(_valid_result()),
        (_source(),),
        run_id="p7-provider-policy-v2",
    )

    assert advanced.state is not None
    assert authorized.calls == 1
    assert rejecting.calls == 0
    assert advanced.state.context_need_refs[0]["schema_version"] == 2


def test_fresh_legacy_kinds_do_not_fabricate_v3_or_absorb_resolver_defaults(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    defaults = (
        ContextRequirementDefaults(),
        ContextRequirementDefaults(
            minimum_relevant=1,
            target=7,
            required_priority=777,
            optional_priority=333,
            min_alignment_score=0.95,
        ),
    )
    semantic_contracts: list[dict[str, object]] = []

    for index, requirement_defaults in enumerate(defaults):
        workspace = tmp_path / f"resolver-defaults-{index}"
        resolver, _ = _resolver(
            workspace,
            kinds=("architecture",),
            answers={
                "architecture": EvidenceCandidate(
                    id=f"legacy-architecture-{index}",
                    provider="p7",
                    source="fixture://legacy-architecture",
                    source_ref="fixture://legacy-architecture",
                    knowledge_type="architecture",
                    content="legacy governed architecture",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                )
            },
            requirement_defaults=requirement_defaults,
        )
        advanced = _advance(
            _runtime(workspace, catalog),
            resolver,
            DeterministicFakeExecutor(_valid_result()),
            (_source(),),
            run_id=f"p7-fresh-v2-{index}",
        )

        assert advanced.state is not None
        assert len(advanced.state.context_need_refs) == 1
        record = advanced.state.context_need_refs[0]
        assert record["schema_version"] == 2
        assert "semantics" not in record
        semantic_contracts.append(
            {
                key: record[key]
                for key in (
                    "schema_version",
                    "kind",
                    "requirement",
                    "derivation",
                    "provenance",
                )
            }
        )

    assert semantic_contracts[0] == semantic_contracts[1]


def test_explicit_v3_semantics_are_consumed_without_resolver_default_rewrite(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    original = _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )[0]
    assert original.semantics is not None
    expected_semantics = original.semantics.to_mapping()
    resolver, _ = _resolver(
        tmp_path,
        kinds=("architecture",),
        requirement_defaults=ContextRequirementDefaults(
            minimum_relevant=9,
            target=11,
            required_priority=1,
            optional_priority=999,
            min_alignment_score=1.0,
        ),
    )

    advanced = _advance(
        _runtime(tmp_path, catalog),
        resolver,
        DeterministicFakeExecutor(_valid_result()),
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-v3-owned-semantics",
    )

    assert advanced.state is not None
    stored = ContextNeed.from_mapping(advanced.state.context_need_refs[0])
    assert stored.schema_version == 3
    assert stored.status == "satisfied"
    assert stored.semantics is not None
    assert stored.semantics.to_mapping() == expected_semantics
    _resolution_audit(tmp_path, "p7-v3-owned-semantics")


def test_mixed_stored_v2_v3_state_remains_fail_closed(tmp_path: Path) -> None:
    catalog = _catalog_with_kinds(("architecture", "tests"))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    _seed_legacy_need(tmp_path, catalog, kind="tests")
    projector = CountingProjector()
    executor = DeterministicFakeExecutor(_valid_result())
    resolver, provider = _resolver(
        tmp_path,
        kinds=("architecture", "tests"),
    )

    advanced = _advance(
        _runtime(tmp_path, catalog, projector=projector),
        resolver,
        executor,
        (_source_for("requirements", "requirements"),),
        run_id="p7-mixed-fail-closed",
    )

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert {item["schema_version"] for item in advanced.state.context_need_refs} == {
        2,
        3,
    }
    assert projector.calls == 0
    assert provider.calls == 0
    assert executor.calls == 0
    assert advanced.state.context_view_refs == ()
    assert advanced.state.execution_refs == ()
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    event_types = [item.type for item in events]
    assert "stage.outcome.recorded" not in event_types
    assert "transition.applied" not in event_types
    blocked = next(
        item
        for item in reversed(events)
        if item.type == "stage.blocked"
    )
    assert blocked.payload["reason"] == "context_resolution_boundary_failed"


def test_evidence_candidate_round_trip_preserves_projection_relevant_facts() -> None:
    candidate = EvidenceCandidate(
        id="round-trip",
        provider="p7",
        source="fixture://round-trip",
        source_ref="fixture://round-trip",
        knowledge_type="tests",
        content="governed evidence",
        score=0.9,
        query_alignment_score=0.8,
        capabilities=("tests",),
        capability_sources={"tests": "provider_declared"},
        query_terms=("Contract",),
        selection_reasons=("eligible",),
        revision="r1",
        checksum="sha256:evidence",
        trust_level="trusted",
        authority_hints=("canonical",),
        exact_reference=True,
        metadata={"symbols": ["Contract"]},
    )

    assert EvidenceCandidate.from_mapping(candidate.to_mapping()) == candidate


def test_resolution_receipt_tampering_fails_verification(tmp_path: Path) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())
    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-tamper",
    )
    assert advanced.state is not None
    resolution_ref, _ = _resolution_audit(tmp_path, "p7-tamper")
    repository = DemandRepository(tmp_path, _demand().id)
    report_path = (
        repository.directory
        / "runs"
        / "p7-tamper"
        / "context-resolutions"
        / f"{resolution_ref}.report.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["need_resolution"]["unresolved_required"] = ["fabricated"]
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(ValueError, match="report checksum mismatch"):
        repository.read_context_resolution_audit(
            run_id="p7-tamper", resolution_ref=resolution_ref
        )


def test_resolution_write_rejects_initial_plan_facts_that_do_not_replay(
    tmp_path: Path,
) -> None:
    catalog = _catalog_with_kinds(("architecture",))
    _seed_needs(
        tmp_path,
        catalog,
        (("architecture", "required", "source-store://architecture"),),
    )
    resolver, _ = _resolver(tmp_path, kinds=("architecture",))
    runtime = _runtime(tmp_path, catalog)
    executor = DeterministicFakeExecutor(_valid_result())
    advanced = _advance(
        runtime,
        resolver,
        executor,
        (_source_for("architecture", "requirements", "architecture"),),
        run_id="p7-plan-correlation",
    )
    assert advanced.state is not None
    _, audit = _resolution_audit(tmp_path, "p7-plan-correlation")
    report = audit["report"]
    receipt = audit["receipt"]
    assert isinstance(report, dict)
    assert isinstance(receipt, dict)
    altered = json.loads(json.dumps(report))
    altered["need_resolution"]["query_plans"][0]["subject"] = "fabricated"
    correlation = receipt["correlation"]
    assert isinstance(correlation, dict)
    repository = DemandRepository(tmp_path, _demand().id)

    with pytest.raises(ValueError, match="initial plan facts mismatch"):
        repository.write_context_resolution_audit(
            run_id="p7-plan-correlation",
            lifecycle_instance_ref=str(correlation["lifecycle_instance_ref"]),
            stage_instance_ref=str(correlation["stage_instance_ref"]),
            stage_ref=str(correlation["stage_ref"]),
            scope_ref=str(correlation["scope_ref"]),
            report=altered,
        )
