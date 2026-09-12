"""Golden Harness for governed QA assessment, scope routing and rejoin."""

from dataclasses import dataclass, field, replace
import shutil

import pytest

from agentsorch.contracts import ExecutionResult
from agentsorch.lifecycle import StageInstance
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    LifecycleConfigurationCatalog,
)
from agentsorch.lifecycle.state import DemandRepository
from tests.test_implementation_validation_acceptance import (
    _Runner,
    _ready_with_implementation_units,
    _validate,
)
from tests.test_scoped_mutable_execution import _demand, _fake, _run, _source
from tests.test_technical_discovery_scoped_design import EXECUTABLE, PACK


@dataclass
class AssessmentExecutor:
    gap_type: str = ""
    scopes: tuple[str, ...] = ()
    broken: bool = False
    fake_gap: bool = False
    calls: list = field(default_factory=list)

    def execute(self, envelope):
        self.calls.append(envelope)
        evidence = list(envelope.input_artifact_refs)
        outputs = {
            "artifacts": [
                {
                    "contract_id": "qa-assessment",
                    "contract_version": 1,
                    "payload": {
                        "recommendation": "pass",
                        "evidence_refs": evidence,
                        "known_limitations": [],
                    },
                    "provenance": {"producer": "assessment-harness"},
                }
            ],
            "recommendation": "pass",
            "approved": True,
            "stage_outcome": "completed",
            "delivery_ready": True,
        }
        if self.broken:
            outputs["artifacts"][0]["payload"].pop("known_limitations")
        if self.gap_type:
            if self.fake_gap:
                outputs["implementation_gap"] = True
                outputs["stage_outcome"] = self.gap_type
                outputs["artifacts"] = []
            else:
                outputs["gap_candidates"] = [
                    {
                        "type": self.gap_type,
                        "affected_scope_refs": list(self.scopes),
                        "evidence_refs": evidence[:1],
                        "provenance": {"producer": "harness"},
                    }
                ]
        return ExecutionResult(status="succeeded", summary="assessment", outputs=outputs)


_ASSESSMENT_BASE = None


@pytest.fixture(scope="module", autouse=True)
def governed_implementation_baseline(tmp_path_factory):
    """Build the real governed prefix once; every scenario owns a private copy."""
    global _ASSESSMENT_BASE
    baseline = tmp_path_factory.mktemp("assessment-prefix")
    ready_for_assessment(baseline)
    _ASSESSMENT_BASE = baseline
    yield
    _ASSESSMENT_BASE = None


def ready_for_assessment(tmp_path, units=("A", "B", "C"), *, complete=True):
    if _ASSESSMENT_BASE is not None and complete and units == ("A", "B", "C"):
        from agentsorch.execution.mutable import LocalMutableSource
        from tests.test_technical_discovery_scoped_design import _resolver

        shutil.copytree(_ASSESSMENT_BASE, tmp_path, dirs_exist_ok=True)
        catalog = LifecycleConfigurationCatalog.from_reference_pack(
            PACK,
            executable_stage_refs=(*EXECUTABLE, "implementation", "quality-assurance"),
        )
        resolver, provider = _resolver(tmp_path)
        return (
            ConfiguredLifecycleRuntime(tmp_path, catalog),
            resolver,
            provider,
            LocalMutableSource(tmp_path / "source"),
        )
    runtime, resolver, provider, adapter = _ready_with_implementation_units(tmp_path, units)
    if complete:
        for unit in units:
            _run(runtime, resolver, adapter, _fake(unit), unit=unit, run=f"implement-{unit}")
            _validate(
                runtime,
                resolver,
                adapter,
                _Runner({"unit-tests": "PASS"}),
                unit=unit,
                run=f"validate-{unit}",
                bindings={"fake-implementation": True},
            )
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        PACK,
        executable_stage_refs=(*EXECUTABLE, "implementation", "quality-assurance"),
    )
    return ConfiguredLifecycleRuntime(tmp_path, catalog), resolver, provider, adapter


def assess(
    runtime, resolver, executor, *, run="qa", stage_id=None, runner=None, applicability=None
):
    repository = DemandRepository(runtime.workspace, _demand().id)
    if stage_id is None:
        stage_id = (
            repository.current().current_applicable_stage_instance("quality-assurance", "").id
        )
    return runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id=run,
        executor=executor,
        binding_availability={"fake-qa": True},
        context_resolver=resolver,
        stage_instance_id=stage_id,
        validation_runners={"fake-qa": runner} if runner else {},
        validation_applicability=applicability,
    ).state


def test_assessment_approval_requires_composite_and_releases_only_delivery(tmp_path):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor()
    state = assess(runtime, resolver, executor)
    assert state.current_applicable_stage_instance("quality-assurance", "").status == "completed"
    assert state.current_applicable_stage_instance("delivery-readiness", "").status == "ready"
    assessment = next(
        item for item in state.artifact_refs if item["contract_id"] == "qa-assessment"
    )
    assert assessment["status"] == "approved"
    qa = executor.calls[0].stage_instance_id
    gates = [item for item in state.gate_evaluations if item.stage_instance_id == qa]
    parent = next(item for item in gates if item.gate_id == "qa-ready")
    assert parent.outcome == "PASS" and len(parent.child_evaluation_ids) == 4
    assert all(any(child.id == ref for child in gates) for ref in parent.child_evaluation_ids)
    assert not any(
        item.stage_instance_id
        == state.current_applicable_stage_instance("delivery-readiness", "").id
        for item in state.stage_outcomes
    )
    assert len(executor.calls[0].input_artifact_refs) == 12
    view = next(item for item in state.context_view_refs if item.get("stage_instance_ref") == qa)
    assert view["id"] == executor.calls[0].context_view_ref
    assert set(executor.calls[0].input_artifact_refs).issubset(view["evidence_refs"])
    inherited_limitations = [
        item
        for item in state.configured_validation_refs
        if item["stage_instance_id"] != qa and item["outcome"] == "UNAVAILABLE"
    ]
    assert len(inherited_limitations) == 3
    assert all(
        item["id"] in view["evidence_refs"] and item["limitation"] for item in inherited_limitations
    )
    assert not view["coverage_lost"]
    needs = [item for item in state.context_need_refs if item.get("stage_instance_id") == qa]
    assert needs and all(item["status"] == "satisfied" for item in needs)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    gate_sequence = next(
        item.sequence for item in events
        if item.type == "gate.evaluated"
        and item.payload["gate_evaluation"]["id"] == parent.id
    )
    approval_sequence = next(
        item.sequence for item in events
        if item.type == "artifact.approved" and item.payload["artifact_id"] == assessment["id"]
    )
    outcome_sequence = next(
        item.sequence for item in events
        if item.type == "stage.outcome.recorded" and item.stage_instance_id == qa
    )
    transition_sequence = next(
        item.sequence for item in events
        if item.type == "transition.applied" and item.stage_instance_id == qa
    )
    delivery_sequence = next(
        item.sequence for item in events
        if item.type == "stage.created"
        and item.payload["stage_instance"]["stage_id"] == "delivery-readiness"
    )
    assert gate_sequence < approval_sequence < outcome_sequence < transition_sequence < delivery_sequence
    assert not any(
        item["stage_instance_id"] == state.current_applicable_stage_instance("delivery-readiness", "").id
        for item in state.execution_refs
    )



def assert_no_delivery(state, qa):
    assert not any(item.stage_instance_id == qa for item in state.stage_outcomes)
    assert not any(item.stage_instance_id == qa for item in state.transitions)
    assert not any(
        item.get("status") == "approved" and item.get("stage_instance_id") == qa
        for item in state.artifact_refs
    )
    assert not any(item.stage_id == "delivery-readiness" for item in state.stage_instances)


def test_current_join_and_historical_qa_admission_have_zero_executor_calls(tmp_path):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path, complete=False)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    assert not runtime._current_join_satisfied(
        repository, replace(state, implementation_units=(), implementation_unit_set_ref=""),
        runtime.catalog.lifecycle.stage("implementation"),
    )
    qa = StageInstance.create(
        state.lifecycle_instance, "quality-assurance", visit=1, schema_version=2
    )
    state = repository.append(
        event_type="stage.created",
        payload={"stage_instance": qa.to_mapping()},
        run_id="early",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=qa.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    executor = AssessmentExecutor()
    state = assess(runtime, resolver, executor, stage_id=qa.id)
    assert not executor.calls
    assert_no_delivery(state, qa.id)
    current = StageInstance.create(
        state.lifecycle_instance,
        "quality-assurance",
        visit=2,
        schema_version=2,
        supersedes_stage_instance_ref=qa.id,
    )
    repository.append(
        event_type="stage.created",
        payload={"stage_instance": current.to_mapping()},
        run_id="new",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=current.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    state = assess(runtime, resolver, executor, run="historical", stage_id=qa.id)
    assert not executor.calls
    assert_no_delivery(state, qa.id)


@pytest.mark.parametrize(
    "requirement,applicable,available,outcome,expected",
    [
        ("required_when_available", True, False, "UNAVAILABLE", "completed"),
        ("required", True, False, "UNAVAILABLE", "blocked"),
        ("required", False, True, "NOT_APPLICABLE", "completed"),
        ("required", True, True, "PASS", "completed"),
        ("required", True, True, "FAIL", "ready"),
    ],
)
def test_assessment_validations_preserve_states_limitations_and_same_stage_executions(
    tmp_path,
    requirement,
    applicable,
    available,
    outcome,
    expected,
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    policy = runtime.catalog.policy("qa-default")
    catalog = replace(
        runtime.catalog,
        policies=tuple(
            replace(
                item, validations=({"capability": "integration-tests", "requirement": requirement},)
            )
            if item.id == policy.id
            else item
            for item in runtime.catalog.policies
        ),
        bindings=tuple(
            replace(item, capabilities=(*item.capabilities, "integration-tests"))
            if item.id == "fake-qa"
            else item
            for item in runtime.catalog.bindings
        ),
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, catalog)
    executor = AssessmentExecutor()
    runner = _Runner({"integration-tests": outcome if outcome in {"PASS", "FAIL"} else "PASS"})
    state = assess(
        runtime,
        resolver,
        executor,
        runner=runner if available else None,
        applicability={"integration-tests": applicable},
    )
    qa = executor.calls[0].stage_instance_id
    assert state.stage(qa).status == expected
    validations = [
        item for item in state.configured_validation_refs if item["stage_instance_id"] == qa
    ]
    assert len(validations) == 1 and validations[0]["outcome"] == outcome
    assert len(runner.calls) == int(available and applicable)
    executions = [item for item in state.execution_refs if item["stage_instance_id"] == qa]
    assert len(executions) == 1 + int(available and applicable)
    if outcome == "UNAVAILABLE":
        assert validations[0]["limitation"]
    if expected != "completed":
        assert_no_delivery(state, qa)
    assert DemandRepository(tmp_path, _demand().id).replay().checksum == state.checksum


def test_schema_correction_stays_in_same_qa_and_third_correction_never_executes(tmp_path):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor(broken=True)
    stages = []
    for index in range(4):
        state = assess(runtime, resolver, executor, run=f"correction-{index}")
        stages.append(state.current_applicable_stage_instance("quality-assurance", "").id)
        assert_no_delivery(state, stages[-1])
        if index == 2:
            assert state.stage(stages[-1]).status == "blocked"
    assert len(set(stages)) == 1
    assert len(executor.calls) == 3
    assert runtime._correction_count(state, stages[0]) == 2
    assert state.stage(stages[0]).status == "blocked"
    blocks = [
        event
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
        if event.type == "stage.blocked"
    ]
    assert blocks[-1].payload["reason"] == "correction_limit_exceeded"


@pytest.mark.parametrize(
    "scopes,expected", [(("A",), ("A",)), (("A", "B"), ("A", "B")), (("B", "A", "B"), ("A", "B"))]
)
def test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort(
    tmp_path, scopes, expected
):
    runtime, resolver, _provider, adapter = ready_for_assessment(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    old = {
        unit: before.current_applicable_stage_instance("implementation", unit)
        for unit in ("A", "B", "C")
    }
    executor = AssessmentExecutor(gap_type="implementation_gap", scopes=scopes)
    state = assess(runtime, resolver, executor)
    qa = executor.calls[0].stage_instance_id
    gap = next(item for item in state.gap_refs if item["origin_stage_instance_ref"] == qa)
    assert tuple(gap["affected_scope_refs"]) == expected
    assert gap["evidence_refs"] and gap["causation_ref"] and gap["provenance"]
    assert state.stage(qa).status == "completed"
    assert not any(
        item.get("stage_instance_id") == qa and item.get("status") == "approved"
        for item in state.artifact_refs
    )
    assert (
        next(item for item in state.stage_outcomes if item.stage_instance_id == qa).outcome
        == "implementation_gap"
    )
    for unit in ("A", "B", "C"):
        current = state.current_applicable_stage_instance("implementation", unit)
        assert (current.id != old[unit].id) == (unit in expected)
        if unit in expected:
            assert (
                current.supersedes_stage_instance_ref == old[unit].id and current.status == "ready"
            )
        assert state.stage(old[unit].id).status == "completed"
    assert not runtime._current_join_satisfied(
        repository, state, runtime.catalog.lifecycle.stage("implementation")
    )
    calls = len(executor.calls)
    state = assess(runtime, resolver, executor, run="old-qa", stage_id=qa)
    assert len(executor.calls) == calls
    for unit in expected:
        _run(
            runtime,
            resolver,
            adapter,
            _fake(unit, path=f"component/{unit.lower()}/correction.py"),
            unit=unit,
            run=f"reimplement-{unit}",
        )
        state = _validate(
            runtime,
            resolver,
            adapter,
            _Runner({"unit-tests": "PASS"}),
            unit=unit,
            run=f"revalidate-{unit}",
            bindings={"fake-implementation": True},
        ).state
    current_qa = state.current_applicable_stage_instance("quality-assurance", "")
    assert current_qa.id != qa and current_qa.supersedes_stage_instance_ref == qa
    assert current_qa.status == "ready"
    assert state.current_applicable_stage_instance("implementation", "C").id == old["C"].id
    corrected_stage = state.current_applicable_stage_instance("implementation", "A")
    corrected_artifact = next(
        item
        for item in state.artifact_refs
        if item.get("stage_instance_id") == corrected_stage.id and item.get("status") == "approved"
    )
    runtime.resolve_gap(
        demand_id=_demand().id,
        run_id="resolve-corrected-gap",
        gap_id=str(gap["id"]),
        resolved_by_ref=str(corrected_artifact["id"]),
    )
    final_executor = AssessmentExecutor()
    state = assess(runtime, resolver, final_executor, run="reassess")
    assert state.current_applicable_stage_instance("delivery-readiness", "").status == "ready"
    assessment = next(
        item for item in state.artifact_refs if item.get("stage_instance_id") == current_qa.id
    )
    assert assessment["status"] == "approved" and assessment["artifact_revision"] == 2
    assert repository.replay().checksum == state.checksum


@pytest.mark.parametrize("scopes", [(), ("invented",)])
def test_invalid_affected_scopes_never_route_or_approve(tmp_path, scopes):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor(gap_type="implementation_gap", scopes=scopes)
    state = assess(runtime, resolver, executor)
    assert_no_delivery(state, executor.calls[0].stage_instance_id)
    assert not state.gap_refs
    assert len([item for item in state.stage_instances if item.stage_id == "implementation"]) == 3


def test_free_text_gap_cannot_create_governed_routing(tmp_path):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor(gap_type="implementation_gap", fake_gap=True)
    state = assess(runtime, resolver, executor)
    assert_no_delivery(state, executor.calls[0].stage_instance_id)
    assert not state.gap_refs


@pytest.mark.parametrize(
    "gap_type,target",
    [("functional_gap", "functional-design"), ("architecture_gap", "solution-definition")],
)
def test_upstream_gap_uses_outcome_gate_and_unscoped_stage_preserving_units(
    tmp_path, gap_type, target
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    c = before.current_applicable_stage_instance("implementation", "C")
    executor = AssessmentExecutor(gap_type=gap_type, scopes=("A", "B"))
    state = assess(runtime, resolver, executor)
    qa = executor.calls[0].stage_instance_id
    outcome = next(item for item in state.stage_outcomes if item.stage_instance_id == qa)
    assert outcome.outcome == gap_type
    assert any(
        item.gate_id == gap_type.replace("_", "-") + "-valid"
        and item.outcome == "PASS"
        and item.stage_instance_id == qa
        for item in state.gate_evaluations
    )
    upstream = state.current_applicable_stage_instance(target, "")
    assert upstream.status == "ready" and upstream.visit == 2 and not upstream.scope_ref
    assert state.current_applicable_stage_instance("implementation", "C").id == c.id
    assert not any(item.stage_id == target and item.scope_ref for item in state.stage_instances)
    assert repository.replay().checksum == state.checksum


@pytest.mark.parametrize("broken", ["assessment-evidence", "assessment-coverage", "requirements"])
def test_broken_required_traceability_prevents_qa_ready_even_with_pass_recommendation(
    tmp_path, broken
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor()
    if broken != "requirements":
        original = executor.execute

        def invalid(envelope):
            result = original(envelope)
            result.outputs["artifacts"][0]["payload"]["evidence_refs"] = (
                ["invented-evidence"]
                if broken == "assessment-evidence"
                else list(envelope.source_artifact_refs)
            )
            return result

        executor.execute = invalid
        state = assess(runtime, resolver, executor)
    else:
        source = _source()
        source = replace(
            source,
            id="source-revised",
            content_ref="source-store://revised-r2",
            content={
                **source.content,
                "requirements": [{"id": "different-requirement", "statement": "changed"}],
            },
            revision="r2",
            checksum="",
        ).with_checksum()
        repository = DemandRepository(tmp_path, _demand().id)
        qa = repository.current().current_applicable_stage_instance("quality-assurance", "")
        state = runtime.advance(
            demand=_demand(),
            sources=(source,),
            run_id="broken-source",
            executor=executor,
            binding_availability={"fake-qa": True},
            context_resolver=resolver,
            stage_instance_id=qa.id,
        ).state
    qa_id = executor.calls[0].stage_instance_id
    assert_no_delivery(state, qa_id)
    assert any(
        item.gate_id == "qa-traceability-valid" and item.outcome != "PASS"
        for item in state.gate_evaluations
        if item.stage_instance_id == qa_id
    )


def complete_upstream_revision(
    runtime, resolver, adapter, gap_type, *, revision, changed_behavior=False, changed_unit=True
):
    from tests.test_technical_discovery_scoped_design import (
        SequenceExecutor,
        _advance,
        _solution_result,
        _functional_result,
        _technical_result,
        _iuc_result,
    )

    if gap_type == "architecture_gap":
        _advance(runtime, resolver, SequenceExecutor([_solution_result()]), f"solution-{revision}")
    functional = _functional_result()
    if changed_behavior:
        functional.outputs["artifacts"][0]["payload"]["rules"][0]["description"] = (
            f"changed behavior {revision}"
        )
    _advance(runtime, resolver, SequenceExecutor([functional]), f"functional-{revision}")
    units = [
        {
            "id": unit,
            "scope": f"implementation scope {unit}"
            + (f" revision {revision}" if unit == "A" and changed_unit else ""),
            "depends_on": [],
        }
        for unit in ("A", "B", "C")
    ]
    _advance(
        runtime,
        resolver,
        SequenceExecutor([_technical_result(units=units)]),
        f"technical-{revision}",
    )
    repository = DemandRepository(runtime.workspace, _demand().id)
    for unit in ("A", "B", "C"):
        stage = repository.current().current_applicable_stage_instance(
            "implementation-design", unit
        )
        if stage.status == "ready":
            _advance(
                runtime,
                resolver,
                SequenceExecutor([_iuc_result(unit)]),
                f"design-{unit}-{revision}",
            )
    for unit in ("A", "B", "C"):
        stage = repository.current().current_applicable_stage_instance("implementation", unit)
        if stage.status == "ready":
            _run(
                runtime,
                resolver,
                adapter,
                _fake(unit, path=f"component/{unit.lower()}/revision-{revision}.py"),
                unit=unit,
                run=f"implement-{unit}-{revision}",
            )
            _validate(
                runtime,
                resolver,
                adapter,
                _Runner({"unit-tests": "PASS"}),
                unit=unit,
                run=f"validate-{unit}-{revision}",
                bindings={"fake-implementation": True},
            )
    return repository.current()


@pytest.mark.parametrize("changed_unit", [True, False])
@pytest.mark.parametrize("gap_type", ["functional_gap", "architecture_gap"])
def test_upstream_revision_preserves_equivalent_unit_and_replaces_changed_unit(
    tmp_path, gap_type, changed_unit
):
    runtime, resolver, _provider, adapter = ready_for_assessment(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    old = {
        unit: before.current_applicable_stage_instance("implementation", unit)
        for unit in ("A", "B", "C")
    }
    state = assess(runtime, resolver, AssessmentExecutor(gap_type=gap_type, scopes=("A",)))
    prior_qa = state.current_applicable_stage_instance("quality-assurance", "")
    state = complete_upstream_revision(
        runtime, resolver, adapter, gap_type, revision=1, changed_unit=changed_unit
    )
    assert state.current_applicable_stage_instance("implementation", "A").id != old["A"].id
    assert state.current_applicable_stage_instance("implementation", "C").id == old["C"].id
    assert runtime.is_stage_instance_applicable(repository, state, old["C"])
    assert (
        state.current_applicable_stage_instance(
            "quality-assurance", ""
        ).supersedes_stage_instance_ref
        == prior_qa.id
    )
    assert repository.replay().checksum == state.checksum


def test_upstream_changed_behavior_invalidates_units_that_consumed_it(tmp_path):
    runtime, resolver, _provider, adapter = ready_for_assessment(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    old_c = repository.current().current_applicable_stage_instance("implementation", "C")
    assess(runtime, resolver, AssessmentExecutor(gap_type="functional_gap", scopes=("A",)))
    state = complete_upstream_revision(
        runtime, resolver, adapter, "functional_gap", revision=1, changed_behavior=True
    )
    assert state.current_applicable_stage_instance("implementation", "C").id != old_c.id
    assert not runtime.is_stage_instance_applicable(repository, state, old_c)
    assert repository.replay().checksum == state.checksum


@pytest.mark.parametrize("gap_type", ["implementation_gap", "functional_gap", "architecture_gap"])
def test_each_backward_transition_counts_two_uses_across_runs_and_blocks_third(tmp_path, gap_type):
    runtime, resolver, _provider, adapter = ready_for_assessment(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    rule = runtime.catalog.lifecycle.transition_for("quality-assurance", gap_type)
    assert rule.max_uses == 2
    for attempt in (1, 2, 3):
        executor = AssessmentExecutor(gap_type=gap_type, scopes=("A",))
        state = assess(runtime, resolver, executor, run=f"gap-run-{attempt}")
        qa = executor.calls[0].stage_instance_id
        assert runtime._transition_use_count(state, rule.identity) == min(attempt, 2)
        if attempt == 3:
            assert state.stage(qa).status == "blocked"
            assert_no_delivery(state, qa)
            assert (
                repository.events.read_all()[-1].payload["reason"]
                == "lifecycle_loop_limit_exceeded"
            )
            break
        if gap_type == "implementation_gap":
            _run(
                runtime,
                resolver,
                adapter,
                _fake("A", path=f"component/a/correction-{attempt}.py"),
                unit="A",
                run=f"correct-{attempt}",
            )
            state = _validate(
                runtime,
                resolver,
                adapter,
                _Runner({"unit-tests": "PASS"}),
                unit="A",
                run=f"correct-validation-{attempt}",
                bindings={"fake-implementation": True},
            ).state
        else:
            state = complete_upstream_revision(
                runtime, resolver, adapter, gap_type, revision=attempt
            )
        assert state.current_applicable_stage_instance("quality-assurance", "").status == "ready"
    assert repository.replay().checksum == state.checksum


def test_replay_reconstructs_assessment_and_history_with_zero_effects(tmp_path, monkeypatch):
    runtime, resolver, provider, adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor()
    state = assess(runtime, resolver, executor)
    repository = DemandRepository(tmp_path, _demand().id)
    before_files = {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    def forbidden(*args, **kwargs):
        raise AssertionError("replay attempted an effect")

    monkeypatch.setattr(executor, "execute", forbidden)
    monkeypatch.setattr(provider, "resolve", forbidden, raising=False)
    monkeypatch.setattr(runtime.execution_runtime, "execute_lifecycle", forbidden)
    monkeypatch.setattr(_Runner, "execute", forbidden)
    replayed = repository.replay()
    assert replayed.to_mapping() == state.to_mapping()
    assert {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    } == before_files
    assert adapter.revision


def test_affected_scope_contract_is_generic_lossless_and_previous_versions_stay_readable():
    from agentsorch.lifecycle import Gap, TransitionDefinition, TransitionResolver
    from agentsorch.lifecycle.canonical import (
        to_canonical_lifecycle_definition,
        validate_canonical_contract,
    )

    catalog = LifecycleConfigurationCatalog.from_reference_pack(PACK)
    qa = catalog.lifecycle.stage("quality-assurance")
    assert set(qa.allowed_outcomes) == {
        "completed", "implementation_gap", "functional_gap", "architecture_gap"
    }
    assert qa.completion_gate_refs == ("qa-ready",)
    assert dict(qa.outcome_gate_refs) == {
        "implementation_gap": ("implementation-gap-valid",),
        "functional_gap": ("functional-gap-valid",),
        "architecture_gap": ("architecture-gap-valid",),
    }
    original = catalog.lifecycle.transition_for("quality-assurance", "implementation_gap")
    rule = replace(original, from_stage_id="review", target_stage_id="work")
    assert TransitionDefinition.from_mapping(rule.to_mapping()) == rule
    validate_canonical_contract("transition-definition.schema.json", rule.to_mapping(), version=4)
    validate_canonical_contract(
        "lifecycle-definition.schema.json",
        to_canonical_lifecycle_definition(catalog.lifecycle),
        version=5,
    )
    for version, strategy in [(1, ""), (2, "unscoped"), (3, "preserve_origin")]:
        legacy = TransitionDefinition(
            "review",
            "completed",
            target_stage_id="work",
            schema_version=version,
            scope_strategy=strategy,
        )
        assert (
            TransitionDefinition.from_mapping(legacy.to_mapping()).to_mapping()
            == legacy.to_mapping()
        )
    stage = StageInstance(
        id="review-current", lifecycle_instance_id="lifecycle", stage_id="review", visit=1
    )
    gap = Gap.create(
        type="defect",
        origin_stage_instance_ref=stage.id,
        affected_scope_refs=("B", "A"),
        evidence_refs=("proof",),
        provenance={"source": "governed"},
        causation_ref="execution",
    )
    assert TransitionResolver().resolve_scopes(
        definition=rule, origin=stage, gaps=(gap,), canonical_scopes=("A", "B", "C")
    ) == ("A", "B")
    assert Gap.from_mapping(gap.to_mapping()).to_mapping() == gap.to_mapping()
    for scopes in [(), ("unknown",)]:
        invalid = Gap.create(
            type="defect",
            origin_stage_instance_ref=stage.id,
            affected_scope_refs=scopes,
            evidence_refs=("proof",),
            provenance={"source": "governed"},
            causation_ref="execution",
        )
        with pytest.raises(ValueError, match="invalid_affected_scopes"):
            TransitionResolver().resolve_scopes(
                definition=rule, origin=stage, gaps=(invalid,), canonical_scopes=("A", "B", "C")
            )


@pytest.mark.parametrize(
    "boundary",
    [
        "execution.recorded",
        "configured-validation.recorded",
        "gate.evaluated",
        "artifact.approved",
        "stage.outcome.recorded",
        "transition.applied",
    ],
)
def test_assessment_recovery_finishes_governance_without_repeating_execution(
    tmp_path, monkeypatch, boundary
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor()
    original = DemandRepository.append
    failed = False

    def interrupted(self, **kwargs):
        nonlocal failed
        result = original(self, **kwargs)
        if kwargs.get("event_type") == boundary and not failed:
            failed = True
            raise RuntimeError("simulated crash")
        return result

    # execution.recorded uses append_if_semantic_checksum, not public append.
    original_record = DemandRepository.append_if_semantic_checksum

    def interrupted_record(self, **kwargs):
        nonlocal failed
        result = original_record(self, **kwargs)
        if boundary == "execution.recorded" and not failed:
            failed = True
            raise RuntimeError("simulated crash")
        return result

    monkeypatch.setattr(DemandRepository, "append", interrupted)
    monkeypatch.setattr(DemandRepository, "append_if_semantic_checksum", interrupted_record)
    with pytest.raises(RuntimeError, match="simulated crash"):
        assess(runtime, resolver, executor)
    monkeypatch.setattr(DemandRepository, "append", original)
    monkeypatch.setattr(DemandRepository, "append_if_semantic_checksum", original_record)
    state = assess(runtime, resolver, executor, run="recover")
    assert len(executor.calls) == 1
    assert state.current_applicable_stage_instance("delivery-readiness", "").status == "ready"
    qa = executor.calls[0].stage_instance_id
    assert len([item for item in state.stage_outcomes if item.stage_instance_id == qa]) == 1
    assert len([item for item in state.transitions if item.stage_instance_id == qa]) == 1
    assert DemandRepository(tmp_path, _demand().id).replay().checksum == state.checksum


def test_partial_multi_unit_release_recovers_missing_scope_without_duplicates(
    tmp_path, monkeypatch
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    executor = AssessmentExecutor(gap_type="implementation_gap", scopes=("A", "B"))
    original = DemandRepository.append
    failed = False

    def interrupted(self, **kwargs):
        nonlocal failed
        result = original(self, **kwargs)
        if kwargs.get("event_type") == "stage.created" and not failed:
            failed = True
            raise RuntimeError("partial multi-unit release")
        return result

    monkeypatch.setattr(DemandRepository, "append", interrupted)
    with pytest.raises(RuntimeError, match="partial multi-unit release"):
        assess(runtime, resolver, executor)
    monkeypatch.setattr(DemandRepository, "append", original)
    repository = DemandRepository(tmp_path, _demand().id)
    partial = repository.current()
    a = partial.current_applicable_stage_instance("implementation", "A")
    c = partial.current_applicable_stage_instance("implementation", "C")
    state = assess(runtime, resolver, executor, run="recover")
    assert len(executor.calls) == 1
    assert state.current_applicable_stage_instance("implementation", "A").id == a.id
    assert state.current_applicable_stage_instance("implementation", "B").visit == 2
    assert state.current_applicable_stage_instance("implementation", "C").id == c.id
    assert len([item for item in state.stage_instances if item.stage_id == "implementation"]) == 5
    assert repository.replay().checksum == state.checksum


def test_recovery_uses_accepted_validation_evidence_when_runner_is_now_unavailable(
    tmp_path, monkeypatch
):
    runtime, resolver, _provider, _adapter = ready_for_assessment(tmp_path)
    catalog = replace(
        runtime.catalog,
        bindings=tuple(
            replace(item, capabilities=(*item.capabilities, "integration-tests"))
            if item.id == "fake-qa"
            else item
            for item in runtime.catalog.bindings
        ),
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, catalog)
    executor = AssessmentExecutor()
    runner = _Runner({"integration-tests": "PASS"})
    original = DemandRepository.append

    def interrupted(self, **kwargs):
        if kwargs.get("event_type") == "configured-validation.recorded":
            raise RuntimeError("validation executed before result fact")
        return original(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", interrupted)
    with pytest.raises(RuntimeError, match="validation executed"):
        assess(runtime, resolver, executor, runner=runner)
    monkeypatch.setattr(DemandRepository, "append", original)
    state = assess(runtime, resolver, executor, run="recover", runner=None)
    qa = executor.calls[0].stage_instance_id
    assert len(executor.calls) == len(runner.calls) == 1
    assert state.current_applicable_stage_instance("delivery-readiness", "").status == "ready"
    results = [item for item in state.configured_validation_refs if item["stage_instance_id"] == qa]
    assert len(results) == 1 and results[0]["outcome"] == "PASS"
    assert results[0]["evidence_refs"] and results[0]["execution_result_checksum"]
    assert DemandRepository(tmp_path, _demand().id).replay().checksum == state.checksum
