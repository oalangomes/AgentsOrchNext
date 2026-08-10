from __future__ import annotations

from pathlib import Path

from agentsorch.configuration import load_config


def test_bootstrap_has_one_execution_backend_and_no_delivery_executor_catalog(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert list(config.coders) == ["codex"]
    assert config.coders["codex"].adapter == "codex-cli"
    assert not hasattr(config, "scripts")
    assert not hasattr(config, "gates")
    assert not hasattr(config, "providers")
    assert not hasattr(config, "repositories")
