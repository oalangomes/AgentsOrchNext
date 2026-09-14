#!/usr/bin/env python3
"""Replay frozen fusion inputs through the production backend-neutral kernel."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from agentsorch.knowledge.fusion import FusionInput, FusionKernel, FusionRequest


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def replay(
    captured: Mapping[str, Any],
    *,
    strategy: str,
    rrf_k: int,
) -> dict[str, object]:
    raw_calls = captured.get("calls", [])
    if not isinstance(raw_calls, list) or not raw_calls:
        raise ValueError("fusion input artifact contains no calls")

    outputs: list[dict[str, object]] = []
    kernel = FusionKernel()
    for raw in raw_calls:
        if not isinstance(raw, Mapping):
            raise ValueError("fusion input call entry is invalid")
        value = raw.get("fusion_input")
        if not isinstance(value, Mapping):
            raise ValueError("fusion input call is missing fusion_input")
        fusion_input = FusionInput.from_mapping(value)
        expected = str(raw.get("input_fingerprint", ""))
        if expected and expected != fusion_input.fingerprint:
            raise ValueError("fusion input fingerprint mismatch")
        replay_parameters = {"k": rrf_k} if strategy == "rrf" else {}
        result = kernel.fuse(
            FusionRequest(
                input=fusion_input,
                strategy=strategy,  # type: ignore[arg-type]
                parameters=replay_parameters,
            )
        )
        production = raw.get("production_fusion")
        baseline_validation: str | None = None
        if isinstance(production, Mapping):
            production_strategy = str(production.get("strategy", ""))
            raw_parameters = production.get("parameters", {})
            production_parameters = (
                dict(raw_parameters) if isinstance(raw_parameters, Mapping) else {}
            )
            if (
                production_strategy == strategy
                and production_parameters == replay_parameters
            ):
                expected_output = str(production.get("output_fingerprint", ""))
                if not expected_output:
                    raise ValueError(
                        "captured production fusion is missing output fingerprint"
                    )
                if result.output_fingerprint != expected_output:
                    raise ValueError(
                        "fusion baseline replay does not reproduce captured production output"
                    )
                baseline_validation = "equivalent"
        outputs.append(
            {
                "provider_call_ordinal": raw.get("provider_call_ordinal"),
                "provider": raw.get("provider"),
                "mode": raw.get("mode"),
                "need": raw.get("need"),
                "input_fingerprint": fusion_input.fingerprint,
                "baseline_validation": baseline_validation,
                "fusion_result": result.to_mapping(),
            }
        )
    return {
        "schema_version": 1,
        "source_bundle_fingerprint": captured.get("bundle_fingerprint"),
        "strategy": strategy,
        "parameters": {"k": rrf_k} if strategy == "rrf" else {},
        "calls": outputs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay frozen fusion inputs")
    parser.add_argument("fusion_inputs", type=Path)
    parser.add_argument(
        "--strategy",
        choices=("rrf", "normalized-score"),
        default="rrf",
    )
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    payload = replay(
        _load(args.fusion_inputs),
        strategy=args.strategy,
        rrf_k=args.rrf_k,
    )
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
