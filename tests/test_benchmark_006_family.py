"""Focused regression tests for the governed Benchmark 006 family contract."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from benchmarks.executor.core import BenchmarkManifestError, build_plan, load_manifest

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "benchmarks" / "006" / "family"
SHA = "a" * 40




def _runner_module():
    import importlib.util

    path = FAMILY / "run.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_family_run", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _module():
    import importlib.util

    path = FAMILY / "check_artifact.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_family_check", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("manifest_name", "spec_id", "driver", "requirements"),
    [
        (
            "006a-hybrid.yaml",
            "006A",
            "006-family-solr",
            {"solr": True, "opensearch": False, "qdrant": False},
        ),
        (
            "006b-opensearch-hybrid.yaml",
            "006B",
            "006-family-opensearch",
            {"solr": False, "opensearch": True, "qdrant": False},
        ),
        (
            "006c-qdrant-hybrid.yaml",
            "006C",
            "006-family-qdrant",
            {"solr": False, "opensearch": False, "qdrant": True},
        ),
    ],
)
def test_governed_family_backends_validate(
    manifest_name: str,
    spec_id: str,
    driver: str,
    requirements: dict[str, bool],
) -> None:
    payload = load_manifest(FAMILY / "manifests" / manifest_name)
    plan = build_plan(payload, SHA)

    assert plan["benchmark_spec"] == spec_id
    assert plan["driver"] == driver
    assert plan["parameters"] == {"retrieval_mode": "hybrid", "candidate_budget": 80}
    assert plan["requirements"] == {
        **requirements,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }


@pytest.mark.parametrize(
    "manifest_name",
    [
        "006a-opensearch-hybrid.yaml",
        "006b-opensearch-hybrid.yaml",
        "006c-opensearch-hybrid.yaml",
        "006a-qdrant-hybrid.yaml",
        "006b-qdrant-hybrid.yaml",
        "006c-qdrant-hybrid.yaml",
    ],
)
def test_cross_backend_smoke_manifests_are_registered(manifest_name: str) -> None:
    payload = load_manifest(FAMILY / "manifests" / manifest_name)
    plan = build_plan(payload, SHA)
    assert plan["benchmark_spec"] in {"006A", "006B", "006C"}
    assert plan["parameters"]["candidate_budget"] == 80


def test_qdrant_lexical_mode_fails_closed(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """schema_version: 1
benchmark_id: 006a-qdrant-lexical
driver: 006-family-qdrant
corpus:
  id: \"006A\"
  repository: oalangomes/NeuroTrack_Web
  revision: \"53a129faab4feff42d1e4fe239ccbeb3f206b4c0\"
parameters:
  retrieval_mode: lexical
  candidate_budget: 80
""",
        encoding="utf-8",
    )
    with pytest.raises(BenchmarkManifestError, match="does not support retrieval mode"):
        load_manifest(manifest)


def test_frozen_artifact_contract_accepts_recorded_006a_identity(tmp_path: Path) -> None:
    document = json.loads((FAMILY / "specs.json").read_text(encoding="utf-8"))
    scenario = next(item for item in document["scenarios"] if item["id"] == "006A")
    embedding = document["embedding"]
    artifact = tmp_path / "artifact"
    artifact.mkdir()
    snapshot = {
        "snapshot_revision": scenario["revision"],
        "corpus_checksum": scenario["corpus_checksum"],
        "projection_version": document["projection_version"],
        "projection_fingerprint": scenario["projection_fingerprint"],
        "snapshot_status": "ready",
        "embedding_provider": embedding["provider"],
        "embedding_model": embedding["model"],
        "vector_dimensions": embedding["dimensions"],
        "embedding_serializer_mode": embedding["serializer_mode"],
        "embedding_serializer_version": embedding["serializer_version"],
        "embedding_serializer_fingerprint": embedding["serializer_fingerprint"],
    }
    (artifact / "solr-index.json").write_text(
        json.dumps({"snapshot": snapshot}), encoding="utf-8"
    )

    result = _module().check(artifact, "006A", "hybrid", "solr")

    assert result["status"] == "frozen-contract-valid"
    assert result["backend"] == "solr"
    assert result["fusion"] == {"strategy": "rrf", "k": 60}
    assert (artifact / "frozen-contract.json").is_file()


def test_frozen_artifact_contract_rejects_serializer_drift(tmp_path: Path) -> None:
    document = json.loads((FAMILY / "specs.json").read_text(encoding="utf-8"))
    scenario = next(item for item in document["scenarios"] if item["id"] == "006B")
    embedding = document["embedding"]
    artifact = tmp_path / "artifact"
    artifact.mkdir()
    snapshot = {
        "snapshot_revision": scenario["revision"],
        "corpus_checksum": scenario["corpus_checksum"],
        "projection_version": document["projection_version"],
        "projection_fingerprint": scenario["projection_fingerprint"],
        "snapshot_status": "ready",
        "embedding_provider": embedding["provider"],
        "embedding_model": embedding["model"],
        "vector_dimensions": embedding["dimensions"],
        "embedding_serializer_mode": embedding["serializer_mode"],
        "embedding_serializer_version": "drifted",
        "embedding_serializer_fingerprint": embedding["serializer_fingerprint"],
    }
    (artifact / "solr-index.json").write_text(
        json.dumps({"snapshot": snapshot}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="artifact drift"):
        _module().check(artifact, "006B", "hybrid", "solr")


def test_runtime_specs_do_not_contain_evaluator_paths() -> None:
    specs_text = (FAMILY / "specs.json").read_text(encoding="utf-8")
    ground_truth = json.loads((FAMILY / "ground-truth.json").read_text(encoding="utf-8"))

    for scenario_truth in ground_truth["scenarios"].values():
        for path in scenario_truth["ground_truth_sources"]:
            assert path not in specs_text


def test_runtime_runners_have_no_ground_truth_dependency() -> None:
    for name in ("run.py", "run-backend.py"):
        runner = (FAMILY / name).read_text(encoding="utf-8")
        assert "ground-truth.json" not in runner
        assert "GROUND_TRUTH" not in runner
        assert "_ground_truth" not in runner


def test_captured_subprocess_failure_preserves_child_diagnostics() -> None:
    module = _runner_module()

    with pytest.raises(module.BenchmarkError) as error:
        module._run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "print('child-stdout'); "
                    "print('child-stderr', file=sys.stderr); "
                    "raise SystemExit(7)"
                ),
            ],
            env=os.environ,
            capture=True,
        )

    message = str(error.value)
    assert "exit code 7" in message
    assert "captured stdout:\nchild-stdout" in message
    assert "captured stderr:\nchild-stderr" in message
