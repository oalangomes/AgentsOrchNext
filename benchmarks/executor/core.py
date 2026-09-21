"""Governed, allowlisted benchmark execution outside product runtime semantics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Mapping

from jsonschema import Draft202012Validator
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = Path(__file__).with_name("manifest.schema.json")
FAMILY_SPECS_PATH = REPO_ROOT / "benchmarks" / "006" / "family" / "specs.json"
SAP_COMMERCE_SPECS_PATH = (
    REPO_ROOT / "benchmarks" / "sap_commerce_retrieval" / "specs.json"
)


class BenchmarkManifestError(ValueError):
    """Raised when a benchmark manifest violates schema or driver policy."""


@dataclass(frozen=True)
class BenchmarkSpec:
    """Frozen scientific identity for one benchmark scenario/corpus."""

    spec_id: str
    corpus_repository: str
    corpus_revision: str
    corpus_env_var: str
    corpus_directory_name: str
    corpus_checksum: str
    projection_fingerprint: str


@dataclass(frozen=True)
class DriverSpec:
    """Allowlisted execution mechanism independent from frozen corpus identity."""

    driver_id: str
    supported_benchmark_specs: frozenset[str]
    scripts_by_mode: Mapping[str, str]
    candidate_budget: int
    requires_solr: bool
    requires_qdrant: bool
    ollama_modes: frozenset[str]
    ollama_model: str | None
    passes_benchmark_spec: bool = False
    solr_instances: int = 1
    allow_github_corpus_checkout: bool = False


def _load_benchmark_specs(path: Path) -> dict[str, BenchmarkSpec]:
    registry_name = path.relative_to(REPO_ROOT).as_posix()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"unable to load frozen benchmark specs: {registry_name}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise RuntimeError(f"{registry_name} must be schema_version 1")
    raw_scenarios = payload.get("scenarios")
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise RuntimeError(f"{registry_name} must contain scenarios")

    specs: dict[str, BenchmarkSpec] = {}
    for index, raw in enumerate(raw_scenarios):
        if not isinstance(raw, dict):
            raise RuntimeError(f"{registry_name} scenario {index} must be an object")
        required = (
            "id",
            "repository",
            "revision",
            "corpus_env_var",
            "repository_dir",
            "corpus_checksum",
            "projection_fingerprint",
        )
        values = {key: raw.get(key) for key in required}
        if not all(isinstance(value, str) and value for value in values.values()):
            raise RuntimeError(f"{registry_name} scenario {index} lacks frozen identity")
        spec_id = str(values["id"])
        revision = str(values["revision"])
        checksum = str(values["corpus_checksum"])
        projection_fingerprint = str(values["projection_fingerprint"])
        if len(revision) != 40 or any(char not in "0123456789abcdef" for char in revision):
            raise RuntimeError(f"benchmark scenario {spec_id} has invalid revision")
        if len(checksum) != 64 or any(char not in "0123456789abcdef" for char in checksum):
            raise RuntimeError(f"benchmark scenario {spec_id} has invalid corpus checksum")
        if not projection_fingerprint.startswith("sha256:"):
            raise RuntimeError(
                f"benchmark scenario {spec_id} has invalid projection fingerprint"
            )
        if spec_id in specs:
            raise RuntimeError(f"duplicate benchmark scenario in {registry_name}: {spec_id}")
        specs[spec_id] = BenchmarkSpec(
            spec_id=spec_id,
            corpus_repository=str(values["repository"]),
            corpus_revision=revision,
            corpus_env_var=str(values["corpus_env_var"]),
            corpus_directory_name=str(values["repository_dir"]),
            corpus_checksum=checksum,
            projection_fingerprint=projection_fingerprint,
        )
    return specs


BENCHMARK_006_SPECS = _load_benchmark_specs(FAMILY_SPECS_PATH)
SAP_COMMERCE_SPECS = _load_benchmark_specs(SAP_COMMERCE_SPECS_PATH)
_overlap = set(BENCHMARK_006_SPECS).intersection(SAP_COMMERCE_SPECS)
if _overlap:
    raise RuntimeError(f"benchmark spec ids collide across registries: {sorted(_overlap)!r}")
BENCHMARK_SPECS = {**BENCHMARK_006_SPECS, **SAP_COMMERCE_SPECS}

DRIVERS: dict[str, DriverSpec] = {
    "006-native": DriverSpec(
        driver_id="006-native",
        supported_benchmark_specs=frozenset({"006"}),
        scripts_by_mode={
            "lexical": "benchmarks/006/native/run-solr-lexical.sh",
            "dense": "benchmarks/006/native/run-solr-dense.sh",
            "hybrid": "benchmarks/006/native/run-solr-hybrid.sh",
        },
        candidate_budget=80,
        requires_solr=True,
        requires_qdrant=False,
        ollama_modes=frozenset({"dense", "hybrid"}),
        ollama_model="embeddinggemma",
    ),
    "006-qdrant": DriverSpec(
        driver_id="006-qdrant",
        supported_benchmark_specs=frozenset({"006"}),
        scripts_by_mode={
            "dense": "benchmarks/006/native/run-qdrant-dense.sh",
            "hybrid": "benchmarks/006/native/run-qdrant-hybrid.sh",
        },
        candidate_budget=80,
        requires_solr=False,
        requires_qdrant=True,
        ollama_modes=frozenset({"dense", "hybrid"}),
        ollama_model="embeddinggemma",
    ),
    "006-family-solr": DriverSpec(
        driver_id="006-family-solr",
        supported_benchmark_specs=frozenset(BENCHMARK_006_SPECS),
        scripts_by_mode={
            "lexical": "benchmarks/006/family/run-solr-lexical.sh",
            "dense": "benchmarks/006/family/run-solr-dense.sh",
            "hybrid": "benchmarks/006/family/run-solr-hybrid.sh",
        },
        candidate_budget=80,
        requires_solr=True,
        requires_qdrant=False,
        ollama_modes=frozenset({"dense", "hybrid"}),
        ollama_model="embeddinggemma",
        passes_benchmark_spec=True,
    ),
}


def _schema() -> dict[str, Any]:
    payload = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise BenchmarkManifestError("benchmark schema must be a JSON object")
    return payload


def _benchmark_spec(payload: Mapping[str, Any]) -> BenchmarkSpec:
    corpus = payload.get("corpus")
    if not isinstance(corpus, Mapping):
        raise BenchmarkManifestError("benchmark manifest corpus must be an object")
    spec_id = str(corpus.get("id", ""))
    spec = BENCHMARK_SPECS.get(spec_id)
    if spec is None:
        raise BenchmarkManifestError(f"benchmark spec is not allowlisted: {spec_id}")
    return spec


def load_manifest(path: Path) -> dict[str, Any]:
    """Load and validate a benchmark manifest against schema and driver/spec policy."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise BenchmarkManifestError(f"unable to read benchmark manifest: {path}") from exc
    if not isinstance(raw, dict):
        raise BenchmarkManifestError("benchmark manifest must contain a YAML mapping")

    validator = Draft202012Validator(_schema())
    errors = sorted(validator.iter_errors(raw), key=lambda error: list(error.absolute_path))
    if errors:
        detail = "; ".join(error.message for error in errors[:5])
        raise BenchmarkManifestError(f"benchmark manifest schema validation failed: {detail}")

    payload = {str(key): value for key, value in raw.items()}
    _validate_driver_policy(payload)
    return payload


def _validate_driver_policy(payload: Mapping[str, Any]) -> None:
    driver_id = str(payload["driver"])
    driver = DRIVERS.get(driver_id)
    if driver is None:
        raise BenchmarkManifestError(f"benchmark driver is not allowlisted: {driver_id}")

    spec = _benchmark_spec(payload)
    if spec.spec_id not in driver.supported_benchmark_specs:
        raise BenchmarkManifestError(
            f"driver {driver_id} does not support benchmark spec {spec.spec_id!r}"
        )

    corpus = payload["corpus"]
    parameters = payload["parameters"]
    assert isinstance(corpus, dict)
    assert isinstance(parameters, dict)

    expected_corpus = {
        "id": spec.spec_id,
        "repository": spec.corpus_repository,
        "revision": spec.corpus_revision,
    }
    actual_corpus = {key: corpus.get(key) for key in expected_corpus}
    if actual_corpus != expected_corpus:
        raise BenchmarkManifestError(
            f"benchmark spec {spec.spec_id} requires frozen corpus identity {expected_corpus!r}"
        )

    mode = str(parameters["retrieval_mode"])
    if mode not in driver.scripts_by_mode:
        raise BenchmarkManifestError(
            f"driver {driver_id} does not support retrieval mode {mode!r}"
        )
    budget = int(parameters["candidate_budget"])
    if budget != driver.candidate_budget:
        raise BenchmarkManifestError(
            f"driver {driver_id} freezes candidate_budget at {driver.candidate_budget}"
        )


def canonical_manifest(payload: Mapping[str, Any]) -> bytes:
    """Return deterministic semantic bytes for manifest fingerprinting."""
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def manifest_fingerprint(payload: Mapping[str, Any]) -> str:
    """Return the manifest's stable SHA-256 identity."""
    digest = hashlib.sha256(canonical_manifest(payload)).hexdigest()
    return f"sha256:{digest}"


def execution_identity(payload: Mapping[str, Any], repository_sha: str) -> str:
    """Bind one execution identity to the exact repository SHA and manifest."""
    if len(repository_sha) != 40 or any(char not in "0123456789abcdef" for char in repository_sha):
        raise BenchmarkManifestError("repository SHA must be a full lowercase 40-character SHA")
    material = f"{repository_sha}\n{manifest_fingerprint(payload)}\n".encode()
    return f"sha256:{hashlib.sha256(material).hexdigest()}"


def build_plan(payload: Mapping[str, Any], repository_sha: str) -> dict[str, Any]:
    """Build a deterministic execution plan without running benchmark code."""
    driver = DRIVERS[str(payload["driver"])]
    spec = _benchmark_spec(payload)
    parameters = payload["parameters"]
    assert isinstance(parameters, dict)
    mode = str(parameters["retrieval_mode"])
    return {
        "schema_version": 1,
        "benchmark_id": payload["benchmark_id"],
        "benchmark_spec": spec.spec_id,
        "driver": driver.driver_id,
        "manifest_fingerprint": manifest_fingerprint(payload),
        "repository_sha": repository_sha,
        "execution_identity": execution_identity(payload, repository_sha),
        "corpus": {
            "id": spec.spec_id,
            "repository": spec.corpus_repository,
            "revision": spec.corpus_revision,
            "checksum": spec.corpus_checksum,
            "projection_fingerprint": spec.projection_fingerprint,
        },
        "parameters": {
            "retrieval_mode": mode,
            "candidate_budget": parameters["candidate_budget"],
        },
        "requirements": {
            "solr": driver.requires_solr,
            "qdrant": driver.requires_qdrant,
            "ollama": mode in driver.ollama_modes,
            "ollama_model": driver.ollama_model if mode in driver.ollama_modes else None,
            **(
                {"solr_instances": driver.solr_instances}
                if driver.requires_solr and driver.solr_instances > 1
                else {}
            ),
            **(
                {"github_corpus_checkout": True}
                if driver.allow_github_corpus_checkout
                else {}
            ),
        },
    }


def locate_corpus(
    payload: Mapping[str, Any],
    *,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Resolve an allowlisted local corpus and verify its frozen revision."""
    environment = os.environ if environ is None else environ
    spec = _benchmark_spec(payload)
    configured = environment.get(spec.corpus_env_var, "").strip()
    home = Path(environment.get("HOME", str(Path.home()))).expanduser()
    candidates = [
        Path(configured).expanduser() if configured else None,
        home / "projetos" / "GitHub" / spec.corpus_directory_name,
        home / "projects" / spec.corpus_directory_name,
        home / spec.corpus_directory_name,
    ]

    for candidate in candidates:
        if candidate is None or not (candidate / ".git").exists():
            continue
        try:
            actual = subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(candidate),
                    "rev-parse",
                    f"{spec.corpus_revision}^{{commit}}",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            continue
        if actual == spec.corpus_revision:
            return candidate.resolve()

    raise BenchmarkManifestError(
        f"frozen corpus {spec.spec_id} was not found at revision {spec.corpus_revision}"
    )


def _driver_command(
    payload: Mapping[str, Any], corpus_path: Path, python_executable: str
) -> list[str]:
    driver = DRIVERS[str(payload["driver"])]
    spec = _benchmark_spec(payload)
    parameters = payload["parameters"]
    assert isinstance(parameters, dict)
    mode = str(parameters["retrieval_mode"])
    script = (REPO_ROOT / driver.scripts_by_mode[mode]).resolve()
    if not script.is_relative_to(REPO_ROOT):
        raise BenchmarkManifestError("driver script escapes repository root")
    if not script.is_file():
        raise BenchmarkManifestError(f"registered driver script does not exist: {script}")
    command = [
        "bash",
        str(script),
        str(corpus_path),
        python_executable,
        str(parameters["candidate_budget"]),
    ]
    if driver.passes_benchmark_spec:
        command.append(spec.spec_id)
    return command


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _last_existing_path(stdout: str) -> Path | None:
    for line in reversed(stdout.splitlines()):
        candidate = Path(line.strip())
        if candidate.is_absolute() and candidate.exists():
            return candidate.resolve()
    return None


def _safe_copy_payload(source: Path | None, destination: Path) -> str | None:
    if source is None:
        return None
    allowed_root = (REPO_ROOT / "benchmarks").resolve()
    if not source.is_relative_to(allowed_root):
        raise BenchmarkManifestError("driver output path is outside the benchmark tree")
    destination.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True)
    else:
        shutil.copy2(source, destination / source.name)
    return source.relative_to(REPO_ROOT).as_posix()


def _evidence_envelope(
    *,
    payload: Mapping[str, Any],
    plan: Mapping[str, Any],
    environment: Mapping[str, str],
    started_at: str,
    driver_return_code: int | None,
    emitted_path: str | None,
    validation_status: str | None,
    failure_category: str | None,
) -> dict[str, Any]:
    run_id = environment.get("GITHUB_RUN_ID")
    artifact_name = f"benchmark-{payload['benchmark_id']}-{run_id}" if run_id else None
    return {
        "schema_version": 1,
        "kind": "GovernedBenchmarkEvidence",
        "status": "success" if failure_category is None else "failed",
        "benchmark_id": payload["benchmark_id"],
        "benchmark_spec": plan.get("benchmark_spec"),
        "driver": payload["driver"],
        "manifest_fingerprint": plan["manifest_fingerprint"],
        "repository_sha": plan["repository_sha"],
        "execution_identity": plan["execution_identity"],
        "corpus": plan["corpus"],
        "parameters": plan["parameters"],
        "requirements": plan["requirements"],
        "started_at": started_at,
        "ended_at": _utc_now(),
        "driver_return_code": driver_return_code,
        "driver_output_path": emitted_path,
        "validation_status": validation_status,
        "comparability": "not_evaluated",
        "failure_category": failure_category,
        "artifact": {"name": artifact_name, "id": None},
        "runner": {
            "os": environment.get("RUNNER_OS"),
            "arch": environment.get("RUNNER_ARCH"),
        },
    }


def _write_evidence(execution_dir: Path, evidence: Mapping[str, Any]) -> None:
    (execution_dir / "evidence.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def execute_manifest(
    payload: Mapping[str, Any],
    *,
    repository_sha: str,
    evidence_root: Path,
    python_executable: str,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Execute one allowlisted benchmark and persist an auditable evidence envelope."""
    environment = dict(os.environ if environ is None else environ)
    plan = build_plan(payload, repository_sha)
    execution_dir = evidence_root / str(plan["execution_identity"]).removeprefix("sha256:")
    execution_dir.mkdir(parents=True, exist_ok=True)
    started_at = _utc_now()

    try:
        corpus_path = locate_corpus(payload, environ=environment)
        command = _driver_command(payload, corpus_path, python_executable)
    except BenchmarkManifestError as exc:
        (execution_dir / "stdout.log").write_text("", encoding="utf-8")
        (execution_dir / "stderr.log").write_text(f"{exc}\n", encoding="utf-8")
        evidence = _evidence_envelope(
            payload=payload,
            plan=plan,
            environment=environment,
            started_at=started_at,
            driver_return_code=None,
            emitted_path=None,
            validation_status=None,
            failure_category="precondition_failure",
        )
        _write_evidence(execution_dir, evidence)
        return evidence

    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    (execution_dir / "stdout.log").write_text(result.stdout, encoding="utf-8")
    (execution_dir / "stderr.log").write_text(result.stderr, encoding="utf-8")

    emitted_path: str | None = None
    failure_category: str | None = None
    payload_dir = execution_dir / "payload"
    try:
        emitted_path = _safe_copy_payload(_last_existing_path(result.stdout), payload_dir)
    except BenchmarkManifestError:
        failure_category = "invalid_driver_output"

    validation_status: str | None = None
    validation_path = payload_dir / "validation.json"
    if validation_path.is_file():
        try:
            validation = json.loads(validation_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            validation = None
        if isinstance(validation, dict):
            if validation.get("status") is not None:
                validation_status = str(validation["status"])
            elif validation.get("classification") is not None:
                validation_status = str(validation["classification"])

    if result.returncode != 0:
        failure_category = failure_category or "driver_failure"
    elif emitted_path is None:
        failure_category = failure_category or "missing_driver_output"

    evidence = _evidence_envelope(
        payload=payload,
        plan=plan,
        environment=environment,
        started_at=started_at,
        driver_return_code=result.returncode,
        emitted_path=emitted_path,
        validation_status=validation_status,
        failure_category=failure_category,
    )
    _write_evidence(execution_dir, evidence)
    return evidence
