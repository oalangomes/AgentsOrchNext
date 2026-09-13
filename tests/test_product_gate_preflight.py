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


def test_stage_audit_exposes_runtime_and_binding_blockers() -> None:
    preflight = _preflight()

    stages, checks = preflight._stage_audits(ROOT)
    by_stage = {item.stage: item for item in stages}

    assert set(by_stage) == {
        "technical-discovery",
        "implementation-design",
        "implementation",
        "quality-assurance",
    }
    assert by_stage["technical-discovery"].generic_real_executor_supported is True
    assert by_stage["implementation-design"].generic_real_executor_supported is True
    assert by_stage["quality-assurance"].generic_real_executor_supported is True
    assert by_stage["implementation"].fake_only is True
    assert by_stage["implementation"].capable_real_bindings == ()
    assert all(item.real_codex_runnable is False for item in stages)

    by_check = {item.id: item for item in checks}
    assert by_check["implementation_real_codex"].passed is False
    assert by_check["implementation_real_codex"].classification == "FOUNDATION_BLOCKER"
    assert by_check["no_cognitive_stage_fake_only"].passed is False
    assert by_check["real_codex_lifecycle_adapter"].passed is False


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
    assert checks["no_cognitive_stage_fake_only"].passed is False


def test_report_rendering_preserves_fail_closed_status() -> None:
    preflight = _preflight()
    check = preflight.Check(
        id="blocked",
        passed=False,
        classification="FOUNDATION_BLOCKER",
        detail="production prerequisite missing",
    )
    report = preflight.PreflightReport(
        schema_version=1,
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
    assert payload["schema_version"] == 1
    assert payload["ready"] is False
    assert payload["overall_status"] == "FOUNDATION_BLOCKER"
    assert payload["checks"]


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
