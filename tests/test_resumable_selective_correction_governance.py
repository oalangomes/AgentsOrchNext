"""Regression for exact contract selection during recovered corrections."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from agentsorch.lifecycle.state import DemandRepository


_HARNESS_NAME = "_agentsorch_functional_design_recovery_harness"
_HARNESS_PATH = Path(__file__).with_name("test_lifecycle_slice02.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)


def test_recovered_selective_correction_preserves_and_approves_current_artifact_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executor = _HARNESS.SequenceExecutor(
        [
            _HARNESS._solution_result(),
            _HARNESS._functional_result(valid_bdd_shape=False),
            _HARNESS._bdd_only_result(),
        ]
    )
    runtime, resolver, _, executor = _HARNESS._advance_happy_solution(
        tmp_path, executor=executor
    )
    invalid = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        run_id="run-selective-invalid",
    )
    assert invalid.state is not None
    functional = invalid.state.current_applicable_stage_instance(
        "functional-design", ""
    )
    first_fs = invalid.state.current_applicable_artifact_refs(
        functional.id, "functional-specification@1"
    )[0]
    first_bdd = invalid.state.current_applicable_artifact_refs(
        functional.id, "bdd-specification@1"
    )[0]

    original_append = DemandRepository.append
    crashed = False

    def crash_before_corrected_artifact(
        self: DemandRepository, **kwargs: object
    ):
        nonlocal crashed
        if (
            not crashed
            and kwargs.get("event_type") == "artifact.proposed"
            and kwargs.get("stage_instance_id") == functional.id
        ):
            crashed = True
            raise RuntimeError("simulated selective correction governance crash")
        return original_append(self, **kwargs)

    monkeypatch.setattr(
        DemandRepository, "append", crash_before_corrected_artifact
    )
    with pytest.raises(RuntimeError, match="selective correction governance crash"):
        _HARNESS._advance(
            runtime,
            resolver,
            executor,
            run_id="run-selective-correction-crash",
        )
    monkeypatch.setattr(DemandRepository, "append", original_append)

    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    interrupted = repository.current()
    assert interrupted.stage(functional.id).status == "running"
    assert executor.calls == 3
    correction_envelope = executor.envelopes[-1]
    assert [
        f"{item.id}@{item.version}"
        for item in correction_envelope.expected_artifact_contracts
    ] == ["bdd-specification@1"]

    resumed = _HARNESS._advance(
        runtime,
        resolver,
        executor,
        run_id="run-selective-correction-resume",
    )
    assert resumed.state is not None
    assert executor.calls == 3
    assert resumed.state.stage(functional.id).status == "completed"

    current_fs = resumed.state.current_applicable_artifact_refs(
        functional.id, "functional-specification@1"
    )
    current_bdd = resumed.state.current_applicable_artifact_refs(
        functional.id, "bdd-specification@1"
    )
    assert len(current_fs) == len(current_bdd) == 1
    assert current_fs[0]["id"] == first_fs["id"]
    assert current_fs[0]["artifact_revision"] == 1
    assert current_fs[0]["status"] == "approved"
    assert current_bdd[0]["artifact_revision"] == 2
    assert current_bdd[0]["supersedes_artifact_ref"] == first_bdd["id"]
    assert current_bdd[0]["status"] == "approved"

    reasons = {
        reason
        for gate in resumed.state.gate_evaluations
        if gate.stage_instance_id == functional.id
        for reason in gate.reasons
    }
    assert "required_output_missing:functional-specification@1" not in reasons
