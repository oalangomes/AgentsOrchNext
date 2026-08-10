"""Small layered configuration loader for the context-first core.

Builtin configuration contains only context profiles and executor definitions.
There are deliberately no builtin agents, flows, planners, providers, memory,
or repository catalogs in this module.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from agentsorch.models import CoderDefinition, ContextProfileDefinition, PolicyDefinition


@dataclass(frozen=True)
class AgentsOrchConfig:
    context_profiles: dict[str, ContextProfileDefinition]
    coders: dict[str, CoderDefinition]
    policy: PolicyDefinition
    default_profile: str
    default_executor: str
    checksum: str
    sources: tuple[Path, ...]


def load_config(
    workspace: Path,
    *,
    config_dir: Path | None = None,
    include_global: bool = True,
) -> AgentsOrchConfig:
    """Load declarative defaults, then optional global/repository overrides."""

    workspace = workspace.resolve()
    merged = _builtin_mapping()
    loaded_sources: list[Path] = []
    directories: list[Path] = []
    if include_global:
        directories.append(_global_config_dir())
    directories.append((config_dir or workspace / ".agentsorch").resolve())

    for directory in directories:
        for filename in ("config.json", "config.yaml"):
            path = directory / filename
            if path.is_file():
                merged = _deep_merge(merged, _read_mapping(path))
                loaded_sources.append(path)
        for stem, section in (
            ("context-profiles", "context_profiles"),
            ("executors", "executors"),
            ("policies", "policies"),
        ):
            for suffix in (".json", ".yaml"):
                path = directory / f"{stem}{suffix}"
                if not path.is_file():
                    continue
                payload = _read_mapping(path)
                merged = _deep_merge(merged, {section: payload.get(section, payload)})
                loaded_sources.append(path)

    expanded = _expand_environment(merged)
    if not isinstance(expanded, dict):
        raise ValueError("expanded configuration must remain a mapping")
    return _build_config({str(key): value for key, value in expanded.items()}, loaded_sources)


def config_template() -> dict[str, object]:
    """Minimal human-owned repository config; no generated agent catalog."""

    return {
        "default_profile": "developer",
        "default_executor": "codex",
        "policies": {"require_confirmation": True},
    }


def dump_json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def dump_yaml(data: object) -> str:
    """Human configuration may still be YAML; generated run artifacts are JSON."""

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def _builtin_mapping() -> dict[str, object]:
    root = Path(__file__).with_name("defaults")
    profile = _read_json(root / "context-profiles" / "developer.json")
    codex = _read_json(root / "executors" / "codex.json")
    github_copilot = _read_json(root / "executors" / "github-copilot.json")
    return {
        "default_profile": "developer",
        "default_executor": "codex",
        "context_profiles": {"developer": profile},
        "executors": {
            "codex": codex,
            "github-copilot": github_copilot,
        },
        "policies": {
            "require_confirmation": True,
            "max_context_tokens": 32000,
            "max_step_context_tokens": 24000,
            "max_timeout_seconds": 1800,
            "allowed_sandboxes": ["read-only", "workspace-write"],
            "allow_network": False,
            "max_retries": 1,
            "retry_backoff_seconds": 1,
            "retention_days": 30,
            "max_retained_runs": 100,
        },
    }


def _build_config(payload: dict[str, object], sources: list[Path]) -> AgentsOrchConfig:
    raw_profiles = _expect_mapping(payload.get("context_profiles", {}))
    raw_executors = _expect_mapping(payload.get("executors", {}))
    default_profile = str(payload.get("default_profile", "developer"))
    default_executor = str(payload.get("default_executor", "codex"))

    profiles = {
        profile_id: ContextProfileDefinition.from_mapping(profile_id, _expect_mapping(value))
        for profile_id, value in raw_profiles.items()
    }
    executors = {
        executor_id: CoderDefinition.from_mapping(executor_id, _expect_mapping(value))
        for executor_id, value in raw_executors.items()
    }
    if default_profile not in profiles:
        raise ValueError(f"unknown default context profile {default_profile!r}")
    if default_executor not in executors:
        raise ValueError(f"unknown default executor {default_executor!r}")

    normalized = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    checksum = "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return AgentsOrchConfig(
        context_profiles=profiles,
        coders=executors,
        policy=PolicyDefinition.from_mapping(_expect_mapping(payload.get("policies", {}))),
        default_profile=default_profile,
        default_executor=default_executor,
        checksum=checksum,
        sources=tuple(sources),
    )


def _read_json(path: Path) -> dict[str, object]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"configuration must be an object: {path}")
    return {str(key): value for key, value in raw.items()}


def _read_mapping(path: Path) -> dict[str, object]:
    if path.suffix == ".json":
        return _read_json(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"configuration must be a mapping: {path}")
    return {str(key): value for key, value in raw.items()}


def _deep_merge(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    result = copy.deepcopy(base)
    for raw_key, value in override.items():
        key = str(raw_key)
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = _deep_merge(
                {str(k): v for k, v in current.items()},
                {str(k): v for k, v in value.items()},
            )
        else:
            result[key] = copy.deepcopy(value)
    return result


def _expand_environment(value: object) -> object:
    if isinstance(value, dict):
        return {str(key): _expand_environment(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand_environment(item) for item in value]
    if isinstance(value, str):
        return os.path.expandvars(value)
    return value


def _expect_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected configuration mapping")
    return {str(key): item for key, item in value.items()}


def _global_config_dir() -> Path:
    return Path(os.environ.get("AGENTSORCH_HOME", Path.home() / ".config" / "agentsorch"))
