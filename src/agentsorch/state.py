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
            encoded = json.dumps(event.to_mapping(), ensure_ascii=False, default=str) + "\n"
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
        state = CanonicalContextState.from_mapping(
            {str(key): value for key, value in raw.items()}
        )
        expected = state.with_checksum().checksum
        if state.checksum != expected:
            raise ValueError("canonical state checksum mismatch")
        return state

    def save(
        self, state: CanonicalContextState, *, expected_version: int | None = None
    ) -> Path:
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
        if event.type == "run.forked":
            raw_state = _mapping(event.data.get("state", {}))
            forked = CanonicalContextState.from_mapping(raw_state)
            return replace(
                forked,
                run_id=state.run_id,
                version=expected,
                updated_at=event.timestamp,
                checksum="",
            ).with_checksum()
        execution = dict(state.execution)
        evidence = list(state.evidence)
        decisions = list(state.decisions)
        handoffs = list(state.handoffs)
        relevant_files = list(state.relevant_files)
        plan_id = state.plan_id
        plan_version = state.plan_version

        if event.type == "run.started":
            execution["run_status"] = "running"
        elif event.type == "run.finished":
            execution["run_status"] = str(event.data.get("status", "finished"))
        elif event.type in {"step.started", "step.finished"}:
            steps = _mapping(execution.get("steps", {}))
            step_id = str(event.data["step_id"])
            steps[step_id] = (
                "running" if event.type == "step.started" else str(event.data.get("status", "finished"))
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
            relevant_files = _unique(
                [*relevant_files, *_string_list(event.data.get("files", []))]
            )
        elif event.type == "plan.replanned":
            plan_id = str(event.data["plan_id"])
            plan_version = int(str(event.data["plan_version"]))
            execution["replan_reason"] = event.data.get("reason")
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
    for name in ("demand.yaml", "request.yaml"):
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
