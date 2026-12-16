from __future__ import annotations

from pathlib import Path

from agentsorch.configuration import load_config


def test_bootstrap_has_only_coder_executors_and_no_delivery_executor_catalog(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert set(config.coders) == {"codex", "github-copilot", "opencode"}
    assert config.coders["codex"].adapter == "codex-cli"
    assert config.coders["github-copilot"].adapter == "github-copilot-cli"
    assert config.coders["opencode"].adapter == "opencode-cli"
    assert not hasattr(config, "scripts")
    assert not hasattr(config, "gates")
    assert not hasattr(config, "providers")
    assert not hasattr(config, "repositories")


def test_github_copilot_builtin_allows_reasoning_effort_without_default(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["github-copilot"]

    assert definition.defaults == {
        "max_context_tokens": 24000,
        "sandbox": "workspace-write",
        "timeout_seconds": 900,
    }
    assert definition.allowed_options["reasoning_effort"] == (
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    )
    assert definition.allowed_options["sandbox"] == ("read-only", "workspace-write")

    for level in ("low", "medium", "high", "xhigh", "max"):
        definition.validate_option("reasoning_effort", level)
