"""Governed post-proposal validation and acceptance for mutable implementation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from agentsorch.contracts import content_checksum, stable_id
from agentsorch.execution.mutable import MutableSourceRequest
from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    ConfiguredValidationResult,
    GateEvaluation,
    ResultCompatibility,
    StageInstance,
    StageOutcome,
    ValidationReport,
)
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository
from agentsorch.lifecycle.governance_recovery import accepted_result_for_execution

if TYPE_CHECKING:
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime


def _mapping(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, Mapping) else {}


def _strings(value: object) -> tuple[str, ...]:
    return tuple(str(item) for item in value) if isinstance(value, (list, tuple)) else ()


@dataclass(frozen=True)
class ValidationExecutionRequest:
    """Immutable input given to one configured validation runner."""

    capability: str
    binding_ref: str
    stage_instance_id: str
    scope_ref: str
    artifact: ArtifactCandidate
    source_revision: str


@dataclass(frozen=True)
class ValidationExecutionReceipt:
    """Structured runner receipt; free-form executor claims are never consumed."""

    outcome: str
    evidence_refs: tuple[str, ...]
    reason: str = ""
    limitation: str = ""

    def __post_init__(self) -> None:
        if self.outcome not in {"PASS", "FAIL"}:
            raise ValueError("validation runners may return only PASS or FAIL")
        if not self.evidence_refs:
            raise ValueError("validation execution requires verifiable evidence refs")


class ConfiguredValidationRunner(Protocol):
    """Executor-independent boundary for one configured validation capability."""

    def execute(self, request: ValidationExecutionRequest) -> ValidationExecutionReceipt:
        """Execute one validation and return structured evidence."""
        ...


def _current_proposal(
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    output_refs: tuple[str, ...],
) -> ArtifactCandidate | None:
    output_contracts = {
        (identifier, int(version))
        for ref in output_refs
        for identifier, separator, version in (ref.rpartition("@"),)
        if separator and version.isdecimal()
    }
    refs = tuple(
        item
        for item in state.artifact_refs
        if item.get("stage_instance_id") == stage.id
        and (str(item.get("contract_id")), int(str(item.get("contract_version", 0))))
        in output_contracts
        and item.get("status") != "superseded"
    )
    if len(refs) != 1:
        return None
    wanted = str(refs[0]["id"])
    return next(
        (
            ArtifactCandidate.from_mapping(_mapping(event.payload.get("artifact")))
            for event in repository.events.read_all()
            if event.type == "artifact.proposed"
            and isinstance(event.payload.get("artifact"), Mapping)
            and _mapping(event.payload.get("artifact")).get("id") == wanted
        ),
        None,
    )


def _compatibility(
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    source_request: MutableSourceRequest,
) -> ResultCompatibility:
    definition = runtime.catalog.lifecycle.stage(stage.stage_id)
    policy = runtime.catalog.policy(definition.execution_policy_ref)
    current_inputs = runtime._governed_input_artifact_refs(
        repository, state, definition, stage
    )
    current_view = next(
        (
            item
            for item in reversed(state.context_view_refs)
            if item.get("stage_instance_ref") == stage.id
        ),
        {},
    )
    proposal_inputs = _strings(candidate.provenance.get("input_artifact_refs", []))
    relevant_inputs: dict[str, object] = {
        "envelope_checksum": str(candidate.provenance.get("envelope_checksum", "")),
        "scope_ref": stage.scope_ref,
        "proposal_input_artifact_refs": list(proposal_inputs),
        "current_input_artifact_refs": list(current_inputs),
        "proposal_context_checksum": str(
            candidate.provenance.get("context_view_checksum", "")
        ),
        "current_context_checksum": str(current_view.get("checksum", "")),
        "proposal_policy_checksum": str(
            candidate.provenance.get("effective_policy_checksum", "")
        ),
        "current_policy_checksum": content_checksum(policy.to_mapping()),
        "proposal_source_revision": str(
            candidate.provenance.get("result_revision", "")
        ),
        "current_source_revision": source_request.adapter.revision,
        "artifact_revision": candidate.artifact_revision,
    }
    stale_reasons: list[str] = []
    revalidation_reasons: list[str] = []
    if not runtime.is_stage_instance_applicable(repository, state, stage, definition):
        stale_reasons.append("stage_not_current_applicable")
    if candidate.payload.get("unit_ref") != stage.scope_ref:
        stale_reasons.append("scope_changed")
    if set(proposal_inputs) != set(current_inputs):
        stale_reasons.append("input_artifact_set_changed")
    for proposal_key, current_key, reason in (
        ("proposal_context_checksum", "current_context_checksum", "context_changed"),
        ("proposal_policy_checksum", "current_policy_checksum", "policy_changed"),
        ("proposal_source_revision", "current_source_revision", "source_revision_changed"),
    ):
        if relevant_inputs[proposal_key] != relevant_inputs[current_key]:
            revalidation_reasons.append(reason)
    outcome = (
        "stale"
        if stale_reasons
        else "requires_revalidation"
        if revalidation_reasons
        else "compatible"
    )
    return ResultCompatibility.create(
        stage_instance_id=stage.id,
        artifact_id=candidate.id,
        outcome=outcome,
        relevant_inputs=relevant_inputs,
        reason_codes=tuple(stale_reasons + revalidation_reasons),
    )


def _record_validation(
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    result: ConfiguredValidationResult,
    run_id: str,
) -> CanonicalDemandState:
    return repository.append(
        event_type="configured-validation.recorded",
        payload={"configured_validation": result.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=result.execution_ref or None,
        causation_id=result.artifact_id,
    )


def _route_governed_context_gap(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    run_id: str,
) -> CanonicalDemandState | None:
    """Route a structured, governed context gap or return ``None`` when absent."""
    execution_event = next(
        (
            event
            for event in reversed(repository.events.read_all())
            if event.type == "execution.recorded"
            and event.execution_id == candidate.execution_id
            and event.stage_instance_id == stage.id
        ),
        None,
    )
    if execution_event is None:
        return None
    accepted = accepted_result_for_execution(execution_event)
    if accepted is None or not accepted.outputs.get("gap_candidates"):
        return None
    definition = runtime.catalog.lifecycle.stage(stage.stage_id)
    state, gaps = runtime._record_gap_candidates(
        repository, state, stage, definition, accepted, run_id
    )
    scoped_gaps = tuple(
        gap for gap in gaps if gap.origin_stage_instance_ref == stage.id
    )
    if not scoped_gaps:
        return None
    from agentsorch.lifecycle.configured import ContextNeed

    needs = tuple(
        ContextNeed.from_mapping(item)
        for item in state.context_need_refs
        if item.get("stage_instance_id") == stage.id
    )
    state, evaluations = runtime._evaluate_stage_gates(
        repository,
        state,
        stage,
        definition,
        (candidate,),
        runtime._validation_reports(state),
        needs,
        (),
        (),
        run_id,
        gate_refs=definition.outcome_gate_refs.get("context_gap", ()),
        gaps=scoped_gaps,
    )
    if not evaluations or any(item.outcome != "PASS" for item in evaluations):
        return repository.append(
            event_type="stage.blocked",
            payload={"stage_instance_id": stage.id, "reason": "context_gap_not_valid"},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=scoped_gaps[0].id,
        )
    transition = runtime.catalog.lifecycle.transition_for(stage.stage_id, "context_gap")
    used = runtime._transition_use_count(state, transition.identity)
    if transition.max_uses is not None and used >= transition.max_uses:
        return repository.append(
            event_type="stage.blocked",
            payload={
                "stage_instance_id": stage.id,
                "reason": "lifecycle_loop_limit_exceeded",
            },
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=evaluations[0].id,
        )
    outcome = StageOutcome.create(stage.id, "context_gap")
    state = repository.append(
        event_type="stage.outcome.recorded",
        payload={"stage_outcome": outcome.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=candidate.execution_id,
        causation_id=evaluations[0].id,
    )
    return runtime._apply_recorded_outcome_transition(
        repository=repository,
        state=state,
        stage=state.stage(stage.id),
        outcome=outcome,
        governing_gates=evaluations,
        run_id=run_id,
        execution_id=candidate.execution_id,
    )


def accept_mutable_proposal(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    run_id: str,
    source_request: MutableSourceRequest,
    binding_availability: Mapping[str, bool],
    validation_runners: Mapping[str, ConfiguredValidationRunner],
    validation_applicability: Mapping[str, bool],
) -> CanonicalDemandState:
    """Validate and govern one current implementation proposal idempotently."""
    definition = runtime.catalog.lifecycle.stage(stage.stage_id)
    candidate = _current_proposal(repository, state, stage, definition.outputs)
    if candidate is None:
        return state
    gap_state = _route_governed_context_gap(
        runtime,
        repository=repository,
        state=state,
        stage=stage,
        candidate=candidate,
        run_id=run_id,
    )
    if gap_state is not None:
        return gap_state
    policy = runtime.catalog.policy(definition.execution_policy_ref)
    contract = runtime.catalog.contract(
        f"{candidate.contract_id}@{candidate.contract_version}"
    )
    structural = ValidationReport.for_candidate(candidate, contract)
    if not any(item.get("id") == structural.id for item in state.validation_refs):
        state = repository.append(
            event_type="artifact.validated",
            payload={"validation": structural.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=candidate.execution_id,
            causation_id=candidate.id,
        )

    compatibility = _compatibility(
        runtime, repository, state, stage, candidate, source_request
    )
    if not any(item.get("id") == compatibility.id for item in state.result_compatibility_refs):
        state = repository.append(
            event_type="result.compatibility.recorded",
            payload={"result_compatibility": compatibility.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=candidate.execution_id,
            causation_id=candidate.id,
        )

    existing = {
        str(item.get("capability")): ConfiguredValidationResult.from_mapping(item)
        for item in state.configured_validation_refs
        if item.get("artifact_id") == candidate.id
    }
    results: list[ConfiguredValidationResult] = []
    for requirement in policy.validations:
        capability = str(requirement.get("capability", ""))
        requirement_kind = str(requirement.get("requirement", ""))
        prior = existing.get(capability)
        if prior is not None:
            results.append(prior)
            continue
        eligible = tuple(
            binding_ref
            for binding_ref in policy.eligible_binding_refs
            if not runtime.catalog.binding(binding_ref).allowed_scopes
            or "implementation-unit" in runtime.catalog.binding(binding_ref).allowed_scopes
        )
        availability_evidence = tuple(
            {
                "binding_ref": binding_ref,
                "capability_supported": capability
                in runtime.catalog.binding(binding_ref).capabilities,
                "binding_available": (
                    binding_availability.get(binding_ref, False)
                    if validation_applicability.get(capability, True)
                    else "not_evaluated"
                ),
                "runner_available": (
                    binding_ref in validation_runners
                    if validation_applicability.get(capability, True)
                    else "not_evaluated"
                ),
                "availability": (
                    "not_evaluated"
                    if not validation_applicability.get(capability, True)
                    else "available"
                    if binding_availability.get(binding_ref, False)
                    and capability in runtime.catalog.binding(binding_ref).capabilities
                    and binding_ref in validation_runners
                    else "unavailable"
                ),
            }
            for binding_ref in eligible
        )
        if not validation_applicability.get(capability, True):
            result = ConfiguredValidationResult.create(
                stage_instance_id=stage.id,
                artifact_id=candidate.id,
                policy_ref=policy.id,
                capability=capability,
                requirement=requirement_kind,
                applicability="not_applicable",
                availability="not_evaluated",
                eligible_binding_refs=eligible,
                available_binding_refs=(),
                availability_evidence=availability_evidence,
                outcome="NOT_APPLICABLE",
                reason="validation_not_applicable",
            )
        else:
            available = tuple(
                binding_ref
                for binding_ref in eligible
                if binding_availability.get(binding_ref, False)
                and capability in runtime.catalog.binding(binding_ref).capabilities
                and binding_ref in validation_runners
            )
            if not available:
                result = ConfiguredValidationResult.create(
                    stage_instance_id=stage.id,
                    artifact_id=candidate.id,
                    policy_ref=policy.id,
                    capability=capability,
                    requirement=requirement_kind,
                    applicability="applicable",
                    availability="unavailable",
                    eligible_binding_refs=eligible,
                    available_binding_refs=(),
                    availability_evidence=availability_evidence,
                    outcome="UNAVAILABLE",
                    limitation=f"{capability} unavailable",
                    reason="no_eligible_available_binding",
                )
            else:
                binding_ref = available[0]
                execution_ref = stable_id(
                    "validation-execution",
                    {
                        "artifact_id": candidate.id,
                        "capability": capability,
                        "binding_ref": binding_ref,
                    },
                )
                receipt = validation_runners[binding_ref].execute(
                    ValidationExecutionRequest(
                        capability=capability,
                        binding_ref=binding_ref,
                        stage_instance_id=stage.id,
                        scope_ref=stage.scope_ref,
                        artifact=candidate,
                        source_revision=source_request.adapter.revision,
                    )
                )
                result = ConfiguredValidationResult.create(
                    stage_instance_id=stage.id,
                    artifact_id=candidate.id,
                    policy_ref=policy.id,
                    capability=capability,
                    requirement=requirement_kind,
                    applicability="applicable",
                    availability="available",
                    eligible_binding_refs=eligible,
                    available_binding_refs=available,
                    availability_evidence=availability_evidence,
                    selected_binding_ref=binding_ref,
                    execution_ref=execution_ref,
                    outcome=receipt.outcome,
                    evidence_refs=receipt.evidence_refs,
                    limitation=receipt.limitation,
                    reason=receipt.reason,
                )
        state = _record_validation(
            repository=repository,
            state=state,
            stage=stage,
            result=result,
            run_id=run_id,
        )
        results.append(result)

    required_unavailable = any(
        item.requirement == "required" and item.outcome == "UNAVAILABLE"
        for item in results
    )
    failed = any(item.outcome == "FAIL" for item in results)
    compatible = compatibility.outcome == "compatible"
    outcome = (
        "BLOCKED"
        if required_unavailable or not compatible or not structural.valid
        else "NEEDS_REVISION"
        if failed
        else "PASS"
    )
    reasons = tuple(
        [*compatibility.reason_codes]
        + [
            f"validation_{item.outcome.lower()}:{item.capability}"
            for item in results
            if item.outcome in {"FAIL", "UNAVAILABLE"}
        ]
        + ([] if structural.valid else ["implementation_result_invalid"])
    )
    gate = GateEvaluation.create(
        gate=runtime.catalog.gate(definition.completion_gate_refs[0]),
        stage_instance_id=stage.id,
        artifact_id=candidate.id,
        validation=structural,
        outcome=outcome,
        reasons=reasons,
        evaluated_input_refs=(
            candidate.id,
            structural.id,
            compatibility.id,
            *(item.id for item in results),
        ),
        diagnostics=tuple(
            {
                "configured_validation_ref": item.id,
                "capability": item.capability,
                "outcome": item.outcome,
                "scope_ref": stage.scope_ref,
            }
            for item in results
        ),
    )
    if not any(item.id == gate.id for item in state.gate_evaluations):
        state = repository.append(
            event_type="gate.evaluated",
            payload={"gate_evaluation": gate.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=candidate.execution_id,
            causation_id=compatibility.id,
        )
    if gate.outcome == "NEEDS_REVISION":
        return repository.append(
            event_type="stage.ready",
            payload={"stage_instance_id": stage.id, "reason": "gate_needs_revision"},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=gate.id,
        )
    if gate.outcome != "PASS":
        return repository.append(
            event_type="stage.blocked",
            payload={"stage_instance_id": stage.id, "reason": "implementation_gate_blocked"},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=gate.id,
        )
    state = repository.append(
        event_type="artifact.approved",
        payload={"artifact_id": candidate.id},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=candidate.execution_id,
        causation_id=gate.id,
    )
    stage_outcome = StageOutcome.create(stage.id, "completed")
    state = repository.append(
        event_type="stage.outcome.recorded",
        payload={"stage_outcome": stage_outcome.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=candidate.execution_id,
        causation_id=gate.id,
    )
    if definition.join == "all" and not runtime._current_join_satisfied(
        repository, state, definition
    ):
        return state
    return runtime._apply_recorded_outcome_transition(
        repository=repository,
        state=state,
        stage=state.stage(stage.id),
        outcome=stage_outcome,
        governing_gates=(gate,),
        run_id=run_id,
        execution_id=candidate.execution_id,
    )


def reconcile_recorded_mutable_validation(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    run_id: str,
) -> tuple[CanonicalDemandState, bool]:
    """Finish acceptance from persisted validation facts without external effects."""
    definition = runtime.catalog.lifecycle.stage(stage.stage_id)
    candidate = _current_proposal(repository, state, stage, definition.outputs)
    if candidate is None:
        return state, False
    gate = next(
        (
            item
            for item in reversed(state.gate_evaluations)
            if item.stage_instance_id == stage.id
            and item.gate_id in definition.completion_gate_refs
            and item.artifact_id == candidate.id
        ),
        None,
    )
    if gate is None:
        return state, False
    if gate.outcome == "NEEDS_REVISION":
        return (
            repository.append(
                event_type="stage.ready",
                payload={"stage_instance_id": stage.id, "reason": "gate_needs_revision"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=gate.id,
            ),
            True,
        )
    if gate.outcome != "PASS":
        return (
            repository.append(
                event_type="stage.blocked",
                payload={"stage_instance_id": stage.id, "reason": "implementation_gate_blocked"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=gate.id,
            ),
            True,
        )
    if candidate.id not in state.approved_artifact_ids:
        state = repository.append(
            event_type="artifact.approved",
            payload={"artifact_id": candidate.id},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=candidate.execution_id,
            causation_id=gate.id,
        )
    existing_outcome = next(
        (item for item in state.stage_outcomes if item.stage_instance_id == stage.id),
        None,
    )
    outcome = existing_outcome or StageOutcome.create(stage.id, "completed")
    if existing_outcome is None:
        state = repository.append(
            event_type="stage.outcome.recorded",
            payload={"stage_outcome": outcome.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=candidate.execution_id,
            causation_id=gate.id,
        )
    if definition.join == "all" and not runtime._current_join_satisfied(
        repository, state, definition
    ):
        return state, True
    state = runtime._apply_recorded_outcome_transition(
        repository=repository,
        state=state,
        stage=state.stage(stage.id),
        outcome=outcome,
        governing_gates=(gate,),
        run_id=run_id,
        execution_id=candidate.execution_id,
    )
    return state, True
