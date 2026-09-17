from __future__ import annotations

import json
from collections.abc import Mapping

from click.testing import CliRunner

import agentsorch.knowledge.backends.qdrant_vector as qdrant_backend
from agentsorch import qdrant_cli
from agentsorch.knowledge.backends.qdrant_vector import (
    QdrantVectorCleanupResult,
    QdrantVectorCollectionState,
    QdrantVectorIndexStore,
    QdrantVectorSettings,
)


class NoEmbeddingProvider:
    provider_id = "no-embedding"
    model_id = "no-embedding"

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        raise AssertionError("collection lifecycle operations must not request embeddings")


class CollectionLifecycleTransport:
    def __init__(
        self,
        *,
        collections: set[str],
        aliases: dict[str, str],
        alias_reads: list[dict[str, str]] | None = None,
    ) -> None:
        self.collections = set(collections)
        self.aliases = dict(aliases)
        self.alias_reads = list(alias_reads or [])
        self.calls: list[tuple[str, str, object | None]] = []

    def request(
        self,
        method: str,
        path: str,
        payload: object | None = None,
    ) -> dict[str, object]:
        self.calls.append((method, path, payload))
        if method == "GET" and path == "collections":
            return {
                "result": {
                    "collections": [
                        {"name": name} for name in sorted(self.collections)
                    ]
                }
            }
        if method == "GET" and path == "aliases":
            aliases = (
                self.alias_reads.pop(0)
                if self.alias_reads
                else self.aliases
            )
            return {
                "result": {
                    "aliases": [
                        {
                            "alias_name": alias,
                            "collection_name": collection,
                        }
                        for alias, collection in sorted(aliases.items())
                    ]
                }
            }
        if method == "POST" and path == "collections/aliases":
            assert isinstance(payload, Mapping)
            actions = payload.get("actions")
            assert isinstance(actions, list)
            for action in actions:
                assert isinstance(action, Mapping)
                delete_alias = action.get("delete_alias")
                if isinstance(delete_alias, Mapping):
                    self.aliases.pop(str(delete_alias["alias_name"]), None)
                create_alias = action.get("create_alias")
                if isinstance(create_alias, Mapping):
                    self.aliases[str(create_alias["alias_name"])] = str(
                        create_alias["collection_name"]
                    )
            return {"status": "ok"}
        if method == "DELETE" and path.startswith("collections/"):
            collection = path.removeprefix("collections/")
            self.collections.discard(collection)
            return {"status": "ok"}
        raise AssertionError(f"unexpected request: {method} {path} {payload!r}")


def _settings() -> QdrantVectorSettings:
    return QdrantVectorSettings.from_mapping(
        {
            "collection": "agentsorch-vector",
            "embedding_model": "fixture-model",
        }
    )


def _alias(settings: QdrantVectorSettings, repository: str) -> str:
    return qdrant_backend._repository_alias(settings, repository)


def _store(
    settings: QdrantVectorSettings,
    transport: CollectionLifecycleTransport,
) -> QdrantVectorIndexStore:
    return QdrantVectorIndexStore(
        transport,
        settings,
        NoEmbeddingProvider(),
        clock=lambda: "2026-09-02T00:00:00+00:00",
    )


def test_collection_inventory_distinguishes_active_orphans_and_other_repositories() -> None:
    settings = _settings()
    repository = "example/repo"
    other_repository = "example/other"
    alias = _alias(settings, repository)
    other_alias = _alias(settings, other_repository)
    ablation_settings = QdrantVectorSettings.from_mapping(
        {
            "collection": "agentsorch-vector-ablation-raw",
            "embedding_model": "fixture-model",
        }
    )
    ablation_alias = _alias(ablation_settings, repository)
    active = f"{alias}-rev-corpus-active"
    orphan_a = f"{alias}-rev-corpus-old-a"
    orphan_b = f"{alias}-rev-corpus-old-b"
    other = f"{other_alias}-rev-corpus-other"
    ablation = f"{ablation_alias}-rev-corpus-arm"
    unrelated = "unrelated-collection"
    transport = CollectionLifecycleTransport(
        collections={active, orphan_a, orphan_b, other, ablation, unrelated},
        aliases={alias: active, other_alias: other, ablation_alias: ablation},
    )

    state = _store(settings, transport).inspect_collections(repository)

    assert state == QdrantVectorCollectionState(
        repository=repository,
        alias=alias,
        active_collection=active,
        owned_collections=tuple(sorted((active, orphan_a, orphan_b))),
        orphaned_collections=tuple(sorted((orphan_a, orphan_b))),
    )
    assert ablation in transport.collections
    assert not any(method == "DELETE" for method, _, _ in transport.calls)


def test_orphan_cleanup_preserves_active_generation_and_is_idempotent() -> None:
    settings = _settings()
    repository = "example/repo"
    other_repository = "example/other"
    alias = _alias(settings, repository)
    other_alias = _alias(settings, other_repository)
    ablation_settings = QdrantVectorSettings.from_mapping(
        {
            "collection": "agentsorch-vector-ablation-raw",
            "embedding_model": "fixture-model",
        }
    )
    ablation_alias = _alias(ablation_settings, repository)
    active = f"{alias}-rev-corpus-active"
    orphan_a = f"{alias}-rev-corpus-old-a"
    orphan_b = f"{alias}-rev-corpus-old-b"
    other = f"{other_alias}-rev-corpus-other"
    ablation = f"{ablation_alias}-rev-corpus-arm"
    transport = CollectionLifecycleTransport(
        collections={active, orphan_a, orphan_b, other, ablation},
        aliases={alias: active, other_alias: other, ablation_alias: ablation},
    )
    store = _store(settings, transport)

    first = store.cleanup_orphans(repository)
    second = store.cleanup_orphans(repository)

    assert first == QdrantVectorCleanupResult(
        repository=repository,
        alias=alias,
        active_collection=active,
        deleted_collections=tuple(sorted((orphan_a, orphan_b))),
        remaining_orphaned_collections=(),
    )
    assert second.deleted_collections == ()
    assert second.remaining_orphaned_collections == ()
    assert active in transport.collections
    assert other in transport.collections
    assert ablation in transport.collections
    assert orphan_a not in transport.collections
    assert orphan_b not in transport.collections


def test_cleanup_rechecks_alias_before_delete_when_orphan_becomes_active() -> None:
    settings = _settings()
    repository = "example/repo"
    alias = _alias(settings, repository)
    initially_active = f"{alias}-rev-corpus-current"
    candidate = f"{alias}-rev-corpus-candidate"
    transport = CollectionLifecycleTransport(
        collections={initially_active, candidate},
        aliases={alias: candidate},
        alias_reads=[
            {alias: initially_active},
            {alias: candidate},
            {alias: candidate},
        ],
    )

    result = _store(settings, transport).cleanup_orphans(repository)

    assert result.deleted_collections == ()
    assert result.active_collection == candidate
    assert result.remaining_orphaned_collections == (initially_active,)
    assert candidate in transport.collections
    assert not any(
        method == "DELETE" and path == f"collections/{candidate}"
        for method, path, _ in transport.calls
    )


def test_reset_removes_active_and_orphaned_generations_without_crossing_repository() -> None:
    settings = _settings()
    repository = "example/repo"
    other_repository = "example/other"
    alias = _alias(settings, repository)
    other_alias = _alias(settings, other_repository)
    active = f"{alias}-rev-corpus-active"
    orphan = f"{alias}-rev-corpus-old"
    other = f"{other_alias}-rev-corpus-other"
    transport = CollectionLifecycleTransport(
        collections={active, orphan, other},
        aliases={alias: active, other_alias: other},
    )
    store = _store(settings, transport)

    store.reset(repository)
    store.reset(repository)

    assert alias not in transport.aliases
    assert other_alias in transport.aliases
    assert active not in transport.collections
    assert orphan not in transport.collections
    assert other in transport.collections


class StubLifecycleStore:
    def __init__(self) -> None:
        self.cleanup_calls = 0

    def inspect_collections(self, repository: str) -> QdrantVectorCollectionState:
        return QdrantVectorCollectionState(
            repository=repository,
            alias="agentsorch-vector-repository",
            active_collection="agentsorch-vector-repository-active",
            owned_collections=(
                "agentsorch-vector-repository-active",
                "agentsorch-vector-repository-orphan",
            ),
            orphaned_collections=("agentsorch-vector-repository-orphan",),
        )

    def cleanup_orphans(self, repository: str) -> QdrantVectorCleanupResult:
        self.cleanup_calls += 1
        return QdrantVectorCleanupResult(
            repository=repository,
            alias="agentsorch-vector-repository",
            active_collection="agentsorch-vector-repository-active",
            deleted_collections=("agentsorch-vector-repository-orphan",),
            remaining_orphaned_collections=(),
        )


def test_cli_cleanup_is_dry_run_by_default(monkeypatch) -> None:
    store = StubLifecycleStore()
    monkeypatch.setattr(qdrant_cli, "_store", lambda settings: store)
    runner = CliRunner()

    cleanup = runner.invoke(
        qdrant_cli.main,
        ["cleanup", "--repository", "example/repo"],
    )

    assert cleanup.exit_code == 0
    payload = json.loads(cleanup.output)
    assert payload["status"] == "dry-run"
    assert payload["collection_prefix"] == "agentsorch-vector"
    assert payload["planned_deletions"] == [
        "agentsorch-vector-repository-orphan"
    ]
    assert store.cleanup_calls == 0


def test_cli_reports_collection_inventory_and_applied_cleanup_result(
    monkeypatch,
) -> None:
    store = StubLifecycleStore()
    monkeypatch.setattr(qdrant_cli, "_store", lambda settings: store)
    runner = CliRunner()

    inventory = runner.invoke(
        qdrant_cli.main,
        ["collections", "--repository", "example/repo"],
    )
    cleanup = runner.invoke(
        qdrant_cli.main,
        ["cleanup", "--repository", "example/repo", "--apply"],
    )

    assert inventory.exit_code == 0
    assert cleanup.exit_code == 0
    inventory_payload = json.loads(inventory.output)
    cleanup_payload = json.loads(cleanup.output)
    assert inventory_payload["active_collection"] == (
        "agentsorch-vector-repository-active"
    )
    assert inventory_payload["orphaned_collections"] == [
        "agentsorch-vector-repository-orphan"
    ]
    assert cleanup_payload["status"] == "applied"
    assert cleanup_payload["collection_prefix"] == "agentsorch-vector"
    assert cleanup_payload["deleted_collections"] == [
        "agentsorch-vector-repository-orphan"
    ]
    assert cleanup_payload["remaining_orphaned_collections"] == []
    assert store.cleanup_calls == 1
