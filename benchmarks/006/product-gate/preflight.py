#!/usr/bin/env python3
"""Read-only readiness checks for Benchmark 006 Product Gate.

The preflight inspects configuration and source contracts only. It never runs a
lifecycle, executor, retrieval provider, index operation, or benchmark arm.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

from dulwich import porcelain
from dulwich.index import get_unstaged_changes
from dulwich.objects import Commit
from dulwich.repo import Repo
from jsonschema import Draft202012Validator


sys.dont_write_bytecode = True

Readiness = Literal["READY", "FOUNDATION_BLOCKER", "BENCHMARK_ONLY_GAP"]
STAGE_IDS = (
    "technical-discovery",
    "implementation-design",
    "implementation",
    "quality-assurance",
)
COGNITIVE_CHECK_IDS = {
    stage_id: f"{stage_id.replace('-', '_')}_selected_executor_ready" for stage_id in STAGE_IDS
}

# Benchmark admission policy for the Developer treatment and supported offline checks.
DEVELOPER_FAMILY = "opencode"
ADAPTER_SURFACES = {"opencode-cli": ("opencode", "1.18.35", {"sandbox"})}
PRODUCT_GATE = Path("benchmarks/006/product-gate")
JsonObject = dict[str, Any]
GENERIC_SEAM_CHECK_IDS = {
    stage_id: f"{stage_id.replace('-', '_')}_generic_lifecycle_executor_seam"
    for stage_id in STAGE_IDS
}
PROCESS_EXECUTOR_CHECK_IDS = {
    stage_id: f"{stage_id.replace('-', '_')}_process_backed_executor" for stage_id in STAGE_IDS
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
    selected_binding_ref: str | None
    selected_executor_id: str | None
    selected_executor_ready: bool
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
    retrieval_diagnostics: tuple[Check, ...] = ()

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
            "retrieval_diagnostics": [item.to_mapping() for item in self.retrieval_diagnostics],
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


def _ground_truth(root: Path) -> tuple[dict[str, object] | None, str]:
    path = root / "benchmarks" / "006" / "ground-truth.json"
    if not path.is_file():
        return None, f"missing {path}"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"invalid ground truth: {exc}"
    if not isinstance(value, dict):
        return None, "ground truth must be a JSON object"
    return {str(key): item for key, item in value.items()}, str(path)


def _provider_checks(root: Path) -> tuple[Check, Check]:
    providers = root / "src" / "agentsorch" / "defaults" / "context-providers"
    local_path = providers / "local-semantic-code.json"
    try:
        local = json.loads(local_path.read_text(encoding="utf-8"))
        defaults = json.loads(
            (root / "src" / "agentsorch" / "defaults" / "config.json").read_text(encoding="utf-8")
        )
        developer = json.loads(
            (
                root / "src" / "agentsorch" / "defaults" / "context-profiles" / "developer.json"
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
    except (OSError, KeyError, AttributeError, TypeError, ValueError) as exc:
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
    source = root / "src"
    expected = source / "agentsorch" / "__init__.py"
    if not expected.is_file():
        raise ValueError(f"AgentsOrch sources unavailable: {expected}")
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))

    import agentsorch

    if agentsorch.__file__ is None or Path(agentsorch.__file__).resolve() != expected.resolve():
        raise ValueError("loaded AgentsOrch package differs from the audited checkout")


def _repository_checks(root: Path, target: Path, baseline: str) -> tuple[str, tuple[Check, ...]]:
    target_exists = baseline_exists = clean = False
    revision = ""
    baseline_detail = f"target commit {baseline or '<missing>'} is unavailable"
    try:
        with Repo(str(target)) as repository:
            target_exists = not repository.bare
            if target_exists and re.fullmatch(r"[0-9a-f]{40}", baseline):
                baseline_exists = isinstance(repository[baseline.encode("ascii")], Commit)
                if baseline_exists:
                    baseline_detail = f"target commit {baseline} is present"
    except Exception as exc:  # noqa: BLE001 - unreadable Git metadata cannot prove a baseline
        baseline_detail = f"target baseline unavailable: {exc}"
    clean_detail = f"checkout status unavailable: {root}"
    try:
        with Repo(str(root)) as repository:
            head = repository.head()
            if repository.bare or not isinstance(repository[head], Commit):
                raise ValueError("expected a working tree with a commit at HEAD")
            revision = head.decode("ascii")
            # Read raw working-tree content without invoking Git normalization filters.
            index = repository.open_index()
            clean = not (
                any(porcelain.get_tree_changes(repository, index).values())
                or any(get_unstaged_changes(index, repository.path))
                or any(
                    porcelain.get_untracked_paths(
                        repository.path,
                        repository.path,
                        index,
                        exclude_ignored=True,
                        untracked_files="all",
                        repo=repository,
                    )
                )
            )
            clean_detail = f"checkout is {'clean' if clean else 'dirty'}: {root}"
    except Exception as exc:  # noqa: BLE001 - unreadable Git metadata cannot prove cleanliness
        clean_detail = f"checkout status unavailable: {exc}"

    return revision, (
        _check("neurotrack_repository_exists", target_exists, "BENCHMARK_ONLY_GAP", str(target)),
        _check(
            "frozen_baseline_exists",
            baseline_exists,
            "BENCHMARK_ONLY_GAP",
            baseline_detail,
        ),
        _check("agentsorch_checkout_clean", clean, "BENCHMARK_ONLY_GAP", clean_detail),
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object member")
        result[key] = value
    return result


def _read_json(raw: bytes) -> JsonObject:
    value = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _validate(value: JsonObject, schema: JsonObject) -> None:
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    error = next(validator.iter_errors(value), None)
    if error is not None:
        location = ".".join(str(item) for item in error.absolute_path) or "document"
        raise ValueError(f"invalid {location}: {error.validator}")


def _identity_differences(manifest: JsonObject) -> list[str]:
    direct = manifest["direct_developer"]
    governed = manifest["governed_developer"]
    differences = [key for key in governed if key != "permissions" and direct[key] != governed[key]]
    changed_permissions = {
        key
        for key in governed["permissions"]
        if direct["permissions"][key] != governed["permissions"][key]
    }
    if changed_permissions != manifest["permission_differences"].keys():
        differences.append("permissions (observed differences must have exact treatment rationale)")
    return sorted(differences)


def _definition_error(root: Path, identity: JsonObject, *, developer: bool) -> str | None:
    try:
        _add_source_path(root)
    except (ImportError, OSError, ValueError) as exc:
        return str(exc)
    from agentsorch.execution.adapters import CoderAdapterError, get_coder_adapter
    from agentsorch.models import CoderDefinition

    executor_id = identity["executor_id"]
    try:
        definitions = root / "src" / "agentsorch" / "defaults" / "executors"
        raw = _read_json((definitions / f"{executor_id}.json").read_bytes())
        definition = CoderDefinition.from_mapping(executor_id, raw)
        if identity["adapter"] != definition.adapter:
            raise ValueError("adapter differs from the selected executor definition")
        adapter = get_coder_adapter(definition.adapter)
        if not callable(getattr(adapter, "build_lifecycle_invocation", None)):
            raise ValueError("adapter cannot build a lifecycle process invocation")
        if not callable(getattr(adapter, "run", None)):
            raise ValueError("adapter does not expose the lifecycle process contract")
        surface = ADAPTER_SURFACES.get(definition.adapter)
        if surface is None or identity["executor_family"] != surface[0]:
            raise ValueError("executor family has no supported Product Gate adapter surface")
        if developer and identity["executor_family"] != DEVELOPER_FAMILY:
            raise ValueError("Product Gate requires the selected Developer family")
        command = identity["command"]
        if command != definition.command and not Path(command).is_absolute():
            raise ValueError("executable override must use an absolute command")
        if definition.environment:
            raise ValueError(
                "executor definition contains environment overrides outside the freeze"
            )
    except (OSError, ValueError, CoderAdapterError) as exc:
        return f"{executor_id}: {exc}"
    return None


def _option_error(identity: JsonObject, root: Path) -> str | None:
    from agentsorch.models import CoderDefinition

    executor_id = identity["executor_id"]
    path = root / "src" / "agentsorch" / "defaults" / "executors" / f"{executor_id}.json"
    try:
        definition = CoderDefinition.from_mapping(executor_id, _read_json(path.read_bytes()))
        _, _, supported_options = ADAPTER_SURFACES[definition.adapter]
        unknown = identity["options"].keys() - supported_options
        if unknown:
            raise ValueError(f"unconsumed adapter options: {', '.join(sorted(unknown))}")
        definition.validate_option("model", identity["provider_model"])
        for name, value in identity["options"].items():
            definition.validate_option(name, value)
    except (OSError, ValueError, KeyError) as exc:
        return str(exc)
    return None


def _binary_identity(identity: JsonObject) -> tuple[bool, bool]:
    try:
        command = identity.get("command", "")
        resolved = shutil.which(command) if command else None
        if resolved is None:
            return False, False
        executable = Path(resolved).resolve(strict=True)
        if not executable.is_file() or not os.access(executable, os.X_OK):
            return False, False
        if str(executable) != identity.get("executable_path"):
            return True, False
        with executable.open("rb") as stream:
            return True, hashlib.file_digest(stream, "sha256").hexdigest() == identity.get(
                "executable_sha256"
            )
    except (OSError, RuntimeError, ValueError):
        return False, False


def _compatibility_error(identity: JsonObject, *, mutable: bool) -> str | None:
    from agentsorch.execution.adapters import (
        CoderAdapterError,
        LIFECYCLE_EXECUTION_PERMISSIONS,
        ResolvedLifecyclePermissions,
        get_coder_adapter,
        require_lifecycle_adapter_compatibility,
    )

    try:
        permissions = identity["permissions"]
        grants = tuple(item for item in LIFECYCLE_EXECUTION_PERMISSIONS if permissions[item])
        denials = tuple(item for item in LIFECYCLE_EXECUTION_PERMISSIONS if not permissions[item])
        expected_sandbox = "workspace-write" if mutable else "read-only"
        if identity["options"]["sandbox"] != expected_sandbox:
            raise ValueError("sandbox is incompatible with the lifecycle stage")
        if permissions["workspace_write"] != mutable or (
            mutable and not permissions["workspace_read"]
        ):
            raise ValueError("workspace permissions are incompatible with the lifecycle stage")
        adapter = get_coder_adapter(identity["adapter"])
        compatibility = require_lifecycle_adapter_compatibility(
            adapter, ResolvedLifecyclePermissions(grants, denials)
        )
        if identity["compatibility_profile"] != compatibility.profile:
            raise ValueError("compatibility profile differs from the registered adapter")
    except (KeyError, CoderAdapterError, ValueError) as exc:
        return str(exc)
    return None


def _load_reviewed_evidence(
    path: Path | None, schema: JsonObject, manifest: JsonObject
) -> tuple[JsonObject, str]:
    if path is None:
        raise ValueError("supply the independently reviewed host evidence")
    raw = path.read_bytes()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    if digest not in manifest["evidence_refs"]:
        raise ValueError("evidence SHA-256 is outside the freeze")
    evidence = _read_json(raw)
    _validate(evidence, {"$defs": schema["$defs"], "$ref": "#/$defs/reviewed_evidence"})
    if evidence["host"] != socket.gethostname():
        raise ValueError("reviewed evidence belongs to a different host")
    if any(evidence[key] != manifest[key] for key in ("agentsorch_revision", "target_baseline")):
        raise ValueError("reviewed evidence belongs to different source revisions")
    stages = tuple(evidence["stages"].values())
    execution_ids = {stage["execution_id"] for stage in stages}
    receipt_refs = {evidence["direct"]["receipt_ref"], *(stage["receipt_ref"] for stage in stages)}
    if len(execution_ids) != len(stages) or len(receipt_refs) != len(stages) + 1:
        raise ValueError("observed executions and receipts must be independent per stage")
    if datetime.fromisoformat(evidence["observed_at"]) > datetime.fromisoformat(
        manifest["frozen_at"]
    ):
        raise ValueError("evidence was observed after the freeze")
    return evidence, digest


def _read_audit_file(directory: Path, path: Path, digest: str) -> JsonObject:
    path = path.resolve(strict=True)
    if not path.is_relative_to(directory) or not path.is_file():
        raise ValueError("audit artifact is outside the reviewed evidence directory")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("audit artifact SHA-256 differs from reviewed evidence")
    return _read_json(raw)


def _verified_process_receipt(
    directory: Path | None,
    observed: JsonObject,
    *,
    policy_ref: str,
    binding_kind: str,
    baseline: str,
    mutable: bool,
) -> bool:
    from agentsorch.contracts import content_checksum
    from agentsorch.execution.adapters import LIFECYCLE_EXECUTION_PERMISSIONS
    from agentsorch.lifecycle.definitions import ExecutionContextEnvelope

    if directory is None:
        return False
    try:
        receipt_ref = Path(observed["receipt_ref"])
        execution_id = observed["execution_id"]
        if (
            receipt_ref.is_absolute()
            or ".." in receipt_ref.parts
            or receipt_ref.parent.name != "receipts"
            or receipt_ref.stem != execution_id
            or receipt_ref.suffix != ".json"
        ):
            return False
        run = directory / receipt_ref.parent.parent
        receipt = _read_audit_file(directory, directory / receipt_ref, observed["receipt_sha256"])
        raw_envelope = _read_audit_file(
            directory, run / "executions" / receipt_ref.name, observed["envelope_sha256"]
        )
        result = _read_audit_file(
            directory, run / "results" / receipt_ref.name, observed["result_sha256"]
        )
        envelope = ExecutionContextEnvelope.from_mapping(raw_envelope)
        identity = observed["identity"]
        process = result["outputs"]["process"]
        return (
            receipt["execution_id"] == envelope.execution_id == execution_id
            and receipt["run_id"] == envelope.run_id
            and receipt["envelope_checksum"] == envelope.checksum
            and receipt["result_checksum"] == content_checksum(result)
            and receipt["binding"]["id"] == observed["binding_ref"]
            and receipt["binding"]["implementation_kind"] == binding_kind
            and receipt["provenance"]["stage_instance_id"] == envelope.stage_instance_id
            and envelope.provenance["policy_ref"] == policy_ref
            and (envelope.schema_version == 5) == mutable
            and (
                not mutable or (envelope.base_revision == baseline and bool(envelope.isolation_ref))
            )
            and all(
                envelope.effective_permissions.get(key, False) is identity["permissions"][key]
                for key in LIFECYCLE_EXECUTION_PERMISSIONS
            )
            and result["status"] == process["terminal_status"] == "succeeded"
            and type(process["exit_code"]) is int
            and process["exit_code"] == 0
            and process["timed_out"] is False
            and process["executor_ref"] == identity["executor_id"]
            and process["adapter_ref"] == identity["adapter"]
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return False


def _doctor_matches(identity: JsonObject, evidence: JsonObject) -> bool:
    surface = ADAPTER_SURFACES.get(identity["adapter"])
    if surface is None or identity["version"] != surface[1]:
        return False
    return any(
        all(
            record[observed] == identity[frozen]
            for observed, frozen in (
                ("executable_path", "executable_path"),
                ("executable_sha256", "executable_sha256"),
                ("installed_version", "version"),
                ("compatibility_profile", "compatibility_profile"),
                ("safe_prompt_transport", "prompt_transport"),
            )
        )
        for record in evidence.get("doctor", ())
    )


@dataclass(frozen=True)
class FreezeAudit:
    """Carry independently checked freeze inputs into the per-stage audit."""

    checks: tuple[Check, ...]
    manifest: JsonObject
    evidence: JsonObject
    evidence_directory: Path | None = None


def _executor_freeze_checks(
    root: Path,
    path: Path | None,
    baseline: str,
    *,
    revision: str,
    evidence_path: Path | None = None,
) -> FreezeAudit:
    gap: Readiness = "BENCHMARK_ONLY_GAP"
    try:
        if path is None:
            raise ValueError("supply a reviewed v1 executor freeze manifest")
        schema = _read_json((root / PRODUCT_GATE / "executor-freeze.schema.json").read_bytes())
        manifest = _read_json(path.read_bytes())
        _validate(manifest, schema)
        if manifest["status"] == "FROZEN":
            datetime.fromisoformat(manifest["frozen_at"])
    except (OSError, ValueError) as exc:
        return FreezeAudit((_check("executor_freeze_manifest", False, gap, str(exc)),), {}, {})

    is_frozen = manifest["status"] == "FROZEN"
    if not is_frozen:
        detail = "valid DRAFT. Certification requires a reviewed FROZEN manifest"
    else:
        detail = f"valid v1 declaration of FROZEN: {path}"
    checks = [_check("executor_freeze_manifest", is_frozen, gap, detail)]
    identity = manifest.get("governed_developer", {})
    if identity:
        available, matching = _binary_identity(identity)
        checks.extend(
            (
                _check(
                    "selected_executor_executable_exists",
                    available,
                    gap,
                    "selected executable is available"
                    if available
                    else "selected executable unavailable",
                ),
                _check(
                    "selected_executor_executable_matches_freeze",
                    matching,
                    gap,
                    "canonical path and SHA-256 match"
                    if matching
                    else "executable path or SHA-256 unverified",
                ),
            )
        )
    else:
        matching = False
    if not is_frozen:
        return FreezeAudit(tuple(checks), manifest, {})

    differences = _identity_differences(manifest)
    checks.extend(
        (
            _check(
                "developer_identity_comparable",
                not differences,
                gap,
                f"direct/governed divergence: {', '.join(differences)}"
                if differences
                else "declared direct and governed controls agree, including documented treatment differences",
            ),
            _check(
                "executor_freeze_revisions_match",
                bool(
                    revision
                    and baseline
                    and revision == manifest["agentsorch_revision"]
                    and baseline == manifest["target_baseline"]
                ),
                gap,
                "AgentsOrch HEAD and target ground-truth baseline must match the freeze",
            ),
        )
    )
    definition_error = _definition_error(root, identity, developer=True)
    option_error = _option_error(identity, root) if definition_error is None else definition_error
    compatibility_error = (
        _compatibility_error(identity, mutable=True)
        if definition_error is None
        else definition_error
    )
    checks.extend(
        (
            _check(
                "selected_executor_definition",
                definition_error is None,
                gap,
                definition_error or "registered executor definition and adapter match",
            ),
            _check(
                "selected_executor_model_options",
                option_error is None,
                gap,
                option_error or "explicit provider/model and options match the definition",
            ),
            _check(
                "selected_executor_lifecycle_adapter",
                compatibility_error is None,
                "FOUNDATION_BLOCKER" if definition_error is None else gap,
                compatibility_error or "declared surface fits the registered adapter",
            ),
        )
    )

    try:
        if revision != manifest["agentsorch_revision"] or baseline != manifest["target_baseline"]:
            raise ValueError("freeze belongs to different source revisions")
        evidence, detail = _load_reviewed_evidence(evidence_path, schema, manifest)
    except (OSError, ValueError) as exc:
        evidence, detail = {}, str(exc)
    checks.append(_check("executor_reviewed_host_evidence", bool(evidence), gap, detail))
    compatible = matching and compatibility_error is None and _doctor_matches(identity, evidence)
    checks.append(
        _check(
            "selected_executor_governed_compatibility",
            compatible,
            gap,
            "local binary matches reviewed version/profile and the governed adapter surface"
            if compatible
            else "local binary, certified surface and reviewed doctor evidence must agree",
        )
    )
    direct = evidence.get("direct", {})
    direct_matches = bool(
        direct
        and direct["identity"] == manifest["direct_developer"]
        and direct["mode"] == manifest["direct_baseline_mode"]
    )
    checks.append(
        _check(
            "direct_developer_observed",
            direct_matches,
            gap,
            "reviewed direct smoke matches the freeze"
            if direct_matches
            else "missing or divergent direct smoke evidence",
        )
    )
    evidence_directory = evidence_path.resolve().parent if evidence_path and evidence else None
    return FreezeAudit(tuple(checks), manifest, evidence, evidence_directory)


def _stage_audits(
    root: Path,
    freeze: FreezeAudit | None = None,
) -> tuple[tuple[StageAudit, ...], tuple[Check, ...]]:
    _add_source_path(root)
    from agentsorch.execution.lifecycle_process import ProcessBackedLifecycleExecutor
    from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog

    manifest = freeze.manifest if freeze else {}
    evidence = freeze.evidence if freeze else {}
    pack = root / "docs" / "reference-packs" / "new-project-v1"
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        pack, executable_stage_refs=STAGE_IDS
    )
    for source, target in pairwise(STAGE_IDS):
        if catalog.lifecycle.transition_for(source, "completed").target_stage_id != target:
            raise ValueError(f"configured lifecycle transition mismatch: {source}->{target}")

    audits: list[StageAudit] = []
    checks: list[Check] = []
    for stage_id in STAGE_IDS:
        stage = catalog.lifecycle.stage(stage_id)
        policy = catalog.policy(stage.execution_policy_ref)
        mutable = policy.mutable_execution is not None
        bindings = tuple(catalog.binding(ref) for ref in policy.eligible_binding_refs)
        capable = tuple(
            binding.id
            for binding in bindings
            if set(policy.required_capabilities) <= set(binding.capabilities)
            and binding.implementation_kind != "fake_executor"
            and (not mutable or binding.implementation_kind == "executor")
        )
        method = "execute_in_workspace" if mutable else "execute"
        boundary = "lifecycle-mutable-staging" if mutable else "lifecycle-read-only"
        seam = bool(capable) and callable(getattr(ProcessBackedLifecycleExecutor, method, None))
        expected_binding = manifest.get("governed_bindings", {}).get(stage_id)
        observed = evidence.get("stages", {}).get(stage_id, {})
        identity = observed.get("identity", {})
        selected = None
        if observed and set(observed["binding_availability"]) == set(policy.eligible_binding_refs):
            selection = catalog.select_binding(policy, observed["binding_availability"])
            if selection.binding:
                selected = selection.binding.id
        binding_verified = (
            selected is not None
            and selected == expected_binding
            and selected == observed["binding_ref"]
            and selected in capable
        )
        process_verified = (
            seam
            and binding_verified
            and observed["execution_boundary"] == boundary
            and _verified_process_receipt(
                freeze.evidence_directory if freeze else None,
                observed,
                policy_ref=policy.id,
                binding_kind=catalog.binding(observed["binding_ref"]).implementation_kind,
                baseline=manifest.get("target_baseline", ""),
                mutable=mutable,
            )
        )
        failures: list[tuple[Readiness, str]] = []
        if not seam:
            failures.append(
                ("FOUNDATION_BLOCKER", "no capable non-fake path to the lifecycle process seam")
            )
        if expected_binding is None:
            failures.append(("BENCHMARK_ONLY_GAP", "frozen stage binding reference is missing"))
        elif expected_binding not in capable:
            failures.append(
                ("BENCHMARK_ONLY_GAP", "frozen binding is ineligible for the stage policy")
            )
        if not process_verified:
            failures.append(
                (
                    "FOUNDATION_BLOCKER",
                    "reviewed process receipt for the binding selected by stage policy is missing or mismatched",
                )
            )
        if process_verified:
            definition_error = _definition_error(root, identity, developer=mutable)
            compatibility_error = definition_error or _compatibility_error(
                identity, mutable=mutable
            )
            option_error = definition_error or _option_error(identity, root)
            if compatibility_error or option_error:
                failures.append(("FOUNDATION_BLOCKER", compatibility_error or option_error or ""))
            if not _binary_identity(identity)[1] or not _doctor_matches(identity, evidence):
                failures.append(
                    (
                        "BENCHMARK_ONLY_GAP",
                        "stage binary/version lacks matching reviewed host proof",
                    )
                )
            if stage_id == "implementation" and identity != manifest.get("governed_developer"):
                failures.append(
                    (
                        "BENCHMARK_ONLY_GAP",
                        "observed governed Developer identity differs from the freeze",
                    )
                )

        classification: Readiness
        if any(kind == "FOUNDATION_BLOCKER" for kind, _ in failures):
            classification = "FOUNDATION_BLOCKER"
        elif failures:
            classification = "BENCHMARK_ONLY_GAP"
        else:
            classification = "READY"
        blockers = tuple(detail for _, detail in failures)
        audits.append(
            StageAudit(
                stage=stage_id,
                runtime_path=(
                    "ConfiguredLifecycleRuntime.advance -> execute_mutable_proposal"
                    if mutable
                    else "ConfiguredLifecycleRuntime.advance -> GovernedExecutionRuntime.execute_lifecycle"
                ),
                executor_contract=f"LifecycleExecutor.{method}(ExecutionContextEnvelope) -> ExecutionResult",
                configured_bindings=tuple(
                    f"{binding.id}:{binding.implementation_kind}" for binding in bindings
                ),
                capable_non_fake_bindings=capable,
                fake_only=not capable,
                generic_lifecycle_executor_path_exists=seam,
                real_process_backed_executor_available=process_verified,
                selected_binding_ref=selected,
                selected_executor_id=identity.get("executor_id") if process_verified else None,
                selected_executor_ready=not failures,
                classification=classification,
                blockers=blockers,
            )
        )
        checks.extend(
            (
                _check(
                    GENERIC_SEAM_CHECK_IDS[stage_id],
                    seam,
                    "FOUNDATION_BLOCKER",
                    f"{stage_id}: governed {'mutable staging' if mutable else 'read-only'} contract",
                ),
                _check(
                    PROCESS_EXECUTOR_CHECK_IDS[stage_id],
                    process_verified,
                    "FOUNDATION_BLOCKER",
                    f"{stage_id}: "
                    + (
                        f"reviewed process evidence for {selected}"
                        if process_verified
                        else "no matching reviewed process evidence on the selected path"
                    ),
                ),
                _check(
                    COGNITIVE_CHECK_IDS[stage_id],
                    not failures,
                    classification,
                    "; ".join(blockers)
                    if blockers
                    else f"{stage_id}: reviewed executor path verified",
                ),
            )
        )

    checks.append(
        _check(
            "no_cognitive_stage_fake_only",
            all(not audit.fake_only for audit in audits),
            "FOUNDATION_BLOCKER",
            "each cognitive stage needs a capable non-fake path",
        )
    )
    return tuple(audits), tuple(checks)


def run_preflight(
    *,
    agentsorch_repository: Path,
    target_repository: Path,
    executor_freeze: Path | None = None,
    reviewed_evidence: Path | None = None,
) -> PreflightReport:
    """Inspect Product Gate readiness without launching processes or contacting providers."""

    root = agentsorch_repository.resolve()
    target = target_repository.resolve()
    ground_truth, ground_truth_detail = _ground_truth(root)
    baseline = str(ground_truth.get("baseline", "")).strip() if ground_truth else ""
    revision, repository_checks = _repository_checks(root, target, baseline)
    checks = list(repository_checks)
    checks.append(
        _check(
            "ground_truth_exists",
            ground_truth is not None,
            "BENCHMARK_ONLY_GAP",
            ground_truth_detail,
        )
    )
    demand = root / "benchmarks" / "006" / "demand.txt"
    try:
        demand_ok = bool(demand.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        demand_ok = False
    checks.append(_check("benchmark_demand_exists", demand_ok, "BENCHMARK_ONLY_GAP", str(demand)))

    freeze = _executor_freeze_checks(
        root, executor_freeze, baseline, revision=revision, evidence_path=reviewed_evidence
    )
    checks.extend(freeze.checks)
    try:
        stages, stage_checks = _stage_audits(root, freeze)
        lifecycle_detail = "configured lifecycle loads through governed QA"
    except Exception as exc:  # noqa: BLE001 - contract inspection must fail closed
        stages, stage_checks = (), ()
        lifecycle_detail = f"configured lifecycle audit unavailable: {exc}"
    checks.append(
        _check(
            "lifecycle_through_qa_exists",
            len(stages) == len(STAGE_IDS),
            "FOUNDATION_BLOCKER",
            lifecycle_detail,
        )
    )
    checks.extend(stage_checks)

    failures = [check for check in checks if not check.passed]
    overall: Readiness
    if any(check.classification == "FOUNDATION_BLOCKER" for check in failures):
        overall = "FOUNDATION_BLOCKER"
    elif failures:
        overall = "BENCHMARK_ONLY_GAP"
    else:
        overall = "READY"
    return PreflightReport(
        schema_version=3,
        benchmark="006-product-gate",
        ready=not failures,
        overall_status=overall,
        agentsorch_repository=str(root),
        target_repository=str(target),
        checks=tuple(checks),
        stages=stages,
        retrieval_diagnostics=_provider_checks(root),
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
            f"  {stage.stage}: {stage.classification}; binding={stage.selected_binding_ref}; "
            f"executor={stage.selected_executor_id}; "
            f"process_evidence={str(stage.real_process_backed_executor_available).lower()}"
        )
        for blocker in stage.blockers:
            lines.append(f"    blocker: {blocker}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run the preflight and return nonzero until every required check passes."""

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
        "--executor-freeze", type=Path, help="Product Gate executor freeze v1 manifest"
    )
    parser.add_argument(
        "--reviewed-evidence", type=Path, help="Independently reviewed host evidence JSON"
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    report = run_preflight(
        agentsorch_repository=args.agentsorch_repository,
        target_repository=args.repository,
        executor_freeze=args.executor_freeze,
        reviewed_evidence=args.reviewed_evidence,
    )
    if args.json:
        print(json.dumps(report.to_mapping(), indent=2, sort_keys=False))
    else:
        print(render_human(report), end="")
    return 0 if report.ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
