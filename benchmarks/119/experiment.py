#!/usr/bin/env python3
"""Issue #119 controlled fusion experiment orchestration."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT_ROOT = ROOT / "benchmarks" / "119"
SCENARIOS_PATH = EXPERIMENT_ROOT / "scenarios.json"
SOLR_BATCH_SIZE = 32
EMBEDDING_TIMEOUT_SECONDS = 120


def _experiment_env(*, defer_terminal_validation: bool = False) -> dict[str, str]:
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH", "")
    required = [str(ROOT / "src"), str(ROOT / "benchmarks/006/native")]
    env["PYTHONPATH"] = os.pathsep.join(
        [*required, *([existing_pythonpath] if existing_pythonpath else [])]
    )
    env["BENCHMARK_SOLR_BATCH_SIZE"] = str(SOLR_BATCH_SIZE)
    env["SOLR_BATCH_SIZE"] = str(SOLR_BATCH_SIZE)
    env["OLLAMA_EMBEDDING_TIMEOUT_SECONDS"] = str(EMBEDDING_TIMEOUT_SECONDS)
    if defer_terminal_validation:
        env["BENCHMARK_SKIP_TERMINAL_VALIDATION"] = "1"
    return env


def _load_scenario(name: str) -> dict[str, Any]:
    payload = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    scenario = payload.get("scenarios", {}).get(name)
    if not isinstance(scenario, dict):
        raise SystemExit(f"unknown #119 scenario: {name}")
    return scenario


def _materialize_definition(name: str, directory: Path) -> dict[str, Any]:
    scenario = _load_scenario(name)
    benchmark = {
        "schema_version": 1,
        "benchmark_id": f"119-{name}",
        "issue": 119,
        "kind": "fusion-strategy-replay",
        "label": scenario["label"],
        "repository": scenario["repository"],
        "revision": scenario["revision"],
        "reference_benchmark": scenario["source_benchmark"],
        "reference_backend": "solr",
        "arms": ["hybrid"],
        "candidate_budget": 80,
        "solr_batch_size": SOLR_BATCH_SIZE,
        "embedding_timeout_seconds": EMBEDDING_TIMEOUT_SECONDS,
        "rrf_k": 60,
        "projection_version": "3",
        "freeze_required": True,
        "source_fixture_refs": {
            "demand": scenario["demand"],
            "context_needs": scenario["context_needs"],
            "ground_truth": scenario["ground_truth"],
        },
    }
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "benchmark.json").write_text(
        json.dumps(benchmark, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    for target, key in (
        ("demand.txt", "demand"),
        ("context-needs.json", "context_needs"),
        ("ground-truth.json", "ground_truth"),
    ):
        source = ROOT / str(scenario[key])
        if not source.is_file():
            raise SystemExit(f"missing frozen source fixture: {source}")
        shutil.copyfile(source, directory / target)
    return scenario


def _run(command: list[str], *, env: dict[str, str] | None = None) -> str:
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    sys.stdout.write(completed.stdout)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)
    return completed.stdout


def freeze(name: str, corpus: Path) -> Path:
    target = EXPERIMENT_ROOT / "freezes" / f"{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".issue119-{name}-", dir=ROOT / "benchmarks") as raw:
        definition = Path(raw)
        _materialize_definition(name, definition)
        _run(
            [
                "bash",
                str(ROOT / "benchmarks/tools/replication-freeze.sh"),
                str(definition),
                str(corpus.resolve()),
                sys.executable,
            ],
            env=_experiment_env(),
        )
        shutil.copyfile(definition / "freeze.json", target)
    print(target)
    return target


def run(name: str, corpus: Path) -> Path:
    freeze_path = EXPERIMENT_ROOT / "freezes" / f"{name}.json"
    if not freeze_path.is_file():
        raise SystemExit(f"missing {freeze_path}; freeze scenario first")
    scenario = _load_scenario(name)
    artifact_root = EXPERIMENT_ROOT / "artifacts" / name
    artifact_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f".issue119-{name}-", dir=ROOT / "benchmarks") as raw:
        definition = Path(raw)
        _materialize_definition(name, definition)
        shutil.copyfile(freeze_path, definition / "freeze.json")
        env = _experiment_env(defer_terminal_validation=True)
        output = _run([
            "bash",
            str(ROOT / "benchmarks/tools/replication-run.sh"),
            str(definition),
            str(corpus.resolve()),
            "hybrid",
            sys.executable,
        ], env=env)
        source_artifact = Path(output.strip().splitlines()[-1])
        if not (source_artifact / "execution.json").is_file():
            raise SystemExit("replication runner did not produce execution.json")
        destination = artifact_root / source_artifact.name
        if destination.exists():
            raise SystemExit(f"artifact already exists: {destination}")
        shutil.copytree(source_artifact, destination)

    python = sys.executable
    tool_env = _experiment_env()
    _run(
        [
            python,
            str(ROOT / "benchmarks/tools/fusion-capture.py"),
            str(destination / "execution.json"),
            "--output",
            str(destination / "fusion-inputs.json"),
        ],
        env=tool_env,
    )
    _run(
        [
            python,
            str(ROOT / "benchmarks/tools/fusion-replay.py"),
            str(destination / "fusion-inputs.json"),
            "--strategy",
            "rrf",
            "--rrf-k",
            "60",
            "--output",
            str(destination / "fusion-replay-rrf.json"),
        ],
        env=tool_env,
    )
    _run(
        [
            python,
            str(ROOT / "benchmarks/tools/fusion-replay.py"),
            str(destination / "fusion-inputs.json"),
            "--strategy",
            "normalized-score",
            "--output",
            str(destination / "fusion-replay-normalized-score.json"),
        ],
        env=tool_env,
    )
    ground_truth = ROOT / str(scenario["ground_truth"])
    _run(
        [
            python,
            str(ROOT / "benchmarks/tools/fusion-compare.py"),
            str(destination / "fusion-replay-rrf.json"),
            str(destination / "fusion-replay-normalized-score.json"),
            str(ground_truth),
            "--output",
            str(destination / "fusion-comparison.json"),
        ],
        env=tool_env,
    )
    _run(
        [
            python,
            str(ROOT / "benchmarks/006/native/validate.py"),
            str(destination / "execution.json"),
            str(ground_truth),
            "--output",
            str(destination / "validation.json"),
        ],
        env=tool_env,
    )

    metadata = {
        "schema_version": 1,
        "issue": 119,
        "scenario": name,
        "source_benchmark": scenario["source_benchmark"],
        "freeze": str(freeze_path.relative_to(ROOT)),
        "production_strategy": "rrf",
        "treatment_strategy": "normalized-score",
        "candidate_budget": 80,
        "rrf_k": 60,
    }
    (destination / "experiment.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(destination)
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description="Issue #119 fusion experiment")
    parser.add_argument("action", choices=("freeze", "run"))
    parser.add_argument("scenario", choices=("006", "006A", "006B", "006C"))
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.scenario, args.corpus)
    else:
        run(args.scenario, args.corpus)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
