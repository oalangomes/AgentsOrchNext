"""Small builders for generic lifecycle scenarios; this is not a workflow DSL."""

from __future__ import annotations

from dataclasses import dataclass

from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.lifecycle import (
    ArtifactCandidate,
    ArtifactContract,
    CapabilityBinding,
    GateDefinition,
    GateEvaluation,
    LifecycleDefinition,
    SourceArtifact,
    StageDefinition,
    ResolvedStageExecutionContract,
    StageResolutionRegistry,
    StageInstance,
    TransitionDefinition,
    ValidationReport,
)


@dataclass(frozen=True)
class DeterministicFakeGateEvaluator:
    """Harness-only evaluator with outcomes controlled independently of executors."""

    outcomes: dict[str, str]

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
            outcome=self.outcomes[gate.id],
            reasons=() if validation.valid else validation.violations,
        )


def synthetic_demand() -> Demand:
    return Demand(id="DEM-SYNTHETIC-1", goal="prove generic lifecycle skeleton")


def synthetic_binding(binding_id: str = "synthetic-binding") -> CapabilityBinding:
    return CapabilityBinding(
        id=binding_id,
        capabilities=("produce-test-artifact",),
        implementation_kind="fake_executor",
        availability_probe="harness:deterministic-fake-executor",
        allowed_scopes=("slice0",),
    )


def synthetic_lifecycle(
    *,
    successful_outcome: str = "completed",
    required_fields: tuple[str, ...] = ("value",),
    terminal_status: str = "completed",
) -> LifecycleDefinition:
    return LifecycleDefinition(
        id="synthetic-lifecycle",
        version=1,
        stages=(
            StageDefinition(
                id="stage-a",
                role_profile_ref="slice0://role-profile/not-materialized/stage-a",
                execution_policy_ref="slice0://execution-policy/not-materialized/stage-a",
                outputs=("test-artifact@1",),
                completion_gate_refs=("synthetic-gate",),
                allowed_outcomes=(successful_outcome,),
            ),
        ),
        transitions=(
            TransitionDefinition(
                from_stage_id="stage-a",
                outcome=successful_outcome,
                terminal_status=terminal_status,
            ),
        ),
        entry_stage="stage-a",
    )


def synthetic_resolution_registry(
    *,
    successful_outcome: str = "completed",
    required_fields: tuple[str, ...] = ("value",),
) -> StageResolutionRegistry:
    return StageResolutionRegistry(
        (
            ResolvedStageExecutionContract(
                stage_ref="stage-a",
                objective="Produce a synthetic test artifact.",
                required_capability="produce-test-artifact",
                artifact_contract=ArtifactContract(
                    id="test-artifact",
                    version=1,
                    required_fields=required_fields,
                    payload_schema="docs/schemas/slice0/synthetic-test-artifact-payload.schema.json",
                    provenance_required=True,
                ),
                gate=GateDefinition(
                    id="synthetic-gate",
                    kind="validation",
                    aggregation="all",
                    input_refs=("artifact", "validation-report"),
                ),
                successful_outcome=successful_outcome,
            ),
        )
    )


def source_artifact() -> SourceArtifact:
    return SourceArtifact(
        id="source-1",
        type="synthetic-source",
        content={"requirement": "produce a valid test artifact"},
        source="fixture",
        revision="fixture-r1",
        provenance={"origin": "harness"},
    )


def execution_result(
    *,
    artifact: dict[str, object] | None = None,
    status: str = "succeeded",
) -> ExecutionResult:
    return ExecutionResult(
        status=status,
        summary="synthetic execution",
        outputs={"artifact": artifact if artifact is not None else {"value": "valid"}},
    )
