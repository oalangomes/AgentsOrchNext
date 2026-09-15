"""Operational CLI for the Qdrant vector-only Projection v3 benchmark backend."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import click

from agentsorch.knowledge.backends.qdrant_vector import (
    QdrantVectorBackend,
    QdrantVectorIndexStore,
    QdrantVectorKnowledgeIndex,
    QdrantVectorSettings,
    UrllibQdrantTransport,
)
from agentsorch.knowledge.embedding import (
    OllamaEmbeddingProvider,
    OllamaEmbeddingSettings,
    ProjectionEmbeddingMode,
)
from agentsorch.knowledge.repository.index_operations import (
    RepositoryIndexRuntime,
    prepare_repository_index_runtime,
)
from agentsorch.knowledge.repository.index_policy import (
    INDEXING_POLICY_PATH,
    RepositoryIndexPolicyError,
)
from agentsorch.knowledge.repository.sources import (
    LocalWorkspaceSourceProvider,
    MaterializedRepository,
    RepositorySourceRequest,
)
from agentsorch.knowledge.search import KnowledgeSearchError, SearchIntent, SearchScope


_Command = TypeVar("_Command", bound=Callable[..., Any])


def _env(name: str, fallback: str) -> str:
    return os.environ.get(name, fallback)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


@click.group()
@click.option(
    "--url",
    default=lambda: _env("QDRANT_URL", "http://localhost:6333"),
    show_default="http://localhost:6333",
)
@click.option(
    "--collection",
    default=lambda: _env("QDRANT_COLLECTION", "agentsorch-vector"),
    show_default="agentsorch-vector",
)
@click.option(
    "--embedding-url",
    default=lambda: _env("OLLAMA_URL", "http://localhost:11434"),
    show_default="http://localhost:11434",
)
@click.option(
    "--embedding-model",
    default=lambda: _env("QDRANT_EMBEDDING_MODEL", "embeddinggemma"),
    show_default="embeddinggemma",
)
@click.option(
    "--embedding-serializer-mode",
    type=click.Choice([mode.value for mode in ProjectionEmbeddingMode]),
    default=lambda: _env("QDRANT_EMBEDDING_SERIALIZER_MODE", "projection-v3"),
    show_default="projection-v3",
)
@click.option(
    "--timeout-seconds",
    type=float,
    default=lambda: float(_env("QDRANT_TIMEOUT_SECONDS", "30")),
    show_default=30,
)
@click.pass_context
def main(
    ctx: click.Context,
    url: str,
    collection: str,
    embedding_url: str,
    embedding_model: str,
    embedding_serializer_mode: str,
    timeout_seconds: float,
) -> None:
    """Manage the dense vector benchmark index."""

    try:
        ctx.obj = QdrantVectorSettings.from_mapping(
            {
                "url": url,
                "collection": collection,
                "embedding_url": embedding_url,
                "embedding_model": embedding_model,
                "embedding_serializer_mode": embedding_serializer_mode,
                "timeout_seconds": timeout_seconds,
            }
        )
    except KnowledgeSearchError as exc:
        raise click.ClickException(f"{exc.category}: {exc}") from exc


@main.command()
@click.pass_obj
def health(settings: QdrantVectorSettings) -> None:
    """Check Qdrant and the configured embedding model."""

    _run(lambda: _store(settings).health())


@main.command()
@click.pass_obj
def bootstrap(settings: QdrantVectorSettings) -> None:
    """Validate Qdrant plus embedding connectivity."""

    def operation() -> dict[str, object]:
        return {
            "status": "ready",
            "collection_prefix": settings.collection,
            "projection_version": settings.projection_version,
            "embedding_serializer_mode": settings.embedding_serializer_mode.value,
            "health": _store(settings).health(),
        }

    _run(operation)


def _index_options(function: _Command) -> _Command:
    decorators = (
        click.option("--workspace", type=click.Path(path_type=Path), default=Path(".")),
        click.option("--repository"),
        click.option("--branch"),
        click.option("--revision"),
    )
    for decorator in reversed(decorators):
        function = decorator(function)
    return function


@main.command("rebuild")
@_index_options
@click.pass_obj
def rebuild_command(
    settings: QdrantVectorSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    """Build Projection v3 embeddings and atomically activate the Qdrant alias."""

    _sync(settings, workspace, repository, branch, revision)


@main.command("sync")
@_index_options
@click.pass_obj
def sync_command(
    settings: QdrantVectorSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    """Safe full-replacement sync for the vector-only benchmark slice."""

    _sync(settings, workspace, repository, branch, revision)


@main.command("search")
@click.argument("query")
@click.option("--exact", "exact_terms", multiple=True)
@click.option("--repository", required=True)
@click.option("--revision", required=True)
@click.option("--knowledge-type", "knowledge_types", multiple=True)
@click.option("--limit", type=click.IntRange(1, 1000), default=80, show_default=True)
@click.option("--workspace", type=click.Path(path_type=Path), default=Path("."))
@click.pass_obj
def search_command(
    settings: QdrantVectorSettings,
    query: str,
    exact_terms: tuple[str, ...],
    repository: str,
    revision: str,
    knowledge_types: tuple[str, ...],
    limit: int,
    workspace: Path,
) -> None:
    """Run a dense vector-only query."""

    def operation() -> dict[str, object]:
        response = QdrantVectorBackend().search(
            SearchIntent(
                exact_terms=exact_terms,
                semantic_terms=(query,),
            ),
            SearchScope(
                workspace=workspace,
                revision=revision,
                repository=repository,
                knowledge_types=knowledge_types,
                max_results=limit,
                settings=_backend_settings(settings),
            ),
            (),
        )
        return response.to_mapping()

    _run(operation)


@main.command("collections")
@click.option("--repository", required=True)
@click.pass_obj
def collections_command(settings: QdrantVectorSettings, repository: str) -> None:
    """Inspect active and orphaned vector collections for one repository."""

    _run(lambda: _store(settings).inspect_collections(repository).to_mapping())


@main.command("cleanup")
@click.option("--repository", required=True)
@click.option(
    "--apply",
    is_flag=True,
    default=False,
    help="Delete orphaned benchmark-owned collections. Without this flag cleanup is a dry-run.",
)
@click.pass_obj
def cleanup_command(
    settings: QdrantVectorSettings,
    repository: str,
    apply: bool,
) -> None:
    """Preview or remove orphaned benchmark-owned vector collections."""

    def operation() -> dict[str, object]:
        store = _store(settings)
        state = store.inspect_collections(repository)
        if not apply:
            return {
                "status": "dry-run",
                "repository": state.repository,
                "collection_prefix": settings.collection,
                "alias": state.alias,
                "active_collection": state.active_collection,
                "planned_deletions": list(state.orphaned_collections),
                "owned_collections": list(state.owned_collections),
            }
        result = store.cleanup_orphans(repository)
        payload = result.to_mapping()
        payload["status"] = "applied"
        payload["collection_prefix"] = settings.collection
        return payload

    _run(operation)


@main.command("reset")
@click.option("--repository", required=True)
@click.pass_obj
def reset_command(settings: QdrantVectorSettings, repository: str) -> None:
    """Remove the active alias and all vector collections for one repository."""

    def operation() -> dict[str, object]:
        _store(settings).reset(repository)
        return {"status": "reset", "repository": repository}

    _run(operation)


def _sync(
    settings: QdrantVectorSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    def operation() -> dict[str, object]:
        provider = LocalWorkspaceSourceProvider()
        request = RepositorySourceRequest(
            source=workspace,
            repository=repository,
            branch=branch,
            revision=revision,
        )
        with provider.materialize(request) as materialized:
            runtime = _prepare_runtime(materialized)
            index = QdrantVectorKnowledgeIndex(_store(settings), runtime.indexer)
            return index.rebuild(materialized.workspace).to_mapping()

    _run(operation)


def _prepare_runtime(materialized: MaterializedRepository) -> RepositoryIndexRuntime:
    try:
        return prepare_repository_index_runtime(
            materialized.workspace,
            repository=materialized.repository,
            branch=materialized.branch,
            revision=materialized.revision,
        )
    except RepositoryIndexPolicyError as exc:
        raise KnowledgeSearchError(
            str(exc),
            category="index_policy_invalid",
            metadata={
                "policy_path": str(materialized.workspace / INDEXING_POLICY_PATH),
            },
        ) from exc


def _backend_settings(settings: QdrantVectorSettings) -> dict[str, object]:
    return {
        "url": settings.url,
        "collection": settings.collection,
        "timeout_seconds": settings.timeout_seconds,
        "projection_version": settings.projection_version,
        "embedding_serializer_mode": settings.embedding_serializer_mode.value,
        "embedding_url": settings.embedding_url,
        "embedding_model": settings.embedding_model,
        "batch_size": settings.batch_size,
        "diagnostic_candidate_window": settings.diagnostic_candidate_window,
        "api_key": settings.api_key,
    }


def _store(settings: QdrantVectorSettings) -> QdrantVectorIndexStore:
    return QdrantVectorIndexStore(
        UrllibQdrantTransport(settings),
        settings,
        OllamaEmbeddingProvider(
            OllamaEmbeddingSettings(
                url=settings.embedding_url,
                model=settings.embedding_model,
                timeout_seconds=settings.timeout_seconds,
            )
        ),
        clock=_utc_now,
    )


def _run(operation: Callable[[], object]) -> None:
    try:
        result = operation()
    except KnowledgeSearchError as exc:
        details = (
            f" metadata={json.dumps(exc.metadata, sort_keys=True)}"
            if exc.metadata
            else ""
        )
        raise click.ClickException(f"{exc.category}: {exc}{details}") from exc
    click.echo(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
