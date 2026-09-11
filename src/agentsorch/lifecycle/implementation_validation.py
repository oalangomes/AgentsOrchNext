"""Governed post-proposal validation and acceptance for mutable implementation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Protocol

from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSemantics,
    ContextNeedSatisfactionRequirements,
    ContextResolver,
)
from agentsorch.contracts import Demand, ExecutionResult, content_checksum, stable_id
from agentsorch.execution.mutable import MutableSourceRequest
from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    ConfiguredValidationResult,
    GateEvaluation,
    ResultCompatibility,
    SourceArtifact,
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


class _GapRouteStatus(Enum):
    NO_GAP = "no_gap"
    VALID_GAP = "valid_gap"
    REJECTED_GAP = "rejected_gap"


@dataclass(frozen=True)
class ValidationExecutionRequest:
    """Immutable input given to one configured validation runner."""

    capability: str
    binding_ref: str
    execution_ref: str
    stage_instance_id: str
    scope_ref: str
    artifact: ArtifactCandidate
    source_revision: str


@dataclass(frozen=True)
class ValidationExecutionReceipt:
    """Structured runner receipt; free-form executor claims are never consumed."""

    outcome: str
    evidence_refs: tuple[str, ...]
    evidence: tuple[dict[str, object], ...] = ()
    reason: str = ""
    limitation: str = ""

    def __post_init__(self) -> None:
        if self.outcome not in {"PASS", "FAIL"}:
            raise ValueError("validation runners may return only PASS or FAIL")
        if not self.evidence_refs:
            raise ValueError("validation execution requires verifiable evidence refs")

    @classmethod
    def create(
        cls,
        *,
        request: ValidationExecutionRequest,
        outcome: str,
        evidence: tuple[Mapping[str, object], ...],
        reason: str = "",
        limitation: str = "",
    ) -> ValidationExecutionReceipt:
        """Create a receipt with content-addressed evidence references."""

        normalized = tuple(_mapping(item) for item in evidence)
        return cls(
            outcome=outcome,
            evidence_refs=_validation_evidence_refs(request.execution_ref, normalized),
            evidence=normalized,
            reason=reason,
            limitation=limitation,
        )


def _validation_evidence_refs(
    execution_ref: str, evidence: tuple[Mapping[str, object], ...]
) -> tuple[str, ...]:
    return tuple(
        stable_id(
            "validation-evidence",
            {
                "execution_ref": execution_ref,
                "position": position,
                "evidence": _mapping(item),
            },
        )
        for position, item in enumerate(evidence)
    )


def _validation_evidence_correlates(
    evidence: tuple[Mapping[str, object], ...],
    *,
    candidate: ArtifactCandidate,
    capability: str,
    binding_ref: str,
) -> bool:
    return bool(evidence) and all(
        bool(str(item.get("type", "")).strip())
        and item.get("artifact_ref") == candidate.id
        and item.get("artifact_checksum") == candidate.checksum
        and item.get("capability") == capability
        and item.get("binding_ref") == binding_ref
        for item in evidence
    )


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


def _execute_or_recover_validation(
    *,
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    capability: str,
    binding_ref: str,
    runner: ConfiguredValidationRunner | None,
    source_revision: str,
    run_id: str,
) -> tuple[CanonicalDemandState, ValidationExecutionReceipt, str, str]:
    """Record or recover one validation through the governed execution ledger."""

    execution_ref = stable_id(
        "validation-execution",
        {
            "artifact_id": candidate.id,
            "capability": capability,
            "binding_ref": binding_ref,
        },
    )
    prior_execution = next(
        (item for item in state.execution_refs if item.get("id") == execution_ref),
        None,
    )
    if prior_execution is not None:
        execution_event = next(
            (
                event
                for event in repository.events.read_all()
                if event.type == "execution.recorded"
                and event.execution_id == execution_ref
            ),
            None,
        )
        if execution_event is None:
            raise ValueError("governed validation execution event is missing")
        accepted = accepted_result_for_execution(execution_event)
        if accepted is None:
            raise ValueError("governed validation execution result is missing")
        evidence_refs = _strings(accepted.outputs.get("evidence_refs", []))
        expected_refs = _validation_evidence_refs(execution_ref, accepted.evidence)
        if (
            evidence_refs != expected_refs
            or evidence_refs
            != _strings(prior_execution.get("validation_evidence_refs", []))
            or tuple(content_checksum(item) for item in accepted.evidence)
            != _strings(prior_execution.get("validation_evidence_checksums", []))
            or not _validation_evidence_correlates(
                accepted.evidence,
                candidate=candidate,
                capability=capability,
                binding_ref=binding_ref,
            )
        ):
            raise ValueError("governed validation evidence correlation is invalid")
        receipt = ValidationExecutionReceipt(
            outcome=str(accepted.outputs.get("validation_outcome", "")),
            evidence_refs=evidence_refs,
            evidence=accepted.evidence,
            reason=str(accepted.outputs.get("reason", "")),
            limitation=str(accepted.outputs.get("limitation", "")),
        )
        return state, receipt, execution_ref, str(prior_execution["result_checksum"])

    request = ValidationExecutionRequest(
        capability=capability,
        binding_ref=binding_ref,
        execution_ref=execution_ref,
        stage_instance_id=stage.id,
        scope_ref=stage.scope_ref,
        artifact=candidate,
        source_revision=source_revision,
    )
    if runner is None:
        raise ValueError("validation runner is unavailable and no accepted execution exists")
    raw_receipt = runner.execute(request)
    expected_refs = _validation_evidence_refs(execution_ref, raw_receipt.evidence)
    evidence_valid = (
        raw_receipt.evidence_refs == expected_refs
        and _validation_evidence_correlates(
            raw_receipt.evidence,
            candidate=candidate,
            capability=capability,
            binding_ref=binding_ref,
        )
    )
    if evidence_valid:
        receipt = raw_receipt
    else:
        diagnostic: dict[str, object] = {
            "type": "validation-evidence-rejected",
            "artifact_ref": candidate.id,
            "artifact_checksum": candidate.checksum,
            "capability": capability,
            "binding_ref": binding_ref,
            "receipt_checksum": content_checksum(
                {
                    "outcome": raw_receipt.outcome,
                    "evidence_refs": list(raw_receipt.evidence_refs),
                    "evidence": list(raw_receipt.evidence),
                }
            ),
        }
        receipt = ValidationExecutionReceipt(
            outcome="FAIL",
            evidence_refs=_validation_evidence_refs(execution_ref, (diagnostic,)),
            evidence=(diagnostic,),
            reason="validation_evidence_invalid",
        )
    accepted = ExecutionResult(
        status="succeeded",
        summary="configured validation executed",
        outputs={
            "validation_outcome": receipt.outcome,
            "evidence_refs": list(receipt.evidence_refs),
            "reason": receipt.reason,
            "limitation": receipt.limitation,
        },
        evidence=receipt.evidence,
    )
    result_checksum = content_checksum(accepted.to_mapping())
    binding = runtime.catalog.binding(binding_ref)
    request_mapping: dict[str, object] = {
        "id": execution_ref,
        "capability": capability,
        "binding_ref": binding_ref,
        "stage_instance_id": stage.id,
        "scope_ref": stage.scope_ref,
        "artifact_id": candidate.id,
        "artifact_checksum": candidate.checksum,
        "source_revision": source_revision,
    }
    envelope_checksum = content_checksum(request_mapping)
    execution: dict[str, object] = {
        "id": execution_ref,
        "demand_id": state.demand_id,
        "run_id": run_id,
        "lifecycle_instance_id": state.lifecycle_instance.id,
        "stage_instance_id": stage.id,
        "base_state_version": state.state_version,
        "base_state_checksum": state.semantic_checksum,
        "binding_id": binding.id,
        "binding_capabilities": list(binding.capabilities),
        "binding_implementation_kind": binding.implementation_kind,
        "envelope_id": execution_ref,
        "envelope_checksum": envelope_checksum,
        "status": accepted.status,
        "result_checksum": result_checksum,
        "selection_reason": "configured-validation-capability-available",
        "validation_capability": capability,
        "validation_evidence_refs": list(receipt.evidence_refs),
        "validation_evidence_checksums": [
            content_checksum(item) for item in receipt.evidence
        ],
    }
    repository.write_execution_envelope_audit(
        run_id=run_id,
        envelope={**request_mapping, "checksum": envelope_checksum},
        execution=execution,
    )
    repository.write_execution_result_audit(
        run_id=run_id,
        envelope={**request_mapping, "checksum": envelope_checksum},
        execution=execution,
        result=accepted.to_mapping(),
    )
    state = repository.append(
        event_type="execution.recorded",
        payload={
            "execution": execution,
            "accepted_result": accepted.to_mapping(),
        },
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=execution_ref,
        causation_id=candidate.id,
    )
    return state, receipt, execution_ref, result_checksum


def _record_gate_evaluation(
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    evaluation: GateEvaluation,
    run_id: str,
    causation_id: str,
) -> CanonicalDemandState:
    if any(item.id == evaluation.id for item in state.gate_evaluations):
        return state
    return repository.append(
        event_type="gate.evaluated",
        payload={"gate_evaluation": evaluation.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        execution_id=candidate.execution_id,
        causation_id=causation_id,
    )


def _implementation_ready_evaluation(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    structural: ValidationReport,
    compatibility: ResultCompatibility,
    results: tuple[ConfiguredValidationResult, ...],
    run_id: str,
) -> tuple[CanonicalDemandState, GateEvaluation]:
    """Evaluate and persist each configured child of implementation-ready."""

    artifact_gate = runtime.catalog.gate("implementation-result-valid")
    compatibility_gate = runtime.catalog.gate("result-compatible")
    validations_gate = runtime.catalog.gate("configured-validations-satisfied")
    traceability_gate = runtime.catalog.gate("implementation-traceability-valid")

    artifact_evaluation = GateEvaluation.create(
        gate=artifact_gate,
        stage_instance_id=stage.id,
        artifact_id=candidate.id,
        validation=structural,
        outcome="PASS" if structural.valid else "NEEDS_REVISION",
        reasons=() if structural.valid else ("implementation_result_invalid",),
        evaluated_input_refs=(candidate.id, structural.id),
        diagnostics=({"scope_ref": stage.scope_ref},),
    )
    compatibility_evaluation = GateEvaluation.create(
        gate=compatibility_gate,
        stage_instance_id=stage.id,
        outcome="PASS" if compatibility.outcome == "compatible" else "BLOCKED",
        reasons=compatibility.reason_codes,
        evaluated_input_refs=(compatibility.id,),
        diagnostics=(
            {
                "artifact_ref": candidate.id,
                "compatibility": compatibility.outcome,
                "scope_ref": stage.scope_ref,
            },
        ),
    )
    required_unavailable = tuple(
        item.capability
        for item in results
        if item.requirement == "required" and item.outcome == "UNAVAILABLE"
    )
    failed = tuple(item.capability for item in results if item.outcome == "FAIL")
    validation_outcome = (
        "BLOCKED"
        if required_unavailable
        else "NEEDS_REVISION"
        if failed
        else "PASS"
    )
    validation_reasons = tuple(
        [f"validation_unavailable:{item}" for item in required_unavailable]
        + [f"validation_fail:{item}" for item in failed]
    )
    validations_evaluation = GateEvaluation.create(
        gate=validations_gate,
        stage_instance_id=stage.id,
        outcome=validation_outcome,
        reasons=validation_reasons,
        evaluated_input_refs=tuple(item.id for item in results),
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
    invalid_traceability = tuple(
        item.capability
        for item in results
        if item.outcome in {"PASS", "FAIL"}
        and (
            not item.execution_ref
            or not item.execution_result_checksum
            or not item.evidence_refs
            or item.reason == "validation_evidence_invalid"
        )
    )
    traceability_evaluation = GateEvaluation.create(
        gate=traceability_gate,
        stage_instance_id=stage.id,
        outcome="BLOCKED" if invalid_traceability else "PASS",
        reasons=tuple(
            f"validation_traceability_invalid:{item}"
            for item in invalid_traceability
        ),
        evaluated_input_refs=tuple(
            ref
            for item in results
            for ref in (
                item.execution_ref,
                item.execution_result_checksum,
                *item.evidence_refs,
            )
            if ref
        ),
        diagnostics=tuple(
            {
                "configured_validation_ref": item.id,
                "execution_ref": item.execution_ref,
                "result_checksum": item.execution_result_checksum,
                "evidence_refs": list(item.evidence_refs),
                "scope_ref": stage.scope_ref,
            }
            for item in results
            if item.outcome in {"PASS", "FAIL"}
        ),
    )
    children = (
        artifact_evaluation,
        compatibility_evaluation,
        validations_evaluation,
        traceability_evaluation,
    )
    for child in children:
        state = _record_gate_evaluation(
            repository=repository,
            state=state,
            stage=stage,
            candidate=candidate,
            evaluation=child,
            run_id=run_id,
            causation_id=(
                child.evaluated_input_refs[0]
                if child.evaluated_input_refs
                else candidate.id
            ),
        )
    child_outcomes = tuple(item.outcome for item in children)
    outcome = (
        "BLOCKED"
        if "BLOCKED" in child_outcomes
        else "NEEDS_REVISION"
        if "NEEDS_REVISION" in child_outcomes
        else "FAIL"
        if "FAIL" in child_outcomes
        else "PASS"
    )
    gate = GateEvaluation.create(
        gate=runtime.catalog.gate(
            runtime.catalog.lifecycle.stage(stage.stage_id).completion_gate_refs[0]
        ),
        stage_instance_id=stage.id,
        outcome=outcome,
        reasons=tuple(reason for child in children for reason in child.reasons),
        child_evaluation_ids=tuple(item.id for item in children),
        evaluated_input_refs=tuple(item.gate_id for item in children),
        diagnostics=tuple(
            {
                "child_id": item.id,
                "gate_id": item.gate_id,
                "outcome": item.outcome,
                "scope_ref": stage.scope_ref,
            }
            for item in children
        ),
    )
    state = _record_gate_evaluation(
        repository=repository,
        state=state,
        stage=stage,
        candidate=candidate,
        evaluation=gate,
        run_id=run_id,
        causation_id=children[-1].id,
    )
    return state, gate


def _route_governed_context_gap(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    demand: Demand,
    sources: tuple[SourceArtifact, ...],
    context_resolver: ContextResolver,
    stage: StageInstance,
    candidate: ArtifactCandidate,
    run_id: str,
) -> tuple[CanonicalDemandState, _GapRouteStatus]:
    """Try same-stage targeted resolution before routing a lifecycle gap."""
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
        return state, _GapRouteStatus.NO_GAP
    accepted = accepted_result_for_execution(execution_event)
    if accepted is None or not accepted.outputs.get("gap_candidates"):
        return state, _GapRouteStatus.NO_GAP
    raw_gap_candidates = accepted.outputs.get("gap_candidates", [])
    proposals = (
        tuple(_mapping(item) for item in raw_gap_candidates)
        if isinstance(raw_gap_candidates, list)
        else ()
    )
    definition = runtime.catalog.lifecycle.stage(stage.stage_id)
    state, governed_gap_candidates, rejected = runtime._prepare_governed_gap_candidates(
        repository,
        state,
        stage,
        definition,
        accepted,
        run_id,
        execution_id=candidate.execution_id,
        max_candidates=1,
        required_provenance={
            "execution_ref": candidate.execution_id,
            "scope_ref": stage.scope_ref,
        },
    )
    if rejected or not governed_gap_candidates:
        if state.stage(stage.id).status != "blocked":
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "invalid_gap_candidate",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=candidate.execution_id,
                causation_id=candidate.execution_id,
            )
        return state, _GapRouteStatus.REJECTED_GAP
    context_gap_gates = tuple(
        runtime.catalog.gate(ref)
        for ref in definition.outcome_gate_refs.get("context_gap", ())
    )
    allowed_need_kinds = {
        kind for gate in context_gap_gates for kind in gate.evidence_need_kinds
    }
    targeted = (
        _mapping(proposals[0].get("targeted_context_need"))
        if proposals and proposals[0].get("targeted_context_need") is not None
        else {}
    )
    targeted_kind = str(targeted.get("kind", ""))
    if targeted and targeted_kind in allowed_need_kinds:
        from agentsorch.lifecycle.configured import ContextNeed

        need = ContextNeed(
            id=stable_id(
                "context-need",
                {
                    "stage": stage.id,
                    "execution": candidate.execution_id,
                    "kind": targeted_kind,
                    "subject": str(targeted.get("subject", "")),
                    "objective": str(targeted.get("objective", "")),
                    "path_refs": list(_strings(targeted.get("path_refs", []))),
                },
            ),
            demand_id=state.demand_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            kind=targeted_kind,
            requirement="required",
            derivation={
                "requested_by": "governed-context-gap-candidate",
                "execution_ref": candidate.execution_id,
                "artifact_ref": candidate.id,
            },
            provenance={
                "scope_ref": stage.scope_ref,
                "same_stage_targeted_resolution": True,
            },
            schema_version=3,
            semantics=ContextNeedSemantics(
                subject=str(targeted["subject"]),
                objective=str(targeted["objective"]),
                scope=ContextNeedScope(
                    scope_ref=stage.scope_ref,
                    path_refs=_strings(targeted.get("path_refs", [])),
                ),
                satisfaction=ContextNeedSatisfactionRequirements(
                    minimum_relevant=1,
                    target=1,
                    priority=100,
                    min_alignment_score=0.45,
                ),
            ),
        )
        if not any(item.get("id") == need.id for item in state.context_need_refs):
            state = repository.append(
                event_type="context.need.recorded",
                payload={"context_need": need.to_mapping()},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=candidate.execution_id,
                causation_id=candidate.id,
            )
        resolved = runtime._resolve_context(
            repository=repository,
            state=state,
            demand=demand,
            stage=stage,
            definition=definition,
            role=runtime.catalog.role(definition.role_profile_ref),
            sources=sources,
            run_id=run_id,
            context_resolver=context_resolver,
        )
        state = resolved.state
        resolved_need = next(item for item in resolved.needs if item.id == need.id)
        if resolved_need.status == "satisfied" and resolved_need.evidence_refs:
            return state, _GapRouteStatus.NO_GAP

    state = runtime._persist_governed_gap_candidates(
        repository, state, stage, governed_gap_candidates, run_id
    )
    scoped_gaps = governed_gap_candidates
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
        ), _GapRouteStatus.VALID_GAP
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
        ), _GapRouteStatus.VALID_GAP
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
    return (
        runtime._apply_recorded_outcome_transition(
            repository=repository,
            state=state,
            stage=state.stage(stage.id),
            outcome=outcome,
            governing_gates=evaluations,
            run_id=run_id,
            execution_id=candidate.execution_id,
        ),
        _GapRouteStatus.VALID_GAP,
    )


def run_configured_validations(
    runtime: ConfiguredLifecycleRuntime, *, repository: DemandRepository,
    state: CanonicalDemandState, stage: StageInstance, candidate: ArtifactCandidate,
    run_id: str, binding_availability: Mapping[str, bool],
    validation_runners: Mapping[str, ConfiguredValidationRunner],
    validation_applicability: Mapping[str, bool], source_revision: str = "",
) -> tuple[CanonicalDemandState, tuple[ConfiguredValidationResult, ...]]:
    """Execute configured capabilities using the shared governed evidence ledger."""
    policy = runtime.catalog.policy(runtime.catalog.lifecycle.stage(stage.stage_id).execution_policy_ref)
    scope_kind = "implementation-unit" if stage.scope_ref else "demand"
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
        eligible = policy.eligible_binding_refs
        recorded_binding = next((binding for binding in eligible if any(
            execution.get("id") == stable_id("validation-execution", {
                "artifact_id": candidate.id, "capability": capability, "binding_ref": binding,
            }) for execution in state.execution_refs)), None)
        if recorded_binding is not None:
            state, receipt, execution_ref, checksum = _execute_or_recover_validation(
                runtime=runtime, repository=repository, state=state, stage=stage,
                candidate=candidate, capability=capability, binding_ref=recorded_binding,
                runner=None, source_revision=source_revision, run_id=run_id,
            )
            recovered = ConfiguredValidationResult.create(
                stage_instance_id=stage.id, artifact_id=candidate.id, policy_ref=policy.id,
                capability=capability, requirement=requirement_kind, applicability="applicable",
                availability="available", eligible_binding_refs=eligible,
                available_binding_refs=(recorded_binding,), selected_binding_ref=recorded_binding,
                availability_evidence=tuple(
                    {"binding_ref": binding,
                     "availability": "available" if binding == recorded_binding else "not_evaluated",
                     "governed_execution_ref": execution_ref if binding == recorded_binding else ""}
                    for binding in eligible
                ),
                execution_ref=execution_ref, execution_result_checksum=checksum,
                outcome=receipt.outcome, evidence_refs=receipt.evidence_refs,
                limitation=receipt.limitation, reason=receipt.reason,
            )
            state = _record_validation(repository=repository, state=state, stage=stage,
                                       result=recovered, run_id=run_id)
            results.append(recovered)
            continue
        availability_evidence = tuple(
            {
                "binding_ref": binding_ref,
                "policy_eligible": True,
                "capability_supported": capability
                in runtime.catalog.binding(binding_ref).capabilities,
                "scope_eligible": (
                    not runtime.catalog.binding(binding_ref).allowed_scopes
                    or scope_kind
                    in runtime.catalog.binding(binding_ref).allowed_scopes
                ),
                "availability_probe": runtime.catalog.binding(
                    binding_ref
                ).availability_probe,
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
                    and (
                        not runtime.catalog.binding(binding_ref).allowed_scopes
                        or scope_kind
                        in runtime.catalog.binding(binding_ref).allowed_scopes
                    )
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
                and (
                    not runtime.catalog.binding(binding_ref).allowed_scopes
                    or scope_kind
                    in runtime.catalog.binding(binding_ref).allowed_scopes
                )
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
                (
                    state,
                    receipt,
                    execution_ref,
                    execution_result_checksum,
                ) = _execute_or_recover_validation(
                    runtime=runtime,
                    repository=repository,
                    state=state,
                    stage=stage,
                    candidate=candidate,
                    capability=capability,
                    binding_ref=binding_ref,
                    runner=validation_runners[binding_ref],
                    source_revision=source_revision,
                    run_id=run_id,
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
                    execution_result_checksum=execution_result_checksum,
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

    return state, tuple(results)


def accept_mutable_proposal(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    demand: Demand,
    sources: tuple[SourceArtifact, ...],
    context_resolver: ContextResolver,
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
    state, gap_route = _route_governed_context_gap(
        runtime,
        repository=repository,
        state=state,
        demand=demand,
        sources=sources,
        context_resolver=context_resolver,
        stage=stage,
        candidate=candidate,
        run_id=run_id,
    )
    if gap_route is not _GapRouteStatus.NO_GAP:
        return state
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

    state, results = run_configured_validations(
        runtime, repository=repository, state=state, stage=stage, candidate=candidate,
        run_id=run_id, binding_availability=binding_availability,
        validation_runners=validation_runners, validation_applicability=validation_applicability,
        source_revision=source_request.adapter.revision,
    )

    state, gate = _implementation_ready_evaluation(
        runtime,
        repository=repository,
        state=state,
        stage=stage,
        candidate=candidate,
        structural=structural,
        compatibility=compatibility,
        results=tuple(results),
        run_id=run_id,
    )
    if gate.outcome == "NEEDS_REVISION":
        if definition.max_correction_attempts is None:
            raise ValueError("configured stage requires correction policy")
        if (
            runtime._correction_count(state, stage.id)
            >= definition.max_correction_attempts
        ):
            return repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "correction_limit_exceeded",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=gate.id,
            )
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
        ),
        None,
    )
    if gate is None:
        return state, False
    if gate.outcome == "NEEDS_REVISION":
        if definition.max_correction_attempts is None:
            raise ValueError("configured stage requires correction policy")
        if (
            runtime._correction_count(state, stage.id)
            >= definition.max_correction_attempts
        ):
            return (
                repository.append(
                    event_type="stage.blocked",
                    payload={
                        "stage_instance_id": stage.id,
                        "reason": "correction_limit_exceeded",
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=gate.id,
                ),
                True,
            )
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
