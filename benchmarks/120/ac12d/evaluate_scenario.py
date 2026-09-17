#!/usr/bin/env python3
"""Evaluate completed AC-12d R0/R1 evidence against terminal-only ground truth."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path


HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios.json"
GROUND_TRUTH = HERE / "ground-truth.json"
CUTOFFS = (5, 10, 20)
PROTOCOL = "reranking-r0-r1-v1"


class EvaluationError(RuntimeError):
    """Fail-closed AC-12d evaluation error."""


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise EvaluationError(f"{path} must contain a JSON object")
    return value


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise EvaluationError(f"{field} must be an object")
    return value


def _list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise EvaluationError(f"{field} must be a list")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise EvaluationError(f"{field} must be a non-empty string")
    return value


def _scenario_definition(scenario_id: str) -> dict[str, object]:
    document = _load(SCENARIOS)
    matches = [
        item
        for item in _list(document.get("scenarios"), "scenarios")
        if isinstance(item, dict) and item.get("id") == scenario_id
    ]
    if len(matches) != 1:
        raise EvaluationError(f"scenario {scenario_id!r} is not uniquely defined")
    return dict(matches[0])


def _gt_for(scenario_id: str) -> Mapping[str, object]:
    document = _load(GROUND_TRUTH)
    if document.get("schema_version") != 1 or document.get("protocol") != PROTOCOL:
        raise EvaluationError("ground-truth contract drifted")
    scenarios = _mapping(document.get("scenarios"), "ground_truth.scenarios")
    return _mapping(scenarios.get(scenario_id), f"ground_truth.{scenario_id}")


def _normalize_source(value: str) -> str:
    source = value.replace("\\", "/").strip()
    while source.startswith("./"):
        source = source[2:]
    if "#" in source:
        source = source.split("#", 1)[0]
    return source


def _matches_source(source: str, target: str) -> bool:
    source_norm = _normalize_source(source)
    target_norm = _normalize_source(target)
    return (
        source_norm == target_norm
        or source_norm.endswith("/" + target_norm)
        or source_norm.endswith(":" + target_norm)
    )


def _ranks(
    candidates: Sequence[object],
    ground_truth: list[str],
    rank_field: str,
) -> dict[str, int | None]:
    result: dict[str, int | None] = {}
    for target in ground_truth:
        found: list[int] = []
        for raw in candidates:
            candidate = _mapping(raw, "candidate")
            source = _string(candidate.get("source"), "candidate.source")
            rank = candidate.get(rank_field)
            if isinstance(rank, bool) or not isinstance(rank, int):
                raise EvaluationError(f"candidate.{rank_field} must be an integer")
            if _matches_source(source, target):
                found.append(rank)
        result[target] = min(found) if found else None
    return result


def _arm_metrics(ranks: Mapping[str, int | None]) -> dict[str, object]:
    total = len(ranks)
    found = [rank for rank in ranks.values() if rank is not None]
    best = min(found) if found else None
    metrics: dict[str, object] = {
        "gt_total": total,
        "gt_recovered": len(found),
        "gt_absent": total - len(found),
        "reciprocal_rank": round(1.0 / best, 12) if best else 0.0,
        "worst_gt_rank": max(found) if found else None,
        "ranks": dict(ranks),
    }
    for cutoff in CUTOFFS:
        recovered = sum(1 for rank in found if rank <= cutoff)
        metrics[f"recall_at_{cutoff}"] = round(recovered / total, 12) if total else 0.0
        metrics[f"recovered_at_{cutoff}"] = recovered
    return metrics


def _comparison(
    r0_ranks: Mapping[str, int | None],
    r1_ranks: Mapping[str, int | None],
) -> dict[str, object]:
    if set(r0_ranks) != set(r1_ranks):
        raise EvaluationError("R0/R1 ground-truth key sets differ")
    promotions = demotions = unchanged = absent = 0
    entries = {cutoff: 0 for cutoff in CUTOFFS}
    leaves = {cutoff: 0 for cutoff in CUTOFFS}
    per_source: dict[str, object] = {}
    for source in r0_ranks:
        r0 = r0_ranks[source]
        r1 = r1_ranks[source]
        if (r0 is None) != (r1 is None):
            raise EvaluationError(
                "candidate identity set changed: GT presence differs between R0 and R1"
            )
        if r0 is None:
            absent += 1
            movement = "absent"
        elif r1 < r0:
            promotions += 1
            movement = "promotion"
        elif r1 > r0:
            demotions += 1
            movement = "demotion"
        else:
            unchanged += 1
            movement = "unchanged"
        for cutoff in CUTOFFS:
            in_r0 = r0 is not None and r0 <= cutoff
            in_r1 = r1 is not None and r1 <= cutoff
            if in_r1 and not in_r0:
                entries[cutoff] += 1
            if in_r0 and not in_r1:
                leaves[cutoff] += 1
        per_source[source] = {"r0_rank": r0, "r1_rank": r1, "movement": movement}
    return {
        "promotions": promotions,
        "demotions": demotions,
        "unchanged": unchanged,
        "absent": absent,
        "cutoff_entries": {str(k): v for k, v in entries.items()},
        "cutoff_leaves": {str(k): v for k, v in leaves.items()},
        "sources": per_source,
    }


def _aggregate(needs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    total_gt = sum(int(_mapping(item["r0"], "r0")["gt_total"]) for item in needs)
    aggregate: dict[str, object] = {
        "needs": len(needs),
        "gt_total": total_gt,
        "promotions": sum(int(_mapping(item["comparison"], "comparison")["promotions"]) for item in needs),
        "demotions": sum(int(_mapping(item["comparison"], "comparison")["demotions"]) for item in needs),
        "unchanged": sum(int(_mapping(item["comparison"], "comparison")["unchanged"]) for item in needs),
        "absent": sum(int(_mapping(item["comparison"], "comparison")["absent"]) for item in needs),
        "rerank_scorer_latency_ms": round(
            sum(float(item["rerank_scorer_latency_ms"]) for item in needs), 3
        ),
        "mean_r0_reciprocal_rank": round(
            sum(float(_mapping(item["r0"], "r0")["reciprocal_rank"]) for item in needs)
            / len(needs),
            12,
        ) if needs else 0.0,
        "mean_r1_reciprocal_rank": round(
            sum(float(_mapping(item["r1"], "r1")["reciprocal_rank"]) for item in needs)
            / len(needs),
            12,
        ) if needs else 0.0,
    }
    for arm in ("r0", "r1"):
        recovered_all = sum(int(_mapping(item[arm], arm)["gt_recovered"]) for item in needs)
        aggregate[f"{arm}_gt_recovered"] = recovered_all
        found_ranks = [
            rank
            for item in needs
            for rank in _mapping(_mapping(item[arm], arm)["ranks"], "ranks").values()
            if isinstance(rank, int)
        ]
        aggregate[f"{arm}_worst_gt_rank"] = max(found_ranks) if found_ranks else None
        for cutoff in CUTOFFS:
            recovered = sum(
                int(_mapping(item[arm], arm)[f"recovered_at_{cutoff}"])
                for item in needs
            )
            aggregate[f"{arm}_recall_at_{cutoff}"] = (
                round(recovered / total_gt, 12) if total_gt else 0.0
            )
    for cutoff in CUTOFFS:
        aggregate[f"entries_at_{cutoff}"] = sum(
            int(_mapping(_mapping(item["comparison"], "comparison")["cutoff_entries"], "entries")[str(cutoff)])
            for item in needs
        )
        aggregate[f"leaves_at_{cutoff}"] = sum(
            int(_mapping(_mapping(item["comparison"], "comparison")["cutoff_leaves"], "leaves")[str(cutoff)])
            for item in needs
        )
    return aggregate


def main() -> int:
    args = _args()
    scenario = _scenario_definition(args.scenario)
    ground_truth = _gt_for(args.scenario)
    evidence = args.evidence.resolve()
    runtime = _load(evidence / "source" / "runtime-evidence.json")
    if runtime.get("scenario_id") != args.scenario:
        raise EvaluationError("runtime evidence scenario mismatch")
    if runtime.get("ground_truth_available_to_runtime") is not False:
        raise EvaluationError("runtime evidence did not preserve terminal-only GT boundary")
    if runtime.get("acquisition_execution_count") != 1:
        raise EvaluationError("scenario did not use exactly one acquisition execution")

    results: list[dict[str, object]] = []
    defined_need_ids = {
        _string(_mapping(item, "scenario need").get("id"), "scenario need id")
        for item in _list(scenario.get("needs"), "scenario.needs")
    }
    if set(ground_truth) != defined_need_ids:
        raise EvaluationError("ground-truth need mapping differs from frozen runtime needs")

    for raw_need in _list(scenario.get("needs"), "scenario.needs"):
        need = _mapping(raw_need, "scenario need")
        need_id = _string(need.get("id"), "scenario need id")
        raw_gt = _list(ground_truth.get(need_id), f"ground_truth.{need_id}")
        gt = [_string(item, f"ground_truth.{need_id}") for item in raw_gt]
        need_dir = evidence / "needs" / need_id
        pair = _load(need_dir / "pair.json")
        if pair.get("status") != "VALID":
            raise EvaluationError(f"invalid pair for {need_id}")
        r0 = _load(need_dir / "r0.json")
        r1 = _load(need_dir / "r1.json")
        r0_candidates = _list(r0.get("candidates", []), "r0.candidates")
        r1_candidates = _list(r1.get("candidates", []), "r1.candidates")
        r0_ranks = _ranks(r0_candidates, gt, "original_rank")
        r1_rank_field = "reranked_rank" if r1.get("status") == "COMPLETE" else "original_rank"
        r1_ranks = _ranks(r1_candidates, gt, r1_rank_field)
        observations = _mapping(r1.get("observations", {}), "r1.observations")
        latency = observations.get("rerank_scorer_latency_ms", 0.0)
        if isinstance(latency, bool) or not isinstance(latency, (int, float)):
            raise EvaluationError("invalid rerank latency")
        results.append(
            {
                "need_id": need_id,
                "role": need.get("role"),
                "candidate_count": r0.get("candidate_count"),
                "candidate_set_fingerprint": pair.get("candidate_set_fingerprint"),
                "pair_status": pair.get("status"),
                "r0": _arm_metrics(r0_ranks),
                "r1": _arm_metrics(r1_ranks),
                "comparison": _comparison(r0_ranks, r1_ranks),
                "rerank_scorer_latency_ms": round(float(latency), 3),
                "input_fingerprint": r1.get("input_fingerprint"),
                "output_fingerprint": r1.get("output_fingerprint"),
                "scorer": r1.get("scorer"),
            }
        )

    result = {
        "schema_version": 1,
        "protocol": PROTOCOL,
        "status": "VALID",
        "scenario_id": args.scenario,
        "repository": scenario.get("repository"),
        "revision": scenario.get("revision"),
        "ground_truth_stage": "terminal_evaluation_only",
        "product_promoted": False,
        "needs": results,
        "aggregate": _aggregate(results),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": "VALID", "scenario": args.scenario}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
