from __future__ import annotations

import argparse
from pathlib import Path

from agentsorch.configuration import dump_json, load_config
from agentsorch.contracts import Demand
from agentsorch.models import UserRequest
from agentsorch.planner import Planner


def prepare(
    *,
    workspace: Path,
    config_dir: Path,
    request_path: Path,
    repository: str,
    output_dir: Path,
) -> tuple[Path, Path]:
    config = load_config(workspace, config_dir=config_dir, include_global=False)
    request = UserRequest(
        text=request_path.read_text(encoding="utf-8").strip(),
        repo=repository,
    )
    demand = Demand.from_request(request)
    plan = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
        config_checksum=config.checksum,
    ).plan(
        request,
        profile="developer",
        executor="codex",
        reasoning_effort="medium",
        max_context_tokens=24_000,
        sandbox="workspace-write",
        timeout_seconds=900,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    demand_path = output_dir / "demand.json"
    plan_path = output_dir / "plan.json"
    demand_path.write_text(dump_json(demand.to_mapping()), encoding="utf-8")
    plan_path.write_text(dump_json(plan.to_mapping()), encoding="utf-8")
    return demand_path, plan_path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    demand_path, plan_path = prepare(
        workspace=args.workspace,
        config_dir=args.config_dir,
        request_path=args.request,
        repository=args.repository,
        output_dir=args.output_dir,
    )
    print(dump_json({"demand": str(demand_path), "plan": str(plan_path)}), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
