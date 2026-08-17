from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from agentsorch.lifecycle import (
    ArtifactCandidate,
    ArtifactContract,
    CapabilityBinding,
    ExecutionContextEnvelope,
    LifecycleDefinition,
    SourceArtifact,
    ValidationReport,
)
from agentsorch.lifecycle_runtime import DeterministicFakeExecutor, GovernedLifecycleRuntime
from agentsorch.lifecycle_state import CanonicalDemandState, DemandRepository, read_legacy_run_history
from agentsorch.state import EventStore, StateConflictError
from tests.harness.builders import (
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
)


def _advance(
    tmp_path: Path,
    *,
    run_id: str,
    executor: DeterministicFakeExecutor,
    lifecycle: LifecycleDefinition | None = None,
    binding: CapabilityBinding | None = None,
    source: SourceArtifact | None = None,
) -> tuple[DemandRepository, CanonicalDemandState]:
    demand = synthetic_demand()
    state = GovernedLifecycleRuntime(tmp_path).advance(
        demand=demand,
        lifecycle=lifecycle or synthetic_lifecycle(),
        source_artifact=source or source_artifact(),
        run_id=run_id,
        binding=binding or synthetic_binding(),
        executor=executor,
    )
    return DemandRepository(tmp_path, demand.id), state


def test_happy_path_persists_a_demand_scoped_lifecycle_and_replays(tmp_path: Path) -> None:
    executor = DeterministicFakeExecutor(execution_result())

    repository, state = _advance(tmp_path, run_id="run-1", executor=executor)

    assert executor.calls == 1
    assert state.demand_status == "completed"
    assert state.lifecycle_instance.status == "completed"
    assert state.stage_instances[0].status == "completed"
    assert state.accepted_artifact_ids
    assert state.gate_evaluations[0].outcome == "PASS"
    assert state.stage_outcomes[0].outcome == "completed"
    assert state.transitions[0].terminal_status == "completed"
    assert repository.replay().checksum == state.checksum
    execution = state.execution_refs[0]
    assert execution["binding_id"] == "synthetic-binding"
    assert all(event.run_id == "run-1" for event in repository.events.read_all())
    receipt_path = next((repository.directory / "runs" / "run-1" / "receipts").iterdir())
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["binding"] == {
        "id": "synthetic-binding",
        "capability": "produce-test-artifact",
    }
    assert receipt["provenance"]["demand_id"] == synthetic_demand().id


def test_invalid_artifact_is_not_accepted_or_silently_completed(tmp_path: Path) -> None:
    executor = DeterministicFakeExecutor(execution_result(artifact={}))

    _, state = _advance(tmp_path, run_id="run-invalid", executor=executor)

    assert state.demand_status == "active"
    assert state.stage_instances[0].status == "blocked"
    assert not state.accepted_artifact_ids
    assert state.validation_refs[0]["valid"] is False
    assert state.gate_evaluations[0].outcome == "NEEDS_REVISION"
    assert not state.stage_outcomes
    assert not state.transitions


def test_gate_policy_not_executor_output_controls_non_passing_gate(tmp_path: Path) -> None:
    result = execution_result()
    executor = DeterministicFakeExecutor(result)

    _, state = _advance(
        tmp_path,
        run_id="run-gate",
        executor=executor,
        lifecycle=synthetic_lifecycle(gate_outcome="BLOCKED"),
    )

    assert "gate_outcome" not in result.outputs
    assert state.execution_refs[0]["status"] == "succeeded"
    assert state.validation_refs[0]["valid"] is True
    assert state.gate_evaluations[0].outcome == "BLOCKED"
    assert state.stage_instances[0].status == "blocked"
    assert not state.stage_outcomes
    assert not state.transitions


def test_stage_outcome_is_governed_by_definition_not_executor(tmp_path: Path) -> None:
    result = execution_result()

    _, state = _advance(
        tmp_path,
        run_id="run-alternate-outcome",
        executor=DeterministicFakeExecutor(result),
        lifecycle=synthetic_lifecycle(successful_outcome="accepted-with-notes"),
    )

    assert "stage_outcome" not in result.outputs
    assert state.stage_outcomes[0].outcome == "accepted-with-notes"
    assert state.demand_status == "completed"


def test_replay_has_no_executor_effects(tmp_path: Path) -> None:
    executor = DeterministicFakeExecutor(execution_result())

    repository, state = _advance(tmp_path, run_id="run-replay", executor=executor)
    replayed = repository.replay()

    assert executor.calls == 1
    assert replayed.checksum == state.checksum
    assert replayed.state_version == state.state_version


def test_second_run_resumes_the_same_demand_aggregate(tmp_path: Path) -> None:
    lifecycle = synthetic_lifecycle(gate_outcome="BLOCKED")
    executor = DeterministicFakeExecutor(execution_result())
    repository, first = _advance(
        tmp_path, run_id="run-1", executor=executor, lifecycle=lifecycle
    )

    _, second = _advance(tmp_path, run_id="run-2", executor=executor, lifecycle=lifecycle)

    assert second.lifecycle_instance.id == first.lifecycle_instance.id
    assert second.state_version > first.state_version
    assert second.run_ids == ("run-1", "run-2")
    assert executor.calls == 1
    assert repository.replay().checksum == second.checksum


def test_optimistic_concurrency_rejects_a_stale_demand_write(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
        lifecycle=synthetic_lifecycle(gate_outcome="BLOCKED"),
    )

    repository.append(
        event_type="run.resumed",
        payload={},
        run_id="run-2",
        expected_state_version=state.state_version,
    )

    with pytest.raises(StateConflictError, match="expected"):
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id="run-3",
            expected_state_version=state.state_version,
        )


def test_concurrent_append_commits_exactly_one_event_and_snapshot(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
        lifecycle=synthetic_lifecycle(gate_outcome="BLOCKED"),
    )
    barrier = threading.Barrier(2)
    results: list[CanonicalDemandState] = []
    conflicts: list[StateConflictError] = []
    result_lock = threading.Lock()

    def append_from_independent_repository(run_id: str) -> None:
        independent = DemandRepository(tmp_path, synthetic_demand().id)
        barrier.wait()
        try:
            result = independent.append(
                event_type="run.resumed",
                payload={},
                run_id=run_id,
                expected_state_version=state.state_version,
            )
        except StateConflictError as exc:
            with result_lock:
                conflicts.append(exc)
        else:
            with result_lock:
                results.append(result)

    first = threading.Thread(target=append_from_independent_repository, args=("run-2",))
    second = threading.Thread(target=append_from_independent_repository, args=("run-3",))
    first.start()
    second.start()
    first.join()
    second.join()

    assert len(results) == 1
    assert len(conflicts) == 1
    events = repository.events.read_all()
    assert len(events) == state.state_version + 1
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert repository.replay().checksum == repository.current().checksum


def test_required_fields_accept_false_zero_and_empty_string_but_reject_absence() -> None:
    contract = ArtifactContract(id="presence-contract", version=1, required_fields=("a", "b", "c"))
    present = ArtifactCandidate.create(
        execution_id="execution-1",
        contract=contract,
        payload={"a": False, "b": 0, "c": ""},
    )
    missing = ArtifactCandidate.create(
        execution_id="execution-2",
        contract=contract,
        payload={"a": False, "b": 0},
    )

    assert ValidationReport.for_candidate(present, contract).valid is True
    assert ValidationReport.for_candidate(missing, contract).violations == (
        "missing required field: c",
    )


def test_binding_identity_is_operational_not_semantic_envelope_content(tmp_path: Path) -> None:
    contract = ArtifactContract(id="test-artifact", version=1, required_fields=("value",))
    envelope_a = ExecutionContextEnvelope.create(
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run",
        base_state_version=3,
        base_state_checksum="state",
        objective="objective",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=contract,
    )
    envelope_b = ExecutionContextEnvelope.create(
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run",
        base_state_version=3,
        base_state_checksum="state",
        objective="objective",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=contract,
    )

    assert envelope_a.id == envelope_b.id
    assert envelope_a.checksum == envelope_b.checksum
    assert "binding" not in envelope_a.to_mapping()

    binding_a = synthetic_binding("binding-a")
    binding_b = synthetic_binding("binding-b")
    repository_a, state_a = _advance(
        tmp_path / "a",
        run_id="run-a",
        executor=DeterministicFakeExecutor(execution_result()),
        binding=binding_a,
    )
    repository_b, state_b = _advance(
        tmp_path / "b",
        run_id="run-b",
        executor=DeterministicFakeExecutor(execution_result()),
        binding=binding_b,
    )

    assert state_a.execution_refs[0]["binding_id"] == "binding-a"
    assert state_b.execution_refs[0]["binding_id"] == "binding-b"
    receipt_a = json.loads(
        next((repository_a.directory / "runs" / "run-a" / "receipts").iterdir()).read_text(
            encoding="utf-8"
        )
    )
    receipt_b = json.loads(
        next((repository_b.directory / "runs" / "run-b" / "receipts").iterdir()).read_text(
            encoding="utf-8"
        )
    )
    assert receipt_a["binding"]["id"] == "binding-a"
    assert receipt_b["binding"]["id"] == "binding-b"


def test_definition_checksum_is_pinned_and_rejects_same_version_drift(tmp_path: Path) -> None:
    original = synthetic_lifecycle(gate_outcome="BLOCKED")
    repository, _ = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
        lifecycle=original,
    )
    events_before = (repository.directory / "events.jsonl").read_text(encoding="utf-8")
    snapshot_before = repository.current().checksum

    with pytest.raises(ValueError, match="drift"):
        _advance(
            tmp_path,
            run_id="run-2",
            executor=DeterministicFakeExecutor(execution_result()),
            lifecycle=synthetic_lifecycle(
                gate_outcome="BLOCKED",
                successful_outcome="content-changed",
            ),
        )

    assert (repository.directory / "events.jsonl").read_text(encoding="utf-8") == events_before
    assert repository.current().checksum == snapshot_before


def test_source_artifact_id_is_immutable_and_idempotent(tmp_path: Path) -> None:
    demand = synthetic_demand()
    repository = DemandRepository(tmp_path, demand.id)
    repository.ensure(demand=demand, lifecycle=synthetic_lifecycle(), run_id="run-1")
    original = source_artifact()
    first = repository.record_source(original, run_id="run-1")
    second = repository.record_source(original, run_id="run-1")
    source_path = repository.directory / "sources" / f"{original.id}.json"
    persisted_before = source_path.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="different content"):
        repository.record_source(
            SourceArtifact(
                id=original.id,
                type=original.type,
                content={"requirement": "changed"},
                source=original.source,
            ),
            run_id="run-1",
        )

    assert second.checksum == first.checksum
    assert source_path.read_text(encoding="utf-8") == persisted_before
    assert repository.current().source_artifact_refs[0]["checksum"] == original.with_checksum().checksum
    assert repository.replay().checksum == repository.current().checksum


def test_legacy_run_history_preserves_receipts_without_mutating_legacy_files(tmp_path: Path) -> None:
    legacy_run = tmp_path / "legacy-run"
    legacy_run.mkdir()
    demand = synthetic_demand()
    (legacy_run / "demand.json").write_text(
        json.dumps(demand.to_mapping()), encoding="utf-8"
    )
    events = EventStore(legacy_run / "events.jsonl", legacy_run.name)
    original = events.append("run.started", state_version=1, data={"legacy": True})
    receipt_dir = legacy_run / "receipts"
    receipt_dir.mkdir()
    legacy_receipt = {
        "execution_id": "legacy-execution",
        "run_id": original.run_id,
        "provenance": {"provider": "legacy"},
    }
    receipt_path = receipt_dir / "legacy-execution.json"
    receipt_path.write_text(json.dumps(legacy_receipt), encoding="utf-8")
    receipt_before = receipt_path.read_text(encoding="utf-8")

    history = read_legacy_run_history(legacy_run)

    assert history.demand.id == demand.id
    assert history.events[0].type == "legacy.run-event.imported"
    assert history.events[0].payload["legacy_event"] == original.to_mapping()
    assert history.receipts[0]["receipt"] == legacy_receipt
    assert history.receipts[0]["source_path"] == str(receipt_path.resolve())
    assert EventStore(legacy_run / "events.jsonl", legacy_run.name).read_all() == (original,)
    assert receipt_path.read_text(encoding="utf-8") == receipt_before

    repository = DemandRepository(tmp_path, demand.id)
    adapted = repository.import_legacy_run(
        legacy_run, lifecycle=synthetic_lifecycle(), import_run_id="legacy-import"
    )
    assert adapted.legacy_event_refs[0] == original.to_mapping()
    assert adapted.legacy_receipt_refs[0]["checksum"] == history.receipts[0]["checksum"]
    assert adapted.legacy_receipt_refs[0]["receipt"] == legacy_receipt
    assert repository.replay().checksum == adapted.checksum
