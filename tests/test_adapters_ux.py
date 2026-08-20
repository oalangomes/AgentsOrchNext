from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.execution.adapters import (
    CoderAdapterError,
    CodexCliAdapter,
    GitHubCopilotCliAdapter,
    get_coder_adapter,
)
from agentsorch.configuration import load_config
from agentsorch.models import PlanStep


def test_bootstrap_adapters_are_executor_only(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert isinstance(get_coder_adapter(config.coders["codex"].adapter), CodexCliAdapter)
    assert isinstance(
        get_coder_adapter(config.coders["github-copilot"].adapter),
        GitHubCopilotCliAdapter,
    )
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
        max_context_tokens=1000,
        sandbox="read-only",
        timeout_seconds=30,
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


def test_github_copilot_uses_stdin_and_bounded_write_permissions(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["github-copilot"]
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="github-copilot",
        max_context_tokens=1000,
        sandbox="workspace-write",
        timeout_seconds=30,
        reasoning_effort=None,
    )

    invocation = get_coder_adapter(definition.adapter).build_invocation(
        definition,
        step,
        prompt="projected context",
        workspace=tmp_path,
    )

    assert invocation.executor == "github-copilot"
    assert invocation.argv[0] == "copilot"
    assert invocation.stdin == "projected context"
    assert "--allow-tool=read,write,shell" in invocation.argv
    assert "--allow-all" not in invocation.argv
    assert "--no-ask-user" in invocation.argv
    assert not any(argument.startswith("--effort=") for argument in invocation.argv)


def test_github_copilot_read_only_does_not_grant_write_or_shell(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["github-copilot"]
    step = PlanStep(
        id="execute",
        objective="inspect",
        profile="developer",
        executor="github-copilot",
        max_context_tokens=1000,
        sandbox="read-only",
        timeout_seconds=30,
    )

    invocation = get_coder_adapter(definition.adapter).build_invocation(
        definition,
        step,
        prompt="projected context",
        workspace=tmp_path,
    )

    assert "--allow-tool=read" in invocation.argv
    assert all("write" not in argument for argument in invocation.argv)
    assert all("shell" not in argument for argument in invocation.argv)


@pytest.mark.parametrize("reasoning_effort", ("low", "medium", "high", "xhigh", "max"))
def test_github_copilot_forwards_reasoning_effort_verbatim(
    tmp_path: Path,
    reasoning_effort: str,
) -> None:
    config = load_config(tmp_path, include_global=False)
    definition = config.coders["github-copilot"]
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="github-copilot",
        max_context_tokens=1000,
        sandbox="workspace-write",
        timeout_seconds=30,
        reasoning_effort=reasoning_effort,
    )

    invocation = get_coder_adapter(definition.adapter).build_invocation(
        definition,
        step,
        prompt="projected context",
        workspace=tmp_path,
    )

    effort_arguments = [
        argument for argument in invocation.argv if argument.startswith("--effort=")
    ]
    assert effort_arguments == [f"--effort={reasoning_effort}"]
