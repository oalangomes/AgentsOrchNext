from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from agentsorch.cli import main


def test_cli_plan_infers_test_flow(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "plan",
            "cobrir os testes da classe PaymentService",
            "--constraint",
            "alterar somente testes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "flow: test_coverage" in result.output
    assert "target: PaymentService" in result.output
    assert "alterar somente testes" in result.output


def test_cli_ask_dry_run_materializes_context_and_audit(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "ask",
            "cobrir testes",
            "--intent",
            "tests",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "status: succeeded" in result.output
    runs = list((tmp_path / ".agentsorch" / "runs").iterdir())
    assert len(runs) == 1
    assert (runs[0] / "result.yaml").is_file()
    assert (runs[0] / "context" / "implementation.yaml").is_file()


def test_cli_reports_policy_error_without_traceback(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "plan",
            "cobrir testes",
            "--intent",
            "tests",
            "--sandbox",
            "danger-full-access",
        ],
    )

    assert result.exit_code == 1
    assert "not allowed by policy" in result.output
    assert "Traceback" not in result.output


def test_cli_exports_schemas_and_proposes_configuration(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    proposal = CliRunner().invoke(
        main,
        ["-C", str(tmp_path), "configure", "suggest", "quality gates"],
    )
    schema_dir = tmp_path / "schemas"
    schemas = CliRunner().invoke(
        main,
        ["schemas", "export", "--output", str(schema_dir)],
    )

    assert proposal.exit_code == 0, proposal.output
    assert "agentsorch-configuration-proposal" in proposal.output
    assert schemas.exit_code == 0, schemas.output
    assert (schema_dir / "configuration.v1.schema.json").is_file()


def test_cli_configuration_catalog_cache_and_run_controls(tmp_path: Path) -> None:
    runner = CliRunner()
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    initialized = runner.invoke(main, ["-C", str(tmp_path), "init"])
    proposal_path = tmp_path / ".agentsorch" / "config.proposed.yaml"
    proposed = runner.invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "configure",
            "suggest",
            "quality",
            "--output",
            str(proposal_path),
        ],
    )
    applied = runner.invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "configure",
            "apply",
            str(proposal_path),
            "--confirmed",
        ],
    )
    listed = runner.invoke(main, ["-C", str(tmp_path), "list", "gates"])
    inspected = runner.invoke(main, ["-C", str(tmp_path), "inspect", "gate", "quality"])
    skill = tmp_path / "skills" / "review" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("Review changes.", encoding="utf-8")
    discovered = runner.invoke(main, ["-C", str(tmp_path), "agents", "discover"])
    catalog = tmp_path / "catalog.json"
    exported = runner.invoke(main, ["-C", str(tmp_path), "agents", "export-catalog", str(catalog)])
    catalog_inspected = runner.invoke(
        main, ["-C", str(tmp_path), "agents", "inspect-catalog", str(catalog)]
    )
    cache_cleared = runner.invoke(main, ["-C", str(tmp_path), "context", "clear-cache"])
    run_dir = tmp_path / ".agentsorch" / "runs" / "run-active"
    run_dir.mkdir(parents=True)
    cancelled = runner.invoke(main, ["-C", str(tmp_path), "runs", "cancel", "run-active"])
    pruned = runner.invoke(main, ["-C", str(tmp_path), "runs", "prune"])

    for result in (
        initialized,
        proposed,
        applied,
        listed,
        inspected,
        discovered,
        exported,
        catalog_inspected,
        cache_cleared,
        cancelled,
        pruned,
    ):
        assert result.exit_code == 0, result.output
    assert "quality" in listed.output
    assert "review" in discovered.output
    assert (run_dir / "cancel").is_file()
