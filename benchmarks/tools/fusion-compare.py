#!/usr/bin/env python3
"""Compare two valid fusion replays over identical frozen inputs."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _calls(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = payload.get("calls", [])
    if not isinstance(raw, list) or not raw:
        raise ValueError("fusion replay contains no calls")
    if not all(isinstance(item, Mapping) for item in raw):
        raise ValueError("fusion replay call entry is invalid")
    return list(raw)


def _source_ranks(call: Mapping[str, Any]) -> dict[str, dict[str, object]]:
    result = call.get("fusion_result")
    if not isinstance(result, Mapping):
        raise ValueError("fusion replay call is missing fusion_result")
    candidates = result.get("candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("fusion replay candidates must be a list")

    sources: dict[str, dict[str, object]] = {}
    for item in candidates:
        if not isinstance(item, Mapping):
            continue
        source = str(item.get("source", ""))
        rank = item.get("fused_rank")
        if not source or isinstance(rank, bool) or not isinstance(rank, int):
            continue
        returned = bool(item.get("returned", False))
        existing = sources.get(source)
        if existing is None or rank < int(existing["rank"]):
            sources[source] = {
                "rank": rank,
                "returned": returned,
            }
        elif returned:
            existing["returned"] = True
    return sources


def _effect(
    baseline_rank: int | None,
    treatment_rank: int | None,
) -> tuple[str, int | None]:
    if baseline_rank is None and treatment_rank is None:
        return "absent", None
    if baseline_rank is None:
        return "addition", None
    if treatment_rank is None:
        return "loss", None
    delta = treatment_rank - baseline_rank
    if delta < 0:
        return "promotion", delta
    if delta > 0:
        return "demotion", delta
    return "unchanged", 0


def compare(
    baseline: Mapping[str, Any],
    treatment: Mapping[str, Any],
    ground_truth: tuple[str, ...],
) -> dict[str, object]:
    baseline_calls = _calls(baseline)
    treatment_calls = _calls(treatment)
    baseline_strategy = str(baseline.get("strategy", ""))
    treatment_strategy = str(treatment.get("strategy", ""))

    baseline_by_ordinal = {
        int(item["provider_call_ordinal"]): item
        for item in baseline_calls
        if isinstance(item.get("provider_call_ordinal"), int)
    }
    treatment_by_ordinal = {
        int(item["provider_call_ordinal"]): item
        for item in treatment_calls
        if isinstance(item.get("provider_call_ordinal"), int)
    }
    if set(baseline_by_ordinal) != set(treatment_by_ordinal):
        raise ValueError("fusion replay call sets differ")

    call_effects: list[dict[str, object]] = []
    best_baseline: dict[str, int] = {}
    best_treatment: dict[str, int] = {}
    returned_baseline: set[str] = set()
    returned_treatment: set[str] = set()
    gt_set = set(ground_truth)

    for ordinal in sorted(baseline_by_ordinal):
        left = baseline_by_ordinal[ordinal]
        right = treatment_by_ordinal[ordinal]
        left_fp = str(left.get("input_fingerprint", ""))
        right_fp = str(right.get("input_fingerprint", ""))
        if not left_fp or left_fp != right_fp:
            raise ValueError(
                f"fusion replay input fingerprint differs for call {ordinal}"
            )
        if baseline_strategy == "rrf" and left.get("baseline_validation") != "equivalent":
            raise ValueError(
                f"RRF baseline replay is not validated for call {ordinal}"
            )

        left_sources = _source_ranks(left)
        right_sources = _source_ranks(right)
        for source in sorted(gt_set & (set(left_sources) | set(right_sources))):
            left_item = left_sources.get(source)
            right_item = right_sources.get(source)
            left_rank = None if left_item is None else int(left_item["rank"])
            right_rank = None if right_item is None else int(right_item["rank"])
            effect, delta = _effect(left_rank, right_rank)
            call_effects.append(
                {
                    "provider_call_ordinal": ordinal,
                    "mode": left.get("mode"),
                    "need": left.get("need"),
                    "source": source,
                    "input_fingerprint": left_fp,
                    "baseline_rank": left_rank,
                    "treatment_rank": right_rank,
                    "effect": effect,
                    "delta": delta,
                    "baseline_returned": (
                        False if left_item is None else bool(left_item["returned"])
                    ),
                    "treatment_returned": (
                        False if right_item is None else bool(right_item["returned"])
                    ),
                }
            )
            if left_rank is not None:
                best_baseline[source] = min(
                    left_rank,
                    best_baseline.get(source, left_rank),
                )
            if right_rank is not None:
                best_treatment[source] = min(
                    right_rank,
                    best_treatment.get(source, right_rank),
                )
            if left_item is not None and bool(left_item["returned"]):
                returned_baseline.add(source)
            if right_item is not None and bool(right_item["returned"]):
                returned_treatment.add(source)

    gt_summary: list[dict[str, object]] = []
    reciprocal_baseline = 0.0
    reciprocal_treatment = 0.0
    for source in ground_truth:
        left_rank = best_baseline.get(source)
        right_rank = best_treatment.get(source)
        effect, delta = _effect(left_rank, right_rank)
        if left_rank is not None:
            reciprocal_baseline += 1.0 / left_rank
        if right_rank is not None:
            reciprocal_treatment += 1.0 / right_rank
        gt_summary.append(
            {
                "source": source,
                "baseline_best_rank": left_rank,
                "treatment_best_rank": right_rank,
                "effect": effect,
                "delta": delta,
                "baseline_returned": source in returned_baseline,
                "treatment_returned": source in returned_treatment,
            }
        )

    denominator = len(ground_truth)
    mrr_baseline = reciprocal_baseline / denominator if denominator else 0.0
    mrr_treatment = reciprocal_treatment / denominator if denominator else 0.0

    return {
        "schema_version": 1,
        "valid": True,
        "baseline_strategy": baseline_strategy,
        "treatment_strategy": treatment_strategy,
        "source_bundle_fingerprint": baseline.get("source_bundle_fingerprint"),
        "summary": {
            "ground_truth_sources": denominator,
            "baseline_returned_gt": len(returned_baseline & gt_set),
            "treatment_returned_gt": len(returned_treatment & gt_set),
            "baseline_mrr": mrr_baseline,
            "treatment_mrr": mrr_treatment,
            "mrr_delta": mrr_treatment - mrr_baseline,
            "call_level_promotions": sum(
                item["effect"] == "promotion" for item in call_effects
            ),
            "call_level_demotions": sum(
                item["effect"] == "demotion" for item in call_effects
            ),
            "call_level_unchanged": sum(
                item["effect"] == "unchanged" for item in call_effects
            ),
            "call_level_additions": sum(
                item["effect"] == "addition" for item in call_effects
            ),
            "call_level_losses": sum(
                item["effect"] == "loss" for item in call_effects
            ),
        },
        "ground_truth": gt_summary,
        "call_level_effects": call_effects,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare frozen fusion replays")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("treatment", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    truth = _load(args.ground_truth)
    raw_gt = truth.get("ground_truth_sources", [])
    if not isinstance(raw_gt, list):
        raise ValueError("ground truth sources must be a list")
    payload = compare(
        _load(args.baseline),
        _load(args.treatment),
        tuple(str(item) for item in raw_gt),
    )
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
