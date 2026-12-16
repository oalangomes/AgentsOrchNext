"""Executable contract for the read-only Product Gate readiness preflight."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from dulwich import porcelain
from dulwich.repo import Repo
from jsonschema import Draft202012Validator

from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog
from agentsorch.lifecycle.definitions import ArtifactContract, ExecutionContextEnvelope
from agentsorch.execution.adapters import LIFECYCLE_EXECUTION_PERMISSIONS


ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_PATH = ROOT / "benchmarks" / "006" / "product-gate" / "preflight.py"
BASELINE = "a" * 40
REVISION = "b" * 40


@pytest.fixture
def preflight() -> ModuleType:
    spec = importlib.util.spec_from_file_location("product_gate_preflight", PREFLIGHT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def freeze_inputs(
    tmp_path: Path, preflight: ModuleType
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    executable = tmp_path / "opencode"
    executable.write_bytes(b"synthetic executable bytes")
    executable.chmod(0o700)
    identity = {
        "executor_id": "opencode",
        "executor_family": "opencode",
        "adapter": "opencode-cli",
        "compatibility_profile": "opencode-cli-1.18.35-governed-v1",
        "command": str(executable),
        "executable_path": str(executable),
        "version": "1.18.35",
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "provider_model": "test-provider/test-model",
        "options": {"sandbox": "workspace-write"},
        "timeout_seconds": 900,
        "max_context_tokens": 12000,
        "configuration_sha256": "0" * 64,
        "prompt_transport": "stdin",
        "permissions": {
            name: name in ("workspace_read", "workspace_write")
            for name in LIFECYCLE_EXECUTION_PERMISSIONS
        },
    }
    stage_bindings = {
        stage: "governed-coder" if stage == "implementation" else "governed-agent"
        for stage in preflight.STAGE_IDS
    }
    manifest = {
        "schema_version": 1,
        "status": "FROZEN",
        "agentsorch_revision": REVISION,
        "target_baseline": BASELINE,
        "frozen_at": "2026-12-15T23:00:00Z",
        "direct_baseline_mode": "standalone-cli",
        "direct_developer": deepcopy(identity),
        "governed_developer": deepcopy(identity),
        "governed_bindings": stage_bindings,
        "permission_differences": {},
        "evidence_refs": ["sha256:" + "0" * 64],
    }
    fake_bindings = {
        "technical-discovery": "fake-design",
        "implementation-design": "fake-design",
        "implementation": "fake-implementation",
        "quality-assurance": "fake-qa",
    }
    stages = {}
    for stage, binding in stage_bindings.items():
        stage_identity = deepcopy(identity)
        mutable = stage == "implementation"
        if not mutable:
            stage_identity["options"]["sandbox"] = "read-only"
            stage_identity["permissions"]["workspace_write"] = False
            stage_identity["permissions"]["workspace_read"] = stage == "technical-discovery"
        stages[stage] = {
            "binding_ref": binding,
            "binding_availability": {binding: True, fake_bindings[stage]: False},
            "identity": stage_identity,
            "execution_boundary": "lifecycle-mutable-staging" if mutable else "lifecycle-read-only",
            "execution_id": f"execution-{stage}",
            "envelope_sha256": "1" * 64,
            "result_sha256": "2" * 64,
            "process_exit_code": 0,
            "result_status": "succeeded",
            "receipt_ref": f"receipt-{stage}",
        }
    evidence = {
        "schema_version": 1,
        "host": socket.gethostname(),
        "agentsorch_revision": REVISION,
        "target_baseline": BASELINE,
        "observed_at": "2026-12-15T22:00:00Z",
        "doctor": [
            {
                "executable_path": str(executable),
                "executable_sha256": identity["executable_sha256"],
                "installed_version": identity["version"],
                "compatibility_profile": identity["compatibility_profile"],
                "governed_execution_supported": True,
                "project_configuration_isolated": True,
                "safe_prompt_transport": "stdin",
                "structured_output": "json-events",
                "receipt_ref": "doctor-receipt",
            }
        ],
        "direct": {
            "identity": deepcopy(identity),
            "mode": "standalone-cli",
            "process_exit_code": 0,
            "receipt_ref": "direct-receipt",
        },
        "stages": stages,
    }
    return executable, manifest, evidence


def _write_canonical_stage_evidence(directory: Path, evidence: dict[str, Any]) -> None:
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        ROOT / "docs" / "reference-packs" / "new-project-v1",
        executable_stage_refs=tuple(evidence["stages"]),
    )
    for name, observed in evidence["stages"].items():
        stage = catalog.lifecycle.stage(name)
        policy = catalog.policy(stage.execution_policy_ref)
        identity = observed["identity"]
        execution_id = observed["execution_id"]
        mutable = name == "implementation"
        coordinates = (
            {
                "scope_ref": "unit",
                "source_ref": "source",
                "workspace_ref": "workspace",
                "base_revision": evidence["target_baseline"],
                "read_scope": ("src",),
                "write_scope": ("src",),
                "isolation_ref": "isolated",
            }
            if mutable
            else {}
        )
        envelope = ExecutionContextEnvelope.create(
            execution_id=execution_id,
            demand_id="demand",
            lifecycle_instance_id="lifecycle",
            stage_instance_id=f"stage-{name}",
            run_id="synthetic-run",
            base_state_version=1,
            base_state_checksum="base-state",
            objective="Synthetic stage audit fixture",
            capability_grants=policy.required_capabilities,
            expected_artifact_contract=ArtifactContract(id="result", version=1),
            role_profile_ref="role",
            role_profile_version=1,
            context_view_ref="view",
            context_view_checksum="view-checksum",
            effective_permissions=identity["permissions"],
            provenance={"policy_ref": policy.id},
            **coordinates,
        )
        result = ExecutionResult(
            status="succeeded",
            summary="Synthetic process fixture",
            outputs={
                "process": {
                    "terminal_status": "succeeded",
                    "exit_code": 0,
                    "timed_out": False,
                    "executor_ref": identity["executor_id"],
                    "adapter_ref": identity["adapter"],
                }
            },
        ).to_mapping()
        binding = catalog.binding(observed["binding_ref"])
        receipt = {
            "execution_id": execution_id,
            "run_id": envelope.run_id,
            "envelope_checksum": envelope.checksum,
            "result_checksum": content_checksum(result),
            "binding": {
                "id": binding.id,
                "implementation_kind": binding.implementation_kind,
                "capabilities": list(binding.capabilities),
            },
            "provenance": {"stage_instance_id": envelope.stage_instance_id},
        }
        run = directory / "synthetic-run"
        for folder, key, payload in (
            ("executions", "envelope_sha256", envelope.to_mapping()),
            ("results", "result_sha256", result),
            ("receipts", "receipt_sha256", receipt),
        ):
            path = run / folder / f"{execution_id}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(payload).encode()
            path.write_bytes(raw)
            observed[key] = hashlib.sha256(raw).hexdigest()
        observed["receipt_ref"] = f"synthetic-run/receipts/{execution_id}.json"


def _write_freeze(
    directory: Path,
    manifest: dict[str, Any],
    evidence: dict[str, Any] | None = None,
) -> tuple[Path, Path | None]:
    reviewed = None
    if evidence is not None:
        reviewed = directory / "reviewed-evidence.json"
        _write_canonical_stage_evidence(directory, evidence)
        raw = json.dumps(evidence).encode()
        reviewed.write_bytes(raw)
        manifest["evidence_refs"] = ["sha256:" + hashlib.sha256(raw).hexdigest()]
    freeze = directory / "executor-freeze.json"
    freeze.write_text(json.dumps(manifest), encoding="utf-8")
    return freeze, reviewed


def test_stage_readiness_distinguishes_generic_seam_from_observed_execution(
    preflight: ModuleType,
) -> None:
    stages, checks = preflight._stage_audits(ROOT)
    by_stage = {item.stage: item for item in stages}
    assert set(by_stage) == {
        "technical-discovery",
        "implementation-design",
        "implementation",
        "quality-assurance",
    }
    assert all(audit.generic_lifecycle_executor_path_exists for audit in stages)
    assert by_stage["implementation"].fake_only is False
    assert by_stage["implementation"].capable_non_fake_bindings == ("governed-coder",)
    assert all(not audit.real_process_backed_executor_available for audit in stages)
    assert all(not audit.selected_executor_ready for audit in stages)

    by_check = {item.id: item for item in checks}
    for stage_id, audit in by_stage.items():
        assert by_check[preflight.GENERIC_SEAM_CHECK_IDS[stage_id]].passed is True
        assert by_check[preflight.PROCESS_EXECUTOR_CHECK_IDS[stage_id]].passed is False
        real_check = by_check[preflight.COGNITIVE_CHECK_IDS[stage_id]]
        assert real_check.passed is audit.selected_executor_ready
        assert real_check.classification == "FOUNDATION_BLOCKER"
        assert "reviewed process receipt" in real_check.detail
    assert (
        "governed mutable staging contract"
        in by_check["implementation_generic_lifecycle_executor_seam"].detail
    )
    assert by_check["no_cognitive_stage_fake_only"].passed is True


def test_draft_does_not_infer_a_model_or_declare_a_freeze(
    preflight: ModuleType,
    tmp_path: Path,
) -> None:
    path, _ = _write_freeze(
        tmp_path,
        {
            "schema_version": 1,
            "status": "DRAFT",
            "governed_developer": {"executor_id": "opencode"},
        },
    )
    audit = preflight._executor_freeze_checks(ROOT, path, BASELINE, revision=REVISION)

    assert audit.manifest["status"] == "DRAFT"
    assert "provider_model" not in audit.manifest["governed_developer"]
    assert not audit.checks[0].passed
    assert "valid DRAFT" in audit.checks[0].detail
    assert audit.evidence == {}


def test_provider_capability_checks_do_not_contact_providers(
    preflight: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("network access during provider capability inspection")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    local, solr = preflight._provider_checks(ROOT)

    assert local.passed is True
    assert "enabled and selected" in local.detail
    assert solr.passed is True
    assert "RRF" in solr.detail


@pytest.mark.parametrize(
    ("change", "failed_check"),
    [
        (None, None),
        ("model", "developer_identity_comparable"),
        ("timeout", "developer_identity_comparable"),
        ("binary", "selected_executor_executable_matches_freeze"),
        ("baseline", "executor_freeze_revisions_match"),
        ("absent", "selected_executor_executable_exists"),
        ("budget", "developer_identity_comparable"),
        ("options", "selected_executor_model_options"),
        ("version", "selected_executor_governed_compatibility"),
        ("executor", "selected_executor_definition"),
        ("executable_path", "selected_executor_executable_matches_freeze"),
        ("config", "developer_identity_comparable"),
    ],
)
def test_executor_freeze_checks_control_equality_and_local_binary(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    change: str | None,
    failed_check: str | None,
) -> None:
    executable, manifest, evidence = freeze_inputs
    if change == "model":
        manifest["direct_developer"]["provider_model"] = "test-provider/different-model"
    if change == "timeout":
        manifest["direct_developer"]["timeout_seconds"] = 899
    if change == "binary":
        executable.write_bytes(b"different bytes")
    if change == "absent":
        executable.unlink()
    if change == "budget":
        manifest["direct_developer"]["max_context_tokens"] += 1
    if change == "config":
        manifest["direct_developer"]["configuration_sha256"] = "c" * 64
    if change == "executable_path":
        manifest["governed_developer"]["executable_path"] += "-elsewhere"
    if change in {"version", "executor", "options"}:
        values = {
            "version": ("version", "1.19.5"),
            "executor": ("executor_id", "unregistered-executor"),
            "options": ("options", {"sandbox": "workspace-write", "variant": "unused"}),
        }
        key, value = values[change]
        for arm in ("direct_developer", "governed_developer"):
            manifest[arm][key] = value
    freeze, reviewed = _write_freeze(tmp_path, manifest, evidence)
    audit = preflight._executor_freeze_checks(
        ROOT,
        freeze,
        "c" * 40 if change == "baseline" else BASELINE,
        revision=REVISION,
        evidence_path=reviewed,
    )
    failures = {check.id for check in audit.checks if not check.passed}
    if failed_check is None:
        assert not failures
    else:
        assert failed_check in failures
    if change in {"binary", "version", "executable_path"}:
        assert "selected_executor_executable_exists" not in failures
        assert "selected_executor_governed_compatibility" in failures


@pytest.mark.parametrize(
    "input_kind",
    [
        "missing",
        "absent-file",
        "malformed",
        "duplicate",
        "schema",
        "identity",
        "provider-model",
        "boundary",
        "timestamp",
    ],
)
def test_executor_freeze_rejects_missing_or_invalid_manifest(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    input_kind: str,
) -> None:
    _, manifest, _ = freeze_inputs
    path: Path | None = tmp_path / "invalid.json"
    if input_kind == "missing":
        path = None
    elif input_kind == "malformed":
        path.write_text("{invalid", encoding="utf-8")
    elif input_kind == "duplicate":
        path.write_text(
            '{"status":"FROZEN","schema_version":2,"schema_version":1}', encoding="utf-8"
        )
    elif input_kind != "absent-file":
        if input_kind == "schema":
            manifest["schema_version"] = 2
        if input_kind == "identity":
            del manifest["governed_developer"]["compatibility_profile"]
        if input_kind == "provider-model":
            del manifest["governed_developer"]["provider_model"]
        if input_kind == "boundary":
            manifest["governed_developer"]["provider_model"] = "provider/"
        if input_kind == "timestamp":
            manifest["frozen_at"] = "2026-12-15"
        path.write_text(json.dumps(manifest), encoding="utf-8")

    [check] = preflight._executor_freeze_checks(ROOT, path, BASELINE, revision=REVISION).checks
    assert check.passed is False
    assert check.classification == "BENCHMARK_ONLY_GAP"


def test_current_product_gate_contract_fails_closed_on_production_blockers(
    preflight: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        preflight,
        "_repository_checks",
        lambda *args: (
            REVISION,
            (preflight._check("agentsorch_checkout_clean", True, "BENCHMARK_ONLY_GAP", ""),),
        ),
    )
    report = preflight.run_preflight(agentsorch_repository=ROOT, target_repository=tmp_path)
    checks = {item.id: item for item in report.checks}

    assert report.ready is False
    assert report.overall_status == "FOUNDATION_BLOCKER"
    assert checks["agentsorch_checkout_clean"].passed is True
    assert checks["executor_freeze_manifest"].classification == "BENCHMARK_ONLY_GAP"
    assert checks["implementation_selected_executor_ready"].classification == "FOUNDATION_BLOCKER"
    assert checks["no_cognitive_stage_fake_only"].passed is True


def test_report_rendering_preserves_fail_closed_status(preflight: ModuleType) -> None:
    check = preflight.Check(
        id="blocked",
        passed=False,
        classification="FOUNDATION_BLOCKER",
        detail="production prerequisite missing",
    )
    report = preflight.PreflightReport(
        schema_version=3,
        benchmark="006-product-gate",
        ready=False,
        overall_status="FOUNDATION_BLOCKER",
        agentsorch_repository="/agentsorch",
        target_repository="/target",
        checks=(check,),
        stages=(),
    )
    assert "Overall: FOUNDATION_BLOCKER (NOT READY)" in preflight.render_human(report)
    assert "[FAIL] blocked [FOUNDATION_BLOCKER]" in preflight.render_human(report)
    machine = report.to_mapping()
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
    completed = subprocess.run(
        (sys.executable, str(PREFLIGHT_PATH), "--repository", str(tmp_path / "missing"), "--json"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    payload = json.loads(completed.stdout)
    assert completed.returncode == 1
    assert payload["schema_version"] == 3
    assert payload["ready"] is False
    assert payload["overall_status"] == "FOUNDATION_BLOCKER"
    assert payload["checks"]
    assert payload["stages"]
    for stage in payload["stages"]:
        assert "generic_lifecycle_executor_path_exists" in stage
        assert "real_process_backed_executor_available" in stage
        assert "selected_executor_ready" in stage
        assert "generic_real_executor_supported" not in stage
        assert "capable_real_bindings" not in stage
        assert "real_codex_runnable" not in stage


def _local_checkout(path: Path) -> str:
    path.mkdir()
    with Repo.init(path) as repository:
        (path / "file.txt").write_text("original\n", encoding="utf-8")
        porcelain.add(repository, ["file.txt"])
        return porcelain.commit(
            repository,
            message=b"fixture",
            author=b"Test <test@example.com>",
            no_verify=True,
        ).decode("ascii")


def test_preflight_invokes_no_external_process_or_network_and_preserves_git_index(
    preflight: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
) -> None:
    _, manifest, evidence = freeze_inputs
    target = tmp_path / "target"
    baseline = _local_checkout(target)
    manifest["target_baseline"] = evidence["target_baseline"] = baseline
    with Repo(str(ROOT)) as repository:
        head = repository.head().decode("ascii")
        index_path = Path(repository.index_path())
        original_index = index_path.read_bytes()
    manifest["agentsorch_revision"] = evidence["agentsorch_revision"] = head
    freeze, reviewed = _write_freeze(tmp_path, manifest, evidence)
    monkeypatch.setattr(
        preflight, "_ground_truth", lambda root: ({"baseline": baseline}, "fixture")
    )

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("preflight attempted an external process or network call")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "system", forbidden)
    monkeypatch.setattr(os, "posix_spawn", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    report = preflight.run_preflight(
        agentsorch_repository=ROOT,
        target_repository=target,
        executor_freeze=freeze,
        reviewed_evidence=reviewed,
    )
    checks = {item.id: item for item in report.checks}

    assert checks["frozen_baseline_exists"].passed
    assert checks["selected_executor_governed_compatibility"].passed
    assert checks["implementation_selected_executor_ready"].passed
    assert index_path.read_bytes() == original_index


def test_git_check_is_read_only_with_an_external_filter_configured(
    preflight: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checkout = tmp_path / "checkout"
    revision = _local_checkout(checkout)
    (checkout / ".gitattributes").write_text("*.txt filter=lfs\n", encoding="utf-8")
    config = checkout / ".git" / "config"
    with config.open("a", encoding="utf-8") as stream:
        stream.write('\n[filter "lfs"]\n\tclean = false\n\tprocess = false\n')
    index = checkout / ".git" / "index"
    saved_index = index.read_bytes()
    (checkout / "file.txt").write_text("changed enough to trigger a filter\n", encoding="utf-8")

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Git inspection attempted a checkout filter")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    head, checks = preflight._repository_checks(checkout, checkout, revision)

    assert head == revision
    assert not {item.id: item for item in checks}["agentsorch_checkout_clean"].passed
    assert index.read_bytes() == saved_index
    assert not (checkout / ".git" / "lfs").exists()


@pytest.mark.parametrize("documented", [False, True])
def test_only_documented_permission_differences_are_comparable(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    documented: bool,
) -> None:
    _, manifest, evidence = freeze_inputs
    manifest["direct_developer"]["permissions"]["shell"] = True
    evidence["direct"]["identity"]["permissions"]["shell"] = True
    if documented:
        manifest["permission_differences"]["shell"] = "Direct discovery has normal shell access."
    freeze, reviewed = _write_freeze(tmp_path, manifest, evidence)
    audit = preflight._executor_freeze_checks(
        ROOT, freeze, BASELINE, revision=REVISION, evidence_path=reviewed
    )
    checks = {item.id: item for item in audit.checks}
    assert checks["developer_identity_comparable"].passed is documented
    assert checks["direct_developer_observed"].passed


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "digest",
        "host",
        "revision",
        "doctor",
        "direct",
        "unavailable-binding",
        "fake-selected",
        "boundary",
        "identity",
    ],
)
def test_reviewed_process_evidence_must_match_the_host_identity_and_policy(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    defect: str,
) -> None:
    _, manifest, evidence = freeze_inputs
    developer = evidence["stages"]["implementation"]
    if defect == "host":
        evidence["host"] = "different.invalid"
    if defect == "revision":
        evidence["agentsorch_revision"] = "c" * 40
    if defect == "doctor":
        evidence["doctor"][0]["installed_version"] = "1.19.5"
    if defect == "direct":
        evidence["direct"]["identity"]["timeout_seconds"] -= 1
    if defect == "unavailable-binding":
        developer["binding_availability"]["governed-coder"] = False
    if defect == "fake-selected":
        developer["binding_availability"]["fake-implementation"] = True
    if defect == "boundary":
        developer["execution_boundary"] = "lifecycle-read-only"
    if defect == "identity":
        developer["identity"]["provider_model"] = "other/model"
    freeze, reviewed = _write_freeze(tmp_path, manifest, None if defect == "missing" else evidence)
    if defect == "digest":
        assert reviewed is not None
        reviewed.write_bytes(reviewed.read_bytes() + b"\n")
    audit = preflight._executor_freeze_checks(
        ROOT,
        freeze,
        BASELINE,
        revision=REVISION,
        evidence_path=reviewed,
    )
    stages, checks = preflight._stage_audits(ROOT, audit)
    implementation = next(stage for stage in stages if stage.stage == "implementation")
    failures = {check.id for check in (*audit.checks, *checks) if not check.passed}

    assert "developer_identity_comparable" not in failures
    if defect in {"missing", "digest", "host", "revision"}:
        assert "executor_reviewed_host_evidence" in failures
    if defect in {
        "missing",
        "digest",
        "host",
        "revision",
        "unavailable-binding",
        "fake-selected",
        "boundary",
    }:
        assert not implementation.real_process_backed_executor_available
    if defect == "direct":
        assert "direct_developer_observed" in failures
    else:
        assert not implementation.selected_executor_ready


def test_v1_schema_is_valid_and_draft_cannot_have_a_freeze_timestamp() -> None:
    schema = json.loads(
        PREFLIGHT_PATH.with_name("executor-freeze.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid({"schema_version": 1, "status": "DRAFT"})
    assert not validator.is_valid({"schema_version": 1, "status": "DRAFT", "frozen_at": None})


@pytest.mark.parametrize("tamper", ["remove", "modify", "replace-process-facts"])
def test_declarative_process_summary_requires_canonical_receipt_envelope_and_result(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    tamper: str,
) -> None:
    _, manifest, evidence = freeze_inputs
    freeze, reviewed = _write_freeze(tmp_path, manifest, evidence)
    assert reviewed is not None
    observed = evidence["stages"]["implementation"]
    receipt = tmp_path / observed["receipt_ref"]
    result = receipt.parent.parent / "results" / receipt.name
    if tamper == "remove":
        receipt.unlink()
    elif tamper == "modify":
        result.write_bytes(result.read_bytes() + b"\n")
    else:
        payload = json.loads(result.read_bytes())
        payload["outputs"].pop("process")
        raw = json.dumps(payload).encode()
        result.write_bytes(raw)
        observed["result_sha256"] = hashlib.sha256(raw).hexdigest()
        saved = json.loads(receipt.read_bytes())
        saved["result_checksum"] = content_checksum(payload)
        raw = json.dumps(saved).encode()
        receipt.write_bytes(raw)
        observed["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
        raw = json.dumps(evidence).encode()
        reviewed.write_bytes(raw)
        manifest["evidence_refs"] = ["sha256:" + hashlib.sha256(raw).hexdigest()]
        freeze.write_text(json.dumps(manifest), encoding="utf-8")

    audit = preflight._executor_freeze_checks(
        ROOT,
        freeze,
        BASELINE,
        revision=REVISION,
        evidence_path=reviewed,
    )
    stages, _ = preflight._stage_audits(ROOT, audit)
    implementation = next(stage for stage in stages if stage.stage == "implementation")
    assert not implementation.real_process_backed_executor_available
    assert not implementation.selected_executor_ready


@pytest.mark.parametrize("comparable", [True, False])
def test_only_complete_observations_and_comparable_arms_can_open_the_gate(
    preflight: ModuleType,
    tmp_path: Path,
    freeze_inputs: tuple[Path, dict[str, Any], dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    comparable: bool,
) -> None:
    _, manifest, evidence = freeze_inputs
    if not comparable:
        manifest["direct_developer"]["max_context_tokens"] += 1
        evidence["direct"]["identity"]["max_context_tokens"] += 1
    freeze, reviewed = _write_freeze(tmp_path, manifest, evidence)
    monkeypatch.setattr(preflight, "_repository_checks", lambda *args: (REVISION, ()))
    monkeypatch.setattr(
        preflight, "_ground_truth", lambda root: ({"baseline": BASELINE}, "fixture")
    )

    report = preflight.run_preflight(
        agentsorch_repository=ROOT,
        target_repository=tmp_path,
        executor_freeze=freeze,
        reviewed_evidence=reviewed,
    )
    assert all(stage.selected_executor_ready for stage in report.stages)
    assert report.ready is comparable
    assert report.overall_status == ("READY" if comparable else "BENCHMARK_ONLY_GAP")


def test_checkout_cleanliness_respects_ignored_files(preflight: ModuleType, tmp_path: Path) -> None:
    checkout = tmp_path / "checkout"
    _local_checkout(checkout)
    (checkout / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    with Repo(str(checkout)) as repository:
        porcelain.add(repository, [".gitignore"])
        baseline = porcelain.commit(
            repository,
            message=b"ignore build output",
            author=b"Test <test@example.com>",
            no_verify=True,
        ).decode("ascii")
    (checkout / "ignored.txt").touch()

    _, checks = preflight._repository_checks(checkout, checkout, baseline)
    assert {item.id: item for item in checks}["agentsorch_checkout_clean"].passed

    (checkout / "untracked.txt").touch()
    _, checks = preflight._repository_checks(checkout, checkout, baseline)
    assert not {item.id: item for item in checks}["agentsorch_checkout_clean"].passed
