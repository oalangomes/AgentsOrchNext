from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def write(path: str, text: str) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def replace_once(text: str, old: str, new: str, *, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    return text.replace(old, new, 1)


def regex_once(text: str, pattern: str, replacement: str, *, label: str) -> str:
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.S)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one regex match, got {count}")
    return updated


# ---------------------------------------------------------------------------
# lifecycle.py — strict contracts, GateDefinition v3, fail-closed scope policy
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle.py"
text = read(path)

new_gate = '''@dataclass(frozen=True)
class GateDefinition:
    """Declarative gate configuration; evaluations are represented separately."""

    id: str
    kind: str = "validation"
    aggregation: str = "all"
    input_refs: tuple[str, ...] = ("artifact", "validation-report")
    threshold: int | None = None
    schema_version: int = 1
    gap_type: str = ""
    evidence_need_kinds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in {
            "artifact", "context", "validation", "approval", "publication", "composite", "gap",
        }:
            raise ValueError("gate kind is invalid")
        if self.aggregation not in {"all", "any", "at_least"}:
            raise ValueError("gate aggregation is invalid")
        if not self.input_refs:
            raise ValueError("a gate must declare its governed input refs")
        if self.aggregation == "at_least" and (self.threshold is None or self.threshold < 1):
            raise ValueError("an at_least gate requires a positive threshold")
        if self.aggregation != "at_least" and self.threshold is not None:
            raise ValueError("only an at_least gate may declare a threshold")
        if self.schema_version not in {1, 2, 3}:
            raise ValueError("unsupported GateDefinition schema version")
        if self.schema_version == 1 and (
            self.kind == "gap" or self.gap_type or self.evidence_need_kinds
        ):
            raise ValueError("v1 GateDefinition cannot carry Gap semantics")
        if self.schema_version == 2 and self.evidence_need_kinds:
            raise ValueError("v2 GateDefinition cannot carry Gap evidence sufficiency semantics")
        if self.kind == "gap":
            if self.schema_version not in {2, 3} or not self.gap_type:
                raise ValueError("a Gap gate requires v2+ and an expected gap type")
            if self.schema_version == 3 and not self.evidence_need_kinds:
                raise ValueError("a v3 Gap gate requires governed evidence need kinds")
        elif self.gap_type or self.evidence_need_kinds:
            raise ValueError("only a Gap gate may declare Gap evidence semantics")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateDefinition:
        threshold = data.get("threshold")
        return cls(
            id=str(data["id"]),
            kind=str(data.get("kind", "validation")),
            aggregation=str(data.get("aggregation", "all")),
            input_refs=_string_tuple(data.get("input_refs", ["artifact", "validation-report"])),
            threshold=int(str(threshold)) if threshold is not None else None,
            schema_version=int(str(data.get("schema_version", 1))),
            gap_type=str(data.get("gap_type", "")),
            evidence_need_kinds=_string_tuple(data.get("evidence_need_kinds", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "id": self.id,
            "kind": self.kind,
            "aggregation": self.aggregation,
            "input_refs": list(self.input_refs),
        }
        if self.threshold is not None:
            mapping["threshold"] = self.threshold
        if self.schema_version in {2, 3}:
            mapping["schema_version"] = self.schema_version
            mapping["gap_type"] = self.gap_type
        if self.schema_version == 3:
            mapping["evidence_need_kinds"] = list(self.evidence_need_kinds)
        return mapping


'''
text = regex_once(
    text,
    r"@dataclass\(frozen=True\)\nclass GateDefinition:.*?(?=@dataclass\(frozen=True\)\nclass StageDefinition:)",
    new_gate,
    label="GateDefinition block",
)

text = replace_once(
    text,
    '            if not self.scope_strategy:\n                raise ValueError("v2 TransitionDefinition requires a scope strategy")\n            if self.max_uses is not None and self.max_uses < 1:\n',
    '            if not self.scope_strategy:\n                raise ValueError("v2 TransitionDefinition requires a scope strategy")\n            if self.scope_strategy not in {"unscoped"}:\n                raise ValueError("unsupported v2 transition scope strategy")\n            if self.max_uses is not None and self.max_uses < 1:\n',
    label="TransitionDefinition scope strategy",
)

new_gap = '''@dataclass(frozen=True)
class Gap:
    """First-class canonical gap, distinct from Artifacts and operational blockers."""

    id: str
    type: str
    origin_stage_instance_ref: str
    affected_scope_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    status: str
    provenance: dict[str, object]
    causation_ref: str
    schema_version: int = 1
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported Gap schema version")
        if self.status not in {"open", "resolved"}:
            raise ValueError("Gap status must be open or resolved")
        if not self.type or not self.origin_stage_instance_ref or not self.evidence_refs or not self.causation_ref:
            raise ValueError("Gap requires type, origin, evidence, and causation")
        if len(self.evidence_refs) != len(set(self.evidence_refs)):
            raise ValueError("Gap evidence refs must be unique")
        if len(self.affected_scope_refs) != len(set(self.affected_scope_refs)):
            raise ValueError("Gap affected scope refs must be unique")

    @classmethod
    def create(
        cls,
        *,
        type: str,
        origin_stage_instance_ref: str,
        affected_scope_refs: tuple[str, ...] = (),
        evidence_refs: tuple[str, ...],
        provenance: Mapping[str, object],
        causation_ref: str,
    ) -> Gap:
        canonical = {
            "type": type,
            "origin_stage_instance_ref": origin_stage_instance_ref,
            "affected_scope_refs": list(affected_scope_refs),
            "evidence_refs": list(evidence_refs),
            "status": "open",
            "provenance": _mapping(provenance),
            "causation_ref": causation_ref,
        }
        return cls(
            id=stable_id("gap", canonical),
            type=type,
            origin_stage_instance_ref=origin_stage_instance_ref,
            affected_scope_refs=affected_scope_refs,
            evidence_refs=evidence_refs,
            status="open",
            provenance=_mapping(provenance),
            causation_ref=causation_ref,
            checksum=content_checksum(canonical),
        )

    def _canonical_payload(self, *, status: str | None = None) -> dict[str, object]:
        effective_status = self.status if status is None else status
        if effective_status not in {"open", "resolved"}:
            raise ValueError("Gap status must be open or resolved")
        return {
            "type": self.type,
            "origin_stage_instance_ref": self.origin_stage_instance_ref,
            "affected_scope_refs": list(self.affected_scope_refs),
            "evidence_refs": list(self.evidence_refs),
            "status": effective_status,
            "provenance": self.provenance,
            "causation_ref": self.causation_ref,
        }

    def with_status(self, status: str) -> Gap:
        canonical = self._canonical_payload(status=status)
        return replace(self, status=status, checksum=content_checksum(canonical))

    def checksum_is_valid(self) -> bool:
        return self.checksum == content_checksum(self._canonical_payload())

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> Gap:
        gap = cls(
            id=str(data["id"]),
            type=str(data["type"]),
            origin_stage_instance_ref=str(data["origin_stage_instance_ref"]),
            affected_scope_refs=_string_tuple(data.get("affected_scope_refs", [])),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            status=str(data["status"]),
            provenance=_mapping(data.get("provenance", {})),
            causation_ref=str(data["causation_ref"]),
            schema_version=int(str(data.get("schema_version", 1))),
            checksum=str(data["checksum"]),
        )
        if not gap.checksum_is_valid():
            raise ValueError("Gap checksum mismatch")
        return gap

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "id": self.id,
            "type": self.type,
            "origin_stage_instance_ref": self.origin_stage_instance_ref,
            "affected_scope_refs": list(self.affected_scope_refs),
            "evidence_refs": list(self.evidence_refs),
            "status": self.status,
            "provenance": self.provenance,
            "causation_ref": self.causation_ref,
            "checksum": self.checksum,
        }


'''
text = regex_once(
    text,
    r"@dataclass\(frozen=True\)\nclass Gap:.*?(?=@dataclass\(frozen=True\)\nclass ValidationReport:)",
    new_gap,
    label="Gap block",
)
write(path, text)

# ---------------------------------------------------------------------------
# lifecycle_canonical.py — preserve GateDefinition v3 fields
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle_canonical.py"
text = read(path)
text = replace_once(
    text,
    '    if gate.schema_version == 2:\n        canonical["gap_type"] = gate.gap_type\n',
    '    if gate.schema_version in {2, 3}:\n        canonical["gap_type"] = gate.gap_type\n    if gate.schema_version == 3:\n        canonical["evidence_need_kinds"] = list(gate.evidence_need_kinds)\n',
    label="canonical GateDefinition v3",
)
write(path, text)

# ---------------------------------------------------------------------------
# lifecycle_state.py — explicit migration, atomic decisions, lineage integrity
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle_state.py"
text = read(path)
text = replace_once(
    text,
    '        "lifecycle.started",\n',
    '        "lifecycle.started",\n        "lifecycle.definition.migrated",\n',
    label="migration event type",
)
text = replace_once(
    text,
    '        "decision.recorded",\n',
    '        "decision.recorded",\n        "pending.decision.resolved",\n',
    label="atomic decision event type",
)

# reducer: track schema version as mutable projection fact
text = replace_once(
    text,
    '        correction_attempts = state.correction_attempts\n        gaps = state.gap_refs\n        transition_uses = state.transition_uses\n\n        if event.type == "lifecycle.started":\n',
    '        correction_attempts = state.correction_attempts\n        gaps = state.gap_refs\n        transition_uses = state.transition_uses\n        state_schema_version = state.state_schema_version\n\n        if event.type == "lifecycle.started":\n',
    label="reducer schema version local",
)

text = replace_once(
    text,
    '        if event.type == "lifecycle.started":\n            lifecycle = replace(lifecycle, status="active")\n',
    '''        if event.type == "lifecycle.started":
            lifecycle = replace(lifecycle, status="active")
        elif event.type == "lifecycle.definition.migrated":
            from_checksum = str(event.payload["from_definition_checksum"])
            to_checksum = str(event.payload["to_definition_checksum"])
            if lifecycle.definition_checksum not in {from_checksum, to_checksum}:
                raise StateConflictError("lifecycle migration source checksum mismatch")
            state_schema_version = int(str(event.payload["state_schema_version"]))
            if state_schema_version != 5:
                raise StateConflictError("unsupported lifecycle migration target state schema")
            lifecycle = replace(
                lifecycle,
                definition_checksum=to_checksum,
                definition_version=int(str(event.payload["definition_version"])),
            )
            stages = tuple(
                StageInstance.from_mapping(item)
                for item in _mapping_tuple(event.payload.get("stage_instances", []))
            )
            artifacts = _mapping_tuple(event.payload.get("artifact_refs", []))
''',
    label="migration reducer",
)

# Strict stage lineage admission.
old_stage_created = '''        elif event.type == "stage.created":
            stage = StageInstance.from_mapping(_mapping(event.payload.get("stage_instance", {})))
            if any(item.id == stage.id for item in stages):
                raise StateConflictError(f"stage instance already exists: {stage.id}")
            stages = _append_stage(stages, stage)
'''
new_stage_created = '''        elif event.type == "stage.created":
            stage = StageInstance.from_mapping(_mapping(event.payload.get("stage_instance", {})))
            if any(item.id == stage.id for item in stages):
                raise StateConflictError(f"stage instance already exists: {stage.id}")
            if stage.lifecycle_instance_id != lifecycle.id:
                raise StateConflictError("stage instance belongs to another lifecycle instance")
            same_key = tuple(
                item for item in stages
                if item.stage_id == stage.stage_id and item.scope_ref == stage.scope_ref
            )
            if stage.supersedes_stage_instance_ref is None:
                if same_key:
                    raise StateConflictError("new stage lineage head must supersede the current head")
                if stage.visit != 1:
                    raise StateConflictError("first stage lineage occurrence must use visit=1")
            else:
                prior = next(
                    (item for item in same_key if item.id == stage.supersedes_stage_instance_ref),
                    None,
                )
                if prior is None:
                    raise StateConflictError("superseded stage instance is not a governed same-key predecessor")
                superseded_ids = {
                    item.supersedes_stage_instance_ref
                    for item in same_key
                    if item.supersedes_stage_instance_ref
                }
                current = tuple(item for item in same_key if item.id not in superseded_ids)
                if len(current) != 1 or current[0].id != prior.id:
                    raise StateConflictError("stage revisit must supersede the unique current lineage head")
                if stage.visit != prior.visit + 1:
                    raise StateConflictError("stage revisit visit must increment the predecessor visit")
            stages = _append_stage(stages, stage)
'''
text = replace_once(text, old_stage_created, new_stage_created, label="stage lineage reducer")

# Strict artifact lineage on proposal.
old_artifact_start = '''        elif event.type == "artifact.proposed":
            artifact = ArtifactCandidate.from_mapping(_mapping(event.payload.get("artifact", {})))
            artifact_ref: dict[str, object] = {
'''
new_artifact_start = '''        elif event.type == "artifact.proposed":
            artifact = ArtifactCandidate.from_mapping(_mapping(event.payload.get("artifact", {})))
            if state_schema_version >= 5:
                if not artifact.stage_instance_id or not any(
                    item.id == artifact.stage_instance_id for item in stages
                ):
                    raise StateConflictError("v5 artifact requires a governed producer StageInstance")
                if artifact.supersedes_artifact_ref is None:
                    if artifact.artifact_revision != 1:
                        raise StateConflictError("first artifact revision must be 1")
                else:
                    predecessor = next(
                        (item for item in artifacts if item.get("id") == artifact.supersedes_artifact_ref),
                        None,
                    )
                    if predecessor is None:
                        raise StateConflictError("artifact supersession predecessor is not governed")
                    if predecessor.get("status") == "superseded":
                        raise StateConflictError("artifact supersession predecessor is already superseded")
                    if (
                        predecessor.get("contract_id") != artifact.contract_id
                        or int(str(predecessor.get("contract_version"))) != artifact.contract_version
                    ):
                        raise StateConflictError("artifact supersession must preserve contract identity")
                    expected_revision = int(str(predecessor.get("artifact_revision", 1))) + 1
                    if artifact.artifact_revision != expected_revision:
                        raise StateConflictError("artifact revision must increment its predecessor")
            artifact_ref: dict[str, object] = {
'''
text = replace_once(text, old_artifact_start, new_artifact_start, label="artifact lineage reducer")

# Atomic pending decision resolution event.
text = replace_once(
    text,
    '''        elif event.type == "decision.recorded":
            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))
            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")
        elif event.type == "context.view.recorded":
''',
    '''        elif event.type == "decision.recorded":
            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))
            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")
        elif event.type == "pending.decision.resolved":
            pending_action_id = str(event.payload["pending_action_id"])
            action = next(
                (
                    item for item in pending_actions
                    if item.get("id") == pending_action_id
                    and item.get("type") == "human_decision"
                ),
                None,
            )
            if action is None or action.get("status") != "open":
                raise StateConflictError("human decision PendingAction is no longer open")
            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))
            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")
            pending_actions = _replace_mapping_by_id(
                pending_actions,
                pending_action_id,
                {"status": "resolved", "resolved_by": decision.id},
            )
        elif event.type == "context.view.recorded":
''',
    label="atomic decision reducer",
)

# Preserve migrated schema version in final state.
text = replace_once(
    text,
    '            implementation_units=state.implementation_units,\n        ).with_checksum()\n',
    '            implementation_units=state.implementation_units,\n            state_schema_version=state_schema_version,\n        ).with_checksum()\n',
    label="reducer final schema version",
)

# Add explicit safe migration method before current().
migration_method = '''    def migrate_lifecycle_definition(
        self,
        *,
        lifecycle: LifecycleDefinition,
        run_id: str,
        target_state_schema_version: int = 5,
    ) -> CanonicalDemandState:
        """Explicitly migrate one pinned, unexecuted-next-stage lifecycle evolution."""

        with self._lock:
            persisted = self._read_pinned_lifecycle()
            state = self._current_locked()
            if persisted.checksum == lifecycle.checksum:
                if state.state_schema_version != target_state_schema_version:
                    raise ValueError("matching lifecycle checksum cannot implicitly change state schema")
                return state
            if (
                persisted.id != lifecycle.id
                or persisted.version != lifecycle.version
                or persisted.entry_stage != lifecycle.entry_stage
                or persisted.entry_requirements != lifecycle.entry_requirements
                or persisted.schema_version != 2
                or lifecycle.schema_version != 3
                or state.state_schema_version != 4
                or target_state_schema_version != 5
            ):
                raise ValueError("lifecycle definition drift requires an explicit supported migration")
            if {item.id for item in persisted.stages} != {item.id for item in lifecycle.stages}:
                raise ValueError("lifecycle migration cannot add or remove stage identities")
            old_routes = {
                (item.from_stage_id, item.outcome): (item.target_stage_id, item.terminal_status)
                for item in persisted.transitions
            }
            new_routes = {
                (item.from_stage_id, item.outcome): (item.target_stage_id, item.terminal_status)
                for item in lifecycle.transitions
            }
            if old_routes != new_routes:
                raise ValueError("lifecycle migration cannot rewrite historical routing destinations")
            for stage in state.stage_instances:
                before = persisted.stage(stage.stage_id)
                after = lifecycle.stage(stage.stage_id)
                if before.to_mapping() == after.to_mapping():
                    continue
                was_executed = any(
                    item.get("stage_instance_id") == stage.id for item in state.execution_refs
                )
                if was_executed or stage.status not in {"ready", "pending"}:
                    raise ValueError("lifecycle migration cannot rewrite an already executed stage contract")

            upgraded_stages = tuple(
                {
                    **item.to_mapping(),
                    "schema_version": 2,
                    "scope_ref": item.scope_ref,
                    "supersedes_stage_instance_ref": item.supersedes_stage_instance_ref,
                }
                for item in state.stage_instances
            )
            artifact_stage_by_id: dict[str, str] = {}
            for event in self.events.read_all():
                if event.type != "artifact.proposed":
                    continue
                candidate = ArtifactCandidate.from_mapping(
                    _mapping(event.payload.get("artifact", {}))
                )
                if not event.stage_instance_id:
                    raise ValueError("historical artifact proposal lacks StageInstance causality")
                artifact_stage_by_id[candidate.id] = event.stage_instance_id
            upgraded_artifacts: list[dict[str, object]] = []
            for item in state.artifact_refs:
                artifact_id = str(item["id"])
                stage_instance_id = str(item.get("stage_instance_id", "")) or artifact_stage_by_id.get(
                    artifact_id, ""
                )
                if not stage_instance_id:
                    raise ValueError("cannot migrate artifact without governed producer StageInstance")
                upgraded_artifacts.append(
                    {
                        **item,
                        "stage_instance_id": stage_instance_id,
                        "artifact_revision": int(str(item.get("artifact_revision", 1))),
                        "supersedes_artifact_ref": item.get("supersedes_artifact_ref"),
                    }
                )
            migrated = self._append_locked(
                event_type="lifecycle.definition.migrated",
                payload={
                    "from_definition_checksum": persisted.checksum,
                    "to_definition_checksum": lifecycle.checksum,
                    "definition_version": lifecycle.version,
                    "state_schema_version": target_state_schema_version,
                    "stage_instances": list(upgraded_stages),
                    "artifact_refs": upgraded_artifacts,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )
            _write_json(self.directory / "lifecycle-definition.json", lifecycle.to_mapping())
            return self._current_locked()

'''
text = replace_once(
    text,
    '    def current(self) -> CanonicalDemandState:\n',
    migration_method + '    def current(self) -> CanonicalDemandState:\n',
    label="migration repository method",
)
write(path, text)

# ---------------------------------------------------------------------------
# lifecycle_slice01.py — migrate same Demand, strict loader, atomic decision,
# ambiguity handling, evidence sufficiency, generic aggregations
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle_slice01.py"
text = read(path)
text = replace_once(
    text,
    'from agentsorch.lifecycle_state import CanonicalDemandState, DemandMutationLock, DemandRepository\n',
    'from agentsorch.lifecycle_state import (\n    CanonicalDemandState,\n    CurrentApplicabilityConflictError,\n    DemandMutationLock,\n    DemandRepository,\n)\n',
    label="state imports",
)
text = replace_once(
    text,
    'from agentsorch.lifecycle_runtime import LifecycleExecutor\n',
    'from agentsorch.lifecycle_runtime import LifecycleExecutor\nfrom agentsorch.lifecycle_canonical import validate_canonical_contract\n',
    label="canonical validator import",
)

# Validate raw lifecycle before lossy transformation.
text = replace_once(
    text,
    '        lifecycle_raw = _yaml_mapping(root / "lifecycle.yaml")\n        stages = tuple(\n',
    '        lifecycle_raw = _yaml_mapping(root / "lifecycle.yaml")\n        lifecycle_schema_version = int(str(lifecycle_raw.get("schema_version", 1)))\n        validate_canonical_contract(\n            "lifecycle-definition.schema.json",\n            lifecycle_raw,\n            version=lifecycle_schema_version,\n        )\n        stages = tuple(\n',
    label="raw lifecycle schema validation",
)

# Explicit migration before ensure.
text = replace_once(
    text,
    '        state = repository.ensure(\n            demand=demand, lifecycle=self.catalog.lifecycle, run_id=run_id,\n            state_schema_version=5 if self.catalog.executable_stage_refs else 4,\n        )\n',
    '''        target_state_schema_version = 5 if self.catalog.executable_stage_refs else 4
        if self.catalog.executable_stage_refs and (repository.directory / "demand.json").is_file():
            pinned = repository.pinned_lifecycle()
            if pinned.checksum != self.catalog.lifecycle.checksum:
                repository.migrate_lifecycle_definition(
                    lifecycle=self.catalog.lifecycle,
                    run_id=run_id,
                    target_state_schema_version=target_state_schema_version,
                )
        state = repository.ensure(
            demand=demand,
            lifecycle=self.catalog.lifecycle,
            run_id=run_id,
            state_schema_version=target_state_schema_version,
        )
''',
    label="runtime migration",
)

# >1 runnable is a conflict, not silence.
text = replace_once(
    text,
    '        if len(runnable) != 1:\n            return Slice01AdvanceResult(admission=admission, state=state)\n        stage = runnable[0]\n',
    '        if not runnable:\n            return Slice01AdvanceResult(admission=admission, state=state)\n        if len(runnable) > 1:\n            raise CurrentApplicabilityConflictError("multiple runnable StageInstances inside one executable boundary")\n        stage = runnable[0]\n',
    label="runnable ambiguity",
)

# Replace record_decision with one optimistic semantic event.
text = regex_once(
    text,
    r"    def record_decision\(.*?\n    def resolve_gap\(",
    '''    def record_decision(
        self,
        *,
        demand_id: str,
        run_id: str,
        pending_action_id: str,
        statement: str,
        made_by: str,
        evidence_refs: tuple[str, ...] = (),
    ) -> CanonicalDemandState:
        repository = DemandRepository(self.workspace, demand_id)
        state = repository.current()
        action = next(
            (
                item
                for item in state.pending_actions
                if item.get("id") == pending_action_id
                and item.get("type") == "human_decision"
                and item.get("status") == "open"
            ),
            None,
        )
        if action is None:
            raise ValueError("unknown open human_decision PendingAction")
        statement = statement.strip()
        made_by = made_by.strip()
        if not statement or not made_by:
            raise ValueError("Decision requires non-empty statement and made_by")
        if len(evidence_refs) != len(set(evidence_refs)):
            raise ValueError("Decision evidence refs must be unique")
        unknown = tuple(ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state))
        if unknown:
            raise ValueError(f"Decision evidence is not governed: {unknown!r}")
        decision = Decision(
            id=stable_id(
                "decision",
                {
                    "pending_action_id": pending_action_id,
                    "statement": statement,
                    "made_by": made_by,
                    "evidence_refs": list(evidence_refs),
                },
            ),
            statement=statement,
            made_by=made_by,
            evidence_refs=evidence_refs,
        )
        stage_instance_id = str(action["stage_instance_id"])
        return repository.append(
            event_type="pending.decision.resolved",
            payload={"pending_action_id": pending_action_id, "decision": decision.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage_instance_id,
            causation_id=pending_action_id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )

    def resolve_gap(''',
    label="atomic record_decision",
)

# Completion/outcome ambiguity and all top-level completion gates.
old_outcome_block_pattern = r'''        state, completion_gates = self\._evaluate_stage_gates\(.*?        outcome = StageOutcome\.create\(stage\.id, selected_outcome\)'''
new_outcome_block = '''        state, completion_gates = self._evaluate_stage_gates(
            repository,
            state,
            stage,
            definition,
            candidates,
            validations,
            needs,
            sources,
            proposal_errors,
            run_id,
            gate_refs=definition.completion_gate_refs,
            gaps=gaps,
        )
        completion_result = _aggregate_all(tuple(item.outcome for item in completion_gates))
        outcome_gate_results: dict[str, tuple[GateEvaluation, ...]] = {}
        valid_outcomes: list[str] = []
        if completion_result == "PASS":
            valid_outcomes.append("completed")
        for outcome_name, gate_refs in definition.outcome_gate_refs.items():
            state, evaluations = self._evaluate_stage_gates(
                repository,
                state,
                stage,
                definition,
                candidates,
                validations,
                needs,
                sources,
                (),
                run_id,
                gate_refs=gate_refs,
                gaps=gaps,
            )
            outcome_gate_results[outcome_name] = evaluations
            if evaluations and all(item.outcome == "PASS" for item in evaluations):
                valid_outcomes.append(outcome_name)
        if len(valid_outcomes) > 1:
            state = repository.append(
                event_type="stage.blocked",
                payload={"stage_instance_id": stage.id, "reason": "ambiguous_stage_outcome"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        if valid_outcomes:
            selected_outcome = valid_outcomes[0]
            governing_gates = (
                completion_gates
                if selected_outcome == "completed"
                else outcome_gate_results[selected_outcome]
            )
        else:
            selected_outcome = None
            if completion_result == "NEEDS_REVISION":
                failing = next(
                    item for item in completion_gates if item.outcome != "PASS"
                )
                state = repository.append(
                    event_type="stage.ready",
                    payload={"stage_instance_id": stage.id, "reason": "gate_needs_revision"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=failing.id,
                )
                return Slice01AdvanceResult(admission=admission, state=state)
            failing = next(
                (item for item in completion_gates if item.outcome != "PASS"),
                completion_gates[0],
            )
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": f"gate_{completion_result.lower()}",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=failing.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)

        if selected_outcome == "completed":
            for candidate in candidates:
                validation = validations.get(candidate.id)
                if (
                    (state.state_schema_version < 5 or candidate.stage_instance_id == stage.id)
                    and validation is not None
                    and validation.valid
                ):
                    state = repository.append(
                        event_type="artifact.approved",
                        payload={"artifact_id": candidate.id},
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=str(execution["id"]),
                        causation_id=governing_gates[0].id,
                    )
        transition_definition = self.catalog.lifecycle.transition_for(stage.stage_id, selected_outcome)
        used = self._transition_use_count(state, transition_definition.identity)
        if transition_definition.max_uses is not None and used >= transition_definition.max_uses:
            state = repository.append(event_type="stage.blocked", payload={"stage_instance_id": stage.id, "reason": "lifecycle_loop_limit_exceeded"}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
            return Slice01AdvanceResult(admission=admission, state=state)
        outcome = StageOutcome.create(stage.id, selected_outcome)'''
text = regex_once(text, old_outcome_block_pattern, new_outcome_block, label="outcome ambiguity block")

# Gate evidence sufficiency + aggregation semantics.
old_gap_gate = '''            elif gate.kind == "gap":
                matching = tuple(
                    gap for gap in gaps
                    if gap.type == gate.gap_type and gap.origin_stage_instance_ref == stage.id
                    and gap.status == "open"
                    and gap.evidence_refs
                    and set(gap.evidence_refs).issubset(self._governed_evidence_refs(state))
                )
                value = GateEvaluation.create(
                    gate=gate, stage_instance_id=stage.id,
                    outcome="PASS" if matching else "NEEDS_REVISION",
                    reasons=() if matching else (f"gap_missing_or_invalid:{gate.gap_type}",),
                    evaluated_input_refs=tuple(gap.id for gap in matching),
                    diagnostics=tuple({"gap_id": gap.id, "type": gap.type} for gap in matching),
                )
'''
new_gap_gate = '''            elif gate.kind == "gap":
                supporting_refs = {
                    evidence_ref
                    for need in needs
                    if need.status == "satisfied"
                    and need.kind in gate.evidence_need_kinds
                    for evidence_ref in need.evidence_refs
                }
                matching = tuple(
                    gap for gap in gaps
                    if gap.type == gate.gap_type
                    and gap.origin_stage_instance_ref == stage.id
                    and gap.status == "open"
                    and gap.evidence_refs
                    and set(gap.evidence_refs).issubset(supporting_refs)
                )
                value = GateEvaluation.create(
                    gate=gate,
                    stage_instance_id=stage.id,
                    outcome="PASS" if matching else "NEEDS_REVISION",
                    reasons=() if matching else (f"gap_missing_or_insufficient_evidence:{gate.gap_type}",),
                    evaluated_input_refs=tuple(gap.id for gap in matching),
                    diagnostics=tuple(
                        {
                            "gap_id": gap.id,
                            "type": gap.type,
                            "evidence_need_kinds": list(gate.evidence_need_kinds),
                        }
                        for gap in matching
                    ),
                )
'''
text = replace_once(text, old_gap_gate, new_gap_gate, label="gap evidence sufficiency")

text = replace_once(
    text,
    '                outcome = "NEEDS_REVISION" if proposal_errors and applies_completion_errors else _aggregate_all(tuple(item.outcome for item in children))\n',
    '                outcome = "NEEDS_REVISION" if proposal_errors and applies_completion_errors else _aggregate_gate(gate, tuple(item.outcome for item in children))\n',
    label="composite aggregation dispatch",
)

# Reject duplicate decision evidence before PendingAction creation.
text = replace_once(
    text,
    '            action_id = stable_id(\n                "pending-action",\n',
    '            evidence_refs = _strings(proposal.get("evidence_refs", []))\n            if len(evidence_refs) != len(set(evidence_refs)):\n                state = repository.append(\n                    event_type="execution.output.rejected",\n                    payload={\n                        "execution_id": execution_id,\n                        "diagnostic": "decision_candidate_evidence_duplicate",\n                        "output_checksum": content_checksum(proposal),\n                    },\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n                continue\n            action_id = stable_id(\n                "pending-action",\n',
    label="decision duplicate evidence",
)
text = replace_once(
    text,
    '                "evidence_refs": list(_strings(proposal.get("evidence_refs", []))),\n',
    '                "evidence_refs": list(evidence_refs),\n',
    label="decision evidence reuse",
)

# Add generic aggregate helper before existing _aggregate_all.
aggregate_helper = '''def _aggregate_gate(gate: GateDefinition, outcomes: tuple[str, ...]) -> str:
    if gate.aggregation == "all":
        return _aggregate_all(outcomes)
    passes = sum(item == "PASS" for item in outcomes)
    if gate.aggregation == "any":
        if passes:
            return "PASS"
        if any(item == "NEEDS_REVISION" for item in outcomes):
            return "NEEDS_REVISION"
        if any(item == "BLOCKED" for item in outcomes):
            return "BLOCKED"
        return "FAIL"
    threshold = gate.threshold or 1
    if passes >= threshold:
        return "PASS"
    revisions = sum(item == "NEEDS_REVISION" for item in outcomes)
    blocked = sum(item == "BLOCKED" for item in outcomes)
    if passes + revisions >= threshold:
        return "NEEDS_REVISION"
    if passes + revisions + blocked >= threshold:
        return "BLOCKED"
    return "FAIL"


'''
text = replace_once(
    text,
    'def _aggregate_all(outcomes: tuple[str, ...]) -> str:\n',
    aggregate_helper + 'def _aggregate_all(outcomes: tuple[str, ...]) -> str:\n',
    label="aggregate gate helper",
)
write(path, text)

# ---------------------------------------------------------------------------
# GateDefinition v3 schema and reference pack policy
# ---------------------------------------------------------------------------
write(
    "docs/schemas/v3/gate-definition.schema.json",
    json.dumps(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "https://agentsorch.dev/schemas/v3/gate-definition.schema.json",
            "title": "GateDefinition v3",
            "type": "object",
            "required": [
                "schema_version",
                "id",
                "kind",
                "aggregation",
                "input_refs",
                "gap_type",
                "evidence_need_kinds",
            ],
            "properties": {
                "schema_version": {"const": 3},
                "id": {"type": "string"},
                "kind": {"const": "gap"},
                "aggregation": {"enum": ["all", "any", "at_least"]},
                "threshold": {"type": "integer", "minimum": 1},
                "input_refs": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                "gap_type": {"type": "string", "minLength": 1},
                "evidence_need_kinds": {
                    "type": "array",
                    "minItems": 1,
                    "uniqueItems": True,
                    "items": {"type": "string", "minLength": 1},
                },
            },
            "allOf": [
                {
                    "if": {"properties": {"aggregation": {"const": "at_least"}}},
                    "then": {"required": ["threshold"]},
                }
            ],
            "additionalProperties": False,
        },
        indent=2,
    )
    + "\n",
)

path = "docs/reference-packs/new-project-v1/gates/gates.yaml"
text = read(path)
text = replace_once(
    text,
    '- {schema_version: 2, id: architecture-gap-valid, kind: gap, aggregation: all, input_refs: [governed-gap-evidence], gap_type: architecture_gap}\n',
    '- {schema_version: 3, id: architecture-gap-valid, kind: gap, aggregation: all, input_refs: [governed-gap-evidence], gap_type: architecture_gap, evidence_need_kinds: [domain-rules]}\n',
    label="reference gap gate v3",
)
write(path, text)

# ---------------------------------------------------------------------------
# Review3 regression suite
# ---------------------------------------------------------------------------
path = "tests/test_lifecycle_slice02_review_regressions.py"
text = read(path)
text = replace_once(
    text,
    'from agentsorch.lifecycle import StageInstance\n',
    'from agentsorch.lifecycle import LifecycleDefinition, StageDefinition, StageInstance, TransitionDefinition\n',
    label="review test lifecycle imports",
)
text = replace_once(
    text,
    'from agentsorch.lifecycle_state import (\n    CurrentApplicabilityConflictError,\n    DemandRepository,\n)\n',
    'from agentsorch.lifecycle_state import (\n    CurrentApplicabilityConflictError,\n    DemandRepository,\n)\nfrom agentsorch.state import StateConflictError\n',
    label="review test state conflict import",
)
text = replace_once(
    text,
    '    _gap_result,\n    _solution_result,\n)\n',
    '    _gap_result,\n    _solution_result,\n    _catalog,\n    _source,\n)\n',
    label="review test helpers",
)

# Existing runtime conflict injection must now fail at event admission.
text = regex_once(
    text,
    r"def test_runtime_does_not_swallow_current_applicability_conflict\(.*?(?=\ndef test_gap_resolution_requires_governed_causation)",
    '''def test_stage_lineage_fork_is_rejected_at_event_admission(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result()])
    _advance_happy_solution(tmp_path, executor=executor)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    rogue = StageInstance.create(
        state.lifecycle_instance,
        "functional-design",
        visit=99,
        scope_ref="",
        schema_version=2,
    )
    with pytest.raises(StateConflictError, match="lineage head"):
        repository.append(
            event_type="stage.created",
            payload={"stage_instance": rogue.to_mapping()},
            run_id="run-review-lineage-conflict-injection",
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=rogue.id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )


''',
    label="lineage fork regression",
)

append = r'''


def test_persisted_slice01_demand_migrates_explicitly_to_slice02_v5(tmp_path: Path) -> None:
    current = _catalog()
    old_functional = StageDefinition.from_mapping(
        {
            "schema_version": 1,
            "id": "functional-design",
            "role_profile_ref": "functional",
            "execution_policy_ref": "functional-default",
            "required_inputs": ["product-breakdown@1", "high-level-solution@1"],
            "outputs": ["functional-specification@1", "bdd-specification@1"],
            "completion_gate_refs": ["functional-ready"],
            "allowed_outcomes": ["completed", "architecture_gap"],
        }
    )
    old_stages = tuple(
        old_functional if item.id == "functional-design" else item
        for item in current.lifecycle.stages
    )
    old_transitions = tuple(
        TransitionDefinition(
            from_stage_id=item.from_stage_id,
            outcome=item.outcome,
            target_stage_id=item.target_stage_id,
            terminal_status=item.terminal_status,
            preserve_scope=item.preserve_scope,
        )
        if item.from_stage_id == "functional-design" and item.outcome == "architecture_gap"
        else item
        for item in current.lifecycle.transitions
    )
    legacy_lifecycle = LifecycleDefinition(
        id=current.lifecycle.id,
        version=current.lifecycle.version,
        stages=old_stages,
        transitions=old_transitions,
        entry_stage=current.lifecycle.entry_stage,
        schema_version=2,
        entry_requirements=current.lifecycle.entry_requirements,
    )
    legacy_catalog = replace(current, lifecycle=legacy_lifecycle, executable_stage_refs=())
    from agentsorch.lifecycle_slice01 import ConfiguredLifecycleRuntime
    from tests.test_lifecycle_slice02 import _resolver, AVAILABILITY

    legacy_runtime = ConfiguredLifecycleRuntime(tmp_path, legacy_catalog)
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result()])
    first = legacy_runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-review-legacy-slice01",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert first.state is not None
    assert first.state.state_schema_version == 4
    assert first.state.current_applicable_stage_instance("functional-design", "").status == "ready"

    from tests.test_lifecycle_slice02 import _runtime
    upgraded_runtime = _runtime(tmp_path)
    upgraded = upgraded_runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="run-review-upgrade-slice02",
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )
    assert upgraded.state is not None
    assert upgraded.state.state_schema_version == 5
    assert upgraded.state.current_applicable_stage_instance("technical-discovery", "").status == "ready"
    _validate_v5(upgraded.state)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert sum(event.type == "lifecycle.definition.migrated" for event in events) == 1
    assert DemandRepository(tmp_path, _demand().id).replay().semantic_checksum == upgraded.state.semantic_checksum


def test_competing_human_decisions_are_optimistically_serialized(tmp_path: Path) -> None:
    executor = SequenceExecutor([_solution_result(), _decision_result()])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    blocked = _advance(runtime, resolver, executor, run_id="run-review-decision-race")
    assert blocked.state is not None
    action = next(item for item in blocked.state.pending_actions if item.get("type") == "human_decision")
    decided = runtime.record_decision(
        demand_id=_demand().id,
        run_id="run-review-decision-winner",
        pending_action_id=str(action["id"]),
        statement="Winner",
        made_by="owner-a",
    )
    with pytest.raises(ValueError, match="unknown open"):
        runtime.record_decision(
            demand_id=_demand().id,
            run_id="run-review-decision-loser",
            pending_action_id=str(action["id"]),
            statement="Loser",
            made_by="owner-b",
        )
    assert len(decided.decision_refs) == 1
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert sum(event.type == "pending.decision.resolved" for event in events) == 1


def test_duplicate_gap_evidence_is_rejected_before_canonical_state(tmp_path: Path) -> None:
    duplicate = ExecutionResult(
        status="succeeded",
        summary="duplicate gap evidence",
        outputs={
            "gap_candidates": [
                {
                    "type": "architecture_gap",
                    "affected_scope_refs": [],
                    "evidence_refs": ["evidence-domain-rules", "evidence-domain-rules"],
                    "provenance": {"producer": "review3"},
                }
            ]
        },
    )
    executor = SequenceExecutor([_solution_result(), duplicate])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-duplicate-gap")
    assert result.state is not None
    assert result.state.gap_refs == ()
    _validate_v5(result.state)


def test_gap_outcome_requires_evidence_from_configured_satisfied_context_need(tmp_path: Path) -> None:
    wrong_evidence = _gap_result(evidence_ref="evidence-architecture")
    executor = SequenceExecutor([_solution_result(), wrong_evidence])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-insufficient-gap-evidence")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert not any(
        item.stage_instance_id == functional.id and item.outcome == "architecture_gap"
        for item in result.state.stage_outcomes
    )
    assert functional.status == "blocked"


def test_simultaneous_completion_and_gap_outcomes_block_as_ambiguous(tmp_path: Path) -> None:
    both = _functional_result()
    both.outputs["gap_candidates"] = _gap_result().outputs["gap_candidates"]
    executor = SequenceExecutor([_solution_result(), both])
    runtime, resolver, _, executor = _advance_happy_solution(tmp_path, executor=executor)
    result = _advance(runtime, resolver, executor, run_id="run-review-ambiguous-outcome")
    assert result.state is not None
    functional = result.state.current_applicable_stage_instance("functional-design", "")
    assert functional.status == "blocked"
    assert not any(item.stage_instance_id == functional.id for item in result.state.stage_outcomes)
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    assert events[-1].payload.get("reason") == "ambiguous_stage_outcome"


def test_transition_scope_strategy_and_unknown_lifecycle_fields_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported v2 transition scope strategy"):
        TransitionDefinition(
            from_stage_id="a",
            outcome="gap",
            target_stage_id="b",
            schema_version=2,
            max_uses=2,
            scope_strategy="typo",
        )

    from agentsorch.lifecycle_slice01 import LifecycleConfigurationCatalog
    pack = tmp_path / "pack"
    import shutil
    shutil.copytree(Path(__file__).parents[1] / "docs" / "reference-packs" / "new-project-v1", pack)
    lifecycle_path = pack / "lifecycle.yaml"
    lifecycle_text = lifecycle_path.read_text(encoding="utf-8").replace("max_uses: 2", "max_use: 2")
    lifecycle_path.write_text(lifecycle_text, encoding="utf-8")
    with pytest.raises(Exception):
        LifecycleConfigurationCatalog.from_reference_pack(
            pack, executable_stage_refs=("solution-definition", "functional-design")
        )
'''
if "test_persisted_slice01_demand_migrates_explicitly_to_slice02_v5" not in text:
    text += append
write(path, text)

# Update exec plan status evidence without claiming review pass before CI.
path = "docs/exec-plans/issue-41-slice-02.md"
text = read(path)
if "## Independent review hardening — review 3" not in text:
    text += '''\n\n## Independent review hardening — review 3\n\nThe post-implementation external-style review identified rollout/concurrency and\nfail-closed gaps not exercised by the original Harness. This remediation adds:\n\n- explicit evented CDS v4 -> v5 / pinned lifecycle v2 -> v3 migration for a same\n  persisted Demand, restricted to unexecuted changed StageDefinitions;\n- one-event optimistic human Decision resolution;\n- strict Stage/Artifact lineage admission;\n- raw lifecycle schema validation before transformation and strict scope policy;\n- Gap evidence sufficiency bound to configured satisfied ContextNeed kinds;\n- ambiguous simultaneous semantic outcomes block instead of relying on code order;\n- runtime/schema parity for unique Gap and Decision evidence refs;\n- generic composite aggregation dispatch for all/any/at_least.\n\nFinal verification is supplied by the review3 regression suite and full CI.\n'''
write(path, text)

print("Slice 02 review3 patch applied")
