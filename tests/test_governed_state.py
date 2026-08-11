from __future__ import annotations

import json
from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.state import EventStore, StateReducer, StateStore


def _state(tmp_path: Path) -> CanonicalContextState:
    config = load_config(tmp_path, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    request = UserRequest(text="inspect service")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    state = CanonicalContextState.initial(run_id="run_test", demand=demand, plan=plan)
    return state


def test_state_store_uses_json_snapshots(tmp_path: Path) -> None:
    state = _state(tmp_path)
    store = StateStore(tmp_path / "state")

    snapshot = store.save(state)

    assert snapshot.name == "state-v0.json"
    assert store.current_path.name == "current.json"
    raw = json.loads(store.current_path.read_text(encoding="utf-8"))
    assert raw["checksum"] == state.checksum
    assert store.load().checksum == state.checksum


def test_event_replay_is_deterministic(tmp_path: Path) -> None:
    initial = _state(tmp_path)
    events = EventStore(tmp_path / "events.jsonl", "run_test")
    first = events.append("run.started", state_version=1, data={})
    second = events.append(
        "scope.recorded",
        state_version=2,
        data={"repository": str(tmp_path), "revision": "abc"},
    )

    reducer = StateReducer()
    direct = reducer.reduce(reducer.reduce(initial, first), second)
    replayed = reducer.replay(initial, events.read_all())

    assert replayed.checksum == direct.checksum
    assert replayed.version == 2
    assert replayed.scope["revision"] == "abc"
