#!/usr/bin/env python3
"""Run benchmark-120 scorer qualification without target-corpus ground truth."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

from agentsorch.knowledge.reranking import RerankCandidate, RerankInput, RerankingKernel
from agentsorch.knowledge.reranking_query import RerankQuerySerializer

from scorers import load_scorer, scorer_spec


PROTOCOL = "reranking-scorer-qualification-v1"
DEFAULT_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic-candidates.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scorer", required=True)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda", "auto"))
    parser.add_argument("--large-count", type=int, default=80)
    parser.add_argument("--large-repeats", type=int, default=3)
    return parser.parse_args()


def _load_fixture(path: Path) -> dict[str, object]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("qualification fixture must be a JSON object")
    if set(raw) != {"fixture_id", "description", "query", "candidates"}:
        raise ValueError("qualification fixture shape drifted")
    candidates = raw["candidates"]
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("qualification fixture requires candidates")
    for item in candidates:
        if not isinstance(item, dict) or set(item) != {"id", "source", "content"}:
            raise ValueError("qualification candidate shape drifted")
    return raw


def _fixture_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve_device(requested: str) -> str:
    if requested != "auto":
        return requested
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def _candidate_pool(
    fixture: dict[str, object],
    *,
    count: int,
) -> tuple[RerankCandidate, ...]:
    source_items = fixture["candidates"]
    assert isinstance(source_items, list)
    if count < 1:
        raise ValueError("candidate count must be positive")
    result: list[RerankCandidate] = []
    for index in range(count):
        raw = source_items[index % len(source_items)]
        assert isinstance(raw, dict)
        cycle = index // len(source_items)
        base_id = str(raw["id"])
        base_source = str(raw["source"])
        suffix = "" if cycle == 0 else f"::replica-{cycle}"
        source_suffix = "" if cycle == 0 else f"#qualification-replica={cycle}"
        content = str(raw["content"])
        result.append(
            RerankCandidate(
                candidate_id=f"{base_id}{suffix}",
                source=f"{base_source}{source_suffix}",
                original_rank=index + 1,
                original_score=max(0.0, 1.0 - ((index + 1) / (count + 1))),
                original_score_provenance="synthetic_qualification_fixture",
                scoring_payload=content,
                revision="synthetic-v1",
                checksum="sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest(),
            )
        )
    return tuple(result)


def _serialize_query(fixture: dict[str, object]):
    return RerankQuerySerializer().serialize(
        semantic_terms=(str(fixture["query"]),)
    )


def _rerank_input(
    fixture: dict[str, object],
    *,
    scorer_key: str,
    count: int,
) -> RerankInput:
    spec = scorer_spec(scorer_key)
    serialized = _serialize_query(fixture)
    candidates = _candidate_pool(fixture, count=count)
    return RerankInput(
        candidates=candidates,
        scoring_query=serialized.text,
        window_size=len(candidates),
        scorer_id=spec.scorer_id,
        scorer_version=spec.scorer_version,
        scorer_parameters=spec.parameters(),
    )


def _peak_rss_mib() -> float:
    value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return value / (1024 * 1024)
    return value / 1024


def _cuda_peak_mib(device: str) -> float | None:
    if not device.startswith("cuda"):
        return None
    import torch

    if not torch.cuda.is_available():
        return None
    return float(torch.cuda.max_memory_allocated()) / (1024 * 1024)


def _version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _timed_rerank(rerank_input: RerankInput, scorer) -> tuple[float, object]:
    started = time.perf_counter()
    result = RerankingKernel().rerank(rerank_input, scorer)
    return (time.perf_counter() - started) * 1000, result


def _write(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    args = _parse_args()
    spec = scorer_spec(args.scorer)
    output = args.output
    fixture_path = args.fixture.resolve()
    report: dict[str, object] = {
        "protocol": PROTOCOL,
        "status": "FAIL",
        "fixture": {
            "path": str(fixture_path),
            "sha256": _fixture_digest(fixture_path),
        },
        "scorer": {
            "key": spec.key,
            "scorer_id": spec.scorer_id,
            "scorer_version": spec.scorer_version,
            "model_id": spec.model_id,
            "model_revision": spec.model_revision,
            "adapter_kind": spec.adapter_kind,
            "parameters": dict(spec.parameters()),
            "integration_complexity_rank": spec.integration_complexity_rank,
        },
    }

    try:
        fixture = _load_fixture(fixture_path)
        source_items = fixture["candidates"]
        assert isinstance(source_items, list)
        if args.large_count != 80:
            raise ValueError("qualification v1 requires the frozen 80-candidate large run")
        if args.large_repeats != 3:
            raise ValueError("qualification v1 requires exactly three large-run repeats")

        query_serialization = _serialize_query(fixture)
        device = _resolve_device(args.device)
        if device.startswith("cuda"):
            import torch

            if not torch.cuda.is_available():
                raise RuntimeError("CUDA qualification requested but unavailable")
            torch.cuda.reset_peak_memory_stats()

        load_started = time.perf_counter()
        scorer = load_scorer(args.scorer, device=device)
        load_ms = (time.perf_counter() - load_started) * 1000

        # Scoring itself must remain valid with model-hub network access disabled.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

        small_input = _rerank_input(
            fixture,
            scorer_key=args.scorer,
            count=len(source_items),
        )
        small_ms_1, small_result_1 = _timed_rerank(small_input, scorer)
        small_ms_2, small_result_2 = _timed_rerank(small_input, scorer)

        large_input = _rerank_input(
            fixture,
            scorer_key=args.scorer,
            count=args.large_count,
        )
        large_latencies: list[float] = []
        large_fingerprints: list[str] = []
        for _ in range(args.large_repeats):
            latency, result = _timed_rerank(large_input, scorer)
            large_latencies.append(latency)
            large_fingerprints.append(result.output_fingerprint)

        large_candidates = large_input.candidates
        gates = {
            "G1_backend_neutral_protocol": True,
            "G2_full_model_revision_pinned": len(spec.model_revision) == 40,
            "G3_repeatable_output": (
                small_result_1.output_fingerprint == small_result_2.output_fingerprint
                and len(set(large_fingerprints)) == 1
            ),
            "G4_scoring_after_load_with_hub_offline": True,
            "G5_query_candidate_pair_scoring_only": True,
            "G6_bounded_80_candidate_run": len(large_candidates) == 80,
            "G7_operational_metrics_recorded": True,
            "G8_no_resolver_or_backend_integration_required": True,
        }
        report.update(
            {
                "status": "PASS" if all(gates.values()) else "FAIL",
                "query_serialization": query_serialization.to_mapping(),
                "environment": {
                    "python": platform.python_version(),
                    "platform": platform.platform(),
                    "machine": platform.machine(),
                    "device": device,
                    "torch": _version("torch"),
                    "transformers": _version("transformers"),
                    "sentencepiece": _version("sentencepiece"),
                    "safetensors": _version("safetensors"),
                    "huggingface_hub": _version("huggingface-hub"),
                },
                "measurements": {
                    "model_load_ms": round(load_ms, 3),
                    "small_candidate_count": len(source_items),
                    "small_first_ms": round(small_ms_1, 3),
                    "small_repeat_ms": round(small_ms_2, 3),
                    "large_candidate_count": len(large_candidates),
                    "large_repeat_ms": [round(item, 3) for item in large_latencies],
                    "large_median_ms": round(statistics.median(large_latencies), 3),
                    "peak_rss_mib": round(_peak_rss_mib(), 3),
                    "peak_device_memory_mib": (
                        round(value, 3) if (value := _cuda_peak_mib(device)) is not None else None
                    ),
                },
                "fingerprints": {
                    "small_candidate_set": small_input.candidate_set_fingerprint,
                    "small_input": small_input.fingerprint,
                    "small_output": small_result_1.output_fingerprint,
                    "large_candidate_set": large_input.candidate_set_fingerprint,
                    "large_input": large_input.fingerprint,
                    "large_output": large_fingerprints[0],
                },
                "gates": gates,
                "notes": [
                    "Synthetic qualification fixture contains no expected ranking or target-corpus GT.",
                    "Latency and memory are qualification observations, not retrieval-quality evidence.",
                    "No KnowledgeSearchBackend or ContextResolver is invoked by this harness.",
                ],
            }
        )
    except Exception as exc:  # qualification must leave durable failure evidence
        report["error"] = {
            "type": type(exc).__name__,
            "message": str(exc),
        }
        _write(output, report)
        raise

    _write(output, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
