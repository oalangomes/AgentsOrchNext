from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from agentsorch.cli import main
from agentsorch.configuration import load_config
from agentsorch.models import (
    CoderDefinition,
    ContextProfileDefinition,
    ExecutionPlan,
    PolicyDefinition,
    UserRequest,
)
from agentsorch.planner import Planner


def _planner(*, executor: CoderDefinition) -> Planner:
    profile = ContextProfileDefinition(id="focused", max_input_tokens=777)
    policy = PolicyDefinition(
        allowed_sandboxes=("isolated", "sealed"),
        max_step_context_tokens=5000,
        max_timeout_seconds=300,
    )
    return Planner(
        coders={executor.id: executor},
        context_profiles={profile.id: profile},
        policy=policy,
        default_profile=profile.id,
        default_executor=executor.id,
    )


def test_planner_uses_executor_defaults_without_core_fallbacks() -> None:
    executor = CoderDefinition(
        id="custom",
        adapter="custom-adapter",
        command="custom",
        defaults={
            "reasoning_effort": "deliberate",
            "max_context_tokens": 777,
            "sandbox": "isolated",
            "timeout_seconds": 37,
        },
        allowed_options={
            "reasoning_effort": ("deliberate",),
            "sandbox": ("isolated",),
        },
    )

    step = _planner(executor=executor).plan(UserRequest(text="inspect state")).steps[0]

    assert step.profile == "focused"
    assert step.executor == "custom"
    assert step.reasoning_effort == "deliberate"
    assert step.max_context_tokens == 777
    assert step.sandbox == "isolated"
    assert step.timeout_seconds == 37


def test_planner_requires_executor_operational_defaults_when_not_explicit() -> None:
    executor = CoderDefinition(
        id="custom",
        adapter="custom-adapter",
        command="custom",
        defaults={"timeout_seconds": 37},
    )

    with pytest.raises(ValueError, match="must define a sandbox default"):
        _planner(executor=executor).plan(UserRequest(text="inspect state"))


def test_replan_rebinds_executor_specific_defaults() -> None:
    profile = ContextProfileDefinition(id="focused", max_input_tokens=777)
    first = CoderDefinition(
        id="first",
        adapter="first-adapter",
        command="first",
        defaults={
            "reasoning_effort": "first-mode",
            "sandbox": "isolated",
            "timeout_seconds": 31,
        },
        allowed_options={
            "reasoning_effort": ("first-mode",),
            "sandbox": ("isolated",),
        },
    )
    second = CoderDefinition(
        id="second",
        adapter="second-adapter",
        command="second",
        defaults={
            "reasoning_effort": "second-mode",
            "sandbox": "sealed",
            "timeout_seconds": 53,
        },
        allowed_options={
            "reasoning_effort": ("second-mode",),
            "sandbox": ("sealed",),
        },
    )
    planner = Planner(
        coders={"first": first, "second": second},
        context_profiles={"focused": profile},
        policy=PolicyDefinition(
            allowed_sandboxes=("isolated", "sealed"),
            max_timeout_seconds=300,
        ),
        default_profile="focused",
        default_executor="first",
    )
    original = planner.plan(UserRequest(text="inspect state"))

    replanned = planner.replan(original, reason="switch executor", executor="second")
    step = replanned.steps[0]

    assert step.executor == "second"
    assert step.reasoning_effort == "second-mode"
    assert step.sandbox == "sealed"
    assert step.timeout_seconds == 53


def test_frozen_plan_rejects_missing_operational_execution_fields() -> None:
    payload: dict[str, object] = {
        "id": "plan-1",
        "demand_id": "demand-1",
        "steps": [
            {
                "id": "execute",
                "objective": "inspect state",
                "profile": "focused",
                "executor": "custom",
                "needs": [],
            }
        ],
    }

    with pytest.raises(ValueError, match="max_context_tokens"):
        ExecutionPlan.from_mapping(payload)


def test_cli_accepts_executor_defined_option_values(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "default_executor": "custom",
                "executors": {
                    "custom": {
                        "adapter": "codex-cli",
                        "command": "custom",
                        "defaults": {
                            "reasoning_effort": "deliberate",
                            "sandbox": "isolated",
                            "timeout_seconds": 37,
                        },
                        "allowed_options": {
                            "reasoning_effort": ["deliberate"],
                            "sandbox": ["isolated"],
                        },
                    }
                },
                "policies": {"allowed_sandboxes": ["isolated"]},
            }
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        main,
        [
            "--workspace",
            str(tmp_path),
            "plan",
            "inspect state",
            "--reasoning-effort",
            "deliberate",
            "--sandbox",
            "isolated",
        ],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    step = payload["plan"]["steps"][0]
    assert step["executor"] == "custom"
    assert step["reasoning_effort"] == "deliberate"
    assert step["sandbox"] == "isolated"
    assert step["timeout_seconds"] == 37


def test_v1_context_config_remains_compatible_and_network_policies_are_independent(
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "policies": {"allow_network": True},
                "context_resolution": {
                    "exact_reference_weight": 999,
                    "relationship_weight": 999,
                    "source_type_weights": {
                        "issue": 0.95,
                        "legacy_document": -0.25,
                    },
                    "source_policies": [
                        {"pattern": "legacy/**", "score_delta": -0.25}
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    assert config.policy.allow_network is True
    assert config.context_resolution.allow_network is False
    assert config.context_resolution.cross_repository.enabled is False
    assert config.context_resolution.min_discovery_relevance == 0.10
    assert config.context_resolution.source_policies == (
        {"pattern": "legacy/**", "score_delta": -0.25},
    )
    assert not hasattr(config.context_resolution, "exact_reference_weight")
    assert not hasattr(config.context_resolution, "relationship_weight")
    assert "issue" not in config.context_resolution.source_type_penalties
    assert config.context_resolution.source_type_penalties["legacy_document"] == 0.25
