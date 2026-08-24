from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository import sources as repository_sources
from agentsorch.knowledge.repository.sources import (
    LocalWorkspaceSourceProvider,
    MaterializedRepository,
    RepositorySourceRequest,
    repository_identity_from_remote,
)


def test_repository_identity_from_common_git_remotes() -> None:
    assert repository_identity_from_remote(
        "https://github.com/acme/widgets.git", fallback="fallback"
    ) == "acme/widgets"
    assert repository_identity_from_remote(
        "ssh://git@github.com/acme/widgets.git", fallback="fallback"
    ) == "acme/widgets"
    assert repository_identity_from_remote(
        "git@github.com:acme/widgets.git", fallback="fallback"
    ) == "acme/widgets"


def test_local_workspace_provider_resolves_git_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    values = {
        ("remote", "get-url", "origin"): "git@github.com:acme/widgets.git",
        ("branch", "--show-current"): "feature/source-provider",
        ("rev-parse", "HEAD"): "abc123",
    }
    monkeypatch.setattr(
        repository_sources,
        "_git_value",
        lambda workspace, args: values.get(tuple(args)),
    )

    provider = LocalWorkspaceSourceProvider()
    with provider.materialize(RepositorySourceRequest(source=tmp_path)) as materialized:
        assert materialized.workspace == tmp_path.resolve()
        assert materialized.repository == "acme/widgets"
        assert materialized.branch == "feature/source-provider"
        assert materialized.revision == "abc123"
        assert materialized.provider == "local-workspace"
        assert materialized.source_ref == tmp_path.resolve().as_uri()
        assert materialized.revision_scheme == "git"
        assert materialized.source_checksum is None


def test_local_workspace_provider_preserves_explicit_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        repository_sources,
        "_git_value",
        lambda workspace, args: pytest.fail("git metadata should not be needed for overrides"),
    )

    request = RepositorySourceRequest(
        source=tmp_path,
        repository="explicit/repository",
        branch="release",
        revision="deadbeef",
    )
    with LocalWorkspaceSourceProvider().materialize(request) as materialized:
        assert materialized.repository == "explicit/repository"
        assert materialized.branch == "release"
        assert materialized.revision == "deadbeef"
        assert materialized.revision_scheme == "explicit"


def test_local_workspace_without_git_revision_is_explicitly_unversioned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repository_sources, "_git_value", lambda workspace, args: None)

    with LocalWorkspaceSourceProvider().materialize(
        RepositorySourceRequest(source=tmp_path, repository="local/example")
    ) as materialized:
        assert materialized.revision is None
        assert materialized.revision_scheme == "unversioned"


def test_materialized_repository_rejects_empty_revision_evidence(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="revision_scheme"):
        MaterializedRepository(
            workspace=tmp_path,
            repository="example/repo",
            branch=None,
            revision=None,
            provider="test",
            source_ref="test://repo",
            revision_scheme="",
        )
    with pytest.raises(ValueError, match="source_checksum"):
        MaterializedRepository(
            workspace=tmp_path,
            repository="example/repo",
            branch=None,
            revision="1",
            provider="test",
            source_ref="test://repo",
            source_checksum="",
        )


def test_local_workspace_provider_rejects_non_directory(tmp_path: Path) -> None:
    file_path = tmp_path / "not-a-repository"
    file_path.write_text("content", encoding="utf-8")

    with (
        pytest.raises(ValueError, match="repository workspace is not a directory"),
        LocalWorkspaceSourceProvider().materialize(
            RepositorySourceRequest(source=file_path)
        ),
    ):
        pass
