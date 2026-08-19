from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def write(path: str, text: str) -> None:
    (ROOT / path).write_text(text, encoding="utf-8")


def replace_once(text: str, old: str, new: str, *, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    return text.replace(old, new, 1)


# ---------------------------------------------------------------------------
# Event store: validate/reduce before append so rejected events never poison replay.
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle_state.py"
text = read(path)

old = '''    def read_all(self) -> tuple[DemandEvent, ...]:
        with self._lock:
'''
new = '''    def append_prebuilt(self, event: DemandEvent) -> DemandEvent:
        """Persist an already validated event without changing its identity/timestamp."""

        with self._lock:
            events = self.read_all()
            expected_sequence = len(events) + 1
            if event.demand_id != self.demand_id:
                raise StateConflictError("prebuilt event aggregate mismatch")
            if event.sequence != expected_sequence:
                raise StateConflictError(
                    f"prebuilt event sequence conflict: expected {expected_sequence}, got {event.sequence}"
                )
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event.to_mapping(), ensure_ascii=False, default=str) + "\\n")
            return event

    def read_all(self) -> tuple[DemandEvent, ...]:
        with self._lock:
'''
text = replace_once(text, old, new, label="append_prebuilt")

old = '''        next_state_version = state.state_version + (1 if is_semantic_event(event_type) else 0)
        event = self.events.append(
            state_version=next_state_version,
            event_type=event_type,
            payload=payload,
            run_id=run_id,
            lifecycle_instance_id=lifecycle_instance_id or state.lifecycle_instance.id,
            stage_instance_id=stage_instance_id,
            execution_id=execution_id,
            causation_id=causation_id,
            correlation_id=correlation_id or run_id,
        )
        updated = self.reducer.reduce(state, event)
        self.states.save(
'''
new = '''        persisted_events = self.events.read_all()
        if len(persisted_events) != state.event_sequence:
            raise StateConflictError("event stream and canonical state sequence diverged")
        next_state_version = state.state_version + (1 if is_semantic_event(event_type) else 0)
        event = DemandEvent.create(
            sequence=state.event_sequence + 1,
            demand_id=self.demand_id,
            state_version=next_state_version,
            event_type=event_type,
            payload=payload,
            run_id=run_id,
            lifecycle_instance_id=lifecycle_instance_id or state.lifecycle_instance.id,
            stage_instance_id=stage_instance_id,
            execution_id=execution_id,
            causation_id=causation_id,
            correlation_id=correlation_id or run_id,
        )
        # Reducer admission is a preflight: invalid semantic events must leave the
        # append-only stream untouched. The exact preflighted event is persisted
        # afterwards so timestamp/id/checksum semantics remain deterministic.
        updated = self.reducer.reduce(state, event)
        self.events.append_prebuilt(event)
        self.states.save(
'''
text = replace_once(text, old, new, label="preflight reducer before append")

# ---------------------------------------------------------------------------
# Artifact lineage: predecessor must be same StageInstance or a real ancestor.
# ---------------------------------------------------------------------------
old = '''                    if (
                        predecessor.get("contract_id") != artifact.contract_id
                        or int(str(predecessor.get("contract_version"))) != artifact.contract_version
                    ):
                        raise StateConflictError("artifact supersession must preserve contract identity")
                    expected_revision = int(str(predecessor.get("artifact_revision", 1))) + 1
                    if artifact.artifact_revision != expected_revision:
                        raise StateConflictError("artifact revision must increment its predecessor")
'''
new = '''                    if (
                        predecessor.get("contract_id") != artifact.contract_id
                        or int(str(predecessor.get("contract_version"))) != artifact.contract_version
                    ):
                        raise StateConflictError("artifact supersession must preserve contract identity")
                    producer_stage = next(
                        item for item in stages if item.id == artifact.stage_instance_id
                    )
                    predecessor_stage_id = str(predecessor.get("stage_instance_id", ""))
                    predecessor_stage = next(
                        (item for item in stages if item.id == predecessor_stage_id),
                        None,
                    )
                    if predecessor_stage is None:
                        raise StateConflictError("artifact predecessor producer StageInstance is not governed")
                    if predecessor_stage.id != producer_stage.id:
                        ancestor_id = producer_stage.supersedes_stage_instance_ref
                        ancestor_ids: set[str] = set()
                        while ancestor_id is not None:
                            if ancestor_id in ancestor_ids:
                                raise StateConflictError("artifact producer StageInstance lineage contains a cycle")
                            ancestor_ids.add(ancestor_id)
                            ancestor = next(
                                (item for item in stages if item.id == ancestor_id),
                                None,
                            )
                            if ancestor is None:
                                raise StateConflictError("artifact producer StageInstance lineage is broken")
                            ancestor_id = ancestor.supersedes_stage_instance_ref
                        if predecessor_stage.id not in ancestor_ids:
                            raise StateConflictError(
                                "artifact supersession predecessor is outside producer StageInstance lineage"
                            )
                    expected_revision = int(str(predecessor.get("artifact_revision", 1))) + 1
                    if artifact.artifact_revision != expected_revision:
                        raise StateConflictError("artifact revision must increment its predecessor")
'''
text = replace_once(text, old, new, label="artifact Stage lineage")

old = '''        elif event.type == "artifact.superseded":
            artifact_id = str(event.payload["artifact_id"])
            artifacts = _replace_artifact_status(artifacts, artifact_id, "superseded")
            approved = tuple(item for item in approved if item != artifact_id)
'''
new = '''        elif event.type == "artifact.superseded":
            artifact_id = str(event.payload["artifact_id"])
            predecessor = next(
                (item for item in artifacts if item.get("id") == artifact_id),
                None,
            )
            replacement = next(
                (
                    item for item in artifacts
                    if item.get("id") == event.causation_id
                    and item.get("supersedes_artifact_ref") == artifact_id
                ),
                None,
            )
            if predecessor is None:
                raise StateConflictError("cannot supersede an unknown Artifact")
            if predecessor.get("status") == "superseded":
                raise StateConflictError("Artifact is already superseded")
            if replacement is None:
                raise StateConflictError("artifact.superseded requires the causal replacement Artifact")
            artifacts = _replace_artifact_status(artifacts, artifact_id, "superseded")
            approved = tuple(item for item in approved if item != artifact_id)
'''
text = replace_once(text, old, new, label="artifact superseded causality")

# ---------------------------------------------------------------------------
# Migration: recover crash after migration event/state save but before pinned file.
# ---------------------------------------------------------------------------
old = '''            persisted = self._read_pinned_lifecycle()
            state = self._current_locked()
            if persisted.checksum == lifecycle.checksum:
                if state.state_schema_version != target_state_schema_version:
                    raise ValueError("matching lifecycle checksum cannot implicitly change state schema")
                return state
            if (
'''
new = '''            persisted = self._read_pinned_lifecycle()
            state = self._current_locked()
            if persisted.checksum == lifecycle.checksum:
                if state.state_schema_version != target_state_schema_version:
                    raise ValueError("matching lifecycle checksum cannot implicitly change state schema")
                return state
            if state.lifecycle_instance.definition_checksum == lifecycle.checksum:
                migration = next(
                    (
                        event for event in reversed(self.events.read_all())
                        if event.type == "lifecycle.definition.migrated"
                        and event.payload.get("from_definition_checksum") == persisted.checksum
                        and event.payload.get("to_definition_checksum") == lifecycle.checksum
                        and int(str(event.payload.get("state_schema_version", 0)))
                        == target_state_schema_version
                    ),
                    None,
                )
                if migration is None or state.state_schema_version != target_state_schema_version:
                    raise StateConflictError("migrated lifecycle state lacks a governed migration event")
                # Crash recovery: the event stream is authority. Complete only the
                # pinned-definition materialization; never append a second migration.
                _write_json(self.directory / "lifecycle-definition.json", lifecycle.to_mapping())
                return self._current_locked()
            if (
'''
text = replace_once(text, old, new, label="migration crash recovery")

text = replace_once(
    text,
    '            v5_types = {"gap.recorded", "gap.resolved", "transition.use.recorded", "decision.recorded"}\n',
    '            v5_types = {\n                "gap.recorded", "gap.resolved", "transition.use.recorded",\n                "decision.recorded", "pending.decision.resolved",\n                "lifecycle.definition.migrated",\n            }\n',
    label="replay v5 inference hardening",
)

write(path, text)

# ---------------------------------------------------------------------------
# Runtime: migration API itself determines no-op/migrate/recovery atomically.
# ---------------------------------------------------------------------------
path = "src/agentsorch/lifecycle_slice01.py"
text = read(path)
old = '''        if self.catalog.executable_stage_refs and (repository.directory / "demand.json").is_file():
            pinned = repository.pinned_lifecycle()
            if pinned.checksum != self.catalog.lifecycle.checksum:
                repository.migrate_lifecycle_definition(
                    lifecycle=self.catalog.lifecycle,
                    run_id=run_id,
                    target_state_schema_version=target_state_schema_version,
                )
'''
new = '''        if self.catalog.executable_stage_refs and (repository.directory / "demand.json").is_file():
            repository.migrate_lifecycle_definition(
                lifecycle=self.catalog.lifecycle,
                run_id=run_id,
                target_state_schema_version=target_state_schema_version,
            )
'''
text = replace_once(text, old, new, label="runtime migration recovery entry")
write(path, text)

print("Slice 02 review4 event-sourcing hardening applied")
