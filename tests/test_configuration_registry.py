from __future__ import annotations

import json
from pathlib import Path

from agentsorch.configuration import load_config


def test_builtin_configuration_contains_no_agent_or_flow_catalog(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert not hasattr(config, "agents")
    assert not hasattr(config, "flows")
    assert set(config.context_profiles) == {"developer"}
    assert set(config.coders) == {"codex", "github-copilot"}
    assert config.default_profile == "developer"
    assert config.default_executor == "codex"


def test_repository_can_override_profile_and_executor_without_agents(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps(
            {
                "context_profiles": {
                    "review": {
                        "collectors": ["demand"],
                        "limits": {"max_items": 5, "max_input_tokens": 1000},
                    }
                },
                "executors": {
                    "local": {"adapter": "codex-cli", "command": "codex"}
                },
                "default_profile": "review",
                "default_executor": "local",
            }
        ),
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    assert config.default_profile == "review"
    assert config.default_executor == "local"
    assert "review" in config.context_profiles
    assert not hasattr(config, "agents")


def test_repository_can_select_github_copilot_without_agent_configuration(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        "default_executor: github-copilot\n",
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    assert config.default_executor == "github-copilot"
    assert config.coders["github-copilot"].adapter == "github-copilot-cli"
    assert not hasattr(config, "agents")
