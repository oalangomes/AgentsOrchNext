"""Regression tests for governed benchmark manifest and execution identity contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.executor.core import (
    BENCHMARK_SPECS,
    BenchmarkManifestError,
    build_plan,
    execution_identity,
    execute_manifest,
    load_manifest,
    manifest_fingerprint,
)

SHA = "a" * 40
REVISION = "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
FAMILY_CASES = {
    "006": ("oalangomes/NeuroTrack_MS", REVISION),
    "006A": (
        "oalangomes/NeuroTrack_Web",
        "53a129faab4feff42d1e4fe239ccbeb3f206b4c0",
    ),
    "006B": (
        "oalangomes/neurotrack-app",
        "25700b6a9a866f404678e70669deba60e338e0a2",
    ),
    "006C": (
        "oalangomes/agentsorch",
        "63c9288bff7409c31ad19fda63e49f00894d4b4e",
    ),
}


def _manifest_text(
    *,
    mode: str = "hybrid",
    budget: int = 80,
    driver: str = "006-native",
    spec_id: str = "006",
    repository: str = "oalangomes/NeuroTrack_MS",
    revision: str = REVISION,
) -> str:
    benchmark_id = f"{spec_id.lower()}-{mode}"
    return f"""\
schema_version: 1
benchmark_id: {benchmark_id}
driver: {driver}
corpus:
  id: "{spec_id}"
  repository: {repository}
  revision: "{revision}"
parameters:
  retrieval_mode: {mode}
  candidate_budget: {budget}
"""


def _family_manifest_text(spec_id: str, *, mode: str = "hybrid") -> str:
    repository, revision = FAMILY_CASES[spec_id]
    return _manifest_text(
        mode=mode,
        driver="006-family-solr",
        spec_id=spec_id,
        repository=repository,
        revision=revision,
    )


def _write_manifest(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "benchmark.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_manifest_builds_frozen_hybrid_plan(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _manifest_text()))

    plan = build_plan(payload, SHA)

    assert plan["driver"] == "006-native"
    assert plan["benchmark_spec"] == "006"
    assert plan["requirements"] == {
        "solr": True,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }
    assert plan["parameters"] == {"retrieval_mode": "hybrid", "candidate_budget": 80}
    assert plan["manifest_fingerprint"].startswith("sha256:")
    assert plan["execution_identity"].startswith("sha256:")


def test_qdrant_dense_plan_uses_isolated_qdrant_without_solr(tmp_path: Path) -> None:
    payload = load_manifest(
        _write_manifest(
            tmp_path,
            _manifest_text(mode="dense", driver="006-qdrant"),
        )
    )

    plan = build_plan(payload, SHA)

    assert plan["driver"] == "006-qdrant"
    assert plan["requirements"] == {
        "solr": False,
        "qdrant": True,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }
    assert plan["parameters"] == {"retrieval_mode": "dense", "candidate_budget": 80}


def test_qdrant_driver_rejects_lexical_mode(tmp_path: Path) -> None:
    path = _write_manifest(
        tmp_path,
        _manifest_text(mode="lexical", driver="006-qdrant"),
    )

    with pytest.raises(BenchmarkManifestError, match="does not support retrieval mode"):
        load_manifest(path)


@pytest.mark.parametrize("spec_id", ["006", "006A", "006B", "006C"])
def test_family_driver_accepts_registered_frozen_specs(tmp_path: Path, spec_id: str) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _family_manifest_text(spec_id)))

    plan = build_plan(payload, SHA)

    repository, revision = FAMILY_CASES[spec_id]
    assert plan["benchmark_spec"] == spec_id
    assert plan["driver"] == "006-family-solr"
    assert plan["corpus"]["repository"] == repository
    assert plan["corpus"]["revision"] == revision
    assert str(plan["corpus"]["checksum"])
    assert str(plan["corpus"]["projection_fingerprint"]).startswith("sha256:")
    assert plan["requirements"] == {
        "solr": True,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }


def test_legacy_native_driver_does_not_silently_accept_006a(tmp_path: Path) -> None:
    repository, revision = FAMILY_CASES["006A"]
    path = _write_manifest(
        tmp_path,
        _manifest_text(
            driver="006-native",
            spec_id="006A",
            repository=repository,
            revision=revision,
        ),
    )

    with pytest.raises(BenchmarkManifestError, match="does not support benchmark spec"):
        load_manifest(path)


def test_family_spec_registry_keeps_runtime_specs_separate_from_ground_truth() -> None:
    assert set(BENCHMARK_SPECS) == {"006", "006A", "006B", "006C"}
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "006" / "family" / "specs.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert all("ground_truth" not in scenario for scenario in payload["scenarios"])


def test_manifest_fingerprint_is_semantic_not_yaml_formatting(tmp_path: Path) -> None:
    first = load_manifest(_write_manifest(tmp_path, _manifest_text()))
    second_path = tmp_path / "reordered.yaml"
    second_path.write_text(
        f"""\
driver: 006-native
benchmark_id: 006-hybrid
schema_version: 1
parameters: {{candidate_budget: 80, retrieval_mode: hybrid}}
corpus: {{revision: "{REVISION}", repository: oalangomes/NeuroTrack_MS, id: "006"}}
""",
        encoding="utf-8",
    )
    second = load_manifest(second_path)

    assert manifest_fingerprint(first) == manifest_fingerprint(second)


def test_execution_identity_is_bound_to_repository_sha(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _manifest_text()))

    assert execution_identity(payload, "a" * 40) != execution_identity(payload, "b" * 40)


def test_manifest_rejects_arbitrary_command_surface(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, _manifest_text() + "command: rm -rf /\n")

    with pytest.raises(BenchmarkManifestError, match="schema validation failed"):
        load_manifest(path)


def test_manifest_rejects_unregistered_driver(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, _manifest_text().replace("006-native", "shell"))

    with pytest.raises(BenchmarkManifestError, match="not allowlisted"):
        load_manifest(path)


def test_manifest_rejects_unregistered_benchmark_spec(tmp_path: Path) -> None:
    path = _write_manifest(
        tmp_path,
        _manifest_text(
            driver="006-family-solr",
            spec_id="006Z",
            repository="oalangomes/example",
            revision="0" * 40,
        ),
    )

    with pytest.raises(BenchmarkManifestError, match="benchmark spec is not allowlisted"):
        load_manifest(path)


def test_driver_policy_rejects_corpus_revision_drift(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, _manifest_text().replace(REVISION, "0" * 40))

    with pytest.raises(BenchmarkManifestError, match="requires frozen corpus identity"):
        load_manifest(path)


def test_family_policy_rejects_repository_drift(tmp_path: Path) -> None:
    repository, revision = FAMILY_CASES["006B"]
    path = _write_manifest(
        tmp_path,
        _manifest_text(
            driver="006-family-solr",
            spec_id="006B",
            repository=repository + "-wrong",
            revision=revision,
        ),
    )

    with pytest.raises(BenchmarkManifestError, match="requires frozen corpus identity"):
        load_manifest(path)


def test_driver_policy_rejects_candidate_budget_tuning(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, _manifest_text(budget=81))

    with pytest.raises(BenchmarkManifestError, match="freezes candidate_budget at 80"):
        load_manifest(path)


def test_lexical_plan_does_not_require_ollama(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _manifest_text(mode="lexical")))

    plan = build_plan(payload, SHA)

    assert plan["requirements"] == {
        "solr": True,
        "qdrant": False,
        "ollama": False,
        "ollama_model": None,
    }


def test_missing_corpus_produces_failed_evidence_envelope(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _manifest_text()))
    evidence_root = tmp_path / "evidence"

    evidence = execute_manifest(
        payload,
        repository_sha=SHA,
        evidence_root=evidence_root,
        python_executable="python",
        environ={"HOME": str(tmp_path)},
    )

    assert evidence["status"] == "failed"
    assert evidence["failure_category"] == "precondition_failure"
    evidence_files = list(evidence_root.glob("*/evidence.json"))
    assert len(evidence_files) == 1


def test_workflow_dispatch_requires_explicit_exact_sha_and_no_secret_inheritance() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")

    assert "repository_sha:" in workflow
    assert "DISPATCH_SHA: ${{ inputs.repository_sha || '' }}" in workflow
    assert 'benchmark_sha="$DISPATCH_SHA"' in workflow
    assert "Benchmark SHA must be an exact full commit SHA." in workflow
    assert "secrets: inherit" not in workflow


def test_workflow_provisions_qdrant_only_for_qdrant_driver() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")

    assert "requires_qdrant" in workflow
    assert "Start pinned isolated Qdrant" in workflow
    assert "--profile qdrant" in workflow
    assert "QDRANT_URL=$qdrant_url" in workflow
    assert "agentsorch-governed-benchmark-${GITHUB_RUN_ID}" in workflow
    assert "Stop isolated benchmark services" in workflow
