"""Crash-safe reconciliation for governed lifecycle outcomes and transitions.

The mixin keeps recovery semantics generic and configuration-driven. It never
calls a provider/executor during recovery. For modern execution events carrying
an exact accepted-result payload, it may deterministically reconstruct missing
proposal/validation/gap/gate facts through the configured governance helpers;
those facts remain proposals/evidence and do not acquire approval, outcome, or
transition authority merely because recovery recreated them.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol, cast

from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    GateEvaluation,
    LifecycleDefinition,
    StageDefinition,
    StageInstance,
    StageOutcome,
    Transition,
    TransitionDefinition,
    TransitionResolver,
)
from agentsorch.lifecycle.governance_recovery import resume_incomplete_governance
from agentsorch.lifecycle.implementation_validation import (
    reconcile_recorded_mutable_validation,
)
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    DemandEvent,
    DemandRepository,
)
from agentsorch.state import StateConflictError

if TYPE_CHECKING:
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _aggregate_all(outcomes: tuple[str, ...]) -> str:
    if any(item == "FAIL" for item in outcomes):
        return "FAIL"
    if any(item == "BLOCKED" for item in outcomes):
        return "BLOCKED"
    if any(item == "NEEDS_REVISION" for item in outcomes):
        return "NEEDS_REVISION"
    return "PASS"


class _RecoveryCatalog(Protocol):
    @property
    def lifecycle(self) -> LifecycleDefinition:
        """Return the lifecycle definition used for recovery."""
        ...


class _RecoveryRuntimeDependencies(Protocol):
    @property
    def catalog(self) -> _RecoveryCatalog:
        """Return the lifecycle configuration catalog used for recovery."""
        ...

    @property
    def transition_resolver(self) -> TransitionResolver:
        """Return the transition resolver used for recovery."""
        ...

    def _correction_count(self, state: CanonicalDemandState, stage_id: str) -> int: ...

    def _transition_use_count(
        self, state: CanonicalDemandState, definition_id: str
    ) -> int: ...

    def _stage_fan_out_set_ref(self, repository: DemandRepository, stage_instance_id: str) -> str: ...

    def _current_join_satisfied(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        definition: StageDefinition,
    ) -> bool: ...

    def is_stage_instance_applicable(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition | None = None,
    ) -> bool:
        """Return whether the StageInstance is currently applicable."""
        ...

    def current_applicable_stage_instances_for_execution(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_ref: str | None = None,
    ) -> tuple[StageInstance, ...]:
        """Return current applicable StageInstances for execution."""
        ...

    def _release_target_stages(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        target_ref: str,
        run_id: str,
        causation_id: str,
        origin_scope_ref: str = "",
        scope_strategy: str = "",
        affected_scope_refs: tuple[str, ...] = (),
    ) -> CanonicalDemandState: ...

    def _current_stage_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_instance_id: str,
        definition: StageDefinition,
    ) -> tuple[ArtifactCandidate, ...]: ...

    def _derive_implementation_unit_candidates(
        self,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
    ) -> tuple[tuple[object, ...], tuple[str, ...], tuple[str, ...]]: ...

    def _canonicalize_implementation_units(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
        candidates: tuple[object, ...],
        candidate_errors: tuple[str, ...],
        relationship_errors: tuple[str, ...],
        run_id: str,
        execution_id: str,
    ) -> CanonicalDemandState: ...


class ConfiguredLifecycleRecoveryMixin:
    """Reusable recovery mechanics for ``ConfiguredLifecycleRuntime``.

    The concrete runtime supplies the catalog, transition resolver, current
    applicability helpers and target-release primitive. Keeping those
    dependencies inverted prevents recovery from becoming a second lifecycle
    engine.
    """

    def _recovery_runtime(self) -> _RecoveryRuntimeDependencies:
        return cast(_RecoveryRuntimeDependencies, self)

    def _current_stage_candidates_for_recovery(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
    ) -> tuple[ArtifactCandidate, ...]:
        current = self._recovery_runtime()._current_stage_candidates
        return current(repository, state, stage.id, definition)

    def _derive_unit_candidates_for_recovery(
        self,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
    ) -> tuple[tuple[object, ...], tuple[str, ...], tuple[str, ...]]:
        derive = self._recovery_runtime()._derive_implementation_unit_candidates
        return derive(stage, definition, artifacts)

    def _canonicalize_units_for_recovery(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
        candidates: tuple[object, ...],
        candidate_errors: tuple[str, ...],
        relationship_errors: tuple[str, ...],
        run_id: str,
        execution_id: str,
    ) -> CanonicalDemandState:
        canonicalize = self._recovery_runtime()._canonicalize_implementation_units
        return canonicalize(
            repository=repository,
            state=state,
            stage=stage,
            definition=definition,
            artifacts=artifacts,
            candidates=candidates,
            candidate_errors=candidate_errors,
            relationship_errors=relationship_errors,
            run_id=run_id,
            execution_id=execution_id,
        )

    @staticmethod
    def _transition_for_outcome(
        state: CanonicalDemandState, outcome_id: str
    ) -> Transition | None:
        return next(
            (item for item in state.transitions if item.outcome_id == outcome_id),
            None,
        )

    @staticmethod
    def _execution_event_for_outcome(
        events: tuple[DemandEvent, ...], outcome_event: DemandEvent
    ) -> DemandEvent:
        execution_id = outcome_event.execution_id
        if not execution_id:
            raise StateConflictError(
                "recorded StageOutcome lacks execution causality"
            )
        execution_event = next(
            (
                item
                for item in reversed(events)
                if item.type == "execution.recorded"
                and item.execution_id == execution_id
                and item.stage_instance_id == outcome_event.stage_instance_id
                and item.sequence < outcome_event.sequence
            ),
            None,
        )
        if execution_event is None:
            raise StateConflictError(
                "recorded StageOutcome execution history is incomplete"
            )
        return execution_event

    @staticmethod
    def _latest_execution_after_stage_start(
        events: tuple[DemandEvent, ...], stage: StageInstance
    ) -> DemandEvent | None:
        started = next(
            (
                item
                for item in reversed(events)
                if item.type == "stage.started"
                and item.stage_instance_id == stage.id
            ),
            None,
        )
        if started is None:
            return None
        return next(
            (
                item
                for item in reversed(events)
                if item.type == "execution.recorded"
                and item.stage_instance_id == stage.id
                and item.sequence > started.sequence
                and not _mapping(item.payload.get("execution", {})).get(
                    "validation_capability"
                )
            ),
            None,
        )

    @staticmethod
    def _execution_succeeded(event: DemandEvent) -> bool:
        execution = _mapping(event.payload.get("execution", {}))
        return execution.get("status") == "succeeded"

    @staticmethod
    def _gate_bundle_for_execution(
        events: tuple[DemandEvent, ...],
        *,
        stage_instance_id: str,
        execution_event: DemandEvent,
        upper_sequence: int | None = None,
    ) -> dict[str, GateEvaluation]:
        next_execution = next(
            (
                item.sequence
                for item in events
                if item.type == "execution.recorded"
                and item.stage_instance_id == stage_instance_id
                and item.sequence > execution_event.sequence
                and not _mapping(item.payload.get("execution", {})).get(
                    "validation_capability"
                )
            ),
            None,
        )
        limit = upper_sequence
        if next_execution is not None and (limit is None or next_execution < limit):
            limit = next_execution
        by_ref: dict[str, GateEvaluation] = {}
        for event in events:
            if event.sequence <= execution_event.sequence:
                continue
            if limit is not None and event.sequence >= limit:
                continue
            if (
                event.type != "gate.evaluated"
                or event.stage_instance_id != stage_instance_id
            ):
                continue
            evaluation = GateEvaluation.from_mapping(
                _mapping(event.payload.get("gate_evaluation", {}))
            )
            by_ref[evaluation.gate_id] = evaluation
        return by_ref

    @staticmethod
    def _top_level_gates(
        bundle: Mapping[str, GateEvaluation], refs: tuple[str, ...]
    ) -> tuple[GateEvaluation, ...] | None:
        if not refs or any(ref not in bundle for ref in refs):
            return None
        return tuple(bundle[ref] for ref in refs)

    @staticmethod
    def _execution_artifacts(
        events: tuple[DemandEvent, ...],
        *,
        stage_instance_id: str,
        execution_id: str,
    ) -> tuple[ArtifactCandidate, ...]:
        return tuple(
            ArtifactCandidate.from_mapping(
                _mapping(event.payload.get("artifact", {}))
            )
            for event in events
            if event.type == "artifact.proposed"
            and event.stage_instance_id == stage_instance_id
            and event.execution_id == execution_id
        )

    @staticmethod
    def _valid_artifact_ids(state: CanonicalDemandState) -> set[str]:
        return {
            str(item.get("artifact_id", ""))
            for item in state.validation_refs
            if item.get("valid") is True and item.get("artifact_id")
        }

    def _approve_recovered_artifacts(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        artifacts: tuple[ArtifactCandidate, ...],
        governing_gates: tuple[GateEvaluation, ...],
        run_id: str,
        execution_id: str,
    ) -> CanonicalDemandState:
        valid_ids = self._valid_artifact_ids(state)
        for artifact in artifacts:
            if artifact.id not in valid_ids or artifact.id in state.approved_artifact_ids:
                continue
            state = repository.append(
                event_type="artifact.approved",
                payload={"artifact_id": artifact.id},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=governing_gates[0].id,
            )
        return state

    def _recorded_transition_use_for_outcome(
        self,
        *,
        repository: DemandRepository,
        stage_instance_id: str,
        outcome_id: str,
        transition_definition: TransitionDefinition,
    ) -> int | None:
        """Return the count already consumed by this exact outcome, if any."""

        event = next(
            (
                item
                for item in reversed(repository.events.read_all())
                if item.type == "transition.use.recorded"
                and item.stage_instance_id == stage_instance_id
                and item.causation_id == outcome_id
                and _mapping(item.payload.get("transition_use", {})).get(
                    "transition_definition_id"
                )
                == transition_definition.identity
            ),
            None,
        )
        if event is None:
            return None
        value = _mapping(event.payload.get("transition_use", {})).get("count")
        if isinstance(value, bool):
            raise StateConflictError("transition use count is invalid")
        try:
            count = int(str(value))
        except (TypeError, ValueError) as exc:
            raise StateConflictError("transition use count is invalid") from exc
        if count < 1:
            raise StateConflictError("transition use count is invalid")
        return count

    def _apply_recorded_outcome_transition(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        outcome: StageOutcome,
        governing_gates: tuple[GateEvaluation, ...],
        run_id: str,
        execution_id: str | None = None,
    ) -> CanonicalDemandState:
        """Idempotently finish routing for an already-persisted StageOutcome."""

        existing = self._transition_for_outcome(state, outcome.id)
        if existing is not None:
            return state
        if outcome.stage_instance_id != stage.id or stage.status != outcome.status:
            raise StateConflictError("recorded StageOutcome no longer matches its StageInstance")
        if not governing_gates or any(item.outcome != "PASS" for item in governing_gates):
            raise StateConflictError("recorded StageOutcome lacks passing governing gates")
        if any(item.stage_instance_id != stage.id for item in governing_gates):
            raise StateConflictError("recorded StageOutcome gate provenance is inconsistent")

        runtime = self._recovery_runtime()
        lifecycle = runtime.catalog.lifecycle
        transition_definition = lifecycle.transition_for(stage.stage_id, outcome.outcome)
        if transition_definition.max_uses is not None:
            recorded_use = self._recorded_transition_use_for_outcome(
                repository=repository,
                stage_instance_id=stage.id,
                outcome_id=outcome.id,
                transition_definition=transition_definition,
            )
            if recorded_use is None:
                used = runtime._transition_use_count(state, transition_definition.identity)
                if used >= transition_definition.max_uses:
                    raise StateConflictError(
                        "recorded StageOutcome exceeds configured transition use limit"
                    )
                state = repository.append(
                    event_type="transition.use.recorded",
                    payload={
                        "transition_use": {
                            "transition_definition_id": transition_definition.identity,
                            "count": used + 1,
                        }
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=outcome.id,
                )
            else:
                current = runtime._transition_use_count(
                    state, transition_definition.identity
                )
                if current < recorded_use:
                    raise StateConflictError(
                        "transition use projection is behind its causal event"
                    )

        transition = runtime.transition_resolver.resolve(
            lifecycle=lifecycle,
            stage_instance=state.stage(stage.id),
            stage_outcome=outcome,
            gate_evaluations=governing_gates,
        )
        state = repository.append(
            event_type="transition.applied",
            payload={"transition": transition.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=execution_id,
            causation_id=outcome.id,
        )
        if transition.terminal_status is not None:
            return repository.append(
                event_type="lifecycle.terminated",
                payload={"status": transition.terminal_status},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=transition.id,
            )
        target_definition = lifecycle.stage(str(transition.target_stage_id))
        effective_scope_strategy = transition_definition.scope_strategy
        if (
            not effective_scope_strategy
            and stage.scope_ref
            and stage.supersedes_stage_instance_ref is not None
            and target_definition.fan_out_by == "implementation_units"
            and any(
                item.scope_ref == stage.scope_ref
                and runtime._stage_fan_out_set_ref(repository, item.id)
                == runtime._stage_fan_out_set_ref(repository, stage.id)
                for item in state.current_applicable_stage_instances(target_definition.id)
            )
        ):
            effective_scope_strategy = "preserve_origin"
        affected: tuple[str, ...] = ()
        if effective_scope_strategy == "affected_scopes":
            from agentsorch.lifecycle.definitions import Gap
            gap_ids = {ref for gate in governing_gates for ref in gate.evaluated_input_refs}
            affected = runtime.transition_resolver.resolve_scopes(
                definition=transition_definition, origin=stage,
                gaps=tuple(Gap.from_mapping(item) for item in state.gap_refs if item.get("id") in gap_ids),
                canonical_scopes=tuple(unit.id for unit in state.current_applicable_implementation_units()),
            )
        return runtime._release_target_stages(
            repository=repository,
            state=state,
            target_ref=str(transition.target_stage_id),
            run_id=run_id,
            causation_id=transition.id,
            origin_scope_ref=stage.scope_ref,
            scope_strategy=effective_scope_strategy,
            affected_scope_refs=affected,
        )

    def _governing_gates_for_recorded_outcome(
        self,
        *,
        repository: DemandRepository,
        outcome_event: DemandEvent,
        outcome: StageOutcome,
        definition: StageDefinition,
    ) -> tuple[GateEvaluation, ...]:
        gate_refs = (
            definition.completion_gate_refs
            if outcome.outcome == "completed"
            else definition.outcome_gate_refs.get(outcome.outcome, ())
        )
        if not gate_refs:
            raise StateConflictError("recorded StageOutcome has no configured governing gate")

        events = repository.events.read_all()
        execution_event = self._execution_event_for_outcome(events, outcome_event)
        bundle = self._gate_bundle_for_execution(
            events,
            stage_instance_id=outcome.stage_instance_id,
            execution_event=execution_event,
            upper_sequence=outcome_event.sequence,
        )
        governing = self._top_level_gates(bundle, gate_refs)
        if governing is None:
            raise StateConflictError(
                "recorded StageOutcome governing gate history is incomplete"
            )
        if any(item.outcome != "PASS" for item in governing):
            raise StateConflictError("recorded StageOutcome is not backed by passing gates")
        if outcome_event.causation_id != governing[0].id:
            raise StateConflictError("recorded StageOutcome gate causation is inconsistent")
        return governing

    def _join_cohort_already_transitioned(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        definition: StageDefinition,
        outcome: StageOutcome,
    ) -> bool:
        runtime = self._recovery_runtime()
        transition_definition = runtime.catalog.lifecycle.transition_for(
            definition.id, outcome.outcome
        )
        cohort = {
            item.id
            for item in runtime.current_applicable_stage_instances_for_execution(
                repository, state, definition.id
            )
        }
        outcomes = {item.id: item for item in state.stage_outcomes}
        events = repository.events.read_all()
        current_completion_sequences = {
            str(event.stage_instance_id): event.sequence
            for event in events
            if event.type == "stage.outcome.recorded"
            and event.stage_instance_id in cohort
            and _mapping(event.payload.get("stage_outcome", {})).get("outcome")
            == outcome.outcome
        }
        if set(current_completion_sequences) != cohort:
            return False
        cohort_completed_at = max(current_completion_sequences.values())
        transition_sequences = {
            str(_mapping(event.payload.get("transition", {})).get("id")): event.sequence
            for event in events
            if event.type == "transition.applied"
        }
        return any(
            transition.stage_instance_id in cohort
            and transition.target_stage_id == transition_definition.target_stage_id
            and transition.terminal_status == transition_definition.terminal_status
            and (recorded := outcomes.get(transition.outcome_id)) is not None
            and recorded.outcome == outcome.outcome
            and transition_sequences.get(transition.id, 0) > cohort_completed_at
            for transition in state.transitions
        )

    def _reconcile_applied_transition_effect(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> tuple[CanonicalDemandState, bool]:
        """Repair a persisted transition whose terminal/release effect was interrupted."""

        events = repository.events.read_all()
        runtime = self._recovery_runtime()
        lifecycle = runtime.catalog.lifecycle
        for event in reversed(events):
            if event.type != "transition.applied":
                continue
            transition = Transition.from_mapping(
                _mapping(event.payload.get("transition", {}))
            )
            if transition.terminal_status is not None:
                terminated = any(
                    candidate.type in {"lifecycle.terminated", "lifecycle.completed"}
                    and candidate.causation_id == transition.id
                    for candidate in events
                )
                if terminated:
                    continue
                return (
                    repository.append(
                        event_type="lifecycle.terminated",
                        payload={"status": transition.terminal_status},
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=transition.stage_instance_id,
                        execution_id=event.execution_id,
                        causation_id=transition.id,
                    ),
                    True,
                )

            target_ref = str(transition.target_stage_id or "")
            if not target_ref:
                raise StateConflictError("recorded Transition has no target effect")
            target = lifecycle.stage(target_ref)
            if target.fan_out_by is not None:
                origin = state.stage(transition.stage_instance_id)
                outcome = next(item for item in state.stage_outcomes if item.id == transition.outcome_id)
                rule = lifecycle.transition_for(origin.stage_id, outcome.outcome)
                if rule.scope_strategy not in {"affected_scopes", "preserve_origin"}:
                    continue
                if rule.scope_strategy == "affected_scopes":
                    from agentsorch.lifecycle.definitions import Gap
                    outcome_event = next(item for item in events if item.type == "stage.outcome.recorded"
                                         and _mapping(item.payload.get("stage_outcome", {})).get("id") == outcome.id)
                    gates = self._governing_gates_for_recorded_outcome(
                        repository=repository, outcome_event=outcome_event, outcome=outcome,
                        definition=lifecycle.stage(origin.stage_id),
                    )
                    gap_ids = {ref for gate in gates for ref in gate.evaluated_input_refs}
                    # Resolution status may advance after the route; causal Gap facts stay immutable.
                    gaps = tuple(Gap.from_mapping(_mapping(item.payload.get("gap", {}))) for item in events
                                 if item.type == "gap.recorded" and _mapping(item.payload.get("gap", {})).get("id") in gap_ids)
                    causal_scopes = {ref for gap in gaps for ref in gap.affected_scope_refs}
                    historical_releases = {str(_mapping(item.payload.get("stage_instance", {})).get("scope_ref", ""))
                                           for item in events if item.type == "stage.created" and item.causation_id == transition.id}
                    if causal_scopes and causal_scopes.issubset(historical_releases):
                        continue
                    scopes = runtime.transition_resolver.resolve_scopes(
                        definition=rule, origin=origin, gaps=gaps,
                        canonical_scopes=tuple(unit.id for unit in state.current_applicable_implementation_units()),
                    )
                else:
                    scopes = (origin.scope_ref,)
                released_scopes = {str(_mapping(item.payload.get("stage_instance", {})).get("scope_ref", ""))
                                   for item in events if item.type == "stage.created" and item.causation_id == transition.id}
                missing = tuple(scope for scope in scopes if scope not in released_scopes)
                if not missing:
                    continue
                return runtime._release_target_stages(
                    repository=repository, state=state, target_ref=target_ref, run_id=run_id,
                    causation_id=transition.id, origin_scope_ref=origin.scope_ref,
                    scope_strategy=rule.scope_strategy, affected_scope_refs=missing,
                ), True
            released = any(
                candidate.type == "stage.created"
                and candidate.causation_id == transition.id
                and _mapping(candidate.payload.get("stage_instance", {})).get("stage_id")
                == target_ref
                for candidate in events
            )
            if released:
                continue
            return (
                runtime._release_target_stages(
                    repository=repository,
                    state=state,
                    target_ref=target_ref,
                    run_id=run_id,
                    causation_id=transition.id,
                ),
                True,
            )
        return state, False

    def _reconcile_running_stage_governance(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> tuple[CanonicalDemandState, bool]:
        """Finish governance after a successful persisted execution.

        A complete persisted gate bundle follows the original recovery path.
        When that bundle is partial, modern ``execution.recorded`` events may
        carry the exact accepted result; recovery deterministically recreates
        only missing governance facts through the configured evaluators, then
        continues through the same approval/outcome/transition path. No external
        execution or provider lookup occurs here.
        """

        runtime = self._recovery_runtime()
        lifecycle = runtime.catalog.lifecycle
        events = repository.events.read_all()
        for stage in runtime.current_applicable_stage_instances_for_execution(
            repository, state
        ):
            if stage.status != "running":
                continue
            execution_event = self._latest_execution_after_stage_start(events, stage)
            if execution_event is None:
                continue
            execution = _mapping(execution_event.payload.get("execution", {}))
            execution_id = str(execution.get("id", execution_event.execution_id or ""))
            if not execution_id:
                raise StateConflictError("running StageInstance execution identity is incomplete")
            if not self._execution_succeeded(execution_event):
                return (
                    repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": "execution_unsuccessful",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=execution_id,
                        causation_id=execution_id,
                    ),
                    True,
                )
            active_actions = tuple(
                item
                for item in state.pending_actions
                if item.get("stage_instance_id") == stage.id
                and item.get("status") != "resolved"
            )
            if active_actions:
                return (
                    repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": "human_decision_required",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=execution_id,
                        causation_id=str(active_actions[0].get("id", execution_id)),
                    ),
                    True,
                )

            definition = lifecycle.stage(stage.stage_id)
            if execution.get("envelope_schema_version") == 5:
                proposal_present = any(
                    item.get("stage_instance_id") == stage.id
                    and (
                        f"{item.get('contract_id')}@"
                        f"{item.get('contract_version')}"
                    )
                    in definition.outputs
                    and item.get("status") != "superseded"
                    for item in state.artifact_refs
                )
                if not proposal_present:
                    state, resumed_proposal = resume_incomplete_governance(
                        self,
                        repository=repository,
                        state=state,
                        stage=stage,
                        definition=definition,
                        execution_event=execution_event,
                        run_id=run_id,
                    )
                    if resumed_proposal:
                        return state, True
                if any(
                    item.stage_instance_id == stage.id
                    and item.gate_id in definition.completion_gate_refs
                    for item in state.gate_evaluations
                ):
                    state, progressed = reconcile_recorded_mutable_validation(
                        cast("ConfiguredLifecycleRuntime", runtime),
                        repository=repository,
                        state=state,
                        stage=stage,
                        run_id=run_id,
                    )
                    if progressed:
                        return state, True
                # Mutable execution is proposal-only. Until the dedicated
                # validation gate exists, leave it running so the configured
                # validator path can resume from any governed validation
                # executions without replaying the coder or a validator.
                continue
            bundle = self._gate_bundle_for_execution(
                events,
                stage_instance_id=stage.id,
                execution_event=execution_event,
            )
            required_gate_refs = {
                *definition.completion_gate_refs,
                *(
                    ref
                    for refs in definition.outcome_gate_refs.values()
                    for ref in refs
                ),
            }
            resumed_partial = False
            if any(ref not in bundle for ref in required_gate_refs):
                state, resumed_partial = resume_incomplete_governance(
                    self,
                    repository=repository,
                    state=state,
                    stage=stage,
                    definition=definition,
                    execution_event=execution_event,
                    run_id=run_id,
                )
                if resumed_partial:
                    if state.stage(stage.id).status == "blocked":
                        return state, True
                    events = repository.events.read_all()
                    bundle = self._gate_bundle_for_execution(
                        events,
                        stage_instance_id=stage.id,
                        execution_event=execution_event,
                    )

            completion_gates = self._top_level_gates(
                bundle, definition.completion_gate_refs
            )
            if completion_gates is None:
                if resumed_partial:
                    raise StateConflictError(
                        "accepted-result recovery left completion gates incomplete"
                    )
                continue
            completion_result = _aggregate_all(
                tuple(item.outcome for item in completion_gates)
            )
            valid_outcomes: list[str] = []
            if completion_result == "PASS":
                valid_outcomes.append("completed")
            outcome_gate_results: dict[str, tuple[GateEvaluation, ...]] = {}
            complete_outcome_bundle = True
            for outcome_name, gate_refs in definition.outcome_gate_refs.items():
                gates = self._top_level_gates(bundle, gate_refs)
                if gates is None:
                    complete_outcome_bundle = False
                    break
                outcome_gate_results[outcome_name] = gates
                if gates and all(item.outcome == "PASS" for item in gates):
                    valid_outcomes.append(outcome_name)
            if not complete_outcome_bundle:
                if resumed_partial:
                    raise StateConflictError(
                        "accepted-result recovery left outcome gates incomplete"
                    )
                continue
            if len(valid_outcomes) > 1:
                return (
                    repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": "ambiguous_stage_outcome",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=execution_id,
                    ),
                    True,
                )
            if not valid_outcomes:
                failing = next(
                    (item for item in completion_gates if item.outcome != "PASS"),
                    completion_gates[0],
                )
                if completion_result == "NEEDS_REVISION":
                    exhausted = (definition.max_correction_attempts is not None
                                 and runtime._correction_count(state, stage.id) >= definition.max_correction_attempts)
                    return (
                        repository.append(
                            event_type="stage.blocked" if exhausted else "stage.ready",
                            payload={
                                "stage_instance_id": stage.id,
                                "reason": "correction_limit_exceeded" if exhausted else "gate_needs_revision",
                            },
                            run_id=run_id,
                            lifecycle_instance_id=state.lifecycle_instance.id,
                            stage_instance_id=stage.id,
                            execution_id=execution_id,
                            causation_id=failing.id,
                        ),
                        True,
                    )
                return (
                    repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": f"gate_{completion_result.lower()}",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=execution_id,
                        causation_id=failing.id,
                    ),
                    True,
                )

            selected_outcome = valid_outcomes[0]
            governing_gates = (
                completion_gates
                if selected_outcome == "completed"
                else outcome_gate_results[selected_outcome]
            )
            transition_definition = lifecycle.transition_for(
                stage.stage_id, selected_outcome
            )
            used = runtime._transition_use_count(
                state, transition_definition.identity
            )
            if (
                transition_definition.max_uses is not None
                and used >= transition_definition.max_uses
            ):
                return (
                    repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": "lifecycle_loop_limit_exceeded",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=execution_id,
                        causation_id=governing_gates[0].id,
                    ),
                    True,
                )

            if selected_outcome == "completed":
                execution_artifacts = self._execution_artifacts(
                    events,
                    stage_instance_id=stage.id,
                    execution_id=execution_id,
                )
                artifacts = self._current_stage_candidates_for_recovery(
                    repository,
                    state,
                    stage,
                    definition,
                )
                current_ids = {artifact.id for artifact in artifacts}
                execution_ids = {artifact.id for artifact in execution_artifacts}
                if not execution_ids.issubset(current_ids):
                    raise StateConflictError(
                        "recovered execution artifacts are outside the current Stage artifact set"
                    )
                state = self._approve_recovered_artifacts(
                    repository=repository,
                    state=state,
                    stage=stage,
                    artifacts=artifacts,
                    governing_gates=governing_gates,
                    run_id=run_id,
                    execution_id=execution_id,
                )
                if transition_definition.target_stage_id is not None:
                    target = lifecycle.stage(transition_definition.target_stage_id)
                    if target.fan_out_by == "implementation_units":
                        unit_candidates, candidate_errors, relationship_errors = (
                            self._derive_unit_candidates_for_recovery(
                                stage, definition, artifacts
                            )
                        )
                        state = self._canonicalize_units_for_recovery(
                            repository=repository,
                            state=state,
                            stage=stage,
                            definition=definition,
                            artifacts=artifacts,
                            candidates=unit_candidates,
                            candidate_errors=candidate_errors,
                            relationship_errors=relationship_errors,
                            run_id=run_id,
                            execution_id=execution_id,
                        )

            outcome = StageOutcome.create(stage.id, selected_outcome)
            state = repository.append(
                event_type="stage.outcome.recorded",
                payload={"stage_outcome": outcome.to_mapping()},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=governing_gates[0].id,
            )
            if (
                selected_outcome == "completed"
                and definition.join == "all"
                and not runtime._current_join_satisfied(
                    repository, state, definition
                )
            ):
                return state, True
            state = self._apply_recorded_outcome_transition(
                repository=repository,
                state=state,
                stage=state.stage(stage.id),
                outcome=outcome,
                governing_gates=governing_gates,
                run_id=run_id,
                execution_id=execution_id,
            )
            return state, True
        return state, False

    def _reconcile_recorded_outcome_transition(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> CanonicalDemandState:
        """Resume interrupted governed routing before runnable selection."""

        state, repaired_governance = self._reconcile_running_stage_governance(
            repository=repository,
            state=state,
            run_id=run_id,
        )
        if repaired_governance:
            return state

        state, repaired_effect = self._reconcile_applied_transition_effect(
            repository=repository,
            state=state,
            run_id=run_id,
        )
        if repaired_effect:
            return state

        events = repository.events.read_all()
        runtime = self._recovery_runtime()
        lifecycle = runtime.catalog.lifecycle
        for event in reversed(events):
            if event.type != "stage.outcome.recorded":
                continue
            outcome = StageOutcome.from_mapping(
                _mapping(event.payload.get("stage_outcome", {}))
            )
            if self._transition_for_outcome(state, outcome.id) is not None:
                continue
            try:
                stage = state.stage(outcome.stage_instance_id)
                lineage_head = state.current_applicable_stage_instance(
                    stage.stage_id, stage.scope_ref
                )
                definition = lifecycle.stage(stage.stage_id)
            except ValueError:
                continue
            if lineage_head.id != stage.id or stage.status != outcome.status:
                continue
            if (
                definition.fan_out_by == "implementation_units"
                and not runtime.is_stage_instance_applicable(
                    repository, state, stage, definition
                )
            ):
                continue
            if outcome.outcome == "completed" and definition.join == "all":
                if not runtime._current_join_satisfied(repository, state, definition):
                    continue
                if self._join_cohort_already_transitioned(
                    repository=repository,
                    state=state,
                    definition=definition,
                    outcome=outcome,
                ):
                    continue
            governing_gates = self._governing_gates_for_recorded_outcome(
                repository=repository,
                outcome_event=event,
                outcome=outcome,
                definition=definition,
            )
            return self._apply_recorded_outcome_transition(
                repository=repository,
                state=state,
                stage=stage,
                outcome=outcome,
                governing_gates=governing_gates,
                run_id=run_id,
                execution_id=event.execution_id,
            )
        return state
