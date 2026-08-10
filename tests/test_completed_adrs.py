from __future__ import annotations

from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.contracts import Demand
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.schemas import SCHEMAS, validate


def test_public_schema_surface_is_context_first() -> None:
    assert set(SCHEMAS) == {
        "demand.schema.json",
        "execution-plan.schema.json",
        "canonical-context-state.schema.json",
        "context-view.schema.json",
        "invocation.schema.json",
        "run-result.schema.json",
    }
    plan_step = SCHEMAS["execution-plan.schema.json"]["properties"]["steps"]["items"]
    assert "agent" not in plan_step["required"]
    assert "profile" in plan_step["required"]
    assert "executor" in plan_step["required"]


def test_demand_and_plan_validate_as_first_class_json_contracts(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    request = UserRequest(text="implement payment change")
    demand = Demand.from_request(request)
    plan = planner.plan(request)

    validate("demand.schema.json", demand.to_mapping())
    validate("execution-plan.schema.json", plan.to_mapping())
