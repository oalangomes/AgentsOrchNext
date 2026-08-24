"""Typed package/build manifest evidence for canonical repository knowledge.

Manifest extraction is intentionally ecosystem-aware but the evidence contract is
backend-neutral. Extractors preserve declared coordinates, dependency scope,
runtime constraints, workspaces and executable scripts without flattening them
into free-form configuration keys.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TypeVar


_NODE_DEPENDENCY_FIELDS = (
    ("dependencies", "runtime"),
    ("devDependencies", "development"),
    ("peerDependencies", "peer"),
    ("optionalDependencies", "optional"),
)
_NODE_ENTRYPOINT_FIELDS = ("main", "module", "types", "typings", "browser")
_T = TypeVar("_T")


@dataclass(frozen=True)
class ManifestDependencyEvidence:
    """One dependency declaration with its manifest-native requirement and scope."""

    name: str
    requirement: str | None
    scope: str
    group: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "group": self.group,
            "name": self.name,
            "requirement": self.requirement,
            "scope": self.scope,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ManifestDependencyEvidence:
        return cls(
            group=_optional_string(value.get("group")),
            name=str(value.get("name", "")),
            requirement=_optional_string(value.get("requirement")),
            scope=str(value.get("scope", "unknown")),
        )


@dataclass(frozen=True)
class ManifestScriptEvidence:
    """One named executable command declared by a package/build manifest."""

    name: str
    command: str

    def to_mapping(self) -> dict[str, object]:
        return {"name": self.name, "command": self.command}

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ManifestScriptEvidence:
        return cls(name=str(value.get("name", "")), command=str(value.get("command", "")))


@dataclass(frozen=True)
class ManifestConstraintEvidence:
    """One runtime/toolchain constraint such as Node or npm version requirements."""

    name: str
    requirement: str

    def to_mapping(self) -> dict[str, object]:
        return {"name": self.name, "requirement": self.requirement}

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ManifestConstraintEvidence:
        return cls(
            name=str(value.get("name", "")),
            requirement=str(value.get("requirement", "")),
        )


@dataclass(frozen=True)
class ManifestEntryPointEvidence:
    """One named package entrypoint observed as a literal manifest value."""

    kind: str
    target: str

    def to_mapping(self) -> dict[str, object]:
        return {"kind": self.kind, "target": self.target}

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ManifestEntryPointEvidence:
        return cls(kind=str(value.get("kind", "")), target=str(value.get("target", "")))


@dataclass(frozen=True)
class ManifestEvidence:
    """Canonical package/build manifest facts shared by all chunks of one source."""

    ecosystem: str
    group: str | None = None
    name: str | None = None
    version: str | None = None
    description: str | None = None
    packaging: str | None = None
    private: bool | None = None
    module_type: str | None = None
    package_manager: str | None = None
    entrypoints: tuple[ManifestEntryPointEvidence, ...] = ()
    runtime_constraints: tuple[ManifestConstraintEvidence, ...] = ()
    workspaces: tuple[str, ...] = ()
    modules: tuple[str, ...] = ()
    scripts: tuple[ManifestScriptEvidence, ...] = ()
    dependencies: tuple[ManifestDependencyEvidence, ...] = ()

    def to_mapping(self) -> dict[str, object]:
        return {
            "ecosystem": self.ecosystem,
            "group": self.group,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "packaging": self.packaging,
            "private": self.private,
            "module_type": self.module_type,
            "package_manager": self.package_manager,
            "entrypoints": [item.to_mapping() for item in self.entrypoints],
            "runtime_constraints": [
                item.to_mapping() for item in self.runtime_constraints
            ],
            "workspaces": list(self.workspaces),
            "modules": list(self.modules),
            "scripts": [item.to_mapping() for item in self.scripts],
            "dependencies": [item.to_mapping() for item in self.dependencies],
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> ManifestEvidence:
        return cls(
            ecosystem=str(value.get("ecosystem", "unknown")),
            group=_optional_string(value.get("group")),
            name=_optional_string(value.get("name")),
            version=_optional_string(value.get("version")),
            description=_optional_string(value.get("description")),
            packaging=_optional_string(value.get("packaging")),
            private=_optional_bool(value.get("private")),
            module_type=_optional_string(value.get("module_type")),
            package_manager=_optional_string(value.get("package_manager")),
            entrypoints=_mapped_items(
                value.get("entrypoints"),
                ManifestEntryPointEvidence.from_mapping,
            ),
            runtime_constraints=_mapped_items(
                value.get("runtime_constraints"),
                ManifestConstraintEvidence.from_mapping,
            ),
            workspaces=_strings(value.get("workspaces")),
            modules=_strings(value.get("modules")),
            scripts=_mapped_items(
                value.get("scripts"),
                ManifestScriptEvidence.from_mapping,
            ),
            dependencies=_mapped_items(
                value.get("dependencies"),
                ManifestDependencyEvidence.from_mapping,
            ),
        )


def extract_manifest_evidence(path: str, content: str) -> ManifestEvidence | None:
    """Extract a supported package/build manifest, failing closed on invalid input."""

    if PurePosixPath(path).name != "package.json":
        return None
    return _extract_node_package_json(content)


def _extract_node_package_json(content: str) -> ManifestEvidence | None:
    try:
        decoded = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(decoded, dict):
        return None

    dependencies: list[ManifestDependencyEvidence] = []
    for field, scope in _NODE_DEPENDENCY_FIELDS:
        raw_dependencies = decoded.get(field)
        if not isinstance(raw_dependencies, dict):
            continue
        for raw_name, raw_requirement in raw_dependencies.items():
            if not isinstance(raw_name, str) or not isinstance(raw_requirement, str):
                continue
            dependencies.append(
                ManifestDependencyEvidence(
                    name=raw_name,
                    requirement=raw_requirement,
                    scope=scope,
                )
            )

    raw_scripts = decoded.get("scripts")
    scripts = (
        tuple(
            ManifestScriptEvidence(name=name, command=command)
            for name, command in sorted(raw_scripts.items())
            if isinstance(name, str) and isinstance(command, str)
        )
        if isinstance(raw_scripts, dict)
        else ()
    )

    raw_engines = decoded.get("engines")
    constraints = (
        tuple(
            ManifestConstraintEvidence(name=name, requirement=requirement)
            for name, requirement in sorted(raw_engines.items())
            if isinstance(name, str) and isinstance(requirement, str)
        )
        if isinstance(raw_engines, dict)
        else ()
    )

    entrypoints = tuple(
        ManifestEntryPointEvidence(kind=field, target=value)
        for field in _NODE_ENTRYPOINT_FIELDS
        if isinstance((value := decoded.get(field)), str)
    )

    return ManifestEvidence(
        ecosystem="node",
        name=_mapping_string(decoded, "name"),
        version=_mapping_string(decoded, "version"),
        description=_mapping_string(decoded, "description"),
        private=_mapping_bool(decoded, "private"),
        module_type=_mapping_string(decoded, "type"),
        package_manager=_mapping_string(decoded, "packageManager"),
        entrypoints=entrypoints,
        runtime_constraints=constraints,
        workspaces=_node_workspaces(decoded.get("workspaces")),
        scripts=scripts,
        dependencies=tuple(
            sorted(
                dependencies,
                key=lambda item: (item.scope, item.name, item.requirement or ""),
            )
        ),
    )


def _node_workspaces(value: object) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(item for item in value if isinstance(item, str))
    if isinstance(value, dict):
        packages = value.get("packages")
        if isinstance(packages, list):
            return tuple(item for item in packages if isinstance(item, str))
    return ()


def _mapping_string(value: Mapping[str, object], key: str) -> str | None:
    raw = value.get(key)
    return raw if isinstance(raw, str) else None


def _mapping_bool(value: Mapping[str, object], key: str) -> bool | None:
    raw = value.get(key)
    return raw if isinstance(raw, bool) else None


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _mapped_items(
    value: object,
    factory: Callable[[Mapping[str, object]], _T],
) -> tuple[_T, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(factory(item) for item in value if isinstance(item, Mapping))
