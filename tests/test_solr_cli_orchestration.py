from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from agentsorch.solr_cli import main


def test_orchestrate_dry_run_accepts_disabled_manifest_without_solr_access(
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "repositories.yaml"
    manifest.write_text(
        """
version: 1
max_concurrency: 2
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: disabled-repository
    enabled: false
    purpose: code
    source:
      provider: local-workspace
      path: ./missing
""".strip()
        + "\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        main,
        ["orchestrate", "--manifest", str(manifest), "--dry-run"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["operation"] == "dry-run"
    assert payload["status"] == "succeeded"
    assert payload["summary"] == {
        "failed": 0,
        "skipped": 1,
        "succeeded": 0,
        "total": 1,
    }
    assert payload["repositories"][0]["status"] == "skipped"


def test_orchestrate_returns_nonzero_when_a_repository_fails_preparation(
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "repositories.yaml"
    manifest.write_text(
        """
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: missing-repository
    purpose: code
    source:
      provider: local-workspace
      path: ./missing
""".strip()
        + "\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        main,
        ["orchestrate", "--manifest", str(manifest), "--dry-run"],
    )

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["operation"] == "dry-run"
    assert payload["status"] == "failed"
    assert payload["summary"]["failed"] == 1
    assert payload["repositories"][0]["phase"] == "prepare"


def test_orchestrate_emits_complete_json_and_returns_nonzero_on_partial_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "available"
    workspace.mkdir()
    (workspace / "README.md").write_text("# available\n", encoding="utf-8")
    manifest = tmp_path / "repositories.yaml"
    manifest.write_text(
        f"""
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: agentsorch-code
repositories:
  - name: available
    purpose: code
    source:
      provider: local-workspace
      path: {workspace}
  - name: missing
    purpose: code
    source:
      provider: local-workspace
      path: {tmp_path / 'missing'}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "agentsorch.solr_cli.dry_run_repository_index",
        lambda store, runtime: {"repository": runtime.repository},
    )

    result = CliRunner().invoke(
        main,
        ["orchestrate", "--manifest", str(manifest), "--dry-run"],
    )

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["operation"] == "dry-run"
    assert payload["status"] == "partial_failure"
    assert payload["summary"] == {
        "failed": 1,
        "skipped": 0,
        "succeeded": 1,
        "total": 2,
    }
    assert [item["status"] for item in payload["repositories"]] == [
        "succeeded",
        "failed",
    ]


def test_orchestrate_rejects_invalid_collection_before_execution(tmp_path: Path) -> None:
    manifest = tmp_path / "repositories.yaml"
    manifest.write_text(
        """
version: 1
purposes:
  code:
    projection:
      backend: solr
      collection: "invalid collection"
repositories:
  - name: disabled-repository
    enabled: false
    purpose: code
    source:
      provider: local-workspace
      path: ./missing
""".strip()
        + "\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        main,
        ["orchestrate", "--manifest", str(manifest), "--dry-run"],
    )

    assert result.exit_code == 1
    assert "orchestration_invalid" in result.output
    assert "invalid collection" in result.output
