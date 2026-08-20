"""Replay and contract-evolution proofs for Slice 02."""

from __future__ import annotations

from pathlib import Path

from agentsorch.lifecycle import Gap
from agentsorch.lifecycle.canonical import (
    from_canonical_stage_definition,
    to_canonical_stage_definition,
    validate_canonical_contract,
)
from agentsorch.lifecycle.state import DemandRepository
from tests.test_lifecycle_slice02 import (
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _catalog,
    _decision_result,
    _demand,
    _gap_result,
    _solution_result,
)


def test_resolved_gap_remains_auditable_and_replays_without_external_effects(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _gap_result()])
    runtime, resolver, provider, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    gap_state = _advance(runtime, resolver, executor, run_id="run-gap-resolution")
    assert gap_state.state is not None
    gap_id = str(gap_state.state.gap_refs[0]["id"])
    open_checksum = str(gap_state.state.gap_refs[0]["checksum"])
    assert Gap.from_mapping(gap_state.state.gap_refs[0]).checksum_is_valid()
    calls = (executor.calls, provider.calls)

    resolved = runtime.resolve_gap(
        demand_id=_demand().id,
        run_id="run-gap-resolved-human",
        gap_id=gap_id,
        resolved_by_ref=str(gap_state.state.gap_refs[0]["evidence_refs"][0]),
    )
    assert len(resolved.gap_refs) == 1
    assert resolved.gap_refs[0]["id"] == gap_id
    assert resolved.gap_refs[0]["status"] == "resolved"
    assert resolved.gap_refs[0]["checksum"] != open_checksum
    assert Gap.from_mapping(resolved.gap_refs[0]).checksum_is_valid()
    assert (executor.calls, provider.calls) == calls

    replayed = DemandRepository(tmp_path, _demand().id).replay()
    assert replayed.gap_refs == resolved.gap_refs
    assert replayed.gap_refs[0]["status"] == "resolved"
    assert Gap.from_mapping(replayed.gap_refs[0]).checksum_is_valid()
    assert replayed.semantic_checksum == resolved.semantic_checksum
    assert (executor.calls, provider.calls) == calls


def test_governed_decision_and_resolved_pending_action_replay_losslessly(
    tmp_path: Path,
) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, provider, executor = _advance_happy_solution(
        tmp_path, executor=executor
    )
    blocked = _advance(runtime, resolver, executor, run_id="run-decision-replay-candidate")
    assert blocked.state is not None
    action = next(
        item
        for item in blocked.state.pending_actions
        if item.get("type") == "human_decision" and item.get("status") == "open"
    )
    calls = (executor.calls, provider.calls)

    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-decision-replay-human",
        pending_action_id=str(action["id"]),
        statement="Use the replayable governed decision",
        made_by="product-owner",
    )
    assert len(decided.decision_refs) == 1
    assert (executor.calls, provider.calls) == calls

    replayed = DemandRepository(tmp_path, _demand().id).replay()
    assert replayed.decision_refs == decided.decision_refs
    assert replayed.pending_actions == decided.pending_actions
    replayed_action = next(item for item in replayed.pending_actions if item["id"] == action["id"])
    assert replayed_action["status"] == "resolved"
    assert replayed.semantic_checksum == decided.semantic_checksum
    assert (executor.calls, provider.calls) == calls


def test_stage_definition_v4_canonical_roundtrip_preserves_outcome_gate_semantics() -> None:
    functional = _catalog().lifecycle.stage("functional-design")
    mapping = to_canonical_stage_definition(functional)
    validate_canonical_contract("stage-definition.schema.json", mapping, version=4)

    restored = from_canonical_stage_definition(mapping)
    assert restored.to_mapping() == functional.to_mapping()
    assert restored.outcome_gate_refs == {
        "architecture_gap": ("architecture-gap-valid",)
    }
