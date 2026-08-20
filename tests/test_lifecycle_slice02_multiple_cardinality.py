"""Regression proof that singleton lineage hardening preserves multiple outputs."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from agentsorch.contracts import ExecutionResult
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
from tests.test_lifecycle_slice02 import (
    AVAILABILITY,
    SequenceExecutor,
    _catalog,
    _demand,
    _functional_result,
    _resolver,
    _solution_result,
    _source,
)


def _duplicate_functional_specifications() -> ExecutionResult:
    base = _functional_result()
    artifacts = deepcopy(base.outputs["artifacts"])
    assert isinstance(artifacts, list)
    duplicate = deepcopy(artifacts[0])
    assert isinstance(duplicate, dict)
    duplicate["provenance"] = {"producer": "multiple-cardinality-regression"}
    payload = duplicate["payload"]
    assert isinstance(payload, dict)
    rules = payload["rules"]
    assert isinstance(rules, list) and isinstance(rules[0], dict)
    rules[0]["description"] = "second legitimate multiple artifact"
    artifacts.insert(1, duplicate)
    return ExecutionResult(
        status="succeeded",
        summary="two independent multiple outputs",
        outputs={"artifacts": artifacts},
    )


def test_multiple_cardinality_preserves_independent_artifact_roots(tmp_path: Path) -> None:
    catalog = _catalog()
    functional = catalog.lifecycle.stage("functional-design")
    multiple_outputs = tuple(
        replace(item, cardinality="multiple")
        if item.contract_ref == "functional-specification@1"
        else item
        for item in functional.output_contracts
    )
    functional_multiple = replace(functional, output_contracts=multiple_outputs)
    lifecycle = replace(
        catalog.lifecycle,
        stages=tuple(
            functional_multiple if stage.id == functional.id else stage
            for stage in catalog.lifecycle.stages
        ),
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, replace(catalog, lifecycle=lifecycle))
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _duplicate_functional_specifications()])

    first = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-multiple-solution",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None

    second = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-multiple-functional",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert second.state is not None
    functional_state = second.state.current_applicable_stage_instance("functional-design", "")
    artifacts = second.state.current_applicable_artifact_refs(
        functional_state.id, "functional-specification@1"
    )

    assert len(artifacts) == 2
    assert {int(str(item["artifact_revision"])) for item in artifacts} == {1}
    assert all(item.get("supersedes_artifact_ref") is None for item in artifacts)
