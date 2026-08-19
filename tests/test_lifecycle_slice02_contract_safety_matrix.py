"""Negative contract matrix for fail-closed lifecycle/runtime safety semantics."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.lifecycle import (
    ArtifactCandidate,
    Gap,
    GateDefinition,
    StageInstance,
    TransitionDefinition,
)
from agentsorch.lifecycle_state import DemandRepository
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    SequenceExecutor,
    _advance_happy_solution,
    _catalog,
    _demand,
    _solution_result,
)
from tests.test_lifecycle_slice02_event_safety import _persist_legacy_slice01


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"kind": "unknown"}, "gate kind is invalid"),
        ({"aggregation": "unknown"}, "gate aggregation is invalid"),
        ({"input_refs": ()}, "must declare its governed input refs"),
        ({"aggregation": "at_least", "threshold": None}, "requires a positive threshold"),
        ({"aggregation": "at_least", "threshold": 0}, "requires a positive threshold"),
        ({"aggregation": "all", "threshold": 1}, "only an at_least gate"),
        ({"schema_version": 99}, "unsupported GateDefinition schema version"),
        (
            {"schema_version": 1, "kind": "gap", "gap_type": "architecture_gap"},
            "v1 GateDefinition cannot carry Gap semantics",
        ),
        (
            {
                "schema_version": 2,
                "kind": "gap",
                "gap_type": "architecture_gap",
                "evidence_need_kinds": ("domain-rules",),
            },
            "v2 GateDefinition cannot carry Gap evidence",
        ),
        (
            {"schema_version": 2, "kind": "gap", "gap_type": ""},
            "requires v2+ and an expected gap type",
        ),
        (
            {"schema_version": 3, "kind": "gap", "gap_type": "architecture_gap"},
            "requires governed evidence need kinds",
        ),
        (
            {"schema_version": 2, "kind": "artifact", "gap_type": "architecture_gap"},
            "only a Gap gate",
        ),
    ],
)
def test_gate_definition_invalid_contract_matrix(kwargs: dict[str, object], message: str) -> None:
    base: dict[str, object] = {
        "id": "gate-safety",
        "kind": "artifact",
        "aggregation": "all",
        "input_refs": ("artifact@1",),
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        GateDefinition(**base)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"target_stage_id": None, "terminal_status": None}, "exactly one target"),
        (
            {"target_stage_id": "b", "terminal_status": "completed"},
            "exactly one target",
        ),
        (
            {"target_stage_id": None, "terminal_status": "nonsense"},
            "terminal status is invalid",
        ),
        ({"schema_version": 99}, "unsupported TransitionDefinition schema version"),
        (
            {"schema_version": 1, "max_uses": 2},
            "v1 TransitionDefinition cannot carry v2 loop policy",
        ),
        (
            {"schema_version": 2, "scope_strategy": "unscoped", "preserve_scope": True},
            "uses scope_strategy, not preserve_scope",
        ),
        (
            {"schema_version": 2, "scope_strategy": ""},
            "requires a scope strategy",
        ),
        (
            {"schema_version": 2, "scope_strategy": "typo"},
            "unsupported v2 transition scope strategy",
        ),
        (
            {"schema_version": 2, "scope_strategy": "unscoped", "max_uses": 0},
            "max_uses must be positive",
        ),
    ],
)
def test_transition_definition_invalid_contract_matrix(
    kwargs: dict[str, object], message: str
) -> None:
    base: dict[str, object] = {
        "from_stage_id": "a",
        "outcome": "completed",
        "target_stage_id": "b",
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        TransitionDefinition(**base)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"schema_version": 2}, "unsupported Gap schema version"),
        ({"status": "unknown"}, "status must be open or resolved"),
        ({"type": ""}, "requires type, origin, evidence, and causation"),
        ({"origin_stage_instance_ref": ""}, "requires type, origin, evidence, and causation"),
        ({"evidence_refs": ()}, "requires type, origin, evidence, and causation"),
        ({"causation_ref": ""}, "requires type, origin, evidence, and causation"),
    ],
)
def test_gap_invalid_contract_matrix(kwargs: dict[str, object], message: str) -> None:
    base: dict[str, object] = {
        "id": "gap-safety",
        "type": "architecture_gap",
        "origin_stage_instance_ref": "stage-1",
        "affected_scope_refs": (),
        "evidence_refs": ("evidence-1",),
        "status": "open",
        "provenance": {},
        "causation_ref": "execution-1",
        "schema_version": 1,
        "checksum": "checksum-value",
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        Gap(**base)  # type: ignore[arg-type]


def test_artifact_candidate_rejects_non_positive_revision() -> None:
    contract = _catalog().contract("product-breakdown@1")
    with pytest.raises(ValueError, match="revision must be positive"):
        ArtifactCandidate.create(
            execution_id="execution",
            contract=contract,
            payload={"items": []},
            stage_instance_id="stage",
            artifact_revision=0,
        )


@pytest.mark.parametrize("schema_version", [-1, 3, 99])
def test_stage_instance_rejects_unknown_schema_versions(schema_version: int) -> None:
    from agentsorch.contracts import Demand
    from agentsorch.lifecycle import LifecycleInstance

    lifecycle = _catalog().lifecycle
    instance = LifecycleInstance.create(Demand(id="d-stage-schema", goal="test"), lifecycle)
    with pytest.raises(ValueError, match="unsupported StageInstance schema version"):
        StageInstance.create(instance, "solution-definition", visit=1, schema_version=schema_version)


def test_stage_instance_v1_cannot_smuggle_lineage() -> None:
    from agentsorch.contracts import Demand
    from agentsorch.lifecycle import LifecycleInstance

    lifecycle = _catalog().lifecycle
    instance = LifecycleInstance.create(Demand(id="d-stage-lineage", goal="test"), lifecycle)
    with pytest.raises(ValueError, match="v1 StageInstance cannot carry lineage fields"):
        StageInstance.create(
            instance,
            "solution-definition",
            visit=2,
            schema_version=1,
            supersedes_stage_instance_ref="old-stage",
        )


def test_stage_revisit_wrong_visit_is_rejected_without_event_mutation(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    current = state.current_applicable_stage_instance("functional-design", "")
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=current.visit + 2,
        scope_ref="",
        supersedes_stage_instance_ref=current.id,
        schema_version=2,
    )
    before_events = repository.events.read_all()
    with pytest.raises(StateConflictError, match="visit must increment"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-wrong-stage-visit",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
    assert repository.events.read_all() == before_events


def test_stage_revisit_unknown_predecessor_is_rejected_without_event_mutation(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=2,
        scope_ref="",
        supersedes_stage_instance_ref="missing-stage",
        schema_version=2,
    )
    before_events = repository.events.read_all()
    with pytest.raises(StateConflictError, match="same-key predecessor"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-missing-stage-predecessor",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
    assert repository.events.read_all() == before_events


def test_stage_from_another_lifecycle_is_rejected_without_event_mutation(tmp_path: Path) -> None:
    from agentsorch.contracts import Demand
    from agentsorch.lifecycle import LifecycleInstance

    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    foreign_lifecycle = LifecycleInstance.create(
        Demand(id="foreign-demand", goal="foreign"), _catalog().lifecycle
    )
    rogue = StageInstance.create(
        foreign_lifecycle,
        "technical-discovery",
        visit=1,
        scope_ref="",
        schema_version=2,
    )
    before_events = repository.events.read_all()
    with pytest.raises(StateConflictError, match="another lifecycle instance"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-foreign-stage",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )
    assert repository.events.read_all() == before_events


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (lambda lifecycle: replace(lifecycle, id="different-lifecycle"), "explicit supported migration"),
        (lambda lifecycle: replace(lifecycle, version=lifecycle.version + 1), "explicit supported migration"),
        (lambda lifecycle: replace(lifecycle, entry_stage="functional-design"), "explicit supported migration"),
    ],
)
def test_migration_rejects_identity_contract_drift(
    tmp_path: Path, mutator, message: str
) -> None:
    repository, target = _persist_legacy_slice01(tmp_path)
    invalid = mutator(target)
    before_events = repository.events.read_all()
    with pytest.raises(ValueError, match=message):
        repository.migrate_lifecycle_definition(
            lifecycle=invalid,
            run_id="run-invalid-migration-identity",
            target_state_schema_version=5,
        )
    assert repository.events.read_all() == before_events


def test_migration_rejects_implicit_state_schema_change_for_same_definition(tmp_path: Path) -> None:
    repository, _ = _persist_legacy_slice01(tmp_path)
    persisted = repository.pinned_lifecycle()
    with pytest.raises(ValueError, match="cannot implicitly change state schema"):
        repository.migrate_lifecycle_definition(
            lifecycle=persisted,
            run_id="run-implicit-schema-change",
            target_state_schema_version=5,
        )


def test_migration_rejects_unsupported_target_state_schema(tmp_path: Path) -> None:
    repository, target = _persist_legacy_slice01(tmp_path)
    with pytest.raises(ValueError, match="explicit supported migration"):
        repository.migrate_lifecycle_definition(
            lifecycle=target,
            run_id="run-invalid-target-schema",
            target_state_schema_version=6,
        )
