#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _resolution_report(execution: Mapping[str, Any]) -> Mapping[str, Any]:
    audits = execution.get("production_audits", {})
    if not isinstance(audits, Mapping):
        return {}
    resolution = audits.get("context_resolution", {})
    if not isinstance(resolution, Mapping):
        return {}
    report = resolution.get("report", {})
    return report if isinstance(report, Mapping) else {}


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _normalized_scope(value: object) -> dict[str, Any]:
    scope = dict(value) if isinstance(value, Mapping) else {}
    scope.pop("workspace", None)
    scope.pop("retrieval", None)
    return scope


def _call_fingerprint(raw: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    metadata = raw.get("metadata", {})
    metadata = metadata if isinstance(metadata, Mapping) else {}
    payload = {
        "provider": str(raw.get("provider", "")),
        "mode": str(raw.get("mode", "")),
        "context_need_ref": metadata.get("context_need_ref"),
        "search_intent": metadata.get("search_intent", {}),
        "search_scope": _normalized_scope(metadata.get("search_scope", {})),
        "search_requirements": metadata.get("search_requirements", []),
    }
    digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return f"sha256:{digest}", payload


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except ValueError:
        return None


def _call_rows(raw: Mapping[str, Any], *, arm: str) -> list[dict[str, Any]]:
    metadata = raw.get("metadata", {})
    metadata = metadata if isinstance(metadata, Mapping) else {}
    ordered = metadata.get("candidate_order_before_cutoff", [])
    if not isinstance(ordered, list):
        return []
    scope = metadata.get("search_scope", {})
    scope = scope if isinstance(scope, Mapping) else {}
    limit = _optional_int(scope.get("max_results")) or 0

    rows: list[dict[str, Any]] = []
    for item in ordered:
        if not isinstance(item, Mapping):
            continue
        source = str(item.get("source", ""))
        candidate_id = str(item.get("id", ""))
        if not source:
            continue
        if arm == "dense":
            dense_rank = _optional_int(
                item.get("dense_rank", item.get("pre_cutoff_rank"))
            )
            fused_rank = None
            lexical_rank = None
        elif arm == "hybrid":
            dense_rank = _optional_int(item.get("dense_rank"))
            fused_rank = _optional_int(item.get("fused_rank"))
            lexical_rank = _optional_int(item.get("lexical_rank"))
        else:
            raise ValueError(f"unsupported audit arm: {arm}")
        if dense_rank is None and arm == "dense":
            continue
        if arm == "dense" and limit > 0 and dense_rank is not None and dense_rank > limit:
            continue
        if arm == "hybrid" and dense_rank is None and lexical_rank is None:
            continue
        rows.append(
            {
                "id": candidate_id,
                "source": source,
                "dense_rank": dense_rank,
                "fused_rank": fused_rank,
                "lexical_rank": lexical_rank,
            }
        )
    return rows


def _calls(execution: Mapping[str, Any], *, arm: str) -> list[dict[str, Any]]:
    report = _resolution_report(execution)
    providers = report.get("providers", [])
    if not isinstance(providers, list):
        return []
    rows: list[dict[str, Any]] = []
    for ordinal, raw_value in enumerate(providers):
        if not isinstance(raw_value, Mapping):
            continue
        raw = raw_value
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        if str(raw.get("provider", "")) != "solr-knowledge":
            continue
        if metadata.get("search_backend") not in {None, "solr"}:
            continue
        fingerprint, fingerprint_payload = _call_fingerprint(raw)
        rows.append(
            {
                "ordinal": ordinal,
                "mode": str(raw.get("mode", "")),
                "need": metadata.get("context_need_ref"),
                "status": str(raw.get("status", "")),
                "fingerprint": fingerprint,
                "fingerprint_payload": fingerprint_payload,
                "rows": _call_rows(raw, arm=arm),
            }
        )
    return rows


def _candidate_dense_map(call: Mapping[str, Any]) -> dict[str, int]:
    rows = call.get("rows", [])
    if not isinstance(rows, list):
        return {}
    result: dict[str, int] = {}
    for item in rows:
        if not isinstance(item, Mapping):
            continue
        rank = _optional_int(item.get("dense_rank"))
        if rank is None:
            continue
        candidate_id = str(item.get("id", ""))
        key = candidate_id or f"source:{item.get('source', '')}:rank:{rank}"
        result[key] = rank
    return result


def _best_rank(
    rows: list[Mapping[str, Any]],
    key: str,
) -> int | None:
    values = [
        rank
        for item in rows
        if (rank := _optional_int(item.get(key))) is not None
    ]
    return min(values) if values else None


def _source_rows(call: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw_rows = call.get("rows", [])
    if not isinstance(raw_rows, list):
        return {}
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in raw_rows:
        if isinstance(item, Mapping) and item.get("source"):
            grouped[str(item["source"])].append(item)
    return {
        source: {
            "source": source,
            "dense_rank": _best_rank(items, "dense_rank"),
            "lexical_rank": _best_rank(items, "lexical_rank"),
            "fused_rank": _best_rank(items, "fused_rank"),
            "candidate_count_for_source": len(items),
        }
        for source, items in grouped.items()
    }


def _pair_status(
    dense_call: Mapping[str, Any],
    hybrid_call: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    dense_only = _candidate_dense_map(dense_call)
    hybrid_dense = _candidate_dense_map(hybrid_call)
    all_candidates = sorted(set(dense_only) | set(hybrid_dense))
    differences = [
        {
            "candidate": candidate,
            "dense_only_rank": dense_only.get(candidate),
            "hybrid_dense_rank": hybrid_dense.get(candidate),
        }
        for candidate in all_candidates
        if dense_only.get(candidate) != hybrid_dense.get(candidate)
    ]
    return (
        "equivalent" if not differences else "backend-inconsistent",
        {
            "dense_call_ordinal": dense_call.get("ordinal"),
            "hybrid_call_ordinal": hybrid_call.get("ordinal"),
            "fingerprint": hybrid_call.get("fingerprint"),
            "mode": hybrid_call.get("mode"),
            "need": hybrid_call.get("need"),
            "dense_candidates_compared": len(dense_only),
            "hybrid_dense_candidates_compared": len(hybrid_dense),
            "differences": differences,
        },
    )


def _fusion_effect(
    dense_rank: int | None,
    lexical_rank: int | None,
    fused_rank: int | None,
) -> tuple[str, int | None]:
    if fused_rank is None:
        return "not-observed", None
    if dense_rank is None:
        if lexical_rank is not None:
            return "lexical-addition", None
        return "not-observed", None
    delta = fused_rank - dense_rank
    if delta < 0:
        return "promotion", delta
    if delta > 0:
        return "demotion", delta
    return "unchanged", 0


def audit(
    dense_execution: Mapping[str, Any],
    hybrid_execution: Mapping[str, Any],
    ground_truth: tuple[str, ...],
) -> dict[str, Any]:
    dense_calls = _calls(dense_execution, arm="dense")
    hybrid_calls = _calls(hybrid_execution, arm="hybrid")
    dense_by_fp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    hybrid_by_fp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for call in dense_calls:
        dense_by_fp[str(call["fingerprint"])].append(call)
    for call in hybrid_calls:
        hybrid_by_fp[str(call["fingerprint"])].append(call)

    paired_calls: list[dict[str, Any]] = []
    hybrid_only_calls: list[dict[str, Any]] = []
    dense_only_calls: list[dict[str, Any]] = []

    for fingerprint in sorted(set(dense_by_fp) | set(hybrid_by_fp)):
        left = dense_by_fp.get(fingerprint, [])
        right = hybrid_by_fp.get(fingerprint, [])
        pair_count = min(len(left), len(right))
        for index in range(pair_count):
            status, row = _pair_status(left[index], right[index])
            row["status"] = status
            paired_calls.append(row)
        for call in right[pair_count:]:
            hybrid_only_calls.append(
                {
                    "hybrid_call_ordinal": call["ordinal"],
                    "fingerprint": fingerprint,
                    "mode": call["mode"],
                    "need": call["need"],
                    "reason": "no equivalent dense-only provider call",
                }
            )
        for call in left[pair_count:]:
            dense_only_calls.append(
                {
                    "dense_call_ordinal": call["ordinal"],
                    "fingerprint": fingerprint,
                    "mode": call["mode"],
                    "need": call["need"],
                    "reason": "no equivalent hybrid provider call",
                }
            )

    pair_by_hybrid_ordinal = {
        int(row["hybrid_call_ordinal"]): row for row in paired_calls
    }
    dense_by_ordinal = {int(call["ordinal"]): call for call in dense_calls}
    gt_set = set(ground_truth)
    gt_effects: list[dict[str, Any]] = []

    for hybrid_call in hybrid_calls:
        pair = pair_by_hybrid_ordinal.get(int(hybrid_call["ordinal"]))
        hybrid_sources = _source_rows(hybrid_call)
        dense_call = (
            dense_by_ordinal.get(int(pair["dense_call_ordinal"]))
            if pair is not None
            else None
        )
        dense_sources = _source_rows(dense_call) if dense_call is not None else {}
        relevant_sources = sorted(gt_set & (set(hybrid_sources) | set(dense_sources)))
        for source in relevant_sources:
            hybrid_source = hybrid_sources.get(source, {})
            dense_source = dense_sources.get(source, {})
            dense_only_rank = _optional_int(dense_source.get("dense_rank"))
            hybrid_dense_rank = _optional_int(hybrid_source.get("dense_rank"))
            lexical_rank = _optional_int(hybrid_source.get("lexical_rank"))
            fused_rank = _optional_int(hybrid_source.get("fused_rank"))
            effect, delta = _fusion_effect(hybrid_dense_rank, lexical_rank, fused_rank)
            if pair is None:
                comparability = "trajectory-diverged"
            elif pair["status"] == "backend-inconsistent":
                comparability = "backend-inconsistent"
            else:
                comparability = "equivalent"
            gt_effects.append(
                {
                    "source": source,
                    "mode": hybrid_call["mode"],
                    "need": hybrid_call["need"],
                    "call_fingerprint": hybrid_call["fingerprint"],
                    "dense_call_ordinal": (
                        pair.get("dense_call_ordinal") if pair is not None else None
                    ),
                    "hybrid_call_ordinal": hybrid_call["ordinal"],
                    "comparability": comparability,
                    "dense_only_rank": dense_only_rank,
                    "hybrid_dense_rank": hybrid_dense_rank,
                    "hybrid_lexical_rank": lexical_rank,
                    "hybrid_fused_rank": fused_rank,
                    "fusion_effect": effect,
                    "fusion_delta": delta,
                    "hybrid_candidate_count_for_source": hybrid_source.get(
                        "candidate_count_for_source"
                    ),
                }
            )

    inconsistent_pairs = [
        row for row in paired_calls if row["status"] == "backend-inconsistent"
    ]
    if inconsistent_pairs:
        classification = "backend-inconsistent"
    elif hybrid_only_calls or dense_only_calls:
        classification = "trajectory-diverged"
    else:
        classification = "equivalent"

    comparable_gt = [
        row for row in gt_effects if row["comparability"] == "equivalent"
    ]
    return {
        "schema_version": 1,
        "classification": classification,
        "interpretation": {
            "equivalent": (
                "Dense-only and hybrid followed the same logical Solr calls, and the "
                "hybrid dense subchannel reproduced dense-only ordering."
            ),
            "trajectory-diverged": (
                "Equivalent calls preserve dense ordering, but at least one arm executed "
                "a different logical provider call. Fusion may therefore affect the P6 "
                "retrieval trajectory as well as ranking."
            ),
            "backend-inconsistent": (
                "At least one logically equivalent call produced a different dense "
                "ordering between dense-only and the hybrid dense subchannel."
            ),
        }[classification],
        "summary": {
            "dense_calls": len(dense_calls),
            "hybrid_calls": len(hybrid_calls),
            "equivalent_pairs": sum(
                row["status"] == "equivalent" for row in paired_calls
            ),
            "backend_inconsistent_pairs": len(inconsistent_pairs),
            "hybrid_only_calls": len(hybrid_only_calls),
            "dense_only_calls": len(dense_only_calls),
            "ground_truth_effect_events": len(gt_effects),
            "ground_truth_effects_comparable": len(comparable_gt),
            "fusion_promotions_comparable": sum(
                row["fusion_effect"] == "promotion" for row in comparable_gt
            ),
            "fusion_demotions_comparable": sum(
                row["fusion_effect"] == "demotion" for row in comparable_gt
            ),
            "fusion_unchanged_comparable": sum(
                row["fusion_effect"] == "unchanged" for row in comparable_gt
            ),
            "fusion_lexical_additions_comparable": sum(
                row["fusion_effect"] == "lexical-addition" for row in comparable_gt
            ),
        },
        "paired_calls": paired_calls,
        "hybrid_only_calls": hybrid_only_calls,
        "dense_only_calls": dense_only_calls,
        "ground_truth_effects": gt_effects,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit dense-only vs hybrid trajectory and fusion effects"
    )
    parser.add_argument("dense_execution", type=Path)
    parser.add_argument("hybrid_execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    truth = _load(args.ground_truth)
    raw_gt = truth.get("ground_truth_sources", [])
    ground_truth = tuple(str(item) for item in raw_gt) if isinstance(raw_gt, list) else ()
    payload = audit(
        _load(args.dense_execution),
        _load(args.hybrid_execution),
        ground_truth,
    )
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
