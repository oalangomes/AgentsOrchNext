"""Lossless, versioned canonical projections for the lifecycle Slice 0."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from jsonschema import Draft202012Validator

from agentsorch.lifecycle import (
    ArtifactContract,
    CapabilityBinding,
    ExecutionContextEnvelope,
    GateDefinition,
    GateEvaluation,
    LifecycleDefinition,
    StageDefinition,
)
from agentsorch.lifecycle.state import CanonicalDemandState


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SCHEMA_ROOT = _PROJECT_ROOT / "docs" / "schemas"
_DEMAND_STATUSES_V3 = frozenset({"active", "completed", "failed", "cancelled"})
_STAGE_STATUSES_V3 = frozenset(
    {"pending", "ready", "running", "blocked", "completed", "failed", "cancelled"}
)


def validate_canonical_contract(
    schema_name: str, mapping: Mapping[str, object], *, version: int = 1
) -> None:
    """Validate a mapping against one immutable, versioned contract schema."""

    schema_directory = (_SCHEMA_ROOT / f"v{version}").resolve()
    path = (schema_directory / schema_name).resolve()
    if path.parent != schema_directory or not path.is_file():
        raise ValueError(f"unknown canonical schema v{version}: {schema_name!r}")
    schema = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError(f"canonical schema must be a JSON object: {schema_name!r}")
    Draft202012Validator(schema).validate(dict(mapping))


def to_canonical_artifact_contract(contract: ArtifactContract) -> dict[str, object]:
    """Serialize the actual Slice 0 contract into the v1 contract it fits."""

    _validate_payload_schema(contract)
    mapping: dict[str, object] = {
        "schema_version": contract.schema_version,
        "id": contract.id,
        "version": contract.version,
        "payload_schema": contract.payload_schema,
        "provenance_required": contract.provenance_required,
        "relation_kinds": list(contract.relation_kinds),
    }
    if contract.schema_version == 2:
        mapping["traceability"] = contract.traceability
        validate_canonical_contract("artifact-contract.schema.json", mapping, version=2)
    return mapping


def from_canonical_artifact_contract(mapping: Mapping[str, object]) -> ArtifactContract:
    """Read the v1 representation without manufacturing a local helper contract."""

    version = int(str(mapping.get("schema_version", 1)))
    validate_canonical_contract("artifact-contract.schema.json", mapping, version=version)
    return ArtifactContract.from_mapping(mapping)


def to_canonical_capability_binding(binding: CapabilityBinding) -> dict[str, object]:
    """Serialize the declared binding instead of assuming a fake executor."""

    return {
        "schema_version": 1,
        "id": binding.id,
        "implementation_kind": binding.implementation_kind,
        "capabilities": list(binding.capabilities),
        "availability_probe": binding.availability_probe,
        "allowed_scopes": list(binding.allowed_scopes),
    }


def from_canonical_capability_binding(mapping: Mapping[str, object]) -> CapabilityBinding:
    """Create capability binding from canonical data."""
    validate_canonical_contract("capability-binding.schema.json", mapping)
    return CapabilityBinding.from_mapping(mapping)


def to_canonical_gate_definition(gate: GateDefinition) -> dict[str, object]:
    """Serialize the gate without erasing v2 Gap semantics."""

    canonical: dict[str, object] = {
        "schema_version": gate.schema_version,
        "id": gate.id,
        "kind": gate.kind,
        "aggregation": gate.aggregation,
        "input_refs": list(gate.input_refs),
    }
    if gate.threshold is not None:
        canonical["threshold"] = gate.threshold
    if gate.schema_version in {2, 3}:
        canonical["gap_type"] = gate.gap_type
    if gate.schema_version == 3:
        canonical["evidence_need_kinds"] = list(gate.evidence_need_kinds)
    validate_canonical_contract(
        "gate-definition.schema.json", canonical, version=gate.schema_version
    )
    return canonical


def from_canonical_gate_definition(mapping: Mapping[str, object]) -> GateDefinition:
    """Create gate definition from canonical data."""
    version = int(str(mapping.get("schema_version", 1)))
    validate_canonical_contract("gate-definition.schema.json", mapping, version=version)
    return GateDefinition.from_mapping(mapping)


def to_canonical_stage_definition(stage: StageDefinition) -> dict[str, object]:
    """Serialize the canonical v1 collection-shaped stage contract.

    RoleProfile and ExecutionPolicy are deliberately represented by stable
    ``slice0://`` references; they are not implemented runtime foundations.
    """

    mapping: dict[str, object] = {
        "schema_version": stage.schema_version,
        "id": stage.id,
        "role_profile_ref": stage.role_profile_ref,
        "execution_policy_ref": stage.execution_policy_ref,
        "required_inputs": list(stage.required_inputs),
        "optional_inputs": list(stage.optional_inputs),
        "outputs": list(stage.outputs),
        "completion_gate_refs": list(stage.completion_gate_refs),
        "allowed_outcomes": list(stage.allowed_outcomes),
    }
    if stage.schema_version in {1, 5}:
        if stage.fan_out_by is not None:
            mapping["fan_out_by"] = stage.fan_out_by
        if stage.join is not None:
            mapping["join"] = stage.join
    if stage.schema_version in {2, 3, 4, 5}:
        mapping["output_contracts"] = [item.to_mapping() for item in stage.output_contracts]
        mapping["max_correction_attempts"] = stage.max_correction_attempts
    if stage.schema_version in {3, 4, 5}:
        mapping["context_need_kinds"] = list(stage.context_need_kinds)
    if stage.schema_version in {4, 5}:
        mapping["outcome_gate_refs"] = {outcome: list(refs) for outcome, refs in stage.outcome_gate_refs.items()}
    validate_canonical_contract("stage-definition.schema.json", mapping, version=stage.schema_version)
    return mapping


def from_canonical_stage_definition(mapping: Mapping[str, object]) -> StageDefinition:
    """Create stage definition from canonical data."""
    version = int(str(mapping.get("schema_version", 1)))
    validate_canonical_contract("stage-definition.schema.json", mapping, version=version)
    return StageDefinition.from_mapping(mapping)


def read_canonical_stage_definition(mapping: Mapping[str, object]) -> dict[str, object]:
    """Read the frozen v1 stage contract without guessing unresolved semantics."""

    version = mapping.get("schema_version")
    if isinstance(version, int) and not isinstance(version, bool) and version in {1, 2, 3, 4, 5}:
        validate_canonical_contract("stage-definition.schema.json", mapping, version=version)
        return dict(mapping)
    raise ValueError(f"unsupported canonical stage definition schema version: {version!r}")


def to_canonical_execution_context_envelope(
    envelope: ExecutionContextEnvelope,
) -> dict[str, object]:
    """Serialize the complete, immutable envelope as native v2 semantics."""

    if envelope.schema_version in {3, 4, 5}:
        mapping = envelope.to_mapping()
        validate_canonical_contract("execution-context-envelope.schema.json", mapping, version=envelope.schema_version)
        return mapping
    if envelope.expected_artifact_contract is None:
        raise ValueError("v2 envelope requires its expected artifact contract")
    return {
        "schema_version": 2,
        "id": envelope.id,
        "execution_id": envelope.execution_id,
        "demand_id": envelope.demand_id,
        "lifecycle_instance_id": envelope.lifecycle_instance_id,
        "stage_instance_id": envelope.stage_instance_id,
        "run_id": envelope.run_id,
        "base_state_version": envelope.base_state_version,
        "base_state_checksum": envelope.base_state_checksum,
        "objective": envelope.objective,
        "capability_grants": list(envelope.capability_grants),
        "expected_artifact_contract": _artifact_contract_mapping(
            envelope.expected_artifact_contract
        ),
        "source_artifact_refs": list(envelope.source_artifact_refs),
        "checksum": envelope.checksum,
    }


def from_canonical_execution_context_envelope(
    mapping: Mapping[str, object],
) -> ExecutionContextEnvelope:
    """Create execution context envelope from canonical data."""
    version = int(str(mapping.get("schema_version", 2)))
    validate_canonical_contract("execution-context-envelope.schema.json", mapping, version=version)
    if "legacy_v1" in mapping:
        raise ValueError("a v1 envelope upcast must remain a compatibility projection")
    envelope = ExecutionContextEnvelope.from_mapping(mapping)
    if version == 5 and not envelope.semantic_checksum_is_valid():
        raise ValueError("mutable envelope semantic checksum mismatch")
    return envelope


def upcast_canonical_execution_context_envelope_v1(
    mapping: Mapping[str, object],
) -> dict[str, object]:
    """Preserve a frozen v1 Envelope verbatim when native v2 data is unavailable."""

    source = dict(mapping)
    validate_canonical_contract("execution-context-envelope.schema.json", source, version=1)
    upcast = {
        "schema_version": 2,
        "compatibility_origin": "v1",
        "legacy_v1": source,
    }
    validate_canonical_contract("execution-context-envelope.schema.json", upcast, version=2)
    return upcast


def read_canonical_execution_context_envelope(
    mapping: Mapping[str, object],
) -> dict[str, object]:
    """Read and validate canonical execution context envelope."""
    version = mapping.get("schema_version")
    if version == 1:
        return upcast_canonical_execution_context_envelope_v1(mapping)
    if version == 2:
        validate_canonical_contract("execution-context-envelope.schema.json", mapping, version=2)
        return dict(mapping)
    if isinstance(version, int) and version in {3, 4, 5}:
        validate_canonical_contract(
            "execution-context-envelope.schema.json", mapping, version=version
        )
        if version == 5:
            from_canonical_execution_context_envelope(mapping)
        return dict(mapping)
    raise ValueError(f"unsupported canonical envelope schema version: {version!r}")


def to_canonical_demand_state(
    state: CanonicalDemandState, *, last_event_sequence: int
) -> dict[str, object]:
    """Project state to its native, lossless published contract version."""

    if last_event_sequence < 0:
        raise ValueError("last event sequence cannot be negative")
    if last_event_sequence != state.event_sequence:
        raise ValueError("last event sequence does not match canonical state")
    _validate_demand_status(state.demand_status)
    for stage in state.stage_instances:
        _validate_stage_status(stage.status)
    if state.state_schema_version in {5, 6, 7}:
        mapping = {
            "schema_version": state.state_schema_version,
            "state_schema_version": state.state_schema_version,
            "demand_id": state.demand_id,
            "lifecycle_instance": state.lifecycle_instance.to_mapping(),
            "state_version": state.state_version,
            "event_sequence": state.event_sequence,
            "status": state.demand_status,
            "run_ids": list(state.run_ids),
            "source_artifact_refs": list(state.source_artifact_refs),
            "stage_instances": [item.to_mapping() for item in state.stage_instances],
            "execution_refs": list(state.execution_refs),
            "artifact_refs": list(state.artifact_refs),
            "validation_refs": list(state.validation_refs),
            "approved_artifact_ids": list(state.approved_artifact_ids),
            "gate_evaluations": [item.to_mapping() for item in state.gate_evaluations],
            "stage_outcomes": [item.to_mapping() for item in state.stage_outcomes],
            "transitions": [item.to_mapping() for item in state.transitions],
            "legacy_event_refs": list(state.legacy_event_refs),
            "legacy_receipt_refs": list(state.legacy_receipt_refs),
            "implementation_units": list(state.implementation_units),
            **(
                {
                    "implementation_unit_sets": list(state.implementation_unit_sets),
                    "implementation_unit_set_ref": state.implementation_unit_set_ref,
                    "implementation_unit_set_members": list(
                        state.implementation_unit_set_members
                    ),
                }
                if state.state_schema_version >= 6
                else {}
            ),
            "context_need_refs": list(state.context_need_refs),
            "pending_actions": list(state.pending_actions),
            "human_input_refs": list(state.human_input_refs),
            "decision_refs": list(state.decision_refs),
            "context_view_refs": list(state.context_view_refs),
            "correction_attempts": list(state.correction_attempts),
            "gap_refs": list(state.gap_refs),
            "transition_uses": list(state.transition_uses),
            "updated_at": state.updated_at,
            "checksum": state.checksum,
            "semantic_checksum": state.semantic_checksum,
            "last_event_sequence": last_event_sequence,
        }
        if state.state_schema_version >= 7:
            mapping.update(
                {
                    "configured_validation_refs": list(
                        state.configured_validation_refs
                    ),
                    "result_compatibility_refs": list(
                        state.result_compatibility_refs
                    ),
                }
            )
        return mapping
    if state.state_schema_version == 4:
        return {
            "schema_version": 4,
            "state_schema_version": 4,
            "demand_id": state.demand_id,
            "lifecycle_instance": state.lifecycle_instance.to_mapping(),
            "state_version": state.state_version,
            "event_sequence": state.event_sequence,
            "status": state.demand_status,
            "run_ids": list(state.run_ids),
            "source_artifact_refs": list(state.source_artifact_refs),
            "stage_instances": [item.to_mapping() for item in state.stage_instances],
            "execution_refs": list(state.execution_refs),
            "artifact_refs": list(state.artifact_refs),
            "validation_refs": list(state.validation_refs),
            "approved_artifact_ids": list(state.approved_artifact_ids),
            "gate_evaluations": [item.to_mapping() for item in state.gate_evaluations],
            "stage_outcomes": [item.to_mapping() for item in state.stage_outcomes],
            "transitions": [item.to_mapping() for item in state.transitions],
            "legacy_event_refs": list(state.legacy_event_refs),
            "legacy_receipt_refs": list(state.legacy_receipt_refs),
            "implementation_units": list(state.implementation_units),
            "context_need_refs": list(state.context_need_refs),
            "pending_actions": list(state.pending_actions),
            "human_input_refs": list(state.human_input_refs),
            "context_view_refs": list(state.context_view_refs),
            "correction_attempts": list(state.correction_attempts),
            "updated_at": state.updated_at,
            "checksum": state.checksum,
            "semantic_checksum": state.semantic_checksum,
            "last_event_sequence": last_event_sequence,
        }
    return {
        "schema_version": 3,
        "state_schema_version": state.state_schema_version,
        "demand_id": state.demand_id,
        "lifecycle_instance": state.lifecycle_instance.to_mapping(),
        "state_version": state.state_version,
        "event_sequence": state.event_sequence,
        "status": state.demand_status,
        "run_ids": list(state.run_ids),
        "source_artifact_refs": [
            {
                key: item[key]
                for key in ("id", "type", "source", "revision", "provenance", "checksum", "store_ref")
                if key in item
            }
            for item in state.source_artifact_refs
        ],
        "stage_instances": [item.to_mapping() for item in state.stage_instances],
        "execution_refs": list(state.execution_refs),
        "artifact_refs": list(state.artifact_refs),
        "validation_refs": list(state.validation_refs),
        "approved_artifact_ids": list(state.approved_artifact_ids),
        "gate_evaluations": [item.to_mapping() for item in state.gate_evaluations],
        "stage_outcomes": [item.to_mapping() for item in state.stage_outcomes],
        "transitions": [item.to_mapping() for item in state.transitions],
        "legacy_event_refs": list(state.legacy_event_refs),
        "legacy_receipt_refs": list(state.legacy_receipt_refs),
        "implementation_units": [],
        "updated_at": state.updated_at,
        "checksum": state.checksum,
        "semantic_checksum": state.semantic_checksum,
        "last_event_sequence": last_event_sequence,
    }


def from_canonical_demand_state(mapping: Mapping[str, object]) -> CanonicalDemandState:
    """Reconstruct a native Slice 0 state exactly from the v3 projection."""

    version = int(str(mapping.get("schema_version", 3)))
    validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=version)
    if "legacy_projection" in mapping:
        raise ValueError("a legacy demand-state upcast is not a native Slice 0 state")
    native = dict(mapping)
    native.pop("schema_version")
    native.pop("last_event_sequence")
    native["demand_status"] = native.pop("status")
    return CanonicalDemandState.from_mapping(native)


def upcast_canonical_demand_state_v1(mapping: Mapping[str, object]) -> dict[str, object]:
    """Upcast legacy canonical demand state v1."""
    return _upcast_canonical_demand_state_legacy(mapping, version=1)


def upcast_canonical_demand_state_v2(mapping: Mapping[str, object]) -> dict[str, object]:
    """Upcast legacy canonical demand state v2."""
    return _upcast_canonical_demand_state_legacy(mapping, version=2)


def read_canonical_demand_state(mapping: Mapping[str, object]) -> dict[str, object]:
    """Read every supported version while preserving ambiguous legacy values verbatim."""

    version = mapping.get("schema_version")
    if version == 1:
        return upcast_canonical_demand_state_v1(mapping)
    if version == 2:
        return upcast_canonical_demand_state_v2(mapping)
    if version == 3:
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=3)
        return dict(mapping)
    if version == 4:
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=4)
        return dict(mapping)
    if version == 5:
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)
        return dict(mapping)
    if isinstance(version, int) and version in {6, 7}:
        validate_canonical_contract(
            "canonical-demand-state.schema.json", mapping, version=version
        )
        return dict(mapping)
    raise ValueError(f"unsupported canonical demand state schema version: {version!r}")


def to_canonical_lifecycle_definition(definition: LifecycleDefinition) -> dict[str, object]:
    """Adapt routing without erasing bounded-loop policy."""

    terminal_outcomes = tuple(
        dict.fromkeys(
            str(transition.terminal_status)
            for transition in definition.transitions
            if transition.terminal_status is not None
        )
    )
    if not terminal_outcomes:
        raise ValueError("canonical lifecycle requires at least one terminal outcome")
    transitions: list[dict[str, object]] = []
    for transition in definition.transitions:
        item: dict[str, object] = {
            "from": transition.from_stage_id,
            "outcome": transition.outcome,
            "to": transition.target_stage_id or str(transition.terminal_status),
        }
        if transition.preserve_scope is not None:
            item["preserve_scope"] = transition.preserve_scope
        if transition.schema_version in {2, 3, 4}:
            item.update(
                {
                    "schema_version": transition.schema_version,
                    "scope_strategy": transition.scope_strategy,
                }
            )
            if transition.max_uses is not None:
                item["max_uses"] = transition.max_uses
        transitions.append(item)
    mapping: dict[str, object] = {
        "schema_version": definition.schema_version,
        "id": definition.id,
        "version": definition.version,
        "entry_stage": definition.entry_stage,
        "stages": [stage.id for stage in definition.stages],
        "terminal_outcomes": list(terminal_outcomes),
        "transitions": transitions,
    }
    if definition.schema_version in {2, 3, 4, 5}:
        mapping["entry"] = {
            "required_source_artifacts": [
                item.to_mapping() for item in definition.entry_requirements
            ]
        }
        validate_canonical_contract(
            "lifecycle-definition.schema.json", mapping, version=definition.schema_version
        )
    return mapping


def to_canonical_gate_evaluation(
    gate: GateEvaluation, *, demand_id: str, state_version: int
) -> dict[str, object]:
    """Adapt a governed gate result with its Demand-state context explicit."""

    if state_version < 0:
        raise ValueError("gate evaluation state version cannot be negative")
    if gate.schema_version in {2, 3}:
        mapping = gate.to_mapping()
        validate_canonical_contract("gate-evaluation.schema.json", mapping, version=gate.schema_version)
        return mapping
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


def from_canonical_gate_evaluation(mapping: Mapping[str, object]) -> GateEvaluation:
    """Create gate evaluation from canonical data."""
    version = int(str(mapping.get("schema_version", 1)))
    if version in {2, 3}:
        validate_canonical_contract("gate-evaluation.schema.json", mapping, version=version)
        return GateEvaluation.from_mapping(mapping)
    raise ValueError("v1 GateEvaluation is a historical projection, not a native runtime value")


def read_canonical_gate_evaluation(mapping: Mapping[str, object]) -> dict[str, object]:
    """Read and validate canonical gate evaluation."""
    version = mapping.get("schema_version")
    if isinstance(version, int) and version in {1, 2, 3}:
        validate_canonical_contract(
            "gate-evaluation.schema.json", mapping, version=int(version)
        )
        return dict(mapping)
    raise ValueError(f"unsupported canonical gate evaluation schema version: {version!r}")


def _artifact_contract_mapping(contract: ArtifactContract) -> dict[str, object]:
    _validate_payload_schema(contract)
    return {
        "id": contract.id,
        "version": contract.version,
        "payload_schema": contract.payload_schema,
        "provenance_required": contract.provenance_required,
        "relation_kinds": list(contract.relation_kinds),
    }


def _gate_definition_mapping(gate: GateDefinition) -> dict[str, object]:
    mapping: dict[str, object] = {
        "id": gate.id,
        "kind": gate.kind,
        "aggregation": gate.aggregation,
        "input_refs": list(gate.input_refs),
    }
    if gate.threshold is not None:
        mapping["threshold"] = gate.threshold
    return mapping


def _validate_payload_schema(contract: ArtifactContract) -> None:
    if not contract.payload_schema:
        raise ValueError("Slice 0 artifact contracts require a resolvable payload schema")
    candidate = (_PROJECT_ROOT / contract.payload_schema).resolve()
    if not candidate.is_relative_to(_PROJECT_ROOT) or not candidate.is_file():
        raise ValueError(f"artifact payload schema is not resolvable: {contract.payload_schema!r}")
    schema = json.loads(candidate.read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError("artifact payload schema must be a JSON object")
    Draft202012Validator.check_schema(schema)
    required = schema.get("required", [])
    if not isinstance(required, list) or {str(item) for item in required} != set(
        contract.required_fields
    ):
        raise ValueError("artifact payload schema must describe the contract required fields")


def _upcast_canonical_demand_state_legacy(
    mapping: Mapping[str, object], *, version: int
) -> dict[str, object]:
    source = dict(mapping)
    validate_canonical_contract("canonical-demand-state.schema.json", source, version=version)
    upcast = {
        "schema_version": 3,
        "compatibility_origin": f"v{version}",
        "legacy_projection": source,
    }
    validate_canonical_contract("canonical-demand-state.schema.json", upcast, version=3)
    return upcast


def _validate_demand_status(status: str) -> None:
    if status not in _DEMAND_STATUSES_V3:
        raise ValueError(f"runtime demand status has no canonical v3 equivalent: {status!r}")


def _validate_stage_status(status: str) -> None:
    if status not in _STAGE_STATUSES_V3:
        raise ValueError(f"runtime stage status has no canonical v3 equivalent: {status!r}")


_GATE_STATUSES = {
    "PASS": "passed",
    "FAIL": "failed",
    "BLOCKED": "blocked",
    "NEEDS_REVISION": "needs_revision",
}
