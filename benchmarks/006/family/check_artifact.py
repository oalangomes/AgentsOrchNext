#!/usr/bin/env python3
"""Fail closed when a 006-family runtime artifact drifts from the frozen family contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SPECS_PATH = HERE / "specs.json"
FROZEN_RRF_K = 60


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _scenario(document: dict[str, Any], scenario_id: str) -> dict[str, Any]:
    scenarios = document.get("scenarios")
    if not isinstance(scenarios, list):
        raise ValueError("family specs must contain scenarios")
    matches = [item for item in scenarios if isinstance(item, dict) and item.get("id") == scenario_id]
    if len(matches) != 1:
        raise ValueError(f"scenario {scenario_id!r} is not uniquely frozen")
    return dict(matches[0])


def _index_path(artifact_dir: Path, backend: str) -> Path:
    if backend == "solr":
        path = artifact_dir / "solr-index.json"
    else:
        path = artifact_dir / "backend-index.json"
    if not path.is_file():
        raise ValueError(f"{backend} artifact index is missing: {path}")
    return path


def check(
    artifact_dir: Path,
    scenario_id: str,
    retrieval_mode: str,
    backend: str = "solr",
) -> dict[str, Any]:
    if backend not in {"solr", "opensearch", "qdrant"}:
        raise ValueError(f"unsupported Benchmark 006-family backend: {backend!r}")
    if backend == "qdrant" and retrieval_mode == "lexical":
        raise ValueError("Qdrant does not expose a lexical-only Benchmark 006-family capability")

    document = _load(SPECS_PATH)
    if document.get("schema_version") != 1:
        raise ValueError("family spec schema drifted")
    scenario = _scenario(document, scenario_id)
    embedding = document.get("embedding")
    if not isinstance(embedding, dict):
        raise ValueError("family embedding contract is missing")

    index = _load(_index_path(artifact_dir, backend))
    snapshot = index.get("snapshot")
    if not isinstance(snapshot, dict):
        raise ValueError(f"{backend} artifact lacks snapshot")

    expected = {
        "snapshot_revision": scenario["revision"],
        "corpus_checksum": scenario["corpus_checksum"],
        "projection_version": document["projection_version"],
        "projection_fingerprint": scenario["projection_fingerprint"],
        "snapshot_status": "ready",
    }
    if retrieval_mode in {"dense", "hybrid"}:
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

    drift = {
        key: {"actual": snapshot.get(key), "expected": value}
        for key, value in expected.items()
        if snapshot.get(key) != value
    }
    if drift:
        raise ValueError(f"frozen Benchmark 006-family artifact drift: {drift!r}")

    rrf_k: int | None = None
    if retrieval_mode == "hybrid":
        from agentsorch.knowledge.fusion import DEFAULT_RRF_K

        if DEFAULT_RRF_K != FROZEN_RRF_K:
            raise ValueError(
                f"frozen Benchmark 006-family RRF k drift: "
                f"actual={DEFAULT_RRF_K!r}, expected={FROZEN_RRF_K!r}"
            )
        rrf_k = DEFAULT_RRF_K

    result = {
        "schema_version": 1,
        "scenario_id": scenario_id,
        "backend": backend,
        "retrieval_mode": retrieval_mode,
        "status": "frozen-contract-valid",
        "repository": scenario["repository"],
        "revision": scenario["revision"],
        "corpus_checksum": scenario["corpus_checksum"],
        "projection_fingerprint": scenario["projection_fingerprint"],
        "embedding_identity": embedding if retrieval_mode in {"dense", "hybrid"} else None,
        "fusion": {"strategy": "rrf", "k": rrf_k} if retrieval_mode == "hybrid" else None,
    }
    (artifact_dir / "frozen-contract.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--backend", choices=("solr", "opensearch", "qdrant"), default="solr")
    parser.add_argument("--retrieval-mode", choices=("lexical", "dense", "hybrid"), required=True)
    args = parser.parse_args()
    result = check(
        args.artifact_dir.resolve(),
        args.scenario,
        args.retrieval_mode,
        args.backend,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
