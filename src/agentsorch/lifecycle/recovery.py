"""Crash-safe reconciliation for governed lifecycle outcomes and transitions.

The mixin keeps recovery semantics generic and configuration-driven. It never
re-evaluates executor output: it only resumes commands whose governed facts are
already persisted.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, cast

from agentsorch.lifecycle.definitions import (
    GateEvaluation,
    LifecycleDefinition,
    StageDefinition,
    StageInstance,
    StageOutcome,
    Transition,
    TransitionDefinition,
    TransitionResolver,
)
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    DemandEvent,
    DemandRepository,
)
from agentsorch.state import StateConflictError


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


class _RecoveryCatalog(Protocol):
    @property
    def lifecycle(self) -> LifecycleDefinition: ...


class _RecoveryRuntimeDependencies(Protocol):
    @property
    def catalog(self) -> _RecoveryCatalog: ...

    @property
    def transition_resolver(self) -> TransitionResolver: ...

    def _transition_use_count(
        self, state: CanonicalDemandState, definition_id: str
    ) -> int: ...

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
    ) -> bool: ...

    def current_applicable_stage_instances_for_execution(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_ref: str | None = None,
    ) -> tuple[StageInstance, ...]: ...

    def _release_target_stages(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        target_ref: str,
        run_id: str,
        causation_id: str,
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

    @staticmethod
    def _transition_for_outcome(
        state: CanonicalDemandState, outcome_id: str
    ) -> Transition | None:
        return next(
            (item for item in state.transitions if item.outcome_id == outcome_id),
            None,
        )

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
        return runtime._release_target_stages(
            repository=repository,
            state=state,
            target_ref=str(transition.target_stage_id),
            run_id=run_id,
            causation_id=transition.id,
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

        by_ref: dict[str, GateEvaluation] = {}
        for event in reversed(repository.events.read_all()):
            if event.sequence >= outcome_event.sequence:
                continue
            if (
                event.type != "gate.evaluated"
                or event.stage_instance_id != outcome.stage_instance_id
            ):
                continue
            evaluation = GateEvaluation.from_mapping(
                _mapping(event.payload.get("gate_evaluation", {}))
            )
            if evaluation.gate_id in gate_refs and evaluation.gate_id not in by_ref:
                by_ref[evaluation.gate_id] = evaluation
            if len(by_ref) == len(gate_refs):
                break

        if set(by_ref) != set(gate_refs):
            raise StateConflictError("recorded StageOutcome governing gate history is incomplete")
        governing = tuple(by_ref[ref] for ref in gate_refs)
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
        return any(
            transition.stage_instance_id in cohort
            and transition.target_stage_id == transition_definition.target_stage_id
            and transition.terminal_status == transition_definition.terminal_status
            and (recorded := outcomes.get(transition.outcome_id)) is not None
            and recorded.outcome == outcome.outcome
            for transition in state.transitions
        )

    def _reconcile_applied_transition_effect(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> tuple[CanonicalDemandState, bool]:
        """Repair a persisted transition whose terminal/release effect was interrupted.

        Fan-out targets remain delegated to the causal-set reconciler in the
        configured runtime. This method closes the equivalent crash window for
        unscoped targets and terminal transitions.
        """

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
                continue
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

    def _reconcile_recorded_outcome_transition(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> CanonicalDemandState:
        """Resume interrupted governed routing before runnable selection."""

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
