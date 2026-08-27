from __future__ import annotations

import inspect
from dataclasses import dataclass, fields
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.context.resolution import (
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextNeedPlanningInput,
    ContextNeedPlanningSignal,
    ContextNeedSatisfactionRequirements,
    ContextNeedScope,
    ContextQuery,
    QueryPlanningStrategySelection,
)
from agentsorch.context.query.planning import QueryPlanningReport, QuerySignal
from agentsorch.contracts import ExecutionResult
from agentsorch.execution import inference as inference_contracts
from agentsorch.execution.adapters import (
    CoderInvocation,
    CodexCliAdapter,
    MechanicalInvocation,
    _run_process,
)
from agentsorch.execution.inference import (
    InferenceAuditFacts,
    InferencePermissionBounds,
    InferenceRequest,
    InferenceResult,
    InferenceValidationOutcome,
)
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.configured import ContextNeed
from agentsorch.models import CoderDefinition, PlanStep


def _planning_input() -> ContextNeedPlanningInput:
    return ContextNeedPlanningInput(
        subject="checkout authorization",
        question="Where is authorization enforced for checkout commands?",
        scope=ContextNeedScope(
            scope_ref="stage:implementation-design",
            repository_refs=("current",),
            path_refs=("src/checkout",),
        ),
        satisfaction=ContextNeedSatisfactionRequirements(
            minimum_relevant=2,
            target=3,
            priority=90,
            min_alignment_score=0.7,
            required_capabilities=("semantic", "reference"),
        ),
        signals=(
            ContextNeedPlanningSignal(
                value="checkout authorization",
                kind="subject",
                origin="requested",
                source_ref="demand:demand-1",
            ),
            ContextNeedPlanningSignal(
                value="src/checkout/policy.py",
                kind="reference",
                origin="observed",
                source_ref="evidence:evidence-1",
            ),
            ContextNeedPlanningSignal(
                value="authorization policy",
                kind="semantic",
                origin="inferred",
                source_ref="planner:deterministic",
            ),
        ),
    )


def _v3_need() -> ContextNeed:
    return ContextNeed(
        id="need-1",
        demand_id="demand-1",
        lifecycle_instance_id="lifecycle-1",
        stage_instance_id="stage-1",
        kind="architecture",
        requirement="required",
        schema_version=3,
        planning_input=_planning_input(),
        derivation={"owner": "lifecycle-context-foundation"},
        provenance={"derived_from": "governed-stage-input"},
    )


def test_context_need_v3_semantic_planning_input_round_trips_losslessly() -> None:
    need = _v3_need()

    mapping = need.to_mapping()
    validate_canonical_contract("context-need.schema.json", mapping, version=3)
    restored = ContextNeed.from_mapping(mapping)

    assert restored == need
    assert restored.to_mapping() == mapping
    assert restored.planning_input == _planning_input()
    requirement = restored.resolution_requirement()
    assert requirement.planning_input is restored.planning_input
    assert requirement.resolution_requirement is not None
    assert requirement.resolution_requirement.minimum_relevant == 2
    assert requirement.resolution_requirement.target == 3
    assert requirement.resolution_requirement.priority == 90
    assert requirement.resolution_requirement.min_alignment_score == pytest.approx(0.7)


def test_context_need_signal_provenance_does_not_collapse() -> None:
    restored = ContextNeed.from_mapping(_v3_need().to_mapping())

    assert restored.planning_input is not None
    assert tuple(signal.origin for signal in restored.planning_input.signals) == (
        "requested",
        "observed",
        "inferred",
    )
    assert tuple(signal.source_ref for signal in restored.planning_input.signals) == (
        "demand:demand-1",
        "evidence:evidence-1",
        "planner:deterministic",
    )


def test_context_need_v2_remains_lossless_and_v3_semantics_are_not_invented() -> None:
    previous = {
        "schema_version": 2,
        "id": "need-v2",
        "demand_id": "demand-1",
        "lifecycle_instance_id": "lifecycle-1",
        "stage_instance_id": "stage-1",
        "kind": "architecture",
        "requirement": "required",
        "status": "pending",
        "evidence_refs": [],
        "derivation": {"subject": "opaque-is-not-upcastable"},
        "provenance": {"question": "opaque-is-not-upcastable"},
    }

    restored = ContextNeed.from_mapping(previous)

    assert restored.schema_version == 2
    assert restored.planning_input is None
    assert restored.to_mapping() == previous
    validate_canonical_contract("context-need.schema.json", previous, version=2)
    with pytest.raises(ValueError, match="v3 requires typed planning_input"):
        ContextNeed.from_mapping({**previous, "schema_version": 3})
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-need.schema.json", _v3_need().to_mapping(), version=2
        )


def test_context_need_planning_input_is_not_context_query_or_demand_derivation() -> None:
    need = _v3_need()
    requirement = need.resolution_requirement()

    assert isinstance(requirement.planning_input, ContextNeedPlanningInput)
    assert not isinstance(requirement.planning_input, ContextQuery)
    assert "exact_terms" not in need.to_mapping()["planning_input"]
    assert tuple(inspect.signature(ContextNeed.resolution_requirement).parameters) == (
        "self",
        "scope_ref",
    )
    assert requirement.planning_input == need.planning_input
    assert need.derivation == {"owner": "lifecycle-context-foundation"}


def test_accepted_context_query_plan_and_strategy_round_trip_without_origin_collapse() -> None:
    plan = ContextQueryPlan(
        id="query-plan-1",
        context_need_ref="need-1",
        strategy=QueryPlanningStrategySelection(
            requested="hybrid",
            selected="internal_inference",
            reason="explicit caller policy",
            deterministic_fallback_allowed=True,
        ),
        query=ContextQuery(
            exact_terms=("CHECKOUT-42",),
            semantic_terms=("authorization policy",),
            signals=(
                QuerySignal(
                    value="CHECKOUT-42",
                    type="exact",
                    classification="exact_identifier",
                    priority=100,
                    weight=1.0,
                    origin="requested",
                    source="context-need:need-1",
                    section="subject",
                    protected=True,
                    required=True,
                ),
                QuerySignal(
                    value="authorization policy",
                    type="semantic",
                    classification="semantic_phrase",
                    priority=70,
                    weight=0.7,
                    origin="inferred",
                    source="inference-result:result-1",
                    section="proposal",
                    derived_from="CHECKOUT-42",
                ),
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=("context-need:need-1",),
            inference_request_ref="inference-request:request-1",
            inference_result_ref="inference-result:result-1",
            validation_ref="inference-validation:validation-1",
        ),
        input_digest="sha256:input",
    )

    mapping = plan.to_mapping()
    validate_canonical_contract("context-query-plan.schema.json", mapping, version=1)
    restored = ContextQueryPlan.from_mapping(mapping)

    assert restored == plan
    assert restored.to_mapping() == mapping
    assert tuple(signal.origin for signal in restored.query.signals) == (
        "requested",
        "inferred",
    )
    assert restored.strategy.selected == "internal_inference"

    with pytest.raises(ValueError, match="transient planning report"):
        ContextQueryPlan(
            id="lossy-plan",
            context_need_ref="need-1",
            strategy=plan.strategy,
            query=ContextQuery(
                planning=QueryPlanningReport(schema_version=1, limit=1, considered=())
            ),
            provenance=plan.provenance,
            input_digest="sha256:input",
        )

    without_version = {key: value for key, value in mapping.items() if key != "schema_version"}
    with pytest.raises(ValueError, match="unsupported ContextQueryPlan schema_version"):
        ContextQueryPlan.from_mapping(without_version)


def test_existing_plan_step_to_coder_invocation_uses_mechanical_seam(
    tmp_path: Path,
) -> None:
    definition = CoderDefinition(
        id="codex",
        adapter="codex-cli",
        command="codex",
    )
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1_000,
        sandbox="read-only",
        timeout_seconds=30,
    )

    invocation = CodexCliAdapter().build_invocation(
        definition,
        step,
        prompt="bounded prompt",
        workspace=tmp_path,
    )

    assert isinstance(invocation, CoderInvocation)
    assert isinstance(invocation, MechanicalInvocation)
    assert invocation.executor == step.executor
    assert invocation.timeout_seconds == step.timeout_seconds
    assert inspect.signature(CodexCliAdapter.build_invocation).parameters["step"].annotation in {
        "PlanStep",
        PlanStep,
    }


@dataclass(frozen=True)
class _InferenceMechanicalInvocation:
    executor: str
    adapter: str
    argv: tuple[str, ...]
    stdin: str
    workspace: Path
    timeout_seconds: int
    environment: dict[str, str]
    cancel_file: Path | None = None


def test_mechanical_seam_is_structural_and_has_no_lifecycle_authority(
    tmp_path: Path,
) -> None:
    invocation = _InferenceMechanicalInvocation(
        executor="configured-executor",
        adapter="explicitly-compatible-adapter",
        argv=("executor", "--structured"),
        stdin="bounded input",
        workspace=tmp_path,
        timeout_seconds=10,
        environment={},
    )

    assert isinstance(invocation, MechanicalInvocation)
    assert inspect.signature(_run_process).parameters["invocation"].annotation in {
        "MechanicalInvocation",
        MechanicalInvocation,
    }
    assert {
        name
        for name, value in vars(MechanicalInvocation).items()
        if isinstance(value, property)
    } == {
        "argv",
        "stdin",
        "workspace",
        "timeout_seconds",
        "environment",
        "cancel_file",
    }
    assert set(MechanicalInvocation.__annotations__).isdisjoint(
        {
            "plan_step",
            "stage_outcome",
            "transition",
            "gate_evaluation",
            "artifact_approval",
            "requirement_satisfaction",
        }
    )


def test_inference_request_and_result_are_versioned_and_not_lifecycle_contracts() -> None:
    request = InferenceRequest(
        id="inference-request-1",
        purpose="context-query-planning",
        caller="context-query-planner",
        output_schema_id="context-query-plan-proposal",
        output_schema_version=1,
        max_output_bytes=16_384,
        timeout_seconds=20,
        max_attempts=1,
        input_refs=("context-need:need-1",),
        bounded_inputs={"context_need": _v3_need().to_mapping()},
        demand_ref="demand-1",
        run_ref="run-1",
        context_need_ref="need-1",
        correlation_ref="context-resolution-1",
        executor_ref="configured-executor",
        model="configured-model",
        permissions=InferencePermissionBounds(),
    )
    result = InferenceResult(
        request_id=request.id,
        execution_id="execution-1",
        status="succeeded",
        output_schema_id=request.output_schema_id,
        output_schema_version=request.output_schema_version,
        payload={"signals": []},
        executor_ref="configured-executor",
        model="configured-model",
        result_digest="sha256:result",
    )

    assert InferenceRequest.from_mapping(request.to_mapping()) == request
    assert InferenceResult.from_mapping(result.to_mapping()) == result
    validate_canonical_contract(
        "inference-request.schema.json", request.to_mapping(), version=1
    )
    validate_canonical_contract(
        "inference-result.schema.json", result.to_mapping(), version=1
    )
    assert request.schema_version == 1
    assert result.schema_version == 1
    assert request.permissions.requested == ()
    assert set(request.permissions.denied) == {
        "workspace_read",
        "workspace_write",
        "shell",
        "direct_web_tools",
        "external_directories",
        "plugins",
        "mcp",
        "persistent_sessions",
        "subagents",
    }
    assert not isinstance(request, PlanStep)
    assert not isinstance(result, ExecutionResult)
    assert {"stdout", "stderr", "final_message"}.isdisjoint(result.to_mapping())
    assert {
        "stage_outcome",
        "transition",
        "gate_evaluation",
        "artifact_approval",
        "effective_permissions",
    }.isdisjoint(request.to_mapping())


def test_validation_and_audit_fact_contracts_round_trip_without_event_authority() -> None:
    outcome = InferenceValidationOutcome(
        request_id="inference-request-1",
        execution_id="execution-1",
        result_digest="sha256:result",
        parse="passed",
        schema="passed",
        policy="passed",
        provenance="passed",
        accepted=True,
    )
    facts = InferenceAuditFacts(
        request_id=outcome.request_id,
        execution_id=outcome.execution_id,
        receipt_ref="receipt-1",
        request_digest="sha256:request",
        effective_config_digest="sha256:config",
        result_digest=outcome.result_digest,
        validation=outcome,
        accepted_proposal_ref="proposal-1",
        attempt=1,
        fallback="not_used",
    )

    assert InferenceValidationOutcome.from_mapping(outcome.to_mapping()) == outcome
    assert InferenceAuditFacts.from_mapping(facts.to_mapping()) == facts
    validate_canonical_contract(
        "inference-validation-outcome.schema.json", outcome.to_mapping(), version=1
    )
    validate_canonical_contract(
        "inference-audit-facts.schema.json", facts.to_mapping(), version=1
    )
    assert facts.schema_version == 1
    assert {item.name for item in fields(InferenceAuditFacts)}.isdisjoint(
        {"event_stream", "scheduler", "aggregate", "stage_outcome", "transition"}
    )
    module_source = inspect.getsource(inference_contracts)
    assert "PlanStep" not in module_source
    assert "EventStore" not in module_source
    assert "subprocess" not in module_source


def test_validation_outcome_fails_closed_when_acceptance_disagrees() -> None:
    with pytest.raises(ValueError, match="accepted requires every validation to pass"):
        InferenceValidationOutcome(
            request_id="inference-request-1",
            execution_id="execution-1",
            result_digest="sha256:result",
            parse="passed",
            schema="failed",
            policy="passed",
            provenance="passed",
            accepted=True,
        )

    request_mapping = InferenceRequest(
        id="request",
        purpose="contract-test",
        caller="test",
        output_schema_id="proposal",
        output_schema_version=1,
        max_output_bytes=1,
        timeout_seconds=1,
        max_attempts=1,
    ).to_mapping()
    request_mapping.pop("schema_version")
    with pytest.raises(ValueError, match="unsupported InferenceRequest schema_version"):
        InferenceRequest.from_mapping(request_mapping)

    request_mapping["schema_version"] = 1
    request_mapping["permissions"] = {"requested": []}
    with pytest.raises(ValueError, match="requires requested and denied"):
        InferenceRequest.from_mapping(request_mapping)
