"""Deterministic Engineering Harness for Issue #41 / Slice 02."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.lifecycle import ExecutionContextEnvelope, SourceArtifact, StageDefinition
from agentsorch.lifecycle.canonical import (
    to_canonical_demand_state,
    to_canonical_lifecycle_definition,
    to_canonical_stage_definition,
    validate_canonical_contract,
)
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime, LifecycleConfigurationCatalog
from agentsorch.lifecycle.state import DemandRepository


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"
EXECUTABLE = ("solution-definition", "functional-design")
AVAILABILITY = {"fake-design": True, "governed-agent": False}


def _catalog() -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(
        PACK, executable_stage_refs=EXECUTABLE
    )


def _migration_catalog() -> LifecycleConfigurationCatalog:
    """Freeze the v4 migration target independently of new reference-pack routes."""
    current = _catalog()
    transitions = tuple(
        replace(
            item, schema_version=1, scope_strategy="", max_uses=None,
            preserve_scope=True if item.outcome == "implementation_gap" else None,
        )
        if item.from_stage_id == "quality-assurance" else item
        for item in current.lifecycle.transitions
    )
    return replace(current, lifecycle=replace(
        current.lifecycle, schema_version=4, transitions=transitions,
    ))


def _demand() -> Demand:
    return Demand(id="demand-slice02", goal="prove governed functional lifecycle")


def _source() -> SourceArtifact:
    return SourceArtifact(
        id="source-slice02",
        type="requirement-gathering",
        contract_version=1,
        content={
            "requirements": [
                {"id": "req-1", "statement": "A governed project exists"}
            ],
            "open_questions": [],
        },
        source="fixture://slice02-requirements",
        revision="r1",
        provenance={"origin": "slice02-harness", "knowledge_types": ["requirements"]},
        media_type="text/plain",
        content_ref="source-store://slice02-requirements-r1",
    ).with_checksum()


def _solution_result(*, label: str = "v1") -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary=f"solution definition {label}",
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
                                "outcome": f"project-{label}",
                            }
                        ]
                    },
                    "provenance": {"producer": "slice02-harness", "label": label},
                },
                {
                    "contract_id": "high-level-solution",
                    "contract_version": 1,
                    "payload": {
                        "summary": f"governed boundary {label}",
                        "components": ["service"],
                        "constraints": [],
                    },
                    "provenance": {"producer": "slice02-harness", "label": label},
                    "relations": [
                        {"type": "addresses", "target_ref": "product-breakdown@1"}
                    ],
                },
            ]
        },
    )


def _functional_result(
    *,
    rule_ref: str = "item-1",
    scenario_rule_ref: str = "rule-1",
    valid_bdd_shape: bool = True,
    malicious_stage_outcome: str | None = None,
) -> ExecutionResult:
    bdd_payload: dict[str, object]
    if valid_bdd_shape:
        bdd_payload = {
            "scenarios": [
                {
                    "id": "scenario-1",
                    "rule_ref": scenario_rule_ref,
                    "given": "governed precondition",
                    "when": "the behavior occurs",
                    "then": "the expected result is observable",
                }
            ],
        }
    else:
        bdd_payload = {"scenarios": []}
    outputs: dict[str, object] = {
        "artifacts": [
            {
                "contract_id": "functional-specification",
                "contract_version": 1,
                "payload": {
                    "rules": [
                        {
                            "id": "rule-1",
                            "description": "governed functional rule",
                            "requirement_refs": [rule_ref],
                        }
                    ],
                    "acceptance_criteria": ["behavior is observable"],
                },
                "provenance": {"producer": "slice02-harness"},
            },
            {
                "contract_id": "bdd-specification",
                "contract_version": 1,
                "payload": bdd_payload,
                "provenance": {"producer": "slice02-harness"},
            },
        ]
    }
    if malicious_stage_outcome is not None:
        outputs["stage_outcome"] = malicious_stage_outcome
    return ExecutionResult(status="succeeded", summary="functional design", outputs=outputs)


def _bdd_only_result(*, scenario_rule_ref: str = "rule-1") -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="selective BDD correction",
        outputs={
            "artifacts": [
                {
                    "contract_id": "bdd-specification",
                    "contract_version": 1,
                    "payload": {
                        "scenarios": [
                            {
                                "id": "scenario-1",
                                "rule_ref": scenario_rule_ref,
                                "given": "governed precondition",
                                "when": "the behavior occurs",
                                "then": "the expected result is observable",
                            }
                        ],
                    },
                    "provenance": {"producer": "slice02-harness"},
                }
            ]
        },
    )


def _gap_result(*, evidence_ref: str = "evidence-domain-rules") -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="architecture gap discovered",
        outputs={
            "gap_candidates": [
                {
                    "type": "architecture_gap",
                    "affected_scope_refs": [],
                    "evidence_refs": [evidence_ref],
                    "provenance": {"producer": "slice02-harness"},
                }
            ]
        },
    )


def _decision_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="behavior needs an organizational choice",
        outputs={
            "decision_candidates": [
                {
                    "statement": "Choose the governed fallback behavior",
                    "evidence_refs": [],
                }
            ]
        },
    )


class Slice02ContextProvider:
    adapter_id = "slice02-context-fixture"

    def __init__(self) -> None:
        self.calls = 0

    def resolve(
        self, definition: ContextProviderDefinition, request: ContextResolutionRequest
    ) -> ContextProviderResult:
        del request
        self.calls += 1
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="evidence-architecture",
                    provider=definition.id,
                    source="fixture://architecture",
                    source_ref="fixture://architecture",
                    knowledge_type="architecture",
                    content="governed architecture evidence",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                ),
                EvidenceCandidate(
                    id="evidence-domain-rules",
                    provider=definition.id,
                    source="fixture://domain-rules",
                    source_ref="fixture://domain-rules",
                    knowledge_type="domain-rules",
                    content="governed functional domain evidence",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                ),
            ),
        )


def _resolver(tmp_path: Path) -> tuple[ContextResolver, Slice02ContextProvider]:
    provider = Slice02ContextProvider()
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    resolver = ContextResolver(
        providers={
            "slice02": ContextProviderDefinition(
                id="slice02",
                adapter=provider.adapter_id,
                capabilities=("discovery",),
            )
        },
        policy=replace(config.context_resolution, providers=("slice02",), max_evidence=8),
    )
    return resolver, provider


@dataclass
class SequenceExecutor:
    results: list[ExecutionResult]
    calls: int = 0
    envelopes: list[ExecutionContextEnvelope] = field(default_factory=list)

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        self.envelopes.append(envelope)
        index = self.calls
        self.calls += 1
        if index >= len(self.results):
            raise AssertionError("executor was called beyond the configured Slice 02 sequence")
        return self.results[index]


def _runtime(tmp_path: Path) -> ConfiguredLifecycleRuntime:
    return ConfiguredLifecycleRuntime(tmp_path, _catalog())


def _advance(
    runtime: ConfiguredLifecycleRuntime,
    resolver: ContextResolver,
    executor: SequenceExecutor,
    *,
    run_id: str,
):
    return runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id=run_id,
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )


def _advance_happy_solution(
    tmp_path: Path,
    *,
    executor: SequenceExecutor | None = None,
) -> tuple[ConfiguredLifecycleRuntime, ContextResolver, Slice02ContextProvider, SequenceExecutor]:
    runtime = _runtime(tmp_path)
    resolver, provider = _resolver(tmp_path)
    actual = executor or SequenceExecutor([_solution_result()])
    first = _advance(runtime, resolver, actual, run_id="run-slice02-solution")
    assert first.state is not None
    assert first.state.current_applicable_stage_instance("solution-definition", "").status == "completed"
    assert first.state.current_applicable_stage_instance("functional-design", "").status == "ready"
    return runtime, resolver, provider, actual


def test_happy_path_releases_technical_discovery_without_executing_it(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    runtime, resolver, provider, executor = _advance_happy_solution(tmp_path, executor=executor)

    second = _advance(runtime, resolver, executor, run_id="run-slice02-functional")
    assert second.state is not None
    state = second.state
    assert executor.calls == 2
    assert provider.calls == 2
    assert state.state_schema_version == 5
    functional = state.current_applicable_stage_instance("functional-design", "")
    technical = state.current_applicable_stage_instance("technical-discovery", "")
    assert functional.status == "completed"
    assert technical.status == "ready"
    current_fs = state.current_applicable_artifact_refs(functional.id, "functional-specification@1")
    current_bdd = state.current_applicable_artifact_refs(functional.id, "bdd-specification@1")
    assert len(current_fs) == len(current_bdd) == 1
    assert current_fs[0]["status"] == current_bdd[0]["status"] == "approved"
    assert {item.outcome for item in state.stage_outcomes if item.stage_instance_id == functional.id} == {"completed"}

    before = (state.state_version, state.event_sequence, executor.calls, provider.calls)
    stopped = _advance(runtime, resolver, executor, run_id="run-slice02-functional")
    assert stopped.state is not None
    assert (stopped.state.state_version, stopped.state.event_sequence, executor.calls, provider.calls) == before


def test_bdd_only_correction_preserves_valid_fs_and_supersedes_bdd(tmp_path: Path) -> None:
    executor = SequenceExecutor(
        [_solution_result(), _functional_result(valid_bdd_shape=False), _bdd_only_result()]
    )
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)

    invalid = _advance(runtime, resolver, executor, run_id="run-functional-initial")
    assert invalid.state is not None
    functional = invalid.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "ready"
    first_fs = invalid.state.current_applicable_artifact_refs(functional.id, "functional-specification@1")
    first_bdd = invalid.state.current_applicable_artifact_refs(functional.id, "bdd-specification@1")
    assert len(first_fs) == len(first_bdd) == 1
    assert first_fs[0]["artifact_revision"] == first_bdd[0]["artifact_revision"] == 1

    corrected = _advance(runtime, resolver, executor, run_id="run-functional-correction-1")
    assert corrected.state is not None
    assert executor.calls == 3
    correction_envelope = executor.envelopes[-1]
    assert [item.id for item in correction_envelope.expected_artifact_contracts] == ["bdd-specification"]
    assert "functional-specification" not in [item.id for item in correction_envelope.expected_artifact_contracts]

    current_fs = corrected.state.current_applicable_artifact_refs(functional.id, "functional-specification@1")
    current_bdd = corrected.state.current_applicable_artifact_refs(functional.id, "bdd-specification@1")
    assert current_fs[0]["id"] == first_fs[0]["id"]
    assert current_fs[0]["artifact_revision"] == first_fs[0]["artifact_revision"] == 1
    assert first_fs[0]["status"] == "validated"
    assert current_fs[0]["status"] == "approved"
    assert len(current_bdd) == 1
    assert current_bdd[0]["artifact_revision"] == 2
    old_bdd = next(item for item in corrected.state.artifact_refs if item["id"] == first_bdd[0]["id"])
    assert old_bdd["status"] == "superseded"
    assert current_bdd[0]["supersedes_artifact_ref"] == first_bdd[0]["id"]
    assert corrected.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"


def test_correction_bound_blocks_third_correction_without_execution(tmp_path: Path) -> None:
    invalid_bdd = _functional_result(valid_bdd_shape=False)
    executor = SequenceExecutor([_solution_result(), invalid_bdd, invalid_bdd, invalid_bdd])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)

    first = _advance(runtime, resolver, executor, run_id="run-correction-initial")
    assert first.state is not None
    second = _advance(runtime, resolver, executor, run_id="run-correction-1")
    assert second.state is not None
    third = _advance(runtime, resolver, executor, run_id="run-correction-2")
    assert third.state is not None
    assert executor.calls == 4
    functional = third.state.current_applicable_stage_instance("functional-design", "")
    attempts = next(item for item in third.state.correction_attempts if item["stage_instance_id"] == functional.id)
    assert attempts["count"] == 2

    blocked = _advance(runtime, resolver, executor, run_id="run-correction-3")
    assert blocked.state is not None
    assert executor.calls == 4
    assert blocked.state.stage(functional.id).status == "blocked"
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert third.state.stage(functional.id).status == "blocked"
    blocks = [event for event in events if event.type == "stage.blocked"]
    assert blocks[-1].payload["reason"] == "correction_limit_exceeded"
    assert not any(item.stage_instance_id == functional.id for item in blocked.state.stage_outcomes)


def test_broken_multi_hop_traceability_prevents_completion(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _functional_result(rule_ref="missing-item")])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-broken-trace")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "ready"
    reasons = [reason for gate in result.state.gate_evaluations if gate.stage_instance_id == functional.id for reason in gate.reasons]
    assert "traceability_payload_invalid:functional-specification@1" in reasons
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)


def test_bdd_broken_rule_hop_prevents_completion(tmp_path: Path) -> None:
    executor = SequenceExecutor(
        [_solution_result(), _functional_result(scenario_rule_ref="missing-rule")]
    )
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-bdd-broken-trace")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    reasons = [reason for gate in result.state.gate_evaluations if gate.stage_instance_id == functional.id for reason in gate.reasons]
    assert "traceability_payload_invalid:bdd-specification@1" in reasons
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)


def test_executor_stage_outcome_claim_cannot_force_architecture_loop(tmp_path: Path) -> None:
    executor = SequenceExecutor(
        [_solution_result(), _functional_result(malicious_stage_outcome="architecture_gap")]
    )
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-malicious-outcome")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert [item.outcome for item in result.state.stage_outcomes if item.stage_instance_id == functional.id] == ["completed"]
    assert result.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"
    assert result.state.transition_uses == ()


def test_architecture_gap_is_first_class_and_does_not_approve_partial_outputs(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _gap_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-gap-1")
    assert result.state is not None
    state = result.state
    functional_v1 = next(item for item in state.stage_instances if item.stage_id == "functional-design")
    assert len(state.gap_refs) == 1
    gap = state.gap_refs[0]
    assert gap["type"] == "architecture_gap"
    assert gap["origin_stage_instance_ref"] == functional_v1.id
    assert gap["affected_scope_refs"] == []
    assert gap["status"] == "open"
    assert gap["evidence_refs"] == ["evidence-domain-rules"]
    assert [item.outcome for item in state.stage_outcomes if item.stage_instance_id == functional_v1.id] == ["architecture_gap"]
    assert len(state.transition_uses) == 1
    assert state.transition_uses[0]["count"] == 1
    solution_v2 = state.current_applicable_stage_instance("solution-definition", "")
    assert solution_v2.visit == 2
    assert solution_v2.supersedes_stage_instance_ref is not None
    assert not any(
        item.get("stage_instance_id") == functional_v1.id and item.get("status") == "approved"
        for item in state.artifact_refs
    )


def test_gap_with_ungoverned_evidence_cannot_create_architecture_outcome(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _gap_result(evidence_ref="invented-evidence")])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-invalid-gap")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert result.state.gap_refs == ()
    assert not any(item.outcome == "architecture_gap" for item in result.state.stage_outcomes)
    rejected = [
        event for event in DemandRepository(tmp_path, _demand().id).events.read_all()
        if event.type == "execution.output.rejected" and event.stage_instance_id == functional.id
    ]
    assert any(str(event.payload.get("diagnostic", "")).startswith("gap_evidence_not_governed:") for event in rejected)


def test_revisit_creates_new_stage_and_artifact_revisions_without_rollback(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(label="v1"), _gap_result(), _solution_result(label="v2")])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    gap_state = _advance(runtime, resolver, executor, run_id="run-gap-loop")
    assert gap_state.state is not None
    before = gap_state.state
    old_solution = next(item for item in before.stage_instances if item.stage_id == "solution-definition" and item.visit == 1)
    old_pb = next(item for item in before.artifact_refs if item.get("stage_instance_id") == old_solution.id and item["contract_id"] == "product-breakdown")

    revised = _advance(runtime, resolver, executor, run_id="run-solution-revisit")
    assert revised.state is not None
    state = revised.state
    solution_v2 = state.current_applicable_stage_instance("solution-definition", "")
    assert solution_v2.visit == 2
    assert solution_v2.supersedes_stage_instance_ref == old_solution.id
    assert state.stage(old_solution.id).status == "completed"
    new_pb = state.current_applicable_artifact_refs(solution_v2.id, "product-breakdown@1")
    assert len(new_pb) == 1
    assert new_pb[0]["artifact_revision"] == 2
    assert new_pb[0]["supersedes_artifact_ref"] == old_pb["id"]
    old_pb_after = next(item for item in state.artifact_refs if item["id"] == old_pb["id"])
    assert old_pb_after["status"] == "superseded"
    functional_v2 = state.current_applicable_stage_instance("functional-design", "")
    assert functional_v2.visit == 2
    assert functional_v2.supersedes_stage_instance_ref is not None

    reordered = replace(state, stage_instances=tuple(reversed(state.stage_instances)))
    assert reordered.current_applicable_stage_instance("solution-definition", "").id == solution_v2.id
    assert reordered.current_applicable_stage_instance("functional-design", "").id == functional_v2.id


def test_transition_max_uses_is_lifecycle_scoped_across_runs(tmp_path: Path) -> None:
    executor = SequenceExecutor(
        [
            _solution_result(label="v1"),
            _gap_result(),
            _solution_result(label="v2"),
            _gap_result(),
            _solution_result(label="v3"),
            _gap_result(),
        ]
    )
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    _advance(runtime, resolver, executor, run_id="run-loop-1-gap")
    _advance(runtime, resolver, executor, run_id="run-loop-1-solution")
    second_gap = _advance(runtime, resolver, executor, run_id="run-loop-2-gap")
    assert second_gap.state is not None
    assert second_gap.state.transition_uses[0]["count"] == 2
    _advance(runtime, resolver, executor, run_id="run-loop-2-solution")

    before_calls = executor.calls
    third_gap = _advance(runtime, resolver, executor, run_id="run-loop-3-gap")
    assert third_gap.state is not None
    assert executor.calls == before_calls + 1
    functional_v3 = third_gap.state.current_applicable_stage_instance("functional-design", "")
    assert functional_v3.status == "blocked"
    assert third_gap.state.transition_uses[0]["count"] == 2
    assert not any(item.stage_instance_id == functional_v3.id for item in third_gap.state.stage_outcomes)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert events[-1].type == "stage.blocked"
    assert events[-1].payload["reason"] == "lifecycle_loop_limit_exceeded"


def test_decision_candidate_blocks_until_explicit_governed_decision(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result(), _functional_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-decision-candidate")
    assert blocked.state is not None
    functional = blocked.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "blocked"
    actions = [
        item for item in blocked.state.pending_actions
        if item.get("stage_instance_id") == functional.id and item.get("type") == "human_decision"
    ]
    assert len(actions) == 1
    assert actions[0]["status"] == "open"
    assert blocked.state.decision_refs == ()
    assert not any(item.stage_instance_id == functional.id for item in blocked.state.stage_outcomes)

    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-decision-human",
        pending_action_id=str(actions[0]["id"]),
        statement="Use the governed fallback behavior",
        made_by="product-owner",
    )
    assert len(decided.decision_refs) == 1
    assert decided.decision_refs[0]["statement"] == "Use the governed fallback behavior"
    resolved_action = next(item for item in decided.pending_actions if item["id"] == actions[0]["id"])
    assert resolved_action["status"] == "resolved"

    resumed = _advance(runtime, resolver, executor, run_id="run-decision-resume")
    assert resumed.state is not None
    assert executor.calls == 3
    assert resumed.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"
    assert len(resumed.state.decision_refs) == 1


def test_replay_reconstructs_lineage_gaps_counters_and_artifact_versions_without_effects(tmp_path: Path) -> None:
    executor = SequenceExecutor(
        [_solution_result(label="v1"), _gap_result(), _solution_result(label="v2"), _functional_result()]
    )
    runtime, resolver, provider, executor = _advance_happy_solution(tmp_path, executor=executor)
    _advance(runtime, resolver, executor, run_id="run-replay-gap")
    _advance(runtime, resolver, executor, run_id="run-replay-solution")
    completed = _advance(runtime, resolver, executor, run_id="run-replay-functional")
    assert completed.state is not None
    before = completed.state
    calls = (executor.calls, provider.calls)

    repository = DemandRepository(tmp_path, _demand().id)
    replayed = repository.replay()
    assert (executor.calls, provider.calls) == calls
    assert replayed.semantic_checksum == before.semantic_checksum
    assert replayed.checksum == before.checksum
    assert replayed.gap_refs == before.gap_refs
    assert replayed.transition_uses == before.transition_uses
    assert replayed.artifact_refs == before.artifact_refs
    assert [item.to_mapping() for item in replayed.stage_instances] == [item.to_mapping() for item in before.stage_instances]
    assert replayed.current_applicable_stage_instance("solution-definition", "").visit == 2
    assert replayed.current_applicable_stage_instance("functional-design", "").visit == 2


def test_contract_versions_preserve_outcome_gates_and_reject_old_stage_fields() -> None:
    catalog = _catalog()
    functional = catalog.lifecycle.stage("functional-design")
    assert functional.schema_version == 4
    canonical = to_canonical_stage_definition(functional)
    validate_canonical_contract("stage-definition.schema.json", canonical, version=4)
    assert canonical["outcome_gate_refs"] == {"architecture_gap": ["architecture-gap-valid"]}
    lifecycle = to_canonical_lifecycle_definition(catalog.lifecycle)
    validate_canonical_contract("lifecycle-definition.schema.json", lifecycle, version=catalog.lifecycle.schema_version)

    with pytest.raises(ValueError, match="unknown StageDefinition fields"):
        StageDefinition.from_mapping(
            {
                "schema_version": 3,
                "id": "synthetic",
                "role_profile_ref": "synthetic@1",
                "execution_policy_ref": "synthetic-policy",
                "outputs": ["synthetic-output@1"],
                "output_contracts": [
                    {"contract_ref": "synthetic-output@1", "cardinality": "singleton"}
                ],
                "completion_gate_refs": ["synthetic-ready"],
                "allowed_outcomes": ["completed", "synthetic_gap"],
                "max_correction_attempts": 1,
                "context_need_kinds": [],
                "outcome_gate_refs": {"synthetic_gap": ["synthetic-gap-valid"]},
            }
        )


def test_native_cds_v5_mapping_is_strictly_schema_valid(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-cds-v5")
    assert result.state is not None
    mapping = to_canonical_demand_state(result.state, last_event_sequence=result.state.event_sequence)
    assert mapping["schema_version"] == 5
    assert mapping["state_schema_version"] == 5
    validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)
