"""Demand-scoped event persistence and replay for the lifecycle Slice 0."""

from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Self

from agentsorch.contracts import Decision, Demand, content_checksum, utc_now
from agentsorch.lifecycle import (
    ArtifactCandidate,
    Gap,
    GateEvaluation,
    ImplementationUnit,
    LifecycleDefinition,
    LifecycleInstance,
    SourceArtifact,
    StageInstance,
    StageOutcome,
    Transition,
)
from agentsorch.state import StateConflictError
from agentsorch.file_lock import ProcessFileLock


class CurrentApplicabilityConflictError(RuntimeError):
    pass


DEMAND_EVENT_TYPES = frozenset(
    {
        "lifecycle.started",
        "lifecycle.definition.migrated",
        "run.started",
        "run.resumed",
        "source.artifact.recorded",
        "stage.created",
        "stage.started",
        "stage.ready",
        "execution.recorded",
        "artifact.proposed",
        "execution.output.rejected",
        "artifact.validated",
        "artifact.approved",
        "artifact.superseded",
        "gap.recorded",
        "gap.resolved",
        "gate.evaluated",
        "stage.blocked",
        "stage.outcome.recorded",
        "transition.applied",
        "transition.use.recorded",
        "lifecycle.terminated",
        "lifecycle.completed",
        "context.need.recorded",
        "context.need.status.updated",
        "pending.action.created",
        "pending.action.resolved",
        "human.input.recorded",
        "implementation-unit.identified",
        "implementation-unit-set.activated",
        "decision.recorded",
        "pending.decision.resolved",
        "context.view.recorded",
        "stage.correction.recorded",
        "legacy.run-event.imported",
        "legacy.receipt.referenced",
    }
)

SEMANTIC_DEMAND_EVENT_TYPES = frozenset(
    DEMAND_EVENT_TYPES
    - {"run.started", "run.resumed", "legacy.run-event.imported", "legacy.receipt.referenced"}
)


def is_semantic_event(event_type: str) -> bool:
    return event_type in SEMANTIC_DEMAND_EVENT_TYPES

_DEMAND_LOCKS: dict[Path, threading.RLock] = {}
_DEMAND_LOCKS_GUARD = threading.Lock()


def _demand_lock(directory: Path) -> threading.RLock:
    key = directory.resolve()
    with _DEMAND_LOCKS_GUARD:
        lock = _DEMAND_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DEMAND_LOCKS[key] = lock
        return lock


class DemandMutationLock:
    """Local process-safe lock with a platform-specific implementation boundary."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / ".mutation.lock"
        self._thread_lock = _demand_lock(directory)
        self._process_lock = ProcessFileLock(self.path)

    def __enter__(self) -> Self:
        self._thread_lock.acquire()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._process_lock.__enter__()
            return self
        except Exception:
            self._thread_lock.release()
            raise

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        del exc_type, exc, traceback
        try:
            self._process_lock.__exit__(None, None, None)
        finally:
            self._thread_lock.release()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _mapping_tuple(value: object) -> tuple[dict[str, object], ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(_mapping(item) for item in value)


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value)


def _strict_string_tuple(value: object, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise StateConflictError(f"{field} must be an array")
    if any(not isinstance(item, str) for item in value):
        raise StateConflictError(f"{field} must contain only strings")
    return tuple(value)


@dataclass(frozen=True)
class DemandEvent:
    """One immutable domain event in a Demand-owned ordered event stream."""

    id: str
    sequence: int
    demand_id: str
    state_version: int
    type: str
    payload: dict[str, object]
    run_id: str
    timestamp: str
    event_schema_version: int = 1
    lifecycle_instance_id: str | None = None
    stage_instance_id: str | None = None
    execution_id: str | None = None
    causation_id: str | None = None
    correlation_id: str | None = None

    @classmethod
    def create(
        cls,
        *,
        sequence: int,
        demand_id: str,
        state_version: int,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> DemandEvent:
        if event_type not in DEMAND_EVENT_TYPES:
            raise ValueError(f"unsupported demand event type: {event_type}")
        return cls(
            id=f"demand-event_{uuid.uuid4().hex}",
            sequence=sequence,
            demand_id=demand_id,
            state_version=state_version,
            type=event_type,
            payload=_mapping(payload),
            run_id=run_id,
            timestamp=utc_now(),
            lifecycle_instance_id=lifecycle_instance_id,
            stage_instance_id=stage_instance_id,
            execution_id=execution_id,
            causation_id=causation_id,
            correlation_id=correlation_id,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> DemandEvent:
        return cls(
            id=str(data["id"]),
            sequence=int(str(data["sequence"])),
            demand_id=str(data["demand_id"]),
            state_version=int(str(data["state_version"])),
            type=str(data["type"]),
            payload=_mapping(data.get("payload", {})),
            run_id=str(data["run_id"]),
            timestamp=str(data["timestamp"]),
            event_schema_version=int(str(data.get("event_schema_version", 1))),
            lifecycle_instance_id=_optional_string(data.get("lifecycle_instance_id")),
            stage_instance_id=_optional_string(data.get("stage_instance_id")),
            execution_id=_optional_string(data.get("execution_id")),
            causation_id=_optional_string(data.get("causation_id")),
            correlation_id=_optional_string(data.get("correlation_id")),
        )

    def to_mapping(self) -> dict[str, object]:
        data = asdict(self)
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True)
class CanonicalDemandState:
    """Replayable operational projection for one Demand aggregate."""

    demand_id: str
    lifecycle_instance: LifecycleInstance
    state_version: int
    event_sequence: int = 0
    demand_status: str = "active"
    state_schema_version: int = 3
    run_ids: tuple[str, ...] = ()
    source_artifact_refs: tuple[dict[str, object], ...] = ()
    stage_instances: tuple[StageInstance, ...] = ()
    execution_refs: tuple[dict[str, object], ...] = ()
    artifact_refs: tuple[dict[str, object], ...] = ()
    validation_refs: tuple[dict[str, object], ...] = ()
    approved_artifact_ids: tuple[str, ...] = ()
    gate_evaluations: tuple[GateEvaluation, ...] = ()
    stage_outcomes: tuple[StageOutcome, ...] = ()
    transitions: tuple[Transition, ...] = ()
    legacy_event_refs: tuple[dict[str, object], ...] = ()
    legacy_receipt_refs: tuple[dict[str, object], ...] = ()
    context_need_refs: tuple[dict[str, object], ...] = ()
    pending_actions: tuple[dict[str, object], ...] = ()
    human_input_refs: tuple[dict[str, object], ...] = ()
    decision_refs: tuple[dict[str, object], ...] = ()
    context_view_refs: tuple[dict[str, object], ...] = ()
    correction_attempts: tuple[dict[str, object], ...] = ()
    gap_refs: tuple[dict[str, object], ...] = ()
    transition_uses: tuple[dict[str, object], ...] = ()
    implementation_units: tuple[dict[str, object], ...] = ()
    implementation_unit_sets: tuple[dict[str, object], ...] = ()
    implementation_unit_set_ref: str = ""
    implementation_unit_set_members: tuple[str, ...] = ()
    updated_at: str = ""
    checksum: str = ""

    @classmethod
    def initial(
        cls,
        *,
        demand: Demand,
        lifecycle_instance: LifecycleInstance,
        state_schema_version: int = 3,
    ) -> CanonicalDemandState:
        return cls(
            demand_id=demand.id,
            lifecycle_instance=lifecycle_instance,
            state_version=0,
            state_schema_version=state_schema_version,
            updated_at=lifecycle_instance.created_at,
        ).with_checksum()

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> CanonicalDemandState:
        return cls(
            demand_id=str(data["demand_id"]),
            lifecycle_instance=LifecycleInstance.from_mapping(
                _mapping(data.get("lifecycle_instance", {}))
            ),
            state_version=int(str(data["state_version"])),
            event_sequence=int(str(data.get("event_sequence", 0))),
            demand_status=str(data.get("demand_status", "active")),
            state_schema_version=int(str(data.get("state_schema_version", 3))),
            run_ids=_string_tuple(data.get("run_ids", [])),
            source_artifact_refs=_mapping_tuple(data.get("source_artifact_refs", [])),
            stage_instances=tuple(
                StageInstance.from_mapping(item)
                for item in _mapping_tuple(data.get("stage_instances", []))
            ),
            execution_refs=_mapping_tuple(data.get("execution_refs", [])),
            artifact_refs=_mapping_tuple(data.get("artifact_refs", [])),
            validation_refs=_mapping_tuple(data.get("validation_refs", [])),
            approved_artifact_ids=_string_tuple(data.get("approved_artifact_ids", [])),
            gate_evaluations=tuple(
                GateEvaluation.from_mapping(item)
                for item in _mapping_tuple(data.get("gate_evaluations", []))
            ),
            stage_outcomes=tuple(
                StageOutcome.from_mapping(item)
                for item in _mapping_tuple(data.get("stage_outcomes", []))
            ),
            transitions=tuple(
                Transition.from_mapping(item)
                for item in _mapping_tuple(data.get("transitions", []))
            ),
            legacy_event_refs=_mapping_tuple(data.get("legacy_event_refs", [])),
            legacy_receipt_refs=_mapping_tuple(data.get("legacy_receipt_refs", [])),
            context_need_refs=_mapping_tuple(data.get("context_need_refs", [])),
            pending_actions=_mapping_tuple(data.get("pending_actions", [])),
            human_input_refs=_mapping_tuple(data.get("human_input_refs", [])),
            decision_refs=_mapping_tuple(data.get("decision_refs", [])),
            context_view_refs=_mapping_tuple(data.get("context_view_refs", [])),
            correction_attempts=_mapping_tuple(data.get("correction_attempts", [])),
            gap_refs=_mapping_tuple(data.get("gap_refs", [])),
            transition_uses=_mapping_tuple(data.get("transition_uses", [])),
            implementation_units=_mapping_tuple(data.get("implementation_units", [])),
            implementation_unit_sets=_mapping_tuple(data.get("implementation_unit_sets", [])),
            implementation_unit_set_ref=str(data.get("implementation_unit_set_ref", "")),
            implementation_unit_set_members=_string_tuple(
                data.get("implementation_unit_set_members", [])
            ),
            updated_at=str(data.get("updated_at", "")),
            checksum=str(data.get("checksum", "")),
        )

    def to_mapping(self, *, include_checksum: bool = True) -> dict[str, object]:
        data: dict[str, object] = {
            "state_schema_version": self.state_schema_version,
            "demand_id": self.demand_id,
            "lifecycle_instance": self.lifecycle_instance.to_mapping(),
            "state_version": self.state_version,
            "event_sequence": self.event_sequence,
            "demand_status": self.demand_status,
            "run_ids": list(self.run_ids),
            "source_artifact_refs": list(self.source_artifact_refs),
            "stage_instances": [item.to_mapping() for item in self.stage_instances],
            "execution_refs": list(self.execution_refs),
            "artifact_refs": list(self.artifact_refs),
            "validation_refs": list(self.validation_refs),
            "approved_artifact_ids": list(self.approved_artifact_ids),
            "gate_evaluations": [item.to_mapping() for item in self.gate_evaluations],
            "stage_outcomes": [item.to_mapping() for item in self.stage_outcomes],
            "transitions": [item.to_mapping() for item in self.transitions],
            "legacy_event_refs": list(self.legacy_event_refs),
            "legacy_receipt_refs": list(self.legacy_receipt_refs),
            "implementation_units": list(self.implementation_units),
            "updated_at": self.updated_at,
        }
        if include_checksum:
            data["checksum"] = self.checksum
        if self.state_schema_version >= 4:
            data.update(
                {
                    "context_need_refs": list(self.context_need_refs),
                    "pending_actions": list(self.pending_actions),
                    "human_input_refs": list(self.human_input_refs),
                    "context_view_refs": list(self.context_view_refs),
                    "correction_attempts": list(self.correction_attempts),
                }
            )
        if self.state_schema_version >= 5:
            data.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses), "decision_refs": list(self.decision_refs)})
            if self.state_schema_version >= 6:
                data.update(
                    {
                        "implementation_unit_sets": list(self.implementation_unit_sets),
                        "implementation_unit_set_ref": self.implementation_unit_set_ref,
                        "implementation_unit_set_members": list(
                            self.implementation_unit_set_members
                        ),
                    }
                )
            return data
        if self.state_schema_version >= 4:
            return data
        return {key: value for key, value in data.items() if key not in {"context_need_refs", "pending_actions", "human_input_refs", "context_view_refs", "correction_attempts"}}

    def with_checksum(self) -> CanonicalDemandState:
        return replace(self, checksum=content_checksum(self.to_mapping(include_checksum=False)))

    @property
    def semantic_checksum(self) -> str:
        """Stable identity of governed work, excluding run/audit metadata."""

        lifecycle = self.lifecycle_instance.to_mapping()
        lifecycle.pop("created_at", None)
        semantic = {
            "demand_id": self.demand_id,
            "demand_status": self.demand_status,
            "lifecycle_instance": lifecycle,
            "source_artifact_refs": list(self.source_artifact_refs),
            "stage_instances": [
                {key: value for key, value in item.to_mapping().items() if key != "created_at"}
                for item in self.stage_instances
            ],
            "artifact_refs": list(self.artifact_refs),
            "validation_refs": list(self.validation_refs),
            "approved_artifact_ids": list(self.approved_artifact_ids),
            "gate_evaluations": [item.to_mapping() for item in self.gate_evaluations],
            "stage_outcomes": [item.to_mapping() for item in self.stage_outcomes],
            "transitions": [item.to_mapping() for item in self.transitions],
        }
        if self.state_schema_version >= 4:
            semantic.update(
                {
                    "context_need_refs": list(self.context_need_refs),
                    "pending_actions": list(self.pending_actions),
                    "human_input_refs": list(self.human_input_refs),
                    "context_view_refs": list(self.context_view_refs),
                    "correction_attempts": list(self.correction_attempts),
                    "legacy_event_refs": list(self.legacy_event_refs),
                    "legacy_receipt_refs": list(self.legacy_receipt_refs),
                    "implementation_units": list(self.implementation_units),
                }
            )
        if self.state_schema_version >= 5:
            semantic.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses), "decision_refs": list(self.decision_refs)})
        if self.state_schema_version >= 6:
            semantic.update(
                {
                    "implementation_unit_sets": list(self.implementation_unit_sets),
                    "implementation_unit_set_ref": self.implementation_unit_set_ref,
                    "implementation_unit_set_members": list(
                        self.implementation_unit_set_members
                    ),
                }
            )
        return content_checksum(semantic)

    def current_applicable_implementation_units(self) -> tuple[ImplementationUnit, ...]:
        if self.state_schema_version < 6 or not self.implementation_unit_set_ref:
            return ()
        units = tuple(
            ImplementationUnit.from_mapping(item)
            for item in self.implementation_units
            if item.get("set_ref") == self.implementation_unit_set_ref
        )
        expected = set(self.implementation_unit_set_members)
        actual = {item.id for item in units}
        if actual != expected or len(units) != len(expected):
            raise StateConflictError("current ImplementationUnit set is incomplete or ambiguous")
        activation = next(
            (
                item
                for item in self.implementation_unit_sets
                if item.get("set_ref") == self.implementation_unit_set_ref
            ),
            None,
        )
        if activation is None or set(_string_tuple(activation.get("members", []))) != expected:
            raise StateConflictError("current ImplementationUnit set lacks immutable activation state")
        return tuple(sorted(units, key=lambda item: item.id))

    def current_applicable_stage_instance(self, stage_ref: str, scope_ref: str = "") -> StageInstance:
        """Return the current lineage head for one ``(stage_ref, scope_ref)`` key.

        Fan-out causal-set applicability is a configured-runtime concern because
        ``StageDefinition`` and ``stage.created`` causation metadata are not part
        of the canonical StageInstance value.
        """

        candidates = tuple(
            item
            for item in self.stage_instances
            if item.stage_id == stage_ref and item.scope_ref == scope_ref
        )
        superseded = {
            item.supersedes_stage_instance_ref
            for item in candidates
            if item.supersedes_stage_instance_ref
        }
        current = tuple(item for item in candidates if item.id not in superseded)
        if not current:
            raise ValueError(f"no current applicable stage for {stage_ref!r}/{scope_ref!r}")
        if len(current) > 1:
            raise CurrentApplicabilityConflictError(
                f"multiple current applicable stages for {stage_ref!r}/{scope_ref!r}"
            )
        return current[0]

    def current_applicable_stage_instances(
        self, stage_ref: str | None = None
    ) -> tuple[StageInstance, ...]:
        """Return lineage heads keyed by ``(stage_ref, scope_ref)``.

        Callers that execute configured fan-out stages must additionally apply
        the current causal-set applicability rule.
        """

        keys = {
            (item.stage_id, item.scope_ref)
            for item in self.stage_instances
            if stage_ref is None or item.stage_id == stage_ref
        }
        return tuple(
            sorted(
                (
                    self.current_applicable_stage_instance(stage_id, scope_ref)
                    for stage_id, scope_ref in keys
                ),
                key=lambda item: (item.stage_id, item.scope_ref, item.id),
            )
        )

    def current_applicable_artifact_refs(self, stage_instance_id: str, contract_ref: str) -> tuple[dict[str, object], ...]:
        contract_id, contract_version = contract_ref.rsplit("@", 1)
        return tuple(
            item for item in self.artifact_refs
            if item.get("stage_instance_id") == stage_instance_id
            and item.get("contract_id") == contract_id
            and str(item.get("contract_version")) == contract_version
            and item.get("status") != "superseded"
        )

    def stage(self, stage_id: str) -> StageInstance:
        for stage in self.stage_instances:
            if stage.id == stage_id:
                return stage
        raise ValueError(f"unknown stage instance: {stage_id}")


class DemandStateReducer:
    """Pure reducer for all supported Demand lifecycle domain events."""

    def reduce(self, state: CanonicalDemandState, event: DemandEvent) -> CanonicalDemandState:
        if event.demand_id != state.demand_id:
            raise ValueError("event demand does not match canonical demand state")
        expected_sequence = state.event_sequence + 1
        if event.sequence != expected_sequence:
            raise StateConflictError(
                f"event {event.id} has sequence {event.sequence}, expected {expected_sequence}"
            )
        expected = state.state_version + (1 if is_semantic_event(event.type) else 0)
        if event.state_version != expected:
            raise StateConflictError(
                f"event {event.id} targets state {event.state_version}, expected {expected}"
            )
        if event.type not in DEMAND_EVENT_TYPES:
            raise ValueError(f"unsupported demand event type: {event.type}")

        lifecycle = state.lifecycle_instance
        demand_status = state.demand_status
        run_ids = state.run_ids
        source_refs = state.source_artifact_refs
        stages = state.stage_instances
        executions = state.execution_refs
        artifacts = state.artifact_refs
        validations = state.validation_refs
        approved = state.approved_artifact_ids
        gates = state.gate_evaluations
        outcomes = state.stage_outcomes
        transitions = state.transitions
        legacy = state.legacy_event_refs
        legacy_receipts = state.legacy_receipt_refs
        context_needs = state.context_need_refs
        pending_actions = state.pending_actions
        human_inputs = state.human_input_refs
        decisions = state.decision_refs
        context_views = state.context_view_refs
        correction_attempts = state.correction_attempts
        gaps = state.gap_refs
        transition_uses = state.transition_uses
        implementation_units = state.implementation_units
        implementation_unit_sets = state.implementation_unit_sets
        implementation_unit_set_ref = state.implementation_unit_set_ref
        implementation_unit_set_members = state.implementation_unit_set_members
        state_schema_version = state.state_schema_version

        def validate_decision_evidence(decision: Decision) -> None:
            governed = {
                str(item["id"])
                for item in source_refs
                if item.get("id")
            }
            governed.update(approved)
            governed.update(
                str(item["id"])
                for item in human_inputs
                if item.get("id")
            )
            governed.update(
                str(item["id"])
                for item in decisions
                if item.get("id")
            )
            for view in context_views:
                governed.update(_string_tuple(view.get("evidence_refs", [])))
            unknown = tuple(ref for ref in decision.evidence_refs if ref not in governed)
            if unknown:
                raise StateConflictError(f"Decision evidence is not governed: {unknown!r}")

        def validate_pending_action_created(action: Mapping[str, object]) -> None:
            if state_schema_version < 5:
                return
            action_type = str(action.get("type", ""))
            common_required = {"id", "type", "status", "stage_instance_id"}
            if action_type == "human_input":
                required = common_required | {"context_need_id"}
                allowed = required | {"resolved_by"}
                string_fields = ("id", "stage_instance_id", "context_need_id")
            elif action_type == "human_decision":
                required = common_required | {"candidate_statement", "evidence_refs"}
                allowed = required | {"resolved_by"}
                string_fields = ("id", "stage_instance_id", "candidate_statement")
            else:
                raise StateConflictError(f"unsupported PendingAction type: {action_type!r}")

            missing = tuple(sorted(required - set(action)))
            if missing:
                raise StateConflictError(
                    f"v5 PendingAction missing required fields: {missing!r}"
                )
            unexpected = tuple(sorted(set(action) - allowed))
            if unexpected:
                raise StateConflictError(
                    f"v5 PendingAction has unexpected fields: {unexpected!r}"
                )
            if str(action.get("status", "")) != "open":
                raise StateConflictError("pending.action.created requires open status")
            if "resolved_by" in action:
                raise StateConflictError("open PendingAction must not declare resolved_by")
            for field in string_fields:
                value = action.get(field)
                if not isinstance(value, str):
                    raise StateConflictError(
                        f"v5 PendingAction {field} must be a string"
                    )
                if not value.strip():
                    raise StateConflictError(
                        f"v5 PendingAction {field} must not be empty"
                    )
            if action_type == "human_decision":
                evidence = action.get("evidence_refs")
                if not isinstance(evidence, list):
                    raise StateConflictError(
                        "v5 human_decision PendingAction evidence_refs must be an array"
                    )
                if any(not isinstance(item, str) for item in evidence):
                    raise StateConflictError(
                        "v5 human_decision PendingAction evidence_refs must contain only strings"
                    )
                if len(evidence) != len(set(evidence)):
                    raise StateConflictError("PendingAction evidence refs must be unique")

        if event.type == "lifecycle.started":
            lifecycle = replace(lifecycle, status="active")
        elif event.type == "lifecycle.definition.migrated":
            from_checksum = str(event.payload["from_definition_checksum"])
            to_checksum = str(event.payload["to_definition_checksum"])
            if lifecycle.definition_checksum not in {from_checksum, to_checksum}:
                raise StateConflictError("lifecycle migration source checksum mismatch")
            state_schema_version = int(str(event.payload["state_schema_version"]))
            if state_schema_version not in {5, 6}:
                raise StateConflictError("unsupported lifecycle migration target state schema")
            lifecycle = replace(
                lifecycle,
                definition_checksum=to_checksum,
                definition_version=int(str(event.payload["definition_version"])),
            )
            stages = tuple(
                StageInstance.from_mapping(item)
                for item in _mapping_tuple(event.payload.get("stage_instances", []))
            )
            artifacts = _mapping_tuple(event.payload.get("artifact_refs", []))
            demand_status = "active"
        elif event.type in {"run.started", "run.resumed"}:
            run_ids = _append_unique_strings(run_ids, event.run_id)
        elif event.type == "source.artifact.recorded":
            source_ref = _mapping(event.payload.get("source_ref", {}))
            if not source_ref and event.payload.get("source_artifact") is not None:
                source = SourceArtifact.from_mapping(
                    _mapping(event.payload.get("source_artifact", {}))
                )
                source_ref = {
                    "id": source.id,
                    "type": source.type,
                    "source": source.source,
                    "revision": source.revision,
                    "provenance": source.provenance,
                    "checksum": source.checksum,
                    "contract_version": source.contract_version,
                    "media_type": source.media_type,
                    "content_ref": source.content_ref,
                    "store_ref": f"sources/{source.id}.json",
                }
            if "content" in source_ref or not source_ref.get("id"):
                raise ValueError("source artifact event must contain a governed source reference")
            source_refs = _append_unique_mapping(
                source_refs,
                source_ref,
                key="id",
            )
        elif event.type == "stage.created":
            stage = StageInstance.from_mapping(_mapping(event.payload.get("stage_instance", {})))
            if any(item.id == stage.id for item in stages):
                raise StateConflictError(f"stage instance already exists: {stage.id}")
            if stage.lifecycle_instance_id != lifecycle.id:
                raise StateConflictError("stage instance belongs to another lifecycle instance")
            same_key = tuple(
                item for item in stages
                if item.stage_id == stage.stage_id and item.scope_ref == stage.scope_ref
            )
            if stage.supersedes_stage_instance_ref is None:
                if same_key:
                    raise StateConflictError("new stage lineage head must supersede the current head")
                if stage.visit != 1:
                    raise StateConflictError("first stage lineage occurrence must use visit=1")
            else:
                prior = next(
                    (item for item in same_key if item.id == stage.supersedes_stage_instance_ref),
                    None,
                )
                if prior is None:
                    raise StateConflictError("superseded stage instance is not a governed same-key predecessor")
                superseded_ids = {
                    item.supersedes_stage_instance_ref
                    for item in same_key
                    if item.supersedes_stage_instance_ref
                }
                current = tuple(item for item in same_key if item.id not in superseded_ids)
                if len(current) != 1 or current[0].id != prior.id:
                    raise StateConflictError("stage revisit must supersede the unique current lineage head")
                if stage.visit != prior.visit + 1:
                    raise StateConflictError("stage revisit visit must increment the predecessor visit")
            stages = _append_stage(stages, stage)
        elif event.type == "stage.started":
            stage_id = str(event.payload["stage_instance_id"])
            current_stage = next(
                (item for item in stages if item.id == stage_id),
                None,
            )
            if current_stage is None:
                raise ValueError(f"unknown stage instance: {stage_id}")
            if current_stage.status != "ready":
                raise StateConflictError(
                    f"stage claim requires READY stage, got {current_stage.status}"
                )
            stages = _replace_stage_status(stages, stage_id, "running")
        elif event.type == "stage.ready":
            stages = _replace_stage_status(stages, str(event.payload["stage_instance_id"]), "ready")
        elif event.type == "execution.recorded":
            executions = _append_unique_mapping(
                executions, _mapping(event.payload.get("execution", {})), key="id"
            )
        elif event.type == "artifact.proposed":
            artifact = ArtifactCandidate.from_mapping(_mapping(event.payload.get("artifact", {})))
            if state_schema_version >= 5:
                if not artifact.stage_instance_id or not any(
                    item.id == artifact.stage_instance_id for item in stages
                ):
                    raise StateConflictError("v5 artifact requires a governed producer StageInstance")
                producer_stage = next(
                    item for item in stages if item.id == artifact.stage_instance_id
                )
                if artifact.supersedes_artifact_ref is None:
                    if artifact.artifact_revision != 1:
                        raise StateConflictError("first artifact revision must be 1")
                else:
                    predecessor = next(
                        (item for item in artifacts if item.get("id") == artifact.supersedes_artifact_ref),
                        None,
                    )
                    if predecessor is None:
                        raise StateConflictError("artifact supersession predecessor is not governed")
                    if predecessor.get("status") == "superseded":
                        raise StateConflictError("artifact supersession predecessor is already superseded")
                    if any(
                        item.get("supersedes_artifact_ref") == artifact.supersedes_artifact_ref
                        for item in artifacts
                    ):
                        raise StateConflictError("artifact supersession would fork an existing lineage")
                    if (
                        predecessor.get("contract_id") != artifact.contract_id
                        or int(str(predecessor.get("contract_version"))) != artifact.contract_version
                    ):
                        raise StateConflictError("artifact supersession must preserve contract identity")
                    ancestor_ids: set[str] = set()
                    ancestor_id = producer_stage.supersedes_stage_instance_ref
                    while ancestor_id is not None:
                        if ancestor_id in ancestor_ids:
                            raise StateConflictError("artifact producer StageInstance lineage contains a cycle")
                        ancestor_ids.add(ancestor_id)
                        ancestor = next(
                            (item for item in stages if item.id == ancestor_id),
                            None,
                        )
                        if ancestor is None:
                            raise StateConflictError("artifact producer StageInstance lineage is broken")
                        ancestor_id = ancestor.supersedes_stage_instance_ref
                    predecessor_stage_id = str(predecessor.get("stage_instance_id", ""))
                    if predecessor_stage_id not in {producer_stage.id, *ancestor_ids}:
                        raise StateConflictError(
                            "artifact supersession predecessor is outside producer StageInstance lineage"
                        )
                    expected_revision = int(str(predecessor.get("artifact_revision", 1))) + 1
                    if artifact.artifact_revision != expected_revision:
                        raise StateConflictError("artifact revision must increment its predecessor")
            artifact_ref: dict[str, object] = {
                "id": artifact.id,
                "execution_id": artifact.execution_id,
                "contract_id": artifact.contract_id,
                "contract_version": artifact.contract_version,
                "checksum": artifact.checksum,
                "status": "proposed",
            }
            if artifact.stage_instance_id or artifact.artifact_revision != 1 or artifact.supersedes_artifact_ref:
                artifact_ref.update(
                    {
                        "stage_instance_id": artifact.stage_instance_id,
                        "artifact_revision": artifact.artifact_revision,
                        "supersedes_artifact_ref": artifact.supersedes_artifact_ref,
                    }
                )
            artifacts = _append_unique_mapping(artifacts, artifact_ref, key="id")
        elif event.type == "artifact.validated":
            validation = _mapping(event.payload.get("validation", {}))
            validations = _append_unique_mapping(validations, validation, key="id")
            if bool(validation.get("valid")):
                artifacts = _replace_artifact_status(
                    artifacts, str(validation["artifact_id"]), "validated"
                )
        elif event.type == "artifact.approved":
            artifact_id = str(event.payload["artifact_id"])
            approved = _append_unique_strings(approved, artifact_id)
            artifacts = _replace_artifact_status(artifacts, artifact_id, "approved")
        elif event.type == "artifact.superseded":
            artifact_id = str(event.payload["artifact_id"])
            predecessor = next(
                (item for item in artifacts if item.get("id") == artifact_id),
                None,
            )
            replacement = next(
                (
                    item for item in artifacts
                    if item.get("id") == event.causation_id
                    and item.get("supersedes_artifact_ref") == artifact_id
                ),
                None,
            )
            if predecessor is None:
                raise StateConflictError("cannot supersede an unknown Artifact")
            if predecessor.get("status") == "superseded":
                raise StateConflictError("Artifact is already superseded")
            if replacement is None:
                raise StateConflictError("artifact.superseded requires the causal replacement Artifact")
            artifacts = _replace_artifact_status(artifacts, artifact_id, "superseded")
            approved = tuple(item for item in approved if item != artifact_id)
        elif event.type == "gap.recorded":
            gap = Gap.from_mapping(_mapping(event.payload.get("gap", {})))
            if gap.status != "open":
                raise ValueError("gap.recorded requires a canonical open Gap")
            gaps = _append_unique_mapping(gaps, gap.to_mapping(), key="id")
        elif event.type == "gap.resolved":
            gap_id = str(event.payload["gap_id"])
            existing_gap = next(
                (item for item in gaps if str(item.get("id", "")) == gap_id),
                None,
            )
            if existing_gap is None:
                raise ValueError(f"unknown governed reference: {gap_id}")
            resolved_gap = Gap.from_mapping(existing_gap).with_status("resolved")
            gaps = _replace_mapping_by_id(gaps, gap_id, resolved_gap.to_mapping())
        elif event.type == "gate.evaluated":
            gate = GateEvaluation.from_mapping(_mapping(event.payload.get("gate_evaluation", {})))
            gates = _append_gate(gates, gate)
        elif event.type == "stage.blocked":
            stages = _replace_stage_status(
                stages, str(event.payload["stage_instance_id"]), "blocked"
            )
        elif event.type == "stage.outcome.recorded":
            outcome = StageOutcome.from_mapping(_mapping(event.payload.get("stage_outcome", {})))
            outcomes = _append_outcome(outcomes, outcome)
            stages = _replace_stage_status(stages, outcome.stage_instance_id, outcome.status)
        elif event.type == "transition.applied":
            transition = Transition.from_mapping(_mapping(event.payload.get("transition", {})))
            transitions = _append_transition(transitions, transition)
        elif event.type == "transition.use.recorded":
            transition_uses = _replace_or_append_mapping_by_id(
                transition_uses,
                _mapping(event.payload.get("transition_use", {})),
                key="transition_definition_id",
            )
        elif event.type == "context.need.recorded":
            context_needs = _append_unique_mapping(
                context_needs, _mapping(event.payload.get("context_need", {})), key="id"
            )
        elif event.type == "context.need.status.updated":
            context_needs = _replace_mapping_by_id(
                context_needs,
                str(event.payload["context_need_id"]),
                {"status": str(event.payload["status"]), "evidence_refs": event.payload.get("evidence_refs", [])},
            )
        elif event.type == "pending.action.created":
            pending_action = _mapping(event.payload.get("pending_action", {}))
            validate_pending_action_created(pending_action)
            pending_actions = _append_unique_mapping(
                pending_actions, pending_action, key="id"
            )
        elif event.type == "pending.action.resolved":
            pending_actions = _replace_mapping_by_id(
                pending_actions,
                str(event.payload["pending_action_id"]),
                {"status": "resolved", "resolved_by": str(event.payload.get("resolved_by", ""))},
            )
        elif event.type == "human.input.recorded":
            human_inputs = _append_unique_mapping(
                human_inputs, _mapping(event.payload.get("human_input", {})), key="id"
            )
        elif event.type == "implementation-unit.identified":
            if state_schema_version < 6:
                raise StateConflictError(
                    "ImplementationUnit events require CanonicalDemandState v6"
                )
            unit = ImplementationUnit.from_mapping(
                _mapping(event.payload.get("implementation_unit", {}))
            )
            if unit.demand_ref != state.demand_id or not unit.checksum_is_valid():
                raise StateConflictError("ImplementationUnit identity/checksum is invalid")
            if event.correlation_id != unit.set_ref:
                raise StateConflictError("ImplementationUnit set correlation is invalid")
            if event.causation_id != unit.technical_discovery_ref:
                raise StateConflictError("ImplementationUnit discovery causation is invalid")
            producer_stage_ref = str(
                unit.provenance.get("producer_stage_instance_ref", "")
            )
            if not producer_stage_ref or event.stage_instance_id != producer_stage_ref:
                raise StateConflictError("ImplementationUnit producer causation is invalid")
            discovery = next(
                (
                    item
                    for item in artifacts
                    if item.get("id") == unit.technical_discovery_ref
                    and item.get("status") == "approved"
                    and item.get("stage_instance_id") == producer_stage_ref
                ),
                None,
            )
            if discovery is None:
                raise StateConflictError(
                    "ImplementationUnit requires an approved governing discovery"
                )
            existing_unit = next(
                (
                    item
                    for item in implementation_units
                    if item.get("id") == unit.id
                    and item.get("set_ref") == unit.set_ref
                ),
                None,
            )
            activated_set = next(
                (
                    item
                    for item in implementation_unit_sets
                    if item.get("set_ref") == unit.set_ref
                ),
                None,
            )
            if activated_set is not None:
                members = set(_string_tuple(activated_set.get("members", [])))
                if unit.id not in members or existing_unit is None:
                    raise StateConflictError(
                        "activated ImplementationUnit set membership is immutable"
                    )
                if existing_unit.get("checksum") != unit.checksum:
                    raise StateConflictError(
                        "activated ImplementationUnit set member is immutable"
                    )
            elif existing_unit is not None and existing_unit.get("checksum") != unit.checksum:
                raise StateConflictError(
                    "ImplementationUnit identity conflicts within one set"
                )
            if existing_unit is None:
                implementation_units = (*implementation_units, unit.to_mapping())
        elif event.type == "implementation-unit-set.activated":
            if state_schema_version < 6:
                raise StateConflictError(
                    "ImplementationUnit set activation requires CanonicalDemandState v6"
                )
            set_ref = str(event.payload.get("set_ref", "")).strip()
            members = tuple(
                sorted(
                    _strict_string_tuple(
                        event.payload.get("members", []),
                        field="ImplementationUnit set activation members",
                    )
                )
            )
            technical_discovery_ref = str(
                event.payload.get("technical_discovery_ref", "")
            ).strip()
            producer_stage_ref = str(
                event.payload.get("producer_stage_instance_ref", "")
            ).strip()
            if not set_ref or not members or not technical_discovery_ref or not producer_stage_ref:
                raise StateConflictError(
                    "ImplementationUnit set activation identity is incomplete"
                )
            if len(members) != len(set(members)) or any(not item for item in members):
                raise StateConflictError(
                    "ImplementationUnit set activation members are invalid"
                )
            if event.correlation_id != set_ref or event.causation_id != technical_discovery_ref:
                raise StateConflictError(
                    "ImplementationUnit set activation causation is invalid"
                )
            if event.stage_instance_id != producer_stage_ref:
                raise StateConflictError(
                    "ImplementationUnit set activation producer is invalid"
                )
            discovery = next(
                (
                    item
                    for item in artifacts
                    if item.get("id") == technical_discovery_ref
                    and item.get("status") == "approved"
                    and item.get("stage_instance_id") == producer_stage_ref
                ),
                None,
            )
            if discovery is None:
                raise StateConflictError(
                    "ImplementationUnit set activation requires an approved discovery"
                )
            materialized = tuple(
                ImplementationUnit.from_mapping(item)
                for item in implementation_units
                if item.get("set_ref") == set_ref
            )
            actual_members = tuple(item.id for item in materialized)
            if (
                len(materialized) != len(set(actual_members))
                or set(actual_members) != set(members)
            ):
                raise StateConflictError(
                    "ImplementationUnit set activation is incomplete or ambiguous"
                )
            for unit in materialized:
                if (
                    unit.demand_ref != state.demand_id
                    or unit.technical_discovery_ref != technical_discovery_ref
                    or unit.provenance.get("producer_stage_instance_ref")
                    != producer_stage_ref
                    or not unit.checksum_is_valid()
                ):
                    raise StateConflictError(
                        "ImplementationUnit set member provenance/checksum is invalid"
                    )
                if not set(unit.depends_on).issubset(members):
                    raise StateConflictError(
                        "ImplementationUnit relationship target is not governed"
                    )
            activation_record: dict[str, object] = {
                "set_ref": set_ref,
                "members": list(members),
                "technical_discovery_ref": technical_discovery_ref,
                "producer_stage_instance_ref": producer_stage_ref,
            }
            activation_record["checksum"] = content_checksum(activation_record)
            prior_activation = next(
                (
                    item
                    for item in implementation_unit_sets
                    if item.get("set_ref") == set_ref
                ),
                None,
            )
            if prior_activation is not None:
                if prior_activation != activation_record:
                    raise StateConflictError(
                        "ImplementationUnit set activation changed for one set ref"
                    )
            else:
                implementation_unit_sets = (*implementation_unit_sets, activation_record)
            implementation_unit_set_ref = set_ref
            implementation_unit_set_members = members
        elif event.type == "decision.recorded":
            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))
            validate_decision_evidence(decision)
            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")
        elif event.type == "pending.decision.resolved":
            pending_action_id = str(event.payload["pending_action_id"])
            action = next(
                (
                    item for item in pending_actions
                    if item.get("id") == pending_action_id
                    and item.get("type") == "human_decision"
                ),
                None,
            )
            if action is None or action.get("status") != "open":
                raise StateConflictError("human decision PendingAction is no longer open")
            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))
            if decision.status != "accepted":
                raise StateConflictError("human decision PendingAction requires an accepted Decision")
            validate_decision_evidence(decision)
            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")
            pending_actions = _replace_mapping_by_id(
                pending_actions,
                pending_action_id,
                {"status": "resolved", "resolved_by": decision.id},
            )
        elif event.type == "context.view.recorded":
            context_view = _mapping(event.payload.get("context_view", {}))
            context_views = _append_unique_mapping(
                context_views,
                context_view
                if state_schema_version >= 6
                else {
                    key: context_view[key]
                    for key in ("id", "checksum", "evidence_refs", "coverage_lost")
                    if key in context_view
                },
                key="id",
            )
        elif event.type == "stage.correction.recorded":
            correction_attempts = _replace_or_append_mapping_by_id(
                correction_attempts,
                _mapping(event.payload.get("correction", {})),
                key="stage_instance_id",
            )
        elif event.type in {"lifecycle.terminated", "lifecycle.completed"}:
            demand_status = str(event.payload["status"])
            lifecycle = replace(lifecycle, status=demand_status)
        elif event.type == "legacy.run-event.imported":
            legacy = _append_unique_mapping(
                legacy, _mapping(event.payload.get("legacy_event", {})), key="id"
            )
        elif event.type == "legacy.receipt.referenced":
            legacy_receipts = _append_unique_mapping(
                legacy_receipts, _mapping(event.payload.get("legacy_receipt", {})), key="checksum"
            )

        return replace(
            state,
            lifecycle_instance=lifecycle,
            state_version=expected,
            event_sequence=event.sequence,
            demand_status=demand_status,
            run_ids=run_ids,
            source_artifact_refs=source_refs,
            stage_instances=stages,
            execution_refs=executions,
            artifact_refs=artifacts,
            validation_refs=validations,
            approved_artifact_ids=approved,
            gate_evaluations=gates,
            stage_outcomes=outcomes,
            transitions=transitions,
            legacy_event_refs=legacy,
            updated_at=event.timestamp,
            checksum="",
            legacy_receipt_refs=legacy_receipts,
            context_need_refs=context_needs,
            pending_actions=pending_actions,
            human_input_refs=human_inputs,
            decision_refs=decisions,
            context_view_refs=context_views,
            correction_attempts=correction_attempts,
            gap_refs=gaps,
            transition_uses=transition_uses,
            implementation_units=implementation_units,
            implementation_unit_sets=implementation_unit_sets,
            implementation_unit_set_ref=implementation_unit_set_ref,
            implementation_unit_set_members=implementation_unit_set_members,
            state_schema_version=state_schema_version,
        ).with_checksum()

    def replay(
        self, initial: CanonicalDemandState, events: tuple[DemandEvent, ...]
    ) -> CanonicalDemandState:
        state = initial
        for event in events:
            state = self.reduce(state, event)
        return state


class DemandEventStore:
    """Append-only demand event persistence with stream identity validation."""

    def __init__(self, path: Path, demand_id: str) -> None:
        self.path = path
        self.demand_id = demand_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def append(
        self,
        *,
        state_version: int,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> DemandEvent:
        with self._lock:
            events = self.read_all()
            event = DemandEvent.create(
                sequence=len(events) + 1,
                demand_id=self.demand_id,
                state_version=state_version,
                event_type=event_type,
                payload=payload,
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id,
                stage_instance_id=stage_instance_id,
                execution_id=execution_id,
                causation_id=causation_id,
                correlation_id=correlation_id,
            )
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event.to_mapping(), ensure_ascii=False, default=str) + "\n")
            return event

    def append_prebuilt(self, event: DemandEvent) -> DemandEvent:
        """Persist an already validated event without changing its identity/timestamp."""

        with self._lock:
            events = self.read_all()
            expected_sequence = len(events) + 1
            if event.demand_id != self.demand_id:
                raise StateConflictError("prebuilt event aggregate mismatch")
            if event.sequence != expected_sequence:
                raise StateConflictError(
                    f"prebuilt event sequence conflict: expected {expected_sequence}, got {event.sequence}"
                )
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event.to_mapping(), ensure_ascii=False, default=str) + "\n")
            return event

    def read_all(self) -> tuple[DemandEvent, ...]:
        with self._lock:
            if not self.path.is_file():
                return ()
            events: list[DemandEvent] = []
            for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"invalid demand event JSON at line {number}") from exc
                if not isinstance(raw, dict):
                    raise ValueError(f"invalid demand event object at line {number}")
                events.append(DemandEvent.from_mapping(raw))
            for sequence, event in enumerate(events, 1):
                if event.sequence != sequence:
                    raise ValueError(
                        f"demand event sequence gap: expected {sequence}, got {event.sequence}"
                    )
                if event.demand_id != self.demand_id:
                    raise ValueError(f"demand event aggregate mismatch: {event.demand_id!r}")
            return tuple(events)


class DemandStateStore:
    """JSON snapshots for a Demand aggregate, guarded by state version."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.current_path = directory / "current.json"

    def load(self) -> CanonicalDemandState:
        if not self.current_path.is_file():
            raise ValueError("canonical demand state has not been initialized")
        state = CanonicalDemandState.from_mapping(_read_json_mapping(self.current_path))
        if state.checksum != state.with_checksum().checksum:
            raise ValueError("canonical demand state checksum mismatch")
        return state

    def save(
        self,
        state: CanonicalDemandState,
        *,
        expected_state_version: int | None = None,
        expected_event_sequence: int | None = None,
    ) -> Path:
        if self.current_path.is_file() and (
            expected_state_version is not None or expected_event_sequence is not None
        ):
            current = self.load()
            if (
                expected_state_version is not None
                and current.state_version != expected_state_version
            ):
                raise StateConflictError(
                    "demand state version conflict: "
                    f"expected {expected_state_version}, got {current.state_version}"
                )
            if (
                expected_event_sequence is not None
                and current.event_sequence != expected_event_sequence
            ):
                raise StateConflictError(
                    "demand event sequence conflict: "
                    f"expected {expected_event_sequence}, got {current.event_sequence}"
                )
        checked = state.with_checksum()
        snapshot = self.directory / f"state-v{checked.state_version}.json"
        rendered = _render_json(checked.to_mapping())
        _write_atomic_text(snapshot, rendered)
        _write_atomic_text(self.current_path, rendered)
        return snapshot


@dataclass(frozen=True)
class LegacyDemandHistory:
    demand: Demand
    events: tuple[DemandEvent, ...]
    receipts: tuple[dict[str, object], ...] = ()


def upcast_legacy_run_events(
    legacy_events: tuple[object, ...], *, demand_id: str
) -> tuple[DemandEvent, ...]:
    """Purely adapt run-scoped events without mutating legacy files."""

    from agentsorch.contracts import RunEvent

    result: list[DemandEvent] = []
    for sequence, raw in enumerate(legacy_events, 1):
        if not isinstance(raw, RunEvent):
            raise ValueError("legacy history contains an unsupported event")
        legacy_mapping = raw.to_mapping()
        result.append(
            DemandEvent(
                id=f"upcast_{raw.id}",
                sequence=sequence,
                demand_id=demand_id,
                state_version=sequence,
                type="legacy.run-event.imported",
                payload={
                    "legacy_event": legacy_mapping,
                    "legacy_checksum": content_checksum(legacy_mapping),
                },
                run_id=raw.run_id,
                timestamp=raw.timestamp,
                lifecycle_instance_id=None,
                stage_instance_id=None,
                execution_id=None,
                causation_id=raw.causation_id,
                correlation_id=raw.correlation_id,
            )
        )
    return tuple(result)


def _legacy_receipt_reference(path: Path) -> dict[str, object]:
    receipt = _read_json_mapping(path)
    return {
        "source_path": str(path.resolve()),
        "checksum": content_checksum(receipt),
        "run_id": str(receipt.get("run_id", "")),
        "execution_id": str(receipt.get("execution_id", "")),
    }


def read_legacy_run_history(run_directory: Path) -> LegacyDemandHistory:
    """Read legacy run artifacts and expose a pure Demand-scoped upcast view."""

    from agentsorch.state import EventStore

    demand = Demand.from_mapping(_read_json_mapping(run_directory / "demand.json"))
    legacy_events = EventStore(run_directory / "events.jsonl", run_directory.name).read_all()
    receipts = tuple(
        _legacy_receipt_reference(path)
        for path in sorted((run_directory / "receipts").glob("*.json"))
    )
    return LegacyDemandHistory(
        demand=demand,
        events=upcast_legacy_run_events(legacy_events, demand_id=demand.id),
        receipts=receipts,
    )


class DemandRepository:
    """Coordinates demand-owned events, snapshots and separately addressable run audit."""

    def __init__(self, workspace: Path, demand_id: str) -> None:
        self.directory = workspace.resolve() / ".agentsorch" / "demands" / demand_id
        self.directory.mkdir(parents=True, exist_ok=True)
        self.demand_id = demand_id
        self.events = DemandEventStore(self.directory / "events.jsonl", demand_id)
        self.states = DemandStateStore(self.directory / "state")
        self.reducer = DemandStateReducer()
        self._lock = DemandMutationLock(self.directory)

    def ensure(
        self,
        *,
        demand: Demand,
        lifecycle: LifecycleDefinition,
        run_id: str,
        state_schema_version: int = 3,
    ) -> CanonicalDemandState:
        with self._lock:
            return self._ensure_locked(
                demand=demand,
                lifecycle=lifecycle,
                run_id=run_id,
                state_schema_version=state_schema_version,
            )

    def _ensure_locked(
        self,
        *,
        demand: Demand,
        lifecycle: LifecycleDefinition,
        run_id: str,
        state_schema_version: int = 3,
    ) -> CanonicalDemandState:
        if demand.id != self.demand_id:
            raise ValueError("demand repository id does not match supplied demand")
        demand_path = self.directory / "demand.json"
        if not demand_path.is_file():
            instance = LifecycleInstance.create(demand, lifecycle)
            _write_json(demand_path, demand.to_mapping())
            _write_json(self.directory / "lifecycle-definition.json", lifecycle.to_mapping())
            _write_json(self.directory / "lifecycle-instance.json", instance.to_mapping())
            self.states.save(
                CanonicalDemandState.initial(
                    demand=demand,
                    lifecycle_instance=instance,
                    state_schema_version=state_schema_version,
                )
            )
            self._append_locked(
                event_type="lifecycle.started",
                payload={"state_schema_version": state_schema_version},
                run_id=run_id,
                lifecycle_instance_id=instance.id,
            )
            self._append_locked(
                event_type="run.started",
                payload={},
                run_id=run_id,
                lifecycle_instance_id=instance.id,
            )
            return self._current_locked()

        persisted = self._read_pinned_lifecycle()
        if persisted.checksum != lifecycle.checksum:
            raise ValueError("lifecycle definition drift requires an explicit migration")
        state = self._current_locked()
        if state.lifecycle_instance.definition_checksum != persisted.checksum:
            raise ValueError("persisted lifecycle definition checksum does not match instance")
        if run_id not in state.run_ids:
            self._append_locked(
                event_type="run.resumed",
                payload={},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
            )
        return self._current_locked()

    def migrate_lifecycle_definition(
        self,
        *,
        lifecycle: LifecycleDefinition,
        run_id: str,
        target_state_schema_version: int = 5,
    ) -> CanonicalDemandState:
        """Explicitly migrate one pinned, unexecuted-next-stage lifecycle evolution."""

        with self._lock:
            persisted = self._read_pinned_lifecycle()
            state = self._current_locked()
            if persisted.checksum == lifecycle.checksum:
                if state.state_schema_version == target_state_schema_version:
                    return state
                if not (
                    state.state_schema_version == 5
                    and target_state_schema_version == 6
                ):
                    raise ValueError("matching lifecycle checksum cannot implicitly change state schema")
                self._append_locked(
                    event_type="lifecycle.definition.migrated",
                    payload={
                        "from_definition_checksum": persisted.checksum,
                        "to_definition_checksum": lifecycle.checksum,
                        "definition_version": lifecycle.version,
                        "state_schema_version": 6,
                        "stage_instances": [
                            item.to_mapping() for item in state.stage_instances
                        ],
                        "artifact_refs": list(state.artifact_refs),
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    expected_state_version=state.state_version,
                    expected_event_sequence=state.event_sequence,
                )
                return self._current_locked()
            if state.lifecycle_instance.definition_checksum == lifecycle.checksum:
                migration = next(
                    (
                        event for event in reversed(self.events.read_all())
                        if event.type == "lifecycle.definition.migrated"
                        and event.payload.get("from_definition_checksum") == persisted.checksum
                        and event.payload.get("to_definition_checksum") == lifecycle.checksum
                        and int(str(event.payload.get("state_schema_version", 0)))
                        == target_state_schema_version
                    ),
                    None,
                )
                if migration is None or state.state_schema_version != target_state_schema_version:
                    raise StateConflictError("migrated lifecycle state lacks a governed migration event")
                _write_json(self.directory / "lifecycle-definition.json", lifecycle.to_mapping())
                return self._current_locked()
            supported_contract_upgrade = (
                persisted.schema_version == 2
                and lifecycle.schema_version == 3
                and state.state_schema_version == 4
                and target_state_schema_version == 5
            ) or (
                persisted.schema_version == 3
                and lifecycle.schema_version == 3
                and state.state_schema_version == 5
                and target_state_schema_version == 6
            )
            if (
                persisted.id != lifecycle.id
                or persisted.version != lifecycle.version
                or persisted.entry_stage != lifecycle.entry_stage
                or persisted.entry_requirements != lifecycle.entry_requirements
                or not supported_contract_upgrade
            ):
                raise ValueError("lifecycle definition drift requires an explicit supported migration")
            if {item.id for item in persisted.stages} != {item.id for item in lifecycle.stages}:
                raise ValueError("lifecycle migration cannot add or remove stage identities")
            old_routes = {
                (item.from_stage_id, item.outcome): (item.target_stage_id, item.terminal_status)
                for item in persisted.transitions
            }
            new_routes = {
                (item.from_stage_id, item.outcome): (item.target_stage_id, item.terminal_status)
                for item in lifecycle.transitions
            }
            if old_routes != new_routes:
                raise ValueError("lifecycle migration cannot rewrite historical routing destinations")
            for stage in state.stage_instances:
                before = persisted.stage(stage.stage_id)
                after = lifecycle.stage(stage.stage_id)
                if before.to_mapping() == after.to_mapping():
                    continue
                was_executed = any(
                    item.get("stage_instance_id") == stage.id for item in state.execution_refs
                )
                if was_executed or stage.status not in {"ready", "pending"}:
                    raise ValueError("lifecycle migration cannot rewrite an already executed stage contract")

            upgraded_stages = tuple(
                {
                    **item.to_mapping(),
                    "schema_version": 2,
                    "scope_ref": item.scope_ref,
                    "supersedes_stage_instance_ref": item.supersedes_stage_instance_ref,
                }
                for item in state.stage_instances
            )
            artifact_stage_by_id: dict[str, str] = {}
            for event in self.events.read_all():
                if event.type != "artifact.proposed":
                    continue
                candidate = ArtifactCandidate.from_mapping(
                    _mapping(event.payload.get("artifact", {}))
                )
                if not event.stage_instance_id:
                    raise ValueError("historical artifact proposal lacks StageInstance causality")
                artifact_stage_by_id[candidate.id] = event.stage_instance_id
            upgraded_artifacts: list[dict[str, object]] = []
            for item in state.artifact_refs:
                artifact_id = str(item["id"])
                stage_instance_id = str(item.get("stage_instance_id", "")) or artifact_stage_by_id.get(
                    artifact_id, ""
                )
                if not stage_instance_id:
                    raise ValueError("cannot migrate artifact without governed producer StageInstance")
                upgraded_artifacts.append(
                    {
                        **item,
                        "stage_instance_id": stage_instance_id,
                        "artifact_revision": int(str(item.get("artifact_revision", 1))),
                        "supersedes_artifact_ref": item.get("supersedes_artifact_ref"),
                    }
                )
            self._append_locked(
                event_type="lifecycle.definition.migrated",
                payload={
                    "from_definition_checksum": persisted.checksum,
                    "to_definition_checksum": lifecycle.checksum,
                    "definition_version": lifecycle.version,
                    "state_schema_version": target_state_schema_version,
                    "stage_instances": list(upgraded_stages),
                    "artifact_refs": upgraded_artifacts,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )
            _write_json(self.directory / "lifecycle-definition.json", lifecycle.to_mapping())
            return self._current_locked()

    def current(self) -> CanonicalDemandState:
        with self._lock:
            return self._current_locked()

    def _current_locked(self) -> CanonicalDemandState:
        replayed = self._replay_locked()
        try:
            current = self.states.load()
        except ValueError:
            self.states.save(replayed)
            return replayed
        if current.event_sequence > replayed.event_sequence:
            raise ValueError("canonical demand state is ahead of the event stream")
        if (
            current.event_sequence != replayed.event_sequence
            or current.state_version != replayed.state_version
            or current.checksum != replayed.checksum
        ):
            self.states.save(replayed)
            return replayed
        return current

    def pinned_lifecycle(self) -> LifecycleDefinition:
        with self._lock:
            lifecycle = self._read_pinned_lifecycle()
            state = self._current_locked()
            if state.lifecycle_instance.definition_checksum != lifecycle.checksum:
                raise ValueError("persisted lifecycle definition checksum does not match instance")
            return lifecycle

    def _read_pinned_lifecycle(self) -> LifecycleDefinition:
        return LifecycleDefinition.from_mapping(
            _read_json_mapping(self.directory / "lifecycle-definition.json")
        )

    def append(
        self,
        *,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
        expected_state_version: int | None = None,
        expected_event_sequence: int | None = None,
    ) -> CanonicalDemandState:
        with self._lock:
            return self._append_locked(
                event_type=event_type,
                payload=payload,
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id,
                stage_instance_id=stage_instance_id,
                execution_id=execution_id,
                causation_id=causation_id,
                correlation_id=correlation_id,
                expected_state_version=expected_state_version,
                expected_event_sequence=expected_event_sequence,
            )

    def append_if_semantic_checksum(
        self,
        *,
        expected_semantic_checksum: str,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> CanonicalDemandState:
        """Atomically accept a governed event if semantic state is unchanged."""

        with self._lock:
            state = self._current_locked()
            if state.semantic_checksum != expected_semantic_checksum:
                raise StateConflictError(
                    "execution result is stale against the current semantic demand state"
                )
            return self._append_locked(
                event_type=event_type,
                payload=payload,
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id,
                stage_instance_id=stage_instance_id,
                execution_id=execution_id,
                causation_id=causation_id,
                correlation_id=correlation_id,
                expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )

    def _validate_artifact_proposal_policy(
        self,
        state: CanonicalDemandState,
        payload: Mapping[str, object],
    ) -> None:
        artifact = ArtifactCandidate.from_mapping(_mapping(payload.get("artifact", {})))
        if not artifact.stage_instance_id:
            raise StateConflictError("v5 artifact requires a governed producer StageInstance")
        stage = state.stage(artifact.stage_instance_id)
        lifecycle = self._read_pinned_lifecycle()
        definition = lifecycle.stage(stage.stage_id)
        contract_ref = f"{artifact.contract_id}@{artifact.contract_version}"
        if contract_ref not in definition.outputs:
            raise StateConflictError("artifact proposal contract is not a configured Stage output")
        if definition.schema_version == 1:
            return
        output = definition.output_contract(contract_ref)
        if output.cardinality != "singleton":
            return

        current = state.current_applicable_artifact_refs(stage.id, contract_ref)
        if len(current) > 1:
            raise CurrentApplicabilityConflictError(
                f"multiple current singleton artifacts for {stage.id!r}/{contract_ref!r}"
            )
        if not current:
            ancestor_id = stage.supersedes_stage_instance_ref
            while ancestor_id is not None:
                ancestor = state.stage(ancestor_id)
                prior = state.current_applicable_artifact_refs(ancestor.id, contract_ref)
                if len(prior) > 1:
                    raise CurrentApplicabilityConflictError(
                        f"multiple historical singleton artifacts for {ancestor.id!r}/{contract_ref!r}"
                    )
                if prior:
                    current = prior
                    break
                ancestor_id = ancestor.supersedes_stage_instance_ref

        if not current:
            if artifact.supersedes_artifact_ref is not None or artifact.artifact_revision != 1:
                raise StateConflictError("first singleton artifact revision must be a root revision")
            return

        predecessor = current[0]
        if artifact.supersedes_artifact_ref != predecessor.get("id"):
            raise StateConflictError(
                "new singleton artifact revision must supersede the unique current lineage predecessor"
            )
        expected_revision = int(str(predecessor.get("artifact_revision", 1))) + 1
        if artifact.artifact_revision != expected_revision:
            raise StateConflictError("singleton artifact revision must increment its predecessor")

    def _append_locked(
        self,
        *,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
        expected_state_version: int | None = None,
        expected_event_sequence: int | None = None,
    ) -> CanonicalDemandState:
        if event_type in {"stage.created", "stage.started"} and (
            expected_state_version is None or expected_event_sequence is None
        ):
            raise StateConflictError(
                f"{event_type} requires state and event optimistic preconditions"
            )
        state = self._current_locked()
        if event_type == "implementation-unit.identified":
            unit = ImplementationUnit.from_mapping(
                _mapping(payload.get("implementation_unit", {}))
            )
            activation = next(
                (
                    item
                    for item in state.implementation_unit_sets
                    if item.get("set_ref") == unit.set_ref
                ),
                None,
            )
            if activation is not None:
                activated_members = set(
                    _string_tuple(activation.get("members", []))
                )
                prior_mapping = next(
                    (
                        item
                        for item in state.implementation_units
                        if item.get("set_ref") == unit.set_ref
                        and item.get("id") == unit.id
                    ),
                    None,
                )
                if unit.id not in activated_members or prior_mapping is None:
                    raise StateConflictError(
                        "activated ImplementationUnit set membership is immutable"
                    )
                prior_unit = ImplementationUnit.from_mapping(prior_mapping)
                if prior_unit.to_mapping() != unit.to_mapping():
                    raise StateConflictError(
                        "activated ImplementationUnit set member is immutable"
                    )
                return state
        if event_type == "implementation-unit-set.activated":
            requested_members = tuple(
                sorted(
                    _strict_string_tuple(
                        payload.get("members", []),
                        field="ImplementationUnit set activation members",
                    )
                )
            )
            set_ref = str(payload.get("set_ref", ""))
            prior = next(
                (
                    item
                    for item in state.implementation_unit_sets
                    if item.get("set_ref") == set_ref
                ),
                None,
            )
            if prior is not None:
                prior_members = tuple(
                    sorted(_string_tuple(prior.get("members", [])))
                )
                if prior_members != requested_members:
                    raise StateConflictError(
                        "ImplementationUnit set members changed for one set ref"
                    )
                if (
                    prior.get("technical_discovery_ref")
                    != payload.get("technical_discovery_ref")
                    or prior.get("producer_stage_instance_ref")
                    != payload.get("producer_stage_instance_ref")
                ):
                    raise StateConflictError(
                        "ImplementationUnit set causation changed for one set ref"
                    )
                return state
        if expected_state_version is not None and state.state_version != expected_state_version:
            raise StateConflictError(
                "demand state version conflict: "
                f"expected {expected_state_version}, got {state.state_version}"
            )
        if expected_event_sequence is not None and state.event_sequence != expected_event_sequence:
            raise StateConflictError(
                "demand event sequence conflict: "
                f"expected {expected_event_sequence}, got {state.event_sequence}"
            )
        persisted_events = self.events.read_all()
        if len(persisted_events) != state.event_sequence:
            raise StateConflictError("event stream and canonical state sequence diverged")
        if event_type == "artifact.proposed" and state.state_schema_version >= 5:
            self._validate_artifact_proposal_policy(state, payload)
        next_state_version = state.state_version + (1 if is_semantic_event(event_type) else 0)
        event = DemandEvent.create(
            sequence=state.event_sequence + 1,
            demand_id=self.demand_id,
            state_version=next_state_version,
            event_type=event_type,
            payload=payload,
            run_id=run_id,
            lifecycle_instance_id=lifecycle_instance_id or state.lifecycle_instance.id,
            stage_instance_id=stage_instance_id,
            execution_id=execution_id,
            causation_id=causation_id,
            correlation_id=correlation_id or run_id,
        )
        updated = self.reducer.reduce(state, event)
        self.events.append_prebuilt(event)
        self.states.save(
            updated,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
        return updated

    def activate_implementation_unit_set(
        self,
        *,
        set_ref: str,
        members: tuple[str, ...],
        technical_discovery_ref: str,
        producer_stage_instance_ref: str,
        run_id: str,
        execution_id: str | None = None,
    ) -> CanonicalDemandState:
        """Atomically activate one fully materialized ImplementationUnit set.

        A retry of an already persisted activation is a no-op, including after
        a later set became current. Reusing one set ref with different members
        is always a conflict.
        """

        normalized_members = tuple(
            sorted(
                _strict_string_tuple(
                    members,
                    field="ImplementationUnit set activation members",
                )
            )
        )
        with self._lock:
            state = self._current_locked()
            return self._append_locked(
                event_type="implementation-unit-set.activated",
                payload={
                    "set_ref": set_ref,
                    "members": list(normalized_members),
                    "technical_discovery_ref": technical_discovery_ref,
                    "producer_stage_instance_ref": producer_stage_instance_ref,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=producer_stage_instance_ref,
                execution_id=execution_id,
                causation_id=technical_discovery_ref,
                correlation_id=set_ref,
                expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )

    def claim_ready_stage(
        self,
        *,
        stage_instance_id: str,
        run_id: str,
        expected_state_version: int,
        expected_event_sequence: int,
        lifecycle_instance_id: str | None = None,
    ) -> CanonicalDemandState:
        """Atomically claim one READY StageInstance for execution."""

        with self._lock:
            state = self._current_locked()
            if state.state_version != expected_state_version:
                raise StateConflictError(
                    f"demand state version conflict: expected {expected_state_version}, got {state.state_version}"
                )
            if state.event_sequence != expected_event_sequence:
                raise StateConflictError(
                    f"demand event sequence conflict: expected {expected_event_sequence}, got {state.event_sequence}"
                )
            stage = state.stage(stage_instance_id)
            if stage.status != "ready":
                raise StateConflictError(
                    f"stage claim requires READY stage, got {stage.status}"
                )
            return self._append_locked(
                event_type="stage.started",
                payload={"stage_instance_id": stage_instance_id},
                run_id=run_id,
                lifecycle_instance_id=lifecycle_instance_id or state.lifecycle_instance.id,
                stage_instance_id=stage_instance_id,
                expected_state_version=expected_state_version,
                expected_event_sequence=expected_event_sequence,
            )

    def record_source(self, source: SourceArtifact, *, run_id: str) -> CanonicalDemandState:
        with self._lock:
            return self._record_source_locked(source, run_id=run_id)

    def _record_source_locked(self, source: SourceArtifact, *, run_id: str) -> CanonicalDemandState:
        checked = source if source.checksum else source.with_checksum()
        if not checked.checksum_is_valid():
            raise ValueError("source artifact checksum mismatch")
        source_path = self.directory / "sources" / f"{checked.id}.json"
        state = self._current_locked()
        if source_path.is_file():
            stored = SourceArtifact.from_mapping(_read_json_mapping(source_path))
            if stored.content_identity() != checked.content_identity():
                raise ValueError("source artifact id already refers to different content")
        else:
            _write_json(source_path, checked.to_mapping())
        if any(item.get("id") == checked.id for item in state.source_artifact_refs):
            return state
        source_ref: dict[str, object] = {
            "id": checked.id,
            "type": checked.type,
            "source": checked.source,
            "revision": checked.revision,
            "provenance": checked.provenance,
            "checksum": checked.checksum,
            "store_ref": f"sources/{checked.id}.json",
        }
        if state.state_schema_version >= 4:
            source_ref.update(
                {
                    "contract_version": checked.contract_version,
                    "media_type": checked.media_type,
                    "content_ref": checked.content_ref,
                }
            )
        return self._append_locked(
            event_type="source.artifact.recorded",
            payload={"source_ref": source_ref},
            run_id=run_id,
            causation_id=checked.id,
        )

    def write_execution_envelope_audit(
        self,
        *,
        run_id: str,
        envelope: Mapping[str, object],
        execution: Mapping[str, object],
    ) -> None:
        with self._lock:
            self._write_execution_envelope_audit_locked(
                run_id=run_id,
                envelope=envelope,
                execution=execution,
            )

    def _write_execution_envelope_audit_locked(
        self,
        *,
        run_id: str,
        envelope: Mapping[str, object],
        execution: Mapping[str, object],
    ) -> None:
        execution_id = str(execution["id"])
        run_directory = self.directory / "runs" / run_id
        _write_json(run_directory / "executions" / f"{execution_id}.json", dict(envelope))

    def write_execution_result_audit(
        self,
        *,
        run_id: str,
        envelope: Mapping[str, object],
        execution: Mapping[str, object],
        result: Mapping[str, object],
    ) -> None:
        with self._lock:
            self._write_execution_result_audit_locked(
                run_id=run_id,
                envelope=envelope,
                execution=execution,
                result=result,
            )

    def _write_execution_result_audit_locked(
        self,
        *,
        run_id: str,
        envelope: Mapping[str, object],
        execution: Mapping[str, object],
        result: Mapping[str, object],
    ) -> None:
        execution_id = str(execution["id"])
        run_directory = self.directory / "runs" / run_id
        _write_json(run_directory / "results" / f"{execution_id}.json", dict(result))
        _write_json(
            run_directory / "receipts" / f"{execution_id}.json",
            {
                "execution_id": execution_id,
                "run_id": run_id,
                "envelope_checksum": envelope["checksum"],
                "result_checksum": content_checksum(result),
                "binding": {
                    "id": execution["binding_id"],
                    "capabilities": execution["binding_capabilities"],
                    "implementation_kind": execution["binding_implementation_kind"],
                },
                "provenance": {
                    "demand_id": self.demand_id,
                    "lifecycle_instance_id": execution["lifecycle_instance_id"],
                    "stage_instance_id": execution["stage_instance_id"],
                },
            },
        )

    def replay(self) -> CanonicalDemandState:
        with self._lock:
            return self._replay_locked()

    def _replay_locked(self) -> CanonicalDemandState:
        demand = Demand.from_mapping(_read_json_mapping(self.directory / "demand.json"))
        instance = LifecycleInstance.from_mapping(
            _read_json_mapping(self.directory / "lifecycle-instance.json")
        )
        self._read_pinned_lifecycle()
        events = self.events.read_all()
        state_schema_version: int | None = None
        started = next((event for event in events if event.type == "lifecycle.started"), None)
        if started is not None and started.payload.get("state_schema_version") is not None:
            state_schema_version = int(str(started.payload["state_schema_version"]))
        elif self.states.current_path.is_file():
            persisted_state = _read_json_mapping(self.states.current_path)
            state_schema_version = int(str(persisted_state.get("state_schema_version", 3)))
        else:
            v6_types = {
                "implementation-unit.identified",
                "implementation-unit-set.activated",
            }
            v5_types = {
                "gap.recorded", "gap.resolved", "transition.use.recorded",
                "decision.recorded", "pending.decision.resolved",
                "lifecycle.definition.migrated",
            }
            v4_types = {
                "context.need.recorded", "context.need.status.updated",
                "pending.action.created", "pending.action.resolved",
                "human.input.recorded", "context.view.recorded",
                "stage.correction.recorded",
            }
            if any(event.type in v6_types for event in events):
                state_schema_version = 6
            elif any(event.type in v5_types for event in events):
                state_schema_version = 5
            elif any(event.type in v4_types for event in events):
                state_schema_version = 4
            else:
                state_schema_version = 3
        if state_schema_version not in {3, 4, 5, 6}:
            raise ValueError(f"unsupported replay state schema version: {state_schema_version}")
        initial = CanonicalDemandState.initial(
            demand=demand,
            lifecycle_instance=instance,
            state_schema_version=state_schema_version,
        )
        state = initial
        for event in events:
            if event.type == "artifact.proposed" and state.state_schema_version >= 5:
                self._validate_artifact_proposal_policy(state, event.payload)
            state = self.reducer.reduce(state, event)
        return state

    def import_legacy_run(
        self,
        run_directory: Path,
        *,
        lifecycle: LifecycleDefinition,
        import_run_id: str = "legacy-import",
    ) -> CanonicalDemandState:
        """Persist a pure upcast view while leaving legacy artifacts unchanged."""

        history = read_legacy_run_history(run_directory)
        with self._lock:
            state = self._ensure_locked(
                demand=history.demand,
                lifecycle=lifecycle,
                run_id=import_run_id,
            )
            for event in history.events:
                state = self._append_locked(
                    event_type=event.type,
                    payload=event.payload,
                    run_id=event.run_id,
                    lifecycle_instance_id=event.lifecycle_instance_id,
                    stage_instance_id=event.stage_instance_id,
                    execution_id=event.execution_id,
                    causation_id=event.causation_id,
                    correlation_id=event.correlation_id,
                )
            for receipt in history.receipts:
                state = self._append_locked(
                    event_type="legacy.receipt.referenced",
                    payload={"legacy_receipt": receipt},
                    run_id=import_run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    causation_id=str(receipt["checksum"]),
                )
            return state


def _append_unique_strings(values: tuple[str, ...], value: str) -> tuple[str, ...]:
    return values if value in values else (*values, value)


def _append_unique_mapping(
    values: tuple[dict[str, object], ...], value: Mapping[str, object], *, key: str
) -> tuple[dict[str, object], ...]:
    mapped = _mapping(value)
    identifier = mapped.get(key)
    if any(item.get(key) == identifier for item in values):
        return values
    return (*values, mapped)


def _append_stage(
    values: tuple[StageInstance, ...], value: StageInstance
) -> tuple[StageInstance, ...]:
    return values if any(item.id == value.id for item in values) else (*values, value)


def _replace_stage_status(
    values: tuple[StageInstance, ...], stage_id: str, status: str
) -> tuple[StageInstance, ...]:
    found = False
    result: list[StageInstance] = []
    for item in values:
        if item.id == stage_id:
            result.append(replace(item, status=status))
            found = True
        else:
            result.append(item)
    if not found:
        raise ValueError(f"unknown stage instance: {stage_id}")
    return tuple(result)


def _replace_artifact_status(
    values: tuple[dict[str, object], ...], artifact_id: str, status: str
) -> tuple[dict[str, object], ...]:
    found = False
    result: list[dict[str, object]] = []
    for item in values:
        if item.get("id") == artifact_id:
            result.append({**item, "status": status})
            found = True
        else:
            result.append(item)
    if not found:
        raise ValueError(f"unknown artifact: {artifact_id}")
    return tuple(result)


def _write_atomic_text(path: Path, rendered: str) -> None:
    """Publish one snapshot only after its complete content is durable on disk."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(rendered, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _append_gate(
    values: tuple[GateEvaluation, ...], value: GateEvaluation
) -> tuple[GateEvaluation, ...]:
    return values if any(item.id == value.id for item in values) else (*values, value)


def _append_outcome(
    values: tuple[StageOutcome, ...], value: StageOutcome
) -> tuple[StageOutcome, ...]:
    return values if any(item.id == value.id for item in values) else (*values, value)


def _append_transition(values: tuple[Transition, ...], value: Transition) -> tuple[Transition, ...]:
    return values if any(item.id == value.id for item in values) else (*values, value)


def _replace_mapping_by_id(
    values: tuple[dict[str, object], ...], identifier: str, changes: Mapping[str, object]
) -> tuple[dict[str, object], ...]:
    found = False
    result: list[dict[str, object]] = []
    for value in values:
        if str(value.get("id", "")) == identifier:
            result.append({**value, **_mapping(changes)})
            found = True
        else:
            result.append(value)
    if not found:
        raise ValueError(f"unknown governed reference: {identifier}")
    return tuple(result)


def _replace_or_append_mapping_by_id(
    values: tuple[dict[str, object], ...], value: Mapping[str, object], *, key: str
) -> tuple[dict[str, object], ...]:
    candidate = _mapping(value)
    identifier = candidate.get(key)
    if not identifier:
        raise ValueError(f"governed reference requires {key}")
    result: list[dict[str, object]] = []
    replaced = False
    for current in values:
        if current.get(key) == identifier:
            result.append(candidate)
            replaced = True
        else:
            result.append(current)
    return tuple(result) if replaced else (*result, candidate)


def _optional_string(value: object) -> str | None:
    return str(value) if value is not None else None


def _read_json_mapping(path: Path) -> dict[str, object]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"expected JSON object: {path}")
    return _mapping(raw)


def _render_json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n"


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_render_json(data), encoding="utf-8")
