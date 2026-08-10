from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.models import UserRequest
from agentsorch.planner import Planner


def _planner(workspace: Path) -> Planner:
    config = load_config(workspace, include_global=False)
    return Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )


def test_plans_without_any_agent_registry(tmp_path: Path) -> None:
    planner = _planner(tmp_path)
    plan = planner.plan(UserRequest(text="add tests", target="src/payment.py"))

    assert plan.demand_id.startswith("demand_")
    assert len(plan.steps) == 1
    step = plan.steps[0]
    assert step.id == "execute"
    assert step.profile == "developer"
    assert step.executor == "codex"
    assert step.agent is None
    assert "agent" not in step.to_mapping()


def test_rejects_unknown_profile_or_executor(tmp_path: Path) -> None:
    planner = _planner(tmp_path)
    request = UserRequest(text="change service")

    with pytest.raises(ValueError, match="unknown context profile"):
        planner.plan(request, profile="qa")
    with pytest.raises(ValueError, match="unknown executor"):
        planner.plan(request, executor="claude")


def test_replan_is_immutable_and_keeps_demand(tmp_path: Path) -> None:
    planner = _planner(tmp_path)
    original = planner.plan(UserRequest(text="change service"))
    successor = planner.replan(original, reason="context changed")

    assert successor.id != original.id
    assert successor.parent_plan_id == original.id
    assert successor.version == original.version + 1
    assert successor.demand_id == original.demand_id
    assert original.version == 1
