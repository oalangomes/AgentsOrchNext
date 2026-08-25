"""Regressions for governed post-execution recovery."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from agentsorch.lifecycle import GateEvaluation
from agentsorch.lifecycle.state import DemandEvent, DemandRepository
from agentsorch.state import StateConflictError


_HARNESS_NAME = "_agentsorch_governed_post_execution_harness"
_HARNESS_PATH = Path(__file__).with_name("test_technical_discovery_scoped_design.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)


def _stage_execution_count(state, stage_instance_id: str) -> int:
    return sum(
        item.get("stage_instance_id") == stage_instance_id
        for item in state.execution_refs
    )


def _events_for_stage(
    repository: DemandRepository, event_type: str, stage_instance_id: str
):
    return tuple(
        event
        for event in repository.events.read_all()
        if event.type == event_type and event.stage_instance_id == stage_instance_id
    )


def _assert_recovered_td_once(
    repository: DemandRepository, state, td_id: str
) -> None:
    assert _stage_execution_count(state, td_id) == 1
    assert len(_events_for_stage(repository, "stage.outcome.recorded", td_id)) == 1
    assert len(_events_for_stage(repository, "transition.applied", td_id)) == 1
    assert len(
        [
            event
            for event in repository.events.read_all()
            if event.type == "implementation-unit-set.activated"
            and event.stage_instance_id == td_id
        ]
    ) == 1
    assert len(
        [
            event
            for event in repository.events.read_all()
            if event.type == "implementation-unit.identified"
            and event.stage_instance_id == td_id
        ]
    ) == 2
    assert {
        item.scope_ref
        for item in state.current_applicable_stage_instances("implementation-design")
    } == {"A", "B"}


def test_resume_after_approval_before_first_unit_identification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    original_append = DemandRepository.append

    def crash_before_identification(
        self: DemandRepository, **kwargs: object
    ):
        if kwargs.get("event_type") == "implementation-unit.identified":
            raise RuntimeError("simulated crash after approval")
        return original_append(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_before_identification)
    with pytest.raises(RuntimeError, match="simulated crash after approval"):
        _HARNESS._advance(runtime, resolver, executor, "run-gov-approval-crash")
    monkeypatch.setattr(DemandRepository, "append", original_append)

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    interrupted = repository.current()
    td = interrupted.current_applicable_stage_instance("technical-discovery", "")
    assert td.status == "running"
    assert _stage_execution_count(interrupted, td.id) == 1
    assert any(
        item.get("stage_instance_id") == td.id and item.get("status") == "approved"
        for item in interrupted.artifact_refs
    )
    assert interrupted.implementation_units == ()
    assert interrupted.implementation_unit_set_ref == ""
    assert not _events_for_stage(repository, "stage.outcome.recorded", td.id)

    resumed = _HARNESS._advance(
        runtime, resolver, executor, "run-gov-approval-resume"
    )
    assert resumed.state is not None
    _assert_recovered_td_once(repository, resumed.state, td.id)


def test_resume_after_partial_unit_identification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    original_append = DemandRepository.append
    identified = 0

    def crash_on_second_identification(
        self: DemandRepository, **kwargs: object
    ):
        nonlocal identified
        if kwargs.get("event_type") == "implementation-unit.identified":
            identified += 1
            if identified == 2:
                raise RuntimeError("simulated crash after partial identification")
        return original_append(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_on_second_identification)
    with pytest.raises(RuntimeError, match="simulated crash after partial identification"):
        _HARNESS._advance(runtime, resolver, executor, "run-gov-partial-unit-crash")
    monkeypatch.setattr(DemandRepository, "append", original_append)

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    interrupted = repository.current()
    td = interrupted.current_applicable_stage_instance("technical-discovery", "")
    assert td.status == "running"
    assert _stage_execution_count(interrupted, td.id) == 1
    assert len(interrupted.implementation_units) == 1
    assert interrupted.implementation_unit_set_ref == ""
    assert not _events_for_stage(repository, "stage.outcome.recorded", td.id)

    resumed = _HARNESS._advance(
        runtime, resolver, executor, "run-gov-partial-unit-resume"
    )
    assert resumed.state is not None
    _assert_recovered_td_once(repository, resumed.state, td.id)


def test_resume_after_activation_before_stage_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    original_append = DemandRepository.append
    original_activate = DemandRepository.activate_implementation_unit_set
    activation_persisted = False

    def persist_activation(
        self: DemandRepository, **kwargs: object
    ):
        nonlocal activation_persisted
        state = original_activate(self, **kwargs)
        activation_persisted = True
        return state

    def crash_after_activation(
        self: DemandRepository, **kwargs: object
    ):
        if activation_persisted and kwargs.get("event_type") == "stage.outcome.recorded":
            raise RuntimeError("simulated crash after unit-set activation")
        return original_append(self, **kwargs)

    monkeypatch.setattr(
        DemandRepository,
        "activate_implementation_unit_set",
        persist_activation,
    )
    monkeypatch.setattr(DemandRepository, "append", crash_after_activation)
    with pytest.raises(RuntimeError, match="simulated crash after unit-set activation"):
        _HARNESS._advance(runtime, resolver, executor, "run-gov-activation-crash")
    monkeypatch.setattr(DemandRepository, "append", original_append)
    monkeypatch.setattr(
        DemandRepository,
        "activate_implementation_unit_set",
        original_activate,
    )

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    interrupted = repository.current()
    td = interrupted.current_applicable_stage_instance("technical-discovery", "")
    assert td.status == "running"
    assert _stage_execution_count(interrupted, td.id) == 1
    assert {item.id for item in interrupted.current_applicable_implementation_units()} == {
        "A",
        "B",
    }
    assert not _events_for_stage(repository, "stage.outcome.recorded", td.id)
    assert interrupted.current_applicable_stage_instances("implementation-design") == ()
    activation_count = len(
        _events_for_stage(repository, "implementation-unit-set.activated", td.id)
    )
    identified_count = len(
        _events_for_stage(repository, "implementation-unit.identified", td.id)
    )

    resumed = _HARNESS._advance(
        runtime, resolver, executor, "run-gov-activation-resume"
    )
    assert resumed.state is not None
    _assert_recovered_td_once(repository, resumed.state, td.id)
    assert len(
        _events_for_stage(repository, "implementation-unit-set.activated", td.id)
    ) == activation_count
    assert len(
        _events_for_stage(repository, "implementation-unit.identified", td.id)
    ) == identified_count

    events = repository.events.read_all()
    approved = max(
        event.sequence
        for event in events
        if event.type == "artifact.approved" and event.stage_instance_id == td.id
    )
    identified_sequences = [
        event.sequence
        for event in events
        if event.type == "implementation-unit.identified" and event.stage_instance_id == td.id
    ]
    activated = next(
        event.sequence
        for event in events
        if event.type == "implementation-unit-set.activated"
        and event.stage_instance_id == td.id
    )
    outcome = next(
        event.sequence
        for event in events
        if event.type == "stage.outcome.recorded" and event.stage_instance_id == td.id
    )
    transition = next(
        event.sequence
        for event in events
        if event.type == "transition.applied" and event.stage_instance_id == td.id
    )
    fanout = min(
        event.sequence
        for event in events
        if event.type == "stage.created" and event.payload.get("fan_out_set_ref")
    )
    assert approved < min(identified_sequences)
    assert max(identified_sequences) < activated < outcome < transition < fanout


def test_gate_bundle_is_bounded_to_exact_execution_attempt(tmp_path: Path) -> None:
    runtime = _HARNESS.ConfiguredLifecycleRuntime(tmp_path, _HARNESS._catalog())
    gate = _HARNESS._catalog().gate("technical-discovery-ready")
    old_gate = GateEvaluation.create(
        gate=gate,
        stage_instance_id="stage-td",
        outcome="PASS",
        evaluated_input_refs=gate.input_refs,
    )
    current_gate = GateEvaluation.create(
        gate=gate,
        stage_instance_id="stage-td",
        outcome="NEEDS_REVISION",
        reasons=("current-attempt",),
        evaluated_input_refs=gate.input_refs,
    )
    old_execution = DemandEvent.create(
        sequence=1,
        demand_id="demand",
        state_version=1,
        event_type="execution.recorded",
        payload={"execution": {"id": "exec-old", "status": "succeeded"}},
        run_id="run-old",
        stage_instance_id="stage-td",
        execution_id="exec-old",
    )
    old_gate_event = DemandEvent.create(
        sequence=2,
        demand_id="demand",
        state_version=2,
        event_type="gate.evaluated",
        payload={"gate_evaluation": old_gate.to_mapping()},
        run_id="run-old",
        stage_instance_id="stage-td",
        execution_id="exec-old",
    )
    current_execution = DemandEvent.create(
        sequence=3,
        demand_id="demand",
        state_version=3,
        event_type="execution.recorded",
        payload={"execution": {"id": "exec-current", "status": "succeeded"}},
        run_id="run-current",
        stage_instance_id="stage-td",
        execution_id="exec-current",
    )
    current_gate_event = DemandEvent.create(
        sequence=4,
        demand_id="demand",
        state_version=4,
        event_type="gate.evaluated",
        payload={"gate_evaluation": current_gate.to_mapping()},
        run_id="run-current",
        stage_instance_id="stage-td",
        execution_id="exec-current",
    )

    bundle = runtime._gate_bundle_for_execution(
        (old_execution, old_gate_event, current_execution, current_gate_event),
        stage_instance_id="stage-td",
        execution_event=current_execution,
    )
    assert bundle[gate.id].id == current_gate.id
    assert bundle[gate.id].outcome == "NEEDS_REVISION"
    assert bundle[gate.id].reasons == ("current-attempt",)


def test_activation_member_types_fail_closed_before_idempotent_noop(
    tmp_path: Path,
) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    unit = _HARNESS._unit_for_set(
        state,
        unit_id="1",
        set_ref="typed-members-set",
        scope="typed member",
    )
    materialized = _HARNESS._append_identified_unit(
        repository,
        state,
        unit,
        run_id="run-typed-member-identify",
    )
    producer = str(unit.provenance["producer_stage_instance_ref"])
    activated = repository.activate_implementation_unit_set(
        set_ref=unit.set_ref,
        members=("1",),
        technical_discovery_ref=unit.technical_discovery_ref,
        producer_stage_instance_ref=producer,
        run_id="run-typed-member-activate",
    )
    before = (
        activated.checksum,
        activated.state_version,
        len(repository.events.read_all()),
    )

    with pytest.raises(StateConflictError, match="contain only strings"):
        repository.append(
            event_type="implementation-unit-set.activated",
            payload={
                "set_ref": unit.set_ref,
                "members": [1],
                "technical_discovery_ref": unit.technical_discovery_ref,
                "producer_stage_instance_ref": producer,
            },
            run_id="run-typed-member-invalid-retry",
            lifecycle_instance_id=activated.lifecycle_instance.id,
            stage_instance_id=producer,
            causation_id=unit.technical_discovery_ref,
            correlation_id=unit.set_ref,
        )

    after = repository.current()
    assert (
        after.checksum,
        after.state_version,
        len(repository.events.read_all()),
    ) == before

    invalid_event = DemandEvent.create(
        sequence=activated.event_sequence + 1,
        demand_id=activated.demand_id,
        state_version=activated.state_version + 1,
        event_type="implementation-unit-set.activated",
        payload={
            "set_ref": unit.set_ref,
            "members": [1],
            "technical_discovery_ref": unit.technical_discovery_ref,
            "producer_stage_instance_ref": producer,
        },
        run_id="run-reducer-typed-member-invalid",
        lifecycle_instance_id=activated.lifecycle_instance.id,
        stage_instance_id=producer,
        causation_id=unit.technical_discovery_ref,
        correlation_id=unit.set_ref,
    )
    with pytest.raises(StateConflictError, match="contain only strings"):
        repository.reducer.reduce(activated, invalid_event)
