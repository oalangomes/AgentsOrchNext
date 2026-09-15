"""Executable contract for the read-only Product Gate readiness preflight."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest


ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_PATH = ROOT / "benchmarks" / "006" / "product-gate" / "preflight.py"


def _preflight() -> ModuleType:
    spec = importlib.util.spec_from_file_location("product_gate_preflight", PREFLIGHT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex() -> None:
    preflight = _preflight()

    stages, checks = preflight._stage_audits(ROOT)
    by_stage = {item.stage: item for item in stages}

    assert set(by_stage) == {
        "technical-discovery",
        "implementation-design",
        "implementation",
        "quality-assurance",
    }
    generic_stages = set(by_stage)
    assert {
        stage_id
        for stage_id, audit in by_stage.items()
        if audit.generic_lifecycle_executor_path_exists
    } == generic_stages
    assert by_stage["implementation"].fake_only is False
    assert by_stage["implementation"].capable_non_fake_bindings == ("governed-coder",)
    assert {
        stage_id
        for stage_id, audit in by_stage.items()
        if audit.real_process_backed_executor_available
    } == set()
    assert {
        stage_id
        for stage_id, audit in by_stage.items()
        if audit.real_codex_runnable
    } == set()

    by_check = {item.id: item for item in checks}
    for stage_id, audit in by_stage.items():
        seam_check = by_check[preflight.GENERIC_SEAM_CHECK_IDS[stage_id]]
        process_check = by_check[preflight.PROCESS_EXECUTOR_CHECK_IDS[stage_id]]
        real_check = by_check[preflight.COGNITIVE_CHECK_IDS[stage_id]]

        assert seam_check.passed is audit.generic_lifecycle_executor_path_exists
        assert process_check.passed is audit.real_process_backed_executor_available
        assert real_check.passed is audit.real_codex_runnable
        if audit.real_codex_runnable is False:
            assert real_check.passed is False
            assert real_check.classification == "FOUNDATION_BLOCKER"
        else:
            assert real_check.passed is True
            assert real_check.classification == "READY"

    assert by_check["technical_discovery_generic_lifecycle_executor_seam"].passed is True
    assert by_check["implementation_design_generic_lifecycle_executor_seam"].passed is True
    assert by_check["quality_assurance_generic_lifecycle_executor_seam"].passed is True
    assert by_check["implementation_generic_lifecycle_executor_seam"].passed is True
    assert "governed mutable staging contract" in by_check[
        "implementation_generic_lifecycle_executor_seam"
    ].detail
    named_real_checks = tuple(
        item
        for item in checks
        if item.id.endswith(("_real_executor", "_real_codex"))
    )
    assert {item.id for item in named_real_checks} == set(
        preflight.COGNITIVE_CHECK_IDS.values()
    )
    assert {
        item.id for item in named_real_checks if item.passed
    } == set()
    assert by_check["real_process_backed_lifecycle_executor"].passed is True
    assert by_check["no_cognitive_stage_fake_only"].passed is True
    assert by_check["real_codex_lifecycle_adapter"].passed is False
    assert all(
        "A2 BLOCKED_BY_EXECUTOR_CAPABILITY" in by_check[check_id].detail
        for check_id in preflight.COGNITIVE_CHECK_IDS.values()
    )
    assert "project configuration isolation" in by_check[
        "technical_discovery_real_executor"
    ].detail


def test_coder_settings_require_a_concrete_model_before_freeze() -> None:
    preflight = _preflight()

    unresolved, unresolved_errors = preflight._coder_settings(ROOT, None)
    frozen, frozen_errors = preflight._coder_settings(ROOT, "reviewed-model")

    assert unresolved["model"] is None
    assert unresolved_errors == ["model is not concrete"]
    assert frozen == {
        "model": "reviewed-model",
        "reasoning_effort": "medium",
        "max_context_tokens": 24000,
        "sandbox": "workspace-write",
        "timeout_seconds": 900,
    }
    assert frozen_errors == []


def test_provider_capability_checks_do_not_contact_providers() -> None:
    preflight = _preflight()

    local, solr = preflight._provider_checks(ROOT)

    assert local.passed is True
    assert "enabled and selected" in local.detail
    assert solr.passed is True
    assert "RRF" in solr.detail


def test_current_product_gate_contract_fails_closed_on_production_blockers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preflight = _preflight()
    target = tmp_path / "NeuroTrack_MS"
    target.mkdir()

    def read_only_git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        del repository
        stdout = ""
        if arguments == ("rev-parse", "--is-inside-work-tree"):
            stdout = "true\n"
        return subprocess.CompletedProcess(("git", *arguments), 0, stdout, "")

    monkeypatch.setattr(preflight, "_git", read_only_git)
    monkeypatch.setattr(preflight.shutil, "which", lambda command: f"/bin/{command}")

    report = preflight.run_preflight(
        agentsorch_repository=ROOT,
        target_repository=target,
    )
    checks = {item.id: item for item in report.checks}

    assert report.ready is False
    assert report.overall_status == "FOUNDATION_BLOCKER"
    assert checks["agentsorch_checkout_clean"].passed is True
    assert checks["codex_model_options_resolved"].classification == "BENCHMARK_ONLY_GAP"
    assert checks["implementation_real_codex"].classification == "FOUNDATION_BLOCKER"
    assert checks["no_cognitive_stage_fake_only"].passed is True


def test_report_rendering_preserves_fail_closed_status() -> None:
    preflight = _preflight()
    check = preflight.Check(
        id="blocked",
        passed=False,
        classification="FOUNDATION_BLOCKER",
        detail="production prerequisite missing",
    )
    report = preflight.PreflightReport(
        schema_version=2,
        benchmark="006-product-gate",
        ready=False,
        overall_status="FOUNDATION_BLOCKER",
        agentsorch_repository="/agentsorch",
        target_repository="/target",
        checks=(check,),
        stages=(),
    )

    human = preflight.render_human(report)
    machine = report.to_mapping()

    assert "Overall: FOUNDATION_BLOCKER (NOT READY)" in human
    assert "[FAIL] blocked [FOUNDATION_BLOCKER]" in human
    assert machine["ready"] is False
    assert machine["checks"] == [
        {
            "id": "blocked",
            "passed": False,
            "classification": "FOUNDATION_BLOCKER",
            "detail": "production prerequisite missing",
        }
    ]


def test_json_cli_output_is_machine_readable_and_fail_closed(tmp_path: Path) -> None:
    missing_target = tmp_path / "missing-NeuroTrack_MS"

    completed = subprocess.run(
        (
            sys.executable,
            str(PREFLIGHT_PATH),
            "--repository",
            str(missing_target),
            "--json",
        ),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    payload = json.loads(completed.stdout)

    assert completed.returncode == 1
    assert payload["schema_version"] == 2
    assert payload["ready"] is False
    assert payload["overall_status"] == "FOUNDATION_BLOCKER"
    assert payload["checks"]
    assert payload["stages"]
    for stage in payload["stages"]:
        assert "generic_lifecycle_executor_path_exists" in stage
        assert "real_process_backed_executor_available" in stage
        assert "real_codex_runnable" in stage
        assert "generic_real_executor_supported" not in stage
        assert "capable_real_bindings" not in stage


def test_preflight_source_has_only_read_only_external_inspection() -> None:
    source = PREFLIGHT_PATH.read_text(encoding="utf-8")

    assert '"git", "-C"' in source
    assert "codex --version" not in source
    assert "codex exec" not in source
    assert ".advance(" not in source
    assert ".search(" not in source
    assert "SolrTransport" not in source
    assert "write_text(" not in source
    assert "mkdir(" not in source
