#!/usr/bin/env python3
"""Run one frozen Benchmark 006-family scenario without evaluator Ground Truth."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
NATIVE_ROOT = ROOT / "benchmarks" / "006" / "native"
BASE_CONFIG = ROOT / "benchmarks" / "006" / "config"
SPECS_PATH = HERE / "specs.json"
PROVIDER = "solr-knowledge"
FROZEN_RRF_K = 60


class BenchmarkError(RuntimeError):
    """Fail-closed error for the governed Benchmark 006 family runner."""


@contextmanager
def _temporary_environment(env: Mapping[str, str]) -> Iterator[None]:
    """Apply the governed driver environment to in-process config loading."""

    previous = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(previous)


def _load_json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise BenchmarkError(f"{path} must contain a JSON object")
    return value


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise BenchmarkError(f"{field} must be an object")
    return value


def _list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise BenchmarkError(f"{field} must be a list")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise BenchmarkError(f"{field} must be a non-empty string")
    return value


def _run(
    args: list[str],
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            env=dict(env),
            check=True,
            text=True,
            capture_output=capture,
        )
    except subprocess.CalledProcessError as exc:
        if not capture:
            raise
        stdout = (exc.stdout or "").strip()
        stderr = (exc.stderr or "").strip()
        details = [
            f"command failed with exit code {exc.returncode}: {' '.join(args)}"
        ]
        if stdout:
            details.append(f"captured stdout:\n{stdout}")
        if stderr:
            details.append(f"captured stderr:\n{stderr}")
        raise BenchmarkError("\n".join(details)) from exc


def _family_contract(scenario_id: str) -> tuple[dict[str, object], dict[str, object]]:
    document = _load_json(SPECS_PATH)
    if document.get("schema_version") != 1:
        raise BenchmarkError("Benchmark 006-family spec schema drifted")
    matches = [
        item
        for item in _list(document.get("scenarios"), "scenarios")
        if isinstance(item, dict) and item.get("id") == scenario_id
    ]
    if len(matches) != 1:
        raise BenchmarkError(f"scenario {scenario_id!r} is not uniquely defined")
    scenario = dict(matches[0])
    if "ground_truth" in scenario:
        raise BenchmarkError("runtime scenario must not contain evaluation-only ground truth")
    return document, scenario


def _context_fixture(scenario: Mapping[str, object]) -> dict[str, object]:
    needs: list[dict[str, object]] = []
    for index, raw in enumerate(_list(scenario.get("needs"), "scenario.needs")):
        need = _mapping(raw, f"needs[{index}]")
        role = _string(need.get("role"), f"needs[{index}].role")
        needs.append(
            {
                "id": _string(need.get("id"), f"needs[{index}].id"),
                "schema_version": 3,
                "kind": _string(need.get("kind"), f"needs[{index}].kind"),
                "requirement": "required",
                "semantics": {
                    "subject": _string(need.get("subject"), f"needs[{index}].subject"),
                    "question": _string(need.get("question"), f"needs[{index}].question"),
                    "objective": _string(need.get("objective"), f"needs[{index}].objective"),
                    "scope": {
                        "scope_ref": "$stage_instance",
                        "repository_refs": [],
                        "path_refs": [],
                    },
                    "satisfaction": {
                        "minimum_relevant": 1,
                        "target": 2 if role == "implementation" else 1,
                        "priority": 100 if role == "implementation" else 90,
                        "min_alignment_score": 0.45,
                        "required_capabilities": list(
                            _list(
                                need.get("required_capabilities", []),
                                f"needs[{index}].required_capabilities",
                            )
                        ),
                    },
                },
                "derivation": {
                    "owner": "benchmark-006-family-fixture",
                    "source": f"Benchmark-006-family:{scenario['id']}",
                },
                "provenance": {
                    "derived_from": "frozen-demand",
                    "benchmark_role": role,
                },
            }
        )
    return {"schema_version": 1, "needs": needs}


def _validate_snapshot(
    snapshot_path: Path,
    document: Mapping[str, object],
    scenario: Mapping[str, object],
    mode: str,
) -> None:
    payload = _load_json(snapshot_path)
    snapshot = _mapping(payload.get("snapshot"), "snapshot")
    expected: dict[str, object] = {
        "snapshot_revision": _string(scenario.get("revision"), "scenario.revision"),
        "corpus_checksum": _string(
            scenario.get("corpus_checksum"), "scenario.corpus_checksum"
        ),
        "projection_version": _string(
            document.get("projection_version"), "projection_version"
        ),
        "projection_fingerprint": _string(
            scenario.get("projection_fingerprint"), "scenario.projection_fingerprint"
        ),
        "snapshot_status": "ready",
    }
    if mode in {"dense", "hybrid"}:
        embedding = _mapping(document.get("embedding"), "embedding")
        expected.update(
            {
                "embedding_provider": embedding.get("provider"),
                "embedding_model": embedding.get("model"),
                "vector_dimensions": embedding.get("dimensions"),
                "embedding_serializer_mode": embedding.get("serializer_mode"),
                "embedding_serializer_version": embedding.get("serializer_version"),
                "embedding_serializer_fingerprint": embedding.get("serializer_fingerprint"),
            }
        )
    for key, value in expected.items():
        if snapshot.get(key) != value:
            raise BenchmarkError(
                f"frozen Solr snapshot drift: {key}={snapshot.get(key)!r}, expected {value!r}"
            )


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--python", required=True)
    parser.add_argument("--candidate-budget", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = _args()
    document, scenario = _family_contract(args.scenario)
    frozen_budget = document.get("candidate_budget")
    if frozen_budget != 80 or args.candidate_budget != frozen_budget:
        raise BenchmarkError("Benchmark 006-family candidate budget is frozen at 80")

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

    mode = os.environ.get("BENCHMARK_SOLR_RETRIEVAL_MODE", "").strip()
    if mode not in {"lexical", "dense", "hybrid"}:
        raise BenchmarkError(f"unsupported governed retrieval mode: {mode!r}")

    python_executable = Path(args.python).resolve()
    if not python_executable.exists():
        raise BenchmarkError(f"Python executable not found: {python_executable}")

    temp_root = Path(tempfile.mkdtemp(prefix=f"agentsorch-006-family-{args.scenario}-"))
    worktree = temp_root / "corpus"
    config_dir = temp_root / "config"
    agentsorch_home = temp_root / "agentsorch-home"
    native_output = temp_root / "native-output"
    demand_path = temp_root / "demand.txt"
    fixture_path = temp_root / "context-needs.json"
    solr_index_path = temp_root / "solr-index.json"
    worktree_added = False

    try:
        _run(
            ["git", "-C", str(corpus), "worktree", "add", "--detach", str(worktree), revision],
            env=os.environ,
        )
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
        fixture = _context_fixture(scenario)
        demand_path.write_text(demand, encoding="utf-8")
        fixture_path.write_text(
            json.dumps(fixture, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        env = dict(os.environ)
        env.update(
            {
                "BENCHMARK_CANDIDATE_BUDGET": "80",
                "BENCHMARK_KNOWLEDGE_PROVIDER": PROVIDER,
                "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
                "BENCHMARK_SOLR_RETRIEVAL_MODE": mode,
                "BENCHMARK_EMBEDDING_PROVIDER": "ollama",
                "BENCHMARK_EMBEDDING_MODEL": "embeddinggemma",
                "BENCHMARK_EXPECTED_CORPUS_REVISION": revision,
                "AGENTSORCH_HOME": str(agentsorch_home),
                "PYTHONPATH": f"{ROOT / 'src'}:{NATIVE_ROOT}",
            }
        )
        if not env.get("SOLR_URL"):
            raise BenchmarkError("governed Benchmark 006-family execution requires SOLR_URL")

        sys.path.insert(0, str(NATIVE_ROOT))
        import harness as native_harness  # type: ignore[import-not-found]

        config_path = native_harness.create_temporary_benchmark_config(BASE_CONFIG, config_dir)
        native_harness.configure_solr_retrieval_arm(
            config_path,
            mode=mode,
            embedding_provider="ollama",
            embedding_model="embeddinggemma",
        )
        native_harness.assert_native_defaults()
        with _temporary_environment(env):
            config = native_harness.load_native_config(worktree, config_dir)
        retrieval = config.context_providers[PROVIDER].settings.get("retrieval")
        if not isinstance(retrieval, dict):
            raise BenchmarkError("neutral retrieval config missing")
        dense = _mapping(retrieval.get("dense"), "retrieval.dense")
        hybrid = _mapping(retrieval.get("hybrid"), "retrieval.hybrid")
        actual_mode = (
            "hybrid"
            if hybrid.get("enabled") is True
            else "dense"
            if dense.get("enabled") is True
            else "lexical"
        )
        if actual_mode != mode:
            raise BenchmarkError(
                f"Solr retrieval mode drift: {actual_mode!r}, expected {mode!r}"
            )
        if mode == "hybrid":
            if hybrid.get("strategy") != "rrf":
                raise BenchmarkError("hybrid acquisition must use frozen RRF strategy")
            from agentsorch.knowledge.fusion import DEFAULT_RRF_K

            if DEFAULT_RRF_K != FROZEN_RRF_K:
                raise BenchmarkError(
                    f"hybrid RRF k drift: {DEFAULT_RRF_K!r}, expected {FROZEN_RRF_K}"
                )

        _run([str(python_executable), "-m", "agentsorch.solr_cli", "bootstrap"], env=env)
        rebuild = _run(
            [
                str(python_executable),
                "-m",
                "agentsorch.solr_cli",
                "rebuild",
                "--workspace",
                str(worktree),
                "--repository",
                _string(scenario.get("repository"), "scenario.repository"),
                "--revision",
                revision,
                "--config-dir",
                str(config_dir),
                "--context-provider",
                PROVIDER,
            ],
            env=env,
            capture=True,
        )
        solr_index_path.write_text(rebuild.stdout, encoding="utf-8")
        _validate_snapshot(solr_index_path, document, scenario, mode)

        native_output.mkdir(parents=True)
        _run(
            [
                str(python_executable),
                str(NATIVE_ROOT / "run.py"),
                "--workspace",
                str(worktree),
                "--agentsorch-root",
                str(ROOT),
                "--config-dir",
                str(config_dir),
                "--demand",
                str(demand_path),
                "--fixture",
                str(fixture_path),
                "--repository",
                _string(scenario.get("repository"), "scenario.repository"),
                "--solr-index",
                str(solr_index_path),
                "--output-dir",
                str(native_output),
                "--candidate-budget",
                "80",
            ],
            env=env,
        )

        execution = _load_json(native_output / "execution.json")
        run_id = _string(execution.get("run_id"), "execution.run_id")
        artifact_dir = HERE / "artifacts" / f"{args.scenario}-{run_id}"
        artifact_dir.mkdir(parents=True, exist_ok=False)
        shutil.copy2(native_output / "execution.json", artifact_dir / "execution.json")
        shutil.copy2(solr_index_path, artifact_dir / "solr-index.json")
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
            )
            + "\n",
            encoding="utf-8",
        )
        (artifact_dir / "retrieval-arm.json").write_text(
            json.dumps(
                {
                    "backend": "solr",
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
            )
            + "\n",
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
