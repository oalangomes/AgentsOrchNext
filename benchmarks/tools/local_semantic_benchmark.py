"""Offline, ground-truth-backed metrics for local semantic retrieval."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from agentsorch.context.resolution import ContextProviderResult


@dataclass(frozen=True)
class LocalSemanticBenchmarkMetrics:
    """Source-level retrieval metrics kept outside normal runtime telemetry."""

    recall_at_10: float
    recall_at_20: float
    recall_at_40: float
    precision_at_20: float
    first_relevant_rank: int | None
    relevant_sources: int
    unique_sources_returned: int
    candidates_returned: int
    raw_matches: int
    consolidated_candidates: int
    files_evaluated: int

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


def evaluate_local_semantic_retrieval(
    result: ContextProviderResult,
    *,
    relevant_sources: Iterable[str],
) -> LocalSemanticBenchmarkMetrics:
    """Evaluate an in-memory provider result against explicit source labels."""

    ranked_sources = _unique_sources(item.source_identity for item in result.candidates)
    return _evaluate(
        ranked_sources=ranked_sources,
        candidates_returned=len(result.candidates),
        metadata=result.metadata,
        relevant_sources=relevant_sources,
    )


def evaluate_local_semantic_mapping(
    result: dict[str, object],
    *,
    relevant_sources: Iterable[str],
) -> LocalSemanticBenchmarkMetrics:
    """Evaluate a serialized ``ContextProviderResult.to_mapping()`` value."""

    raw_candidates = result.get("candidates")
    metadata = result.get("metadata")
    if not isinstance(raw_candidates, list):
        raise ValueError("provider result candidates must be a list")
    if not isinstance(metadata, dict):
        raise ValueError("provider result metadata must be an object")
    ranked_sources: list[str] = []
    for raw_candidate in raw_candidates:
        if not isinstance(raw_candidate, dict):
            raise ValueError("provider result candidate must be an object")
        source = raw_candidate.get("source_ref") or raw_candidate.get("source")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("provider result candidate requires source or source_ref")
        ranked_sources.append(source)
    return _evaluate(
        ranked_sources=_unique_sources(ranked_sources),
        candidates_returned=len(raw_candidates),
        metadata=cast(dict[str, object], metadata),
        relevant_sources=relevant_sources,
    )


def _evaluate(
    *,
    ranked_sources: list[str],
    candidates_returned: int,
    metadata: dict[str, object],
    relevant_sources: Iterable[str],
) -> LocalSemanticBenchmarkMetrics:
    relevant = {str(item).strip() for item in relevant_sources if str(item).strip()}
    if not relevant:
        raise ValueError("benchmark ground truth requires at least one relevant source")

    def relevant_in_top(limit: int) -> int:
        return sum(source in relevant for source in ranked_sources[:limit])

    first_relevant_rank = next(
        (index for index, source in enumerate(ranked_sources, start=1) if source in relevant),
        None,
    )
    return LocalSemanticBenchmarkMetrics(
        recall_at_10=relevant_in_top(10) / len(relevant),
        recall_at_20=relevant_in_top(20) / len(relevant),
        recall_at_40=relevant_in_top(40) / len(relevant),
        precision_at_20=relevant_in_top(20) / 20,
        first_relevant_rank=first_relevant_rank,
        relevant_sources=len(relevant),
        unique_sources_returned=len(ranked_sources),
        candidates_returned=candidates_returned,
        raw_matches=_metadata_int(metadata, "raw_matches"),
        consolidated_candidates=_metadata_int(metadata, "consolidated_candidates"),
        files_evaluated=_metadata_int(metadata, "files_evaluated"),
    )


def _metadata_int(metadata: dict[str, object], key: str) -> int:
    value = metadata.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"provider result metadata {key!r} must be a non-negative integer")
    return value


def _unique_sources(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(item) for item in values if str(item).strip()))


def _ground_truth(value: object) -> list[str]:
    if isinstance(value, dict):
        value = value.get("relevant_sources")
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("ground truth must be a string list or an object with relevant_sources")
    return value


def _json_object(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    """Evaluate a persisted provider result without invoking any executor."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="ContextProviderResult JSON file")
    parser.add_argument(
        "--ground-truth",
        required=True,
        type=Path,
        help="JSON list or object containing relevant_sources",
    )
    parser.add_argument("--output", type=Path, help="Optional output JSON file")
    args = parser.parse_args(argv)

    result = _json_object(args.result)
    ground_truth = _ground_truth(json.loads(args.ground_truth.read_text(encoding="utf-8")))
    metrics = evaluate_local_semantic_mapping(
        result,
        relevant_sources=ground_truth,
    ).to_mapping()
    rendered = json.dumps(metrics, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
