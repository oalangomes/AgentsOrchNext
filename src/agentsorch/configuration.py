"""Layered configuration loading for builtin, user, and repository settings."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from agentsorch.models import (
    AgentDefinition,
    CoderDefinition,
    ContextProfileDefinition,
    FlowDefinition,
    GateDefinition,
    PolicyDefinition,
    RepositoryDefinition,
    ScriptDefinition,
)
from agentsorch.schemas import validate_configuration

_CONFIG_FILES = {
    "agents.yaml": "agents",
    "coders.yaml": "coders",
    "context-profiles.yaml": "context_profiles",
    "context.yaml": "context",
    "flows.yaml": "flows",
    "gates.yaml": "gates",
    "policies.yaml": "policies",
    "planning.yaml": "planning",
    "providers.yaml": "providers",
    "repositories.yaml": "repositories",
    "scripts.yaml": "scripts",
    "knowledge.yaml": "knowledge",
}

BUILTIN_CONFIG: dict[str, object] = {
    "agents": [
        {
            "id": "functional-analyst",
            "type": "functional",
            "source_type": "builtin",
            "source_ref": "builtin://functional-analyst",
            "capabilities": ["requirement-analysis"],
            "accepts_context_profiles": ["functional"],
            "produces": ["functional_notes", "acceptance_criteria"],
        },
        {
            "id": "engineering-delivery",
            "type": "developer",
            "source_type": "builtin",
            "source_ref": "builtin://engineering-delivery",
            "capabilities": ["implementation", "test-coverage"],
            "accepts_context_profiles": ["developer"],
            "produces": ["files_changed", "tests_run", "residual_risks"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
        {
            "id": "qa-spec",
            "type": "qa",
            "source_type": "builtin",
            "source_ref": "builtin://qa-spec",
            "capabilities": ["verification"],
            "accepts_context_profiles": ["qa"],
            "produces": ["verification_notes", "release_risk", "acceptance_status"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
        {
            "id": "security-review",
            "type": "security",
            "source_type": "builtin",
            "source_ref": "builtin://security-review",
            "capabilities": ["security-review", "trust-boundary-analysis"],
            "accepts_context_profiles": ["security"],
            "produces": ["security_findings", "residual_risks"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
        {
            "id": "configuration-advisor",
            "type": "configuration",
            "source_type": "builtin",
            "source_ref": "builtin://configuration-advisor",
            "capabilities": ["configuration-discovery", "configuration-proposal"],
            "accepts_context_profiles": ["configuration"],
            "produces": ["configuration_proposal", "assumptions"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
        {
            "id": "functional-planner",
            "type": "planning",
            "source_type": "builtin",
            "source_ref": "builtin://functional-planner",
            "capabilities": ["flow-decomposition", "requirements-planning"],
            "accepts_context_profiles": ["planning"],
            "produces": ["flow_proposal", "rationale"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
        {
            "id": "architecture-planner",
            "type": "planning",
            "source_type": "builtin",
            "source_ref": "builtin://architecture-planner",
            "capabilities": ["flow-decomposition", "risk-analysis"],
            "accepts_context_profiles": ["planning"],
            "produces": ["flow_proposal", "rationale"],
            "compatible_coders": ["codex", "claude", "gemini"],
        },
    ],
    "coders": {
        "codex": {
            "adapter": "codex-cli",
            "command": "codex",
            "defaults": {
                "reasoning_effort": "medium",
                "max_context_tokens": 24_000,
                "sandbox": "workspace-write",
                "timeout_seconds": 900,
            },
            "allowed_options": {
                "reasoning_effort": ["low", "medium", "high"],
                "sandbox": ["read-only", "workspace-write"],
            },
        },
        "claude": {
            "adapter": "claude-cli",
            "command": "claude",
            "defaults": {
                "max_context_tokens": 24000,
                "sandbox": "workspace-write",
                "timeout_seconds": 900,
            },
            "allowed_options": {
                "sandbox": ["read-only", "workspace-write"],
            },
        },
        "gemini": {
            "adapter": "gemini-cli",
            "command": "gemini",
            "defaults": {
                "max_context_tokens": 24000,
                "sandbox": "workspace-write",
                "timeout_seconds": 900,
            },
            "allowed_options": {
                "sandbox": ["read-only", "workspace-write"],
            },
        },
    },
    "context_profiles": {
        "functional": {
            "target_agent_types": ["ux", "functional"],
            "collectors": [
                "request_summary",
                "docs_index",
                "business_rules",
                "target_files",
            ],
            "providers": ["local"],
            "knowledge_types": ["requirements", "business_rules", "work_items"],
            "expected_outputs": ["assumptions", "acceptance_criteria"],
            "limits": {"max_items": 30, "max_input_tokens": 16_000},
            "state_projection": {
                "include": ["business_rules", "decisions", "handoff", "requirements"]
            },
            "budget": {"demand": 1000, "rules": 7000, "decisions": 2500, "reserve": 1000},
            "priorities": {"business_rules": 100, "requirements": 90, "decisions": 80},
        },
        "architecture": {
            "target_agent_types": ["architecture"],
            "collectors": ["repo_summary", "docs_index", "dependency_manifest"],
            "providers": ["local"],
            "knowledge_types": ["architecture", "dependencies", "decisions"],
            "expected_outputs": ["architecture_notes", "risks"],
            "limits": {"max_items": 40, "max_input_tokens": 24_000},
            "state_projection": {
                "include": ["architecture", "dependencies", "decisions", "relationships"]
            },
            "budget": {"code": 8000, "architecture": 7000, "decisions": 3000, "reserve": 1500},
            "priorities": {"architecture": 100, "decisions": 90, "dependencies": 80},
        },
        "developer": {
            "target_agent_types": ["developer"],
            "collectors": [
                "repo_summary",
                "target_files",
                "command_inventory",
                "dependency_manifest",
                "git_state",
            ],
            "providers": ["local"],
            "knowledge_types": ["code", "tests", "work_items", "decisions"],
            "allowed_write_paths": ["src/**", "tests/**", "docs/**"],
            "expected_outputs": ["files_changed", "tests_run", "residual_risks"],
            "limits": {"max_items": 50, "max_input_tokens": 24_000},
            "state_projection": {
                "include": [
                    "relevant_files",
                    "symbols",
                    "business_rules",
                    "decisions",
                    "handoff",
                    "relevant_tests",
                    "code",
                    "tests",
                ]
            },
            "budget": {
                "instructions": 1500,
                "demand": 1000,
                "code": 12000,
                "tests": 4000,
                "decisions": 2000,
                "handoffs": 2000,
                "reserve": 1000,
            },
            "priorities": {"code": 100, "relevant_files": 100, "tests": 90, "decisions": 80},
        },
        "qa": {
            "target_agent_types": ["qa"],
            "collectors": [
                "request_summary",
                "execution_plan",
                "target_files",
                "changed_files",
                "changed_file_contents",
                "test_results",
                "gate_results",
            ],
            "providers": ["local"],
            "knowledge_types": ["tests", "requirements", "incidents"],
            "expected_outputs": ["verification_notes", "release_risk", "acceptance_status"],
            "limits": {"max_items": 40, "max_input_tokens": 16_000},
            "state_projection": {
                "include": ["requirements", "business_rules", "handoff", "relevant_tests", "tests"]
            },
            "budget": {"tests": 7000, "handoffs": 3500, "rules": 2500, "reserve": 1000},
            "priorities": {"tests": 100, "handoff": 90, "requirements": 80},
        },
        "security": {
            "target_agent_types": ["security"],
            "collectors": ["execution_plan", "changed_files", "dependency_manifest", "git_state"],
            "providers": ["local"],
            "knowledge_types": ["code", "policies", "incidents", "decisions"],
            "expected_outputs": ["security_findings", "residual_risks"],
            "limits": {"max_items": 40, "max_input_tokens": 20_000},
            "state_projection": {
                "include": ["relevant_files", "decisions", "handoff", "relationships", "incidents"]
            },
            "budget": {"code": 8000, "policies": 4000, "incidents": 2500, "reserve": 1000},
            "priorities": {"policies": 100, "incidents": 90, "code": 80},
        },
        "review": {
            "target_agent_types": ["review"],
            "collectors": ["execution_plan", "changed_files", "test_results", "git_state"],
            "providers": ["local"],
            "knowledge_types": ["code", "policies", "decisions"],
            "expected_outputs": ["findings", "residual_risks"],
            "limits": {"max_items": 50, "max_input_tokens": 24_000},
        },
        "configuration": {
            "target_agent_types": ["configuration"],
            "collectors": [
                "repo_summary",
                "docs_index",
                "dependency_manifest",
                "command_inventory",
            ],
            "providers": ["local"],
            "knowledge_types": ["repository", "documentation", "dependencies", "commands"],
            "expected_outputs": ["configuration_proposal", "assumptions"],
            "limits": {"max_items": 40, "max_input_tokens": 16000},
        },
        "planning": {
            "target_agent_types": ["planning"],
            "collectors": ["request_summary", "repo_summary", "docs_index"],
            "providers": ["local"],
            "knowledge_types": ["requirements", "architecture", "decisions"],
            "expected_outputs": ["flow_proposal", "rationale"],
            "limits": {"max_items": 30, "max_input_tokens": 12000},
        },
    },
    "flows": {
        "test_coverage": {
            "trigger": {"intents": ["test_coverage", "tests"]},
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
                    "coder": "codex",
                    "needs": ["implementation"],
                    "handoff": ["files_changed", "tests_run", "residual_risks"],
                },
            ],
        },
        "feature_delivery": {
            "trigger": {"intents": ["feature"]},
            "steps": [
                {
                    "id": "functional",
                    "agent": "functional-analyst",
                    "context_profile": "functional",
                },
                {
                    "id": "implementation",
                    "agent": "engineering-delivery",
                    "context_profile": "developer",
                    "coder": "codex",
                    "needs": ["functional"],
                    "handoff": ["acceptance_criteria", "functional_notes"],
                },
                {
                    "id": "qa",
                    "agent": "qa-spec",
                    "context_profile": "qa",
                    "coder": "codex",
                    "needs": ["implementation"],
                    "handoff": ["files_changed", "tests_run", "residual_risks"],
                },
            ],
        },
    },
    "scripts": {},
    "gates": {},
    "providers": {},
    "repositories": {},
    "policies": {
        "require_confirmation": True,
        "max_steps": 8,
        "max_context_tokens": 120_000,
        "max_step_context_tokens": 32_000,
        "max_timeout_seconds": 1_800,
        "allowed_sandboxes": ["read-only", "workspace-write"],
        "allow_network": False,
        "max_retries": 2,
        "retry_backoff_seconds": 1,
        "retention_days": 30,
        "max_retained_runs": 100,
        "allow_untrusted_agents": False,
        "max_parallel_steps": 1,
        "allow_forks": True,
        "memory": {"read": True, "write": "explicit"},
    },
    "ux": {"mode": "hybrid"},
    "planning": {
        "mode": "deterministic",
        "advisors": ["functional-planner", "architecture-planner"],
        "coder": "codex",
    },
    "context": {
        "cache": {"enabled": True, "ttl_seconds": 3600},
        "summarization": {"enabled": True},
    },
    "knowledge": {"chunk_size": 4000, "chunk_overlap": 400},
}


@dataclass(frozen=True)
class AgentsOrchConfig:
    agents: dict[str, AgentDefinition]
    coders: dict[str, CoderDefinition]
    context_profiles: dict[str, ContextProfileDefinition]
    flows: dict[str, FlowDefinition]
    scripts: dict[str, ScriptDefinition]
    gates: dict[str, GateDefinition]
    providers: dict[str, dict[str, object]]
    repositories: dict[str, RepositoryDefinition]
    policy: PolicyDefinition
    ux: dict[str, object]
    planning: dict[str, object]
    context: dict[str, object]
    knowledge: dict[str, object]
    checksum: str
    sources: tuple[Path, ...]


def load_config(
    workspace: Path,
    *,
    config_dir: Path | None = None,
    include_global: bool = True,
) -> AgentsOrchConfig:
    """Load defaults, global user configuration, then repository configuration."""

    workspace = workspace.resolve()
    merged = copy.deepcopy(BUILTIN_CONFIG)
    loaded_sources: list[Path] = []

    directories: list[Path] = []
    if include_global:
        directories.append(_global_config_dir())
    directories.append((config_dir or workspace / ".agentsorch").resolve())

    for directory in directories:
        combined = directory / "config.yaml"
        if combined.is_file():
            merged = _merge_config(merged, _read_yaml(combined))
            loaded_sources.append(combined)
        for filename, section in _CONFIG_FILES.items():
            path = directory / filename
            if not path.is_file():
                continue
            payload = _read_yaml(path)
            section_value = payload.get(section, payload)
            merged = _merge_config(merged, {section: section_value})
            loaded_sources.append(path)

    expanded = _expand_environment(merged)
    if not isinstance(expanded, dict):
        raise ValueError("expanded configuration must remain a mapping")
    validate_configuration({str(key): value for key, value in expanded.items()})
    return _build_config({str(key): value for key, value in expanded.items()}, loaded_sources)


def config_template() -> dict[str, object]:
    """Return a small repository configuration suitable for `agentsorch init`."""

    return {
        "policies": copy.deepcopy(BUILTIN_CONFIG["policies"]),
        "ux": copy.deepcopy(BUILTIN_CONFIG["ux"]),
    }


def dump_yaml(data: object) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def _build_config(payload: dict[str, object], sources: list[Path]) -> AgentsOrchConfig:
    raw_agents = payload.get("agents", [])
    if not isinstance(raw_agents, list):
        raise ValueError("configuration 'agents' must be a list")
    agents = [AgentDefinition.from_mapping(_expect_mapping(item)) for item in raw_agents]
    _ensure_unique([agent.id for agent in agents], "agent")

    raw_coders = _expect_mapping(payload.get("coders", {}))
    raw_profiles = _expect_mapping(payload.get("context_profiles", {}))
    raw_flows = _expect_mapping(payload.get("flows", {}))
    raw_scripts = _expect_mapping(payload.get("scripts", {}))
    raw_gates = _expect_mapping(payload.get("gates", {}))
    raw_providers = _expect_mapping(payload.get("providers", {}))
    raw_repositories = _expect_mapping(payload.get("repositories", {}))

    normalized = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    checksum = "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return AgentsOrchConfig(
        agents={agent.id: agent for agent in agents},
        coders={
            coder_id: CoderDefinition.from_mapping(coder_id, _expect_mapping(value))
            for coder_id, value in raw_coders.items()
        },
        context_profiles={
            profile_id: ContextProfileDefinition.from_mapping(profile_id, _expect_mapping(value))
            for profile_id, value in raw_profiles.items()
        },
        flows={
            flow_id: FlowDefinition.from_mapping(flow_id, _expect_mapping(value))
            for flow_id, value in raw_flows.items()
        },
        scripts={
            script_id: ScriptDefinition.from_mapping(script_id, _expect_mapping(value))
            for script_id, value in raw_scripts.items()
        },
        gates={
            gate_id: GateDefinition.from_mapping(gate_id, _expect_mapping(value))
            for gate_id, value in raw_gates.items()
        },
        providers={
            provider_id: _expect_mapping(value) for provider_id, value in raw_providers.items()
        },
        repositories={
            repo_id: RepositoryDefinition.from_mapping(repo_id, _expect_mapping(value))
            for repo_id, value in raw_repositories.items()
        },
        policy=PolicyDefinition.from_mapping(_expect_mapping(payload.get("policies", {}))),
        ux=_expect_mapping(payload.get("ux", {})),
        planning=_expect_mapping(payload.get("planning", {})),
        context=_expect_mapping(payload.get("context", {})),
        knowledge=_expect_mapping(payload.get("knowledge", {})),
        checksum=checksum,
        sources=tuple(sources),
    )


def _merge_config(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key == "agents" and isinstance(value, list):
            existing = result.get(key, [])
            existing_list = existing if isinstance(existing, list) else []
            result[key] = _merge_named_list(existing_list, value)
            continue
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = _deep_merge(current, value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _deep_merge(base: dict[object, object], override: dict[object, object]) -> dict[str, object]:
    result = {str(key): copy.deepcopy(value) for key, value in base.items()}
    for raw_key, value in override.items():
        key = str(raw_key)
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = _deep_merge(current, value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _merge_named_list(base: list[object], override: list[object]) -> list[object]:
    result = copy.deepcopy(base)
    positions: dict[str, int] = {}
    for index, item in enumerate(result):
        if isinstance(item, dict) and item.get("id"):
            positions[str(item["id"])] = index
    for item in override:
        if not isinstance(item, dict) or not item.get("id"):
            result.append(copy.deepcopy(item))
            continue
        item_id = str(item["id"])
        if item_id in positions:
            current = result[positions[item_id]]
            if isinstance(current, dict):
                result[positions[item_id]] = _deep_merge(current, item)
        else:
            positions[item_id] = len(result)
            result.append(copy.deepcopy(item))
    return result


def _read_yaml(path: Path) -> dict[str, object]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return {str(key): value for key, value in raw.items()}


def _expect_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected configuration mapping")
    return {str(key): item for key, item in value.items()}


def _ensure_unique(values: list[str], label: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"duplicated {label} id {value!r}")
        seen.add(value)


def _global_config_dir() -> Path:
    configured = os.environ.get("XDG_CONFIG_HOME")
    root = Path(configured) if configured else Path.home() / ".config"
    return root / "agentsorch"


def _expand_environment(value: object) -> object:
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, list):
        return [_expand_environment(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _expand_environment(item) for key, item in value.items()}
    return value
