#!/usr/bin/env python3
"""Read-only readiness checks for Benchmark 006 Product Gate.

The preflight inspects configuration and source contracts only. It never runs a
lifecycle, executor, retrieval provider, index operation, or benchmark arm.
"""

from __future__ import annotations

import argparse
import ast
import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal


sys.dont_write_bytecode = True

Readiness = Literal["READY", "FOUNDATION_BLOCKER", "BENCHMARK_ONLY_GAP"]
STAGE_IDS = (
    "technical-discovery",
    "implementation-design",
    "implementation",
    "quality-assurance",
)
COGNITIVE_CHECK_IDS = {
    "technical-discovery": "technical_discovery_real_executor",
    "implementation-design": "implementation_design_real_executor",
    "implementation": "implementation_real_codex",
    "quality-assurance": "quality_assurance_real_executor",
}
GENERIC_SEAM_CHECK_IDS = {
    stage_id: f"{stage_id.replace('-', '_')}_generic_lifecycle_executor_seam"
    for stage_id in STAGE_IDS
}
PROCESS_EXECUTOR_CHECK_IDS = {
    stage_id: f"{stage_id.replace('-', '_')}_process_backed_executor"
    for stage_id in STAGE_IDS
}


@dataclass(frozen=True)
class Check:
    """One fail-closed readiness assertion."""

    id: str
    passed: bool
    classification: Readiness
    detail: str

    def to_mapping(self) -> dict[str, object]:
        """Return a stable machine-readable representation."""

        return asdict(self)


@dataclass(frozen=True)
class StageAudit:
    """Executable capability summary for one official cognitive stage."""

    stage: str
    runtime_path: str
    executor_contract: str
    configured_bindings: tuple[str, ...]
    capable_non_fake_bindings: tuple[str, ...]
    fake_only: bool
    generic_lifecycle_executor_path_exists: bool
    real_process_backed_executor_available: bool
    real_codex_runnable: bool
    classification: Readiness
    blockers: tuple[str, ...]

    def to_mapping(self) -> dict[str, object]:
        """Return a stable machine-readable representation."""

        value = asdict(self)
        value["configured_bindings"] = list(self.configured_bindings)
        value["capable_non_fake_bindings"] = list(self.capable_non_fake_bindings)
        value["blockers"] = list(self.blockers)
        return value


@dataclass(frozen=True)
class PreflightReport:
    """Complete Product Gate readiness report."""

    schema_version: int
    benchmark: str
    ready: bool
    overall_status: Readiness
    agentsorch_repository: str
    target_repository: str
    checks: tuple[Check, ...]
    stages: tuple[StageAudit, ...]

    def to_mapping(self) -> dict[str, object]:
        """Return the report without environment-dependent object types."""

        return {
            "schema_version": self.schema_version,
            "benchmark": self.benchmark,
            "ready": self.ready,
            "overall_status": self.overall_status,
            "agentsorch_repository": self.agentsorch_repository,
            "target_repository": self.target_repository,
            "checks": [item.to_mapping() for item in self.checks],
            "stages": [item.to_mapping() for item in self.stages],
        }


def _check(
    identifier: str,
    passed: bool,
    failure_classification: Readiness,
    detail: str,
) -> Check:
    return Check(
        id=identifier,
        passed=passed,
        classification="READY" if passed else failure_classification,
        detail=detail,
    )


def _git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run one explicitly read-only Git inspection command."""

    return subprocess.run(
        ("git", "-C", str(repository), *arguments),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def _git_repository(path: Path) -> bool:
    if not path.is_dir():
        return False
    result = _git(path, "rev-parse", "--is-inside-work-tree")
    return result.returncode == 0 and result.stdout.strip() == "true"


def _ground_truth(root: Path) -> tuple[dict[str, object] | None, str]:
    path = root / "benchmarks" / "006" / "ground-truth.json"
    if not path.is_file():
        return None, f"missing {path}"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid ground truth: {exc}"
    if not isinstance(value, dict):
        return None, "ground truth must be a JSON object"
    return {str(key): item for key, item in value.items()}, str(path)


def _coder_settings(root: Path, model_override: str | None) -> tuple[dict[str, object], list[str]]:
    path = root / "src" / "agentsorch" / "defaults" / "executors" / "codex.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Codex executor definition must be an object")
    defaults = value.get("defaults")
    allowed = value.get("allowed_options")
    if not isinstance(defaults, dict) or not isinstance(allowed, dict):
        raise ValueError("Codex executor defaults/allowed_options are malformed")
    model = model_override or value.get("default_model") or defaults.get("model")
    settings: dict[str, object] = {
        "model": model,
        "reasoning_effort": defaults.get("reasoning_effort"),
        "max_context_tokens": defaults.get("max_context_tokens"),
        "sandbox": defaults.get("sandbox"),
        "timeout_seconds": defaults.get("timeout_seconds"),
    }
    errors: list[str] = []
    for name, item in settings.items():
        if item is None or isinstance(item, str) and not item.strip():
            errors.append(f"{name} is not concrete")
    for name in ("reasoning_effort", "sandbox", "model"):
        choices = allowed.get(name, [])
        selected = settings[name]
        if choices and selected not in choices:
            errors.append(f"{name}={selected!r} is not allowed")
    for name in ("max_context_tokens", "timeout_seconds"):
        selected = settings[name]
        if not isinstance(selected, int) or isinstance(selected, bool) or selected < 1:
            errors.append(f"{name} must be a positive integer")
    return settings, errors


def _provider_checks(root: Path) -> tuple[Check, Check]:
    providers = root / "src" / "agentsorch" / "defaults" / "context-providers"
    local_path = providers / "local-semantic-code.json"
    try:
        local = json.loads(local_path.read_text(encoding="utf-8"))
        defaults = json.loads(
            (root / "src" / "agentsorch" / "defaults" / "config.json").read_text(
                encoding="utf-8"
            )
        )
        developer = json.loads(
            (
                root
                / "src"
                / "agentsorch"
                / "defaults"
                / "context-profiles"
                / "developer.json"
            ).read_text(encoding="utf-8")
        )
        local_settings = local["settings"]
        resolution = defaults.get("context_resolution", {})
        local_ok = (
            local.get("adapter") == "knowledge-search"
            and local.get("enabled") is True
            and isinstance(local_settings, dict)
            and local_settings.get("backend") == "local-semantic"
            and "repository_source" in local.get("capabilities", [])
            and isinstance(resolution, dict)
            and "local-semantic-code" in resolution.get("providers", [])
            and "local-semantic-code" in developer.get("providers", [])
        )
        local_detail = (
            f"{local_path}: enabled and selected LocalSemantic repository-source provider"
        )
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        local_ok = False
        local_detail = f"LocalSemantic configuration invalid: {exc}"

    try:
        _add_source_path(root)
        from agentsorch.knowledge.backends.solr import SolrBackend
        from agentsorch.knowledge.retrieval import RetrievalConfig, validate_backend_retrieval

        retrieval = RetrievalConfig.from_mapping(
            {
                "dense": {"enabled": True},
                "hybrid": {"enabled": True, "strategy": "rrf"},
            }
        )
        capabilities = SolrBackend.retrieval_capabilities
        validate_backend_retrieval(
            retrieval,
            backend_id=SolrBackend.backend_id,
            capabilities=capabilities,
        )
        solr_ok = retrieval.mode == "hybrid" and retrieval.hybrid.strategy == "rrf"
        solr_detail = "Solr advertises lexical+dense+hybrid and accepts neutral RRF intent"
    except Exception as exc:  # noqa: BLE001 - readiness must fail closed on import/config errors
        solr_ok = False
        solr_detail = f"Solr hybrid/RRF capability unavailable: {exc}"

    return (
        _check("local_semantic_config", local_ok, "BENCHMARK_ONLY_GAP", local_detail),
        _check("solr_hybrid_rrf_capability", solr_ok, "FOUNDATION_BLOCKER", solr_detail),
    )


def _add_source_path(root: Path) -> None:
    source = str(root / "src")
    if source not in sys.path:
        sys.path.insert(0, source)


def _process_lifecycle_executor_implementations(root: Path) -> tuple[str, ...]:
    """Find public process-adapter-backed Envelope executors without importing modules."""

    found: list[str] = []
    source_root = root / "src" / "agentsorch"
    for path in source_root.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {ast.unparse(base) for base in node.bases}
            if any(base.endswith("Protocol") for base in bases):
                continue
            if node.name.startswith("_") or "Fake" in node.name:
                continue
            referenced_names = {
                item.id for item in ast.walk(node) if isinstance(item, ast.Name)
            }
            if not referenced_names.intersection(
                {
                    "CoderAdapter",
                    "CoderDefinition",
                    "CoderInvocation",
                    "MechanicalInvocation",
                    "get_coder_adapter",
                }
            ):
                continue
            for member in node.body:
                if not isinstance(member, ast.FunctionDef) or member.name != "execute":
                    continue
                if len(member.args.args) < 2:
                    continue
                annotation = member.args.args[1].annotation
                if annotation is not None and ast.unparse(annotation).endswith(
                    "ExecutionContextEnvelope"
                ):
                    found.append(f"{path.relative_to(root)}:{node.name}")
    return tuple(sorted(found))


def _stage_audits(root: Path) -> tuple[tuple[StageAudit, ...], tuple[Check, ...]]:
    _add_source_path(root)
    from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog

    pack = root / "docs" / "reference-packs" / "new-project-v1"
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        pack,
        executable_stage_refs=STAGE_IDS,
    )
    expected_transitions = {
        "technical-discovery": "implementation-design",
        "implementation-design": "implementation",
        "implementation": "quality-assurance",
    }
    for source_stage, target_stage in expected_transitions.items():
        transition = catalog.lifecycle.transition_for(source_stage, "completed")
        if transition.target_stage_id != target_stage:
            raise ValueError(
                f"configured lifecycle transition mismatch: {source_stage}->{target_stage}"
            )
    mutable_source = (
        root / "src" / "agentsorch" / "lifecycle" / "mutable_execution.py"
    ).read_text(encoding="utf-8")
    configured_source = (
        root / "src" / "agentsorch" / "lifecycle" / "configured.py"
    ).read_text(encoding="utf-8")
    fake_type_enforced = (
        "type(executor) is not DeterministicMutableFake" in mutable_source
        and "only_deterministic_mutable_fake_supported" in mutable_source
        and "not isinstance(executor, DeterministicMutableFake)" in configured_source
    )
    mutable_external_seam = all(
        marker in mutable_source
        for marker in (
            "StagingWorkspaceExecutor",
            "execute_in_workspace",
            "staging_workspace(read_scope=coordinates.read_scope)",
            "recover_staged_mutable_execution",
        )
    )
    lifecycle_implementations = _process_lifecycle_executor_implementations(root)
    from agentsorch.execution.adapters import get_coder_adapter

    codex_adapter = get_coder_adapter("codex-cli")
    codex_mechanical_adapter = all(
        callable(getattr(codex_adapter, method, None))
        for method in ("build_lifecycle_invocation", "run")
    )
    codex_compatibility = getattr(codex_adapter, "lifecycle_compatibility", None)
    codex_governed_execution_supported = bool(
        getattr(codex_compatibility, "governed_execution_supported", False)
        and getattr(codex_compatibility, "project_configuration_isolated", False)
        and getattr(codex_compatibility, "structured_output", False)
    )
    process_executor_exists = bool(lifecycle_implementations)
    codex_bridge_available = (
        process_executor_exists
        and codex_mechanical_adapter
        and codex_governed_execution_supported
    )

    audits: list[StageAudit] = []
    checks: list[Check] = []
    for stage_id in STAGE_IDS:
        stage = catalog.lifecycle.stage(stage_id)
        policy = catalog.policy(stage.execution_policy_ref)
        bindings = tuple(catalog.binding(ref) for ref in policy.eligible_binding_refs)
        capable = tuple(
            binding
            for binding in bindings
            if set(policy.required_capabilities).issubset(binding.capabilities)
        )
        capable_non_fake = tuple(
            binding.id for binding in capable if binding.implementation_kind != "fake_executor"
        )
        mutable = policy.mutable_execution is not None
        runtime_fake_only = mutable and fake_type_enforced
        fake_only = runtime_fake_only or not capable_non_fake
        generic_seam = not mutable or mutable_external_seam
        process_backed_bindings = tuple(
            binding.id
            for binding in capable
            if binding.implementation_kind == "executor"
            and binding.availability_probe == "process-backed-coder"
        )
        real_process_executor = bool(process_backed_bindings) and process_executor_exists
        real_codex = real_process_executor and codex_governed_execution_supported
        blockers: list[str] = []
        if not capable_non_fake:
            blockers.append("no non-fake binding satisfies the policy capabilities")
        if runtime_fake_only:
            blockers.append("mutable runtime requires exact DeterministicMutableFake and fake binding")
        if generic_seam and not process_backed_bindings:
            blockers.append(
                "no eligible binding declares the generic process-backed executor "
                "for this stage"
            )
        if not process_executor_exists:
            blockers.append("no concrete process-backed LifecycleExecutor adapter is shipped")
        elif not codex_mechanical_adapter:
            blockers.append("Codex mechanical adapter cannot build and run an invocation")
        elif not codex_governed_execution_supported:
            blockers.append(
                "Codex governed execution is unsupported because project configuration "
                "isolation and capability enforcement are not certified"
            )
        classification: Readiness = "READY" if real_codex else "FOUNDATION_BLOCKER"
        audits.append(
            StageAudit(
                stage=stage_id,
                runtime_path=(
                    "ConfiguredLifecycleRuntime.advance -> execute_mutable_proposal"
                    if mutable
                    else "ConfiguredLifecycleRuntime.advance -> "
                    "GovernedExecutionRuntime.execute_lifecycle"
                ),
                executor_contract=(
                    "exact DeterministicMutableFake + MutableCapabilities"
                    if runtime_fake_only
                    else (
                        "LifecycleExecutor.execute_in_workspace("
                        "ExecutionContextEnvelope, staging_workspace) -> ExecutionResult"
                        if mutable
                        else "LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult"
                    )
                ),
                configured_bindings=tuple(
                    f"{item.id}:{item.implementation_kind}" for item in bindings
                ),
                capable_non_fake_bindings=capable_non_fake,
                fake_only=fake_only,
                generic_lifecycle_executor_path_exists=generic_seam,
                real_process_backed_executor_available=real_process_executor,
                real_codex_runnable=real_codex,
                classification=classification,
                blockers=tuple(blockers),
            )
        )
        seam_detail = (
            (
                f"{stage_id} reaches the generic governed mutable staging contract"
                if mutable
                else f"{stage_id} reaches the generic LifecycleExecutor contract; "
                "A1 does not change its selected organization binding"
            )
            if generic_seam
            else f"{stage_id} does not expose a generic LifecycleExecutor contract"
        )
        checks.append(
            _check(
                GENERIC_SEAM_CHECK_IDS[stage_id],
                generic_seam,
                "FOUNDATION_BLOCKER",
                seam_detail,
            )
        )
        process_detail = (
            f"{stage_id} can select process-backed bindings: "
            f"{', '.join(process_backed_bindings)}; implementations: "
            f"{', '.join(lifecycle_implementations)}"
            if real_process_executor
            else f"{stage_id}: no selected process-backed LifecycleExecutor binding is available "
            "on its path"
        )
        checks.append(
            _check(
                PROCESS_EXECUTOR_CHECK_IDS[stage_id],
                real_process_executor,
                "FOUNDATION_BLOCKER",
                process_detail,
            )
        )
        real_detail = (
            f"{stage_id} has a real process-backed LifecycleExecutor wired to Codex"
            if real_codex
            else (
                f"A2 BLOCKED_BY_EXECUTOR_CAPABILITY — {stage_id}: "
                f"{'; '.join(blockers)}"
            )
        )
        checks.append(
            _check(
                COGNITIVE_CHECK_IDS[stage_id],
                real_codex,
                "FOUNDATION_BLOCKER",
                real_detail,
            )
        )

    no_fake_only = all(not item.fake_only for item in audits)
    checks.append(
        _check(
            "no_cognitive_stage_fake_only",
            no_fake_only,
            "FOUNDATION_BLOCKER",
            "all cognitive stages have a capable non-fake runtime path"
            if no_fake_only
            else "fake-only stages: "
            + ", ".join(item.stage for item in audits if item.fake_only),
        )
    )
    checks.append(
        _check(
            "real_process_backed_lifecycle_executor",
            process_executor_exists,
            "FOUNDATION_BLOCKER",
            "generic A1 implementations: " + ", ".join(lifecycle_implementations)
            if process_executor_exists
            else "no concrete process-backed LifecycleExecutor implementation is shipped",
        )
    )
    checks.append(
        _check(
            "real_codex_lifecycle_adapter",
            codex_bridge_available,
            "FOUNDATION_BLOCKER",
            "concrete implementations: " + ", ".join(lifecycle_implementations)
            if codex_bridge_available
            else (
                "CodexCliAdapter lacks certified project-configuration isolation "
                "and capability enforcement"
                if codex_mechanical_adapter
                else "CodexCliAdapter cannot build a structured Envelope lifecycle invocation"
            ),
        )
    )
    return tuple(audits), tuple(checks)


def run_preflight(
    *,
    agentsorch_repository: Path,
    target_repository: Path,
    codex_model: str | None = None,
) -> PreflightReport:
    """Inspect Product Gate readiness without executing any benchmark capability."""

    root = agentsorch_repository.resolve()
    target = target_repository.resolve()
    checks: list[Check] = []

    target_is_git = _git_repository(target)
    checks.append(
        _check(
            "neurotrack_repository_exists",
            target_is_git,
            "BENCHMARK_ONLY_GAP",
            f"Git repository: {target}" if target_is_git else f"not a Git repository: {target}",
        )
    )

    ground_truth, ground_truth_detail = _ground_truth(root)
    ground_truth_ok = ground_truth is not None
    checks.append(
        _check(
            "ground_truth_exists",
            ground_truth_ok,
            "BENCHMARK_ONLY_GAP",
            ground_truth_detail,
        )
    )
    baseline = str(ground_truth.get("baseline", "")).strip() if ground_truth else ""
    baseline_exists = False
    if target_is_git and baseline:
        baseline_exists = _git(target, "cat-file", "-e", f"{baseline}^{{commit}}").returncode == 0
    checks.append(
        _check(
            "frozen_baseline_exists",
            baseline_exists,
            "BENCHMARK_ONLY_GAP",
            f"baseline {baseline or '<missing>'} is present in target Git object database"
            if baseline_exists
            else f"baseline {baseline or '<missing>'} is unavailable",
        )
    )

    clean = False
    if _git_repository(root):
        status = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
        clean = status.returncode == 0 and not status.stdout.strip()
    checks.append(
        _check(
            "agentsorch_checkout_clean",
            clean,
            "BENCHMARK_ONLY_GAP",
            f"checkout is {'clean' if clean else 'not clean'}: {root}",
        )
    )

    demand = root / "benchmarks" / "006" / "demand.txt"
    demand_ok = demand.is_file() and bool(demand.read_text(encoding="utf-8").strip())
    checks.append(
        _check(
            "benchmark_demand_exists",
            demand_ok,
            "BENCHMARK_ONLY_GAP",
            str(demand),
        )
    )

    coder_path = root / "src" / "agentsorch" / "defaults" / "executors" / "codex.json"
    try:
        coder_raw = json.loads(coder_path.read_text(encoding="utf-8"))
        command = str(coder_raw.get("command", "")).strip()
    except (OSError, AttributeError, json.JSONDecodeError):
        command = ""
    executable = shutil.which(command) if command else None
    checks.append(
        _check(
            "codex_executable_exists",
            executable is not None,
            "BENCHMARK_ONLY_GAP",
            f"resolved {command!r} to {executable} without invoking it"
            if executable
            else f"unable to resolve Codex command {command!r}",
        )
    )

    try:
        settings, setting_errors = _coder_settings(root, codex_model)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        settings, setting_errors = {}, [str(exc)]
    model_ok = bool(settings.get("model")) and not any(
        error.startswith("model") for error in setting_errors
    )
    checks.append(
        _check(
            "codex_model_options_resolved",
            model_ok,
            "BENCHMARK_ONLY_GAP",
            f"model={settings.get('model')!r}; reasoning_effort="
            f"{settings.get('reasoning_effort')!r}"
            if model_ok
            else "; ".join(setting_errors),
        )
    )
    settings_frozen = bool(settings) and not setting_errors
    checks.append(
        _check(
            "developer_settings_frozen",
            settings_frozen,
            "BENCHMARK_ONLY_GAP",
            json.dumps(settings, sort_keys=True)
            if settings_frozen
            else "; ".join(setting_errors),
        )
    )

    checks.extend(_provider_checks(root))
    try:
        stages, stage_checks = _stage_audits(root)
        lifecycle_ok = len(stages) == len(STAGE_IDS)
        lifecycle_detail = "configured lifecycle loads through governed QA"
    except Exception as exc:  # noqa: BLE001 - readiness must fail closed on contract errors
        stages = ()
        lifecycle_ok = False
        lifecycle_detail = f"configured lifecycle cannot load through QA: {exc}"
        stage_checks = tuple(
            _check(
                check_id,
                False,
                "FOUNDATION_BLOCKER",
                f"{stage_id}: lifecycle audit unavailable: {exc}",
            )
            for stage_id in STAGE_IDS
            for check_id in (
                GENERIC_SEAM_CHECK_IDS[stage_id],
                PROCESS_EXECUTOR_CHECK_IDS[stage_id],
                COGNITIVE_CHECK_IDS[stage_id],
            )
        ) + (
            _check(
                "no_cognitive_stage_fake_only",
                False,
                "FOUNDATION_BLOCKER",
                f"cannot prove non-fake cognitive paths: {exc}",
            ),
            _check(
                "real_process_backed_lifecycle_executor",
                False,
                "FOUNDATION_BLOCKER",
                f"cannot prove a real process-backed lifecycle executor: {exc}",
            ),
            _check(
                "real_codex_lifecycle_adapter",
                False,
                "FOUNDATION_BLOCKER",
                f"cannot prove a real Codex lifecycle adapter: {exc}",
            ),
        )
    checks.append(
        _check(
            "lifecycle_through_qa_exists",
            lifecycle_ok,
            "FOUNDATION_BLOCKER",
            lifecycle_detail,
        )
    )
    checks.extend(stage_checks)

    failures = [item for item in checks if not item.passed]
    overall: Readiness
    if any(item.classification == "FOUNDATION_BLOCKER" for item in failures):
        overall = "FOUNDATION_BLOCKER"
    elif failures:
        overall = "BENCHMARK_ONLY_GAP"
    else:
        overall = "READY"
    return PreflightReport(
        schema_version=2,
        benchmark="006-product-gate",
        ready=not failures,
        overall_status=overall,
        agentsorch_repository=str(root),
        target_repository=str(target),
        checks=tuple(checks),
        stages=stages,
    )


def render_human(report: PreflightReport) -> str:
    """Render concise operator-facing readiness output."""

    lines = [
        "Benchmark 006 Product Gate preflight",
        f"Overall: {report.overall_status} ({'READY' if report.ready else 'NOT READY'})",
        f"AgentsOrch: {report.agentsorch_repository}",
        f"Target: {report.target_repository}",
        "",
        "Checks:",
    ]
    for item in report.checks:
        marker = "PASS" if item.passed else "FAIL"
        lines.append(f"  [{marker}] {item.id} [{item.classification}] — {item.detail}")
    lines.extend(("", "Stages:"))
    for stage in report.stages:
        lines.append(
            f"  {stage.stage}: {stage.classification}; fake_only={str(stage.fake_only).lower()}; "
            "generic_lifecycle_executor_path="
            f"{str(stage.generic_lifecycle_executor_path_exists).lower()}; "
            "real_process_backed_executor="
            f"{str(stage.real_process_backed_executor_available).lower()}; "
            f"real_codex={str(stage.real_codex_runnable).lower()}"
        )
        for blocker in stage.blockers:
            lines.append(f"    blocker: {blocker}")
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only readiness audit for Benchmark 006 Product Gate."
    )
    parser.add_argument("--repository", required=True, type=Path, help="NeuroTrack_MS checkout")
    parser.add_argument(
        "--agentsorch-repository",
        type=Path,
        default=Path(__file__).resolve().parents[3],
        help="AgentsOrch checkout (defaults to the checkout containing this script)",
    )
    parser.add_argument(
        "--codex-model",
        help="Concrete model to freeze when the executor definition has no model default",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the preflight and return nonzero until every required check passes."""

    args = _parser().parse_args(argv)
    report = run_preflight(
        agentsorch_repository=args.agentsorch_repository,
        target_repository=args.repository,
        codex_model=args.codex_model,
    )
    if args.json:
        print(json.dumps(report.to_mapping(), indent=2, sort_keys=False))
    else:
        print(render_human(report), end="")
    return 0 if report.ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
