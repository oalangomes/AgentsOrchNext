"""Final independent-review proofs for Slice 02 authority boundaries."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.contracts import Decision, ExecutionResult
from agentsorch.lifecycle import ArtifactCandidate
from agentsorch.lifecycle.canonical import (
    to_canonical_demand_state,
    validate_canonical_contract,
)
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    AVAILABILITY,
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _catalog,
    _demand,
    _decision_result,
    _functional_result,
    _resolver,
    _solution_result,
    _source,
)


_STAGE_IDS = {
    "solution-definition": "alpha-shape",
    "functional-design": "beta-refine",
    "technical-discovery": "gamma-review",
}
_CONTRACT_IDS = {
    "product-breakdown": "map-a",
    "high-level-solution": "map-b",
    "functional-specification": "spec-x",
    "bdd-specification": "spec-y",
}
_GATE_IDS = {
    "product-breakdown-valid": "map-a-valid",
    "high-level-solution-valid": "map-b-valid",
    "required-context-satisfied": "alpha-context-ready",
    "solution-traceability-valid": "alpha-traceability-valid",
    "solution-definition-ready": "alpha-ready",
    "functional-specification-valid": "spec-x-valid",
    "bdd-specification-valid": "spec-y-valid",
    "required-functional-context-satisfied": "beta-context-ready",
    "functional-traceability-valid": "beta-traceability-valid",
    "functional-ready": "beta-ready",
    "architecture-gap-valid": "system-gap-valid",
}
_OUTCOMES = {"architecture_gap": "system_gap"}


def _contract_ref(reference: str) -> str:
    identifier, separator, version = reference.rpartition("@")
    if separator and identifier in _CONTRACT_IDS:
        return f"{_CONTRACT_IDS[identifier]}@{version}"
    return reference


def _gate_ref(reference: str) -> str:
    return _GATE_IDS.get(reference, _contract_ref(reference))


def _traceability_value(value: object) -> object:
    if isinstance(value, dict):
        return {key: _traceability_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_traceability_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_traceability_value(item) for item in value)
    if isinstance(value, str):
        return _contract_ref(value)
    return value


def _alternate_catalog():
    catalog = _catalog()
    contracts = tuple(
        replace(
            contract,
            id=_CONTRACT_IDS.get(contract.id, contract.id),
            traceability=_traceability_value(contract.traceability),  # type: ignore[arg-type]
        )
        for contract in catalog.contracts
    )
    gates = tuple(
        replace(
            gate,
            id=_GATE_IDS.get(gate.id, gate.id),
            input_refs=tuple(_gate_ref(ref) for ref in gate.input_refs),
            gap_type=_OUTCOMES.get(gate.gap_type, gate.gap_type),
        )
        for gate in catalog.gates
    )
    stages = tuple(
        replace(
            stage,
            id=_STAGE_IDS.get(stage.id, stage.id),
            required_inputs=tuple(_contract_ref(ref) for ref in stage.required_inputs),
            optional_inputs=tuple(_contract_ref(ref) for ref in stage.optional_inputs),
            outputs=tuple(_contract_ref(ref) for ref in stage.outputs),
            output_contracts=tuple(
                replace(item, contract_ref=_contract_ref(item.contract_ref))
                for item in stage.output_contracts
            ),
            completion_gate_refs=tuple(_gate_ref(ref) for ref in stage.completion_gate_refs),
            allowed_outcomes=tuple(_OUTCOMES.get(item, item) for item in stage.allowed_outcomes),
            outcome_gate_refs={
                _OUTCOMES.get(outcome, outcome): tuple(_gate_ref(ref) for ref in refs)
                for outcome, refs in stage.outcome_gate_refs.items()
            },
        )
        for stage in catalog.lifecycle.stages
    )
    transitions = tuple(
        replace(
            transition,
            from_stage_id=_STAGE_IDS.get(transition.from_stage_id, transition.from_stage_id),
            outcome=_OUTCOMES.get(transition.outcome, transition.outcome),
            target_stage_id=(
                _STAGE_IDS.get(transition.target_stage_id, transition.target_stage_id)
                if transition.target_stage_id is not None
                else None
            ),
        )
        for transition in catalog.lifecycle.transitions
    )
    lifecycle = replace(
        catalog.lifecycle,
        stages=stages,
        transitions=transitions,
        entry_stage=_STAGE_IDS[catalog.lifecycle.entry_stage],
    )
    return replace(
        catalog,
        lifecycle=lifecycle,
        contracts=contracts,
        gates=gates,
        executable_stage_refs=("alpha-shape", "beta-refine"),
    )


def _renamed_result(result: ExecutionResult) -> ExecutionResult:
    outputs = deepcopy(result.outputs)
    artifacts = outputs.get("artifacts", [])
    if isinstance(artifacts, list):
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            contract_id = str(artifact.get("contract_id", ""))
            artifact["contract_id"] = _CONTRACT_IDS.get(contract_id, contract_id)
            relations = artifact.get("relations", [])
            if isinstance(relations, list):
                for relation in relations:
                    if isinstance(relation, dict) and "target_ref" in relation:
                        relation["target_ref"] = _contract_ref(str(relation["target_ref"]))
    return ExecutionResult(status=result.status, summary=result.summary, outputs=outputs)


def _duplicate_fs_result() -> ExecutionResult:
    base = _functional_result()
    artifacts = deepcopy(base.outputs["artifacts"])
    assert isinstance(artifacts, list)
    duplicate = deepcopy(artifacts[0])
    assert isinstance(duplicate, dict)
    duplicate["provenance"] = {"producer": "duplicate-singleton-review"}
    payload = duplicate["payload"]
    assert isinstance(payload, dict)
    rules = payload["rules"]
    assert isinstance(rules, list) and isinstance(rules[0], dict)
    rules[0]["description"] = "second conflicting singleton root"
    artifacts.insert(1, duplicate)
    return ExecutionResult(
        status="succeeded",
        summary="duplicate functional singleton",
        outputs={"artifacts": artifacts},
    )


def test_artifact_root_fork_is_rejected_before_event_persistence(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    solution = state.current_applicable_stage_instance("solution-definition", "")
    contract = _catalog().contract("product-breakdown@1")
    rogue = ArtifactCandidate.create(
        execution_id="rogue-root-execution",
        contract=contract,
        payload={"items": []},
        provenance={"producer": "final-review"},
        stage_instance_id=solution.id,
        artifact_revision=1,
    )
    before_events = repository.events.read_all()

    with pytest.raises(StateConflictError, match="must supersede the unique current"):
        repository.append(
            event_type="artifact.proposed",
            payload={"artifact": rogue.to_mapping()},
            run_id="run-final-review-artifact-root-fork",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=solution.id,
        )

    assert repository.events.read_all() == before_events
    assert repository.replay().semantic_checksum == state.semantic_checksum


def test_duplicate_singleton_is_rejected_as_governed_output_not_artifact_fork(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _duplicate_fs_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-final-review-duplicate-singleton")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    current_fs = result.state.current_applicable_artifact_refs(
        functional.id, "functional-specification@1"
    )
    assert len(current_fs) == 1
    assert functional.status == "ready"
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert any(
        event.type == "execution.output.rejected"
        and event.payload.get("diagnostic")
        == "duplicate_singleton_output:functional-specification@1"
        for event in events
    )
    assert any(
        gate.stage_instance_id == functional.id
        and gate.outcome == "NEEDS_REVISION"
        and "duplicate_singleton_output:functional-specification@1" in gate.reasons
        for gate in result.state.gate_evaluations
    )


@pytest.mark.parametrize(
    "decision",
    [
        Decision(id="blank-statement", statement="valid", made_by="owner"),
    ],
)
def test_decision_fixture_is_canonical(decision: Decision) -> None:
    assert decision.status == "accepted"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (
            {
                "id": "bad-statement",
                "statement": "   ",
                "made_by": "owner",
                "evidence_refs": [],
                "status": "accepted",
                "created_at": "now",
            },
            "statement must not be empty",
        ),
        (
            {
                "id": "bad-actor",
                "statement": "Choose",
                "made_by": "   ",
                "evidence_refs": [],
                "status": "accepted",
                "created_at": "now",
            },
            "made_by must not be empty",
        ),
        (
            {
                "id": "bad-status",
                "statement": "Choose",
                "made_by": "owner",
                "evidence_refs": [],
                "status": "invented",
                "created_at": "now",
            },
            "status must be accepted or rejected",
        ),
        (
            {
                "id": "bad-duplicates",
                "statement": "Choose",
                "made_by": "owner",
                "evidence_refs": ["same", "same"],
                "status": "accepted",
                "created_at": "now",
            },
            "evidence refs must be unique",
        ),
    ],
)
def test_decision_domain_contract_rejects_invalid_values(
    payload: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Decision.from_mapping(payload)


def test_reducer_rejects_ungoverned_decision_evidence_without_stream_mutation(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-final-review-decision-block")
    assert blocked.state is not None
    action = next(
        item
        for item in blocked.state.pending_actions
        if item.get("type") == "human_decision" and item.get("status") == "open"
    )
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    before_events = repository.events.read_all()
    decision = Decision(
        id="ungoverned-decision",
        statement="Choose",
        made_by="owner",
        evidence_refs=("invented-evidence",),
    )

    with pytest.raises(StateConflictError, match="Decision evidence is not governed"):
        repository.append(
            event_type="pending.decision.resolved",
            payload={"pending_action_id": action["id"], "decision": decision.to_mapping()},
            run_id="run-final-review-decision-bypass",
            lifecycle_instance_id=before.lifecycle_instance.id,
            stage_instance_id=str(action["stage_instance_id"]),
            expected_state_version=before.state_version,
            expected_event_sequence=before.event_sequence,
        )

    assert repository.events.read_all() == before_events
    after = repository.current()
    assert after.decision_refs == before.decision_refs == ()
    assert next(item for item in after.pending_actions if item["id"] == action["id"])["status"] == "open"


def _valid_cds_mapping(tmp_path: Path) -> dict[str, object]:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    state = DemandRepository(tmp_path, _demand().id).current()
    return to_canonical_demand_state(state, last_event_sequence=state.event_sequence)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda gap: gap.update({"type": ""}),
        lambda gap: gap.update({"origin_stage_instance_ref": ""}),
        lambda gap: gap.update({"affected_scope_refs": ["scope", "scope"]}),
        lambda gap: gap.update({"evidence_refs": ["evidence", "evidence"]}),
        lambda gap: gap.update({"causation_ref": ""}),
    ],
)
def test_cds_v5_gap_ref_preserves_gap_v1_strictness(tmp_path: Path, mutator) -> None:
    mapping = _valid_cds_mapping(tmp_path)
    gap = {
        "schema_version": 1,
        "id": "gap-final-review",
        "type": "system_gap",
        "origin_stage_instance_ref": "stage-final-review",
        "affected_scope_refs": [],
        "evidence_refs": ["evidence-final-review"],
        "status": "open",
        "provenance": {},
        "causation_ref": "execution-final-review",
        "checksum": "sha256:0123456789",
    }
    mutator(gap)
    mapping["gap_refs"] = [gap]
    with pytest.raises(ValidationError):
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda decision: decision.update({"statement": "   "}),
        lambda decision: decision.update({"made_by": "   "}),
        lambda decision: decision.update({"evidence_refs": ["same", "same"]}),
        lambda decision: decision.update({"status": "invented"}),
    ],
)
def test_cds_v5_decision_ref_matches_domain_invariants(tmp_path: Path, mutator) -> None:
    mapping = _valid_cds_mapping(tmp_path)
    decision = {
        "id": "decision-final-review",
        "statement": "Choose",
        "made_by": "owner",
        "evidence_refs": [],
        "status": "accepted",
        "created_at": "now",
    }
    mutator(decision)
    mapping["decision_refs"] = [decision]
    with pytest.raises(ValidationError):
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)


def test_at_least_unsatisfiable_is_explicitly_auditable(tmp_path: Path) -> None:
    catalog = _catalog()
    gates = tuple(
        replace(gate, aggregation="at_least", threshold=5)
        if gate.id == "functional-ready"
        else gate
        for gate in catalog.gates
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, replace(catalog, gates=gates))
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result()])

    first = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-final-review-unsat-solution",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None
    second = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-final-review-unsat-functional",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert second.state is not None
    evaluation = next(
        item
        for item in second.state.gate_evaluations
        if item.gate_id == "functional-ready"
    )
    assert evaluation.outcome == "FAIL"
    assert "composite_unsatisfiable" in evaluation.reasons
    diagnostic = next(
        item for item in evaluation.diagnostics
        if item.get("code") == "composite_unsatisfiable"
    )
    assert diagnostic["threshold"] == 5
    assert diagnostic["reachable"] == 4


def test_alternate_vocabulary_executes_same_configured_runtime_path(tmp_path: Path) -> None:
    catalog = _alternate_catalog()
    runtime = ConfiguredLifecycleRuntime(tmp_path, catalog)
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor(
        [_renamed_result(_solution_result()), _renamed_result(_functional_result())]
    )

    first = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-alternate-alpha",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None
    assert first.state.current_applicable_stage_instance("alpha-shape", "").status == "completed"
    assert first.state.current_applicable_stage_instance("beta-refine", "").status == "ready"

    second = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-alternate-beta",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert second.state is not None
    beta = second.state.current_applicable_stage_instance("beta-refine", "")
    assert beta.status == "completed"
    assert second.state.current_applicable_stage_instance("gamma-review", "").status == "ready"
    assert {item.id for item in executor.envelopes[-1].expected_artifact_contracts} == {
        "spec-x",
        "spec-y",
    }
    assert len(second.state.current_applicable_artifact_refs(beta.id, "spec-x@1")) == 1
    assert len(second.state.current_applicable_artifact_refs(beta.id, "spec-y@1")) == 1
