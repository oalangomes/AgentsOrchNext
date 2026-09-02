from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


MODES = ("raw", "path-content", "structural", "projection-v3")
RECALL_CUTOFFS = (5, 10, 20, 40, 80)


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _resolution_report(execution: Mapping[str, Any]) -> dict[str, Any]:
    audits = execution.get("production_audits", {})
    if not isinstance(audits, Mapping):
        return {}
    resolution = audits.get("context_resolution", {})
    if not isinstance(resolution, Mapping):
        return {}
    report = resolution.get("report", {})
    return dict(report) if isinstance(report, Mapping) else {}


def _role_by_need(execution: Mapping[str, Any]) -> dict[str, str]:
    roles: dict[str, str] = {}
    needs = execution.get("context_needs", [])
    if not isinstance(needs, list):
        return roles
    for need in needs:
        if not isinstance(need, Mapping):
            continue
        provenance = need.get("provenance", {})
        if not isinstance(provenance, Mapping):
            continue
        need_id = str(need.get("id", ""))
        role = str(provenance.get("benchmark_role", ""))
        if need_id and role:
            roles[need_id] = role
    return roles


def _vector_calls(report: Mapping[str, Any]) -> list[tuple[int, Mapping[str, Any]]]:
    providers = report.get("providers", [])
    if not isinstance(providers, list):
        return []
    calls: list[tuple[int, Mapping[str, Any]]] = []
    for call_index, raw in enumerate(providers):
        if not isinstance(raw, Mapping):
            continue
        metadata = raw.get("metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        if metadata.get("backend") == "qdrant-vector":
            calls.append((call_index, raw))
    return calls


def _returned_rows(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for call_index, call in _vector_calls(report):
        metadata = call.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        candidates = call.get("candidates", [])
        if not isinstance(candidates, list):
            continue
        for rank, candidate in enumerate(candidates, start=1):
            if not isinstance(candidate, Mapping):
                continue
            rows.append(
                {
                    "call_index": call_index,
                    "mode": str(call.get("mode", "")),
                    "need": metadata.get("context_need_ref"),
                    "rank": rank,
                    "source": str(
                        candidate.get("source", candidate.get("source_ref", ""))
                    ),
                }
            )
    return rows


def _ranked_rows(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for call_index, call in _vector_calls(report):
        metadata = call.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        ordered = metadata.get("candidate_order_before_cutoff", [])
        if not isinstance(ordered, list) or not ordered:
            candidates = call.get("candidates", [])
            ordered = candidates if isinstance(candidates, list) else []
        for fallback_rank, item in enumerate(ordered, start=1):
            if not isinstance(item, Mapping):
                continue
            raw_rank = item.get("pre_cutoff_rank", fallback_rank)
            try:
                rank = int(str(raw_rank))
            except ValueError:
                continue
            if rank <= 0:
                continue
            rows.append(
                {
                    "call_index": call_index,
                    "query_mode": str(call.get("mode", "")),
                    "need": metadata.get("context_need_ref"),
                    "rank": rank,
                    "source": str(
                        item.get("source", item.get("source_ref", ""))
                    ),
                    "rank_source": (
                        "candidate_order_before_cutoff"
                        if "pre_cutoff_rank" in item
                        else "returned_order"
                    ),
                }
            )
    return rows


def _coverage_by_role(
    execution: Mapping[str, Any],
    report: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    role_by_need = _role_by_need(execution)
    coverage = report.get("coverage", {})
    requirements = (
        coverage.get("requirements", []) if isinstance(coverage, Mapping) else []
    )
    result: dict[str, dict[str, Any]] = {}
    if not isinstance(requirements, list):
        return result
    for row in requirements:
        if not isinstance(row, Mapping):
            continue
        need_id = str(row.get("requirement_id", ""))
        role = role_by_need.get(need_id, need_id)
        if role:
            result[role] = dict(row)
    return result


def _false_coverage(
    execution: Mapping[str, Any],
    report: Mapping[str, Any],
    truth: Mapping[str, Any],
) -> dict[str, Any]:
    coverage = _coverage_by_role(execution, report)
    satisfying = truth.get("satisfying_sources", {})
    satisfying = satisfying if isinstance(satisfying, Mapping) else {}
    by_role: dict[str, list[str]] = {}
    for role in ("implementation", "tests"):
        allowed = {str(item) for item in satisfying.get(role, [])}
        satisfied_by = coverage.get(role, {}).get("satisfied_by", [])
        actual = [
            str(item.get("source", ""))
            for item in satisfied_by
            if isinstance(item, Mapping)
        ]
        by_role[role] = [
            source for source in actual if source and source not in allowed
        ]
    return {
        "total": sum(len(sources) for sources in by_role.values()),
        "by_role": by_role,
    }


def _context_need_statuses(
    execution: Mapping[str, Any],
    report: Mapping[str, Any],
) -> list[dict[str, Any]]:
    final_state = execution.get("final_state", {})
    final_needs = (
        final_state.get("context_needs", [])
        if isinstance(final_state, Mapping)
        else []
    )
    final_by_id = {
        str(item.get("id", "")): item
        for item in final_needs
        if isinstance(item, Mapping)
    }
    coverage = _coverage_by_role(execution, report)
    rows: list[dict[str, Any]] = []
    for need_id, role in _role_by_need(execution).items():
        need = final_by_id.get(need_id, {})
        requirement = coverage.get(role, {})
        rows.append(
            {
                "need_id": need_id,
                "role": role,
                "status": need.get("status"),
                "coverage_status": requirement.get("status"),
                "coverage_reason": requirement.get("reason"),
                "rejected_by_reason": requirement.get("rejected_by_reason", {}),
            }
        )
    return rows


def build_metrics(
    execution: Mapping[str, Any],
    truth: Mapping[str, Any],
    mode: str,
) -> dict[str, Any]:
    if mode not in MODES:
        raise ValueError(f"unsupported mode: {mode}")
    report = _resolution_report(execution)
    ground_truth = [str(item) for item in truth.get("ground_truth_sources", [])]
    ground_truth_set = set(ground_truth)
    returned_rows = _returned_rows(report)
    ranked_rows = _ranked_rows(report)

    initial_sources = {
        row["source"] for row in returned_rows if row["mode"] == "discovery"
    }
    final_sources = {row["source"] for row in returned_rows}
    ranks: dict[str, int | None] = {}
    rank_details: list[dict[str, Any]] = []
    for source in ground_truth:
        observations = [
            row
            for row in ranked_rows
            if row["source"] == source and row["query_mode"] == "discovery"
        ]
        rank = min((row["rank"] for row in observations), default=None)
        ranks[source] = rank
        rank_details.append(
            {
                "source": source,
                "rank": rank,
                "observations": observations,
            }
        )

    denominator = len(ground_truth)
    recovered_ranks = [rank for rank in ranks.values() if rank is not None]
    recalls = {
        f"recall_at_{cutoff}": (
            sum(rank is not None and rank <= cutoff for rank in ranks.values())
            / denominator
            if denominator
            else 0.0
        )
        for cutoff in RECALL_CUTOFFS
    }
    mrr = (
        sum(1.0 / rank for rank in recovered_ranks) / denominator
        if denominator
        else 0.0
    )
    mean_rank = (
        sum(recovered_ranks) / len(recovered_ranks) if recovered_ranks else None
    )
    initial_recovered = sorted(ground_truth_set & initial_sources)
    final_recovered = sorted(ground_truth_set & final_sources)

    return {
        "schema_version": 1,
        "benchmark": "006-qdrant-vector-retrieval-ablation",
        "mode": mode,
        "rank_definition": (
            "best rank across initial discovery Qdrant vector calls; "
            "candidate_order_before_cutoff preferred"
        ),
        "gt_ranks": rank_details,
        **recalls,
        "mrr": mrr,
        "mean_gt_rank": mean_rank,
        "initial_gt_recovered": {
            "recovered": len(initial_recovered),
            "total": denominator,
            "sources": initial_recovered,
        },
        "final_gt_recovered": {
            "recovered": len(final_recovered),
            "total": denominator,
            "sources": final_recovered,
        },
        "false_coverage": _false_coverage(execution, report, truth),
        "context_need_statuses": _context_need_statuses(execution, report),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compute separate Benchmark 006 Qdrant ablation metrics"
    )
    parser.add_argument("execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    metrics = build_metrics(
        _load(args.execution.resolve()),
        _load(args.ground_truth.resolve()),
        args.mode,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
