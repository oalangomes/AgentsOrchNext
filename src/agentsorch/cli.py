"""CLI entrypoint for the new AgentsOrch prototype."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import click
import yaml

from agentsorch.models import AgentDefinition, FlowDefinition, UserRequest
from agentsorch.planner import Planner


@click.group()
def main() -> None:
    """Plan governed agent and coder executions."""


@main.command()
@click.argument("request_text")
@click.option("--intent", default=None, help="Intent used to select a flow.")
@click.option("--agents", "agents_path", default="examples/agents.yaml", type=click.Path(path_type=Path))
@click.option("--flows", "flows_path", default="examples/flows.yaml", type=click.Path(path_type=Path))
def plan(request_text: str, intent: str | None, agents_path: Path, flows_path: Path) -> None:
    """Build and print a deterministic execution plan."""

    planner = Planner(
        agents=_load_agents(agents_path),
        flows=_load_flows(flows_path),
    )
    execution_plan = planner.plan(UserRequest(text=request_text, intent=intent))

    click.echo(
        yaml.safe_dump(
            {
                "id": execution_plan.id,
                "request": {
                    "text": execution_plan.request.text,
                    "intent": execution_plan.request.intent,
                    "repo": execution_plan.request.repo,
                },
                "flow": execution_plan.flow,
                "steps": [
                    {
                        "id": step.id,
                        "agent": step.agent,
                        "context_profile": step.context_profile,
                        "coder": step.coder,
                        "needs": list(step.needs),
                    }
                    for step in execution_plan.steps
                ],
            },
            sort_keys=False,
        )
    )


def _load_agents(path: Path) -> dict[str, AgentDefinition]:
    payload = _read_yaml(path)
    raw_agents = payload.get("agents", [])
    if not isinstance(raw_agents, list):
        raise click.ClickException(f"{path} must contain an 'agents' list")
    agents = [AgentDefinition.from_mapping(_expect_mapping(agent)) for agent in raw_agents]
    return {agent.id: agent for agent in agents}


def _load_flows(path: Path) -> dict[str, FlowDefinition]:
    payload = _read_yaml(path)
    raw_flows = payload.get("flows", {})
    if not isinstance(raw_flows, dict):
        raise click.ClickException(f"{path} must contain a 'flows' mapping")
    return {
        str(flow_id): FlowDefinition.from_mapping(str(flow_id), _expect_mapping(flow_data))
        for flow_id, flow_data in raw_flows.items()
    }


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise click.ClickException(f"config file not found: {path}") from exc
    if not isinstance(raw, dict):
        raise click.ClickException(f"{path} must contain a YAML mapping")
    return raw


def _expect_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise click.ClickException("expected YAML mapping")
    return value


if __name__ == "__main__":
    main()
