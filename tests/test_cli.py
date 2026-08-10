from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from agentsorch.cli import main


def test_plan_outputs_demand_and_plan_json(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        ["--workspace", str(tmp_path), "plan", "add payment tests"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["demand"]["goal"] == "add payment tests"
    assert payload["plan"]["steps"][0]["profile"] == "developer"
    assert payload["plan"]["steps"][0]["executor"] == "codex"
    assert "agent" not in payload["plan"]["steps"][0]


def test_context_build_outputs_json_without_agent(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("demo", encoding="utf-8")
    result = CliRunner().invoke(
        main,
        ["--workspace", str(tmp_path), "context", "build", "inspect repository"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["profile"] == "developer"
    assert "agent" not in payload


def test_init_creates_only_minimal_repo_config(tmp_path: Path) -> None:
    result = CliRunner().invoke(main, ["--workspace", str(tmp_path), "init"])

    assert result.exit_code == 0, result.output
    config = (tmp_path / ".agentsorch/config.yaml").read_text(encoding="utf-8")
    assert "default_profile: developer" in config
    assert "default_executor: codex" in config
    assert "agents:" not in config
    assert "flows:" not in config
