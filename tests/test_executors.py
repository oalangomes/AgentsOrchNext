from __future__ import annotations

from pathlib import Path

from agentsorch.configuration import load_config


def test_bootstrap_has_only_coder_executors_and_no_delivery_executor_catalog(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert set(config.coders) == {"codex", "github-copilot"}
    assert config.coders["codex"].adapter == "codex-cli"
    assert config.coders["github-copilot"].adapter == "github-copilot-cli"
    assert not hasattr(config, "scripts")
    assert not hasattr(config, "gates")
    assert not hasattr(config, "providers")
    assert not hasattr(config, "repositories")
