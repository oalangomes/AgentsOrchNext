"""Configuration discovery and proposal support kept outside source-of-truth config."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from agentsorch.execution.adapters import CoderAdapter
from agentsorch.models import CoderDefinition, PlanStep


class AdvisorError(ValueError):
    pass


@dataclass(frozen=True)
class ConfigurationProposal:
    generated_by: str
    rationale: tuple[str, ...]
    config_patch: dict[str, object]

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "kind": "agentsorch-configuration-proposal",
            "generated_by": self.generated_by,
            "rationale": list(self.rationale),
            "config_patch": self.config_patch,
        }


class RuleBasedConfigurationAdvisor:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def propose(self, request: str = "") -> ConfigurationProposal:
        stack, commands, paths = self._detect_stack()
        scripts = {
            name: {"command": command, "source": "repo", "read_only": True}
            for name, command in commands.items()
        }
        patch: dict[str, object] = {
            "scripts": scripts,
            "gates": {
                "quality": {"mode": "all", "scripts": list(scripts)},
            },
            "context_profiles": {
                "developer": {
                    "allowed_write_paths": paths,
                }
            },
        }
        rationale = [f"Detected primary stack: {stack}."]
        if request:
            rationale.append(f"Proposal scoped to request: {request}")
        return ConfigurationProposal(
            generated_by="rules",
            rationale=tuple(rationale),
            config_patch=patch,
        )

    def _detect_stack(self) -> tuple[str, dict[str, list[str]], list[str]]:
        if (self.workspace / "pyproject.toml").is_file():
            return (
                "python",
                {
                    "test": ["python3", "-m", "pytest", "-q"],
                    "lint": ["python3", "-m", "ruff", "check", "."],
                    "typecheck": ["python3", "-m", "mypy", "src", "tests"],
                },
                ["src/**", "tests/**", "docs/**", "pyproject.toml"],
            )
        if (self.workspace / "package.json").is_file():
            return (
                "node",
                {
                    "test": ["npm", "test", "--", "--runInBand"],
                    "lint": ["npm", "run", "lint"],
                },
                ["src/**", "test/**", "tests/**", "docs/**", "package.json"],
            )
        if (self.workspace / "go.mod").is_file():
            return (
                "go",
                {"test": ["go", "test", "./..."], "lint": ["go", "vet", "./..."]},
                ["**/*.go", "docs/**", "go.mod", "go.sum"],
            )
        return "unknown", {}, ["src/**", "tests/**", "docs/**"]


class CoderConfigurationAdvisor:
    def __init__(
        self,
        *,
        workspace: Path,
        coder: CoderDefinition,
        adapter: CoderAdapter,
        model: str | None = None,
        reasoning_effort: str | None = "low",
        timeout_seconds: int = 120,
    ) -> None:
        self.workspace = workspace.resolve()
        self.coder = coder
        self.adapter = adapter
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds

    def propose(self, request: str = "") -> ConfigurationProposal:
        baseline = RuleBasedConfigurationAdvisor(self.workspace).propose(request)
        prompt = (
            "You are the AgentsOrch configuration advisor. Review the deterministic proposal "
            "and repository metadata without modifying files. Return exactly one JSON object "
            "with keys rationale (array of strings) and config_patch (object). Only use these "
            "top-level config sections: scripts, gates, context_profiles, flows, policies. "
            "Commands must be arrays without shell operators.\n\n"
            f"Request: {request or 'configure this repository'}\n"
            f"Baseline:\n{yaml.safe_dump(baseline.to_mapping(), sort_keys=False)}"
        )
        step = PlanStep(
            id="configuration-advisor",
            agent="configuration-advisor",
            context_profile="configuration",
            coder=self.coder.id,
            needs=(),
            model=self.model or self.coder.default_model,
            reasoning_effort=self.reasoning_effort,
            max_context_tokens=8_000,
            sandbox="read-only",
            timeout_seconds=self.timeout_seconds,
        )
        invocation = self.adapter.build_invocation(
            self.coder,
            step,
            prompt=prompt,
            workspace=self.workspace,
            expected_outputs=("rationale", "config_patch"),
        )
        result = self.adapter.run(invocation)
        if result.status != "succeeded":
            raise AdvisorError(result.stderr.strip() or "configuration advisor failed")
        payload = _json_object(result.final_message)
        patch = payload.get("config_patch")
        if not isinstance(patch, dict):
            raise AdvisorError("configuration advisor returned invalid config_patch")
        normalized = {str(key): value for key, value in patch.items()}
        allowed = {"scripts", "gates", "context_profiles", "flows", "policies"}
        unexpected = sorted(set(normalized) - allowed)
        if unexpected:
            raise AdvisorError(f"configuration advisor proposed unsupported sections: {unexpected}")
        _validate_commands(normalized)
        raw_rationale = payload.get("rationale", [])
        rationale = (
            tuple(str(item) for item in raw_rationale)
            if isinstance(raw_rationale, list)
            else (str(raw_rationale),)
        )
        return ConfigurationProposal(
            generated_by=f"coder:{self.coder.id}",
            rationale=rationale,
            config_patch=normalized,
        )


def apply_configuration_proposal(config_path: Path, proposal_path: Path) -> None:
    proposal = _yaml_mapping(proposal_path)
    patch = proposal.get("config_patch")
    if proposal.get("kind") != "agentsorch-configuration-proposal" or not isinstance(patch, dict):
        raise AdvisorError("invalid AgentsOrch configuration proposal")
    current = _yaml_mapping(config_path) if config_path.is_file() else {}
    merged = _deep_merge(current, {str(key): value for key, value in patch.items()})
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(yaml.safe_dump(merged, sort_keys=False), encoding="utf-8")


def _json_object(value: str) -> dict[str, object]:
    stripped = value.strip()
    if stripped.startswith("```"):
        stripped = stripped.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise AdvisorError("configuration advisor did not return JSON") from exc
    if not isinstance(parsed, dict):
        raise AdvisorError("configuration advisor response must be an object")
    return {str(key): item for key, item in parsed.items()}


def _validate_commands(config: dict[str, object]) -> None:
    scripts = config.get("scripts", {})
    if not isinstance(scripts, dict):
        return
    forbidden = {"&&", "||", ";", "|", ">", "<"}
    for script_id, raw in scripts.items():
        if not isinstance(raw, dict):
            raise AdvisorError(f"script {script_id!r} must be a mapping")
        command = raw.get("command")
        if not isinstance(command, list) or not command:
            raise AdvisorError(f"script {script_id!r} command must be a non-empty array")
        if any(str(part) in forbidden for part in command):
            raise AdvisorError(f"script {script_id!r} contains a shell operator")


def _yaml_mapping(path: Path) -> dict[str, object]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise AdvisorError(f"{path} must contain a YAML mapping")
    return {str(key): value for key, value in raw.items()}


def _deep_merge(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    result = dict(base)
    for key, value in override.items():
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = _deep_merge(
                {str(item_key): item for item_key, item in current.items()},
                {str(item_key): item for item_key, item in value.items()},
            )
        else:
            result[key] = value
    return result
