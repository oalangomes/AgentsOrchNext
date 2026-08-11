"""Append-only events and deterministic JSON state snapshots."""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from pathlib import Path

from agentsorch.contracts import CanonicalContextState, Decision, Demand, Evidence, RunEvent
from agentsorch.models import ExecutionPlan


class StateConflictError(ValueError):
    pass


SEMANTIC_EVENTS = frozenset(
    {
        "run.started",
        "run.finished",
        "step.started",
        "step.finished",
        "context.resolution.completed",
        "context.projected",
        "evidence.recorded",
        "decision.recorded",
        "files.modified",
        "plan.replanned",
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
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event.to_mapping(), ensure_ascii=False, default=str) + "\n")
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
                    raise ValueError(f"invalid event object at line {number}")
                events.append(RunEvent.from_mapping({str(key): value for key, value in raw.items()}))
            for expected, event in enumerate(events, 1):
                if event.sequence != expected:
                    raise ValueError(f"event sequence gap: expected {expected}, got {event.sequence}")
                if event.run_id != self.run_id:
                    raise ValueError(f"event run mismatch: {event.run_id!r}")
            return tuple(events)


class StateStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.current_path = self.directory / "current.json"

    def load(self) -> CanonicalContextState:
        if not self.current_path.is_file():
            raise ValueError("canonical state has not been initialized")
        raw = _read_json_mapping(self.current_path)
        state = CanonicalContextState.from_mapping(raw)
        if state.checksum != state.with_checksum().checksum:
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
        snapshot = self.directory / f"state-v{checked.version}.json"
        rendered = _render_json(checked.to_mapping())
        snapshot.write_text(rendered, encoding="utf-8")
        self.current_path.write_text(rendered, encoding="utf-8")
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
        execution = dict(state.execution)
        scope = dict(state.scope)
        evidence = list(state.evidence)
        decisions = list(state.decisions)
        relevant_files = list(state.relevant_files)
        symbols = list(state.symbols)
        business_rules = list(state.business_rules)
        relevant_tests = list(state.relevant_tests)
        relationships = list(state.relationships)
        plan_id = state.plan_id
        plan_version = state.plan_version

        if event.type == "run.started":
            execution["run_status"] = "running"
        elif event.type == "run.finished":
            execution["run_status"] = str(event.data.get("status", "finished"))
        elif event.type == "scope.recorded":
            scope.update(event.data)
        elif event.type in {"step.started", "step.finished"}:
            steps = _mapping(execution.get("steps", {}))
            step_id = str(event.data["step_id"])
            steps[step_id] = (
                "running"
                if event.type == "step.started"
                else str(event.data.get("status", "finished"))
            )
            execution["steps"] = steps
        elif event.type == "context.resolution.completed":
            evidence = _append_evidence(evidence, event.data.get("evidence", []))
            relevant_files = _unique(
                [*relevant_files, *_string_list(event.data.get("relevant_files", []))]
            )
            symbols = _unique([*symbols, *_string_list(event.data.get("symbols", []))])
            business_rules = _unique(
                [*business_rules, *_string_list(event.data.get("business_rules", []))]
            )
            relevant_tests = _unique(
                [*relevant_tests, *_string_list(event.data.get("relevant_tests", []))]
            )
            relationships = _unique_mappings(
                [*relationships, *_mapping_list(event.data.get("relationships", []))]
            )
            execution["last_context_resolution"] = _mapping(event.data.get("resolution", {}))
        elif event.type in {"context.projected", "evidence.recorded"}:
            evidence = _append_evidence(evidence, event.data.get("evidence", []))
            execution["last_context_checksum"] = event.data.get("context_checksum")
        elif event.type == "decision.recorded":
            decision = Decision.from_mapping(_mapping(event.data.get("decision", {})))
            decisions = [item for item in decisions if item.id != decision.id]
            decisions.append(decision)
        elif event.type == "files.modified":
            relevant_files = _unique(
                [*relevant_files, *_string_list(event.data.get("files", []))]
            )
        elif event.type == "plan.replanned":
            plan_id = str(event.data["plan_id"])
            plan_version = int(str(event.data["plan_version"]))
            execution["replan_reason"] = event.data.get("reason")

        return replace(
            state,
            plan_id=plan_id,
            plan_version=plan_version,
            version=expected,
            evidence=tuple(evidence),
            decisions=tuple(decisions),
            relationships=tuple(relationships),
            relevant_files=tuple(relevant_files),
            symbols=tuple(symbols),
            business_rules=tuple(business_rules),
            relevant_tests=tuple(relevant_tests),
            execution=execution,
            scope=scope,
            updated_at=event.timestamp,
            checksum="",
        ).with_checksum()

    def replay(
        self, initial: CanonicalContextState, events: tuple[RunEvent, ...]
    ) -> CanonicalContextState:
        state = initial
        for event in events:
            if event.type in SEMANTIC_EVENTS:
                state = self.reduce(state, event)
        return state


def load_run_state(run_directory: Path) -> CanonicalContextState:
    return StateStore(run_directory / "state").load()


def replay_run(run_directory: Path) -> CanonicalContextState:
    demand = Demand.from_mapping(_read_json_mapping(run_directory / "demand.json"))
    plan = ExecutionPlan.from_mapping(
        _read_json_mapping(run_directory / "plans" / "plan-v1.json")
    )
    initial = CanonicalContextState.initial(run_id=run_directory.name, demand=demand, plan=plan)
    events = EventStore(run_directory / "events.jsonl", run_directory.name).read_all()
    return StateReducer().replay(initial, events)


def _append_evidence(existing: list[Evidence], raw_value: object) -> list[Evidence]:
    result = list(existing)
    existing_ids = {item.id for item in result}
    for raw in _mapping_list(raw_value):
        item = Evidence.from_mapping(raw)
        if item.id not in existing_ids:
            result.append(item)
            existing_ids.add(item.id)
    return result


def _read_json_mapping(path: Path) -> dict[str, object]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"expected JSON object: {path}")
    return {str(key): value for key, value in raw.items()}


def _render_json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n"


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _mapping_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, (list, tuple)):
        return []
    return [_mapping(item) for item in value]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value]


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _unique_mappings(values: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[str] = set()
    result: list[dict[str, object]] = []
    for value in values:
        key = json.dumps(value, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result
