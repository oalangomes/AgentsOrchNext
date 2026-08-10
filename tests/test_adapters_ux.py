from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.adapters import CoderAdapterError, CodexCliAdapter, get_coder_adapter
from agentsorch.configuration import load_config
from agentsorch.models import PlanStep


def test_codex_is_the_only_bootstrap_adapter(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["codex"]
    adapter = get_coder_adapter(definition.adapter)

    assert isinstance(adapter, CodexCliAdapter)
    with pytest.raises(CoderAdapterError, match="executor_adapter_not_supported"):
        get_coder_adapter("claude-cli")


def test_codex_invocation_is_built_from_executor_step_not_agent(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["codex"]
    step = PlanStep(
        id="execute",
        objective="inspect",
        profile="developer",
        executor="codex",
        sandbox="read-only",
    )

    invocation = get_coder_adapter(definition.adapter).build_invocation(
        definition,
        step,
        prompt="context",
        workspace=tmp_path,
    )

    assert invocation.executor == "codex"
    assert invocation.argv[0] == "codex"
    assert "read-only" in invocation.argv
