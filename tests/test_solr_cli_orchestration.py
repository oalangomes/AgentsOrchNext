from __future__ import annotations

import json
from pathlib import Path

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
