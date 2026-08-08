from __future__ import annotations

import pytest

from agentsorch.models import AgentDefinition, FlowDefinition, FlowStep, UserRequest
from agentsorch.planner import Planner


def test_planner_builds_multi_agent_execution_plan() -> None:
    planner = Planner(agents=_agents(), flows=_flows())

    plan = planner.plan(UserRequest(text="implementar login social", intent="feature"))

    assert plan.flow == "feature_delivery"
    assert [step.id for step in plan.steps] == ["functional", "implementation", "qa"]
    assert plan.steps[1].coder == "codex"
    assert plan.steps[2].needs == ("implementation",)
    assert plan.id.startswith("plan_")


def test_planner_selects_flow_by_intent() -> None:
    planner = Planner(agents=_agents(), flows=_flows())

    plan = planner.plan(UserRequest(text="cobrir testes da classe X", intent="tests"))

    assert plan.flow == "test_coverage"
    assert [step.agent for step in plan.steps] == ["engineering-delivery", "qa-spec"]


def test_planner_rejects_context_profile_not_accepted_by_agent() -> None:
    agents = _agents()
    flows = {
        "broken": FlowDefinition(
            id="broken",
            intents=("broken",),
            steps=(
                FlowStep(
                    id="implementation",
                    agent="engineering-delivery",
                    context_profile="qa",
                    coder="codex",
                ),
            ),
        )
    }
    planner = Planner(agents=agents, flows=flows)

    with pytest.raises(ValueError, match="does not accept context profile"):
        planner.plan(UserRequest(text="rodar plano invalido", intent="broken"))


def test_planner_rejects_incompatible_coder() -> None:
    flows = {
        "broken": FlowDefinition(
            id="broken",
            intents=("broken",),
            steps=(
                FlowStep(
                    id="implementation",
                    agent="engineering-delivery",
                    context_profile="developer",
                    coder="unknown",
                ),
            ),
        )
    }
    planner = Planner(agents=_agents(), flows=flows)

    with pytest.raises(ValueError, match="not compatible with coder"):
        planner.plan(UserRequest(text="rodar coder invalido", intent="broken"))


def _agents() -> dict[str, AgentDefinition]:
    return {
        "functional-analyst": AgentDefinition(
            id="functional-analyst",
            type="functional",
            source_type="builtin",
            source_ref="agents/functional-analyst.md",
            capabilities=("requirement-analysis",),
            accepts_context_profiles=("functional",),
            produces=("functional_notes",),
        ),
        "engineering-delivery": AgentDefinition(
            id="engineering-delivery",
            type="developer",
            source_type="repo-owned",
            source_ref=".agentsorch/agents/engineering-delivery.md",
            capabilities=("implementation", "test-coverage"),
            accepts_context_profiles=("developer",),
            produces=("files_changed", "tests_run"),
            compatible_coders=("codex",),
        ),
        "qa-spec": AgentDefinition(
            id="qa-spec",
            type="qa",
            source_type="builtin",
            source_ref="agents/qa-spec.md",
            capabilities=("verification",),
            accepts_context_profiles=("qa",),
            produces=("verification_notes",),
        ),
    }


def _flows() -> dict[str, FlowDefinition]:
    return {
        "test_coverage": FlowDefinition(
            id="test_coverage",
            intents=("tests", "test_coverage"),
            steps=(
                FlowStep(
                    id="implementation",
                    agent="engineering-delivery",
                    context_profile="developer",
                    coder="codex",
                ),
                FlowStep(
                    id="qa",
                    agent="qa-spec",
                    context_profile="qa",
                    needs=("implementation",),
                ),
            ),
        ),
        "feature_delivery": FlowDefinition(
            id="feature_delivery",
            intents=("feature",),
            steps=(
                FlowStep(
                    id="functional",
                    agent="functional-analyst",
                    context_profile="functional",
                ),
                FlowStep(
                    id="implementation",
                    agent="engineering-delivery",
                    context_profile="developer",
                    coder="codex",
                    needs=("functional",),
                ),
                FlowStep(
                    id="qa",
                    agent="qa-spec",
                    context_profile="qa",
                    needs=("implementation",),
                ),
            ),
        ),
    }
