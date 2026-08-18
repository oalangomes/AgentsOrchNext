"""Deterministic generic lifecycle execution for the Slice 0 vertical."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agentsorch.contracts import Demand, ExecutionResult, content_checksum, stable_id
from agentsorch.lifecycle import (
    ArtifactCandidate,
    CapabilityBinding,
    GateDefinition,
    ExecutionContextEnvelope,
    GateEvaluation,
    LifecycleDefinition,
    SourceArtifact,
    StageInstance,
    StageOutcome,
    TransitionResolver,
    ValidationReport,
)
from agentsorch.lifecycle_state import CanonicalDemandState, DemandRepository
from agentsorch.state import StateConflictError


class LifecycleExecutor(Protocol):
    """Executor boundary consumed by the lifecycle; implementations stay external."""

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        """Return a normalized result without mutating governed state."""


class GateEvaluator(Protocol):
    """Boundary that turns validated evidence into a governed gate evaluation."""

    def evaluate(
        self,
        *,
        gate: GateDefinition,
        stage_instance: StageInstance,
        artifact: ArtifactCandidate,
        validation: ValidationReport,
    ) -> GateEvaluation:
        """Evaluate a gate from governed evidence only."""


class DefaultGateEvaluator:
    """Minimal Slice 0 evaluator for validated artifacts."""

    def evaluate(
        self,
        *,
        gate: GateDefinition,
        stage_instance: StageInstance,
        artifact: ArtifactCandidate,
        validation: ValidationReport,
    ) -> GateEvaluation:
        return GateEvaluation.create(
            gate=gate,
            stage_instance_id=stage_instance.id,
            artifact_id=artifact.id,
            validation=validation,
            outcome="PASS" if validation.valid else "NEEDS_REVISION",
            reasons=() if validation.valid else validation.violations,
        )


@dataclass
class DeterministicFakeExecutor:
    """A fixed-result fake used by the Engineering Harness and local tests."""

    result: ExecutionResult
    calls: int = 0

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        del envelope
        self.calls += 1
        return self.result


class GovernedLifecycleRuntime:
    """Advance one ready generic stage through execution, validation and routing."""

    def __init__(
        self, workspace: Path, *, gate_evaluator: GateEvaluator | None = None
    ) -> None:
        self.workspace = workspace.resolve()
        self.transition_resolver = TransitionResolver()
        self.gate_evaluator = gate_evaluator or DefaultGateEvaluator()

    def advance(
        self,
        *,
        demand: Demand,
        lifecycle: LifecycleDefinition,
        source_artifact: SourceArtifact,
        run_id: str,
        binding: CapabilityBinding,
        executor: LifecycleExecutor,
    ) -> CanonicalDemandState:
        repository = DemandRepository(self.workspace, demand.id)
        state = repository.ensure(demand=demand, lifecycle=lifecycle, run_id=run_id)
        lifecycle = repository.pinned_lifecycle()
        state = repository.record_source(source_artifact, run_id=run_id)
        if state.demand_status in {"completed", "failed", "cancelled"}:
            return state

        stage = self._next_ready_stage(state)
        if stage is None:
            if state.stage_instances:
                return state
            stage = StageInstance.create(
                state.lifecycle_instance, lifecycle.stages[0].id, visit=1
            )
            state = repository.append(
                event_type="stage.created",
                payload={"stage_instance": stage.to_mapping()},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
            )
            stage = state.stage(stage.id)

        definition = lifecycle.stage(stage.stage_id)
        if binding.capability != definition.required_capability:
            raise ValueError(
                "resolved capability binding does not satisfy the stage requirement"
            )
        state = repository.append(
            event_type="stage.started",
            payload={"stage_instance_id": stage.id},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
        )
        stage = state.stage(stage.id)
        envelope = ExecutionContextEnvelope.create(
            demand_id=demand.id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            run_id=run_id,
            base_state_version=state.state_version,
            base_state_checksum=state.checksum,
            objective=definition.purpose,
            capability_grants=(definition.required_capability,),
            expected_artifact_contract=definition.artifact_contract,
            source_artifact_refs=tuple(str(item["id"]) for item in state.source_artifact_refs),
        )
        result = executor.execute(envelope)
        execution = self._execution_record(envelope, result, binding)
        repository.write_execution_audit(
            run_id=run_id,
            envelope=envelope.to_mapping(),
            execution=execution,
            result=result.to_mapping(),
        )
        if repository.current().state_version != envelope.base_state_version:
            raise StateConflictError("execution result is stale against the current demand state")
        state = repository.append(
            event_type="execution.recorded",
            payload={"execution": execution},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=envelope.id,
        )
        if result.status != "succeeded":
            return repository.append(
                event_type="stage.blocked",
                payload={"stage_instance_id": stage.id, "reason": "execution_unsuccessful"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=str(execution["id"]),
                causation_id=str(execution["id"]),
            )

        candidate = ArtifactCandidate.create(
            execution_id=str(execution["id"]),
            contract=definition.artifact_contract,
            payload=_artifact_payload(result),
        )
        state = repository.append(
            event_type="artifact.proposed",
            payload={"artifact": candidate.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=str(execution["id"]),
        )
        validation = ValidationReport.for_candidate(candidate, definition.artifact_contract)
        state = repository.append(
            event_type="artifact.validated",
            payload={"validation": validation.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=candidate.id,
        )
        gate = self.gate_evaluator.evaluate(
            gate=definition.gate,
            stage_instance=stage,
            artifact=candidate,
            validation=validation,
        )
        if not validation.valid and gate.outcome == "PASS":
            gate = GateEvaluation.create(
                gate=definition.gate,
                stage_instance_id=stage.id,
                artifact_id=candidate.id,
                validation=validation,
                outcome="NEEDS_REVISION",
                reasons=validation.violations,
            )
        state = repository.append(
            event_type="gate.evaluated",
            payload={"gate_evaluation": gate.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=validation.id,
        )
        if gate.outcome == "NEEDS_REVISION":
            return repository.append(
                event_type="stage.ready",
                payload={"stage_instance_id": stage.id, "reason": "gate_needs_revision"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=str(execution["id"]),
                causation_id=gate.id,
            )
        if gate.outcome != "PASS":
            return repository.append(
                event_type="stage.blocked",
                payload={"stage_instance_id": stage.id, "reason": f"gate_{gate.outcome.lower()}"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=str(execution["id"]),
                causation_id=gate.id,
            )

        state = repository.append(
            event_type="artifact.approved",
            payload={"artifact_id": candidate.id},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=gate.id,
        )
        outcome = StageOutcome.create(stage.id, definition.successful_outcome)
        state = repository.append(
            event_type="stage.outcome.recorded",
            payload={"stage_outcome": outcome.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=gate.id,
        )
        transition = self.transition_resolver.resolve(
            lifecycle=lifecycle,
            stage_instance=state.stage(stage.id),
            stage_outcome=outcome,
            gate_evaluations=(gate,),
        )
        state = repository.append(
            event_type="transition.applied",
            payload={"transition": transition.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=str(execution["id"]),
            causation_id=outcome.id,
        )
        if transition.terminal_status is not None:
            return repository.append(
                event_type="lifecycle.completed",
                payload={"status": transition.terminal_status},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=str(execution["id"]),
                causation_id=transition.id,
            )
        next_stage = StageInstance.create(
            state.lifecycle_instance,
            str(transition.target_stage_id),
            visit=_next_visit(state, str(transition.target_stage_id)),
        )
        return repository.append(
            event_type="stage.created",
            payload={"stage_instance": next_stage.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=next_stage.id,
            causation_id=transition.id,
        )

    @staticmethod
    def _next_ready_stage(state: CanonicalDemandState) -> StageInstance | None:
        return next((item for item in state.stage_instances if item.status == "ready"), None)

    @staticmethod
    def _execution_record(
        envelope: ExecutionContextEnvelope,
        result: ExecutionResult,
        binding: CapabilityBinding,
    ) -> dict[str, object]:
        result_mapping = result.to_mapping()
        canonical = {
            "envelope_id": envelope.id,
            "envelope_checksum": envelope.checksum,
            "result_checksum": content_checksum(result_mapping),
            "run_id": envelope.run_id,
            "lifecycle_instance_id": envelope.lifecycle_instance_id,
            "stage_instance_id": envelope.stage_instance_id,
            "status": result.status,
            "binding_id": binding.id,
            "binding_capability": binding.capability,
        }
        return {"id": stable_id("execution", canonical), **canonical}

def _artifact_payload(result: ExecutionResult) -> dict[str, object]:
    raw = result.outputs.get("artifact", {})
    return dict(raw) if isinstance(raw, dict) else {}


def _next_visit(state: CanonicalDemandState, stage_id: str) -> int:
    return sum(item.stage_id == stage_id for item in state.stage_instances) + 1
