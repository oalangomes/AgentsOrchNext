#!/usr/bin/env python3
"""Aggregate AC-12d corpus evidence without making the AC-12e decision."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path


SCENARIO_IDS = ("006", "006A", "006B", "006C")
PROTOCOL = "reranking-r0-r1-v1"


class AggregateError(RuntimeError):
    """Fail-closed AC-12d aggregation error."""


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AggregateError(f"{path} must contain a JSON object")
    return value


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise AggregateError(f"{field} must be an object")
    return value


def main() -> int:
    args = _args()
    corpora: list[dict[str, object]] = []
    for scenario_id in SCENARIO_IDS:
        path = args.root / scenario_id / "evaluation.json"
        result = _load(path)
        if (
            result.get("status") != "VALID"
            or result.get("protocol") != PROTOCOL
            or result.get("scenario_id") != scenario_id
        ):
            raise AggregateError(f"invalid corpus result: {scenario_id}")
        corpora.append(result)

    gt_total = 0
    promotions = demotions = unchanged = absent = 0
    latency = 0.0
    r0_recovered = {5: 0.0, 10: 0.0, 20: 0.0}
    r1_recovered = {5: 0.0, 10: 0.0, 20: 0.0}
    rr0: list[float] = []
    rr1: list[float] = []
    for corpus in corpora:
        aggregate = _mapping(corpus.get("aggregate"), "aggregate")
        corpus_gt = int(aggregate["gt_total"])
        gt_total += corpus_gt
        promotions += int(aggregate["promotions"])
        demotions += int(aggregate["demotions"])
        unchanged += int(aggregate["unchanged"])
        absent += int(aggregate["absent"])
        latency += float(aggregate["rerank_scorer_latency_ms"])
        rr0.append(float(aggregate["mean_r0_reciprocal_rank"]))
        rr1.append(float(aggregate["mean_r1_reciprocal_rank"]))
        for cutoff in (5, 10, 20):
            r0_recovered[cutoff] += float(aggregate[f"r0_recall_at_{cutoff}"]) * corpus_gt
            r1_recovered[cutoff] += float(aggregate[f"r1_recall_at_{cutoff}"]) * corpus_gt

    overall: dict[str, object] = {
        "corpora": len(corpora),
        "gt_total": gt_total,
        "promotions": promotions,
        "demotions": demotions,
        "unchanged": unchanged,
        "absent": absent,
        "rerank_scorer_latency_ms_total": round(latency, 3),
        "mean_corpus_r0_mrr": round(sum(rr0) / len(rr0), 12),
        "mean_corpus_r1_mrr": round(sum(rr1) / len(rr1), 12),
    }
    for cutoff in (5, 10, 20):
        overall[f"r0_recall_at_{cutoff}"] = (
            round(r0_recovered[cutoff] / gt_total, 12) if gt_total else 0.0
        )
        overall[f"r1_recall_at_{cutoff}"] = (
            round(r1_recovered[cutoff] / gt_total, 12) if gt_total else 0.0
        )

    payload = {
        "schema_version": 1,
        "protocol": PROTOCOL,
        "status": "EVIDENCE_COMPLETE",
        "classification": None,
        "classification_deferred_to": "AC-12e",
        "product_promoted": False,
        "corpora": corpora,
        "overall": overall,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": "EVIDENCE_COMPLETE", "corpora": 4}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
