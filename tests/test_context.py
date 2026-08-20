from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from agentsorch.configuration import AgentsOrchConfig, load_config
from agentsorch.context import ContextBuilder
from agentsorch.context.resolution import ContextResolver
from agentsorch.contracts import CanonicalContextState, Demand, RunEvent
from agentsorch.models import ExecutionPlan, UserRequest
from agentsorch.planner import Planner
from agentsorch.state import StateReducer


def _planned(
    workspace: Path,
) -> tuple[AgentsOrchConfig, Demand, ExecutionPlan, CanonicalContextState]:
    config = load_config(workspace, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    request = UserRequest(text="add focused tests", target="src/payment.py")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    state = CanonicalContextState.initial(run_id="preview", demand=demand, plan=plan)
    return config, demand, plan, state


def _resolved_state(
    workspace: Path,
    config: AgentsOrchConfig,
    demand: Demand,
    plan: ExecutionPlan,
    state: CanonicalContextState,
) -> CanonicalContextState:
    step = plan.steps[0]
    profile = config.context_profiles[step.profile]
    report = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=workspace,
        revision="fixture-revision",
    )
    event = RunEvent.create(
        sequence=1,
        run_id=state.run_id,
        event_type="context.resolution.completed",
        state_version=state.version + 1,
        data=report.state_event_data(),
    )
    return StateReducer().reduce(state, event)


def test_context_view_is_agent_free_and_state_bound(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("Payment service repository", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/payment.py").write_text("def charge():\n    return True\n", encoding="utf-8")
    config, demand, plan, initial_state = _planned(tmp_path)
    state = _resolved_state(tmp_path, config, demand, plan, initial_state)

    view = ContextBuilder(tmp_path, config.context_profiles).build(
        demand=demand,
        step=plan.steps[0],
        plan=plan,
        state=state,
    )
    payload = view.to_mapping()

    assert payload["profile"] == "developer"
    assert payload["demand_id"] == demand.id
    assert payload["state_checksum"] == state.checksum
    assert "agent" not in payload
    assert any(item.source == "src/payment.py" for item in view.items)
    json.loads(view.render())


def test_context_budget_is_enforced(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("x" * 20_000, encoding="utf-8")
    config, demand, plan, state = _planned(tmp_path)
    limited = replace(plan.steps[0], max_context_tokens=50)

    view = ContextBuilder(tmp_path, config.context_profiles).build(
        demand=demand,
        step=limited,
        plan=plan,
        state=state,
    )

    assert view.estimated_tokens <= 50
    assert view.truncated is True
