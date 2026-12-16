"""Regression tests for governed benchmark manifest and execution identity contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from benchmarks.executor.core import (
    BenchmarkManifestError,
    build_plan,
    execution_identity,
    execute_manifest,
    load_manifest,
    manifest_fingerprint,
)

SHA = "a" * 40
REVISION = "74ce3244956a65baed61f1dae6f498cb2be4f3b7"


def _manifest_text(
    *,
    mode: str = "hybrid",
    budget: int = 80,
    driver: str = "006-native",
) -> str:
    return f"""\
schema_version: 1
benchmark_id: 006-{mode}
driver: {driver}
corpus:
  id: "006"
  repository: oalangomes/NeuroTrack_MS
  revision: "{REVISION}"
parameters:
  retrieval_mode: {mode}
  candidate_budget: {budget}
"""


def _write_manifest(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "benchmark.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_manifest_builds_frozen_hybrid_plan(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _manifest_text()))

    plan = build_plan(payload, SHA)

    assert plan["driver"] == "006-native"
    assert plan["requirements"] == {
        "solr": True,
        "opensearch": False,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }
    assert plan["parameters"] == {"retrieval_mode": "hybrid", "candidate_budget": 80}
    assert plan["manifest_fingerprint"].startswith("sha256:")
    assert plan["execution_identity"].startswith("sha256:")


def test_opensearch_dense_plan_uses_isolated_opensearch_without_solr(tmp_path: Path) -> None:
    payload = load_manifest(
        _write_manifest(
            tmp_path,
            _manifest_text(mode="dense", driver="006-opensearch"),
        )
    )

    plan = build_plan(payload, SHA)

    assert plan["driver"] == "006-opensearch"
    assert plan["requirements"] == {
        "solr": False,
        "opensearch": True,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
    }
    assert plan["parameters"] == {"retrieval_mode": "dense", "candidate_budget": 80}


def test_opensearch_lexical_plan_does_not_require_ollama(tmp_path: Path) -> None:
    payload = load_manifest(
        _write_manifest(
            tmp_path,
            _manifest_text(mode="lexical", driver="006-opensearch"),
        )
    )

    plan = build_plan(payload, SHA)

    assert plan["requirements"] == {
        "solr": False,
        "opensearch": True,
        "qdrant": False,
        "ollama": False,
        "ollama_model": None,
    }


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
        "opensearch": False,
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


def test_driver_policy_rejects_corpus_revision_drift(tmp_path: Path) -> None:
    path = _write_manifest(tmp_path, _manifest_text().replace(REVISION, "0" * 40))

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
        "opensearch": False,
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


def test_local_benchmark_requires_manual_dispatch_and_a_trusted_exact_sha() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")
    config = yaml.load(workflow, Loader=yaml.BaseLoader)

    assert set(config["on"]) == {"workflow_dispatch"}
    sha_input = config["on"]["workflow_dispatch"]["inputs"]["repository_sha"]
    assert sha_input["required"] == "true"
    preflight = config["jobs"]["preflight"]
    assert preflight["runs-on"] == "ubuntu-latest"
    trust = next(step for step in preflight["steps"] if step.get("id") == "trust")
    assert trust["env"]["DISPATCH_SHA"] == "${{ inputs.repository_sha }}"
    assert 'benchmark_sha="$DISPATCH_SHA"' in trust["run"]
    assert 'refs/heads/$DEFAULT_BRANCH' in trust["run"]
    assert "Benchmark SHA must be an exact full commit SHA." in trust["run"]
    assert 'git merge-base --is-ancestor "$BENCHMARK_SHA" HEAD' in workflow

    execute = config["jobs"]["execute"]
    assert execute["needs"] == "preflight"
    assert "self-hosted" in execute["runs-on"]
    upload = next(step for step in execute["steps"] if step["name"] == "Upload benchmark evidence")
    assert "github.event.repository.private" in upload["if"]
    assert "secrets: inherit" not in workflow


def test_workflow_provisions_opensearch_only_for_opensearch_driver() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")

    assert "requires_opensearch" in workflow
    assert "Start pinned isolated OpenSearch" in workflow
    assert "--profile opensearch" in workflow
    assert "OPENSEARCH_URL=$opensearch_url" in workflow
    assert "OPENSEARCH_INDEX: agentsorch-governed-benchmark-${{ github.run_id }}" in workflow
    assert "agentsorch-governed-benchmark-${GITHUB_RUN_ID}" in workflow
    assert "Stop isolated benchmark services" in workflow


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
