"""Regression tests for the impact-aware local validation development harness."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _local_validation_module():
    scripts = str(SCRIPTS)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module("local_validation")


def _plan(mode: str, *changed_files: str) -> dict[str, object]:
    command = [
        sys.executable,
        "scripts/local_validation.py",
        mode,
        "--plan",
    ]
    for path in changed_files:
        command.extend(["--changed-file", path])
    result = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def _pytest_actions(plan: dict[str, object]) -> list[dict[str, object]]:
    return [
        action
        for action in plan["actions"]
        if isinstance(action, dict) and action.get("type") == "pytest"
    ]


def test_documentation_only_change_skips_runtime_test_work() -> None:
    plan = _plan("pre-push", "docs/context-resolution.md")

    assert plan["lightweight_only"] is True
    assert plan["affected_shards"] == []
    assert _pytest_actions(plan) == []


def test_fast_runtime_change_runs_small_contract_feedback_only() -> None:
    plan = _plan("fast", "src/agentsorch/lifecycle/configured.py")
    pytest_actions = _pytest_actions(plan)

    assert plan["affected_shards"] == ["lifecycle-core"]
    assert len(pytest_actions) == 1
    assert pytest_actions[0]["shards"] == []
    assert "tests/test_lifecycle_canonical.py" in pytest_actions[0]["selectors"]
    assert pytest_actions[0]["coverage"] is False


def test_pre_push_runtime_change_routes_to_affected_ci_shard_without_coverage() -> None:
    plan = _plan("pre-push", "src/agentsorch/context/resolution.py")
    pytest_actions = _pytest_actions(plan)

    assert plan["affected_shards"] == ["context-retrieval"]
    assert len(pytest_actions) == 1
    assert pytest_actions[0]["shards"] == ["context-retrieval"]
    assert pytest_actions[0]["coverage"] is False
    command_argv = [
        action["argv"]
        for action in plan["actions"]
        if isinstance(action, dict) and action.get("type") == "command"
    ]
    assert ["mypy", "src/agentsorch"] in command_argv
    assert [sys.executable, "-m", "build"] in command_argv


def test_full_mode_executes_the_suite_once_with_branch_coverage() -> None:
    plan = _plan("full", "src/agentsorch/runtime.py")
    pytest_actions = _pytest_actions(plan)

    assert len(pytest_actions) == 1
    assert pytest_actions[0]["coverage"] is True
    assert pytest_actions[0]["selectors"] == []
    assert pytest_actions[0]["shards"] == []


def test_validation_harness_change_self_validates() -> None:
    plan = _plan("fast", "scripts/local_validation.py")
    pytest_actions = _pytest_actions(plan)

    assert len(pytest_actions) == 1
    assert pytest_actions[0]["selectors"] == ["tests/test_local_validation_harness.py"]


def test_changed_file_override_cannot_bypass_real_validation() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/local_validation.py",
            "pre-push",
            "--changed-file",
            "docs/only.md",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "--changed-file is test/planning-only and requires --plan" in result.stderr


def test_timing_summary_reports_each_step_total_and_status(capsys) -> None:
    module = _local_validation_module()

    module._print_timing_summary(
        [
            ("ruff", 1.25, "PASS"),
            ("pytest[context-retrieval]", 12.5, "FAIL"),
        ],
        14.0,
        mode="pre-push",
    )

    output = capsys.readouterr().out
    assert "Local validation timing summary" in output
    assert "mode: pre-push" in output
    assert "ruff" in output and "1.25s" in output and "PASS" in output
    assert "pytest[context-retrieval]" in output
    assert "12.50s" in output and "FAIL" in output
    assert "TOTAL" in output and "14.00s" in output


def test_normal_pytest_actions_emit_slowest_test_durations(monkeypatch) -> None:
    module = _local_validation_module()
    recorded: list[list[str]] = []

    def fake_run(argv, *, cwd, check):
        recorded.append(list(argv))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    module._run_action(
        {
            "type": "pytest",
            "selectors": ["tests/test_local_validation_harness.py"],
            "shards": [],
            "workers": None,
            "coverage": False,
            "profile": False,
        }
    )

    assert recorded
    argv = recorded[0]
    assert "--durations=10" in argv
    assert "--durations-min=1.0" in argv
