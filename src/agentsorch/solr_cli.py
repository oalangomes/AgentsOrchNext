"""Operational CLI for the disposable local Solr knowledge projection."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import click

from agentsorch.configuration import load_config
from agentsorch.knowledge.retrieval import RetrievalConfig, RetrievalConfigurationError
from agentsorch.knowledge.search import KnowledgeSearchError, SearchIntent, SearchScope
from agentsorch.knowledge.repository.incremental_persistence import TargetedGitAwareSolrSynchronizer
from agentsorch.knowledge.repository.index_contract import (
    bind_indexing_contract_store,
    snapshot_mapping,
)
from agentsorch.knowledge.repository.index_operations import (
    RepositoryIndexRuntime,
    dry_run_repository_index,
    inspect_repository_index,
    prepare_repository_index_runtime,
    repository_index_status,
)
from agentsorch.knowledge.repository.index_policy import (
    INDEXING_POLICY_PATH,
    RepositoryIndexPolicyError,
)
from agentsorch.knowledge.repository.orchestration import (
    MAX_CONCURRENCY,
    PreparedRepositoryTarget,
    RepositoryOrchestrationError,
    load_repository_orchestration_manifest,
    orchestrate_repository_indexes,
)
from agentsorch.knowledge.repository.sources import (
    LocalWorkspaceSourceProvider,
    MaterializedRepository,
    RepositorySourceRequest,
)
from agentsorch.knowledge.backends.solr import (
    SolrBackend,
    SolrIndexSnapshot,
    SolrIndexStore,
    SolrKnowledgeIndex,
    SolrSettings,
    UrllibSolrTransport,
    solr_embedding_provider,
)


_CommandFunction = TypeVar("_CommandFunction", bound=Callable[..., Any])
_RepositoryOperation = Callable[[SolrIndexStore, RepositoryIndexRuntime], object]


def _environment_default(name: str, fallback: str) -> str:
    return os.environ.get(name, fallback)


@click.group()
@click.option(
    "--url",
    default=lambda: _environment_default("SOLR_URL", "http://localhost:8983/solr"),
    show_default="http://localhost:8983/solr",
)
@click.option(
    "--collection",
    default=lambda: _environment_default("SOLR_COLLECTION", "agentsorch-knowledge"),
    show_default="agentsorch-knowledge",
)
@click.option(
    "--timeout-seconds",
    type=float,
    default=lambda: float(_environment_default("SOLR_TIMEOUT_SECONDS", "10")),
    show_default=10,
)
@click.pass_context
def main(ctx: click.Context, url: str, collection: str, timeout_seconds: float) -> None:
    """Manage the local, rebuildable AgentsOrch Solr projection."""

    try:
        settings = SolrSettings.from_mapping(
            {
                "url": url,
                "collection": collection,
                "timeout_seconds": timeout_seconds,
            }
        )
    except KnowledgeSearchError as exc:
        raise click.ClickException(f"{exc.category}: {exc}") from exc
    ctx.obj = settings


@main.command()
@click.pass_obj
def health(settings: SolrSettings) -> None:
    """Check collection health."""

    _run(lambda: _store(settings).health())


@main.command()
@click.pass_obj
def bootstrap(settings: SolrSettings) -> None:
    """Verify the idempotently pre-created collection and versioned schema."""

    def operation() -> dict[str, object]:
        store = _store(settings)
        health_result = store.health()
        store.validate_schema()
        return {
            "status": "ready",
            "collection": settings.collection,
            "projection_version": settings.projection_version,
            "health": health_result,
        }

    _run(operation)


def _retrieval_config_options(function: _CommandFunction) -> _CommandFunction:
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
            help="Knowledge-search provider whose neutral retrieval policy drives Solr.",
        ),
    )
    for decorator in reversed(decorators):
        function = decorator(function)
    return function


def _index_options(function: _CommandFunction) -> _CommandFunction:
    decorators = (
        click.option("--workspace", type=click.Path(path_type=Path), default=Path(".")),
        click.option("--repository"),
        click.option("--branch"),
        click.option("--revision"),
    )
    for decorator in reversed(decorators):
        function = decorator(function)
    return function


@main.command("index")
@_retrieval_config_options
@_index_options
@click.pass_obj
def index_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Incrementally index a repository, rebuilding when no safe state exists."""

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


@main.command("sync")
@_retrieval_config_options
@_index_options
@click.pass_obj
def sync_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Alias for incremental index synchronization."""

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


@main.command("rebuild")
@_retrieval_config_options
@_index_options
@click.pass_obj
def rebuild_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Replace a repository projection from the canonical source of truth."""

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


@main.command("status")
@_index_options
@click.pass_obj
def status_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    """Show current repository, policy, snapshot and likely sync strategy."""

    _repository_operation(
        settings,
        workspace,
        repository,
        branch,
        revision,
        repository_index_status,
    )


@main.command("inspect")
@_index_options
@click.pass_obj
def inspect_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    """Inspect resolved policy and persisted knowledge distributions."""

    _repository_operation(
        settings,
        workspace,
        repository,
        branch,
        revision,
        inspect_repository_index,
    )


@main.command("dry-run")
@_index_options
@click.pass_obj
def dry_run_command(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
) -> None:
    """Plan the next indexing mutation without writing to Solr."""

    _repository_operation(
        settings,
        workspace,
        repository,
        branch,
        revision,
        dry_run_repository_index,
    )


@main.command("orchestrate")
@_retrieval_config_options
@click.option(
    "--manifest",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    required=True,
)
@click.option("--dry-run", is_flag=True, help="Plan every repository without Solr writes.")
@click.option(
    "--max-concurrency",
    type=click.IntRange(1, MAX_CONCURRENCY),
    default=None,
    help="Override the manifest concurrency bound for this execution.",
)
@click.pass_obj
def orchestrate_command(
    settings: SolrSettings,
    manifest: Path,
    dry_run: bool,
    max_concurrency: int | None,
    config_dir: Path | None,
    context_provider: str,
) -> None:
    """Synchronize a declarative set of repository projections by purpose."""

    def operation() -> dict[str, object]:
        try:
            orchestration = load_repository_orchestration_manifest(manifest)
        except RepositoryOrchestrationError as exc:
            raise KnowledgeSearchError(
                str(exc),
                category="orchestration_invalid",
                metadata={"manifest": str(manifest)},
            ) from exc

        for purpose in orchestration.purposes.values():
            try:
                _settings_for_collection(settings, purpose.collection)
            except KnowledgeSearchError as exc:
                raise KnowledgeSearchError(
                    f"invalid collection for purpose {purpose.name!r}: {exc}",
                    category="orchestration_invalid",
                    metadata={
                        "manifest": str(orchestration.path),
                        "purpose": purpose.name,
                        "collection": purpose.collection,
                    },
                ) from exc

        def run_target(item: PreparedRepositoryTarget) -> object:
            target_settings = _settings_for_collection(
                settings,
                item.purpose.collection,
            )
            if dry_run:
                return dry_run_repository_index(_store(target_settings), item.runtime)
            retrieval = _index_retrieval_config(
                item.materialized.workspace,
                config_dir=config_dir,
                context_provider=context_provider,
            )
            base_store = (
                _store(target_settings)
                if retrieval is None
                else _store(target_settings, retrieval=retrieval)
            )
            bound = bind_indexing_contract_store(base_store, item.runtime.indexer)
            outcome = TargetedGitAwareSolrSynchronizer(
                bound,
                item.runtime.indexer,
            ).sync(item.materialized.workspace)
            storage = getattr(outcome, "storage", None)
            return _sync_mapping(
                outcome.to_mapping(),
                getattr(storage, "snapshot", None),
            )

        payload = orchestrate_repository_indexes(
            orchestration,
            runner=run_target,
            max_concurrency=max_concurrency,
        )
        payload["operation"] = "dry-run" if dry_run else "sync"
        return payload

    _run_orchestration(operation)


@main.command("search")
@_retrieval_config_options
@click.argument("query")
@click.option("--exact", "exact_terms", multiple=True)
@click.option("--hint", "hints", multiple=True)
@click.option("--repository", required=True)
@click.option("--revision", required=True)
@click.option("--knowledge-type", "knowledge_types", multiple=True)
@click.option("--limit", type=click.IntRange(1, 1000), default=80, show_default=True)
@click.option("--workspace", type=click.Path(path_type=Path), default=Path("."))
@click.pass_obj
def search_command(
    settings: SolrSettings,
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
    """Search the active snapshot with explicit revision validation."""

    def operation() -> dict[str, object]:
        retrieval = _index_retrieval_config(
            workspace,
            config_dir=config_dir,
            context_provider=context_provider,
        )
        response = SolrBackend().search(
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
                retrieval=retrieval,
                settings={
                    "url": settings.url,
                    "collection": settings.collection,
                    "timeout_seconds": settings.timeout_seconds,
                    "projection_version": settings.projection_version,
                    "field_boosts": settings.field_boosts,
                    "signal_type_boosts": settings.signal_type_boosts,
                    "batch_size": settings.batch_size,
                },
            ),
            (),
        )
        return response.to_mapping()

    _run(operation)


@main.command("reset")
@click.option("--repository")
@click.option("--all-repositories", is_flag=True)
@click.pass_obj
def reset_command(
    settings: SolrSettings,
    repository: str | None,
    all_repositories: bool,
) -> None:
    """Delete a named local projection, or all projections when explicitly requested."""

    if (repository is None) == (not all_repositories):
        raise click.UsageError("choose exactly one of --repository or --all-repositories")

    def operation() -> dict[str, object]:
        _store(settings).reset(None if all_repositories else repository)
        return {
            "status": "reset",
            "repository": "*" if all_repositories else repository,
        }

    _run(operation)


def _repository_operation(
    settings: SolrSettings,
    workspace: Path,
    repository: str | None,
    branch: str | None,
    revision: str | None,
    operation: _RepositoryOperation,
) -> None:
    def execute() -> object:
        provider = LocalWorkspaceSourceProvider()
        request = RepositorySourceRequest(
            source=workspace,
            repository=repository,
            branch=branch,
            revision=revision,
        )
        with provider.materialize(request) as materialized:
            runtime = _prepare_runtime(materialized)
            return operation(_store(settings), runtime)

    _run(execute)


def _sync(
    settings: SolrSettings,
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
            base_store = (
                _store(settings)
                if retrieval is None
                else _store(settings, retrieval=retrieval)
            )
            store = bind_indexing_contract_store(
                base_store,
                runtime.indexer,
            )
            if rebuild:
                result = SolrKnowledgeIndex(store, runtime.indexer).rebuild(
                    materialized.workspace
                )
                return _sync_mapping(
                    result.to_mapping(),
                    getattr(result, "snapshot", None),
                )
            outcome = TargetedGitAwareSolrSynchronizer(store, runtime.indexer).sync(
                materialized.workspace
            )
            storage = getattr(outcome, "storage", None)
            return _sync_mapping(
                outcome.to_mapping(),
                getattr(storage, "snapshot", None),
            )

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


def _settings_for_collection(
    settings: SolrSettings,
    collection: str,
) -> SolrSettings:
    return SolrSettings.from_mapping(
        {
            "url": settings.url,
            "collection": collection,
            "timeout_seconds": settings.timeout_seconds,
            "projection_version": settings.projection_version,
            "field_boosts": settings.field_boosts,
            "signal_type_boosts": settings.signal_type_boosts,
            "batch_size": settings.batch_size,
            "diagnostic_candidate_window": settings.diagnostic_candidate_window,
        }
    )


def _sync_mapping(
    payload: dict[str, object],
    snapshot: object,
) -> dict[str, object]:
    if isinstance(snapshot, SolrIndexSnapshot):
        payload["snapshot"] = snapshot_mapping(snapshot)
    return payload


def _index_retrieval_config(
    workspace: Path,
    *,
    config_dir: Path | None,
    context_provider: str,
) -> RetrievalConfig | None:
    config = load_config(
        workspace,
        config_dir=config_dir,
        include_global=False,
    )
    definition = config.context_providers.get(context_provider)
    if definition is None:
        raise KnowledgeSearchError(
            "Solr indexing retrieval provider is not configured",
            category="schema_mismatch",
            metadata={"context_provider": context_provider},
        )
    if definition.adapter != "knowledge-search":
        raise KnowledgeSearchError(
            "Solr indexing retrieval provider must use knowledge-search adapter",
            category="schema_mismatch",
            metadata={
                "context_provider": context_provider,
                "adapter": definition.adapter,
            },
        )
    backend = str(definition.settings.get("backend", "")).strip()
    # This CLI remains an internal indexer. Accept a FetchCore serving binding
    # only to reuse its neutral retrieval configuration; do not invoke FetchCore
    # or silently select a different indexing implementation here.
    if backend not in {"solr", "fetchcore-solr"}:
        raise KnowledgeSearchError(
            "Solr indexing retrieval provider must target a Solr serving backend",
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
            "Solr indexing retrieval policy must be an object",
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
    settings: SolrSettings,
    *,
    retrieval: RetrievalConfig | None = None,
) -> SolrIndexStore:
    embedding_provider = (
        None
        if retrieval is None or not retrieval.dense.enabled
        else solr_embedding_provider(retrieval)
    )
    return SolrIndexStore(
        UrllibSolrTransport(settings),
        settings,
        embedding_provider=embedding_provider,
    )


def _run(operation: Callable[[], object]) -> None:
    try:
        result = operation()
    except KnowledgeSearchError as exc:
        details = f" metadata={json.dumps(exc.metadata, sort_keys=True)}" if exc.metadata else ""
        raise click.ClickException(f"{exc.category}: {exc}{details}") from exc
    click.echo(json.dumps(result, indent=2, sort_keys=True))


def _run_orchestration(operation: Callable[[], object]) -> None:
    try:
        result = operation()
    except KnowledgeSearchError as exc:
        details = f" metadata={json.dumps(exc.metadata, sort_keys=True)}" if exc.metadata else ""
        raise click.ClickException(f"{exc.category}: {exc}{details}") from exc
    click.echo(json.dumps(result, indent=2, sort_keys=True))
    if isinstance(result, dict) and result.get("status") in {"failed", "partial_failure"}:
        raise click.exceptions.Exit(1)


if __name__ == "__main__":
    main()
