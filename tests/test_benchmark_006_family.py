"""Focused regression tests for the governed Benchmark 006 family contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.executor.core import build_plan, load_manifest

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "benchmarks" / "006" / "family"
SHA = "a" * 40


def _module():
    import importlib.util

    path = FAMILY / "check_artifact.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_family_check", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("manifest_name", "spec_id"),
    [
        ("006a-hybrid.yaml", "006A"),
        ("006b-hybrid.yaml", "006B"),
        ("006c-hybrid.yaml", "006C"),
    ],
)
def test_governed_family_hybrid_manifests_validate(manifest_name: str, spec_id: str) -> None:
    payload = load_manifest(FAMILY / "manifests" / manifest_name)
    plan = build_plan(payload, SHA)

    assert plan["benchmark_spec"] == spec_id
    assert plan["driver"] == "006-family-solr"
    assert plan["parameters"] == {"retrieval_mode": "hybrid", "candidate_budget": 80}
    assert plan["requirements"] == {
        "solr": True,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }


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

    result = _module().check(artifact, "006A", "hybrid")

    assert result["status"] == "frozen-contract-valid"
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
        _module().check(artifact, "006B", "hybrid")


def test_runtime_specs_do_not_contain_evaluator_paths() -> None:
    specs_text = (FAMILY / "specs.json").read_text(encoding="utf-8")
    ground_truth = json.loads((FAMILY / "ground-truth.json").read_text(encoding="utf-8"))

    for scenario_truth in ground_truth["scenarios"].values():
        for path in scenario_truth["ground_truth_sources"]:
            assert path not in specs_text


def test_runtime_runner_has_no_ground_truth_dependency() -> None:
    runner = (FAMILY / "run.py").read_text(encoding="utf-8")

    assert "ground-truth.json" not in runner
    assert "GROUND_TRUTH" not in runner
    assert "_ground_truth" not in runner
