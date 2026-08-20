from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository import sources as repository_sources
from agentsorch.knowledge.repository.sources import (
    LocalWorkspaceSourceProvider,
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
