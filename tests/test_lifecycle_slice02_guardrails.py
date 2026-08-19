"""Additional negative/compatibility guardrails for Issue #41 acceptance evidence."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.contracts import ExecutionResult
from agentsorch.lifecycle_state import DemandRepository
from test_lifecycle_slice02 import (
    AVAILABILITY,
    ROOT,
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _demand,
    _functional_result,
    _gap_result,
    _runtime,
    _solution_result,
)


class ArchitectureOnlyProvider:
    adapter_id = "slice02-architecture-only-fixture"

    def __init__(self) -> None:
        self.calls = 0

    def resolve(
        self, definition: ContextProviderDefinition, request: ContextResolutionRequest
    ) -> ContextProviderResult:
        del request
        self.calls += 1
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="evidence-architecture-only",
                    provider=definition.id,
                    source="fixture://architecture-only",
                    source_ref="fixture://architecture-only",
                    knowledge_type="architecture",
                    content="governed architecture evidence only",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                ),
            ),
        )


def _architecture_only_resolver(
    tmp_path: Path,
) -> tuple[ContextResolver, ArchitectureOnlyProvider]:
    provider = ArchitectureOnlyProvider()
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    resolver = ContextResolver(
        providers={
            "architecture-only": ContextProviderDefinition(
                id="architecture-only",
                adapter=provider.adapter_id,
                capabilities=("discovery",),
            )
        },
        policy=replace(
            config.context_resolution,
            providers=("architecture-only",),
            max_evidence=8,
        ),
    )
    return resolver, provider


def _invalid_fs_result() -> ExecutionResult:
    valid = _functional_result()
    artifacts = [dict(item) for item in valid.outputs["artifacts"]]
    fs = artifacts[0]
    fs["payload"] = {
        "rules": [
            {
                "id": "rule-1",
                "description": "missing required acceptance criteria",
                "requirement_refs": ["item-1"],
            }
        ]
    }
    return ExecutionResult(
        status="succeeded",
        summary="structurally invalid functional specification",
        outputs={"artifacts": artifacts},
    )


def test_functional_context_need_blocks_before_second_execution_when_domain_rules_missing(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    resolver, provider = _architecture_only_resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result()])

    solution = _advance(runtime, resolver, executor, run_id="run-context-solution")
    assert solution.state is not None
    assert executor.calls == 1
    assert solution.state.current_applicable_stage_instance("functional-design", "").status == "ready"

    blocked = _advance(runtime, resolver, executor, run_id="run-context-functional")
    assert blocked.state is not None
    functional = blocked.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "blocked"
    assert executor.calls == 1
    assert provider.calls == 2
    needs = [
        item
        for item in blocked.state.context_need_refs
        if item.get("stage_instance_id") == functional.id
    ]
    assert len(needs) == 1
    assert needs[0]["kind"] == "domain-rules"
    assert needs[0]["status"] == "unresolved"
    pending = [
        item
        for item in blocked.state.pending_actions
        if item.get("stage_instance_id") == functional.id and item.get("status") == "open"
    ]
    assert len(pending) == 1
    assert pending[0]["type"] == "human_input"


def test_structurally_invalid_functional_specification_needs_revision_and_cannot_complete(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _invalid_fs_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)

    result = _advance(runtime, resolver, executor, run_id="run-invalid-fs")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "ready"
    fs = result.state.current_applicable_artifact_refs(functional.id, "functional-specification@1")
    assert len(fs) == 1
    validation = next(
        item for item in result.state.validation_refs if item.get("artifact_id") == fs[0]["id"]
    )
    assert validation["valid"] is False
    assert any(
        gate.stage_instance_id == functional.id
        and gate.outcome == "NEEDS_REVISION"
        and any("artifact_invalid:" in reason for reason in gate.reasons)
        for gate in result.state.gate_evaluations
    )
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)


def test_revisited_functional_design_consumes_only_current_approved_upstream_revisions(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor(
        [
            _solution_result(label="v1"),
            _gap_result(),
            _solution_result(label="v2"),
            _functional_result(),
        ]
    )
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)

    gap_state = _advance(runtime, resolver, executor, run_id="run-input-loop-gap")
    assert gap_state.state is not None
    old_solution = next(
        item
        for item in gap_state.state.stage_instances
        if item.stage_id == "solution-definition" and item.visit == 1
    )
    old_upstream_ids = {
        str(item["id"])
        for item in gap_state.state.artifact_refs
        if item.get("stage_instance_id") == old_solution.id
        and item.get("contract_id") in {"product-breakdown", "high-level-solution"}
    }
    assert len(old_upstream_ids) == 2

    revised_solution = _advance(
        runtime, resolver, executor, run_id="run-input-loop-solution-v2"
    )
    assert revised_solution.state is not None
    solution_v2 = revised_solution.state.current_applicable_stage_instance(
        "solution-definition", ""
    )
    new_upstream = [
        item
        for item in revised_solution.state.artifact_refs
        if item.get("stage_instance_id") == solution_v2.id
        and item.get("contract_id") in {"product-breakdown", "high-level-solution"}
        and item.get("status") == "approved"
    ]
    new_upstream_ids = {str(item["id"]) for item in new_upstream}
    assert len(new_upstream_ids) == 2
    assert new_upstream_ids.isdisjoint(old_upstream_ids)

    completed = _advance(runtime, resolver, executor, run_id="run-input-loop-functional-v2")
    assert completed.state is not None
    functional_envelope = executor.envelopes[-1]
    assert set(functional_envelope.input_artifact_refs) == new_upstream_ids
    assert set(functional_envelope.input_artifact_refs).isdisjoint(old_upstream_ids)
    assert completed.state.current_applicable_stage_instance(
        "technical-discovery", ""
    ).status == "ready"


def test_core_has_no_slice02_reference_pack_routing_vocabulary() -> None:
    forbidden = {
        "functional-design",
        "functional-specification",
        "bdd-specification",
        "architecture_gap",
        "new-project-v1",
    }
    occurrences: list[str] = []
    for path in sorted((ROOT / "src" / "agentsorch").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for term in forbidden:
            if term in text:
                occurrences.append(f"{path.relative_to(ROOT)}:{term}")
    assert occurrences == []


def test_malformed_gap_candidate_is_rejected_without_gap_or_stage_outcome(
    tmp_path: Path,
) -> None:
    malformed = ExecutionResult(
        status="succeeded",
        summary="malformed gap",
        outputs={
            "gap_candidates": [
                {
                    "type": "architecture_gap",
                    "affected_scope_refs": [],
                    "evidence_refs": [],
                    "provenance": {"producer": "slice02-guardrail"},
                }
            ]
        },
    )
    executor = SequenceExecutor([_solution_result(), malformed])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-malformed-gap")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert result.state.gap_refs == ()
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)
    rejected = [
        event
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
        if event.type == "execution.output.rejected" and event.stage_instance_id == functional.id
    ]
    assert any(
        str(event.payload.get("diagnostic", "")).startswith("gap_candidate_invalid:")
        for event in rejected
    )
