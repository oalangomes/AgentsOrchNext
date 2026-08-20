from __future__ import annotations

import json
import multiprocessing
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace as dataclass_replace
from multiprocessing.queues import Queue
from pathlib import Path

import pytest
from agentsorch.contracts import ExecutionResult

from agentsorch.lifecycle import (
    ArtifactCandidate,
    ArtifactContract,
    CapabilityBinding,
    ExecutionContextEnvelope,
    LifecycleDefinition,
    SourceArtifact,
    StageInstance,
    StageResolutionRegistry,
    TransitionDefinition,
    ValidationReport,
)
from agentsorch.lifecycle.runtime import (
    DeterministicFakeExecutor,
    GateEvaluator,
    GovernedLifecycleRuntime,
)
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    DemandRepository,
    read_legacy_run_history,
)
from agentsorch.state import EventStore, StateConflictError
from tests.harness.builders import (
    DeterministicFakeGateEvaluator,
    execution_result,
    source_artifact,
    synthetic_binding,
    synthetic_demand,
    synthetic_lifecycle,
    synthetic_resolution_registry,
)


def _append_from_process(
    workspace: str,
    demand_id: str,
    expected_event_sequence: int,
    run_id: str,
    result_queue: Queue[str],
) -> None:
    repository = DemandRepository(Path(workspace), demand_id)
    try:
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id=run_id,
            expected_event_sequence=expected_event_sequence,
        )
    except StateConflictError:
        result_queue.put("conflict")
    else:
        result_queue.put("committed")


def _advance(
    tmp_path: Path,
    *,
    run_id: str,
    executor: DeterministicFakeExecutor,
    lifecycle: LifecycleDefinition | None = None,
    binding: CapabilityBinding | None = None,
    source: SourceArtifact | None = None,
    gate_evaluator: GateEvaluator | None = None,
) -> tuple[DemandRepository, CanonicalDemandState]:
    demand = synthetic_demand()
    lifecycle_value = lifecycle or synthetic_lifecycle()
    state = GovernedLifecycleRuntime(
        tmp_path,
        gate_evaluator=gate_evaluator,
        resolution_registry=synthetic_resolution_registry(
            successful_outcome=lifecycle_value.stages[0].allowed_outcomes[0]
        ),
    ).advance(
        demand=demand,
        lifecycle=lifecycle_value,
        source_artifact=source or source_artifact(),
        run_id=run_id,
        binding=binding or synthetic_binding(),
        executor=executor,
    )
    return DemandRepository(tmp_path, demand.id), state


@dataclass
class AuditObservingExecutor:
    """Harness executor that proves the envelope was persisted before invocation."""

    workspace: Path
    demand_id: str
    run_id: str
    result: ExecutionResult
    observed: ExecutionContextEnvelope | None = None

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        execution_path = (
            self.workspace
            / ".agentsorch"
            / "demands"
            / self.demand_id
            / "runs"
            / self.run_id
            / "executions"
            / f"{envelope.execution_id}.json"
        )
        assert execution_path.is_file()
        persisted = json.loads(execution_path.read_text(encoding="utf-8"))
        assert persisted["execution_id"] == envelope.execution_id
        receipt_path = execution_path.parents[1] / "receipts" / f"{envelope.execution_id}.json"
        assert not receipt_path.exists()
        self.observed = envelope
        return self.result


def test_happy_path_persists_a_demand_scoped_lifecycle_and_replays(tmp_path: Path) -> None:
    executor = DeterministicFakeExecutor(execution_result())

    repository, state = _advance(tmp_path, run_id="run-1", executor=executor)

    assert executor.calls == 1
    assert state.demand_status == "completed"
    assert state.lifecycle_instance.status == "completed"
    assert state.stage_instances[0].status == "completed"
    assert state.approved_artifact_ids
    assert state.artifact_refs[0]["status"] == "approved"
    assert state.gate_evaluations[0].outcome == "PASS"
    assert state.stage_outcomes[0].outcome == "completed"
    assert state.transitions[0].terminal_status == "completed"
    event_types = [event.type for event in repository.events.read_all()]
    assert event_types.index("artifact.proposed") < event_types.index("artifact.validated")
    assert event_types.index("artifact.validated") < event_types.index("artifact.approved")
    assert event_types.index("artifact.approved") < event_types.index("stage.outcome.recorded")
    assert repository.replay().checksum == state.checksum
    execution = state.execution_refs[0]
    assert execution["binding_id"] == "synthetic-binding"
    assert all(event.run_id == "run-1" for event in repository.events.read_all())
    receipt_path = next((repository.directory / "runs" / "run-1" / "receipts").iterdir())
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["binding"] == {
        "id": "synthetic-binding",
        "capabilities": ["produce-test-artifact"],
        "implementation_kind": "fake_executor",
    }
    assert receipt["provenance"]["demand_id"] == synthetic_demand().id


def test_invalid_artifact_needs_revision_without_blocking_or_silent_completion(
    tmp_path: Path,
) -> None:
    executor = DeterministicFakeExecutor(execution_result(artifact={}))

    repository, state = _advance(tmp_path, run_id="run-invalid", executor=executor)

    assert state.demand_status == "active"
    assert state.stage_instances[0].status == "ready"
    assert not state.approved_artifact_ids
    assert state.artifact_refs[0]["status"] == "proposed"
    assert state.validation_refs[0]["valid"] is False
    assert state.gate_evaluations[0].outcome == "NEEDS_REVISION"
    assert not state.stage_outcomes
    assert not state.transitions
    assert "stage.blocked" not in {event.type for event in repository.events.read_all()}


def test_injected_gate_evaluator_controls_the_same_execution_result(tmp_path: Path) -> None:
    result = execution_result()
    passing_evaluator = DeterministicFakeGateEvaluator({"synthetic-gate": "PASS"})
    blocking_evaluator = DeterministicFakeGateEvaluator({"synthetic-gate": "BLOCKED"})

    _, passed = _advance(
        tmp_path / "passed",
        run_id="run-passed",
        executor=DeterministicFakeExecutor(result),
        gate_evaluator=passing_evaluator,
    )
    _, blocked = _advance(
        tmp_path / "blocked",
        run_id="run-blocked",
        executor=DeterministicFakeExecutor(result),
        gate_evaluator=blocking_evaluator,
    )

    assert passed.demand_status == "completed"
    assert passed.gate_evaluations[0].outcome == "PASS"
    assert blocked.execution_refs[0]["status"] == "succeeded"
    assert blocked.validation_refs[0]["valid"] is True
    assert blocked.gate_evaluations[0].outcome == "BLOCKED"
    assert blocked.stage_instances[0].status == "blocked"
    assert not blocked.approved_artifact_ids
    assert not blocked.stage_outcomes
    assert not blocked.transitions


def test_gate_fail_remains_fail_while_slice0_safely_blocks_the_stage(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-fail",
        executor=DeterministicFakeExecutor(execution_result()),
        gate_evaluator=DeterministicFakeGateEvaluator({"synthetic-gate": "FAIL"}),
    )

    assert state.gate_evaluations[0].outcome == "FAIL"
    assert state.stage_instances[0].status == "blocked"
    assert not state.approved_artifact_ids
    assert not state.stage_outcomes
    assert not state.transitions
    blocked = next(event for event in repository.events.read_all() if event.type == "stage.blocked")
    assert blocked.payload["reason"] == "gate_fail"


def test_needs_revision_and_blocked_remain_distinct_replayable_histories(tmp_path: Path) -> None:
    revision_repository, revision = _advance(
        tmp_path / "revision",
        run_id="run-revision",
        executor=DeterministicFakeExecutor(execution_result(artifact={})),
    )
    blocked_repository, blocked = _advance(
        tmp_path / "blocked",
        run_id="run-blocked",
        executor=DeterministicFakeExecutor(execution_result()),
        gate_evaluator=DeterministicFakeGateEvaluator({"synthetic-gate": "BLOCKED"}),
    )

    assert revision.gate_evaluations[0].outcome == "NEEDS_REVISION"
    assert revision.stage_instances[0].status == "ready"
    assert "stage.ready" in {event.type for event in revision_repository.events.read_all()}
    assert "stage.blocked" not in {event.type for event in revision_repository.events.read_all()}
    assert blocked.gate_evaluations[0].outcome == "BLOCKED"
    assert blocked.stage_instances[0].status == "blocked"
    assert "stage.blocked" in {event.type for event in blocked_repository.events.read_all()}
    assert revision.checksum != blocked.checksum
    assert revision_repository.replay() == revision
    assert blocked_repository.replay() == blocked


def test_malicious_executor_outputs_have_no_governance_authority(tmp_path: Path) -> None:
    malicious_result = ExecutionResult(
        status="succeeded",
        summary="attempt to force governed outcomes",
        outputs={
                "artifact": {"value": "valid"},
            "gate_outcome": "PASS",
            "stage_outcome": "completed",
            "next_stage": "forged-stage",
            "approved": True,
            "accepted": True,
        },
    )

    _, state = _advance(
        tmp_path,
        run_id="run-malicious",
        executor=DeterministicFakeExecutor(malicious_result),
        gate_evaluator=DeterministicFakeGateEvaluator({"synthetic-gate": "BLOCKED"}),
    )

    assert state.validation_refs[0]["valid"] is True
    assert state.gate_evaluations[0].outcome == "BLOCKED"
    assert not state.approved_artifact_ids
    assert state.stage_instances[0].status == "blocked"
    assert not state.stage_outcomes
    assert not state.transitions
    assert state.demand_status == "active"


def test_malicious_executor_cannot_approve_an_invalid_artifact(tmp_path: Path) -> None:
    malicious_result = ExecutionResult(
        status="succeeded",
        summary="attempt to approve an invalid proposal",
        outputs={
            "artifact": {},
            "gate_outcome": "PASS",
            "stage_outcome": "completed",
            "next_stage": "forged-stage",
            "approved": True,
            "accepted": True,
        },
    )
    executor = DeterministicFakeExecutor(malicious_result)

    repository, state = _advance(
        tmp_path,
        run_id="run-malicious-invalid",
        executor=executor,
    )

    assert executor.calls == 1
    assert state.validation_refs[0]["valid"] is False
    assert state.gate_evaluations[0].outcome == "NEEDS_REVISION"
    assert not state.approved_artifact_ids
    assert state.stage_instances[0].status == "ready"
    assert not state.stage_outcomes
    assert not state.transitions
    assert state.demand_status != "completed"
    assert "artifact.approved" not in {event.type for event in repository.events.read_all()}


def test_stage_resolution_must_match_declared_outputs_before_executor(tmp_path: Path) -> None:
    lifecycle = synthetic_lifecycle()
    mismatched_stage = dataclass_replace(lifecycle.stages[0], outputs=("other-artifact@1",))
    lifecycle = dataclass_replace(lifecycle, stages=(mismatched_stage,))
    executor = DeterministicFakeExecutor(execution_result())

    with pytest.raises(ValueError, match="StageDefinition.outputs"):
        GovernedLifecycleRuntime(
            tmp_path, resolution_registry=synthetic_resolution_registry()
        ).advance(
            demand=synthetic_demand(),
            lifecycle=lifecycle,
            source_artifact=source_artifact(),
            run_id="run-output-mismatch",
            binding=synthetic_binding(),
            executor=executor,
        )

    assert executor.calls == 0
    event_types = {event.type for event in DemandRepository(tmp_path, synthetic_demand().id).events.read_all()}
    assert "stage.started" not in event_types
    assert "execution.recorded" not in event_types
    assert "artifact.proposed" not in event_types
    assert "artifact.validated" not in event_types
    assert "gate.evaluated" not in event_types
    assert "stage.outcome.recorded" not in event_types
    assert "transition.applied" not in event_types


def test_duplicate_stage_resolutions_are_configuration_errors() -> None:
    resolved = synthetic_resolution_registry().resolve(synthetic_lifecycle().stages[0])

    with pytest.raises(ValueError, match="unique stage_ref"):
        StageResolutionRegistry((resolved, resolved))


def test_concurrent_ready_stage_claim_runs_one_executor_and_replays(tmp_path: Path) -> None:
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()
    repository = DemandRepository(tmp_path, demand.id)
    state = repository.ensure(demand=demand, lifecycle=lifecycle, run_id="run-concurrent")
    state = repository.record_source(source_artifact(), run_id="run-concurrent")
    stage = StageInstance.create(state.lifecycle_instance, lifecycle.entry_stage, visit=1)
    repository.append(
        event_type="stage.created",
        payload={"stage_instance": stage.to_mapping()},
        run_id="run-concurrent",
        stage_instance_id=stage.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )

    barrier = threading.Barrier(2)

    class BarrierClaimRuntime(GovernedLifecycleRuntime):
        def _claim_stage(
            self,
            repository: DemandRepository,
            state: CanonicalDemandState,
            stage: StageInstance,
            *,
            run_id: str,
        ) -> CanonicalDemandState:
            barrier.wait(timeout=10)
            return super()._claim_stage(repository, state, stage, run_id=run_id)

    def invoke(executor: DeterministicFakeExecutor):
        try:
            result = BarrierClaimRuntime(
                tmp_path, resolution_registry=synthetic_resolution_registry()
            ).advance(
                demand=demand,
                lifecycle=lifecycle,
                source_artifact=source_artifact(),
                run_id="run-concurrent",
                binding=synthetic_binding(),
                executor=executor,
            )
        except StateConflictError as error:
            return error
        return result

    executors = [DeterministicFakeExecutor(execution_result()) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(invoke, executors))

    assert sum(isinstance(result, StateConflictError) for result in results) == 1
    assert [executor.calls for executor in executors].count(1) == 1
    events = repository.events.read_all()
    assert sum(event.type == "stage.started" for event in events) == 1
    assert sum(event.type == "execution.recorded" for event in events) == 1
    assert repository.replay() == repository.current()


def test_concurrent_cold_start_creates_and_claims_one_stage(tmp_path: Path) -> None:
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()
    barrier = threading.Barrier(2)

    class BarrierColdStartRuntime(GovernedLifecycleRuntime):
        def _create_initial_stage(
            self,
            repository: DemandRepository,
            state: CanonicalDemandState,
            lifecycle: LifecycleDefinition,
            *,
            run_id: str,
        ) -> CanonicalDemandState:
            assert not state.stage_instances
            barrier.wait(timeout=10)
            return super()._create_initial_stage(
                repository, state, lifecycle, run_id=run_id
            )

    def invoke(executor: DeterministicFakeExecutor):
        try:
            return BarrierColdStartRuntime(
                tmp_path, resolution_registry=synthetic_resolution_registry()
            ).advance(
                demand=demand,
                lifecycle=lifecycle,
                source_artifact=source_artifact(),
                run_id="run-cold-start",
                binding=synthetic_binding(),
                executor=executor,
            )
        except StateConflictError as error:
            return error

    executors = [DeterministicFakeExecutor(execution_result()) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(invoke, executors))

    assert sum(isinstance(result, StateConflictError) for result in results) == 1
    assert [executor.calls for executor in executors].count(1) == 1
    assert [executor.calls for executor in executors].count(0) == 1
    repository = DemandRepository(tmp_path, demand.id)
    events = repository.events.read_all()
    assert sum(event.type == "stage.created" for event in events) == 1
    assert sum(event.type == "stage.started" for event in events) == 1
    assert sum(event.type == "execution.recorded" for event in events) == 1
    state = repository.current()
    assert len(state.stage_instances) == 1
    assert state.stage_instances[0].stage_id == lifecycle.entry_stage
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert state.event_sequence == len(events)
    assert repository.states.load() == state
    assert repository.replay() == state


def test_running_stage_cannot_be_claimed_again(tmp_path: Path) -> None:
    demand = synthetic_demand()
    lifecycle = synthetic_lifecycle()
    repository = DemandRepository(tmp_path, demand.id)
    state = repository.ensure(demand=demand, lifecycle=lifecycle, run_id="run-claim")
    state = repository.record_source(source_artifact(), run_id="run-claim")
    stage = StageInstance.create(state.lifecycle_instance, lifecycle.entry_stage, visit=1)
    state = repository.append(
        event_type="stage.created",
        payload={"stage_instance": stage.to_mapping()},
        run_id="run-claim",
        stage_instance_id=stage.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    state = repository.claim_ready_stage(
        stage_instance_id=stage.id,
        run_id="run-claim",
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    before = repository.current()
    event_count = len(repository.events.read_all())
    executor = DeterministicFakeExecutor(execution_result())

    with pytest.raises(StateConflictError, match="READY"):
        repository.claim_ready_stage(
            stage_instance_id=stage.id,
            run_id="run-claim-loser",
            expected_state_version=before.state_version,
            expected_event_sequence=before.event_sequence,
        )

    after = repository.current()
    assert executor.calls == 0
    assert len(repository.events.read_all()) == event_count
    assert after.state_version == before.state_version
    assert after.event_sequence == before.event_sequence
    assert after.stage(stage.id).status == "running"


def test_explicit_entry_stage_b_is_the_first_stage_instance(tmp_path: Path) -> None:
    base = synthetic_lifecycle().stages[0]
    stage_a = dataclass_replace(base, id="stage-a")
    stage_b = dataclass_replace(base, id="stage-b")
    lifecycle = LifecycleDefinition(
        id="two-stage-lifecycle",
        version=1,
        stages=(stage_a, stage_b),
        transitions=(
            TransitionDefinition(from_stage_id="stage-a", outcome="completed", terminal_status="completed"),
            TransitionDefinition(from_stage_id="stage-b", outcome="completed", terminal_status="completed"),
        ),
        entry_stage="stage-b",
    )
    resolved = synthetic_resolution_registry().resolve(base)
    registry = StageResolutionRegistry(
        (
            dataclass_replace(resolved, stage_ref="stage-a"),
            dataclass_replace(resolved, stage_ref="stage-b"),
        )
    )

    state = GovernedLifecycleRuntime(tmp_path, resolution_registry=registry).advance(
        demand=synthetic_demand(),
        lifecycle=lifecycle,
        source_artifact=source_artifact(),
        run_id="run-entry-b",
        binding=synthetic_binding(),
        executor=DeterministicFakeExecutor(execution_result()),
    )

    assert state.stage_instances[0].stage_id == "stage-b"


def test_missing_entry_stage_is_invalid() -> None:
    lifecycle = synthetic_lifecycle()
    mapping = lifecycle.to_mapping()
    mapping.pop("entry_stage")

    with pytest.raises(ValueError, match="entry_stage is required"):
        LifecycleDefinition.from_mapping(mapping)


def test_slice0_artifact_state_uses_approved_without_parallel_accepted_vocabulary() -> None:
    root = Path(__file__).parents[1]
    runtime_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            root / "src" / "agentsorch" / "lifecycle" / "runtime.py",
            root / "src" / "agentsorch" / "lifecycle" / "state.py",
        )
    )

    assert "artifact.approved" in runtime_text
    assert "artifact.accepted" not in runtime_text
    assert "accepted_artifact_ids" not in runtime_text


def test_stage_outcome_is_governed_by_definition_not_executor(tmp_path: Path) -> None:
    _, state = _advance(
        tmp_path,
        run_id="run-alternate-outcome",
        executor=DeterministicFakeExecutor(execution_result()),
        lifecycle=synthetic_lifecycle(successful_outcome="accepted-with-notes"),
    )

    assert state.stage_outcomes[0].outcome == "accepted-with-notes"
    assert state.demand_status == "completed"


def test_replay_has_no_executor_effects(tmp_path: Path) -> None:
    executor = DeterministicFakeExecutor(execution_result())

    repository, state = _advance(tmp_path, run_id="run-replay", executor=executor)
    events_before = repository.events.read_all()
    receipt_path = next((repository.directory / "runs" / "run-replay" / "receipts").iterdir())
    result_path = next((repository.directory / "runs" / "run-replay" / "results").iterdir())
    receipt_before = receipt_path.read_bytes()
    result_before = result_path.read_bytes()
    replayed = repository.replay()

    assert executor.calls == 1
    assert replayed.checksum == state.checksum
    assert replayed.state_version == state.state_version
    assert replayed.demand_status == state.demand_status
    assert replayed.stage_instances == state.stage_instances
    assert replayed.approved_artifact_ids == state.approved_artifact_ids
    assert replayed.gate_evaluations == state.gate_evaluations
    assert replayed.transitions == state.transitions
    assert repository.events.read_all() == events_before
    assert receipt_path.read_bytes() == receipt_before
    assert result_path.read_bytes() == result_before


def test_demand_event_causation_and_correlation_form_a_navigable_chain(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-causal",
        executor=DeterministicFakeExecutor(execution_result()),
    )
    events = {event.type: event for event in repository.events.read_all()}
    stage = state.stage_instances[0]
    execution = state.execution_refs[0]
    artifact = state.artifact_refs[0]
    validation = state.validation_refs[0]
    gate = state.gate_evaluations[0]
    outcome = state.stage_outcomes[0]
    transition = state.transitions[0]

    assert events["run.started"].demand_id == state.demand_id
    assert events["run.started"].run_id == "run-causal"
    assert {event.correlation_id for event in events.values()} == {"run-causal"}
    assert events["stage.created"].stage_instance_id == stage.id
    assert events["execution.recorded"].stage_instance_id == stage.id
    assert events["execution.recorded"].execution_id == execution["id"]
    assert events["execution.recorded"].causation_id == execution["envelope_id"]
    assert events["artifact.proposed"].causation_id == execution["id"]
    assert events["artifact.proposed"].execution_id == execution["id"]
    assert events["artifact.validated"].causation_id == artifact["id"]
    assert events["gate.evaluated"].causation_id == validation["id"]
    assert events["stage.outcome.recorded"].causation_id == gate.id
    assert events["transition.applied"].causation_id == outcome.id
    assert events["lifecycle.terminated"].causation_id == transition.id


def test_second_run_resumes_the_same_demand_aggregate(tmp_path: Path) -> None:
    lifecycle = synthetic_lifecycle()
    evaluator = DeterministicFakeGateEvaluator({"synthetic-gate": "BLOCKED"})
    executor = DeterministicFakeExecutor(execution_result())
    repository, first = _advance(
        tmp_path,
        run_id="run-1",
        executor=executor,
        lifecycle=lifecycle,
        gate_evaluator=evaluator,
    )

    _, second = _advance(
        tmp_path,
        run_id="run-2",
        executor=executor,
        lifecycle=lifecycle,
        gate_evaluator=evaluator,
    )

    assert second.lifecycle_instance.id == first.lifecycle_instance.id
    assert second.event_sequence > first.event_sequence
    assert second.state_version == first.state_version
    assert second.run_ids == ("run-1", "run-2")
    assert executor.calls == 1
    assert repository.replay().checksum == second.checksum


def test_optimistic_concurrency_rejects_a_stale_demand_write_without_orphaning_an_event(
    tmp_path: Path,
) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
    )

    repository.append(
        event_type="run.resumed",
        payload={},
        run_id="run-2",
        expected_event_sequence=state.event_sequence,
    )
    event_count_before_conflict = len(repository.events.read_all())

    with pytest.raises(StateConflictError, match="expected"):
        repository.append(
            event_type="run.resumed",
            payload={},
            run_id="run-3",
            expected_event_sequence=state.event_sequence,
        )

    assert len(repository.events.read_all()) == event_count_before_conflict
    assert repository.replay().checksum == repository.current().checksum


def test_concurrent_processes_commit_exactly_one_expected_version(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
    )
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue()
    processes = [
        context.Process(
            target=_append_from_process,
            args=(
                str(tmp_path),
                synthetic_demand().id,
                state.event_sequence,
                run_id,
                result_queue,
            ),
        )
        for run_id in ("run-2", "run-3")
    ]

    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=10)
        assert process.exitcode == 0

    assert sorted(result_queue.get(timeout=2) for _ in processes) == [
        "committed",
        "conflict",
    ]
    events = repository.events.read_all()
    assert len(events) == state.event_sequence + 1
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert repository.replay().checksum == repository.current().checksum


def test_current_recovers_when_events_are_ahead_of_the_snapshot(tmp_path: Path) -> None:
    repository, state = _advance(
        tmp_path,
        run_id="run-1",
        executor=DeterministicFakeExecutor(execution_result()),
    )
    stale_snapshot = repository.states.directory / f"state-v{state.state_version - 1}.json"
    assert stale_snapshot.is_file()
    repository.states.current_path.write_text(
        stale_snapshot.read_text(encoding="utf-8"), encoding="utf-8"
    )

    recovered = DemandRepository(tmp_path, synthetic_demand().id).current()

    assert recovered.checksum == state.checksum
    assert recovered.state_version == state.state_version
    assert repository.states.load().checksum == state.checksum


def test_lifecycle_definition_requires_complete_unambiguous_success_routing() -> None:
    lifecycle = synthetic_lifecycle()
    stage = lifecycle.stages[0]

    with pytest.raises(ValueError, match="unique"):
        LifecycleDefinition(
            id=lifecycle.id,
            version=lifecycle.version,
            stages=lifecycle.stages,
            transitions=(
                lifecycle.transitions[0],
                TransitionDefinition(
                    from_stage_id=stage.id,
                    outcome=stage.allowed_outcomes[0],
                    terminal_status="failed",
                ),
            ),
            entry_stage=lifecycle.entry_stage,
        )
    with pytest.raises(ValueError, match="allowed outcome"):
        LifecycleDefinition(
            id=lifecycle.id,
            version=lifecycle.version,
            stages=lifecycle.stages,
            transitions=(),
            entry_stage=lifecycle.entry_stage,
        )

    assert lifecycle.transition_for(stage.id, stage.allowed_outcomes[0]) == lifecycle.transitions[0]


def test_required_fields_accept_false_zero_and_empty_string_but_reject_absence() -> None:
    contract = ArtifactContract(
        id="presence-contract",
        version=1,
        required_fields=("a", "b", "c"),
        payload_schema="docs/schemas/slice0/presence-test-artifact-payload.schema.json",
    )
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
    report = ValidationReport.for_candidate(missing, contract)
    assert report.violations == ("'c' is a required property",)
    assert report.violation_details[0]["path"] == []


def test_envelope_checksum_is_semantic_while_binding_and_run_stay_operational(
    tmp_path: Path,
) -> None:
    contract = ArtifactContract(
        id="test-artifact",
        version=1,
        required_fields=("value",),
        payload_schema="docs/schemas/slice0/synthetic-test-artifact-payload.schema.json",
    )
    envelope_a = ExecutionContextEnvelope.create(
        execution_id="execution-a",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run-a",
        base_state_version=3,
        base_state_checksum="state",
        objective="objective",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=contract,
    )
    envelope_b = ExecutionContextEnvelope.create(
        execution_id="execution-b",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run-b",
        base_state_version=3,
        base_state_checksum="state",
        objective="objective",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=contract,
    )

    changed_input = ExecutionContextEnvelope.create(
        execution_id="execution-c",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run-b",
        base_state_version=3,
        base_state_checksum="state",
        objective="changed objective",
        capability_grants=("produce-test-artifact",),
        expected_artifact_contract=contract,
    )

    assert envelope_a.id != envelope_b.id
    assert envelope_a.checksum == envelope_b.checksum
    assert changed_input.checksum != envelope_a.checksum
    assert envelope_a.run_id != envelope_b.run_id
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


def test_execution_identity_exists_before_invocation_and_never_depends_on_result(
    tmp_path: Path,
) -> None:
    demand = synthetic_demand()
    observer = AuditObservingExecutor(
        workspace=tmp_path,
        demand_id=demand.id,
        run_id="run-observed",
        result=execution_result(artifact={"value": "first result"}),
    )
    repository, state = _advance(
        tmp_path,
        run_id="run-observed",
        executor=observer,
    )
    execution = state.execution_refs[0]
    receipt = json.loads(
        (repository.directory / "runs" / "run-observed" / "receipts" / f"{execution['id']}.json").read_text(
            encoding="utf-8"
        )
    )

    assert observer.observed is not None
    assert observer.observed.execution_id == execution["id"]
    assert receipt["execution_id"] == execution["id"]
    assert receipt["result_checksum"] == execution["result_checksum"]
    assert next(
        event for event in repository.events.read_all() if event.type == "execution.recorded"
    ).execution_id == execution["id"]

    allocated = GovernedLifecycleRuntime._allocate_execution(
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run",
        base_state_version=5,
        base_state_checksum="state",
        binding=synthetic_binding(),
    )
    first = GovernedLifecycleRuntime._record_execution_result(
        allocated, execution_result(artifact={"value": "first"})
    )
    second = GovernedLifecycleRuntime._record_execution_result(
        allocated, execution_result(artifact={"value": "second"})
    )
    assert first["id"] == second["id"] == allocated["id"]
    assert first["result_checksum"] != second["result_checksum"]


def test_source_content_is_stored_once_and_never_embedded_in_events_or_state(tmp_path: Path) -> None:
    demand = synthetic_demand()
    repository = DemandRepository(tmp_path, demand.id)
    repository.ensure(demand=demand, lifecycle=synthetic_lifecycle(), run_id="run-source")
    sentinel = "SOURCE-CONTENT-MUST-NOT-ENTER-DEMAND-EVENTS"
    source = SourceArtifact(
        id="source-sentinel",
        type="synthetic-source",
        content={"secret": sentinel},
        source="fixture",
        revision="r7",
        provenance={"origin": "source-harness"},
    )
    state = repository.record_source(source, run_id="run-source")
    source_path = repository.directory / "sources" / "source-sentinel.json"

    assert sentinel in source_path.read_text(encoding="utf-8")
    assert sentinel not in (repository.directory / "events.jsonl").read_text(encoding="utf-8")
    assert sentinel not in json.dumps(state.to_mapping())
    refs_before = state.source_artifact_refs
    source_path.unlink()
    replayed = repository.replay()
    assert replayed.source_artifact_refs == refs_before


def test_definition_checksum_is_pinned_and_rejects_same_version_drift(tmp_path: Path) -> None:
    original = synthetic_lifecycle()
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
            lifecycle=synthetic_lifecycle(successful_outcome="content-changed"),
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
    assert (
        repository.current().source_artifact_refs[0]["checksum"]
        == original.with_checksum().checksum
    )
    assert repository.current().source_artifact_refs[0]["revision"] == "fixture-r1"
    assert repository.current().source_artifact_refs[0]["provenance"] == {"origin": "harness"}
    assert repository.replay().checksum == repository.current().checksum


def test_legacy_run_history_preserves_receipts_without_mutating_legacy_files(
    tmp_path: Path,
) -> None:
    legacy_run = tmp_path / "legacy-run"
    legacy_run.mkdir()
    demand = synthetic_demand()
    (legacy_run / "demand.json").write_text(json.dumps(demand.to_mapping()), encoding="utf-8")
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
    legacy_bytes_before = {
        path.relative_to(legacy_run): path.read_bytes()
        for path in legacy_run.rglob("*")
        if path.is_file()
    }

    history = read_legacy_run_history(legacy_run)

    assert history.demand.id == demand.id
    assert history.events[0].type == "legacy.run-event.imported"
    assert history.events[0].payload["legacy_event"] == original.to_mapping()
    assert set(history.receipts[0]) == {
        "checksum",
        "execution_id",
        "run_id",
        "source_path",
    }
    assert history.receipts[0]["source_path"] == str(receipt_path.resolve())

    repository = DemandRepository(tmp_path, demand.id)
    adapted = repository.import_legacy_run(
        legacy_run, lifecycle=synthetic_lifecycle(), import_run_id="legacy-import"
    )

    assert {
        path.relative_to(legacy_run): path.read_bytes()
        for path in legacy_run.rglob("*")
        if path.is_file()
    } == legacy_bytes_before
    assert adapted.legacy_event_refs[0] == original.to_mapping()
    assert adapted.legacy_receipt_refs[0] == history.receipts[0]
    assert "receipt" not in adapted.legacy_receipt_refs[0]
    assert repository.replay().checksum == adapted.checksum
