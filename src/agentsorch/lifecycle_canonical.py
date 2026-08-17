"""Explicit adapters from Slice 0 runtime models to frozen v1 contracts."""

from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Mapping

from jsonschema import Draft202012Validator

from agentsorch.contracts import content_checksum
from agentsorch.lifecycle import (
    ArtifactContract,
    CapabilityBinding,
    ExecutionContextEnvelope,
    GateDefinition,
    GateEvaluation,
    LifecycleDefinition,
    StageDefinition,
)
from agentsorch.lifecycle_state import CanonicalDemandState


_SCHEMA_DIRECTORY = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "v1"


def validate_canonical_contract(schema_name: str, mapping: Mapping[str, object]) -> None:
    """Validate a v1 adapter output against the frozen schema file in the repository."""

    path = (_SCHEMA_DIRECTORY / schema_name).resolve()
    if path.parent != _SCHEMA_DIRECTORY or not path.is_file():
        raise ValueError(f"unknown canonical schema: {schema_name!r}")
    schema = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError(f"canonical schema must be a JSON object: {schema_name!r}")
    Draft202012Validator(schema).validate(dict(mapping))


def to_canonical_execution_context_envelope(
    envelope: ExecutionContextEnvelope,
    *,
    execution_id: str,
    context_view_ref: str | None = None,
) -> dict[str, object]:
    """Adapt one envelope after its associated execution identity is known.

    Slice 0 has no materialized ContextView. Its explicit synthetic reference records
    that limitation instead of claiming Context Resolution was performed.
    """

    if not execution_id:
        raise ValueError("canonical execution context requires an execution id")
    base = {
        "schema_version": 1,
        "demand_id": envelope.demand_id,
        "run_id": envelope.run_id,
        "execution_id": execution_id,
        "stage_instance_id": envelope.stage_instance_id,
        "state_version": envelope.base_state_version,
        "context_view_ref": context_view_ref
        or f"slice0-context-view://not-materialized/{envelope.id}",
        "input_artifact_refs": list(envelope.source_artifact_refs),
        "capability_requirements": list(envelope.capability_grants),
    }
    return {**base, "checksum": content_checksum(base)}


def to_canonical_demand_state(
    state: CanonicalDemandState, *, last_event_sequence: int
) -> dict[str, object]:
    """Project the replayable Slice 0 state into canonical-demand-state v1."""

    if last_event_sequence < 0:
        raise ValueError("last event sequence cannot be negative")
    instance = state.lifecycle_instance
    return {
        "schema_version": 1,
        "demand_id": state.demand_id,
        "lifecycle_ref": (
            f"lifecycle-instance://{instance.id}/definition/{instance.definition_id}"
            f"/v{instance.definition_version}/{instance.definition_checksum}"
        ),
        "state_version": state.state_version,
        "status": _canonical_demand_status(state.demand_status),
        "stage_instances": [
            {
                "id": stage.id,
                "stage_ref": (
                    f"lifecycle-stage://{instance.definition_id}/"
                    f"v{instance.definition_version}/{stage.stage_id}"
                ),
                "status": _canonical_stage_status(stage.status),
            }
            for stage in state.stage_instances
        ],
        "artifact_refs": [str(item["id"]) for item in state.artifact_refs],
        "implementation_units": [],
        "last_event_sequence": last_event_sequence,
    }


def to_canonical_artifact_contract(contract: ArtifactContract) -> dict[str, object]:
    """Expose the minimal Slice 0 validator as a stable synthetic v1 schema reference."""

    required_fields = {"required_fields": list(contract.required_fields)}
    return {
        "schema_version": 1,
        "id": contract.id,
        "version": contract.version,
        "payload_schema": (
            f"artifact-contract://slice0/{contract.id}/v{contract.version}/"
            f"{content_checksum(required_fields)}"
        ),
        "provenance_required": True,
        "relation_kinds": [],
    }


def to_canonical_lifecycle_definition(definition: LifecycleDefinition) -> dict[str, object]:
    """Adapt runtime routing without introducing lifecycle behavior."""

    terminal_outcomes = tuple(
        dict.fromkeys(
            str(transition.terminal_status)
            for transition in definition.transitions
            if transition.terminal_status is not None
        )
    )
    if not terminal_outcomes:
        raise ValueError("canonical lifecycle requires at least one terminal outcome")
    return {
        "schema_version": 1,
        "id": definition.id,
        "version": definition.version,
        "entry_stage": definition.stages[0].id,
        "stages": [stage.id for stage in definition.stages],
        "terminal_outcomes": list(terminal_outcomes),
        "transitions": [
            {
                "from": transition.from_stage_id,
                "outcome": transition.outcome,
                "to": transition.target_stage_id or str(transition.terminal_status),
            }
            for transition in definition.transitions
        ],
    }


def to_canonical_stage_definition(stage: StageDefinition) -> dict[str, object]:
    """Adapt a stage with explicit Slice 0 refs for unmaterialized foundations."""

    contract = stage.artifact_contract
    return {
        "schema_version": 1,
        "id": stage.id,
        "role_profile_ref": (f"slice0-role-profile://not-materialized/{stage.required_capability}"),
        "execution_policy_ref": (
            f"slice0-execution-policy://not-materialized/{stage.required_capability}"
        ),
        "outputs": [f"artifact-contract://slice0/{contract.id}/v{contract.version}"],
        "completion_gate_refs": [stage.gate.id],
        "allowed_outcomes": [stage.successful_outcome],
    }


def to_canonical_gate_definition(gate: GateDefinition) -> dict[str, object]:
    """Adapt a Slice 0 validation gate without creating composite-gate behavior."""

    return {
        "schema_version": 1,
        "id": gate.id,
        "kind": "validation",
        "aggregation": "all",
        "input_refs": [f"slice0-validation-report://not-materialized/{gate.id}"],
    }


def to_canonical_capability_binding(binding: CapabilityBinding) -> dict[str, object]:
    """Expose a Slice 0 fake binding with its explicit deterministic availability probe."""

    return {
        "schema_version": 1,
        "id": binding.id,
        "implementation_kind": "fake_executor",
        "capabilities": [binding.capability],
        "availability_probe": "slice0://deterministic-fake-executor",
    }


def to_canonical_gate_evaluation(
    gate: GateEvaluation, *, demand_id: str, state_version: int
) -> dict[str, object]:
    """Adapt a governed gate outcome with its Demand-state context made explicit."""

    if state_version < 0:
        raise ValueError("gate evaluation state version cannot be negative")
    return {
        "schema_version": 1,
        "id": gate.id,
        "gate_ref": gate.gate_id,
        "demand_id": demand_id,
        "state_version": state_version,
        "status": _GATE_STATUSES[gate.outcome],
        "evaluated_input_refs": [gate.artifact_id, gate.validation_report_id],
        "reason_codes": list(gate.reasons),
    }


_GATE_STATUSES = {
    "PASS": "passed",
    "FAIL": "failed",
    "BLOCKED": "blocked",
    "NEEDS_REVISION": "needs_revision",
}

_DEMAND_STATUSES = {
    "planned": "active",
    "active": "active",
    "blocked": "blocked",
    "completed": "completed",
    "cancelled": "cancelled",
}

_STAGE_STATUSES = {
    "ready": "ready",
    "running": "active",
    "active": "active",
    "blocked": "blocked",
    "completed": "completed",
    "cancelled": "cancelled",
}


def _canonical_demand_status(status: str) -> str:
    try:
        return _DEMAND_STATUSES[status]
    except KeyError as exc:
        raise ValueError(
            f"runtime demand status has no canonical v1 equivalent: {status!r}"
        ) from exc


def _canonical_stage_status(status: str) -> str:
    try:
        return _STAGE_STATUSES[status]
    except KeyError as exc:
        raise ValueError(
            f"runtime stage status has no canonical v1 equivalent: {status!r}"
        ) from exc
