from __future__ import annotations

import json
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
        "context-resolution.schema.json",
        "context-view.schema.json",
        "invocation.schema.json",
        "run-result.schema.json",
        "repository-knowledge.schema.json",
    }
    plan_schema = SCHEMAS["execution-plan.schema.json"]
    properties = plan_schema["properties"]
    assert isinstance(properties, dict)
    steps = properties["steps"]
    assert isinstance(steps, dict)
    plan_step = steps["items"]
    assert isinstance(plan_step, dict)
    required = plan_step["required"]
    assert isinstance(required, list)
    assert "agent" not in required
    assert "profile" in required
    assert "executor" in required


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

    demand_json = json.loads(json.dumps(demand.to_mapping()))
    plan_json = json.loads(json.dumps(plan.to_mapping()))
    validate("demand.schema.json", demand_json)
    validate("execution-plan.schema.json", plan_json)
