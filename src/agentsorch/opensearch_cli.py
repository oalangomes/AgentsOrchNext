"""Operational CLI for the OpenSearch Projection v3 parity backend."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click

from agentsorch.configuration import load_config
from agentsorch.knowledge.backends.opensearch import (
    OpenSearchBackend,
    OpenSearchIndexStore,
    OpenSearchKnowledgeIndex,
    OpenSearchSettings,
    UrllibOpenSearchTransport,
    opensearch_embedding_provider,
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
from agentsorch.knowledge.retrieval import RetrievalConfig, RetrievalConfigurationError
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    SearchIntent,
    SearchScope,
)


def _environment_default(name: str, fallback: str) -> str:
    return os.environ.get(name, fallback)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


@click.group()
@click.option(
    "--url",
    default=lambda: _environment_default("OPENSEARCH_URL", "http://localhost:9200"),
    show_default="http://localhost:9200",
)
@click.option(
    "--index",
    "index_name",
    default=lambda: _environment_default(
        "OPENSEARCH_INDEX",
        "agentsorch-knowledge",
    ),
    show_default="agentsorch-knowledge",
)
@click.option(
    "--timeout-seconds",
    type=float,
    default=lambda: float(_environment_default("OPENSEARCH_TIMEOUT_SECONDS", "10")),
    show_default=10,
)
@click.pass_context
def main(
    ctx: click.Context,
    url: str,
    index_name: str,
    timeout_seconds: float,
) -> None:
    """Manage the OpenSearch-backed Projection v3 repository index."""

    try:
        settings = OpenSearchSettings.from_mapping(
            {
                "url": url,
                "index": index_name,
                "timeout_seconds": timeout_seconds,
            }
        )
    except KnowledgeSearchError as exc:
        raise click.ClickException(f"{exc.category}: {exc}") from exc
    ctx.obj = settings


@main.command()
@click.pass_obj
def health(settings: OpenSearchSettings) -> None:
    """Check OpenSearch cluster health."""

    _run(lambda: _store(settings).health())


@main.command()
@click.pass_obj
def bootstrap(settings: OpenSearchSettings) -> None:
    """Validate connectivity; repository indexes are created on rebuild."""

    def operation() -> dict[str, object]:
        return {
            "status": "ready",
            "index_prefix": settings.index,
            "projection_version": settings.projection_version,
            "health": _store(settings).health(),
        }

    _run(operation)


def _retrieval_config_options(function: Callable[..., Any]) -> Callable[..., Any]:
    decorators = (
        click.option(
            "--config-dir",
            type=click.Path(path_type=Path, file_okay=False),
            default=None,
            help="Load the neutral retrieval policy from an AgentsOrch config directory.",
        ),
        click.option(
            "--context-provider",
            default="solr-knowledge",
            show_default=True,
            help="Knowledge-search provider whose neutral retrieval policy drives OpenSearch.",
        ),
    )
    for decorator in reversed(decorators):
        function = decorator(function)
    return function


def _index_options(function: Callable[..., Any]) -> Callable[..., Any]:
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
@_retrieval_config_options
@_index_options
@click.pass_obj
def rebuild_command(
    settings: OpenSearchSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Build Projection v3 and atomically activate it through an alias."""

    _sync(
        settings,
        workspace,
        repository,
        branch,
        revision,
        rebuild=True,
        config_dir=config_dir,
        context_provider=context_provider,
    )


@main.command("sync")
@_retrieval_config_options
@_index_options
@click.pass_obj
def sync_command(
    settings: OpenSearchSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Safely synchronize by blue/green full replacement in this parity slice."""

    _sync(
        settings,
        workspace,
        repository,
        branch,
        revision,
        rebuild=False,
        config_dir=config_dir,
        context_provider=context_provider,
    )


@main.command("search")
@click.argument("query")
@click.option("--exact", "exact_terms", multiple=True)
@click.option("--hint", "hints", multiple=True)
@click.option("--repository", required=True)
@click.option("--revision", required=True)
@click.option("--knowledge-type", "knowledge_types", multiple=True)
@click.option("--limit", type=click.IntRange(1, 1000), default=80, show_default=True)
@click.option("--workspace", type=click.Path(path_type=Path), default=Path("."))
@_retrieval_config_options
@click.pass_obj
def search_command(
    settings: OpenSearchSettings,
    query: str,
    exact_terms: tuple[str, ...],
    hints: tuple[str, ...],
    repository: str,
    revision: str,
    knowledge_types: tuple[str, ...],
    limit: int,
    workspace: Path,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Search the active Projection v3 snapshot."""

    def operation() -> dict[str, object]:
        retrieval = _index_retrieval_config(
            workspace,
            config_dir=config_dir,
            context_provider=context_provider,
        )
        response = OpenSearchBackend().search(
            SearchIntent(
                exact_terms=exact_terms,
                semantic_terms=(query,),
                hints=hints,
            ),
            SearchScope(
                workspace=workspace,
                revision=revision,
                repository=repository,
                knowledge_types=knowledge_types,
                max_results=limit,
                settings={
                    "url": settings.url,
                    "index": settings.index,
                    "timeout_seconds": settings.timeout_seconds,
                    "projection_version": settings.projection_version,
                    "field_boosts": settings.field_boosts,
                    "signal_type_boosts": settings.signal_type_boosts,
                    "batch_size": settings.batch_size,
                },
                retrieval=retrieval,
            ),
            (),
        )
        return response.to_mapping()

    _run(operation)


@main.command("reset")
@click.option("--repository", required=True)
@click.pass_obj
def reset_command(settings: OpenSearchSettings, repository: str) -> None:
    """Delete the active repository projection."""

    def operation() -> dict[str, object]:
        _store(settings).reset(repository)
        return {"status": "reset", "repository": repository}

    _run(operation)


def _sync(
    settings: OpenSearchSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    *,
    rebuild: bool,
    config_dir: Path | None = None,
    context_provider: str = "solr-knowledge",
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
            retrieval = _index_retrieval_config(
                materialized.workspace,
                config_dir=config_dir,
                context_provider=context_provider,
            )
            index = OpenSearchKnowledgeIndex(
                _store(settings, retrieval=retrieval),
                runtime.indexer,
            )
            result = (
                index.rebuild(materialized.workspace)
                if rebuild
                else index.sync(materialized.workspace)
            )
            return result.to_mapping()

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
                "policy_path": str(materialized.workspace / INDEXING_POLICY_PATH)
            },
        ) from exc


def _index_retrieval_config(
    workspace: Path,
    *,
    config_dir: Path | None,
    context_provider: str,
) -> RetrievalConfig | None:
    if config_dir is None:
        return None
    config = load_config(
        workspace,
        config_dir=config_dir,
        include_global=False,
    )
    definition = config.context_providers.get(context_provider)
    if definition is None:
        raise KnowledgeSearchError(
            "OpenSearch indexing retrieval provider is not configured",
            category="schema_mismatch",
            metadata={"context_provider": context_provider},
        )
    if definition.adapter != "knowledge-search":
        raise KnowledgeSearchError(
            "OpenSearch indexing retrieval provider must use knowledge-search adapter",
            category="schema_mismatch",
            metadata={
                "context_provider": context_provider,
                "adapter": definition.adapter,
            },
        )
    backend = str(definition.settings.get("backend", "")).strip()
    if backend != "opensearch":
        raise KnowledgeSearchError(
            "OpenSearch indexing retrieval provider must target the OpenSearch backend",
            category="schema_mismatch",
            metadata={
                "context_provider": context_provider,
                "backend": backend,
            },
        )
    raw = definition.settings.get("retrieval")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise KnowledgeSearchError(
            "OpenSearch indexing retrieval policy must be an object",
            category="schema_mismatch",
        )
    try:
        return RetrievalConfig.from_mapping(raw)
    except RetrievalConfigurationError as exc:
        raise KnowledgeSearchError(
            str(exc),
            category=exc.category,
            metadata=exc.metadata,
        ) from exc


def _store(
    settings: OpenSearchSettings,
    *,
    retrieval: RetrievalConfig | None = None,
) -> OpenSearchIndexStore:
    embedding_provider = (
        None
        if retrieval is None or not retrieval.dense.enabled
        else opensearch_embedding_provider(retrieval)
    )
    return OpenSearchIndexStore(
        UrllibOpenSearchTransport(settings),
        settings,
        clock=_utc_now,
        embedding_provider=embedding_provider,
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
