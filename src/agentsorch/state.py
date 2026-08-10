"""Append-only events, canonical state reduction, snapshots, replay, and forks."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from dataclasses import replace
from pathlib import Path

import yaml

from agentsorch.contracts import (
    CanonicalContextState,
    Decision,
    Demand,
    Evidence,
    Handoff,
    RunEvent,
    stable_id,
    utc_now,
)


class StateConflictError(ValueError):
    pass


SEMANTIC_EVENTS = frozenset(
    {
        "run.started",
        "run.finished",
        "step.started",
        "step.finished",
        "context.retrieved",
        "evidence.recorded",
        "decision.recorded",
        "handoff.created",
        "files.modified",
        "plan.replanned",
        "replan.requested",
        "run.forked",
        "run.merged",
        "scope.recorded",
    }
)


class EventStore:
    def __init__(self, path: Path, run_id: str) -> None:
        self.path = path
        self.run_id = run_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def append(
        self,
        event_type: str,
        *,
        state_version: int,
        data: dict[str, object],
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> RunEvent:
        with self._lock:
            events = self.read_all()
            event = RunEvent.create(
                sequence=(events[-1].sequence + 1 if events else 1),
                run_id=self.run_id,
                event_type=event_type,
                state_version=state_version,
                data=data,
                causation_id=causation_id,
                correlation_id=correlation_id,
            )
            encoded = json.dumps(event.to_mapping(), ensure_ascii=True, default=str) + "\n"
            descriptor = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            try:
                os.write(descriptor, encoded.encode("utf-8"))
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            return event

    def read_all(self) -> tuple[RunEvent, ...]:
        with self._lock:
            if not self.path.is_file():
                return ()
            events: list[RunEvent] = []
            for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"invalid event JSON at line {number}") from exc
                if not isinstance(raw, dict):
                    raise ValueError(f"invalid event mapping at line {number}")
                events.append(
                    RunEvent.from_mapping({str(key): value for key, value in raw.items()})
                )
            for expected, event in enumerate(events, 1):
                if event.sequence != expected:
                    raise ValueError(
                        f"event sequence gap: expected {expected}, got {event.sequence}"
                    )
                if event.run_id != self.run_id:
                    raise ValueError(f"event run mismatch: {event.run_id!r}")
            return tuple(events)


class StateStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.current_path = self.directory / "current.yaml"

    def load(self) -> CanonicalContextState:
        if not self.current_path.is_file():
            raise ValueError("canonical state has not been initialized")
        raw = yaml.safe_load(self.current_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("canonical state must be a mapping")
        state = CanonicalContextState.from_mapping({str(key): value for key, value in raw.items()})
        expected = state.with_checksum().checksum
        if state.checksum != expected:
            raise ValueError("canonical state checksum mismatch")
        return state

    def save(self, state: CanonicalContextState, *, expected_version: int | None = None) -> Path:
        if self.current_path.is_file() and expected_version is not None:
            current = self.load()
            if current.version != expected_version:
                raise StateConflictError(
                    f"state version conflict: expected {expected_version}, got {current.version}"
                )
        checked = state.with_checksum()
        snapshot = self.directory / f"state-v{checked.version}.yaml"
        rendered = yaml.safe_dump(checked.to_mapping(), sort_keys=False, allow_unicode=True)
        _atomic_write(snapshot, rendered)
        _atomic_write(self.current_path, rendered)
        return snapshot


class StateReducer:
    def reduce(self, state: CanonicalContextState, event: RunEvent) -> CanonicalContextState:
        if event.type not in SEMANTIC_EVENTS:
            return state
        expected = state.version + 1
        if event.state_version != expected:
            raise StateConflictError(
                f"event {event.id} targets state {event.state_version}, expected {expected}"
            )
        if event.type in {"run.forked", "run.merged"}:
            raw_state = _mapping(event.data.get("state", {}))
            projected = CanonicalContextState.from_mapping(raw_state)
            return replace(
                projected,
                run_id=state.run_id,
                version=expected,
                updated_at=event.timestamp,
                checksum="",
            ).with_checksum()
        execution = dict(state.execution)
        scope = dict(state.scope)
        evidence = list(state.evidence)
        decisions = list(state.decisions)
        handoffs = list(state.handoffs)
        relevant_files = list(state.relevant_files)
        plan_id = state.plan_id
        plan_version = state.plan_version

        if event.type == "run.started":
            execution["run_status"] = "running"
        elif event.type == "scope.recorded":
            scope.update(event.data)
        elif event.type == "run.finished":
            execution["run_status"] = str(event.data.get("status", "finished"))
        elif event.type in {"step.started", "step.finished"}:
            steps = _mapping(execution.get("steps", {}))
            step_id = str(event.data["step_id"])
            steps[step_id] = (
                "running"
                if event.type == "step.started"
                else str(event.data.get("status", "finished"))
            )
            execution["steps"] = steps
        elif event.type in {"context.retrieved", "evidence.recorded"}:
            existing = {item.id for item in evidence}
            for raw in _mapping_list(event.data.get("evidence", [])):
                item = Evidence.from_mapping(raw)
                if item.id not in existing:
                    evidence.append(item)
                    existing.add(item.id)
        elif event.type == "decision.recorded":
            decision = Decision.from_mapping(_mapping(event.data.get("decision", {})))
            decisions = [existing for existing in decisions if existing.id != decision.id]
            decisions.append(decision)
        elif event.type == "handoff.created":
            handoff = Handoff.from_mapping(_mapping(event.data.get("handoff", {})))
            handoffs = [existing for existing in handoffs if existing.id != handoff.id]
            handoffs.append(handoff)
        elif event.type == "files.modified":
            relevant_files = _unique([*relevant_files, *_string_list(event.data.get("files", []))])
        elif event.type == "plan.replanned":
            plan_id = str(event.data["plan_id"])
            plan_version = int(str(event.data["plan_version"]))
            execution["replan_reason"] = event.data.get("reason")
            execution.pop("replan_requested", None)
            configured_steps = _string_list(event.data.get("steps", []))
            if configured_steps:
                existing_steps = _mapping(execution.get("steps", {}))
                execution["steps"] = {
                    step_id: (
                        existing_steps.get(step_id, "pending")
                        if existing_steps.get(step_id) == "succeeded"
                        else "pending"
                    )
                    for step_id in configured_steps
                }
        elif event.type == "replan.requested":
            execution["replan_requested"] = dict(event.data)

        next_state = replace(
            state,
            plan_id=plan_id,
            plan_version=plan_version,
            version=expected,
            evidence=tuple(evidence),
            decisions=tuple(decisions),
            handoffs=tuple(handoffs),
            relevant_files=tuple(relevant_files),
            execution=execution,
            scope=scope,
            updated_at=event.timestamp,
            checksum="",
        )
        return next_state.with_checksum()

    def replay(
        self,
        initial: CanonicalContextState,
        events: tuple[RunEvent, ...],
    ) -> CanonicalContextState:
        state = initial
        for event in events:
            if event.type in SEMANTIC_EVENTS:
                state = self.reduce(state, event)
        return state


class StateMerger:
    """Deterministically merge read-only branches from the same base snapshot."""

    def merge(
        self,
        base: CanonicalContextState,
        branches: tuple[CanonicalContextState, ...],
        *,
        allow_plan_variants: bool = False,
    ) -> CanonicalContextState:
        evidence = {item.id: item for item in base.evidence}
        decisions = {item.id: item for item in base.decisions}
        handoffs = {item.id: item for item in base.handoffs}
        relationships = {
            json.dumps(item, sort_keys=True, default=str): item for item in base.relationships
        }
        files = list(base.relevant_files)
        symbols = list(base.symbols)
        business_rules = list(base.business_rules)
        relevant_tests = list(base.relevant_tests)
        for branch in branches:
            if branch.demand_id != base.demand_id:
                raise StateConflictError("cannot merge states from different demands")
            if branch.plan_id != base.plan_id and not allow_plan_variants:
                raise StateConflictError("cannot merge states from different plans")
            for evidence_item in branch.evidence:
                existing_evidence = evidence.get(evidence_item.id)
                if existing_evidence is not None and existing_evidence != evidence_item:
                    raise StateConflictError(f"conflicting evidence {evidence_item.id!r}")
                evidence[evidence_item.id] = evidence_item
            for decision_item in branch.decisions:
                existing_decision = decisions.get(decision_item.id)
                if existing_decision is not None and existing_decision != decision_item:
                    raise StateConflictError(f"conflicting decision {decision_item.id!r}")
                decisions[decision_item.id] = decision_item
            for handoff_item in branch.handoffs:
                existing_handoff = handoffs.get(handoff_item.id)
                if existing_handoff is not None and existing_handoff != handoff_item:
                    raise StateConflictError(f"conflicting handoff {handoff_item.id!r}")
                handoffs[handoff_item.id] = handoff_item
            for relationship in branch.relationships:
                relationships[json.dumps(relationship, sort_keys=True, default=str)] = relationship
            files.extend(branch.relevant_files)
            symbols.extend(branch.symbols)
            business_rules.extend(branch.business_rules)
            relevant_tests.extend(branch.relevant_tests)
        return replace(
            base,
            version=base.version + 1,
            evidence=tuple(evidence[key] for key in sorted(evidence)),
            decisions=tuple(decisions[key] for key in sorted(decisions)),
            handoffs=tuple(handoffs[key] for key in sorted(handoffs)),
            relationships=tuple(relationships[key] for key in sorted(relationships)),
            relevant_files=tuple(sorted(set(files))),
            symbols=tuple(sorted(set(symbols))),
            business_rules=tuple(sorted(set(business_rules))),
            relevant_tests=tuple(sorted(set(relevant_tests))),
            updated_at=utc_now(),
            checksum="",
        ).with_checksum()


def load_run_state(run_directory: Path) -> CanonicalContextState:
    return StateStore(run_directory / "state").load()


def replay_run(run_directory: Path) -> CanonicalContextState:
    demand_raw = _read_yaml_mapping(run_directory / "demand.yaml")
    plan_raw = _read_yaml_mapping(run_directory / "plans" / "plan-v1.yaml")
    from agentsorch.models import ExecutionPlan

    demand = Demand.from_mapping(demand_raw)
    plan = ExecutionPlan.from_mapping(plan_raw)
    initial = CanonicalContextState.initial(
        run_id=run_directory.name,
        demand=demand,
        plan=plan,
    )
    events = EventStore(run_directory / "events.jsonl", run_directory.name).read_all()
    return StateReducer().replay(initial, events)


def fork_run(source: Path, destination: Path) -> Path:
    if destination.exists():
        raise ValueError(f"fork destination already exists: {destination}")
    destination.mkdir(parents=True)
    for name in ("demand.yaml", "request.yaml", "plan.yaml"):
        source_file = source / name
        if source_file.is_file():
            shutil.copy2(source_file, destination / name)
    shutil.copytree(source / "plans", destination / "plans")
    state = load_run_state(source)
    forked = replace(
        state,
        run_id=destination.name,
        version=1,
        execution={
            **state.execution,
            "run_status": "forked",
            "forked_from": source.name,
        },
        updated_at=utc_now(),
        checksum="",
    ).with_checksum()
    event = EventStore(destination / "events.jsonl", destination.name).append(
        "run.forked",
        state_version=1,
        data={
            "source_run_id": source.name,
            "source_state_checksum": state.checksum,
            "state": forked.to_mapping(),
        },
        correlation_id=source.name,
    )
    base = replace(
        state,
        run_id=destination.name,
        version=0,
        updated_at=utc_now(),
        checksum="",
    ).with_checksum()
    reduced = StateReducer().reduce(base, event)
    StateStore(destination / "state").save(reduced)
    return destination


def merge_runs(left: Path, right: Path, destination: Path) -> Path:
    """Create a governed merged run without modifying either source run."""

    if destination.exists():
        raise ValueError(f"merge destination already exists: {destination}")
    left_state = load_run_state(left)
    right_state = load_run_state(right)
    for source, persisted in ((left, left_state), (right, right_state)):
        replayed = replay_run(source)
        if replayed.checksum != persisted.checksum:
            raise StateConflictError(f"source run does not match replay: {source.name}")
    if left_state.demand_id != right_state.demand_id:
        raise StateConflictError("cannot merge runs with different demands")
    primary_state, primary_run = min(
        ((left_state, left), (right_state, right)),
        key=lambda item: (item[0].plan_id, item[1].name),
    )
    secondary_state = right_state if primary_run == left else left_state
    merged = StateMerger().merge(
        primary_state,
        (secondary_state,),
        allow_plan_variants=True,
    )
    merged = replace(
        merged,
        run_id=destination.name,
        version=1,
        execution={
            **primary_state.execution,
            "run_status": "merged",
            "merged_from": sorted((left.name, right.name)),
            "merged_plan_ids": sorted({left_state.plan_id, right_state.plan_id}),
        },
        updated_at=utc_now(),
        checksum="",
    ).with_checksum()

    destination.mkdir(parents=True)
    try:
        for name in ("demand.yaml", "request.yaml", "plan.yaml"):
            source_file = primary_run / name
            if source_file.is_file():
                shutil.copy2(source_file, destination / name)
        shutil.copytree(primary_run / "plans", destination / "plans")
        base = replace(
            primary_state,
            run_id=destination.name,
            version=0,
            updated_at=utc_now(),
            checksum="",
        ).with_checksum()
        event = EventStore(destination / "events.jsonl", destination.name).append(
            "run.merged",
            state_version=1,
            data={
                "source_run_ids": sorted((left.name, right.name)),
                "sources": [
                    {"run_id": run_id, "state_checksum": checksum}
                    for run_id, checksum in sorted(
                        ((left.name, left_state.checksum), (right.name, right_state.checksum))
                    )
                ],
                "state": merged.to_mapping(),
            },
            correlation_id=left_state.demand_id,
        )
        reduced = StateReducer().reduce(base, event)
        StateStore(destination / "state").save(reduced)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return destination


def migrate_legacy_run(run_directory: Path) -> CanonicalContextState:
    """Upgrade pre-state runs while preserving their original event log."""

    state_path = run_directory / "state" / "current.yaml"
    if state_path.is_file():
        return load_run_state(run_directory)
    plan_raw = _read_yaml_mapping(run_directory / "plan.yaml")
    result_raw = _read_yaml_mapping(run_directory / "result.yaml")
    from agentsorch.context import ProfileContextPack
    from agentsorch.contracts import Evidence
    from agentsorch.models import ExecutionPlan

    plan = ExecutionPlan.from_mapping(plan_raw)
    demand = Demand.from_request(plan.request)
    plan = replace(plan, demand_id=plan.demand_id or demand.id)
    _atomic_write(
        run_directory / "demand.yaml",
        yaml.safe_dump(demand.to_mapping(), sort_keys=False, allow_unicode=True),
    )
    _atomic_write(
        run_directory / "plans" / f"plan-v{plan.version}.yaml",
        yaml.safe_dump(plan.to_mapping(), sort_keys=False, allow_unicode=True),
    )
    events_path = run_directory / "events.jsonl"
    if events_path.is_file():
        events_path.replace(run_directory / "events.legacy.jsonl")
    store = StateStore(run_directory / "state")
    state = CanonicalContextState.initial(run_id=run_directory.name, demand=demand, plan=plan)
    store.save(state)
    event_store = EventStore(events_path, run_directory.name)
    reducer = StateReducer()

    def transition(event_type: str, data: dict[str, object]) -> None:
        nonlocal state
        event = event_store.append(
            event_type,
            state_version=state.version + 1,
            data=data,
            correlation_id=run_directory.name,
        )
        previous = state.version
        state = reducer.reduce(state, event)
        store.save(state, expected_version=previous)

    transition("run.started", {"migrated": True})
    context_directory = run_directory / "context"
    for context_path in sorted(context_directory.glob("*.yaml")):
        if "-state-v" in context_path.stem:
            continue
        raw_context = _read_yaml_mapping(context_path)
        pack = ProfileContextPack.from_mapping(raw_context)
        evidence = [
            Evidence.from_context_item(item, selected_by=pack.step_id).to_mapping()
            for item in pack.items
        ]
        transition(
            "context.retrieved",
            {
                "step_id": pack.step_id,
                "profile": pack.profile,
                "context_checksum": pack.checksum,
                "evidence": evidence,
                "migrated": True,
            },
        )
    raw_steps = result_raw.get("steps", [])
    if isinstance(raw_steps, list):
        for raw_step in raw_steps:
            if not isinstance(raw_step, dict):
                continue
            step = {str(key): value for key, value in raw_step.items()}
            step_id = str(step.get("id", "unknown"))
            transition("step.started", {"step_id": step_id, "migrated": True})
            outputs = step.get("outputs", {})
            if isinstance(outputs, dict) and isinstance(outputs.get("files_changed"), list):
                files = [str(item) for item in outputs["files_changed"]]
                if files:
                    transition("files.modified", {"step_id": step_id, "files": files})
            transition(
                "step.finished",
                {"step_id": step_id, "status": str(step.get("status", "unknown"))},
            )
    transition("run.finished", {"status": str(result_raw.get("status", "unknown"))})
    _atomic_write(
        run_directory / "migration.yaml",
        yaml.safe_dump(
            {
                "schema_version": 1,
                "source_format": "legacy-run",
                "legacy_events": "events.legacy.jsonl",
                "state_checksum": state.checksum,
                "migrated_at": utc_now(),
            },
            sort_keys=False,
        ),
    )
    return state


def handoff_for(
    *, from_step: str, to_step: str, outputs: dict[str, object], state_version: int
) -> Handoff:
    payload = {"from": from_step, "to": to_step, "outputs": outputs, "state": state_version}
    return Handoff(
        id=stable_id("handoff", payload),
        from_step=from_step,
        to_step=to_step,
        outputs=outputs,
        state_version=state_version,
    )


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _read_yaml_mapping(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ValueError(f"required run artifact is missing: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"run artifact must be a mapping: {path}")
    return {str(key): value for key, value in raw.items()}


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected mapping")
    return {str(key): item for key, item in value.items()}


def _mapping_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list | tuple):
        raise ValueError("expected list of mappings")
    return [_mapping(item) for item in value]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list | tuple):
        raise ValueError("expected list")
    return [str(item) for item in value]


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))
