#!/usr/bin/env python3
"""Capture bounded replayable FusionInput records from one execution artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from agentsorch.knowledge.fusion import FusionConfigurationError, FusionInput


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _providers(execution: Mapping[str, Any]) -> list[object]:
    audits = execution.get("production_audits", {})
    resolution = audits.get("context_resolution", {}) if isinstance(audits, Mapping) else {}
    report = resolution.get("report", {}) if isinstance(resolution, Mapping) else {}
    providers = report.get("providers", []) if isinstance(report, Mapping) else []
    return providers if isinstance(providers, list) else []


def capture(execution: Mapping[str, Any], *, source_sha256: str) -> dict[str, object]:
    calls: list[dict[str, object]] = []
    for ordinal, raw in enumerate(_providers(execution)):
        if not isinstance(raw, Mapping):
            continue
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        captured = metadata.get("fusion_input")
        if captured is None:
            continue
        if not isinstance(captured, Mapping):
            raise FusionConfigurationError("captured fusion_input must be an object")
        fusion_input = FusionInput.from_mapping(captured)
        calls.append(
            {
                "provider_call_ordinal": ordinal,
                "provider": str(raw.get("provider", "")),
                "mode": str(raw.get("mode", "")),
                "need": metadata.get("context_need_ref"),
                "backend": metadata.get("search_backend", metadata.get("backend")),
                "input_fingerprint": fusion_input.fingerprint,
                "fusion_input": fusion_input.to_mapping(include_raw_scores=True),
            }
        )
    if not calls:
        raise FusionConfigurationError(
            "execution contains no replayable fusion_input telemetry"
        )
    bundle = {
        "schema_version": 1,
        "source_execution_sha256": source_sha256,
        "calls": calls,
    }
    canonical = json.dumps(
        bundle,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    bundle["bundle_fingerprint"] = (
        f"sha256:{hashlib.sha256(canonical).hexdigest()}"
    )
    return bundle


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture frozen fusion inputs")
    parser.add_argument("execution", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    raw = args.execution.read_bytes()
    payload = capture(
        _load(args.execution),
        source_sha256=hashlib.sha256(raw).hexdigest(),
    )
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
