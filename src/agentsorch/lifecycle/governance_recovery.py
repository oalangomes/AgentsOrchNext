"""Deterministic recovery of governance after an accepted execution result.

This module is deliberately not a second lifecycle engine. It reconstructs only
facts that the configured runtime would have derived from an already accepted
``ExecutionResult`` and delegates proposal, validation, gap, and gate semantics
back to the runtime's existing configured helpers. Provider/executor calls are
never made here.

The accepted result is proposal/evidence. Recovery may recreate missing governed
facts from that payload, but approval, StageOutcome, transition, fan-out, join,
and canonical ImplementationUnit authority remain in the normal lifecycle
recovery path.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol, cast

from agentsorch.contracts import Demand, ExecutionResult, content_checksum
from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    ArtifactContract,
    Gap,
    GateEvaluation,
    LifecycleDefinition,
    SourceArtifact,
    StageDefinition,
    StageInstance,
    ValidationReport,
)
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    DemandEvent,
    DemandRepository,
)
from agentsorch.state import StateConflictError


def _mapping(value: object) -> dict[str, object]:
    return (
        {str(key): item for key, item in value.items()}
        if isinstance(value, Mapping)
        else {}
    )


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value)


@dataclass(frozen=True)
class _RecoveredNeed:
    id: str
    kind: str
    requirement: str
    status: str
    evidence_refs: tuple[str, ...]


class _RecoveryCatalog(Protocol):
    @property
    def lifecycle(self) -> LifecycleDefinition:
        """Return the lifecycle definition used for recovery."""
        ...


class _Runtime(Protocol):
    @property
    def catalog(self) -> _RecoveryCatalog:
        """Return the lifecycle configuration catalog used for recovery."""
        ...

    def _contracts_for_execution(
        self,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
    ) -> tuple[ArtifactContract, ...]: ...

    def _record_decision_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        result: ExecutionResult,
        run_id: str,
    ) -> tuple[CanonicalDemandState, bool]: ...

    def _record_proposals(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        contracts: tuple[ArtifactContract, ...],
        result: ExecutionResult,
        run_id: str,
        *,
        validate_proposals: bool = True,
    ) -> tuple[
        CanonicalDemandState,
        tuple[ArtifactCandidate, ...],
        dict[str, ValidationReport],
        tuple[str, ...],
    ]: ...

    def _record_gap_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        result: ExecutionResult,
        run_id: str,
        *,
        execution_id: str,
    ) -> tuple[CanonicalDemandState, tuple[Gap, ...]]: ...

    def _current_stage_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_instance_id: str,
        definition: StageDefinition,
    ) -> tuple[ArtifactCandidate, ...]: ...

    def _validation_reports(
        self, state: CanonicalDemandState
    ) -> dict[str, ValidationReport]: ...

    def _derive_implementation_unit_candidates(
        self,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
    ) -> tuple[tuple[object, ...], tuple[str, ...], tuple[str, ...]]: ...

    def _evaluate_stage_gates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        candidates: tuple[ArtifactCandidate, ...],
        validations: Mapping[str, ValidationReport],
        needs: tuple[object, ...],
        sources: tuple[SourceArtifact, ...],
        proposal_errors: tuple[str, ...],
        run_id: str,
        *,
        gate_refs: tuple[str, ...],
        gaps: tuple[Gap, ...] = (),
        unit_candidates: tuple[object, ...] = (),
        unit_candidate_errors: tuple[str, ...] = (),
        unit_relationship_errors: tuple[str, ...] = (),
    ) -> tuple[CanonicalDemandState, tuple[GateEvaluation, ...]]: ...


class _IdempotentGovernanceRepository:
    """Suppress exact replay inside one execution's causal governance window.

    It intentionally does not normalize or merge conflicting facts. Facts from
    earlier executions of the same StageInstance are outside this window and
    cannot satisfy idempotence for the accepted execution being recovered. If a
    recomputation differs, the real repository/reducer sees the append and fails
    closed according to the owning contract.
    """

    def __init__(self, repository: DemandRepository, *, min_sequence: int) -> None:
        """Initialize the _IdempotentGovernanceRepository."""
        self._repository = repository
        self._min_sequence = min_sequence

    def __getattr__(self, name: str) -> object:
        return getattr(self._repository, name)

    def append(self, **kwargs: object) -> CanonicalDemandState:
        """Append one governed Demand event."""
        event_type = str(kwargs.get("event_type", ""))
        payload = _mapping(kwargs.get("payload", {}))
        stage_instance_id = kwargs.get("stage_instance_id")
        execution_id = kwargs.get("execution_id")
        for event in self._repository.events.read_all():
            if event.sequence <= self._min_sequence:
                continue
            if event.type != event_type or event.payload != payload:
                continue
            if stage_instance_id is not None and event.stage_instance_id != stage_instance_id:
                continue
            if execution_id is not None and event.execution_id != execution_id:
                continue
            return self._repository.current()
        return self._repository.append(**kwargs)  # type: ignore[arg-type]


def accepted_result_for_execution(event: DemandEvent) -> ExecutionResult | None:
    """Return the exact accepted result carried by ``execution.recorded``.

    Legacy execution events without the new payload remain readable and simply
    cannot use incomplete-governance reconstruction. A present payload must match
    the execution checksum/status exactly or recovery fails closed.
    """

    execution = _mapping(event.payload.get("execution", {}))
    raw = event.payload.get("accepted_result")
    if raw is None:
        return None
    accepted = _mapping(raw)
    if not accepted:
        raise StateConflictError("accepted execution result payload is invalid")
    expected_checksum = str(execution.get("result_checksum", ""))
    if not expected_checksum or content_checksum(accepted) != expected_checksum:
        raise StateConflictError("accepted execution result checksum is invalid")
    result = ExecutionResult.from_mapping(accepted)
    normalized_result = json.loads(
        json.dumps(result.to_mapping(), sort_keys=True, default=str)
    )
    if normalized_result != accepted:
        raise StateConflictError("accepted execution result is not canonical")
    if result.status != str(execution.get("status", "")):
        raise StateConflictError("accepted execution result status is inconsistent")
    return result


def _causal_execution_ref(
    state: CanonicalDemandState, execution_id: str
) -> dict[str, object]:
    execution = next(
        (item for item in state.execution_refs if item.get("id") == execution_id),
        None,
    )
    if execution is None:
        raise StateConflictError("accepted execution is missing from canonical state")
    return execution


def _with_causal_execution(
    base: CanonicalDemandState,
    source: CanonicalDemandState,
    execution_id: str,
) -> CanonicalDemandState:
    execution = _causal_execution_ref(source, execution_id)
    refs = tuple(
        item for item in base.execution_refs if item.get("id") != execution_id
    ) + (execution,)
    return replace(base, execution_refs=refs)


def _state_before_execution_claim(
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    execution_event: DemandEvent,
) -> CanonicalDemandState:
    """Purely replay the governed prefix used to choose execution contracts."""

    events = repository.events.read_all()
    started = next(
        (
            event
            for event in reversed(events)
            if event.type == "stage.started"
            and event.stage_instance_id == stage.id
            and event.sequence < execution_event.sequence
        ),
        None,
    )
    if started is None:
        raise StateConflictError("accepted execution lacks its causal stage claim")
    lifecycle_started = next(
        (event for event in events if event.type == "lifecycle.started"),
        None,
    )
    initial_schema = (
        int(str(lifecycle_started.payload.get("state_schema_version", 3)))
        if lifecycle_started is not None
        else state.state_schema_version
    )
    initial = CanonicalDemandState.initial(
        demand=Demand(id=state.demand_id, goal="recovery-prefix"),
        lifecycle_instance=state.lifecycle_instance,
        state_schema_version=initial_schema,
    )
    replayed = initial
    for event in events:
        if event.sequence >= started.sequence:
            break
        replayed = repository.reducer.reduce(replayed, event)
    try:
        causal_stage = replayed.stage(stage.id)
    except ValueError as exc:
        raise StateConflictError(
            "accepted execution causal StageInstance is absent from replay prefix"
        ) from exc
    if causal_stage.status != "ready":
        raise StateConflictError(
            "accepted execution contract prefix does not end with a READY StageInstance"
        )
    return replayed


def _execution_contracts(
    runtime: _Runtime,
    prefix: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
) -> tuple[ArtifactContract, ...]:
    contracts = runtime._contracts_for_execution(
        prefix, prefix.stage(stage.id), definition
    )
    if not contracts:
        raise StateConflictError("accepted execution has no governed output contracts")
    configured = set(definition.outputs)
    actual = tuple(f"{item.id}@{item.version}" for item in contracts)
    if len(actual) != len(set(actual)) or not set(actual).issubset(configured):
        raise StateConflictError("accepted execution contract selection is invalid")
    return contracts


def _recovered_needs(
    state: CanonicalDemandState, stage_instance_id: str
) -> tuple[_RecoveredNeed, ...]:
    return tuple(
        _RecoveredNeed(
            id=str(item["id"]),
            kind=str(item["kind"]),
            requirement=str(item["requirement"]),
            status=str(item.get("status", "pending")),
            evidence_refs=_strings(item.get("evidence_refs", [])),
        )
        for item in state.context_need_refs
        if item.get("stage_instance_id") == stage_instance_id
    )


def _governed_sources(
    repository: DemandRepository, state: CanonicalDemandState
) -> tuple[SourceArtifact, ...]:
    sources: list[SourceArtifact] = []
    for source_ref in state.source_artifact_refs:
        store_ref = str(source_ref.get("store_ref", ""))
        if not store_ref:
            continue
        path = repository.directory / Path(store_ref)
        if not path.is_file():
            raise StateConflictError(
                "governed SourceArtifact content is unavailable during recovery"
            )
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            raise StateConflictError(
                "governed SourceArtifact store payload is invalid during recovery"
            )
        source = SourceArtifact.from_mapping(_mapping(raw))
        if source.id != source_ref.get("id") or not source.checksum_is_valid():
            raise StateConflictError(
                "governed SourceArtifact store identity/checksum is invalid during recovery"
            )
        sources.append(source)
    return tuple(sources)


def resume_incomplete_governance(
    runtime_value: object,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
    execution_event: DemandEvent,
    run_id: str,
) -> tuple[CanonicalDemandState, bool]:
    """Complete deterministic governance facts from one accepted execution.

    Returns ``(state, resumed)``. ``resumed`` is false for legacy execution
    events that do not carry an accepted result; existing complete-bundle
    recovery remains responsible for those histories.
    """

    result = accepted_result_for_execution(execution_event)
    if result is None:
        return state, False
    if result.status != "succeeded":
        return state, False

    runtime = cast(_Runtime, runtime_value)
    execution = _mapping(execution_event.payload.get("execution", {}))
    execution_id = str(execution.get("id", execution_event.execution_id or ""))
    if not execution_id:
        raise StateConflictError("accepted execution identity is incomplete")

    prefix = _state_before_execution_claim(
        repository, state, stage, execution_event
    )
    contracts = _execution_contracts(runtime, prefix, stage, definition)
    proxy = _IdempotentGovernanceRepository(
        repository,
        min_sequence=execution_event.sequence,
    )

    current = repository.current()
    if execution.get("envelope_schema_version") == 5:
        # This version records mutable work whose authorized boundary is proposal.
        # Recovery reuses accepted sanitized output and never reopens the source.
        proposal_state = _with_causal_execution(prefix, current, execution_id)
        state, _, _, _ = runtime._record_proposals(
            cast(DemandRepository, proxy), proposal_state, stage, definition,
            contracts, result, run_id, validate_proposals=False,
        )
        return state, True
    decision_state = _with_causal_execution(current, current, execution_id)
    _, decision_pending = runtime._record_decision_candidates(
        cast(DemandRepository, proxy),
        decision_state,
        stage,
        result,
        run_id,
    )
    state = repository.current()
    if decision_pending:
        active = next(
            (
                item
                for item in state.pending_actions
                if item.get("stage_instance_id") == stage.id
                and item.get("status") != "resolved"
            ),
            None,
        )
        if active is None:
            raise StateConflictError(
                "decision recovery reported pending without a governed PendingAction"
            )
        if state.stage(stage.id).status != "blocked":
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "human_decision_required",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=str(active.get("id", execution_id)),
            )
        return state, True

    current = repository.current()
    proposal_state = _with_causal_execution(prefix, current, execution_id)
    state, _, _, proposal_errors = runtime._record_proposals(
        cast(DemandRepository, proxy),
        proposal_state,
        stage,
        definition,
        contracts,
        result,
        run_id,
    )

    current = repository.current()
    gap_state = _with_causal_execution(current, current, execution_id)
    _, gaps = runtime._record_gap_candidates(
        cast(DemandRepository, proxy),
        gap_state,
        stage,
        definition,
        result,
        run_id,
        execution_id=execution_id,
    )
    state = repository.current()
    candidates = runtime._current_stage_candidates(
        repository, state, stage.id, definition
    )
    from agentsorch.lifecycle.assessment_evidence import validations_pending
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
    if validations_pending(cast(ConfiguredLifecycleRuntime, runtime_value), state, stage, definition):
        return state, False
    validations = runtime._validation_reports(state)
    unit_candidates, candidate_errors, relationship_errors = (
        runtime._derive_implementation_unit_candidates(
            stage, definition, candidates
        )
    )
    needs = cast(tuple[object, ...], _recovered_needs(state, stage.id))
    sources = _governed_sources(repository, state)

    state, _ = runtime._evaluate_stage_gates(
        cast(DemandRepository, proxy),
        state,
        stage,
        definition,
        candidates,
        validations,
        needs,
        sources,
        proposal_errors,
        run_id,
        gate_refs=definition.completion_gate_refs,
        gaps=gaps,
        unit_candidates=unit_candidates,
        unit_candidate_errors=candidate_errors,
        unit_relationship_errors=relationship_errors,
    )
    state = repository.current()
    for gate_refs in definition.outcome_gate_refs.values():
        state, _ = runtime._evaluate_stage_gates(
            cast(DemandRepository, proxy),
            state,
            stage,
            definition,
            candidates,
            validations,
            needs,
            sources,
            (),
            run_id,
            gate_refs=gate_refs,
            gaps=gaps,
            unit_candidates=unit_candidates,
            unit_candidate_errors=candidate_errors,
            unit_relationship_errors=relationship_errors,
        )
        state = repository.current()

    return state, True
