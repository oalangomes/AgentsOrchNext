from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from agentsorch.adapters import CoderInvocation, CoderResult, register_coder_adapter
from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.contracts import Demand
from agentsorch.models import CoderDefinition, ExecutionPlan, PlanStep, UserRequest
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


class FlakyAdapter(FakeAdapter):
    def __init__(self, responses: tuple[CoderResult, ...]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def run(self, invocation: CoderInvocation) -> CoderResult:
        self.calls += 1
        response = self._responses[min(self.calls - 1, len(self._responses) - 1)]
        return response


def _app(tmp_path: Path, *, policy_overrides: dict[str, object] | None = None, adapter: object | None = None):
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    policies = {"max_retries": 1, "retry_backoff_seconds": 0}
    if policy_overrides:
        policies.update(policy_overrides)
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "default_executor": "fake",
                "policies": policies,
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
    register_coder_adapter(adapter or FakeAdapter(), replace=True)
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


def _plan(demand: Demand, *, sandbox: str = "read-only", retries: int = 0) -> ExecutionPlan:
    step = PlanStep(
        id="execute",
        objective="execute the step",
        profile="developer",
        executor="fake",
        max_context_tokens=8_000,
        sandbox=sandbox,
        timeout_seconds=30,
        retries=retries,
    )
    return ExecutionPlan(id="plan-1", demand_id=demand.id, steps=(step,), requires_confirmation=False)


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


def test_runtime_retries_read_only_transient_failures(tmp_path: Path) -> None:
    adapter = FlakyAdapter(
        (
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="connection reset by peer",
                final_message="transient failure",
            ),
            CoderResult(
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
            ),
        )
    )
    _, runtime = _app(tmp_path, adapter=adapter)
    demand = Demand.from_request(UserRequest(text="retry transient failure"))
    plan = _plan(demand, retries=2)

    with patch("agentsorch.runtime.time.sleep", return_value=None):
        result = runtime.execute(demand, plan, confirmed=True)

    assert result.status == "succeeded"
    assert result.steps[0].attempts == 2
    assert adapter.calls == 2


def test_runtime_does_not_retry_side_effectful_steps(tmp_path: Path) -> None:
    adapter = FlakyAdapter(
        (
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="connection reset by peer",
                final_message="transient failure",
            ),
        )
    )
    _, runtime = _app(tmp_path, adapter=adapter)
    demand = Demand.from_request(UserRequest(text="do not retry writes"))
    plan = _plan(demand, sandbox="workspace-write", retries=3)

    with patch("agentsorch.runtime.time.sleep", return_value=None):
        result = runtime.execute(demand, plan, confirmed=True)

    assert result.status == "failed"
    assert result.steps[0].attempts == 1
    assert adapter.calls == 1


def test_runtime_respects_policy_retry_limit(tmp_path: Path) -> None:
    adapter = FlakyAdapter(
        (
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="temporary outage",
                final_message="transient failure",
            ),
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="temporary outage",
                final_message="transient failure",
            ),
            CoderResult(
                status="failed",
                returncode=None,
                stdout="",
                stderr="temporary outage",
                final_message="transient failure",
            ),
            CoderResult(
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
            ),
        )
    )
    _, runtime = _app(tmp_path, policy_overrides={"max_retries": 2}, adapter=adapter)
    demand = Demand.from_request(UserRequest(text="cap retry attempts"))
    plan = _plan(demand, retries=10)

    with patch("agentsorch.runtime.time.sleep", return_value=None):
        result = runtime.execute(demand, plan, confirmed=True)

    assert result.status == "failed"
    assert result.steps[0].attempts == 3
    assert adapter.calls == 3
