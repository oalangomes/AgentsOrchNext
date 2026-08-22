"""Durability regressions for Slice 03 causal fan-out and unit-set identity."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from agentsorch.lifecycle import ImplementationUnit
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.state import StateConflictError


_HARNESS_NAME = "_agentsorch_slice03_harness"
_HARNESS_PATH = Path(__file__).with_name("test_lifecycle_slice03.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)


def test_rc_01_interrupted_fanout_is_reconciled_on_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    original_release = runtime._release_target_stages

    def crash_release(**kwargs: object) -> None:
        del kwargs
        raise RuntimeError("simulated crash before fan-out release")

    monkeypatch.setattr(runtime, "_release_target_stages", crash_release)
    with pytest.raises(RuntimeError, match="simulated crash before fan-out release"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            "run-technical-crash-before-fanout",
        )

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    interrupted = repository.current()
    assert interrupted.implementation_unit_set_ref
    assert interrupted.current_applicable_stage_instances("implementation-design") == ()
    assert any(
        transition.target_stage_id == "implementation-design"
        for transition in interrupted.transitions
    )

    monkeypatch.setattr(runtime, "_release_target_stages", original_release)
    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-resume-fanout",
    )
    assert resumed.state is not None
    current_set_ref = resumed.state.implementation_unit_set_ref
    scoped = tuple(
        item
        for item in resumed.state.stage_instances
        if item.stage_id == "implementation-design"
        and runtime._stage_fan_out_set_ref(repository, item.id) == current_set_ref
    )
    assert {item.scope_ref for item in scoped} == {"A", "B"}
    assert len(scoped) == 2
    assert len(
        [
            event
            for event in repository.events.read_all()
            if event.type == "stage.created"
            and event.payload.get("fan_out_set_ref") == current_set_ref
        ]
    ) == 2


def test_rc_02_partial_fanout_preserves_existing_scope_and_creates_only_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, executor = _HARNESS._through_functional(
        tmp_path,
        [_HARNESS._technical_result(), _HARNESS._iuc_result("A")],
    )
    original_append = DemandRepository.append
    fanout_calls = 0

    def crash_on_second_fanout(
        self: DemandRepository, **kwargs: object
    ):
        nonlocal fanout_calls
        payload = kwargs.get("payload")
        if (
            kwargs.get("event_type") == "stage.created"
            and isinstance(payload, dict)
            and payload.get("fan_out_set_ref")
        ):
            fanout_calls += 1
            if fanout_calls == 2:
                raise RuntimeError("simulated crash during fan-out release")
        return original_append(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_on_second_fanout)
    with pytest.raises(RuntimeError, match="simulated crash during fan-out release"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            "run-technical-partial-fanout",
        )
    monkeypatch.setattr(DemandRepository, "append", original_append)

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    partial = repository.current()
    current_set_ref = partial.implementation_unit_set_ref
    created_before = tuple(
        item
        for item in partial.stage_instances
        if item.stage_id == "implementation-design"
        and runtime._stage_fan_out_set_ref(repository, item.id) == current_set_ref
    )
    assert len(created_before) == 1
    preserved_id = created_before[0].id

    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        "run-resume-partial-fanout",
    )
    assert resumed.state is not None
    created_after = tuple(
        item
        for item in resumed.state.stage_instances
        if item.stage_id == "implementation-design"
        and runtime._stage_fan_out_set_ref(repository, item.id) == current_set_ref
    )
    assert {item.scope_ref for item in created_after} == {"A", "B"}
    assert len(created_after) == 2
    assert preserved_id in {item.id for item in created_after}
    assert len(
        [
            event
            for event in repository.events.read_all()
            if event.type == "stage.created"
            and event.payload.get("fan_out_set_ref") == current_set_ref
        ]
    ) == 2


def test_si_01_current_activated_set_rejects_late_membership_mutation(
    tmp_path: Path,
) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    governing = state.current_applicable_implementation_units()[0]
    producer = str(governing.provenance["producer_stage_instance_ref"])
    late = ImplementationUnit.create(
        id="C",
        demand_ref=state.demand_id,
        scope="late member",
        depends_on=(),
        technical_discovery_ref=governing.technical_discovery_ref,
        set_ref=state.implementation_unit_set_ref,
        provenance={
            "derived_from_artifact_ref": governing.technical_discovery_ref,
            "producer_stage_instance_ref": producer,
            "governed_candidate_checksum": "late-candidate",
        },
    )
    before = (
        state.checksum,
        state.state_version,
        len(repository.events.read_all()),
    )

    with pytest.raises(StateConflictError, match="membership is immutable"):
        repository.append(
            event_type="implementation-unit.identified",
            payload={"implementation_unit": late.to_mapping()},
            run_id="run-late-member",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=producer,
            causation_id=late.technical_discovery_ref,
            correlation_id=late.set_ref,
        )

    after = repository.current()
    assert (
        after.checksum,
        after.state_version,
        len(repository.events.read_all()),
    ) == before


def test_si_02_historical_activated_set_membership_is_also_immutable(
    tmp_path: Path,
) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    s1 = repository.current()
    s1_ref = s1.implementation_unit_set_ref

    a_s2 = _HARNESS._unit_for_set(
        s1,
        unit_id="A",
        set_ref="manual-s2",
        scope="api-v2",
    )
    b_s2 = _HARNESS._unit_for_set(
        s1,
        unit_id="B",
        set_ref="manual-s2",
        scope="web-v2",
        depends_on=("A",),
    )
    materialized = _HARNESS._append_identified_unit(
        repository,
        s1,
        a_s2,
        run_id="run-history-s2-a",
    )
    materialized = _HARNESS._append_identified_unit(
        repository,
        materialized,
        b_s2,
        run_id="run-history-s2-b",
    )
    producer = str(a_s2.provenance["producer_stage_instance_ref"])
    s2 = repository.activate_implementation_unit_set(
        set_ref="manual-s2",
        members=("A", "B"),
        technical_discovery_ref=a_s2.technical_discovery_ref,
        producer_stage_instance_ref=producer,
        run_id="run-history-s2-activate",
    )
    assert s2.implementation_unit_set_ref == "manual-s2"

    governing_s1 = next(
        ImplementationUnit.from_mapping(item)
        for item in s2.implementation_units
        if item.get("set_ref") == s1_ref and item.get("id") == "A"
    )
    old_producer = str(
        governing_s1.provenance["producer_stage_instance_ref"]
    )
    late_old = ImplementationUnit.create(
        id="C",
        demand_ref=s2.demand_id,
        scope="late historical member",
        depends_on=(),
        technical_discovery_ref=governing_s1.technical_discovery_ref,
        set_ref=s1_ref,
        provenance={
            "derived_from_artifact_ref": governing_s1.technical_discovery_ref,
            "producer_stage_instance_ref": old_producer,
            "governed_candidate_checksum": "late-historical-candidate",
        },
    )
    before = (
        s2.checksum,
        s2.state_version,
        len(repository.events.read_all()),
    )

    with pytest.raises(StateConflictError, match="membership is immutable"):
        repository.append(
            event_type="implementation-unit.identified",
            payload={"implementation_unit": late_old.to_mapping()},
            run_id="run-late-historical-member",
            lifecycle_instance_id=s2.lifecycle_instance.id,
            stage_instance_id=old_producer,
            causation_id=late_old.technical_discovery_ref,
            correlation_id=late_old.set_ref,
        )

    after = repository.current()
    assert (
        after.checksum,
        after.state_version,
        len(repository.events.read_all()),
    ) == before
