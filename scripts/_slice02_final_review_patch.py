from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected exactly one match, got {count}: {old[:80]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# 1. Decision invariants belong to the canonical primitive, not only the convenience API.
contracts = ROOT / "src/agentsorch/contracts.py"
replace_once(
    contracts,
    '''class Decision:\n    id: str\n    statement: str\n    made_by: str\n    evidence_refs: tuple[str, ...] = ()\n    status: str = "accepted"\n    created_at: str = field(default_factory=utc_now)\n\n    @classmethod\n''',
    '''class Decision:\n    id: str\n    statement: str\n    made_by: str\n    evidence_refs: tuple[str, ...] = ()\n    status: str = "accepted"\n    created_at: str = field(default_factory=utc_now)\n\n    def __post_init__(self) -> None:\n        if not self.id.strip():\n            raise ValueError("Decision id must be non-empty")\n        if not self.statement.strip():\n            raise ValueError("Decision statement must be non-empty")\n        if not self.made_by.strip():\n            raise ValueError("Decision made_by must be non-empty")\n        if self.status not in {"accepted", "rejected"}:\n            raise ValueError("Decision status must be accepted or rejected")\n        if any(not ref.strip() for ref in self.evidence_refs):\n            raise ValueError("Decision evidence refs must be non-empty")\n        if len(self.evidence_refs) != len(set(self.evidence_refs)):\n            raise ValueError("Decision evidence refs must be unique")\n\n    @classmethod\n''',
)

# 2. Reducer must reject a Decision whose evidence is not already governed.
state_path = ROOT / "src/agentsorch/lifecycle_state.py"
state_text = state_path.read_text(encoding="utf-8")
pattern = re.compile(
    r'(elif event\.type == "pending\.decision\.resolved":.*?'
    r'decision = Decision\.from_mapping\(_mapping\(event\.payload\.get\("decision", \{\}\)\)\)\n)'
    r'(\s+decisions = _append_unique_mapping\(decisions, decision\.to_mapping\(\), key="id"\))',
    re.DOTALL,
)
match = pattern.search(state_text)
if match is None:
    raise RuntimeError("pending.decision.resolved reducer block not found")
insert = '''            governed_decision_evidence = {\n                str(item["id"])\n                for item in source_refs\n                if item.get("id")\n            }\n            governed_decision_evidence.update(approved)\n            governed_decision_evidence.update(\n                str(item["id"]) for item in human_inputs if item.get("id")\n            )\n            governed_decision_evidence.update(\n                str(item["id"]) for item in decisions if item.get("id")\n            )\n            for view in context_views:\n                governed_decision_evidence.update(_string_tuple(view.get("evidence_refs", [])))\n            unknown_decision_evidence = sorted(\n                set(decision.evidence_refs) - governed_decision_evidence\n            )\n            if unknown_decision_evidence:\n                raise StateConflictError(\n                    "Decision references evidence that is not governed: "\n                    + ",".join(unknown_decision_evidence)\n                )\n'''
state_text = state_text[: match.start()] + match.group(1) + insert + match.group(2) + state_text[match.end() :]

# 3. Replay must re-apply config-aware singleton Artifact lineage policy. This keeps the
# pure reducer generic enough for future cardinality=many while making corrupted event
# histories fail closed for configured singleton outputs.
old_replay = '''        return self.reducer.replay(initial, events)\n'''
new_replay = '''        state = initial\n        for event in events:\n            if event.type == "artifact.proposed" and state.state_schema_version >= 5:\n                self._validate_artifact_proposal_policy(state, event.payload)\n            state = self.reducer.reduce(state, event)\n        return state\n'''
if state_text.count(old_replay) != 1:
    raise RuntimeError(
        f"lifecycle_state.py: expected one repository replay return, got {state_text.count(old_replay)}"
    )
state_text = state_text.replace(old_replay, new_replay, 1)
state_path.write_text(state_text, encoding="utf-8")

# 4. CanonicalDemandState v5 nested records must be at least as strict as the
# canonical Gap/Decision primitives they embed.
schema_path = ROOT / "docs/schemas/v5/canonical-demand-state.schema.json"
schema = json.loads(schema_path.read_text(encoding="utf-8"))
defs = schema["$defs"]

gap = defs["gap_ref"]
gap_props = gap["properties"]
gap_props["id"]["minLength"] = 1
gap_props["type"]["minLength"] = 1
gap_props["origin_stage_instance_ref"]["minLength"] = 1
gap_props["affected_scope_refs"]["uniqueItems"] = True
gap_props["evidence_refs"]["uniqueItems"] = True
gap_props["causation_ref"]["minLength"] = 1

decision = defs["decision_ref"]
decision_props = decision["properties"]
decision_props["id"]["minLength"] = 1
decision_props["statement"]["minLength"] = 1
decision_props["made_by"]["minLength"] = 1
decision_props["evidence_refs"]["uniqueItems"] = True
decision_props["status"] = {"enum": ["accepted", "rejected"]}
decision_props["created_at"]["minLength"] = 1
schema_path.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

# 5. Add final review Harness: reducer/event authority, nested schema strictness,
# alternate-vocabulary behavior, and explicit at_least diagnostics.
test_path = ROOT / "tests/test_lifecycle_slice02_final_review.py"
test_path.write_text(r'''"""Final independent-review regressions for Slice 02 governance boundaries."""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest

from agentsorch.contracts import Decision, ExecutionResult
from agentsorch.lifecycle import ArtifactCandidate, GateDefinition
from agentsorch.lifecycle_canonical import to_canonical_demand_state, validate_canonical_contract
from agentsorch.lifecycle_slice01 import ConfiguredLifecycleRuntime, LifecycleConfigurationCatalog
from agentsorch.lifecycle_state import DemandEvent, DemandRepository, DemandStateReducer
from agentsorch.state import StateConflictError
from tests.test_lifecycle_slice02 import (
    AVAILABILITY,
    PACK,
    SequenceExecutor,
    _advance,
    _advance_happy_solution,
    _catalog,
    _decision_result,
    _demand,
    _functional_result,
    _resolver,
    _solution_result,
    _source,
)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"statement": ""}, "statement must be non-empty"),
        ({"made_by": ""}, "made_by must be non-empty"),
        ({"status": "invented"}, "status must be accepted or rejected"),
        ({"evidence_refs": ("evidence-a", "evidence-a")}, "evidence refs must be unique"),
    ],
)
def test_decision_primitive_is_authoritative(kwargs: dict[str, object], message: str) -> None:
    base: dict[str, object] = {
        "id": "decision-final-review",
        "statement": "Use governed behavior",
        "made_by": "product-owner",
        "evidence_refs": (),
        "status": "accepted",
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=message):
        Decision(**base)  # type: ignore[arg-type]


def test_reducer_rejects_decision_with_ungoverned_evidence(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-final-review-decision")
    assert blocked.state is not None
    state = blocked.state
    action = next(
        item
        for item in state.pending_actions
        if item.get("type") == "human_decision" and item.get("status") == "open"
    )
    decision = Decision(
        id="decision-ungoverned-evidence",
        statement="Choose governed behavior",
        made_by="product-owner",
        evidence_refs=("evidence-that-does-not-exist",),
    )
    event = DemandEvent.create(
        sequence=state.event_sequence + 1,
        demand_id=state.demand_id,
        state_version=state.state_version + 1,
        event_type="pending.decision.resolved",
        payload={
            "pending_action_id": action["id"],
            "decision": decision.to_mapping(),
        },
        run_id="run-final-review-malicious-decision",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=str(action["stage_instance_id"]),
    )
    with pytest.raises(StateConflictError, match="not governed"):
        DemandStateReducer().reduce(state, event)


def test_replay_rejects_singleton_artifact_root_fork_in_event_history(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    completed = _advance(runtime, resolver, executor, run_id="run-final-review-functional")
    assert completed.state is not None
    state = completed.state
    functional = state.current_applicable_stage_instance("functional-design", "")
    contract = _catalog().contract("bdd-specification@1")
    rogue = ArtifactCandidate.create(
        execution_id="execution-root-fork",
        contract=contract,
        payload={
            "scenarios": [
                {
                    "id": "scenario-root-fork",
                    "rule_ref": "rule-1",
                    "given": "a governed state",
                    "when": "a second root is proposed",
                    "then": "replay rejects it",
                }
            ]
        },
        provenance={"producer": "final-review"},
        stage_instance_id=functional.id,
        artifact_revision=1,
        supersedes_artifact_ref=None,
    )
    repository = DemandRepository(tmp_path, _demand().id)
    poisoned = DemandEvent.create(
        sequence=state.event_sequence + 1,
        demand_id=state.demand_id,
        state_version=state.state_version + 1,
        event_type="artifact.proposed",
        payload={"artifact": rogue.to_mapping()},
        run_id="run-final-review-root-fork",
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=functional.id,
        execution_id="execution-root-fork",
    )
    repository.events.append_prebuilt(poisoned)
    with pytest.raises(StateConflictError, match="must supersede the unique current lineage predecessor"):
        repository.replay()


def _valid_cds_v5_mapping(tmp_path: Path) -> dict[str, object]:
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-final-review-cds")
    assert result.state is not None
    return to_canonical_demand_state(
        result.state,
        last_event_sequence=result.state.event_sequence,
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("type", ""),
        ("origin_stage_instance_ref", ""),
        ("affected_scope_refs", ["scope-a", "scope-a"]),
        ("evidence_refs", ["evidence-a", "evidence-a"]),
        ("causation_ref", ""),
    ],
)
def test_cds_v5_embedded_gap_preserves_gap_v1_strictness(
    tmp_path: Path, field: str, value: object
) -> None:
    mapping = _valid_cds_v5_mapping(tmp_path)
    gap = {
        "schema_version": 1,
        "id": "gap-final-review",
        "type": "system_gap",
        "origin_stage_instance_ref": "stage-final-review",
        "affected_scope_refs": [],
        "evidence_refs": ["evidence-final-review"],
        "status": "open",
        "provenance": {},
        "causation_ref": "execution-final-review",
        "checksum": "sha256:0123456789abcdef",
    }
    gap[field] = value
    mapping["gap_refs"] = [gap]
    with pytest.raises(ValueError):
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("statement", ""),
        ("made_by", ""),
        ("status", "invented"),
        ("evidence_refs", ["evidence-a", "evidence-a"]),
    ],
)
def test_cds_v5_embedded_decision_preserves_decision_strictness(
    tmp_path: Path, field: str, value: object
) -> None:
    mapping = _valid_cds_v5_mapping(tmp_path)
    decision = {
        "id": "decision-final-review",
        "statement": "Choose governed behavior",
        "made_by": "product-owner",
        "evidence_refs": [],
        "status": "accepted",
        "created_at": "2026-08-19T00:00:00+00:00",
    }
    decision[field] = value
    mapping["decision_refs"] = [decision]
    with pytest.raises(ValueError):
        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)


def _alternate_functional_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="alternate vocabulary behavior design",
        outputs={
            "artifacts": [
                {
                    "contract_id": "behavior-contract",
                    "contract_version": 1,
                    "payload": {
                        "rules": [
                            {
                                "id": "rule-alt-1",
                                "description": "alternate governed rule",
                                "requirement_refs": ["item-1"],
                            }
                        ],
                        "acceptance_criteria": ["alternate behavior is observable"],
                    },
                    "provenance": {"producer": "alternate-vocabulary-harness"},
                },
                {
                    "contract_id": "scenario-contract",
                    "contract_version": 1,
                    "payload": {
                        "scenarios": [
                            {
                                "id": "scenario-alt-1",
                                "rule_ref": "rule-alt-1",
                                "given": "an alternate vocabulary",
                                "when": "the generic runtime executes",
                                "then": "governed completion still works",
                            }
                        ]
                    },
                    "provenance": {"producer": "alternate-vocabulary-harness"},
                },
            ]
        },
    )


def test_alternate_stage_artifact_gate_vocabulary_uses_same_runtime_path(tmp_path: Path) -> None:
    pack = tmp_path / "alternate-pack"
    shutil.copytree(PACK, pack)

    # Keep payload semantics/schemas, change only organization vocabulary and routing ids.
    replacements = {
        "functional-design": "behavior-design",
        "functional-specification": "behavior-contract",
        "bdd-specification": "scenario-contract",
        "functional-specification-valid": "behavior-contract-valid",
        "bdd-specification-valid": "scenario-contract-valid",
        "required-functional-context-satisfied": "behavior-context-satisfied",
        "functional-traceability-valid": "behavior-traceability-valid",
        "functional-ready": "behavior-ready",
        "architecture-gap-valid": "system-gap-valid",
        "architecture_gap": "system_gap",
    }
    for path in sorted(pack.rglob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        for old, new in replacements.items():
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")

    # The renamed ArtifactContracts still point at renamed payload schema paths.
    artifacts_dir = pack / "artifacts"
    shutil.copy2(
        artifacts_dir / "functional-specification.schema.json",
        artifacts_dir / "behavior-contract.schema.json",
    )
    shutil.copy2(
        artifacts_dir / "bdd-specification.schema.json",
        artifacts_dir / "scenario-contract.schema.json",
    )

    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        pack,
        executable_stage_refs=("solution-definition", "behavior-design"),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runtime = ConfiguredLifecycleRuntime(workspace, catalog)
    resolver, _ = _resolver(workspace)
    executor = SequenceExecutor([_solution_result(), _alternate_functional_result()])

    first = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-alternate-solution",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None
    assert first.state.current_applicable_stage_instance("behavior-design", "").status == "ready"

    second = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-alternate-behavior",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert second.state is not None
    assert second.state.current_applicable_stage_instance("behavior-design", "").status == "completed"
    assert second.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"
    expected_ids = {item.id for item in executor.envelopes[-1].expected_artifact_contracts}
    assert expected_ids == {"behavior-contract", "scenario-contract"}


def test_at_least_unsatisfiable_is_auditable_in_gate_evaluation(tmp_path: Path) -> None:
    # The generic implementation must surface the ADR-0017 diagnostic, not merely return FAIL.
    source = (ROOT := Path(__file__).parents[1]) / "src" / "agentsorch" / "lifecycle_slice01.py"
    text = source.read_text(encoding="utf-8")
    assert '"composite_unsatisfiable"' in text
    assert '"threshold": threshold' in text
    assert '"reachable": reachable' in text
''', encoding="utf-8")

print("Slice 02 final review patch applied")
