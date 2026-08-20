from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from agentsorch.solr_cli import main


def test_status_inspect_and_dry_run_are_registered_repository_operations(
    monkeypatch: object,
    tmp_path: Path,
) -> None:
    operations: list[str] = []

    def capture(
        settings: object,
        workspace: Path,
        repository: str | None,
        branch: str | None,
        revision: str | None,
        operation: object,
    ) -> None:
        del settings, repository, branch, revision
        assert workspace == tmp_path
        operations.append(operation.__name__)  # type: ignore[attr-defined]

    monkeypatch.setattr(  # type: ignore[attr-defined]
        "agentsorch.solr_cli._repository_operation",
        capture,
    )
    runner = CliRunner()

    status = runner.invoke(main, ["status", "--workspace", str(tmp_path)])
    inspect = runner.invoke(main, ["inspect", "--workspace", str(tmp_path)])
    dry_run = runner.invoke(main, ["dry-run", "--workspace", str(tmp_path)])

    assert status.exit_code == 0
    assert inspect.exit_code == 0
    assert dry_run.exit_code == 0
    assert operations == [
        "repository_index_status",
        "inspect_repository_index",
        "dry_run_repository_index",
    ]
