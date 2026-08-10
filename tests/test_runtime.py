from __future__ import annotations

import json
from pathlib import Path

from agentsorch.adapters import CoderInvocation, CoderResult, register_coder_adapter
from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.contracts import Demand
from agentsorch.models import CoderDefinition, PlanStep, UserRequest
from agentsorch.planner import Planner
from agentsorch.runtime import Runtime
from agentsorch.state import load_run_state, replay_run


class FakeAdapter:
    adapter_id = "fake-test"

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        return {"executor": definition.id, "available": True}

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        return CoderInvocation(
            executor=definition.id,
            adapter=self.adapter_id,
            argv=("fake",),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        del invocation
        return CoderResult(
            status="succeeded",
            returncode=0,
            stdout="",
            stderr="",
            final_message=json.dumps(
                {
                    "summary": "done",
                    "files_changed": [],
                    "tests_run": ["unit"],
                    "residual_risks": [],
                    "decisions": [],
                }
            ),
            usage={"input_tokens": 100, "output_tokens": 20},
        )


def _app(tmp_path: Path):
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "default_executor": "fake",
                "executors": {
                    "fake": {
                        "adapter": "fake-test",
                        "command": "fake",
                        "defaults": {
                            "sandbox": "workspace-write",
                            "timeout_seconds": 30,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    register_coder_adapter(FakeAdapter(), replace=True)
    config = load_config(tmp_path, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    builder = ContextBuilder(tmp_path, config.context_profiles)
    runtime = Runtime(workspace=tmp_path, config=config, context_builder=builder)
    return planner, runtime


def _github_copilot_app(tmp_path: Path):
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "default_executor": "github-copilot",
                "executors": {
                    "github-copilot": {
                        "adapter": "github-copilot-cli",
                        "command": "copilot",
                        "defaults": {
                            "sandbox": "read-only",
                            "timeout_seconds": 30,
                        },
                    }
                },
                "default_profile": "developer",
            }
        ),
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    builder = ContextBuilder(tmp_path, config.context_profiles)
    runtime = Runtime(workspace=tmp_path, config=config, context_builder=builder)
    return planner, runtime


def test_runtime_executes_without_agent_registry_and_persists_json(tmp_path: Path) -> None:
    planner, runtime = _app(tmp_path)
    request = UserRequest(text="add tests")
    demand = Demand.from_request(request)
    plan = planner.plan(request)

    result = runtime.execute(demand, plan, confirmed=True)

    assert result.status == "succeeded"
    assert result.steps[0].profile == "developer"
    assert result.steps[0].executor == "fake"
    run = result.run_directory
    expected = [
        "demand.json",
        "plan.json",
        "plans/plan-v1.json",
        "state/current.json",
        "contexts/execute.json",
        "invocations/execute-attempt-1.json",
        "results/execute-attempt-1.json",
        "receipts/execute-attempt-1.json",
        "events.jsonl",
        "result.json",
    ]
    for relative in expected:
        assert (run / relative).is_file(), relative

    context = json.loads((run / "contexts/execute.json").read_text(encoding="utf-8"))
    plan_json = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    assert "agent" not in context
    assert "agent" not in plan_json["steps"][0]
    assert replay_run(run).checksum == load_run_state(run).checksum


def test_dry_run_builds_context_without_calling_executor(tmp_path: Path) -> None:
    planner, runtime = _app(tmp_path)
    request = UserRequest(text="inspect tests")
    demand = Demand.from_request(request)
    plan = planner.plan(request)

    result = runtime.execute(demand, plan, dry_run=True)

    assert result.status == "succeeded"
    assert "executor not called" in result.steps[0].summary


def test_runtime_with_github_copilot_dry_run_projects_context_and_persists_invocation(
    tmp_path: Path,
) -> None:
    planner, runtime = _github_copilot_app(tmp_path)
    request = UserRequest(
        text="Implement Gold customer discount rule",
        target="src/agentsorch/discounts.py",
    )
    demand = Demand.from_request(request)
    plan = planner.plan(request)

    result = runtime.execute(demand, plan, dry_run=True)

    assert result.status == "succeeded"
    assert result.steps[0].executor == "github-copilot"
    assert "executor not called" in result.steps[0].summary

    run = result.run_directory
    context = json.loads((run / "contexts" / "execute.json").read_text(encoding="utf-8"))
    assert context["profile"] == "developer"
    assert context["demand_id"] == demand.id
    assert any(item["knowledge_type"] == "demand" for item in context["items"])
    assert any("discount" in str(item["content"]).lower() for item in context["items"])

    invocation = json.loads((run / "invocations" / "execute-attempt-1.json").read_text(encoding="utf-8"))
    assert invocation["executor"] == "github-copilot"
    assert invocation["argv"][0] == "copilot"
