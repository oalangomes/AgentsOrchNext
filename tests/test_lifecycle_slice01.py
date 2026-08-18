"""Deterministic engineering harness for Issue #40 / Slice 01."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.context_resolution import EvidenceCandidate
from agentsorch.lifecycle import (
    ExecutionContextEnvelope,
    GateDefinition,
    GateEvaluation,
    SourceArtifact,
)
from agentsorch.lifecycle_canonical import (
    to_canonical_artifact_contract,
    to_canonical_demand_state,
    to_canonical_execution_context_envelope,
    to_canonical_lifecycle_definition,
    to_canonical_stage_definition,
    validate_canonical_contract,
)
from agentsorch.lifecycle_runtime import DeterministicFakeExecutor
from agentsorch.lifecycle_slice01 import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    DeterministicContextEvidenceProvider,
    ExecutionPolicy,
    LifecycleConfigurationCatalog,
    ResolvedContextView,
    _aggregate_all,
)
from agentsorch.lifecycle_state import DemandRepository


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


def _resolver(*, architecture: bool = True) -> DeterministicContextEvidenceProvider:
    evidence = (
        EvidenceCandidate(id="evidence-architecture", provider="fixture", source="fixture://architecture", source_ref="fixture://architecture", knowledge_type="architecture", content="authoritative architecture", score=1.0, query_alignment_score=1.0, trust_level="trusted"),
    ) if architecture else ()
    return DeterministicContextEvidenceProvider({"architecture": evidence})


def _advance(tmp_path: Path, *, result: ExecutionResult | None = None, availability: dict[str, bool] | None = None, resolver: DeterministicContextEvidenceProvider | None = None, source: SourceArtifact | None = None, runtime: ConfiguredLifecycleRuntime | None = None, executor: DeterministicFakeExecutor | None = None):
    actual_runtime = runtime or ConfiguredLifecycleRuntime(tmp_path, _catalog())
    actual_executor = executor or DeterministicFakeExecutor(result or _valid_result())
    actual_resolver = resolver or _resolver()
    advanced = actual_runtime.advance(
        demand=_demand(),
        sources=(source or _source(),),
        run_id="run-slice01",
        executor=actual_executor,
        binding_availability=availability or {"fake-design": True, "governed-agent": False},
        resolver=actual_resolver,
    )
    return actual_runtime, actual_executor, actual_resolver, advanced


def test_entry_admission_is_configured_and_failure_creates_no_lifecycle_effects(tmp_path: Path) -> None:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    executor = DeterministicFakeExecutor(_valid_result())
    result = runtime.advance(
        demand=_demand(), sources=(), run_id="run-entry", executor=executor,
        binding_availability={"fake-design": True}, resolver=_resolver(),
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
        resolver=_resolver(architecture=False),
    )
    assert advanced.state is not None
    assert executor.calls == 1
    assert resolver.calls == 0
    assert advanced.state.context_need_refs == ()


def test_reference_pack_solution_definition_uses_source_as_input_only() -> None:
    catalog = _catalog()
    stage = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)

    assert "requirement-gathering@1" in stage.required_inputs
    assert "requirement-gathering@1" not in stage.outputs
    assert tuple(output.contract_ref for output in stage.output_contracts) == stage.outputs


def test_unresolved_context_blocks_before_envelope_or_execution(tmp_path: Path) -> None:
    _, executor, _, advanced = _advance(tmp_path, resolver=_resolver(architecture=False))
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


def test_human_input_resumes_same_lifecycle_and_stage_with_new_context(tmp_path: Path) -> None:
    runtime, executor, _, blocked = _advance(tmp_path, resolver=_resolver(architecture=False))
    assert blocked.state is not None
    first = blocked.state
    need = next(item for item in first.context_need_refs if item["status"] == "unresolved")
    resumed = runtime.record_human_input(
        demand_id=_demand().id, run_id="run-human", context_need_id=str(need["id"]),
        content="human factual architecture", source_ref="human://architect", provenance={"actor": "architect"},
    )
    executor.result = _valid_result()
    continued = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="run-human", executor=executor,
        binding_availability={"fake-design": True}, resolver=_resolver(architecture=False),
    )
    assert continued.state is not None
    assert resumed.lifecycle_instance.id == first.lifecycle_instance.id == continued.state.lifecycle_instance.id
    assert continued.state.stage_instances[0].id == first.stage_instances[0].id
    assert continued.state.human_input_refs[0]["source_ref"] == "human://architect"
    assert len(continued.state.context_view_refs) == 1
    assert executor.calls == 1


def test_blank_human_input_is_re_evaluated_and_does_not_unblock(tmp_path: Path) -> None:
    runtime, executor, _, blocked = _advance(tmp_path, resolver=_resolver(architecture=False))
    assert blocked.state is not None
    need = next(item for item in blocked.state.context_need_refs if item["status"] == "unresolved")
    runtime.record_human_input(
        demand_id=_demand().id, run_id="blank-human", context_need_id=str(need["id"]),
        content="", source_ref="human://architect", provenance={"actor": "architect"},
    )
    continued = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="blank-human", executor=executor,
        binding_availability={"fake-design": True}, resolver=_resolver(architecture=False),
    )
    assert continued.state is not None
    assert continued.state.stage_instances[0].status == "blocked"
    assert executor.calls == 0


def test_v2_lifecycle_requires_transition_for_every_stage_outcome() -> None:
    catalog = _catalog()
    missing = tuple(
        item for item in catalog.lifecycle.transitions
        if not (item.from_stage_id == "delivery-readiness" and item.outcome == "blocked")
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
    result = unavailable.advance(demand=_demand(), sources=(_source(),), run_id="required", executor=executor, binding_availability={"governed-agent": False}, resolver=_resolver())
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
        runtime.advance(demand=_demand(), sources=(_source(),), run_id=run_id, executor=executor, binding_availability={"fake-design": True}, resolver=_resolver())
    blocked = runtime.advance(demand=_demand(), sources=(_source(),), run_id="correction-3", executor=executor, binding_availability={"fake-design": True}, resolver=_resolver())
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
    _, executor, _, advanced = _advance(tmp_path)
    assert advanced.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    events_before = repository.events.read_all()
    replayed = repository.replay()
    canonical = to_canonical_demand_state(advanced.state, last_event_sequence=advanced.state.event_sequence)
    validate_canonical_contract("canonical-demand-state.schema.json", canonical, version=4)
    assert replayed.semantic_checksum == advanced.state.semantic_checksum
    assert executor.calls == 1
    assert repository.events.read_all() == events_before


def test_slice_boundary_second_advance_has_no_effect_after_entry_release(tmp_path: Path) -> None:
    runtime, executor, _, first = _advance(tmp_path)
    assert first.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    events_before = repository.events.read_all()

    second = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="after-entry",
        executor=executor, binding_availability={"fake-design": True}, resolver=_resolver(),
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
    validate_canonical_contract("lifecycle-definition.schema.json", to_canonical_lifecycle_definition(lifecycle), version=2)
    validate_canonical_contract("stage-definition.schema.json", to_canonical_stage_definition(stage), version=2)
    role = catalog.role(stage.role_profile_ref)
    validate_canonical_contract("role-profile.schema.json", role.to_mapping(), version=2)
    need = ContextNeed(id="need", demand_id="d", lifecycle_instance_id="l", stage_instance_id="s", kind="knowledge", requirement="required", status="partially_satisfied")
    validate_canonical_contract("context-need.schema.json", need.to_mapping(), version=2)
    assert ContextNeed(**{**need.__dict__, "status": "waived"}).status == "waived"
    contract = catalog.contract("product-breakdown@1")
    validate_canonical_contract("artifact-contract.schema.json", to_canonical_artifact_contract(contract), version=2)
    envelope = ExecutionContextEnvelope.create(execution_id="e", demand_id="d", lifecycle_instance_id="l", stage_instance_id="s", run_id="r", base_state_version=1, base_state_checksum="sha256:state", objective="configured", capability_grants=("cap",), role_profile_ref=role.id, role_profile_version=role.version, context_view_ref="view", context_view_checksum="sha256:view", effective_discovery=role.default_discovery, expected_artifact_contracts=(contract, catalog.contract("high-level-solution@1")))
    validate_canonical_contract("execution-context-envelope.schema.json", to_canonical_execution_context_envelope(envelope), version=3)
    core = "\n".join((ROOT / "src" / "agentsorch" / path).read_text(encoding="utf-8").lower() for path in ("lifecycle.py", "lifecycle_state.py", "lifecycle_slice01.py", "lifecycle_runtime.py"))
    assert all(term not in core for term in ("new-project-v1", "solution-definition", "solution-architect", "product-breakdown", "high-level-solution", "requirement-gathering"))
