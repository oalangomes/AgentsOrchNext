"""Deterministic generic lifecycle execution for the Slice 0 vertical."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

from agentsorch.configuration import LocalPersistenceConfig
from agentsorch.contracts import Demand, ExecutionResult, content_checksum
from agentsorch.execution.governed import GovernedExecutionRuntime, allocate_execution
from agentsorch.lifecycle import (
    ArtifactCandidate,
    CapabilityBinding,
    GateDefinition,
    ExecutionContextEnvelope,
    GateEvaluation,
    LifecycleDefinition,
    StageResolutionRegistry,
    SourceArtifact,
    StageInstance,
    StageOutcome,
    TransitionResolver,
    ValidationReport,
)
from agentsorch.lifecycle.persistence_selection import LocalDemandRepositoryProvider
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository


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
        """Evaluate one validated artifact against its configured gate."""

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
        """Return the configured deterministic result and record one invocation."""

        del envelope
        self.calls += 1
        return self.result


class GovernedLifecycleRuntime:
    """Advance one ready generic stage through execution, validation and routing."""

    def __init__(
        self,
        workspace: Path,
        *,
        gate_evaluator: GateEvaluator | None = None,
        resolution_registry: StageResolutionRegistry | None = None,
        persistence: LocalPersistenceConfig | None = None,
    ) -> None:
        """Initialize lifecycle execution with an explicit local persistence selection."""

        self.workspace = workspace.resolve()
        effective_persistence = persistence or LocalPersistenceConfig(
            backend="file",
            sqlite_path=self.workspace / ".agentsorch" / "runtime.db",
        )
        self._repositories = LocalDemandRepositoryProvider(
            self.workspace,
            effective_persistence,
            repository_type=DemandRepository,
        )
        self.execution_runtime = GovernedExecutionRuntime(self.workspace)
        self.transition_resolver = TransitionResolver()
        self.gate_evaluator = gate_evaluator or DefaultGateEvaluator()
        self.resolution_registry = resolution_registry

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
        """Advance one ready governed stage using the configured repository backend."""

        repository = self._repositories.repository(demand.id)
        state = repository.ensure(demand=demand, lifecycle=lifecycle, run_id=run_id)
        lifecycle = repository.pinned_lifecycle()
        state = repository.record_source(source_artifact, run_id=run_id)
        if state.demand_status in {"completed", "failed", "cancelled"}:
            return state

        stage = self._next_ready_stage(state)
        if stage is None:
            if state.stage_instances:
                return state
            state = self._create_initial_stage(repository, state, lifecycle, run_id=run_id)
            stage = next(
                item for item in state.stage_instances
                if item.stage_id == str(lifecycle.entry_stage)
            )

        definition = lifecycle.stage(stage.stage_id)
        if self.resolution_registry is None:
            raise ValueError("Slice 0 stage resolution registry is required")
        resolved = self.resolution_registry.resolve(definition)
        if not binding.supports(resolved.required_capability):
            raise ValueError(
                "resolved capability binding does not satisfy the stage requirement"
            )
        state = self._claim_stage(repository, state, stage, run_id=run_id)
        stage = state.stage(stage.id)
        execution = self._allocate_execution(
            demand_id=demand.id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            run_id=run_id,
            base_state_version=state.state_version,
            base_state_checksum=state.semantic_checksum,
            binding=binding,
        )
        envelope = ExecutionContextEnvelope.create(
            execution_id=str(execution["id"]),
            demand_id=demand.id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            run_id=run_id,
            base_state_version=state.state_version,
            base_state_checksum=state.semantic_checksum,
            objective=resolved.objective,
            capability_grants=(resolved.required_capability,),
            expected_artifact_contract=resolved.artifact_contract,
            source_artifact_refs=tuple(str(item["id"]) for item in state.source_artifact_refs),
        )
        execution = {**execution, "envelope_id": envelope.id, "envelope_checksum": envelope.checksum}
        repository.write_execution_envelope_audit(
            run_id=run_id,
            envelope=envelope.to_mapping(),
            execution=execution,
        )
        result = self.execution_runtime.execute_lifecycle(
            execution=execution,
            envelope=envelope,
            executor=executor,
        )
        execution = self._record_execution_result(execution, result)
        repository.write_execution_result_audit(
            run_id=run_id,
            envelope=envelope.to_mapping(),
            execution=execution,
            result=result.to_mapping(),
        )
        state = repository.append_if_semantic_checksum(
            expected_semantic_checksum=envelope.base_state_checksum,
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
            contract=resolved.artifact_contract,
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
        validation = ValidationReport.for_candidate(candidate, resolved.artifact_contract)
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
            gate=resolved.gate,
            stage_instance=stage,
            artifact=candidate,
            validation=validation,
        )
        if not validation.valid and gate.outcome == "PASS":
            gate = GateEvaluation.create(
                gate=resolved.gate,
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
        outcome = StageOutcome.create(stage.id, resolved.successful_outcome)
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
                event_type="lifecycle.terminated",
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
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )

    def close(self) -> None:
        """Close resources owned by the selected persistence backend."""

        self._repositories.close()

    def __enter__(self) -> Self:
        """Return this runtime for context-manager use."""

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close persistence resources when leaving a context-manager scope."""

        del exc_type, exc, traceback
        self.close()

    @staticmethod
    def _claim_stage(
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        *,
        run_id: str,
    ) -> CanonicalDemandState:
        return repository.claim_ready_stage(
            stage_instance_id=stage.id,
            run_id=run_id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
            lifecycle_instance_id=state.lifecycle_instance.id,
        )

    @staticmethod
    def _create_initial_stage(
        repository: DemandRepository,
        state: CanonicalDemandState,
        lifecycle: LifecycleDefinition,
        *,
        run_id: str,
    ) -> CanonicalDemandState:
        stage = StageInstance.create(state.lifecycle_instance, str(lifecycle.entry_stage), visit=1)
        return repository.append(
            event_type="stage.created",
            payload={"stage_instance": stage.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )

    @staticmethod
    def _next_ready_stage(state: CanonicalDemandState) -> StageInstance | None:
        return next((item for item in state.stage_instances if item.status == "ready"), None)

    @staticmethod
    def _allocate_execution(
        *,
        demand_id: str,
        lifecycle_instance_id: str,
        stage_instance_id: str,
        run_id: str,
        base_state_version: int,
        base_state_checksum: str,
        binding: CapabilityBinding,
    ) -> dict[str, object]:
        return allocate_execution(
            scope={
                "demand_id": demand_id,
                "run_id": run_id,
                "lifecycle_instance_id": lifecycle_instance_id,
                "stage_instance_id": stage_instance_id,
                "base_state_version": base_state_version,
                "base_state_checksum": base_state_checksum,
            },
            binding=binding,
        )

    @staticmethod
    def _record_execution_result(
        execution: dict[str, object], result: ExecutionResult
    ) -> dict[str, object]:
        return {
            **execution,
            "status": result.status,
            "result_checksum": content_checksum(result.to_mapping()),
        }

def _artifact_payload(result: ExecutionResult) -> dict[str, object]:
    raw = result.outputs.get("artifact", {})
    return dict(raw) if isinstance(raw, dict) else {}


def _next_visit(state: CanonicalDemandState, stage_id: str) -> int:
    return sum(item.stage_id == stage_id for item in state.stage_instances) + 1
