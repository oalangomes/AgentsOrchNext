#!/usr/bin/env python3
"""Replay benchmark #120 R0/R1 from one persisted capture only."""

from __future__ import annotations

import argparse
import importlib.metadata
import os
import platform
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUALIFICATION_DIR = HERE.parent / "scorer-qualification"
if str(QUALIFICATION_DIR) not in sys.path:
    sys.path.insert(0, str(QUALIFICATION_DIR))

from harness import build_r0, load_json, run_r1, validate_pair, write_json
from scorers import load_scorer, scorer_spec


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--r0-output", type=Path, required=True)
    parser.add_argument("--r1-output", type=Path, required=True)
    parser.add_argument("--pair-output", type=Path, required=True)
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    return parser.parse_args()


def _selected_key(manifest: dict[str, object]) -> str:
    selected = manifest.get("selected_scorer")
    if not isinstance(selected, dict):
        raise ValueError("selected scorer manifest is missing selected_scorer")
    scorer_id = selected.get("scorer_id")
    scorer_version = selected.get("scorer_version")
    matches = [
        key
        for key in ("qwen3-reranker-0.6b", "bge-reranker-v2-m3")
        if scorer_spec(key).scorer_id == scorer_id
        and scorer_spec(key).scorer_version == scorer_version
    ]
    if len(matches) != 1:
        raise ValueError("selected scorer is not represented by the frozen qualification adapters")

    key = matches[0]
    spec = scorer_spec(key)
    frozen_parameters = selected.get("parameters")
    if not isinstance(frozen_parameters, dict):
        raise ValueError("selected scorer manifest parameters are missing")
    if spec.model_id != selected.get("model_id"):
        raise ValueError("qualification adapter model id drifted from frozen manifest")
    if spec.model_revision != selected.get("model_revision"):
        raise ValueError("qualification adapter model revision drifted from frozen manifest")
    if dict(spec.parameters()) != frozen_parameters:
        raise ValueError("qualification adapter parameters drifted from frozen manifest")
    return key


def _runtime_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError(f"required replay dependency {name!r} is not installed") from exc


def _validate_runtime(manifest: dict[str, object], device: str) -> None:
    expected = manifest.get("expected_runtime")
    if not isinstance(expected, dict):
        raise ValueError("selected scorer manifest is missing expected_runtime")
    selected = manifest.get("selected_scorer")
    if not isinstance(selected, dict):
        raise ValueError("selected scorer manifest is missing selected_scorer")
    qualification_environment = selected.get("qualification_environment")
    if not isinstance(qualification_environment, dict):
        raise ValueError("selected scorer qualification environment is missing")

    if expected.get("device") != device:
        raise ValueError(
            f"replay device drifted: expected {expected.get('device')!r}, got {device!r}"
        )
    python_prefix = str(expected.get("python_prefix", ""))
    torch_prefix = str(expected.get("torch_prefix", ""))
    if not platform.python_version().startswith(python_prefix):
        raise ValueError("replay Python version drifted from frozen manifest")
    if not _runtime_version("torch").startswith(torch_prefix):
        raise ValueError("replay torch version drifted from frozen manifest")
    exact_versions = {
        "transformers": ("transformers", expected.get("transformers")),
        "sentencepiece": ("sentencepiece", expected.get("sentencepiece")),
        "safetensors": ("safetensors", expected.get("safetensors")),
        "huggingface_hub": (
            "huggingface-hub",
            qualification_environment.get("huggingface_hub"),
        ),
    }
    for label, (package, expected_version) in exact_versions.items():
        if not isinstance(expected_version, str) or not expected_version:
            raise ValueError(f"frozen runtime is missing {label} version")
        if _runtime_version(package) != expected_version:
            raise ValueError(f"replay {package} version drifted from frozen manifest")


def main() -> int:
    args = _args()
    capture = load_json(args.capture)
    manifest = load_json(args.manifest)
    r0 = build_r0(capture)
    write_json(args.r0_output, r0)

    if int(capture.get("candidate_count", 0)) == 0:
        class NeverScorer:
            scorer_id = "not-applicable"
            scorer_version = "not-applicable"

            def score(self, **_kwargs):
                raise AssertionError("zero-candidate replay must not invoke scorer")

        scorer = NeverScorer()
    else:
        _validate_runtime(manifest, args.device)
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        scorer = load_scorer(_selected_key(manifest), device=args.device)

    r1 = run_r1(capture, manifest, scorer)
    write_json(args.r1_output, r1)

    pair = validate_pair(capture, manifest, r0, r1)
    write_json(args.pair_output, pair)
    print(pair["status"])
    return 0 if pair["status"] == "VALID" else 2


if __name__ == "__main__":
    raise SystemExit(main())
