"""Declarative, failure-isolated orchestration for multiple repository indexes.

Part 8 composes the source -> repository policy -> canonical indexer -> projection
pipeline established by Parts 1-7. It does not add repository-specific indexing
logic. A manifest assigns repositories to named purposes, and each purpose owns
one explicit projection collection.

Execution is globally bounded and serialized per collection. The latter is a
safety invariant for the current Solr lifecycle, whose commit boundary is the
collection rather than an individual repository.
"""

from __future__ import annotations

from _thread import LockType
from collections import Counter
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import yaml

from agentsorch.knowledge_search import KnowledgeSearchError
from agentsorch.repository_index_operations import (
    RepositoryIndexRuntime,
    prepare_repository_index_runtime,
)
from agentsorch.repository_index_policy import RepositoryIndexPolicyError
from agentsorch.repository_sources import (
    LocalWorkspaceSourceProvider,
    MaterializedRepository,
    RepositorySourceProvider,
    RepositorySourceRequest,
)


REPOSITORY_ORCHESTRATION_VERSION = 1
DEFAULT_MAX_CONCURRENCY = 4
MAX_CONCURRENCY = 32

_ALLOWED_TOP_LEVEL_KEYS = frozenset(
    {"version", "max_concurrency", "purposes", "repositories"}
)
_ALLOWED_PURPOSE_KEYS = frozenset({"projection"})
_ALLOWED_PROJECTION_KEYS = frozenset({"backend", "collection"})
_ALLOWED_REPOSITORY_KEYS = frozenset(
    {"name", "source", "purpose", "repository", "branch", "revision", "enabled"}
)
_ALLOWED_SOURCE_KEYS = frozenset({"provider", "path"})


class RepositoryOrchestrationError(ValueError):
    """Raised when a repository orchestration manifest is invalid."""


@dataclass(frozen=True)
class RepositoryPurpose:
    name: str
    backend: str
    collection: str

    def to_mapping(self) -> dict[str, object]:
        return {
            "backend": self.backend,
            "collection": self.collection,
        }


@dataclass(frozen=True)
class RepositoryTarget:
    name: str
    provider: str
    source: Path
    purpose: str
    repository: str | None = None
    branch: str | None = None
    revision: str | None = None
    enabled: bool = True

    def to_mapping(self) -> dict[str, object]:
        return {
            "name": self.name,
            "provider": self.provider,
            "source": str(self.source),
            "purpose": self.purpose,
            "repository": self.repository,
            "branch": self.branch,
            "revision": self.revision,
            "enabled": self.enabled,
        }


@dataclass(frozen=True)
class RepositoryOrchestrationManifest:
    path: Path
    max_concurrency: int
    purposes: dict[str, RepositoryPurpose]
    repositories: tuple[RepositoryTarget, ...]
    version: int = REPOSITORY_ORCHESTRATION_VERSION

    def to_mapping(self) -> dict[str, object]:
        return {
            "version": self.version,
            "path": str(self.path),
            "max_concurrency": self.max_concurrency,
            "purposes": {
                name: purpose.to_mapping()
                for name, purpose in sorted(self.purposes.items())
            },
            "repositories": [item.to_mapping() for item in self.repositories],
        }


@dataclass(frozen=True)
class PreparedRepositoryTarget:
    order: int
    target: RepositoryTarget
    purpose: RepositoryPurpose
    materialized: MaterializedRepository
    runtime: RepositoryIndexRuntime

    @property
    def projection_key(self) -> tuple[str, str]:
        return self.purpose.collection, self.runtime.repository

    def to_mapping(self) -> dict[str, object]:
        return {
            "name": self.target.name,
            "purpose": self.purpose.name,
            "projection": self.purpose.to_mapping(),
            "source": {
                "provider": self.materialized.provider,
                "source_ref": self.materialized.source_ref,
                "workspace": str(self.materialized.workspace),
            },
            "repository": {
                "id": self.runtime.repository,
                "branch": self.runtime.branch,
                "revision": self.runtime.revision,
            },
            "indexing_fingerprint": self.runtime.fingerprint,
        }


RepositoryRunner = Callable[[PreparedRepositoryTarget], object]


def load_repository_orchestration_manifest(path: Path) -> RepositoryOrchestrationManifest:
    """Load and validate a multi-repository orchestration manifest."""

    try:
        manifest_path = path.expanduser().resolve(strict=True)
    except OSError as exc:
        raise RepositoryOrchestrationError(
            f"repository orchestration manifest does not exist: {path}"
        ) from exc
    if not manifest_path.is_file():
        raise RepositoryOrchestrationError(
            f"repository orchestration manifest is not a file: {path}"
        )
    payload = _read_manifest(manifest_path)
    _reject_unknown_keys(payload, _ALLOWED_TOP_LEVEL_KEYS, context="manifest")

    version = _integer(
        payload.get("version", REPOSITORY_ORCHESTRATION_VERSION),
        "version",
    )
    if version != REPOSITORY_ORCHESTRATION_VERSION:
        raise RepositoryOrchestrationError(
            f"unsupported repository orchestration version {version}; "
            f"expected {REPOSITORY_ORCHESTRATION_VERSION}"
        )

    max_concurrency = _integer(
        payload.get("max_concurrency", DEFAULT_MAX_CONCURRENCY),
        "max_concurrency",
    )
    if not 1 <= max_concurrency <= MAX_CONCURRENCY:
        raise RepositoryOrchestrationError(
            f"max_concurrency must be between 1 and {MAX_CONCURRENCY}"
        )

    purposes = _purposes(payload.get("purposes"))
    repositories = _repositories(
        payload.get("repositories"),
        manifest_path=manifest_path,
        purposes=purposes,
    )
    _validate_manifest_uniqueness(purposes, repositories)

    return RepositoryOrchestrationManifest(
        path=manifest_path,
        max_concurrency=max_concurrency,
        purposes=purposes,
        repositories=repositories,
        version=version,
    )


def orchestrate_repository_indexes(
    manifest: RepositoryOrchestrationManifest,
    *,
    runner: RepositoryRunner,
    providers: Mapping[str, RepositorySourceProvider] | None = None,
    max_concurrency: int | None = None,
) -> dict[str, object]:
    """Prepare and run independent repository projections with bounded execution.

    Preparation resolves canonical repository identity and repository-local policy
    before any runner is invoked. Duplicate writers for the same repository in
    the same collection are therefore rejected before projection mutation.
    """

    concurrency = manifest.max_concurrency if max_concurrency is None else max_concurrency
    if not 1 <= concurrency <= MAX_CONCURRENCY:
        raise RepositoryOrchestrationError(
            f"max_concurrency must be between 1 and {MAX_CONCURRENCY}"
        )

    provider_registry: dict[str, RepositorySourceProvider] = {
        "local-workspace": LocalWorkspaceSourceProvider(),
        **dict(providers or {}),
    }
    results: dict[int, dict[str, object]] = {}
    prepared: list[PreparedRepositoryTarget] = []

    with ExitStack() as stack:
        for order, target in enumerate(manifest.repositories):
            if not target.enabled:
                results[order] = _skipped_result(target, manifest.purposes[target.purpose])
                continue
            try:
                item = _prepare_target(
                    order,
                    target,
                    manifest.purposes[target.purpose],
                    providers=provider_registry,
                    stack=stack,
                )
            except Exception as exc:  # noqa: BLE001 - one source must not cancel the manifest
                results[order] = _failed_result(
                    target,
                    manifest.purposes[target.purpose],
                    phase="prepare",
                    error=exc,
                )
                continue
            prepared.append(item)

        duplicate_keys = {
            key
            for key, count in Counter(item.projection_key for item in prepared).items()
            if count > 1
        }
        executable: list[PreparedRepositoryTarget] = []
        for item in prepared:
            if item.projection_key in duplicate_keys:
                results[item.order] = _failed_prepared_result(
                    item,
                    phase="prepare",
                    category="duplicate_projection_target",
                    message=(
                        "multiple manifest entries resolve to repository "
                        f"{item.runtime.repository!r} in collection "
                        f"{item.purpose.collection!r}"
                    ),
                )
            else:
                executable.append(item)

        collection_locks: dict[str, LockType] = {
            collection: Lock() for collection in {item.purpose.collection for item in executable}
        }
        with ThreadPoolExecutor(
            max_workers=concurrency,
            thread_name_prefix="agentsorch-index",
        ) as executor:
            futures: dict[Future[object], PreparedRepositoryTarget] = {
                executor.submit(
                    _run_serialized,
                    item,
                    runner,
                    collection_locks[item.purpose.collection],
                ): item
                for item in executable
            }
            for future in as_completed(futures):
                item = futures[future]
                try:
                    result = future.result()
                except Exception as exc:  # noqa: BLE001 - per-repository failure isolation
                    results[item.order] = _failed_prepared_result(
                        item,
                        phase="execute",
                        category=_error_category(exc),
                        message=str(exc),
                        metadata=_error_metadata(exc),
                    )
                else:
                    results[item.order] = _succeeded_result(item, result)

    ordered = [results[index] for index in range(len(manifest.repositories))]
    return _orchestration_mapping(manifest, concurrency, ordered)


def _prepare_target(
    order: int,
    target: RepositoryTarget,
    purpose: RepositoryPurpose,
    *,
    providers: Mapping[str, RepositorySourceProvider],
    stack: ExitStack,
) -> PreparedRepositoryTarget:
    provider = providers.get(target.provider)
    if provider is None:
        raise RepositoryOrchestrationError(
            f"unsupported repository source provider {target.provider!r}"
        )
    materialized = stack.enter_context(
        provider.materialize(
            RepositorySourceRequest(
                source=target.source,
                repository=target.repository,
                branch=target.branch,
                revision=target.revision,
            )
        )
    )
    try:
        runtime = prepare_repository_index_runtime(
            materialized.workspace,
            repository=materialized.repository,
            branch=materialized.branch,
            revision=materialized.revision,
        )
    except RepositoryIndexPolicyError as exc:
        raise KnowledgeSearchError(
            str(exc),
            category="index_policy_invalid",
            metadata={"workspace": str(materialized.workspace)},
        ) from exc
    return PreparedRepositoryTarget(
        order=order,
        target=target,
        purpose=purpose,
        materialized=materialized,
        runtime=runtime,
    )


def _run_serialized(
    item: PreparedRepositoryTarget,
    runner: RepositoryRunner,
    collection_lock: LockType,
) -> object:
    with collection_lock:
        return runner(item)


def _succeeded_result(
    item: PreparedRepositoryTarget,
    result: object,
) -> dict[str, object]:
    payload = item.to_mapping()
    payload["status"] = "succeeded"
    payload["result"] = result
    return payload


def _skipped_result(
    target: RepositoryTarget,
    purpose: RepositoryPurpose,
) -> dict[str, object]:
    return {
        "name": target.name,
        "purpose": purpose.name,
        "projection": purpose.to_mapping(),
        "source": {
            "provider": target.provider,
            "path": str(target.source),
        },
        "status": "skipped",
        "reason": "disabled",
    }


def _failed_result(
    target: RepositoryTarget,
    purpose: RepositoryPurpose,
    *,
    phase: str,
    error: Exception,
) -> dict[str, object]:
    return {
        "name": target.name,
        "purpose": purpose.name,
        "projection": purpose.to_mapping(),
        "source": {
            "provider": target.provider,
            "path": str(target.source),
        },
        "status": "failed",
        "phase": phase,
        "error": {
            "category": _error_category(error),
            "message": str(error),
            "metadata": _error_metadata(error),
        },
    }


def _failed_prepared_result(
    item: PreparedRepositoryTarget,
    *,
    phase: str,
    category: str,
    message: str,
    metadata: Mapping[str, object] | None = None,
) -> dict[str, object]:
    payload = item.to_mapping()
    payload["status"] = "failed"
    payload["phase"] = phase
    payload["error"] = {
        "category": category,
        "message": message,
        "metadata": dict(metadata or {}),
    }
    return payload


def _orchestration_mapping(
    manifest: RepositoryOrchestrationManifest,
    concurrency: int,
    repositories: list[dict[str, object]],
) -> dict[str, object]:
    statuses = Counter(str(item["status"]) for item in repositories)
    failed = statuses.get("failed", 0)
    succeeded = statuses.get("succeeded", 0)
    if failed == 0:
        status = "succeeded"
    elif succeeded:
        status = "partial_failure"
    else:
        status = "failed"
    return {
        "status": status,
        "manifest": str(manifest.path),
        "version": manifest.version,
        "max_concurrency": concurrency,
        "scheduling": {
            "global_concurrency": concurrency,
            "per_collection_concurrency": 1,
        },
        "purposes": {
            name: purpose.to_mapping()
            for name, purpose in sorted(manifest.purposes.items())
        },
        "summary": {
            "total": len(repositories),
            "succeeded": succeeded,
            "failed": failed,
            "skipped": statuses.get("skipped", 0),
        },
        "repositories": repositories,
    }


def _purposes(value: object) -> dict[str, RepositoryPurpose]:
    if not isinstance(value, dict) or not value:
        raise RepositoryOrchestrationError("purposes must be a non-empty mapping")
    result: dict[str, RepositoryPurpose] = {}
    for raw_name, raw_value in value.items():
        name = str(raw_name).strip()
        if not name:
            raise RepositoryOrchestrationError("purpose names must not be empty")
        purpose = _mapping(raw_value, f"purposes.{name}")
        _reject_unknown_keys(purpose, _ALLOWED_PURPOSE_KEYS, context=f"purposes.{name}")
        projection = _mapping(
            purpose.get("projection"),
            f"purposes.{name}.projection",
        )
        _reject_unknown_keys(
            projection,
            _ALLOWED_PROJECTION_KEYS,
            context=f"purposes.{name}.projection",
        )
        backend = _required_string(
            projection,
            "backend",
            f"purposes.{name}.projection",
        )
        if backend != "solr":
            raise RepositoryOrchestrationError(
                f"unsupported projection backend {backend!r} for purpose {name!r}"
            )
        collection = _required_string(
            projection,
            "collection",
            f"purposes.{name}.projection",
        )
        result[name] = RepositoryPurpose(
            name=name,
            backend=backend,
            collection=collection,
        )
    return result


def _repositories(
    value: object,
    *,
    manifest_path: Path,
    purposes: Mapping[str, RepositoryPurpose],
) -> tuple[RepositoryTarget, ...]:
    if not isinstance(value, list) or not value:
        raise RepositoryOrchestrationError("repositories must be a non-empty list")
    result: list[RepositoryTarget] = []
    for index, raw in enumerate(value):
        context = f"repositories[{index}]"
        item = _mapping(raw, context)
        _reject_unknown_keys(item, _ALLOWED_REPOSITORY_KEYS, context=context)
        name = _required_string(item, "name", context)
        purpose = _required_string(item, "purpose", context)
        if purpose not in purposes:
            raise RepositoryOrchestrationError(
                f"{context}.purpose references unknown purpose {purpose!r}"
            )
        source = _mapping(item.get("source"), f"{context}.source")
        _reject_unknown_keys(source, _ALLOWED_SOURCE_KEYS, context=f"{context}.source")
        provider = _required_string(source, "provider", f"{context}.source")
        source_path = Path(_required_string(source, "path", f"{context}.source")).expanduser()
        if not source_path.is_absolute():
            source_path = (manifest_path.parent / source_path).resolve()
        enabled = _boolean(item.get("enabled", True), f"{context}.enabled")
        result.append(
            RepositoryTarget(
                name=name,
                provider=provider,
                source=source_path,
                purpose=purpose,
                repository=_optional_string(item.get("repository"), f"{context}.repository"),
                branch=_optional_string(item.get("branch"), f"{context}.branch"),
                revision=_optional_string(item.get("revision"), f"{context}.revision"),
                enabled=enabled,
            )
        )
    return tuple(result)


def _validate_manifest_uniqueness(
    purposes: Mapping[str, RepositoryPurpose],
    repositories: tuple[RepositoryTarget, ...],
) -> None:
    duplicate_names = sorted(
        name for name, count in Counter(item.name for item in repositories).items() if count > 1
    )
    if duplicate_names:
        raise RepositoryOrchestrationError(
            "repository target names must be unique: " + ", ".join(duplicate_names)
        )
    duplicate_collections = sorted(
        collection
        for collection, count in Counter(
            item.collection for item in purposes.values()
        ).items()
        if count > 1
    )
    if duplicate_collections:
        raise RepositoryOrchestrationError(
            "each purpose must own a distinct collection: "
            + ", ".join(duplicate_collections)
        )


def _read_manifest(path: Path) -> dict[str, object]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise RepositoryOrchestrationError(
            f"unable to read repository orchestration manifest: {path}"
        ) from exc
    if not isinstance(raw, dict):
        raise RepositoryOrchestrationError(
            "repository orchestration manifest must be a mapping"
        )
    return {str(key): value for key, value in raw.items()}


def _mapping(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RepositoryOrchestrationError(f"{context} must be a mapping")
    return {str(key): item for key, item in value.items()}


def _reject_unknown_keys(
    value: Mapping[str, object],
    allowed: frozenset[str],
    *,
    context: str,
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise RepositoryOrchestrationError(
            f"unsupported {context} key(s): " + ", ".join(unknown)
        )


def _required_string(value: Mapping[str, object], key: str, context: str) -> str:
    raw = value.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise RepositoryOrchestrationError(
            f"{context} requires non-empty {key!r}"
        )
    return raw.strip()


def _optional_string(value: object, context: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RepositoryOrchestrationError(f"{context} must be a non-empty string")
    return value.strip()


def _integer(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RepositoryOrchestrationError(f"{context} must be an integer")
    return value


def _boolean(value: object, context: str) -> bool:
    if not isinstance(value, bool):
        raise RepositoryOrchestrationError(f"{context} must be a boolean")
    return value


def _error_category(error: Exception) -> str:
    if isinstance(error, KnowledgeSearchError):
        return error.category
    if isinstance(error, RepositoryIndexPolicyError):
        return "index_policy_invalid"
    if isinstance(error, RepositoryOrchestrationError):
        return "orchestration_invalid"
    if isinstance(error, (OSError, ValueError)):
        return "source_invalid"
    return type(error).__name__


def _error_metadata(error: Exception) -> dict[str, object]:
    if isinstance(error, KnowledgeSearchError):
        return dict(error.metadata)
    return {}
