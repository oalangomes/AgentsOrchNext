from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.execution.adapters import (
    CoderAdapterError,
    CoderResult,
    LifecycleProcessOptions,
    OpenCodeCliAdapter,
    _normalize_opencode,
)
from agentsorch.execution.lifecycle_process import ProcessBackedLifecycleExecutor
from agentsorch.lifecycle import ArtifactContract, ExecutionContextEnvelope
from agentsorch.models import CoderDefinition


def _definition() -> CoderDefinition:
    return CoderDefinition(id="opencode", adapter="opencode-cli", command="opencode")


def _envelope(*, mutable: bool = False, shell: bool = False) -> ExecutionContextEnvelope:
    common = {
        "execution_id": "execution-opencode",
        "demand_id": "demand-opencode",
        "lifecycle_instance_id": "lifecycle-opencode",
        "stage_instance_id": "stage-opencode",
        "run_id": "run-opencode",
        "base_state_version": 1,
        "base_state_checksum": "sha256:state",
        "objective": "Perform governed work",
        "capability_grants": ("artifact-authoring",),
        "expected_artifact_contracts": (ArtifactContract(id="report", version=1),),
        "role_profile_ref": "developer",
        "role_profile_version": 2,
        "context_view_ref": "context-view",
        "context_view_checksum": "sha256:context-view",
        "effective_discovery": "restricted" if mutable else "guided",
        "effective_permissions": {
            "workspace_read": True,
            "workspace_write": mutable,
            "shell": shell,
            "network": False,
            "direct_web_tools": False,
            "external_directories": False,
            "plugins": False,
            "mcp": False,
            "persistent_sessions": False,
            "subagents": False,
        },
    }
    if mutable:
        common.update(
            scope_ref="unit-a",
            source_ref="source",
            workspace_ref="workspace",
            base_revision="abc123",
            read_scope=("src/unit-a/**",),
            write_scope=("src/unit-a/**",),
            isolation_ref="staging",
        )
    return ExecutionContextEnvelope.create(**common)


def _options(tmp_path: Path, *, sandbox: str = "read-only", environment=None) -> LifecycleProcessOptions:
    return LifecycleProcessOptions(
        model="test/provider-model",
        reasoning_effort=None,
        sandbox=sandbox,
        timeout_seconds=30,
        environment=environment or {"TEST_PROVIDER_KEY": "redacted"},
        result_schema_path=(tmp_path / "result.schema.json").resolve(),
    )


def _certify(monkeypatch: pytest.MonkeyPatch, adapter: OpenCodeCliAdapter) -> None:
    monkeypatch.setattr(
        adapter,
        "doctor",
        lambda definition: {
            "executor": definition.id,
            "available": True,
            "version": "1.18.35",
            "installed_version": "1.18.35",
            "governed_execution_supported": True,
            "project_configuration_isolated": True,
        },
    )


def test_opencode_is_builtin_but_not_default(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)

    assert config.coders["opencode"].adapter == "opencode-cli"
    assert config.coders["opencode"].command == "opencode"
    assert config.default_executor != "opencode"


def test_opencode_doctor_separates_installation_from_certification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    monkeypatch.setattr(
        "agentsorch.execution.adapters._doctor",
        lambda definition: {
            "executor": definition.id,
            "adapter": definition.adapter,
            "command": definition.command,
            "available": True,
            "version": "opencode 1.18.35",
        },
    )

    report = adapter.doctor(_definition())

    assert report["available"] is True
    assert report["installed_version"] == "1.18.35"
    assert report["governed_execution_supported"] is True
    assert report["project_configuration_isolated"] is True
    assert report["safe_prompt_transport"] == "stdin"


def test_opencode_doctor_fails_closed_for_uncertified_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    monkeypatch.setattr(
        "agentsorch.execution.adapters._doctor",
        lambda definition: {
            "executor": definition.id,
            "adapter": definition.adapter,
            "command": definition.command,
            "available": True,
            "version": "1.18.34",
        },
    )

    report = adapter.doctor(_definition())

    assert report["available"] is True
    assert report["governed_execution_supported"] is False
    assert report["reason"] == "uncertified_opencode_version"


def test_read_only_invocation_uses_stdin_isolated_config_and_default_deny(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    _certify(monkeypatch, adapter)
    prompt = "governed prompt"

    invocation = adapter.build_lifecycle_invocation(
        _definition(),
        _envelope(),
        prompt=prompt,
        workspace=tmp_path,
        options=_options(tmp_path),
    )

    assert invocation.stdin == prompt
    assert prompt not in invocation.argv
    assert invocation.argv[:4] == ("opencode", "--pure", "run", "--format")
    assert "json" in invocation.argv
    assert "--dir" in invocation.argv
    assert invocation.inherit_ambient_environment is False
    assert invocation.environment["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert invocation.environment["OPENCODE_DISABLE_CLAUDE_CODE"] == "1"
    assert invocation.environment["OPENCODE_DISABLE_DEFAULT_PLUGINS"] == "1"
    permissions = json.loads(invocation.environment["OPENCODE_PERMISSION"])
    assert permissions["*"] == "deny"
    assert permissions["read"] == "allow"
    assert permissions["glob"] == "allow"
    assert permissions["grep"] == "allow"
    assert permissions["edit"] == "deny"
    assert permissions["bash"] == "deny"
    assert permissions["webfetch"] == "deny"
    assert permissions["websearch"] == "deny"
    assert permissions["task"] == "deny"
    assert permissions["skill"] == "deny"
    assert permissions["external_directory"] == "deny"
    assert invocation.environment["TEST_PROVIDER_KEY"] == "redacted"
    assert Path(invocation.environment["HOME"]).is_relative_to(tmp_path)


def test_mutable_invocation_allows_edit_but_not_shell_or_external_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    _certify(monkeypatch, adapter)

    invocation = adapter.build_lifecycle_invocation(
        _definition(),
        _envelope(mutable=True),
        prompt="implement",
        workspace=tmp_path,
        options=_options(tmp_path, sandbox="workspace-write"),
    )

    permissions = json.loads(invocation.environment["OPENCODE_PERMISSION"])
    assert permissions["read"] == "allow"
    assert permissions["edit"] == "allow"
    assert permissions["bash"] == "deny"
    assert permissions["webfetch"] == "deny"
    assert permissions["task"] == "deny"


def test_opencode_fails_closed_for_shell_grant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    _certify(monkeypatch, adapter)

    with pytest.raises(CoderAdapterError, match="lifecycle_permission_grant_not_supported"):
        adapter.build_lifecycle_invocation(
            _definition(),
            _envelope(shell=True),
            prompt="inspect",
            workspace=tmp_path,
            options=_options(tmp_path),
        )


def test_opencode_rejects_caller_owned_configuration_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    _certify(monkeypatch, adapter)

    with pytest.raises(CoderAdapterError, match="opencode_reserved_environment_not_allowed"):
        adapter.build_lifecycle_invocation(
            _definition(),
            _envelope(),
            prompt="inspect",
            workspace=tmp_path,
            options=_options(tmp_path, environment={"OPENCODE_PERMISSION": "{}"}),
        )


def test_opencode_jsonl_normalizer_uses_final_text_and_ignores_reasoning() -> None:
    stdout = "\n".join(
        (
            json.dumps({"type": "step_start", "sessionID": "s", "part": {"type": "step-start"}}),
            json.dumps({"type": "reasoning", "sessionID": "s", "part": {"text": "secret"}}),
            json.dumps({"type": "text", "sessionID": "s", "part": {"type": "text", "text": "partial"}}),
            json.dumps({"type": "text", "sessionID": "s", "part": {"type": "text", "text": "{\"status\":\"succeeded\"}"}}),
            json.dumps({"type": "step_finish", "sessionID": "s", "part": {"type": "step-finish"}}),
        )
    )

    result = _normalize_opencode(0, stdout, "")

    assert result.status == "succeeded"
    assert result.final_message == '{"status":"succeeded"}'
    assert "secret" not in result.final_message


def test_process_executor_accepts_declared_opencode_isolation_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = OpenCodeCliAdapter()
    _certify(monkeypatch, adapter)
    monkeypatch.setattr(
        adapter,
        "run",
        lambda invocation: CoderResult(
            status="succeeded",
            returncode=0,
            stdout="",
            stderr="",
            final_message=json.dumps(
                {
                    "status": "succeeded",
                    "summary": "governed opencode result",
                    "outputs": {"artifacts": []},
                }
            ),
        ),
    )
    executor = ProcessBackedLifecycleExecutor(
        definition=_definition(),
        adapter=adapter,
        workspace=tmp_path.resolve(),
        options=LifecycleProcessOptions(
            model="test/provider-model",
            reasoning_effort=None,
            sandbox="read-only",
            timeout_seconds=30,
            environment={"TEST_PROVIDER_KEY": "redacted"},
        ),
    )

    result = executor.execute(_envelope())

    assert result.status == "succeeded"
    assert result.summary == "governed opencode result"
    assert result.outputs["artifacts"] == []
