"""Small builders for generic lifecycle scenarios; this is not a workflow DSL."""

from __future__ import annotations

from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.lifecycle import (
    ArtifactContract,
    CapabilityBinding,
    GateDefinition,
    LifecycleDefinition,
    SourceArtifact,
    StageDefinition,
    TransitionDefinition,
)


def synthetic_demand() -> Demand:
    return Demand(id="DEM-SYNTHETIC-1", goal="prove generic lifecycle skeleton")


def synthetic_lifecycle() -> LifecycleDefinition:
    return LifecycleDefinition(
        id="synthetic-lifecycle",
        version=1,
        stages=(
            StageDefinition(
                id="stage-a",
                purpose="Produce a synthetic test artifact.",
                capability_binding=CapabilityBinding(
                    id="synthetic-capability", capability="produce-test-artifact"
                ),
                artifact_contract=ArtifactContract(
                    id="test-artifact", version=1, required_fields=("value",)
                ),
                gate=GateDefinition(id="synthetic-gate"),
            ),
        ),
        transitions=(
            TransitionDefinition(
                from_stage_id="stage-a",
                outcome="completed",
                terminal_status="completed",
            ),
        ),
    )


def source_artifact() -> SourceArtifact:
    return SourceArtifact(
        id="source-1",
        type="synthetic-source",
        content={"requirement": "produce a valid test artifact"},
        source="fixture",
    )


def execution_result(
    *,
    artifact: dict[str, object] | None = None,
    gate_outcome: str = "PASS",
    status: str = "succeeded",
) -> ExecutionResult:
    return ExecutionResult(
        status=status,
        summary="synthetic execution",
        outputs={
            "artifact": artifact if artifact is not None else {"value": "accepted"},
            "gate_outcome": gate_outcome,
        },
    )
