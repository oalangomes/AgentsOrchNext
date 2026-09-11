"""Compare existing unit-set and upstream facts for selective work preservation."""

from __future__ import annotations

from typing import TYPE_CHECKING
from collections.abc import Mapping

from agentsorch.contracts import content_checksum
from agentsorch.lifecycle.definitions import ArtifactCandidate, StageInstance
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository

if TYPE_CHECKING:
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime


def equivalent_unit_inputs(
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
) -> bool:
    """Preserve completed work only when its unit and consumed upstream facts match.

    Compare persisted payloads and relations, not new occurrence IDs. Unmapped
    or missing provenance is incompatible. This reads existing history and never
    rewrites a historical occurrence, approval, unit-set identity or result.
    """
    if stage.status != "completed":
        return False
    old_set = runtime._stage_fan_out_set_ref(repository, stage.id)
    old_unit = next(
        (
            item
            for item in state.implementation_units
            if item.get("id") == stage.scope_ref and item.get("set_ref") == old_set
        ),
        None,
    )
    new_unit = next(
        (
            item
            for item in state.implementation_units
            if item.get("id") == stage.scope_ref
            and item.get("set_ref") == state.implementation_unit_set_ref
        ),
        None,
    )
    if old_unit is None or new_unit is None:
        return False
    unit_fields = ("id", "scope", "depends_on", "repository_ref")
    if any(old_unit.get(key) != new_unit.get(key) for key in unit_fields):
        return False
    events = repository.events.read_all()
    artifacts: dict[str, tuple[int, ArtifactCandidate]] = {}
    for event in events:
        raw = event.payload.get("artifact")
        if event.type == "artifact.proposed" and isinstance(raw, Mapping):
            candidate = ArtifactCandidate.from_mapping(raw)
            artifacts[candidate.id] = (event.sequence, candidate)
    old = artifacts.get(str(old_unit["technical_discovery_ref"]))
    new = artifacts.get(str(new_unit["technical_discovery_ref"]))
    if old is None or new is None:
        return False
    # A governed finding is also a relevant input even if an upstream revision
    # republishes identical payloads. Unscoped findings cannot prove any unit
    # unaffected. Only gaps between the consumed and current discovery count.
    for event in events:
        if event.type != "gap.recorded" or not old[0] < event.sequence < new[0]:
            continue
        gap = event.payload.get("gap", {})
        if isinstance(gap, Mapping):
            affected = gap.get("affected_scope_refs", [])
            if not affected or stage.scope_ref in affected:
                return False
    if {key: value for key, value in old[1].payload.items() if key != "implementation_units"} != {
        key: value for key, value in new[1].payload.items() if key != "implementation_units"
    }:
        return False
    if not new[1].stage_instance_id:
        return False
    producer = runtime.catalog.lifecycle.stage(state.stage(new[1].stage_instance_id).stage_id)
    required = set(producer.required_inputs)
    pending = list(required)
    while pending:
        ref = pending.pop()
        for upstream in runtime.catalog.lifecycle.stages:
            if ref in upstream.outputs:
                for input_ref in upstream.required_inputs:
                    if input_ref not in required:
                        required.add(input_ref)
                        pending.append(input_ref)

    def inputs_at(sequence: int) -> dict[str, str]:
        snapshots: dict[str, str] = {}
        for event in events:
            if event.sequence >= sequence:
                break
            if event.type == "artifact.approved":
                artifact = artifacts.get(str(event.payload.get("artifact_id", "")))
                if artifact is not None:
                    candidate = artifact[1]
                    ref = f"{candidate.contract_id}@{candidate.contract_version}"
                    if ref in required:
                        snapshots[ref] = content_checksum(
                            {"payload": candidate.payload, "relations": candidate.relations}
                        )
            elif event.type == "source.artifact.recorded":
                source = event.payload.get("source_ref", {})
                if not isinstance(source, Mapping):
                    continue
                ref = f"{source.get('type')}@{source.get('contract_version')}"
                if ref in required:
                    snapshots[ref] = str(source.get("checksum", ""))
        return snapshots

    old_inputs = inputs_at(old[0])
    new_inputs = inputs_at(new[0])
    return required.issubset(old_inputs) and old_inputs == new_inputs
