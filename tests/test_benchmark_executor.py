"""Regression tests for governed benchmark manifest and execution identity contracts."""

from __future__ import annotations

from pathlib import Path

import pytest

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


def test_workflow_dispatch_requires_explicit_exact_sha_and_no_secret_inheritance() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")

    assert "repository_sha:" in workflow
    assert "DISPATCH_SHA: ${{ inputs.repository_sha || '' }}" in workflow
    assert 'benchmark_sha="$DISPATCH_SHA"' in workflow
    assert "Benchmark SHA must be an exact full commit SHA." in workflow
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


SAP_REVISION = "e16c79ad3179a7286b014d8dde8fe53a134caffa"


def _sap_manifest_text(*, driver: str = "sap-commerce-retrieval-v1") -> str:
    return f"""\
schema_version: 1
benchmark_id: sap-commerce-retrieval-v1-dev-smoke
driver: {driver}
corpus:
  id: sap-commerce-development
  repository: oalangomes/sapcomm
  revision: "{SAP_REVISION}"
parameters:
  retrieval_mode: hybrid
  candidate_budget: 80
"""


def test_sap_driver_uses_separate_frozen_registry_and_governed_plan(tmp_path: Path) -> None:
    payload = load_manifest(_write_manifest(tmp_path, _sap_manifest_text()))

    plan = build_plan(payload, SHA)

    assert plan["benchmark_spec"] == "sap-commerce-development"
    assert plan["driver"] == "sap-commerce-retrieval-v1"
    assert plan["corpus"] == {
        "id": "sap-commerce-development",
        "repository": "oalangomes/sapcomm",
        "revision": SAP_REVISION,
        "checksum": "bcb4196e42873f0e9de20c6d126ee792795957749bb9ee863835d0f4324ea301",
        "projection_fingerprint": (
            "sha256:cfd4a63f85c8e4034bf17f0f82f08a47c717d52e75a9180ffb1eb6cad719e039"
        ),
    }
    assert plan["parameters"] == {"retrieval_mode": "hybrid", "candidate_budget": 80}
    assert plan["requirements"] == {
        "solr": True,
        "opensearch": False,
        "qdrant": False,
        "ollama": True,
        "ollama_model": "embeddinggemma",
        "solr_instances": 2,
        "github_corpus_checkout": True,
    }


def test_benchmark_006_family_driver_cannot_execute_sap_spec(tmp_path: Path) -> None:
    path = _write_manifest(
        tmp_path,
        _sap_manifest_text(driver="006-family-solr"),
    )

    with pytest.raises(BenchmarkManifestError, match="does not support benchmark spec"):
        load_manifest(path)



def test_workflow_provisions_second_solr_only_for_paired_driver() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")
    compose = (Path(__file__).resolve().parents[1] / "compose.yaml").read_text(
        encoding="utf-8"
    )

    assert "solr_instances" in workflow
    assert "Start second pinned isolated Solr" in workflow
    assert "steps.plan.outputs.solr_instances == '2'" in workflow
    assert "SOLR_URL_G0" in workflow
    assert "SOLR_URL_G1" in workflow
    assert "SOLR_COLLECTION_G0" in workflow
    assert "SOLR_COLLECTION_G1" in workflow
    assert "solr-secondary:" in compose
    assert "solr-secondary-data:" in compose


def test_sap_workflow_resolves_frozen_corpus_before_backends() -> None:
    workflow = (
        Path(__file__).resolve().parents[1] / ".github" / "workflows" / "benchmark.yml"
    ).read_text(encoding="utf-8")

    corpus_step = workflow.index("Prepare allowlisted frozen corpus")
    ollama_step = workflow.index("Resolve local Ollama")
    solr_step = workflow.index("Start pinned isolated Solr")

    assert corpus_step < ollama_step < solr_step
    assert "github_corpus_checkout" in workflow
    assert "runner_labels = []" in workflow
    assert "required_labels_json: ${{ needs.preflight.outputs.runner_labels }}" in workflow
    assert workflow.count("benchmark_spec={plan['benchmark_spec']}") == 2
    assert workflow.count("github_corpus_checkout={str(plan['requirements'].get('github_corpus_checkout', False)).lower()}") == 2
    assert 'gh auth status --hostname github.com' in workflow
    assert 'echo "$CORPUS_ENV_VAR=$resolved" >> "$GITHUB_ENV"' in workflow
    assert "/etc/resolv.conf" in workflow
    assert "host.docker.internal:11434" in workflow
    assert 'credential.helper="!gh auth git-credential"' in workflow
    assert '"https://github.com/${CORPUS_REPOSITORY}.git"' in workflow
    assert 'gh repo clone "$CORPUS_REPOSITORY"' not in workflow
    sap_driver = (
        Path(__file__).resolve().parents[1]
        / "benchmarks"
        / "sap_commerce_retrieval"
        / "run-solr-hybrid.sh"
    ).read_text(encoding="utf-8")
    assert "-m benchmarks.sap_commerce_retrieval.run" in sap_driver

    assert 'stream.write(f"repository={spec.corpus_repository}\\n")' in workflow
    assert 'stream.write(f"revision={spec.corpus_revision}\\n")' in workflow
    assert 'stream.write(f"env_var={spec.corpus_env_var}\\n")' in workflow
    assert 'stream.write(f"directory={spec.corpus_directory_name}\\n")' in workflow
    assert 'stream.write(f"repository={spec.corpus_repository}\\\\n")' not in workflow


def test_runner_routing_honors_functional_capability_labels() -> None:
    routing = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "runner-routing.yml"
    ).read_text(encoding="utf-8")

    assert "required_labels_json:" in routing
    assert 'REQUIRED_LABELS_JSON: ${{ inputs.required_labels_json || \'[]\' }}' in routing
    assert '[\"self-hosted\", \"linux\", \"local-runner\"] + $required | unique' in routing
    assert 'contains($required)' in routing
