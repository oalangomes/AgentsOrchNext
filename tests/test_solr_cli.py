from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from click.testing import CliRunner

from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchResponse,
    SearchScope,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexer
from agentsorch.solr_cli import main


class FixtureStore:
    def __init__(self) -> None:
        self.reset_repository: str | None = "not-called"
        self.schema_validated = False

    def health(self) -> dict[str, object]:
        return {"status": "OK"}

    def validate_schema(self) -> None:
        self.schema_validated = True

    def reset(self, repository: str | None = None) -> None:
        self.reset_repository = repository


def test_bootstrap_validates_health_and_schema(monkeypatch: object) -> None:
    store = FixtureStore()
    monkeypatch.setattr("agentsorch.solr_cli._store", lambda _: store)  # type: ignore[attr-defined]

    result = CliRunner().invoke(main, ["bootstrap"])

    assert result.exit_code == 0
    assert store.schema_validated is True
    assert json.loads(result.output)["status"] == "ready"


def test_reset_requires_explicit_scope_and_supports_repository(monkeypatch: object) -> None:
    store = FixtureStore()
    monkeypatch.setattr("agentsorch.solr_cli._store", lambda _: store)  # type: ignore[attr-defined]
    runner = CliRunner()

    missing = runner.invoke(main, ["reset"])
    scoped = runner.invoke(main, ["reset", "--repository", "example/repo"])

    assert missing.exit_code == 2
    assert "choose exactly one" in missing.output
    assert scoped.exit_code == 0
    assert store.reset_repository == "example/repo"


def test_search_requires_revision_and_emits_backend_response(monkeypatch: object) -> None:
    captured: dict[str, object] = {}

    class FixtureBackend:
        def search(self, intent: object, scope: object, requirements: object) -> object:
            captured["intent"] = intent
            captured["scope"] = scope
            captured["requirements"] = requirements
            return KnowledgeSearchResponse(backend="solr", status="not_found")

    monkeypatch.setattr("agentsorch.solr_cli.SolrBackend", FixtureBackend)  # type: ignore[attr-defined]
    runner = CliRunner()
    missing = runner.invoke(
        main,
        ["search", "order", "--repository", "example/repo"],
    )
    result = runner.invoke(
        main,
        [
            "search",
            "order history",
            "--exact",
            "get_order_history",
            "--repository",
            "example/repo",
            "--revision",
            "rev-a",
            "--limit",
            "80",
        ],
    )

    assert missing.exit_code == 2
    assert result.exit_code == 0
    assert json.loads(result.output)["backend"] == "solr"
    scope = cast(SearchScope, captured["scope"])
    assert scope.max_results == 80
    assert scope.revision == "rev-a"


def test_search_loads_same_neutral_retrieval_policy_as_indexing(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        (
            "context_providers:\n"
            "  solr-knowledge:\n"
            "    settings:\n"
            "      backend: solr\n"
            "      retrieval:\n"
            "        dense:\n"
            "          enabled: true\n"
            "          embedding:\n"
            "            provider: ollama\n"
            "            model: embeddinggemma\n"
            "        hybrid:\n"
            "          enabled: true\n"
            "          strategy: rrf\n"
        ),
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    class FixtureBackend:
        def search(self, intent: object, scope: object, requirements: object) -> object:
            captured["scope"] = scope
            return KnowledgeSearchResponse(backend="solr", status="not_found")

    monkeypatch.setattr("agentsorch.solr_cli.SolrBackend", FixtureBackend)  # type: ignore[attr-defined]

    result = CliRunner().invoke(
        main,
        [
            "search",
            "order history",
            "--repository",
            "example/repo",
            "--revision",
            "rev-a",
            "--workspace",
            str(tmp_path),
            "--config-dir",
            str(config_dir),
            "--context-provider",
            "solr-knowledge",
        ],
    )

    assert result.exit_code == 0
    scope = cast(SearchScope, captured["scope"])
    assert scope.retrieval is not None
    assert scope.retrieval.mode == "hybrid"
    assert scope.retrieval.dense.embedding.provider == "ollama"
    assert scope.retrieval.dense.embedding.model == "embeddinggemma"


def test_index_and_rebuild_select_the_expected_lifecycle_operation(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    modes: list[str] = []

    class FixtureLifecycle:
        def __init__(self, store: object, indexer: object) -> None:
            pass

        def sync(self, workspace: Path) -> object:
            modes.append(f"sync:{workspace}")
            return SimpleNamespace(to_mapping=lambda: {"mode": "incremental"})

        def rebuild(self, workspace: Path) -> object:
            modes.append(f"rebuild:{workspace}")
            return SimpleNamespace(to_mapping=lambda: {"mode": "full_rebuild"})

    monkeypatch.setattr("agentsorch.solr_cli._store", lambda _: FixtureStore())  # type: ignore[attr-defined]
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "agentsorch.solr_cli.TargetedGitAwareSolrSynchronizer", FixtureLifecycle
    )
    monkeypatch.setattr("agentsorch.solr_cli.SolrKnowledgeIndex", FixtureLifecycle)  # type: ignore[attr-defined]
    runner = CliRunner()

    indexed = runner.invoke(main, ["index", "--workspace", str(tmp_path)])
    rebuilt = runner.invoke(main, ["rebuild", "--workspace", str(tmp_path)])

    assert indexed.exit_code == 0
    assert rebuilt.exit_code == 0
    assert [json.loads(indexed.output)["mode"], json.loads(rebuilt.output)["mode"]] == [
        "incremental",
        "full_rebuild",
    ]
    assert modes == [f"sync:{tmp_path}", f"rebuild:{tmp_path}"]


def test_rebuild_loads_neutral_retrieval_policy_for_vector_indexing(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "benchmark-config"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        (
            "context_providers:\n"
            "  solr-knowledge:\n"
            "    settings:\n"
            "      backend: solr\n"
            "      retrieval:\n"
            "        dense:\n"
            "          enabled: true\n"
            "          embedding:\n"
            "            provider: fake-embedding\n"
            "            model: fixture-model\n"
            "        hybrid:\n"
            "          enabled: false\n"
            "          strategy: rrf\n"
        ),
        encoding="utf-8",
    )
    marker = object()
    captured: dict[str, object] = {}

    class FixtureLifecycle:
        def __init__(self, store: object, indexer: object) -> None:
            captured["store"] = store

        def rebuild(self, workspace: Path) -> object:
            return SimpleNamespace(
                to_mapping=lambda: {"mode": "full_rebuild"},
                snapshot=None,
            )

    monkeypatch.setattr(  # type: ignore[attr-defined]
        "agentsorch.solr_cli.solr_embedding_provider",
        lambda retrieval: marker,
    )
    monkeypatch.setattr("agentsorch.solr_cli.SolrKnowledgeIndex", FixtureLifecycle)  # type: ignore[attr-defined]

    result = CliRunner().invoke(
        main,
        [
            "rebuild",
            "--workspace",
            str(tmp_path),
            "--config-dir",
            str(config_dir),
            "--context-provider",
            "solr-knowledge",
        ],
    )

    assert result.exit_code == 0
    store = captured["store"]
    assert store.embedding_provider is marker


def test_index_loads_repository_policy_before_building_indexer(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    policy_path = tmp_path / ".agentsorch/indexing.yaml"
    policy_path.parent.mkdir(parents=True)
    policy_path.write_text(
        """
version: 1
limits:
  max_files: 17
chunking:
  max_lines: 40
  overlap_lines: 5
extractors:
  enabled:
    - javascript
""".strip()
        + "\n",
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    class FixtureLifecycle:
        def __init__(self, store: object, indexer: RepositoryIndexer) -> None:
            captured["indexer"] = indexer

        def sync(self, workspace: Path) -> object:
            return SimpleNamespace(to_mapping=lambda: {"mode": "incremental"})

    monkeypatch.setattr("agentsorch.solr_cli._store", lambda _: FixtureStore())  # type: ignore[attr-defined]
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "agentsorch.solr_cli.TargetedGitAwareSolrSynchronizer", FixtureLifecycle
    )

    result = CliRunner().invoke(
        main,
        [
            "index",
            "--workspace",
            str(tmp_path),
            "--repository",
            "example/repo",
        ],
    )

    assert result.exit_code == 0
    indexer = cast(RepositoryIndexer, captured["indexer"])
    assert indexer.config.repository == "example/repo"
    assert indexer.config.max_files == 17
    assert indexer.config.max_chunk_lines == 40
    assert indexer.config.chunk_overlap_lines == 5
    assert "javascript" in indexer.symbol_extractors
    assert "typescript" not in indexer.symbol_extractors
    assert "java" not in indexer.symbol_extractors


def test_index_reports_invalid_repository_policy_without_touching_solr(
    tmp_path: Path,
) -> None:
    policy_path = tmp_path / ".agentsorch/indexing.yaml"
    policy_path.parent.mkdir(parents=True)
    policy_path.write_text("version: 99\n", encoding="utf-8")

    result = CliRunner().invoke(
        main,
        ["index", "--workspace", str(tmp_path), "--repository", "example/repo"],
    )

    assert result.exit_code == 1
    assert "index_policy_invalid" in result.output
    assert "unsupported indexing policy version" in result.output


def test_cli_reports_stable_solr_error_category(monkeypatch: object) -> None:
    class FailingStore(FixtureStore):
        def health(self) -> dict[str, object]:
            raise KnowledgeSearchError(
                "service unavailable",
                category="unavailable",
                metadata={"operation": "ping"},
            )

    monkeypatch.setattr("agentsorch.solr_cli._store", lambda _: FailingStore())  # type: ignore[attr-defined]

    result = CliRunner().invoke(main, ["health"])

    assert result.exit_code == 1
    assert "unavailable: service unavailable" in result.output
    assert '\"operation\": \"ping\"' in result.output


def test_legacy_solr_indexer_accepts_fetchcore_serving_binding_as_policy_only(
    tmp_path: Path,
) -> None:
    """A migrated serving configuration must not break legacy indexing diagnostics."""
    from agentsorch.solr_cli import _index_retrieval_config

    assert (
        _index_retrieval_config(
            tmp_path,
            config_dir=None,
            context_provider="solr-knowledge",
        )
        is None
    )


def test_legacy_solr_indexer_rejects_unrelated_retrieval_backend(
    tmp_path: Path,
) -> None:
    """An unrelated serving backend cannot be mistaken for legacy Solr indexing."""
    import pytest

    from agentsorch.solr_cli import _index_retrieval_config

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        "context_providers:\n"
        "  solr-knowledge:\n"
        "    settings:\n"
        "      backend: opensearch\n",
        encoding="utf-8",
    )

    with pytest.raises(KnowledgeSearchError) as exc:
        _index_retrieval_config(
            tmp_path,
            config_dir=config_dir,
            context_provider="solr-knowledge",
        )

    assert exc.value.category == "schema_mismatch"
