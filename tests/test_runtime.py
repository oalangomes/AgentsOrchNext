from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.registry import LocalRegistry
from agentsorch.runtime import Runtime


def test_runtime_executes_coder_gate_handoff_and_audit(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_coder = bin_dir / "fake-coder"
    fake_coder.write_text(
        "#!/bin/sh\nmkdir -p tests\nprintf 'generated\\n' > tests/generated.txt\n"
        "printf 'implemented test coverage\\n'\n",
        encoding="utf-8",
    )
    fake_coder.chmod(0o755)
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / ".gitignore").write_text("runs/\n", encoding="utf-8")
    (config_dir / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "coders": {
                    "codex": {
                        "adapter": "generic-cli",
                        "command": str(fake_coder),
                    }
                },
                "flows": {
                    "test_coverage": {
                        "steps": [
                            {
                                "id": "implementation",
                                "agent": "engineering-delivery",
                                "context_profile": "developer",
                                "coder": "codex",
                                "gates": ["focused_tests"],
                            },
                            {
                                "id": "qa",
                                "agent": "qa-spec",
                                "context_profile": "qa",
                                "needs": ["implementation"],
                                "handoff": ["files_changed", "tests_run"],
                            },
                        ]
                    }
                },
                "scripts": {
                    "focused_tests": {
                        "command": [
                            "python3",
                            "-c",
                            "from pathlib import Path; assert Path('tests/generated.txt').is_file()",
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    context_builder = ContextBuilder(
        workspace=tmp_path,
        profiles=config.context_profiles,
        scripts=config.scripts,
    )
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
    )
    plan = planner.plan(UserRequest(text="cobrir testes", intent="tests"))

    result = Runtime(
        workspace=tmp_path,
        config=config,
        registry=registry,
        context_builder=context_builder,
    ).execute(plan, confirmed=True)

    assert result.status == "succeeded"
    assert result.steps[0].outputs["files_changed"] == ["tests/generated.txt"]
    assert result.steps[0].gates[0].status == "passed"
    assert result.steps[1].status == "succeeded"
    assert (result.run_directory / "events.jsonl").is_file()
    assert (result.run_directory / "context" / "qa.yaml").is_file()
    assert "run.finished" in (result.run_directory / "events.jsonl").read_text()


def _initialize_git_repository(path: Path) -> None:
    (path / "README.md").write_text("test repository\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "AgentsOrch Test",
            "GIT_AUTHOR_EMAIL": "agentsorch@example.test",
            "GIT_COMMITTER_NAME": "AgentsOrch Test",
            "GIT_COMMITTER_EMAIL": "agentsorch@example.test",
        }
    )
    subprocess.run(["git", "init", "-q"], cwd=path, check=True, env=env)
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True, env=env)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=path, check=True, env=env)
