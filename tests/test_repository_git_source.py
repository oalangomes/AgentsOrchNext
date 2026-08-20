from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agentsorch.knowledge.repository.git_source import GitRepositorySourceProvider
from agentsorch.knowledge.repository.orchestration import (
    load_repository_orchestration_manifest,
    orchestrate_repository_indexes,
)
from agentsorch.knowledge.repository.orchestration_manifest import RepositoryOrchestrationError
from agentsorch.knowledge.repository.sources import RepositorySourceRequest


def _git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _remote_fixture(tmp_path: Path) -> tuple[Path, Path, str]:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=main", str(remote)],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "init", "--initial-branch=main", str(work)],
        check=True,
        capture_output=True,
        text=True,
    )
    _git(work, "config", "user.email", "agentsorch@example.test")
    _git(work, "config", "user.name", "AgentsOrch Test")
    (work / "service.py").write_text("value = 1\n", encoding="utf-8")
    _git(work, "add", "service.py")
    _git(work, "commit", "-m", "initial")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "push", "-u", "origin", "main")
    return remote, work, _git(work, "rev-parse", "HEAD")


def _push_change(work: Path, value: int) -> str:
    (work / "service.py").write_text(f"value = {value}\n", encoding="utf-8")
    _git(work, "add", "service.py")
    _git(work, "commit", "-m", f"value {value}")
    _git(work, "push", "origin", "main")
    return _git(work, "rev-parse", "HEAD")


def test_git_provider_materializes_exact_revision_and_cleans_worktree(tmp_path: Path) -> None:
    remote, _, revision = _remote_fixture(tmp_path)
    provider = GitRepositorySourceProvider(cache_root=tmp_path / "cache")

    with provider.materialize(
        RepositorySourceRequest(
            source=str(remote),
            repository="acme/widgets",
            branch="main",
        )
    ) as materialized:
        workspace = materialized.workspace
        assert workspace.exists()
        assert materialized.repository == "acme/widgets"
        assert materialized.branch == "main"
        assert materialized.revision == revision
        assert materialized.provider == "git"
        assert materialized.source_ref == f"git:acme/widgets@{revision}"
        assert (workspace / "service.py").read_text(encoding="utf-8") == "value = 1\n"
        assert _git(workspace, "rev-parse", "HEAD") == revision

    assert not workspace.exists()
    mirrors = list((tmp_path / "cache/git").glob("*.git"))
    assert len(mirrors) == 1


def test_git_provider_reuses_mirror_and_preserves_history_for_delta(tmp_path: Path) -> None:
    remote, work, first_revision = _remote_fixture(tmp_path)
    provider = GitRepositorySourceProvider(cache_root=tmp_path / "cache")
    request = RepositorySourceRequest(
        source=str(remote),
        repository="acme/widgets",
        branch="main",
    )

    with provider.materialize(request) as first:
        assert first.revision == first_revision

    second_revision = _push_change(work, 2)
    with provider.materialize(request) as second:
        assert second.revision == second_revision
        assert (second.workspace / "service.py").read_text(encoding="utf-8") == "value = 2\n"
        assert _git(
            second.workspace,
            "diff",
            "--name-only",
            first_revision,
            second_revision,
        ) == "service.py"
        _git(second.workspace, "cat-file", "-e", f"{first_revision}^{{commit}}")

    mirrors = list((tmp_path / "cache/git").glob("*.git"))
    assert len(mirrors) == 1


def test_git_provider_can_pin_previous_revision_after_remote_advances(tmp_path: Path) -> None:
    remote, work, first_revision = _remote_fixture(tmp_path)
    provider = GitRepositorySourceProvider(cache_root=tmp_path / "cache")
    _push_change(work, 2)

    with provider.materialize(
        RepositorySourceRequest(
            source=str(remote),
            repository="acme/widgets",
            branch="main",
            revision=first_revision,
        )
    ) as materialized:
        assert materialized.revision == first_revision
        assert (materialized.workspace / "service.py").read_text(encoding="utf-8") == "value = 1\n"


def test_git_manifest_uses_default_provider_registry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    remote, _, revision = _remote_fixture(tmp_path)
    manifest_path = tmp_path / "repositories.yaml"
    manifest_path.write_text(
        f"""
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: widgets
    purpose: code
    repository: acme/widgets
    branch: main
    source:
      provider: git
      url: {remote}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    manifest = load_repository_orchestration_manifest(manifest_path)
    assert manifest.repositories[0].provider == "git"
    assert manifest.repositories[0].source == str(remote)
    monkeypatch.setenv("AGENTSORCH_REPOSITORY_CACHE", str(tmp_path / "cache"))

    def runner(item: object) -> object:
        assert item.materialized.provider == "git"  # type: ignore[attr-defined]
        assert item.runtime.repository == "acme/widgets"  # type: ignore[attr-defined]
        assert item.runtime.revision == revision  # type: ignore[attr-defined]
        return {"revision": item.runtime.revision}  # type: ignore[attr-defined]

    payload = orchestrate_repository_indexes(
        manifest,
        runner=runner,  # type: ignore[arg-type]
    )

    assert payload["status"] == "succeeded"
    repositories = payload["repositories"]
    assert isinstance(repositories, list)
    assert repositories[0]["result"] == {"revision": revision}


def test_git_manifest_rejects_http_credentials(tmp_path: Path) -> None:
    manifest_path = tmp_path / "repositories.yaml"
    manifest_path.write_text(
        """
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: widgets
    purpose: code
    source:
      provider: git
      url: https://secret-token@github.com/acme/widgets.git
""".strip()
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(RepositoryOrchestrationError, match="must not embed HTTP credentials"):
        load_repository_orchestration_manifest(manifest_path)


def test_git_manifest_rejects_path_locator_for_git_provider(tmp_path: Path) -> None:
    manifest_path = tmp_path / "repositories.yaml"
    manifest_path.write_text(
        """
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: widgets
    purpose: code
    source:
      provider: git
      path: ./widgets
""".strip()
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(RepositoryOrchestrationError, match="git source uses 'url'"):
        load_repository_orchestration_manifest(manifest_path)
