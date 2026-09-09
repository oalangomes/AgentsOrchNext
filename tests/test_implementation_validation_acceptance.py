"""Acceptance tests for governed implementation validation and scoped recovery."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pytest

from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextResolver,
    register_context_provider_adapter,
)
from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.execution.mutable import MutableSourceRequest
from agentsorch.lifecycle.canonical import (
    from_canonical_demand_state,
    read_canonical_demand_state,
    to_canonical_demand_state,
    validate_canonical_contract,
)
from agentsorch.lifecycle import ConfiguredValidationResult, ResultCompatibility
from agentsorch.lifecycle.implementation_validation import (
    ValidationExecutionReceipt,
    ValidationExecutionRequest,
)
from agentsorch.lifecycle.state import DemandRepository
from tests.test_scoped_mutable_execution import (
    _demand,
    _fake,
    _proposal,
    _ready,
    _revise_handoff,
    _run,
    _source,
    TargetedSourceProvider,
)
from tests.test_technical_discovery_scoped_design import (
    SequenceExecutor,
    _advance,
    _iuc_result,
)


@dataclass
class _Runner:
    outcomes: dict[str, str]
    calls: list[ValidationExecutionRequest] = field(default_factory=list)

    def execute(self, request: ValidationExecutionRequest) -> ValidationExecutionReceipt:
        self.calls.append(request)
        return ValidationExecutionReceipt.create(
            request=request,
            outcome=self.outcomes[request.capability],
            evidence=(
                {
                    "type": "configured-validation-report",
                    "binding_ref": request.binding_ref,
                    "capability": request.capability,
                    "artifact_ref": request.artifact.id,
                    "artifact_checksum": request.artifact.checksum,
                },
            ),
            reason="configured validation executed",
        )


@dataclass
class _FabricatedEvidenceRunner:
    calls: list[ValidationExecutionRequest] = field(default_factory=list)

    def execute(self, request: ValidationExecutionRequest) -> ValidationExecutionReceipt:
        self.calls.append(request)
        return ValidationExecutionReceipt(
            outcome="PASS",
            evidence_refs=("fake-ref",),
            reason="trust my arbitrary string",
        )


@pytest.mark.parametrize(
    (
        "outcome",
        "applicability",
        "availability",
        "available",
        "selected",
        "execution",
        "execution_checksum",
        "evidence",
    ),
    [
        (
            "PASS",
            "applicable",
            "available",
            ("binding",),
            "binding",
            "exec",
            "checksum",
            ("evidence",),
        ),
        (
            "FAIL",
            "applicable",
            "available",
            ("binding",),
            "binding",
            "exec",
            "checksum",
            ("evidence",),
        ),
        ("UNAVAILABLE", "applicable", "unavailable", (), "", "", "", ()),
        (
            "NOT_APPLICABLE",
            "not_applicable",
            "not_evaluated",
            (),
            "",
            "",
            "",
            (),
        ),
    ],
)
def test_validation_outcomes_roundtrip_without_normalization(
    outcome,
    applicability,
    availability,
    available,
    selected,
    execution,
    execution_checksum,
    evidence,
):
    result = ConfiguredValidationResult.create(
        stage_instance_id="implementation/A",
        artifact_id="implementation-result/A",
        policy_ref="developer-default",
        capability="unit-tests",
        requirement="required",
        applicability=applicability,
        availability=availability,
        eligible_binding_refs=("binding",),
        available_binding_refs=available,
        availability_evidence=tuple(
            {
                "binding_ref": "binding",
                "capability_supported": True,
                "binding_available": (
                    "not_evaluated"
                    if availability == "not_evaluated"
                    else availability == "available"
                ),
                "runner_available": (
                    "not_evaluated"
                    if availability == "not_evaluated"
                    else availability == "available"
                ),
                "availability": availability,
            }
            for _ in (0,)
        ),
        outcome=outcome,
        selected_binding_ref=selected,
        execution_ref=execution,
        execution_result_checksum=execution_checksum,
        evidence_refs=evidence,
    )
    assert ConfiguredValidationResult.from_mapping(result.to_mapping()) == result


@pytest.mark.parametrize("outcome", ["compatible", "requires_revalidation", "stale"])
def test_compatibility_outcomes_roundtrip(outcome):
    decision = ResultCompatibility.create(
        stage_instance_id="implementation/A",
        artifact_id="implementation-result/A",
        outcome=outcome,
        relevant_inputs={"scope_ref": "A"},
    )
    assert ResultCompatibility.from_mapping(decision.to_mapping()) == decision


def _validate(runtime, resolver, adapter, runner, *, unit="A", run="validate", bindings=None):
    repository = DemandRepository(runtime.workspace, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", unit)
    return runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id=run,
        executor=_fake(unit),
        binding_availability=bindings
        or {"fake-implementation": True, "governed-coder": True},
        context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(
            adapter, ("**",), (f"component/{unit.lower()}/**",)
        ),
        validation_runners={
            "fake-implementation": runner,
            "governed-coder": runner,
        },
    )


def test_reference_implementation_policy_and_semantic_outcomes(tmp_path):
    runtime, _, _, _ = _ready(tmp_path)
    stage = runtime.catalog.lifecycle.stage("implementation")
    policy = runtime.catalog.policy(stage.execution_policy_ref)
    transition = runtime.catalog.lifecycle.transition_for("implementation", "context_gap")
    assert policy.validations == (
        {"capability": "unit-tests", "requirement": "required"},
        {"capability": "integration-tests", "requirement": "required_when_available"},
    )
    assert stage.allowed_outcomes == ("completed", "context_gap")
    assert stage.max_correction_attempts == 2
    ready = runtime.catalog.gate(stage.completion_gate_refs[0])
    assert ready.kind == "composite"
    assert ready.input_refs == (
        "implementation-result-valid",
        "result-compatible",
        "configured-validations-satisfied",
        "implementation-traceability-valid",
    )
    assert transition.scope_strategy == "preserve_origin"
    assert transition.max_uses == 2


def test_policy_validations_preserve_binding_availability_and_four_outcomes(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, resolver, adapter, runner)
    assert result.state is not None
    values = {item["capability"]: item for item in result.state.configured_validation_refs}
    assert set(values) == {"unit-tests", "integration-tests"}
    assert values["unit-tests"]["selected_binding_ref"] == "fake-implementation"
    assert values["integration-tests"]["eligible_binding_refs"] == [
        "fake-implementation",
        "governed-coder",
    ]
    assert values["integration-tests"]["availability_evidence"][0] == {
        "binding_ref": "fake-implementation",
        "policy_eligible": True,
        "capability_supported": False,
        "scope_eligible": True,
        "availability_probe": "deterministic-fixture",
        "binding_available": True,
        "runner_available": True,
        "availability": "unavailable",
    }
    assert values["integration-tests"]["selected_binding_ref"] == "governed-coder"
    assert [request.capability for request in runner.calls] == [
        "unit-tests",
        "integration-tests",
    ]
    artifact = next(
        item for item in result.state.artifact_refs
        if item["contract_id"] == "implementation-result"
    )
    assert artifact["status"] == "approved"
    assert result.state.current_applicable_stage_instance("implementation", "A").status == "completed"
    configured = tuple(
        ConfiguredValidationResult.from_mapping(item)
        for item in result.state.configured_validation_refs
    )
    for validation in configured:
        if validation.outcome not in {"PASS", "FAIL"}:
            continue
        execution = next(
            item
            for item in result.state.execution_refs
            if item["id"] == validation.execution_ref
        )
        event = next(
            item
            for item in DemandRepository(tmp_path, _demand().id).events.read_all()
            if item.execution_id == validation.execution_ref
        )
        assert execution["result_checksum"] == validation.execution_result_checksum
        assert execution["validation_evidence_refs"] == list(validation.evidence_refs)
        assert content_checksum(event.payload["accepted_result"]) == validation.execution_result_checksum
    implementation_gates = tuple(
        item
        for item in result.state.gate_evaluations
        if item.stage_instance_id
        == result.state.current_applicable_stage_instance("implementation", "A").id
    )
    composite = next(item for item in implementation_gates if item.gate_id == "implementation-ready")
    ready_gate = runtime.catalog.gate("implementation-ready")
    assert composite.outcome == "PASS"
    assert set(composite.child_evaluation_ids) == {
        item.id
        for item in implementation_gates
        if item.gate_id in set(ready_gate.input_refs)
    }


def test_required_when_available_unavailable_is_visible_but_nonblocking(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _Runner({"unit-tests": "PASS"})
    result = _validate(
        runtime,
        resolver,
        adapter,
        runner,
        bindings={"fake-implementation": True, "governed-coder": False},
    )
    assert result.state is not None
    integration = next(
        item for item in result.state.configured_validation_refs
        if item["capability"] == "integration-tests"
    )
    assert integration["outcome"] == "UNAVAILABLE"
    assert integration["limitation"] == "integration-tests unavailable"
    assert result.state.current_applicable_stage_instance("implementation", "A").status == "completed"


def test_required_unavailable_blocks_without_outcome_or_transition(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    result = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="required-unavailable",
        executor=_fake(), binding_availability={}, context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(adapter, ("**",), ("component/a/**",)),
        validation_runners={},
    )
    assert result.state is not None
    unit = next(
        item for item in result.state.configured_validation_refs
        if item["capability"] == "unit-tests"
    )
    assert unit["outcome"] == "UNAVAILABLE" and unit["requirement"] == "required"
    assert result.state.current_applicable_stage_instance("implementation", "A").status == "blocked"
    assert not any(item.stage_instance_id == stage.id for item in result.state.stage_outcomes)
    assert not any(item.stage_instance_id == stage.id for item in result.state.transitions)


def test_executor_test_claim_cannot_satisfy_configured_validation(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def claimed_pass(envelope, facts):
        result = _proposal(envelope, facts)
        result.outputs["tests_passed"] = True
        return result

    _run(runtime, resolver, adapter, _fake(result_factory=claimed_pass))
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    result = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="untrusted-test-claim",
        executor=_fake(), binding_availability={}, context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(adapter, ("**",), ("component/a/**",)),
        validation_runners={},
    )
    assert result.state is not None
    assert result.state.current_applicable_stage_instance("implementation", "A").status == "blocked"
    assert all(
        item["outcome"] == "UNAVAILABLE"
        for item in result.state.configured_validation_refs
    )
    implementation_id = next(
        str(item["id"])
        for item in result.state.artifact_refs
        if item["contract_id"] == "implementation-result"
    )
    assert implementation_id not in result.state.approved_artifact_ids


def test_fabricated_validation_evidence_cannot_satisfy_ready_gate_or_join(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _FabricatedEvidenceRunner()
    result = _validate(runtime, resolver, adapter, runner, run="fabricated-evidence")
    assert result.state is not None
    stage = result.state.current_applicable_stage_instance("implementation", "A")
    assert stage.status == "blocked"
    validations = tuple(
        item
        for item in result.state.configured_validation_refs
        if item["stage_instance_id"] == stage.id
    )
    assert validations
    assert all(item["outcome"] == "FAIL" for item in validations)
    assert all(item["reason"] == "validation_evidence_invalid" for item in validations)
    assert all("fake-ref" not in item["evidence_refs"] for item in validations)
    ready = next(
        item
        for item in result.state.gate_evaluations
        if item.stage_instance_id == stage.id and item.gate_id == "implementation-ready"
    )
    assert ready.outcome == "BLOCKED"
    implementation_id = next(
        str(item["id"])
        for item in result.state.artifact_refs
        if item["contract_id"] == "implementation-result"
    )
    assert implementation_id not in result.state.approved_artifact_ids
    assert not any(item.stage_instance_id == stage.id for item in result.state.stage_outcomes)
    assert not any(item.stage_instance_id == stage.id for item in result.state.transitions)
    assert not any(item.stage_id == "quality-assurance" for item in result.state.stage_instances)


def test_malicious_executor_governance_claims_have_no_authority(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def malicious_claims(envelope, facts):
        result = _proposal(envelope, facts)
        result.outputs.update(
            {
                "tests_passed": True,
                "gate_outcome": "PASS",
                "stage_outcome": "completed",
                "approved": True,
                "ready_for_qa": True,
            }
        )
        return result

    _run(runtime, resolver, adapter, _fake(result_factory=malicious_claims))
    repository = DemandRepository(tmp_path, _demand().id)
    proposal_execution = next(
        event
        for event in reversed(repository.events.read_all())
        if event.type == "execution.recorded"
        and not event.payload["execution"].get("validation_capability")
    )
    accepted_outputs = proposal_execution.payload["accepted_result"]["outputs"]
    assert set(accepted_outputs) == {"artifacts"}
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    result = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="malicious-governance-claims",
        executor=_fake(),
        binding_availability={},
        context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(
            adapter, ("**",), ("component/a/**",)
        ),
        validation_runners={},
    )
    assert result.state is not None
    assert not any(
        item["outcome"] == "PASS"
        for item in result.state.configured_validation_refs
        if item["stage_instance_id"] == stage.id
    )
    implementation_id = next(
        str(item["id"])
        for item in result.state.artifact_refs
        if item["contract_id"] == "implementation-result"
    )
    assert implementation_id not in result.state.approved_artifact_ids
    assert not any(item.stage_instance_id == stage.id for item in result.state.stage_outcomes)
    assert not any(item.stage_instance_id == stage.id for item in result.state.transitions)
    assert not any(item.stage_id == "quality-assurance" for item in result.state.stage_instances)


def test_executor_context_gap_string_cannot_authorize_transition(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def textual_gap(envelope, facts):
        proposed = _proposal(envelope, facts)
        return ExecutionResult(
            status=proposed.status,
            summary="context_gap: please route backwards",
            outputs=proposed.outputs,
        )

    _run(runtime, resolver, adapter, _fake(result_factory=textual_gap))
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, resolver, adapter, runner, run="text-gap")
    assert result.state is not None
    implementation_outcomes = tuple(
        item for item in result.state.stage_outcomes
        if result.state.stage(item.stage_instance_id).stage_id == "implementation"
    )
    assert implementation_outcomes
    assert all(item.outcome == "completed" for item in implementation_outcomes)
    assert not any(item["type"] == "context_gap" for item in result.state.gap_refs)


def test_source_divergence_requires_revalidation_and_prevents_approval(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    (adapter.workspace / "unrelated-after-proposal.txt").write_text(
        "source drift", encoding="utf-8"
    )
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, resolver, adapter, runner, run="source-drift")
    assert result.state is not None
    compatibility = result.state.result_compatibility_refs[-1]
    assert compatibility["outcome"] == "requires_revalidation"
    assert "source_revision_changed" in compatibility["reason_codes"]
    artifact = next(
        item for item in result.state.artifact_refs
        if item["contract_id"] == "implementation-result"
    )
    assert artifact["status"] == "validated"
    assert not any(item.stage_instance_id == compatibility["stage_instance_id"] for item in result.state.stage_outcomes)


def test_same_unit_iuc_supersession_prevents_silent_approval_and_join(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    proposal = next(
        item
        for item in repository.current().artifact_refs
        if item.get("stage_instance_id") == stage.id
        and item["contract_id"] == "implementation-result"
    )
    _revise_handoff(runtime, repository, wrong_unit=False, approve=True)
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, resolver, adapter, runner, run="superseded-iuc")
    assert result.state is not None
    compatibility = next(
        item
        for item in result.state.result_compatibility_refs
        if item["artifact_id"] == proposal["id"]
    )
    assert compatibility["outcome"] in {"stale", "requires_revalidation"}
    assert "input_artifact_set_changed" in compatibility["reason_codes"]
    assert proposal["id"] not in result.state.approved_artifact_ids
    assert not any(item.stage_instance_id == stage.id for item in result.state.stage_outcomes)
    assert not any(item.stage_instance_id == stage.id for item in result.state.transitions)
    assert not any(item.stage_id == "quality-assurance" for item in result.state.stage_instances)


def test_unrelated_global_state_progress_does_not_stale_current_unit(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    sibling = state.current_applicable_stage_instance("implementation", "B")
    state = repository.append(
        event_type="stage.ready",
        payload={"stage_instance_id": sibling.id, "reason": "unrelated-b-recheck"},
        run_id="unrelated-b-progress",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=sibling.id,
    )
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, resolver, adapter, runner, run="validate-after-b")
    assert result.state is not None
    assert result.state.result_compatibility_refs[-1]["outcome"] == "compatible"


def test_resolvable_targeted_gap_stays_in_same_implementation_stage(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def targeted_gap(envelope, facts):
        result = _proposal(envelope, facts)
        result.outputs["gap_candidates"] = [
            {
                "type": "context_gap",
                "affected_scope_refs": [envelope.scope_ref],
                "evidence_refs": [envelope.input_artifact_refs[0]],
                "targeted_context_need": {
                    "kind": "source",
                    "subject": "source contract",
                    "objective": "Inspect source contract",
                    "path_refs": ["component/a/contract.py"],
                },
            }
        ]
        return result

    _run(runtime, resolver, adapter, _fake(result_factory=targeted_gap))
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    provider = TargetedSourceProvider()
    register_context_provider_adapter(provider, replace=True)
    targeted_resolver = ContextResolver(
        providers={
            "target": ContextProviderDefinition(
                id="target",
                adapter=provider.adapter_id,
                capabilities=("reference", "source"),
            )
        },
        policy=replace(resolver.policy, providers=("target",)),
    )
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    result = _validate(runtime, targeted_resolver, adapter, runner, run="targeted-gap")
    assert result.state is not None
    current = result.state.current_applicable_stage_instance("implementation", "A")
    assert current.id == stage.id
    assert current.status == "completed"
    targeted_need = next(
        item
        for item in result.state.context_need_refs
        if item.get("stage_instance_id") == stage.id
        and item.get("provenance", {}).get("same_stage_targeted_resolution")
    )
    assert targeted_need["status"] == "satisfied"
    assert targeted_need["evidence_refs"] == ["targeted-contract-evidence"]
    assert provider.calls
    assert not any(
        item.get("origin_stage_instance_ref") == stage.id
        for item in result.state.gap_refs
    )
    assert not any(
        item.stage_instance_id == stage.id and item.outcome == "context_gap"
        for item in result.state.stage_outcomes
    )
    assert not any(
        item.stage_instance_id == stage.id
        and item.target_stage_id == "implementation-design"
        for item in result.state.transitions
    )


def test_governed_context_gap_revisits_only_origin_scope(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def gap_proposal(envelope, facts):
        result = _proposal(envelope, facts)
        result.outputs["gap_candidates"] = [
            {
                "type": "context_gap",
                "affected_scope_refs": [envelope.scope_ref],
                "evidence_refs": [envelope.input_artifact_refs[0]],
            }
        ]
        return result

    _run(runtime, resolver, adapter, _fake(result_factory=gap_proposal))
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    old_design_a = before.current_applicable_stage_instance("implementation-design", "A")
    old_design_b = before.current_applicable_stage_instance("implementation-design", "B")
    old_implementation_b = before.current_applicable_stage_instance("implementation", "B")
    runner = _Runner({})
    result = _validate(runtime, resolver, adapter, runner, run="route-gap")
    assert result.state is not None
    gap = result.state.gap_refs[-1]
    assert gap["type"] == "context_gap"
    assert gap["origin_stage_instance_ref"] == before.current_applicable_stage_instance(
        "implementation", "A"
    ).id
    assert gap["affected_scope_refs"] == ["A"]
    design_a = result.state.current_applicable_stage_instance("implementation-design", "A")
    assert design_a.visit == 2
    assert design_a.supersedes_stage_instance_ref == old_design_a.id
    assert result.state.current_applicable_stage_instance("implementation-design", "B") == old_design_b
    assert result.state.current_applicable_stage_instance("implementation", "B") == old_implementation_b
    transition = runtime.catalog.lifecycle.transition_for("implementation", "context_gap")
    use = next(
        item for item in result.state.transition_uses
        if item["transition_definition_id"] == transition.identity
    )
    assert use["count"] == 1
    assert runner.calls == []
    resumed = _advance(
        runtime,
        resolver,
        SequenceExecutor([_iuc_result("A")]),
        "redesign-a",
    )
    assert resumed.state is not None
    implementation_a = resumed.state.current_applicable_stage_instance(
        "implementation", "A"
    )
    assert implementation_a.visit == 2
    assert implementation_a.supersedes_stage_instance_ref == before.current_applicable_stage_instance(
        "implementation", "A"
    ).id
    assert resumed.state.current_applicable_stage_instance(
        "implementation", "B"
    ) == old_implementation_b


def test_recovery_finishes_persisted_acceptance_without_rerunning_validator(
    tmp_path, monkeypatch
):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    original_append = DemandRepository.append
    crashed = False

    def crash_before_approval(self, *args, **kwargs):
        nonlocal crashed
        if kwargs.get("event_type") == "artifact.approved" and not crashed:
            crashed = True
            raise RuntimeError("simulated acceptance crash")
        return original_append(self, *args, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_before_approval)
    with pytest.raises(RuntimeError, match="acceptance crash"):
        _validate(runtime, resolver, adapter, runner, run="crash-after-gate")
    calls = len(runner.calls)
    monkeypatch.setattr(DemandRepository, "append", original_append)
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    recovered = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="recover-acceptance",
        executor=_fake(), binding_availability={}, context_resolver=resolver,
        stage_instance_id=stage.id,
    )
    assert recovered.state is not None
    assert len(runner.calls) == calls
    assert recovered.state.current_applicable_stage_instance(
        "implementation", "A"
    ).status == "completed"


def test_recovery_reuses_governed_validation_execution_before_result_fact(
    tmp_path, monkeypatch
):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    original_append = DemandRepository.append
    crashed = False

    def crash_before_validation_fact(self, *args, **kwargs):
        nonlocal crashed
        if kwargs.get("event_type") == "configured-validation.recorded" and not crashed:
            crashed = True
            raise RuntimeError("simulated validation-fact crash")
        return original_append(self, *args, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_before_validation_fact)
    with pytest.raises(RuntimeError, match="validation-fact crash"):
        _validate(runtime, resolver, adapter, runner, run="crash-after-validation")
    assert [item.capability for item in runner.calls] == ["unit-tests"]
    monkeypatch.setattr(DemandRepository, "append", original_append)
    recovered = _validate(
        runtime, resolver, adapter, runner, run="recover-validation-execution"
    )
    assert recovered.state is not None
    assert [item.capability for item in runner.calls] == [
        "unit-tests",
        "integration-tests",
    ]
    assert recovered.state.current_applicable_stage_instance(
        "implementation", "A"
    ).status == "completed"


def test_recovery_reuses_governed_rejection_of_fabricated_evidence(
    tmp_path, monkeypatch
):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _FabricatedEvidenceRunner()
    original_append = DemandRepository.append
    crashed = False

    def crash_before_validation_fact(self, *args, **kwargs):
        nonlocal crashed
        if kwargs.get("event_type") == "configured-validation.recorded" and not crashed:
            crashed = True
            raise RuntimeError("simulated rejected-validation-fact crash")
        return original_append(self, *args, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_before_validation_fact)
    with pytest.raises(RuntimeError, match="rejected-validation-fact crash"):
        _validate(runtime, resolver, adapter, runner, run="crash-after-rejection")
    assert [item.capability for item in runner.calls] == ["unit-tests"]

    monkeypatch.setattr(DemandRepository, "append", original_append)
    recovered = _validate(runtime, resolver, adapter, runner, run="recover-rejection")
    assert recovered.state is not None
    assert [item.capability for item in runner.calls] == [
        "unit-tests",
        "integration-tests",
    ]
    stage = recovered.state.current_applicable_stage_instance("implementation", "A")
    assert stage.status == "blocked"
    validations = tuple(
        item
        for item in recovered.state.configured_validation_refs
        if item["stage_instance_id"] == stage.id
    )
    assert validations
    assert all(item["reason"] == "validation_evidence_invalid" for item in validations)
    assert all("fake-ref" not in item["evidence_refs"] for item in validations)


def test_not_applicable_precedes_availability_and_executes_nothing(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    _run(runtime, resolver, adapter, _fake())
    runner = _Runner({"unit-tests": "PASS"})
    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    result = runtime.advance(
        demand=_demand(), sources=(_source(),), run_id="not-applicable",
        executor=_fake(), binding_availability={}, context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(adapter, ("**",), ("component/a/**",)),
        validation_runners={},
        validation_applicability={"unit-tests": False, "integration-tests": False},
    )
    assert result.state is not None
    assert {item["outcome"] for item in result.state.configured_validation_refs} == {
        "NOT_APPLICABLE"
    }
    assert all(
        item["availability"] == "not_evaluated"
        for item in result.state.configured_validation_refs
    )
    assert runner.calls == []


def test_failure_requests_bounded_same_stage_corrections(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    initial_fake = _fake()
    runner = _Runner({"unit-tests": "FAIL", "integration-tests": "PASS"})
    _run(runtime, resolver, adapter, initial_fake)
    first = _validate(runtime, resolver, adapter, runner, run="fail-1")
    assert first.state is not None
    stage = first.state.current_applicable_stage_instance("implementation", "A")
    assert stage.status == "ready"
    assert not any(item.stage_instance_id == stage.id for item in first.state.stage_outcomes)

    correction_one = _fake(path="component/a/correction-one.py")
    _run(runtime, resolver, adapter, correction_one, run="correction-1")
    _validate(runtime, resolver, adapter, runner, run="fail-2")
    correction_two = _fake(path="component/a/correction-two.py")
    _run(runtime, resolver, adapter, correction_two, run="correction-2")
    third = _validate(runtime, resolver, adapter, runner, run="fail-3")
    assert third.state is not None
    assert third.state.current_applicable_stage_instance(
        "implementation", "A"
    ).status == "blocked"
    assert any(
        event.type == "stage.blocked"
        and event.stage_instance_id == stage.id
        and event.payload.get("reason") == "correction_limit_exceeded"
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
    )
    forbidden = _fake(path="component/a/forbidden.py")
    blocked = _run(runtime, resolver, adapter, forbidden, run="forbidden-correction-3")
    assert blocked.state is not None
    assert forbidden.calls == 0
    assert blocked.state.current_applicable_stage_instance("implementation", "A").status == "blocked"
    correction = next(
        item for item in blocked.state.correction_attempts
        if item["stage_instance_id"] == stage.id
    )
    assert correction["count"] == 2


def test_current_join_releases_exactly_one_qa_and_replay_has_no_effects(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    runner = _Runner({"unit-tests": "PASS", "integration-tests": "PASS"})
    _run(runtime, resolver, adapter, _fake("A"), unit="A")
    first = _validate(runtime, resolver, adapter, runner, unit="A", run="validate-a")
    assert first.state is not None
    assert not any(item.stage_id == "quality-assurance" for item in first.state.stage_instances)
    _run(runtime, resolver, adapter, _fake("B"), unit="B", run="mutable-b")
    second = _validate(runtime, resolver, adapter, runner, unit="B", run="validate-b")
    assert second.state is not None
    qa = [item for item in second.state.stage_instances if item.stage_id == "quality-assurance"]
    assert len(qa) == 1 and qa[0].status == "ready"

    calls = len(runner.calls)
    repository = DemandRepository(tmp_path, _demand().id)
    replayed = repository.replay()
    assert replayed == repository.current()
    assert len(runner.calls) == calls
    canonical = to_canonical_demand_state(
        replayed, last_event_sequence=replayed.event_sequence
    )
    validate_canonical_contract(
        "canonical-demand-state.schema.json", canonical, version=7
    )
    assert from_canonical_demand_state(canonical) == replayed
    assert read_canonical_demand_state(canonical) == canonical
