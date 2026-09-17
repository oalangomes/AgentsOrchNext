#!/usr/bin/env python3
"""Run one frozen Benchmark 006-family scenario on OpenSearch or Qdrant."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
NATIVE_ROOT = ROOT / "benchmarks" / "006" / "native"
BASE_CONFIG = ROOT / "benchmarks" / "006" / "config"
PROVIDER = "solr-knowledge"
FROZEN_RRF_K = 60

sys.path.insert(0, str(HERE))
import run as family_run  # type: ignore[import-not-found]  # noqa: E402

BenchmarkError = family_run.BenchmarkError


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise BenchmarkError(f"{field} must be an object")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise BenchmarkError(f"{field} must be a non-empty string")
    return value


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise BenchmarkError(f"{path} must contain a JSON object")
    return value


def _run(args: list[str], *, env: Mapping[str, str], capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, env=dict(env), check=True, text=True, capture_output=capture)


def _configure_backend(
    *,
    backend: str,
    mode: str,
    config_path: Path,
    env: dict[str, str],
) -> None:
    import harness as native_harness  # type: ignore[import-not-found]

    if backend == "opensearch":
        payload = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        provider = payload["context_providers"][PROVIDER]
        provider["settings"]["backend"] = "opensearch"
        config_path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
        native_harness.configure_solr_retrieval_arm(
            config_path,
            mode=mode,
            embedding_provider="ollama",
            embedding_model="embeddinggemma",
        )
        env["SOLR_URL"] = _string(env.get("OPENSEARCH_URL"), "OPENSEARCH_URL")
        env["SOLR_COLLECTION"] = env.get("OPENSEARCH_INDEX", "agentsorch-knowledge")
        return

    if backend == "qdrant":
        payload = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        settings = payload["context_providers"][PROVIDER]["settings"]
        settings["backend"] = "qdrant-vector"
        settings["backend_settings"] = {
            "url": _string(env.get("QDRANT_URL"), "QDRANT_URL"),
            "collection": env.get("QDRANT_COLLECTION", "agentsorch-vector"),
            "projection_version": "3",
            "embedding_serializer_mode": "projection-v3",
            "embedding_url": _string(env.get("OLLAMA_URL"), "OLLAMA_URL"),
            "embedding_model": "embeddinggemma",
            "diagnostic_candidate_window": 200,
        }
        settings["retrieval"] = {
            "dense": {
                "enabled": True,
                "embedding": {"provider": "ollama", "model": "embeddinggemma"},
            },
            "hybrid": {"enabled": mode == "hybrid", "strategy": "rrf"},
            "reranking": {"enabled": False},
            "ltr": {"enabled": False},
        }
        config_path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
        return

    raise BenchmarkError(f"unsupported family backend: {backend!r}")


def _validate_snapshot(
    *,
    backend: str,
    mode: str,
    path: Path,
    document: Mapping[str, object],
    scenario: Mapping[str, object],
) -> None:
    payload = _load(path)
    snapshot = _mapping(payload.get("snapshot"), "snapshot")
    expected: dict[str, object] = {
        "snapshot_revision": scenario["revision"],
        "corpus_checksum": scenario["corpus_checksum"],
        "projection_version": document["projection_version"],
        "projection_fingerprint": scenario["projection_fingerprint"],
        "snapshot_status": "ready",
    }
    if mode in {"dense", "hybrid"}:
        embedding = _mapping(document.get("embedding"), "embedding")
        expected.update(
            {
                "embedding_provider": embedding["provider"],
                "embedding_model": embedding["model"],
                "vector_dimensions": embedding["dimensions"],
                "embedding_serializer_mode": embedding["serializer_mode"],
                "embedding_serializer_version": embedding["serializer_version"],
                "embedding_serializer_fingerprint": embedding["serializer_fingerprint"],
            }
        )
    if backend == "qdrant":
        from agentsorch.knowledge.qdrant_sparse import (
            SPARSE_ANALYZER_FINGERPRINT,
            SPARSE_ANALYZER_VERSION,
            SPARSE_MODIFIER,
            SPARSE_VECTOR_NAME,
        )

        expected.update(
            {
                "sparse_vector_name": SPARSE_VECTOR_NAME,
                "sparse_analyzer_version": SPARSE_ANALYZER_VERSION,
                "sparse_analyzer_fingerprint": SPARSE_ANALYZER_FINGERPRINT,
                "sparse_modifier": SPARSE_MODIFIER,
            }
        )
    for key, value in expected.items():
        if snapshot.get(key) != value:
            raise BenchmarkError(
                f"frozen {backend} snapshot drift: {key}={snapshot.get(key)!r}, expected {value!r}"
            )
    if backend == "opensearch" and mode == "lexical":
        leaked = [
            key
            for key in (
                "embedding_provider",
                "embedding_model",
                "vector_dimensions",
                "embedding_serializer_mode",
                "embedding_serializer_version",
                "embedding_serializer_fingerprint",
            )
            if snapshot.get(key) is not None
        ]
        if leaked:
            raise BenchmarkError(f"lexical OpenSearch arm leaked vector identity: {leaked!r}")
    if mode == "hybrid":
        from agentsorch.knowledge.fusion import DEFAULT_RRF_K

        if DEFAULT_RRF_K != FROZEN_RRF_K:
            raise BenchmarkError(
                f"hybrid RRF k drift: {DEFAULT_RRF_K!r}, expected {FROZEN_RRF_K}"
            )


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=("opensearch", "qdrant"), required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--python", required=True)
    parser.add_argument("--candidate-budget", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = _args()
    document, scenario = family_run._family_contract(args.scenario)
    if document.get("candidate_budget") != 80 or args.candidate_budget != 80:
        raise BenchmarkError("Benchmark 006-family candidate budget is frozen at 80")

    backend = args.backend
    mode_env = "BENCHMARK_OPENSEARCH_RETRIEVAL_MODE" if backend == "opensearch" else "BENCHMARK_QDRANT_RETRIEVAL_MODE"
    mode = os.environ.get(mode_env, "").strip()
    supported = {"lexical", "dense", "hybrid"} if backend == "opensearch" else {"dense", "hybrid"}
    if mode not in supported:
        raise BenchmarkError(f"{backend} does not support governed retrieval mode {mode!r}")

    corpus = args.corpus.resolve()
    if not (corpus / ".git").exists():
        raise BenchmarkError(f"corpus repository not found: {corpus}")
    revision = _string(scenario.get("revision"), "scenario.revision")
    actual = subprocess.run(
        ["git", "-C", str(corpus), "rev-parse", f"{revision}^{{commit}}"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    if actual != revision:
        raise BenchmarkError(f"frozen revision unavailable: {revision}")

    python_executable = Path(args.python).resolve()
    temp_root = Path(tempfile.mkdtemp(prefix=f"agentsorch-006-family-{backend}-{args.scenario}-"))
    worktree = temp_root / "corpus"
    config_dir = temp_root / "config"
    native_output = temp_root / "native-output"
    demand_path = temp_root / "demand.txt"
    fixture_path = temp_root / "context-needs.json"
    index_path = temp_root / "backend-index.json"
    worktree_added = False

    try:
        _run(["git", "-C", str(corpus), "worktree", "add", "--detach", str(worktree), revision], env=os.environ)
        worktree_added = True
        dirty = subprocess.run(
            ["git", "-C", str(worktree), "status", "--short"],
            check=True,
            text=True,
            capture_output=True,
        ).stdout.strip()
        if dirty:
            raise BenchmarkError("frozen worktree is not clean")

        demand = _string(scenario.get("demand"), "scenario.demand")
        fixture = family_run._context_fixture(scenario)
        demand_path.write_text(demand, encoding="utf-8")
        fixture_path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        env = dict(os.environ)
        env.update(
            {
                "BENCHMARK_CANDIDATE_BUDGET": "80",
                "BENCHMARK_KNOWLEDGE_PROVIDER": PROVIDER,
                "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
                "BENCHMARK_EMBEDDING_PROVIDER": "ollama",
                "BENCHMARK_EMBEDDING_MODEL": "embeddinggemma",
                "BENCHMARK_EXPECTED_CORPUS_REVISION": revision,
                "AGENTSORCH_HOME": str(temp_root / "agentsorch-home"),
                "PYTHONPATH": f"{ROOT / 'src'}:{NATIVE_ROOT}",
            }
        )

        sys.path.insert(0, str(NATIVE_ROOT))
        import harness as native_harness  # type: ignore[import-not-found]

        config_path = native_harness.create_temporary_benchmark_config(BASE_CONFIG, config_dir)
        _configure_backend(backend=backend, mode=mode, config_path=config_path, env=env)
        native_harness.assert_native_defaults()
        with family_run._temporary_environment(env):
            config = native_harness.load_native_config(worktree, config_dir)
        settings = config.context_providers[PROVIDER].settings
        expected_backend = "opensearch" if backend == "opensearch" else "qdrant-vector"
        if settings.get("backend") != expected_backend:
            raise BenchmarkError(f"backend substitution drifted: {settings.get('backend')!r}")

        cli = "agentsorch.opensearch_cli" if backend == "opensearch" else "agentsorch.qdrant_cli"
        _run([str(python_executable), "-m", cli, "bootstrap"], env=env)
        rebuild_args = [
            str(python_executable), "-m", cli, "rebuild",
            "--workspace", str(worktree),
            "--repository", _string(scenario.get("repository"), "scenario.repository"),
            "--revision", revision,
        ]
        if backend == "opensearch":
            rebuild_args += ["--config-dir", str(config_dir), "--context-provider", PROVIDER]
        rebuild = _run(rebuild_args, env=env, capture=True)
        index_path.write_text(rebuild.stdout, encoding="utf-8")
        _validate_snapshot(backend=backend, mode=mode, path=index_path, document=document, scenario=scenario)

        native_output.mkdir(parents=True)
        _run(
            [
                str(python_executable), str(NATIVE_ROOT / "run.py"),
                "--workspace", str(worktree),
                "--agentsorch-root", str(ROOT),
                "--config-dir", str(config_dir),
                "--demand", str(demand_path),
                "--fixture", str(fixture_path),
                "--repository", _string(scenario.get("repository"), "scenario.repository"),
                "--solr-index", str(index_path),
                "--output-dir", str(native_output),
                "--candidate-budget", "80",
            ],
            env=env,
        )

        execution = _load(native_output / "execution.json")
        run_id = _string(execution.get("run_id"), "execution.run_id")
        artifact_dir = HERE / "artifacts" / f"{args.scenario}-{run_id}-{backend}"
        artifact_dir.mkdir(parents=True, exist_ok=False)
        shutil.copy2(native_output / "execution.json", artifact_dir / "execution.json")
        shutil.copy2(index_path, artifact_dir / "backend-index.json")
        (artifact_dir / "runtime-fixture.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "scenario_id": args.scenario,
                    "repository": scenario["repository"],
                    "revision": revision,
                    "demand": demand,
                    "context_needs": fixture["needs"],
                    "ground_truth_available_to_runtime": False,
                },
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        (artifact_dir / "retrieval-arm.json").write_text(
            json.dumps(
                {
                    "backend": backend,
                    "retrieval_mode": mode,
                    "candidate_budget": 80,
                    "dense_enabled": mode in {"dense", "hybrid"},
                    "hybrid_enabled": mode == "hybrid",
                    "fusion_strategy": "rrf" if mode == "hybrid" else None,
                    "rrf_k": FROZEN_RRF_K if mode == "hybrid" else None,
                    "embedding_provider": "ollama" if mode in {"dense", "hybrid"} else None,
                    "embedding_model": "embeddinggemma" if mode in {"dense", "hybrid"} else None,
                },
                indent=2,
                sort_keys=True,
            ) + "\n",
            encoding="utf-8",
        )
        print(artifact_dir.resolve())
        return 0
    finally:
        if worktree_added:
            subprocess.run(
                ["git", "-C", str(corpus), "worktree", "remove", "--force", str(worktree)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
