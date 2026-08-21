"""Deterministic engineering harness for Issue #40 / Slice 01."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from agentsorch.contracts import Demand, ExecutionResult, content_checksum
from agentsorch.context import ContextItem
from agentsorch.context.resolution import ContextResolutionInput, EvidenceCandidate
from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    register_context_provider_adapter,
)
from agentsorch.lifecycle import (
    ExecutionContextEnvelope,
    GateDefinition,
    GateEvaluation,
    OutputContract,
    SourceArtifact,
    StageDefinition,
)
from agentsorch.lifecycle.canonical import (
    from_canonical_demand_state,
    from_canonical_gate_evaluation,
    to_canonical_artifact_contract,
    to_canonical_demand_state,
    to_canonical_execution_context_envelope,
    to_canonical_gate_evaluation,
    to_canonical_lifecycle_definition,
    to_canonical_stage_definition,
    validate_canonical_contract,
)
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    ExecutionPolicy,
    LifecycleConfigurationCatalog,
    LifecycleContextView,
    RoleProfile,
    ResolvedContextView,
    _aggregate_all,
)
from agentsorch.lifecycle.state import DemandRepository


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"


def _catalog() -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(PACK)


def _demand() -> Demand:
    return Demand(id="demand-slice01", goal="configured lifecycle proof")


def _source(*, knowledge_types: tuple[str, ...] = ("requirements",), **changes: object) -> SourceArtifact:
    source = SourceArtifact(
        id="source-requirements",
        type="requirement-gathering",
        contract_version=1,
        content={"requirements": [{"id": "req-1", "statement": "A governed project exists"}], "open_questions": []},
        source="fixture://requirements",
        revision="r1",
        provenance={"origin": "harness", "knowledge_types": list(knowledge_types)},
        media_type="text/plain",
        content_ref="source-store://requirements-r1",
    ).with_checksum()
    return replace(source, **changes)


def _valid_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="two configured proposals",
        outputs={
            "artifacts": [
                {
                    "contract_id": "product-breakdown",
                    "contract_version": 1,
                    "payload": {"items": [{"id": "item-1", "requirement_refs": ["req-1"], "outcome": "project"}]},
                    "provenance": {"producer": "harness"},
                },
                {
                    "contract_id": "high-level-solution",
                    "contract_version": 1,
                    "payload": {"summary": "governed boundary", "components": ["service"], "constraints": []},
                    "provenance": {"producer": "harness"},
                    "relations": [{"type": "addresses", "target_ref": "product-breakdown@1"}],
                },
            ]
        },
    )


def _sufficient_human_semantics(kind: str = "architecture") -> dict[str, object]:
    return {
        "actor": "architect",
        "knowledge_type": kind,
        "relevance_score": 1.0,
        "alignment_score": 1.0,
        "trust_level": "reviewed",
    }


class FixtureContextProvider:
    adapter_id = "slice01-context-fixture"

    def __init__(self, *, architecture: bool) -> None:
        self.architecture = architecture
        self.calls = 0

    def resolve(
        self, definition: ContextProviderDefinition, request: ContextResolutionRequest
    ) -> ContextProviderResult:
        del request
        self.calls += 1
        candidates = (
            EvidenceCandidate(id="evidence-architecture", provider=definition.id, source="fixture://architecture", source_ref="fixture://architecture", knowledge_type="architecture", content="authoritative architecture", score=1.0, query_alignment_score=1.0, trust_level="trusted"),
        ) if self.architecture else ()
        return ContextProviderResult(provider=definition.id, status="success", candidates=candidates)


def _resolver(tmp_path: Path, *, architecture: bool = True) -> tuple[ContextResolver, FixtureContextProvider]:
    provider = FixtureContextProvider(architecture=architecture)
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    resolver = ContextResolver(
        providers={"slice01": ContextProviderDefinition(id="slice01", adapter=provider.adapter_id, capabilities=("discovery",))},
        policy=replace(config.context_resolution, providers=("slice01",), max_evidence=8),
    )
    return resolver, provider


def _advance(tmp_path: Path, *, result: ExecutionResult | None = None, availability: dict[str, bool] | None = None, resolver: tuple[ContextResolver, FixtureContextProvider] | None = None, source: SourceArtifact | None = None, runtime: ConfiguredLifecycleRuntime | None = None, executor: DeterministicFakeExecutor | None = None):
    actual_runtime = runtime or ConfiguredLifecycleRuntime(tmp_path, _catalog())
    actual_executor = executor or DeterministicFakeExecutor(result or _valid_result())
    actual_resolver, provider = resolver or _resolver(tmp_path)
    advanced = actual_runtime.advance(
        demand=_demand(),
        sources=(source or _source(),),
        run_id="run-slice01",
        executor=actual_executor,
        binding_availability=availability or {"fake-design": True, "governed-agent": False},
        context_resolver=actual_resolver,
    )
    return actual_runtime, actual_executor, provider, advanced


def test_entry_admission_is_configured_and_failure_creates_no_lifecycle_effects(tmp_path: Path) -> None:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    executor = DeterministicFakeExecutor(_valid_result())
    result = runtime.advance(
        demand=_demand(), sources=(), run_id="run-entry", executor=executor,
        binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path)[0],
    )

    directory = tmp_path / ".agentsorch" / "demands" / _demand().id
    assert result.admission.outcome == "BLOCKED"
    assert result.admission.reason_codes == ("required_source_missing:requirement-gathering@1",)
    assert result.state is None
    assert executor.calls == 0
    assert (directory / "admission.jsonl").is_file()
    assert not (directory / "lifecycle-instance.json").exists()
    assert not (directory / "events.jsonl").exists()


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (_source(checksum="sha256:bad"), "source_checksum_mismatch:source-requirements"),
        (_source(provenance={}), "source_provenance_missing:source-requirements"),
        (_source(media_type="application/octet-stream"), "source_media_type_not_allowed:source-requirements"),
    ],
)
def test_entry_rejects_checksum_provenance_and_media_policy_without_execution(tmp_path: Path, source: SourceArtifact, reason: str) -> None:
    runtime, executor, _, advanced = _advance(tmp_path, source=source)
    del runtime
    assert advanced.state is None
    assert reason in advanced.admission.reason_codes
    assert executor.calls == 0


def test_happy_path_is_generic_multi_artifact_governed_transition(tmp_path: Path) -> None:
    _, executor, resolver, advanced = _advance(tmp_path)
    assert advanced.admission.outcome == "PASS"
    assert advanced.state is not None
    state = advanced.state
    assert executor.calls == 1
    assert resolver.calls == 1
    assert {item["contract_id"] for item in state.artifact_refs} == {"product-breakdown", "high-level-solution"}
    assert state.execution_refs[0]["role_profile_ref"] == "solution-architect@2"
    assert len(state.approved_artifact_ids) == 2
    assert [item.outcome for item in state.gate_evaluations] == ["PASS"] * 5
    assert state.stage_outcomes[0].outcome == "completed"
    assert [(item.stage_id, item.status) for item in state.stage_instances] == [
        ("solution-definition", "completed"), ("functional-design", "ready")
    ]


def test_context_reuses_governed_source_knowledge_before_resolution(tmp_path: Path) -> None:
    _, executor, resolver, advanced = _advance(
        tmp_path,
        source=_source(knowledge_types=("requirements", "architecture")),
        resolver=_resolver(tmp_path, architecture=False),
    )
    assert advanced.state is not None
    assert executor.calls == 1
    assert resolver.calls == 0
    assert advanced.state.context_need_refs == ()
    recorded = next(
        event
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
        if event.type == "context.view.recorded"
    )
    view = LifecycleContextView.from_mapping(recorded.payload["context_view"])
    assert view.reusable_evidence_refs == view.evidence_refs


def test_configured_resolution_input_preserves_governed_stage_and_need_refs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolver, provider = _resolver(tmp_path)
    captured: list[ContextResolutionInput] = []
    original = resolver.resolve_input

    def capture(resolution_input: ContextResolutionInput):
        captured.append(resolution_input)
        return original(resolution_input)

    monkeypatch.setattr(resolver, "resolve_input", capture)
    _, _, _, advanced = _advance(tmp_path, resolver=(resolver, provider))

    assert advanced.state is not None
    assert len(captured) == 1
    resolution_input = captured[0]
    stage = advanced.state.stage_instances[0]
    need = advanced.state.context_need_refs[0]
    assert resolution_input.lifecycle_instance_ref == advanced.state.lifecycle_instance.id
    assert resolution_input.stage_instance_ref == stage.id
    assert resolution_input.stage_ref == stage.stage_id
    assert resolution_input.scope_ref == stage.scope_ref == ""
    assert resolution_input.requirements[0].id == need["id"]
    assert resolution_input.requirements[0].stage_instance_ref == stage.id
    assert resolution_input.requirements[0].scope_ref == ""


def _scoped_view(*, scope_ref: str, need_ref: str) -> LifecycleContextView:
    item = ContextItem(
        id="evidence-shared",
        knowledge_type="architecture",
        source="fixture://shared",
        content="shared governed evidence",
    )
    return LifecycleContextView.create(
        demand_ref="demand",
        lifecycle_instance_ref="lifecycle",
        stage_instance_ref=f"stage:{scope_ref}",
        stage_ref="generic-stage",
        scope_ref=scope_ref,
        context_need_refs=(need_ref,),
        requirement_refs=(need_ref,),
        items=(item,),
        reusable_evidence_refs=(item.id,),
        coverage_lost=(),
        projection={"actions": [{"item_id": item.id, "action": "included"}]},
        budget_usage={"architecture": 6},
        limits={"max_items": 100, "max_input_tokens": 8000},
        provenance={"projection_owner": "configured-lifecycle"},
    )


def test_lifecycle_context_view_identity_includes_scope_stage_instance_and_need() -> None:
    scope_a = _scoped_view(scope_ref="scope-a", need_ref="need-a")
    scope_b = _scoped_view(scope_ref="scope-b", need_ref="need-a")
    other_need = _scoped_view(scope_ref="scope-a", need_ref="need-b")

    assert len({scope_a.id, scope_b.id, other_need.id}) == 3
    assert len({scope_a.checksum, scope_b.checksum, other_need.checksum}) == 3
    assert LifecycleContextView.from_mapping(scope_a.to_mapping()) == scope_a


def test_lifecycle_context_view_v2_event_is_full_but_cds_keeps_legacy_ref_index(
    tmp_path: Path,
) -> None:
    _, _, _, advanced = _advance(tmp_path)
    assert advanced.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    recorded = next(
        event for event in repository.events.read_all() if event.type == "context.view.recorded"
    )
    mapping = recorded.payload["context_view"]
    view = LifecycleContextView.from_mapping(mapping)

    assert view.schema_version == 2
    assert view.demand_ref == advanced.state.demand_id
    assert view.lifecycle_instance_ref == advanced.state.lifecycle_instance.id
    assert view.stage_instance_ref == advanced.state.stage_instances[0].id
    assert view.stage_ref == advanced.state.stage_instances[0].stage_id
    assert view.context_need_refs == view.requirement_refs
    assert view.projection["coverage_requirements_lost"] == []
    assert view.limits == {"max_items": 100, "max_input_tokens": 8000}
    assert advanced.state.context_view_refs == (
        {
            "id": view.id,
            "checksum": view.checksum,
            "evidence_refs": list(view.evidence_refs),
            "coverage_lost": [],
        },
    )
    assert repository.replay().context_view_refs == advanced.state.context_view_refs


def test_historical_lifecycle_context_view_mapping_is_read_without_rehashing() -> None:
    mapping = {
        "id": "context-view-legacy",
        "checksum": "sha256:historical",
        "evidence_refs": ["evidence-legacy"],
        "coverage_lost": [],
    }

    restored = LifecycleContextView.from_mapping(mapping)

    assert restored.schema_version == 1
    assert restored.to_mapping() == mapping
    assert restored.checksum == "sha256:historical"


def test_reference_pack_solution_definition_uses_source_as_input_only() -> None:
    catalog = _catalog()
    stage = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)

    assert "requirement-gathering@1" in stage.required_inputs
    assert "requirement-gathering@1" not in stage.outputs
    assert tuple(output.contract_ref for output in stage.output_contracts) == stage.outputs


def test_unresolved_context_blocks_before_envelope_or_execution(tmp_path: Path) -> None:
    _, executor, _, advanced = _advance(tmp_path, resolver=_resolver(tmp_path, architecture=False))
    assert advanced.state is not None
    state = advanced.state
    assert executor.calls == 0
    assert state.stage_instances[0].status == "blocked"
    assert state.pending_actions[0]["type"] == "human_input"
    assert not state.execution_refs
    assert not state.artifact_refs
    assert not state.context_view_refs


def test_projection_coverage_loss_blocks_before_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    monkeypatch.setattr(
        runtime,
        "_project_context",
        lambda **_: ResolvedContextView(id="view", checksum="sha256:view", evidence_refs=(), coverage_lost=("lost",)),
    )
    _, executor, _, advanced = _advance(tmp_path, runtime=runtime)
    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert executor.calls == 0
    assert not advanced.state.execution_refs


def test_real_projection_budget_loss_blocks_before_execution(tmp_path: Path) -> None:
    catalog = _catalog()
    role = catalog.role("solution-architect@2")
    runtime = ConfiguredLifecycleRuntime(
        tmp_path,
        replace(catalog, roles=(replace(role, default_budget=1), *catalog.roles[1:])),
    )

    _, executor, _, advanced = _advance(tmp_path, runtime=runtime)

    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"
    assert not advanced.state.context_view_refs
    assert executor.calls == 0
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert any(
        event.type == "stage.blocked" and event.payload.get("reason") == "projection_coverage_lost"
        for event in events
    )


def test_human_input_resumes_same_lifecycle_and_stage_with_new_context(tmp_path: Path) -> None:
    runtime, executor, _, blocked = _advance(tmp_path, resolver=_resolver(tmp_path, architecture=False))
    assert blocked.state is not None
    first = blocked.state
    need = next(item for item in first.context_need_refs if item["status"] == "unresolved")
    resumed = runtime.record_human_input(
        demand_id=_demand().id, run_id="run-human", context_need_id=str(need["id"]),
        content="human factual architecture", source_ref="human://architect", provenance=_sufficient_human_semantics(),
    )
    assert resumed.pending_actions[0]["status"] == "open"
    executor.result = _valid_result()
    continued = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="run-human", executor=executor,
        binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path, architecture=False)[0],
    )
    assert continued.state is not None
    assert resumed.lifecycle_instance.id == first.lifecycle_instance.id == continued.state.lifecycle_instance.id
    assert continued.state.stage_instances[0].id == first.stage_instances[0].id
    assert continued.state.human_input_refs[0]["source_ref"] == "human://architect"
    assert continued.state.pending_actions[0]["status"] == "resolved"
    assert len(continued.state.context_view_refs) == 1
    assert executor.calls == 1


def test_blank_human_input_is_re_evaluated_and_does_not_unblock(tmp_path: Path) -> None:
    runtime, executor, _, blocked = _advance(tmp_path, resolver=_resolver(tmp_path, architecture=False))
    assert blocked.state is not None
    need = next(item for item in blocked.state.context_need_refs if item["status"] == "unresolved")
    runtime.record_human_input(
        demand_id=_demand().id, run_id="blank-human", context_need_id=str(need["id"]),
        content="", source_ref="human://architect", provenance={"actor": "architect"},
    )
    continued = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="blank-human", executor=executor,
        binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path, architecture=False)[0],
    )
    assert continued.state is not None
    assert continued.state.stage_instances[0].status == "blocked"
    assert continued.state.pending_actions[0]["status"] == "open"
    assert executor.calls == 0


def test_nonempty_insufficient_human_input_keeps_need_and_pending_action_open(tmp_path: Path) -> None:
    runtime, executor, _, blocked = _advance(tmp_path, resolver=_resolver(tmp_path, architecture=False))
    assert blocked.state is not None
    need = next(item for item in blocked.state.context_need_refs if item["status"] == "unresolved")
    recorded = runtime.record_human_input(
        demand_id=_demand().id, run_id="insufficient-human", context_need_id=str(need["id"]),
        content="banana", source_ref="human://architect", provenance={"actor": "architect"},
    )
    assert recorded.pending_actions[0]["status"] == "open"
    continued = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="insufficient-human", executor=executor,
        binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path, architecture=False)[0],
    )
    assert continued.state is not None
    assert continued.state.context_need_refs[0]["status"] == "unresolved"
    assert continued.state.pending_actions[0]["status"] == "open"
    assert continued.state.stage_instances[0].status == "blocked"
    assert executor.calls == 0
    replayed = DemandRepository(tmp_path, _demand().id).replay()
    assert replayed.context_need_refs == continued.state.context_need_refs
    assert replayed.pending_actions == continued.state.pending_actions
    assert replayed.human_input_refs == continued.state.human_input_refs


def test_role_profile_runtime_and_schema_reject_zero_default_budget() -> None:
    with pytest.raises(ValueError, match="default budget"):
        RoleProfile(id="role", version=2, purpose="test", context_need_kinds=(), default_budget=0)
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "role-profile.schema.json",
            {
                "schema_version": 2, "id": "role", "version": 2, "purpose": "test",
                "context_need_kinds": [], "default_discovery": "guided", "default_budget": 0,
            },
            version=2,
        )


def test_v2_lifecycle_requires_transition_for_every_stage_outcome() -> None:
    catalog = _catalog()
    missing = tuple(
        item for item in catalog.lifecycle.transitions
        if not (item.from_stage_id == "delivery-readiness" and item.outcome == "completed")
    )
    with pytest.raises(ValueError, match="exactly one transition"):
        replace(catalog.lifecycle, transitions=missing)


def test_non_artifact_gate_v3_omits_irrelevant_identifiers() -> None:
    gate = GateDefinition(id="context", kind="context", input_refs=("required",))
    value = GateEvaluation.create(
        gate=gate, stage_instance_id="stage", outcome="PASS", evaluated_input_refs=("required",)
    )
    assert value.schema_version == 3
    assert "artifact_id" not in value.to_mapping()
    assert "validation_report_id" not in value.to_mapping()


def test_execution_policy_prefers_then_explicitly_falls_back_and_required_unavailable_blocks(tmp_path: Path) -> None:
    runtime, _, _, preferred = _advance(tmp_path / "preferred", availability={"fake-design": True, "governed-agent": True})
    assert preferred.state is not None
    assert preferred.state.execution_refs[0]["binding_id"] == "governed-agent"
    _, _, _, fallback = _advance(tmp_path / "fallback", availability={"fake-design": True, "governed-agent": False})
    assert fallback.state is not None
    assert fallback.state.execution_refs[0]["binding_id"] == "fake-design"

    stage = runtime.catalog.lifecycle.stage(runtime.catalog.lifecycle.entry_stage)
    required_policy = ExecutionPolicy(id="required-policy", selection="required", eligible_binding_refs=("governed-agent",), required_capabilities=("artifact-authoring",))
    required_catalog = replace(runtime.catalog, policies=(required_policy, *runtime.catalog.policies[1:]), lifecycle=replace(runtime.catalog.lifecycle, stages=(replace(stage, execution_policy_ref="required-policy"), *runtime.catalog.lifecycle.stages[1:])))
    unavailable = ConfiguredLifecycleRuntime(tmp_path / "required", required_catalog)
    executor = DeterministicFakeExecutor(_valid_result())
    result = unavailable.advance(demand=_demand(), sources=(_source(),), run_id="required", executor=executor, binding_availability={"governed-agent": False}, context_resolver=_resolver(tmp_path / "required")[0])
    assert result.state is not None
    assert result.state.stage_instances[0].status == "blocked"
    assert executor.calls == 0
    assert not result.state.execution_refs


@pytest.mark.parametrize(
    "mutate",
    [
        lambda artifacts: artifacts.pop(),
        lambda artifacts: artifacts.append({"contract_id": "undeclared", "contract_version": 1, "payload": {}, "provenance": {}}),
        lambda artifacts: artifacts.__setitem__(0, {**artifacts[0], "contract_version": 99}),
        lambda artifacts: artifacts.append(dict(artifacts[0])),
        lambda artifacts: artifacts[0].pop("provenance"),
    ],
)
def test_multi_artifact_contract_failures_remain_proposals_without_approval_or_transition(tmp_path: Path, mutate) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    mutate(artifacts)
    _, executor, _, advanced = _advance(tmp_path, result=result)
    assert advanced.state is not None
    assert executor.calls == 1
    assert advanced.state.approved_artifact_ids == ()
    assert advanced.state.stage_outcomes == ()
    assert advanced.state.transitions == ()
    assert advanced.state.stage_instances[0].status == "ready"


def test_invalid_traceability_and_malicious_executor_claim_do_not_govern(tmp_path: Path) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts[0]["payload"]["items"][0]["requirement_refs"] = ["unknown"]
    result.outputs["gate"] = "PASS"
    result.outputs["stage_outcome"] = "completed"
    result.outputs["next_stage"] = "functional-design"
    _, _, _, advanced = _advance(tmp_path, result=result)
    assert advanced.state is not None
    assert advanced.state.approved_artifact_ids == ()
    assert advanced.state.stage_outcomes == ()
    assert advanced.state.transitions == ()
    assert [(item.stage_id, item.status) for item in advanced.state.stage_instances] == [("solution-definition", "ready")]


def test_typed_artifact_relation_must_be_configured(tmp_path: Path) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts[1]["relations"] = [{"type": "unconfigured", "target_ref": "x"}]
    _, _, _, advanced = _advance(tmp_path, result=result)

    assert advanced.state is not None
    assert advanced.state.approved_artifact_ids == ()
    assert advanced.state.stage_outcomes == ()
    assert advanced.state.transitions == ()


@pytest.mark.parametrize(
    "artifact_index",
    (0, 1),
)
def test_invalid_configured_artifact_payload_remains_unapproved(
    tmp_path: Path, artifact_index: int
) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts[artifact_index]["payload"] = {}
    _, _, _, advanced = _advance(tmp_path, result=result)

    assert advanced.state is not None
    assert advanced.state.approved_artifact_ids == ()
    assert advanced.state.stage_outcomes == ()
    assert advanced.state.transitions == ()


def test_composite_all_preserves_children_and_precedence() -> None:
    assert _aggregate_all(("PASS", "PASS")) == "PASS"
    assert _aggregate_all(("NEEDS_REVISION", "PASS")) == "NEEDS_REVISION"
    assert _aggregate_all(("BLOCKED", "NEEDS_REVISION")) == "BLOCKED"
    assert _aggregate_all(("FAIL", "BLOCKED")) == "FAIL"
    catalog = _catalog()
    entry = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    with pytest.raises(ValueError, match="missing or invalid child"):
        replace(
            catalog,
            lifecycle=replace(catalog.lifecycle, stages=(replace(entry, completion_gate_refs=("bad",)), *catalog.lifecycle.stages[1:])),
            gates=(*catalog.gates, GateDefinition(id="bad", kind="composite", input_refs=("not-a-gate",))),
        )


def test_correction_limit_is_stage_scoped_across_runs(tmp_path: Path) -> None:
    invalid = _valid_result()
    artifacts = invalid.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts.pop()
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    executor = DeterministicFakeExecutor(invalid)
    for run_id in ("initial", "correction-1", "correction-2"):
        runtime.advance(demand=_demand(), sources=(_source(),), run_id=run_id, executor=executor, binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path)[0])
    blocked = runtime.advance(demand=_demand(), sources=(_source(),), run_id="correction-3", executor=executor, binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path)[0])
    assert blocked.state is not None
    assert executor.calls == 3
    assert blocked.state.correction_attempts == ({"stage_instance_id": blocked.state.stage_instances[0].id, "count": 2},)
    assert blocked.state.stage_instances[0].status == "blocked"
    assert blocked.state.stage_outcomes == ()
    assert blocked.state.transitions == ()
    assert DemandRepository(tmp_path, _demand().id).replay().semantic_checksum == blocked.state.semantic_checksum


@pytest.mark.parametrize(
    "status",
    ("pending", "satisfied", "partially_satisfied", "unresolved", "waived"),
)
def test_context_need_statuses_are_lossless(status: str) -> None:
    need = ContextNeed(
        id="need",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        kind="knowledge",
        requirement="required",
        status=status,
    )
    restored = ContextNeed.from_mapping(need.to_mapping())
    assert restored.status == status


def test_replay_is_effect_free_and_v4_state_round_trips(tmp_path: Path) -> None:
    _, executor, provider, advanced = _advance(tmp_path)
    assert advanced.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    events_before = repository.events.read_all()
    governed_before = {
        "context_need_refs": advanced.state.context_need_refs,
        "context_view_refs": advanced.state.context_view_refs,
        "human_input_refs": advanced.state.human_input_refs,
        "artifact_refs": advanced.state.artifact_refs,
        "approved_artifact_ids": advanced.state.approved_artifact_ids,
        "gate_evaluations": advanced.state.gate_evaluations,
        "stage_outcomes": advanced.state.stage_outcomes,
        "transitions": advanced.state.transitions,
        "correction_attempts": advanced.state.correction_attempts,
        "event_count": len(events_before),
    }
    replayed = repository.replay()
    canonical = to_canonical_demand_state(advanced.state, last_event_sequence=advanced.state.event_sequence)
    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=4)
    assert replayed.semantic_checksum == advanced.state.semantic_checksum
    assert executor.calls == 1
    assert provider.calls == 1
    assert repository.events.read_all() == events_before
    assert {
        "context_need_refs": replayed.context_need_refs,
        "context_view_refs": replayed.context_view_refs,
        "human_input_refs": replayed.human_input_refs,
        "artifact_refs": replayed.artifact_refs,
        "approved_artifact_ids": replayed.approved_artifact_ids,
        "gate_evaluations": replayed.gate_evaluations,
        "stage_outcomes": replayed.stage_outcomes,
        "transitions": replayed.transitions,
        "correction_attempts": replayed.correction_attempts,
        "event_count": len(repository.events.read_all()),
    } == governed_before


def test_slice_boundary_second_advance_has_no_effect_after_entry_release(tmp_path: Path) -> None:
    runtime, executor, _, first = _advance(tmp_path)
    assert first.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    events_before = repository.events.read_all()

    second = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="after-entry",
        executor=executor, binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path)[0],
    )

    assert second.state is not None
    assert executor.calls == 1
    assert repository.events.read_all() == events_before


def test_rejected_unknown_output_is_diagnostic_not_canonical_artifact(tmp_path: Path) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts.append({"contract_id": "unknown-output", "contract_version": 1, "payload": {}})
    _, _, _, advanced = _advance(tmp_path, result=result)

    assert advanced.state is not None
    assert {item["contract_id"] for item in advanced.state.artifact_refs} == {
        "product-breakdown", "high-level-solution"
    }
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert any(event.type == "execution.output.rejected" for event in events)
    assert not advanced.state.approved_artifact_ids


def test_slice_events_use_predecessor_causation_and_v4_envelope_inputs(tmp_path: Path) -> None:
    _, _, _, advanced = _advance(tmp_path)
    assert advanced.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    events = repository.events.read_all()
    assert all(event.causation_id != event.id for event in events if event.causation_id)
    execution = advanced.state.execution_refs[0]
    envelope = __import__("json").loads(
        next((repository.directory / "runs" / "run-slice01" / "executions").glob("*.json")).read_text(encoding="utf-8")
    )
    assert envelope["schema_version"] == 4
    assert envelope["required_input_contract_refs"] == ["requirement-gathering@1"]
    assert envelope["input_artifact_refs"] == ["source-requirements"]
    assert execution["envelope_id"] == envelope["id"]


def test_alternate_configuration_uses_the_same_generic_runtime_path(tmp_path: Path) -> None:
    catalog = _catalog()
    entry = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    alternate_id = "alternate-first-stage"
    alternate_entry = replace(entry, id=alternate_id)
    alternate_lifecycle = replace(
        catalog.lifecycle,
        id="alternate-lifecycle",
        entry_stage=alternate_id,
        stages=(alternate_entry, *catalog.lifecycle.stages[1:]),
        transitions=tuple(
                replace(
                    transition,
                    from_stage_id=alternate_id if transition.from_stage_id == entry.id else transition.from_stage_id,
                    target_stage_id=alternate_id if transition.target_stage_id == entry.id else transition.target_stage_id,
                )
            for transition in catalog.lifecycle.transitions
        ),
    )
    runtime = ConfiguredLifecycleRuntime(
        tmp_path, replace(catalog, lifecycle=alternate_lifecycle)
    )
    _, executor, _, advanced = _advance(tmp_path, runtime=runtime)

    assert advanced.state is not None
    assert executor.calls == 1
    assert [(item.stage_id, item.status) for item in advanced.state.stage_instances] == [
        (alternate_id, "completed"),
        ("functional-design", "ready"),
    ]


def test_contract_versions_round_trip_without_loss_and_core_stays_vocabulary_neutral() -> None:
    catalog = _catalog()
    lifecycle = catalog.lifecycle
    stage = lifecycle.stage(lifecycle.entry_stage)
    validate_canonical_contract("lifecycle-definition.schema.json", to_canonical_lifecycle_definition(lifecycle), version=lifecycle.schema_version)
    validate_canonical_contract("stage-definition.schema.json", to_canonical_stage_definition(stage), version=3)
    role = catalog.role(stage.role_profile_ref)
    validate_canonical_contract("role-profile.schema.json", role.to_mapping(), version=2)
    need = ContextNeed(id="need", demand_id="d", lifecycle_instance_id="l", stage_instance_id="s", kind="knowledge", requirement="required", status="partially_satisfied")
    validate_canonical_contract("context-need.schema.json", need.to_mapping(), version=2)
    assert ContextNeed(**{**need.__dict__, "status": "waived"}).status == "waived"
    contract = catalog.contract("product-breakdown@1")
    validate_canonical_contract("artifact-contract.schema.json", to_canonical_artifact_contract(contract), version=2)
    envelope = ExecutionContextEnvelope.create(execution_id="e", demand_id="d", lifecycle_instance_id="l", stage_instance_id="s", run_id="r", base_state_version=1, base_state_checksum="sha256:state", objective="configured", capability_grants=("cap",), role_profile_ref=role.id, role_profile_version=role.version, context_view_ref="view", context_view_checksum="sha256:view", effective_discovery=role.default_discovery, expected_artifact_contracts=(contract, catalog.contract("high-level-solution@1")))
    validate_canonical_contract("execution-context-envelope.schema.json", to_canonical_execution_context_envelope(envelope), version=3)
    lifecycle_root = ROOT / "src" / "agentsorch" / "lifecycle"
    core = "\n".join(
        (lifecycle_root / path).read_text(encoding="utf-8").lower()
        for path in ("definitions.py", "state.py", "configured.py", "runtime.py")
    )
    assert all(term not in core for term in ("new-project-v1", "solution-definition", "solution-architect", "product-breakdown", "high-level-solution", "requirement-gathering"))


def test_stage_definition_v2_rejects_v3_context_requirements_and_v3_round_trips() -> None:
    catalog = _catalog()
    v3 = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    with pytest.raises(ValueError, match="v3 context requirements"):
        replace(v3, schema_version=2)
    mapping = v3.to_mapping()
    validate_canonical_contract("stage-definition.schema.json", mapping, version=3)
    assert StageDefinition.from_mapping(mapping).to_mapping() == mapping

    v2 = StageDefinition(
        id="v2", role_profile_ref="role@1", execution_policy_ref="policy",
        outputs=("output@1",), output_contracts=(OutputContract("output@1", "singleton"),),
        completion_gate_refs=("gate",), allowed_outcomes=("completed",),
        schema_version=2, max_correction_attempts=0,
    )
    assert StageDefinition.from_mapping(v2.to_mapping()).to_mapping() == v2.to_mapping()


def test_historical_source_checksum_is_accepted_without_rewriting_and_tampering_fails(tmp_path: Path) -> None:
    historical_payload = {
        "id": "legacy-source", "type": "requirement-gathering",
        "content": {"requirements": [{"id": "req-1", "statement": "legacy"}]},
        "source": "fixture://legacy", "revision": "r1", "provenance": {"origin": "legacy"},
    }
    legacy = SourceArtifact.from_mapping({
        **historical_payload, "checksum": content_checksum(historical_payload),
    })
    assert legacy.checksum_version == 1
    assert legacy.checksum_is_valid()
    assert legacy.to_mapping()["checksum"] == legacy.checksum

    catalog = _catalog()
    requirement = replace(catalog.lifecycle.entry_requirements[0], allowed_media_types=())
    runtime = ConfiguredLifecycleRuntime(
        tmp_path, replace(catalog, lifecycle=replace(catalog.lifecycle, entry_requirements=(requirement,)))
    )
    admission = runtime.admit(demand=_demand(), sources=(legacy,))
    assert admission.outcome == "PASS"
    advanced = runtime.advance(
        demand=_demand(), sources=(legacy,), run_id="legacy-source",
        executor=DeterministicFakeExecutor(_valid_result()),
        binding_availability={"fake-design": True}, context_resolver=_resolver(tmp_path)[0],
    )
    assert advanced.state is not None
    assert advanced.state.source_artifact_refs[0]["checksum"] == legacy.checksum
    persisted = (tmp_path / ".agentsorch" / "demands" / _demand().id / "sources" / "legacy-source.json")
    assert __import__("json").loads(persisted.read_text(encoding="utf-8"))["checksum"] == legacy.checksum

    tampered = SourceArtifact.from_mapping({
        **historical_payload, "content": {"requirements": [{"id": "req-1", "statement": "changed"}]},
        "checksum": legacy.checksum,
    })
    assert not tampered.checksum_is_valid()
    assert "source_checksum_mismatch:legacy-source" in runtime.admit(
        demand=_demand(), sources=(tampered,)
    ).reason_codes
    assert _source().checksum_is_valid()
    assert _source().checksum_version == 2
    assert not replace(_source(), checksum_version=99).checksum_is_valid()


def test_role_preference_without_configured_delta_creates_no_required_need(tmp_path: Path) -> None:
    catalog = _catalog()
    entry = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    runtime = ConfiguredLifecycleRuntime(tmp_path, replace(catalog, lifecycle=replace(catalog.lifecycle, stages=(replace(entry, context_need_kinds=()), *catalog.lifecycle.stages[1:]))))
    _, executor, provider, advanced = _advance(tmp_path, runtime=runtime)
    assert advanced.state is not None
    assert advanced.state.context_need_refs == ()
    assert provider.calls == 0
    assert executor.calls == 1


def test_future_stage_outcomes_exclude_operational_gate_states() -> None:
    catalog = _catalog()
    configured_outcomes = {
        stage.id: stage.allowed_outcomes for stage in catalog.lifecycle.stages
    }
    assert all(
        "needs_revision" not in outcomes and "blocked" not in outcomes
        for outcomes in configured_outcomes.values()
    )
    assert all(
        transition.outcome not in {"needs_revision", "blocked"}
        for transition in catalog.lifecycle.transitions
    )


@pytest.mark.parametrize("target", ("nonexistent@1", "not-a-contract", "product-breakdown@99"))
def test_configured_traceability_relation_requires_governed_exact_target(tmp_path: Path, target: str) -> None:
    result = _valid_result()
    artifacts = result.outputs["artifacts"]
    assert isinstance(artifacts, list)
    artifacts[1]["relations"] = [{"type": "addresses", "target_ref": target}]
    _, _, _, advanced = _advance(tmp_path, result=result)
    assert advanced.state is not None
    assert not advanced.state.approved_artifact_ids
    assert not advanced.state.stage_outcomes
    assert not advanced.state.transitions


def test_gate_evaluation_v3_canonical_round_trips_without_placeholder_ids() -> None:
    gate = GateDefinition(id="composite", kind="composite", input_refs=("a", "b"))
    value = GateEvaluation.create(gate=gate, stage_instance_id="stage", outcome="NEEDS_REVISION", reasons=("invalid",), child_evaluation_ids=("child-a", "child-b"), evaluated_input_refs=("a", "b"), diagnostics=({"child_id": "child-a", "outcome": "NEEDS_REVISION"},))
    canonical = to_canonical_gate_evaluation(value, demand_id="demand", state_version=1)
    validate_canonical_contract("gate-evaluation.schema.json", canonical, version=3)
    assert from_canonical_gate_evaluation(canonical).to_mapping() == canonical
    assert "artifact_id" not in canonical and "validation_report_id" not in canonical


def test_v4_state_rejects_malformed_nested_canonical_records(tmp_path: Path) -> None:
    _, _, _, advanced = _advance(tmp_path)
    assert advanced.state is not None
    canonical = to_canonical_demand_state(
        advanced.state, last_event_sequence=advanced.state.event_sequence
    )
    canonical["context_need_refs"] = [{
        "schema_version": 2, "id": "need", "demand_id": _demand().id,
        "lifecycle_instance_id": advanced.state.lifecycle_instance.id,
        "stage_instance_id": advanced.state.stage_instances[0].id,
        "kind": "architecture", "requirement": "required", "status": "unresolved",
        "evidence_refs": [], "derivation": {}, "provenance": {},
    }]
    canonical["pending_actions"] = [{
        "id": "pending", "type": "human_input", "status": "open", "context_need_id": "need",
        "stage_instance_id": advanced.state.stage_instances[0].id,
    }]
    canonical["human_input_refs"] = [{
        "id": "human", "context_need_id": "need", "source_ref": "human://architect",
        "checksum": "sha256:human", "provenance": {"actor": "architect"},
        "content_ref": "human-inputs/human.json",
    }]
    canonical["correction_attempts"] = [{
        "stage_instance_id": advanced.state.stage_instances[0].id, "count": 0,
    }]
    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=4)
    restored = from_canonical_demand_state(canonical)
    round_trip = to_canonical_demand_state(restored, last_event_sequence=restored.event_sequence)
    assert {
        key: value for key, value in round_trip.items()
        if key not in {"checksum", "semantic_checksum"}
    } == {
        key: value for key, value in canonical.items()
        if key not in {"checksum", "semantic_checksum"}
    }

    malformed = (
        ("lifecycle", lambda value: value["lifecycle_instance"].pop("id")),
        ("stage", lambda value: value["stage_instances"][0].pop("id")),
        ("artifact", lambda value: value["artifact_refs"][0].pop("id")),
        ("gate", lambda value: value["gate_evaluations"][0].pop("gate_id")),
        ("outcome", lambda value: value["stage_outcomes"][0].pop("outcome")),
        ("need", lambda value: value["context_need_refs"][0].pop("kind")),
        ("pending", lambda value: value["pending_actions"][0].pop("type")),
        ("human", lambda value: value["human_input_refs"][0].pop("source_ref")),
        ("correction", lambda value: value["correction_attempts"][0].pop("count")),
    )
    for _, mutate in malformed:
        invalid = deepcopy(canonical)
        mutate(invalid)
        with pytest.raises(ValidationError):
            validate_canonical_contract("canonical-demand-state.schema.json", invalid, version=4)
