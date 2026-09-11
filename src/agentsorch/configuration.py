"""Small layered configuration loader for the context-first core."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from agentsorch.context.resolution import ContextProviderDefinition, ContextResolutionPolicy
from agentsorch.models import CoderDefinition, ContextProfileDefinition, PolicyDefinition
from agentsorch.context.query.planning import QueryPlanningPolicy
from agentsorch.knowledge.repository.knowledge import RepositoryKnowledgeManifest, load_repository_knowledge
from agentsorch.knowledge.retrieval import RetrievalConfig, RetrievalConfigurationError


@dataclass(frozen=True)
class LocalPersistenceConfig:
    """Typed local operational persistence selection."""

    backend: str
    sqlite_path: Path

    @classmethod
    def from_mapping(
        cls,
        value: object,
        *,
        workspace: Path,
    ) -> LocalPersistenceConfig:
        """Validate and resolve one local persistence configuration mapping."""

        if value is None:
            raw: dict[str, object] = {}
        elif isinstance(value, dict):
            raw = {str(key): item for key, item in value.items()}
        else:
            raise ValueError("persistence configuration must be a mapping")

        unknown = tuple(sorted(set(raw) - {"backend", "sqlite_path"}))
        if unknown:
            raise ValueError(
                "unknown persistence configuration key(s): " + ", ".join(unknown)
            )
        backend = str(raw.get("backend", "sqlite")).strip()
        if backend not in {"file", "sqlite"}:
            raise ValueError(f"unknown local persistence backend {backend!r}")

        raw_path = raw.get("sqlite_path", ".agentsorch/runtime.db")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("persistence sqlite_path must be a non-empty string")
        candidate = Path(raw_path).expanduser()
        sqlite_path = candidate if candidate.is_absolute() else workspace / candidate
        return cls(
            backend=backend,
            sqlite_path=sqlite_path.resolve(),
        )


@dataclass(frozen=True)
class AgentsOrchConfig:
    """Resolved application configuration including local persistence selection."""

    context_profiles: dict[str, ContextProfileDefinition]
    coders: dict[str, CoderDefinition]
    context_providers: dict[str, ContextProviderDefinition]
    context_resolution: ContextResolutionPolicy
    policy: PolicyDefinition
    default_profile: str
    default_executor: str
    persistence: LocalPersistenceConfig
    checksum: str
    sources: tuple[Path, ...]
    repository_knowledge: RepositoryKnowledgeManifest
    query_planning: QueryPlanningPolicy = field(default_factory=QueryPlanningPolicy)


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
            ("context-providers", "context_providers"),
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
    config = _build_config(
        {str(key): value for key, value in expanded.items()},
        loaded_sources,
        workspace=workspace,
    )
    knowledge = load_repository_knowledge(
        workspace,
        global_config_dir=_global_config_dir(),
        include_global=include_global,
    )
    return AgentsOrchConfig(**{**config.__dict__, "repository_knowledge": knowledge})


def config_template() -> dict[str, object]:
    """Minimal human-owned repository config pinned to current builtin defaults."""

    builtin = _builtin_mapping()
    return {
        "default_profile": _required_config_string(builtin, "default_profile"),
        "default_executor": _required_config_string(builtin, "default_executor"),
        "policies": {"require_confirmation": True},
        "persistence": {
            "backend": "sqlite",
            "sqlite_path": ".agentsorch/runtime.db",
        },
    }


def dump_json(data: object) -> str:
    """Render deterministic human-readable JSON with one trailing newline."""

    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def dump_yaml(data: object) -> str:
    """Human configuration may still be YAML; generated run artifacts are JSON."""

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def _builtin_mapping() -> dict[str, object]:
    root = Path(__file__).with_name("defaults")
    settings = _read_json(root / "config.json")
    return {
        **settings,
        "context_profiles": _load_definition_directory(root / "context-profiles"),
        "executors": _load_definition_directory(root / "executors"),
        "context_providers": _load_definition_directory(root / "context-providers"),
    }


def _load_definition_directory(directory: Path) -> dict[str, object]:
    if not directory.is_dir():
        return {}
    return {
        path.stem: _read_json(path)
        for path in sorted(directory.glob("*.json"))
        if path.is_file()
    }


def _build_config(
    payload: dict[str, object],
    sources: list[Path],
    *,
    workspace: Path,
) -> AgentsOrchConfig:
    raw_profiles = _expect_mapping(payload.get("context_profiles", {}))
    raw_executors = _expect_mapping(payload.get("executors", {}))
    raw_providers = _expect_mapping(payload.get("context_providers", {}))
    raw_resolution = _expect_mapping(payload.get("context_resolution", {}))
    raw_query_planning = _expect_mapping(payload.get("query_planning", {}))
    default_profile = _required_config_string(payload, "default_profile")
    default_executor = _required_config_string(payload, "default_executor")
    persistence = LocalPersistenceConfig.from_mapping(
        payload.get("persistence"),
        workspace=workspace,
    )

    profiles = {
        profile_id: ContextProfileDefinition.from_mapping(profile_id, _expect_mapping(value))
        for profile_id, value in raw_profiles.items()
    }
    executors = {
        executor_id: CoderDefinition.from_mapping(executor_id, _expect_mapping(value))
        for executor_id, value in raw_executors.items()
    }
    providers = {
        provider_id: ContextProviderDefinition.from_mapping(provider_id, _expect_mapping(value))
        for provider_id, value in raw_providers.items()
    }
    _validate_retrieval_configuration(providers)
    resolution = ContextResolutionPolicy.from_mapping(raw_resolution)
    if default_profile not in profiles:
        raise ValueError(f"unknown default context profile {default_profile!r}")
    if default_executor not in executors:
        raise ValueError(f"unknown default executor {default_executor!r}")
    unknown_resolution_providers = [
        provider_id for provider_id in resolution.providers if provider_id not in providers
    ]
    if unknown_resolution_providers:
        raise ValueError(
            "unknown context resolution provider(s): " + ", ".join(unknown_resolution_providers)
        )
    for profile in profiles.values():
        unknown_profile_providers = [
            provider_id for provider_id in profile.providers if provider_id not in providers
        ]
        if unknown_profile_providers:
            raise ValueError(
                f"context profile {profile.id!r} references unknown provider(s): "
                + ", ".join(unknown_profile_providers)
            )

    normalized = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    checksum = "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return AgentsOrchConfig(
        context_profiles=profiles,
        coders=executors,
        context_providers=providers,
        context_resolution=resolution,
        query_planning=QueryPlanningPolicy.from_mapping(raw_query_planning),
        policy=PolicyDefinition.from_mapping(_expect_mapping(payload.get("policies", {}))),
        default_profile=default_profile,
        default_executor=default_executor,
        persistence=persistence,
        checksum=checksum,
        sources=tuple(sources),
        repository_knowledge=RepositoryKnowledgeManifest(),
    )


def _validate_retrieval_configuration(
    providers: dict[str, ContextProviderDefinition],
) -> None:
    """Validate neutral retrieval semantics while preserving legacy definitions."""

    for provider in providers.values():
        if provider.adapter != "knowledge-search" or "retrieval" not in provider.settings:
            continue
        raw = provider.settings.get("retrieval")
        if raw is None:
            RetrievalConfig.from_mapping(None)
            continue
        if not isinstance(raw, dict):
            raise RetrievalConfigurationError(
                f"context provider {provider.id!r} retrieval must be an object"
            )
        RetrievalConfig.from_mapping({str(key): value for key, value in raw.items()})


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


def _required_config_string(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"configuration key {key!r} must be a non-empty string")
    return value.strip()


def _global_config_dir() -> Path:
    return Path(os.environ.get("AGENTSORCH_HOME", Path.home() / ".config" / "agentsorch"))
