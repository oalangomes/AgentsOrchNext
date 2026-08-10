from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentsorch.adapters import CoderAdapterError, CodexCliAdapter
from agentsorch.models import CoderDefinition, FlowDefinition, PlanStep
from agentsorch.ux import RuleBasedUXAgent


def test_codex_adapter_translates_runtime_options(tmp_path: Path) -> None:
    definition = CoderDefinition(id="codex", adapter="codex-cli", command="codex")
    step = PlanStep(
        id="implementation",
        agent="engineering-delivery",
        context_profile="developer",
        coder="codex",
        needs=(),
        model="gpt-test",
        reasoning_effort="high",
        sandbox="read-only",
        timeout_seconds=42,
    )

    invocation = CodexCliAdapter().build_invocation(
        definition,
        step,
        prompt="execute",
        workspace=tmp_path,
    )

    assert invocation.argv[:3] == ("codex", "exec", "--json")
    assert ("--model", "gpt-test") == invocation.argv[invocation.argv.index("--model") :][:2]
    assert 'model_reasoning_effort="high"' in invocation.argv
    assert invocation.timeout_seconds == 42


def test_coder_adapter_reports_missing_command(tmp_path: Path) -> None:
    definition = CoderDefinition(
        id="missing", adapter="codex-cli", command="agentsorch-no-such-coder"
    )
    step = PlanStep(
        id="x",
        agent="engineering-delivery",
        context_profile="developer",
        coder="missing",
        needs=(),
    )
    adapter = CodexCliAdapter()
    invocation = adapter.build_invocation(definition, step, prompt="x", workspace=tmp_path)

    with pytest.raises(CoderAdapterError, match="coder_cli_command_not_found"):
        adapter.run(invocation)


def test_codex_adapter_reports_uncached_input_tokens() -> None:
    stdout = "\n".join(
        [
            json.dumps({"item": {"type": "agent_message", "text": "done"}}),
            json.dumps(
                {
                    "usage": {
                        "input_tokens": 1000,
                        "cached_input_tokens": 800,
                        "output_tokens": 20,
                    }
                }
            ),
        ]
    )

    result = CodexCliAdapter()._normalize(
        subprocess.CompletedProcess(["codex"], 0, stdout=stdout, stderr="")
    )

    assert result.final_message == "done"
    assert result.usage["uncached_input_tokens"] == 200


def test_rule_based_ux_selects_test_flow_and_target() -> None:
    flows = {
        "test_coverage": FlowDefinition(id="test_coverage", intents=("tests",), steps=()),
        "feature_delivery": FlowDefinition(id="feature_delivery", intents=("feature",), steps=()),
    }

    decision = RuleBasedUXAgent(flows).interpret("cobrir os testes da classe PaymentService")

    assert decision.flow_id == "test_coverage"
    assert decision.request.intent == "tests"
    assert decision.request.target == "PaymentService"
    assert decision.confidence >= 0.8
