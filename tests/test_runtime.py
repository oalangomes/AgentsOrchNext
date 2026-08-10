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
    assert result.steps[1].outputs["acceptance_status"] == "passed"
    assert (result.run_directory / "events.jsonl").is_file()
    assert (result.run_directory / "context" / "qa.yaml").is_file()
    qa_context = (result.run_directory / "context" / "qa.yaml").read_text(encoding="utf-8")
    assert "gate_results:" in qa_context
    assert "generated.txt" in qa_context
    assert "run.finished" in (result.run_directory / "events.jsonl").read_text()


def test_builtin_functional_agent_builds_acceptance_matrix(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    (tmp_path / "README.md").write_text(
        """# Contract

1. Valid input returns a result.
2. Invalid input must return false without exception.
3. Values expire at the TTL limit.
""",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "requirements"],
        cwd=tmp_path,
        check=True,
        env=_git_env(),
    )
    _write_config(
        tmp_path,
        {
            "flows": {
                "requirements": {
                    "trigger": {"intents": ["requirements"]},
                    "steps": [
                        {
                            "id": "functional",
                            "agent": "functional-analyst",
                            "context_profile": "functional",
                        }
                    ],
                }
            }
        },
    )

    runtime, planner = _runtime(tmp_path)
    plan = planner.plan(
        UserRequest(text="Validate every acceptance criterion in README.md", intent="requirements")
    )
    result = runtime.execute(plan, confirmed=True)

    assert result.status == "succeeded"
    criteria = result.steps[0].outputs["acceptance_criteria"]
    assert isinstance(criteria, list)
    assert [item["id"] for item in criteria] == ["AC-1", "AC-2", "AC-3"]
    assert "malformed text" in " ".join(criteria[1]["scenarios"])
    assert "at, and above" in " ".join(criteria[2]["scenarios"])


def test_runtime_blocks_missing_required_outputs_and_handoff(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    coder = tmp_path / "incomplete-coder"
    coder.write_text(
        "#!/bin/sh\nprintf '%s\\n' "
        "'{\"summary\":\"incomplete\",\"outputs\":{\"acceptance_criteria\":[]}}'\n",
        encoding="utf-8",
    )
    coder.chmod(0o755)
    _write_config(
        tmp_path,
        {
            "agents": [
                {
                    "id": "incomplete-functional",
                    "type": "functional",
                    "source_type": "builtin",
                    "source_ref": "builtin://incomplete-functional",
                    "capabilities": ["requirement-analysis"],
                    "accepts_context_profiles": ["functional"],
                    "produces": ["functional_notes", "acceptance_criteria"],
                    "compatible_coders": ["codex"],
                }
            ],
            "coders": {"codex": {"adapter": "generic-cli", "command": str(coder)}},
            "flows": {
                "incomplete": {
                    "trigger": {"intents": ["incomplete"]},
                    "steps": [
                        {
                            "id": "functional",
                            "agent": "incomplete-functional",
                            "context_profile": "functional",
                            "coder": "codex",
                        },
                        {
                            "id": "implementation",
                            "agent": "engineering-delivery",
                            "context_profile": "developer",
                            "coder": "codex",
                            "needs": ["functional"],
                            "handoff": [
                                "acceptance_criteria",
                                "functional_notes",
                                "traceability",
                            ],
                        },
                    ],
                }
            },
        },
    )

    runtime, planner = _runtime(tmp_path)
    plan = planner.plan(UserRequest(text="analyze", intent="incomplete"))
    result = runtime.execute(plan, confirmed=True)

    assert result.status == "failed"
    assert result.steps[0].status == "failed"
    assert result.steps[0].error == (
        "missing required outputs: acceptance_criteria, assumptions, functional_notes, "
        "traceability"
    )
    assert result.steps[1].status == "blocked"


def test_deterministic_qa_blocks_when_verification_evidence_is_missing(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    coder = tmp_path / "implementation-coder"
    coder.write_text(
        "#!/bin/sh\nprintf '%s\\n' "
        "'{\"summary\":\"done\",\"outputs\":{\"files_changed\":[],"
        "\"tests_run\":[],\"residual_risks\":[]}}'\n",
        encoding="utf-8",
    )
    coder.chmod(0o755)
    _write_config(
        tmp_path,
        {
            "coders": {"codex": {"adapter": "generic-cli", "command": str(coder)}},
            "flows": {
                "unverified": {
                    "trigger": {"intents": ["unverified"]},
                    "steps": [
                        {
                            "id": "implementation",
                            "agent": "engineering-delivery",
                            "context_profile": "developer",
                            "coder": "codex",
                        },
                        {
                            "id": "qa",
                            "agent": "qa-spec",
                            "context_profile": "qa",
                            "needs": ["implementation"],
                            "handoff": ["files_changed", "tests_run", "residual_risks"],
                        },
                    ],
                }
            },
        },
    )

    runtime, planner = _runtime(tmp_path)
    plan = planner.plan(
        UserRequest(text="implement safely", intent="unverified"), sandbox="read-only"
    )
    result = runtime.execute(plan, confirmed=True)

    assert result.status == "failed"
    assert result.steps[0].status == "succeeded"
    assert result.steps[1].status == "failed"
    assert result.steps[1].outputs["acceptance_status"] == "failed"
    assert result.steps[1].outputs["release_risk"] == "high"
    assert result.steps[1].error == "QA did not approve the acceptance criteria"


def _initialize_git_repository(path: Path) -> None:
    (path / "README.md").write_text("test repository\n", encoding="utf-8")
    env = _git_env()
    subprocess.run(["git", "init", "-q"], cwd=path, check=True, env=env)
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True, env=env)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=path, check=True, env=env)


def _runtime(tmp_path: Path) -> tuple[Runtime, Planner]:
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
    )
    runtime = Runtime(
        workspace=tmp_path,
        config=config,
        registry=registry,
        context_builder=ContextBuilder(
            workspace=tmp_path,
            profiles=config.context_profiles,
            scripts=config.scripts,
        ),
    )
    return runtime, planner


def _write_config(path: Path, payload: dict[str, object]) -> None:
    directory = path / ".agentsorch"
    directory.mkdir(exist_ok=True)
    (directory / "config.yaml").write_text(
        yaml.safe_dump(payload, sort_keys=False), encoding="utf-8"
    )


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "AgentsOrch Test",
            "GIT_AUTHOR_EMAIL": "agentsorch@example.test",
            "GIT_COMMITTER_NAME": "AgentsOrch Test",
            "GIT_COMMITTER_EMAIL": "agentsorch@example.test",
        }
    )
    return env
