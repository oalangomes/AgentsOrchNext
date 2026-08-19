from __future__ import annotations

import json
from pathlib import Path


def replace_once(path: str, old: str, new: str) -> None:
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected one replacement, found {count}")
    target.write_text(text.replace(old, new), encoding="utf-8")


def patch_runtime() -> None:
    replace_once(
        "src/agentsorch/lifecycle_state.py",
        "from agentsorch.file_lock import ProcessFileLock\n\n\nDEMAND_EVENT_TYPES = frozenset(",
        "from agentsorch.file_lock import ProcessFileLock\n\n\n"
        "class CurrentApplicabilityConflictError(RuntimeError):\n"
        "    pass\n\n\n"
        "DEMAND_EVENT_TYPES = frozenset(",
    )
    replace_once(
        "src/agentsorch/lifecycle_state.py",
        '''    def current_applicable_stage_instance(self, stage_ref: str, scope_ref: str = "") -> StageInstance:\n        candidates = tuple(item for item in self.stage_instances if item.stage_id == stage_ref and item.scope_ref == scope_ref)\n        superseded = {item.supersedes_stage_instance_ref for item in candidates if item.supersedes_stage_instance_ref}\n        current = tuple(item for item in candidates if item.id not in superseded)\n        if len(current) != 1:\n            raise ValueError(f"current applicability is not unique for {stage_ref!r}/{scope_ref!r}")\n        return current[0]\n''',
        '''    def current_applicable_stage_instance(self, stage_ref: str, scope_ref: str = "") -> StageInstance:\n        candidates = tuple(\n            item\n            for item in self.stage_instances\n            if item.stage_id == stage_ref and item.scope_ref == scope_ref\n        )\n        superseded = {\n            item.supersedes_stage_instance_ref\n            for item in candidates\n            if item.supersedes_stage_instance_ref\n        }\n        current = tuple(item for item in candidates if item.id not in superseded)\n        if not current:\n            raise ValueError(f"no current applicable stage for {stage_ref!r}/{scope_ref!r}")\n        if len(current) > 1:\n            raise CurrentApplicabilityConflictError(\n                f"multiple current applicable stages for {stage_ref!r}/{scope_ref!r}"\n            )\n        return current[0]\n''',
    )

    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''        if action is None:\n            raise ValueError("unknown open human_decision PendingAction")\n        unknown = tuple(ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state))\n''',
        '''        if action is None:\n            raise ValueError("unknown open human_decision PendingAction")\n        statement = statement.strip()\n        made_by = made_by.strip()\n        if not statement or not made_by:\n            raise ValueError("Decision requires non-empty statement and made_by")\n        unknown = tuple(ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state))\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''        if gap is None:\n            raise ValueError("unknown open Gap")\n        return repository.append(\n''',
        '''        if gap is None:\n            raise ValueError("unknown open Gap")\n        resolved_by_ref = resolved_by_ref.strip()\n        if resolved_by_ref not in self._governed_evidence_refs(state):\n            raise ValueError("Gap resolution causation is not governed")\n        return repository.append(\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''        execution = self._allocate_execution(state=state, stage=stage, run_id=run_id, binding=selection.binding)\n        envelope = ExecutionContextEnvelope.create(\n''',
        '''        execution = self._allocate_execution(state=state, stage=stage, run_id=run_id, binding=selection.binding)\n        governed_decisions = self._governed_decisions_for_stage(state, stage.id)\n        decision_constraints = tuple(\n            f"governed-decision:{item['id']}:{str(item['statement']).strip()}"\n            for item in governed_decisions\n        )\n        envelope = ExecutionContextEnvelope.create(\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''            context_view_ref=context_view.id, context_view_checksum=context_view.checksum, effective_discovery=role.default_discovery,\n            expected_artifact_contracts=contracts, completion_criteria=("configured outputs proposed",), provenance={"role_profile_ref": role.ref, "policy_ref": policy.id, "decision_refs": [str(item.get("id")) for item in state.decision_refs]},\n''',
        '''            context_view_ref=context_view.id, context_view_checksum=context_view.checksum, effective_discovery=role.default_discovery,\n            effective_constraints=decision_constraints,\n            expected_artifact_contracts=contracts, completion_criteria=("configured outputs proposed",), provenance={"role_profile_ref": role.ref, "policy_ref": policy.id, "decision_refs": [str(item["id"]) for item in governed_decisions]},\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        "        state, gaps = self._record_gap_candidates(repository, state, stage, result, run_id)\n",
        "        state, gaps = self._record_gap_candidates(repository, state, stage, definition, result, run_id)\n",
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''    @staticmethod\n    def _governed_evidence_refs(state: CanonicalDemandState) -> frozenset[str]:\n        refs = {str(item["id"]) for item in state.source_artifact_refs if item.get("id")}\n        refs.update(state.approved_artifact_ids)\n        refs.update(str(item["id"]) for item in state.human_input_refs if item.get("id"))\n        refs.update(str(item["id"]) for item in state.decision_refs if item.get("id"))\n        for view in state.context_view_refs:\n            refs.update(_strings(view.get("evidence_refs", [])))\n        return frozenset(refs)\n\n    def _record_gap_candidates(\n''',
        '''    @staticmethod\n    def _governed_decisions_for_stage(\n        state: CanonicalDemandState, stage_id: str\n    ) -> tuple[dict[str, object], ...]:\n        decisions = {\n            str(item.get("id")): item\n            for item in state.decision_refs\n            if item.get("id")\n        }\n        selected: list[dict[str, object]] = []\n        for action in state.pending_actions:\n            if (\n                action.get("stage_instance_id") != stage_id\n                or action.get("type") != "human_decision"\n                or action.get("status") != "resolved"\n            ):\n                continue\n            decision_id = str(action.get("resolved_by", ""))\n            decision = decisions.get(decision_id)\n            if decision is None:\n                raise ValueError(\n                    "resolved human_decision PendingAction references unknown Decision"\n                )\n            if str(decision.get("status", "accepted")) != "accepted":\n                continue\n            if not str(decision.get("statement", "")).strip():\n                raise ValueError("governed Decision statement is empty")\n            selected.append(decision)\n        return tuple(sorted(selected, key=lambda item: str(item.get("id", ""))))\n\n    @staticmethod\n    def _governed_evidence_refs(state: CanonicalDemandState) -> frozenset[str]:\n        refs = {str(item["id"]) for item in state.source_artifact_refs if item.get("id")}\n        refs.update(state.approved_artifact_ids)\n        refs.update(str(item["id"]) for item in state.human_input_refs if item.get("id"))\n        refs.update(str(item["id"]) for item in state.decision_refs if item.get("id"))\n        for view in state.context_view_refs:\n            refs.update(_strings(view.get("evidence_refs", [])))\n        return frozenset(refs)\n\n    def _configured_gap_outcome_for_type(\n        self, definition: StageDefinition, gap_type: str\n    ) -> str | None:\n        matches = tuple(\n            outcome\n            for outcome, gate_refs in definition.outcome_gate_refs.items()\n            if any(\n                self.catalog.gate(ref).kind == "gap"\n                and self.catalog.gate(ref).gap_type == gap_type\n                for ref in gate_refs\n            )\n        )\n        if len(matches) > 1:\n            raise ValueError(f"Gap type maps to multiple outcomes: {gap_type!r}")\n        return matches[0] if matches else None\n\n    def _record_gap_candidates(\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''        state: CanonicalDemandState,\n        stage: StageInstance,\n        result: ExecutionResult,\n        run_id: str,\n''',
        '''        state: CanonicalDemandState,\n        stage: StageInstance,\n        definition: StageDefinition,\n        result: ExecutionResult,\n        run_id: str,\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''            evidence_refs = _strings(proposal.get("evidence_refs", []))\n            unknown_evidence = tuple(\n''',
        '''            evidence_refs = _strings(proposal.get("evidence_refs", []))\n            gap_type = str(proposal.get("type", "")).strip()\n            affected_scope_refs = _strings(proposal.get("affected_scope_refs", []))\n            configured_outcome = self._configured_gap_outcome_for_type(definition, gap_type)\n            if configured_outcome is None:\n                state = repository.append(\n                    event_type="execution.output.rejected",\n                    payload={\n                        "execution_id": execution_id,\n                        "diagnostic": f"gap_type_not_configured:{gap_type}",\n                        "output_checksum": content_checksum(proposal),\n                    },\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n                continue\n            transition_definition = self.catalog.lifecycle.transition_for(\n                stage.stage_id, configured_outcome\n            )\n            if transition_definition.scope_strategy == "unscoped" and affected_scope_refs:\n                state = repository.append(\n                    event_type="execution.output.rejected",\n                    payload={\n                        "execution_id": execution_id,\n                        "diagnostic": "gap_scope_not_allowed:unscoped",\n                        "output_checksum": content_checksum(proposal),\n                    },\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n                continue\n            unknown_evidence = tuple(\n''',
    )
    replace_once(
        "src/agentsorch/lifecycle_slice01.py",
        '''                    type=str(proposal.get("type", "")),\n                    origin_stage_instance_ref=stage.id,\n                    affected_scope_refs=_strings(proposal.get("affected_scope_refs", [])),\n''',
        '''                    type=gap_type,\n                    origin_stage_instance_ref=stage.id,\n                    affected_scope_refs=affected_scope_refs,\n''',
    )


def patch_schema() -> None:
    schema_path = Path("docs/schemas/v5/canonical-demand-state.schema.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    defs = schema["$defs"]

    artifact_required = defs["artifact_ref"]["required"]
    for field in ("stage_instance_id", "artifact_revision", "supersedes_artifact_ref"):
        if field not in artifact_required:
            artifact_required.append(field)

    defs["pending_action"] = {
        "oneOf": [
            {"$ref": "#/$defs/pending_action_human_input"},
            {"$ref": "#/$defs/pending_action_human_decision"},
        ]
    }
    defs["pending_action_human_input"] = {
        "type": "object",
        "required": ["id", "type", "status", "context_need_id", "stage_instance_id"],
        "properties": {
            "id": {"type": "string"},
            "type": {"const": "human_input"},
            "status": {"enum": ["open", "resolved"]},
            "context_need_id": {"type": "string"},
            "stage_instance_id": {"type": "string"},
            "resolved_by": {"type": "string"},
        },
        "additionalProperties": False,
    }
    defs["pending_action_human_decision"] = {
        "type": "object",
        "required": [
            "id",
            "type",
            "status",
            "stage_instance_id",
            "candidate_statement",
            "evidence_refs",
        ],
        "properties": {
            "id": {"type": "string"},
            "type": {"const": "human_decision"},
            "status": {"enum": ["open", "resolved"]},
            "stage_instance_id": {"type": "string"},
            "candidate_statement": {"type": "string", "minLength": 1},
            "evidence_refs": {
                "type": "array",
                "uniqueItems": True,
                "items": {"type": "string"},
            },
            "resolved_by": {"type": "string"},
        },
        "additionalProperties": False,
    }

    gap_ref = defs["gap_ref"]
    gap_ref["properties"]["schema_version"] = {"const": 1}
    if "schema_version" not in gap_ref["required"]:
        gap_ref["required"].insert(0, "schema_version")

    schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


def patch_tests() -> None:
    replace_once(
        "tests/test_lifecycle_slice02_replay_contracts.py",
        '        resolved_by_ref="governed-resolution-evidence",\n',
        '        resolved_by_ref=str(gap_state.state.gap_refs[0]["evidence_refs"][0]),\n',
    )

    Path("tests/test_lifecycle_slice02_review_regressions.py").write_text(
        '''"""Regression proofs for the final Slice 02 architecture review."""\n\nfrom __future__ import annotations\n\nfrom copy import deepcopy\nfrom dataclasses import replace\nfrom pathlib import Path\n\nimport pytest\nfrom jsonschema import ValidationError\n\nfrom agentsorch.contracts import ExecutionResult\nfrom agentsorch.lifecycle import StageInstance\nfrom agentsorch.lifecycle_canonical import (\n    to_canonical_demand_state,\n    validate_canonical_contract,\n)\nfrom agentsorch.lifecycle_state import (\n    CurrentApplicabilityConflictError,\n    DemandRepository,\n)\nfrom tests.test_lifecycle_slice02 import (\n    SequenceExecutor,\n    _advance,\n    _advance_happy_solution,\n    _demand,\n    _decision_result,\n    _functional_result,\n    _gap_result,\n    _solution_result,\n)\n\n\ndef _scoped_gap_result() -> ExecutionResult:\n    return ExecutionResult(\n        status="succeeded",\n        summary="scoped architecture gap is outside the unscoped Slice 02 contract",\n        outputs={\n            "gap_candidates": [\n                {\n                    "type": "architecture_gap",\n                    "affected_scope_refs": ["backend-checkout"],\n                    "evidence_refs": ["evidence-domain-rules"],\n                    "provenance": {"producer": "slice02-review-regression"},\n                }\n            ]\n        },\n    )\n\n\ndef _validate_v5(state) -> None:\n    mapping = to_canonical_demand_state(\n        state, last_event_sequence=state.event_sequence\n    )\n    validate_canonical_contract(\n        "canonical-demand-state.schema.json", mapping, version=5\n    )\n\n\ndef test_human_decision_pending_and_resolved_states_are_native_cds_v5(\n    tmp_path: Path,\n) -> None:\n    executor = SequenceExecutor([_solution_result(), _decision_result()])\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision")\n    assert blocked.state is not None\n    action = next(\n        item\n        for item in blocked.state.pending_actions\n        if item.get("type") == "human_decision"\n    )\n    assert action["status"] == "open"\n    _validate_v5(blocked.state)\n\n    decided = runtime.record_decision(\n        demand_id=_demand().id,\n        run_id="run-review-decision-human",\n        pending_action_id=str(action["id"]),\n        statement="Use the governed fallback behavior",\n        made_by="product-owner",\n    )\n    _validate_v5(decided)\n    resolved = next(item for item in decided.pending_actions if item["id"] == action["id"])\n    assert resolved["status"] == "resolved"\n\n\ndef test_decision_is_materialized_as_effective_constraint_before_resume(\n    tmp_path: Path,\n) -> None:\n    executor = SequenceExecutor(\n        [_solution_result(), _decision_result(), _functional_result()]\n    )\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision-block")\n    assert blocked.state is not None\n    action = next(\n        item\n        for item in blocked.state.pending_actions\n        if item.get("type") == "human_decision" and item.get("status") == "open"\n    )\n\n    with pytest.raises(ValueError, match="non-empty"):\n        runtime.record_decision(\n            demand_id=_demand().id,\n            run_id="run-review-empty-decision",\n            pending_action_id=str(action["id"]),\n            statement="   ",\n            made_by="product-owner",\n        )\n    unchanged = DemandRepository(tmp_path, _demand().id).current()\n    assert unchanged.decision_refs == ()\n    assert next(\n        item for item in unchanged.pending_actions if item["id"] == action["id"]\n    )["status"] == "open"\n\n    decided = runtime.record_decision(\n        demand_id=_demand().id,\n        run_id="run-review-valid-decision",\n        pending_action_id=str(action["id"]),\n        statement="Use the governed fallback behavior",\n        made_by="product-owner",\n    )\n    decision = decided.decision_refs[0]\n    resumed = _advance(runtime, resolver, executor, run_id="run-review-decision-resume")\n    assert resumed.state is not None\n    envelope = executor.envelopes[-1]\n    expected = f"governed-decision:{decision['id']}:{decision['statement']}"\n    assert expected in envelope.effective_constraints\n    assert envelope.provenance["decision_refs"] == [decision["id"]]\n    assert resumed.state.current_applicable_stage_instance(\n        "technical-discovery", ""\n    ).status == "ready"\n\n\ndef test_scoped_gap_is_rejected_when_transition_scope_strategy_is_unscoped(\n    tmp_path: Path,\n) -> None:\n    executor = SequenceExecutor([_solution_result(), _scoped_gap_result()])\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    result = _advance(runtime, resolver, executor, run_id="run-review-scoped-gap")\n    assert result.state is not None\n    functional = result.state.current_applicable_stage_instance(\n        "functional-design", ""\n    )\n    assert result.state.gap_refs == ()\n    assert not any(\n        outcome.stage_instance_id == functional.id\n        and outcome.outcome == "architecture_gap"\n        for outcome in result.state.stage_outcomes\n    )\n    assert result.state.transition_uses == ()\n    rejected = [\n        event\n        for event in DemandRepository(tmp_path, _demand().id).events.read_all()\n        if event.type == "execution.output.rejected"\n        and event.stage_instance_id == functional.id\n    ]\n    assert any(\n        event.payload.get("diagnostic") == "gap_scope_not_allowed:unscoped"\n        for event in rejected\n    )\n\n\ndef test_gap_state_with_schema_version_is_native_cds_v5(tmp_path: Path) -> None:\n    executor = SequenceExecutor([_solution_result(), _gap_result()])\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    result = _advance(runtime, resolver, executor, run_id="run-review-gap-schema")\n    assert result.state is not None\n    assert result.state.gap_refs[0]["schema_version"] == 1\n    _validate_v5(result.state)\n\n\n@pytest.mark.parametrize(\n    "missing",\n    ["stage_instance_id", "artifact_revision", "supersedes_artifact_ref"],\n)\ndef test_cds_v5_artifact_ref_requires_lineage_and_revision_fields(\n    tmp_path: Path, missing: str\n) -> None:\n    executor = SequenceExecutor([_solution_result(), _functional_result()])\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    result = _advance(runtime, resolver, executor, run_id="run-review-artifact-schema")\n    assert result.state is not None\n    mapping = deepcopy(\n        to_canonical_demand_state(\n            result.state, last_event_sequence=result.state.event_sequence\n        )\n    )\n    assert mapping["artifact_refs"]\n    del mapping["artifact_refs"][0][missing]\n    with pytest.raises(ValidationError):\n        validate_canonical_contract(\n            "canonical-demand-state.schema.json", mapping, version=5\n        )\n\n\ndef test_stage_current_applicability_conflict_fails_closed(tmp_path: Path) -> None:\n    executor = SequenceExecutor([_solution_result()])\n    _advance_happy_solution(tmp_path, executor=executor)\n    state = DemandRepository(tmp_path, _demand().id).current()\n    rogue = StageInstance.create(\n        state.lifecycle_instance,\n        "functional-design",\n        visit=99,\n        scope_ref="",\n        schema_version=2,\n    )\n    corrupt = replace(state, stage_instances=state.stage_instances + (rogue,))\n    with pytest.raises(CurrentApplicabilityConflictError):\n        corrupt.current_applicable_stage_instance("functional-design", "")\n\n\ndef test_gap_resolution_requires_governed_causation(tmp_path: Path) -> None:\n    executor = SequenceExecutor([_solution_result(), _gap_result()])\n    runtime, resolver, _, executor = _advance_happy_solution(\n        tmp_path, executor=executor\n    )\n    gap_state = _advance(runtime, resolver, executor, run_id="run-review-gap-resolution")\n    assert gap_state.state is not None\n    gap_id = str(gap_state.state.gap_refs[0]["id"])\n\n    with pytest.raises(ValueError, match="causation is not governed"):\n        runtime.resolve_gap(\n            demand_id=_demand().id,\n            run_id="run-review-gap-invalid-resolution",\n            gap_id=gap_id,\n            resolved_by_ref="invented-resolution-ref",\n        )\n    still_open = DemandRepository(tmp_path, _demand().id).current()\n    assert still_open.gap_refs[0]["status"] == "open"\n\n    resolved = runtime.resolve_gap(\n        demand_id=_demand().id,\n        run_id="run-review-gap-valid-resolution",\n        gap_id=gap_id,\n        resolved_by_ref=str(gap_state.state.gap_refs[0]["evidence_refs"][0]),\n    )\n    assert resolved.gap_refs[0]["status"] == "resolved"\n''',
        encoding="utf-8",
    )


def patch_exec_plan() -> None:
    plan = Path("docs/exec-plans/issue-41-slice-02.md")
    text = plan.read_text(encoding="utf-8")
    marker = "## Final review remediation — contract hardening"
    if marker in text:
        return
    plan.write_text(
        text.rstrip()
        + "\n\n"
        + marker
        + "\n\n"
        + "The final independent review found contract gaps not exercised by the prior happy-path canonical validation. This remediation makes the following guarantees explicit:\n\n"
        + "- `PendingAction(human_decision)` is a native CDS v5 shape, distinct from `human_input`;\n"
        + "- an accepted Decision for the current StageInstance is materialized into the next ECE as an effective governed constraint, while the Decision ref remains audit provenance;\n"
        + "- blank governed Decisions are rejected before any state mutation;\n"
        + "- `scope_strategy: unscoped` rejects scoped Gap candidates before canonical Gap creation/outcome routing;\n"
        + "- CDS v5 Artifact refs require StageInstance lineage, concrete revision and supersession field;\n"
        + "- CDS v5 Gap refs retain the Gap v1 schema version;\n"
        + "- multiple current StageInstance heads are a fail-closed applicability conflict, not equivalent to absence;\n"
        + "- Gap resolution causation must reference governed evidence/state.\n\n"
        + "Regression evidence lives in `tests/test_lifecycle_slice02_review_regressions.py`.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    patch_runtime()
    patch_schema()
    patch_tests()
    patch_exec_plan()
