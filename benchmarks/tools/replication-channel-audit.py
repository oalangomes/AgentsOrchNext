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
    # These fields are arm-local or temporary and must not decide logical
    # comparability of a provider call.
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


def _candidate_order(raw: Mapping[str, Any], *, arm: str) -> list[dict[str, Any]]:
    metadata = raw.get("metadata", {})
    metadata = metadata if isinstance(metadata, Mapping) else {}
    ordered = metadata.get("candidate_order_before_cutoff", [])
    if not isinstance(ordered, list):
        return []
    scope = metadata.get("search_scope", {})
    scope = scope if isinstance(scope, Mapping) else {}
    try:
        limit = int(str(scope.get("max_results", 0)))
    except ValueError:
        limit = 0
    rows: list[dict[str, Any]] = []
    for item in ordered:
        if not isinstance(item, Mapping):
            continue
        source = str(item.get("source", ""))
        if not source:
            continue
        if arm == "hybrid":
            rank = item.get("lexical_rank")
            if rank is None:
                continue
            fused_rank = item.get("fused_rank")
            dense_rank = item.get("dense_rank")
        else:
            rank = item.get("pre_cutoff_rank")
            if rank is None:
                continue
            fused_rank = None
            dense_rank = None
        try:
            lexical_rank = int(str(rank))
        except ValueError:
            continue
        if limit > 0 and lexical_rank > limit:
            continue
        rows.append(
            {
                "source": source,
                "lexical_rank": lexical_rank,
                "fused_rank": fused_rank,
                "dense_rank": dense_rank,
            }
        )
    rows.sort(key=lambda item: (item["lexical_rank"], item["source"]))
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
        candidates = raw.get("candidates", [])
        returned_sources = [
            str(item.get("source", item.get("source_ref", "")))
            for item in candidates
            if isinstance(item, Mapping)
        ] if isinstance(candidates, list) else []
        rows.append(
            {
                "ordinal": ordinal,
                "mode": str(raw.get("mode", "")),
                "need": metadata.get("context_need_ref"),
                "status": str(raw.get("status", "")),
                "fingerprint": fingerprint,
                "fingerprint_payload": fingerprint_payload,
                "lexical_order": _candidate_order(raw, arm=arm),
                "returned_sources": returned_sources,
            }
        )
    return rows


def _rank_map(call: Mapping[str, Any]) -> dict[str, int]:
    order = call.get("lexical_order", [])
    if not isinstance(order, list):
        return {}
    best: dict[str, int] = {}
    for item in order:
        if (
            not isinstance(item, Mapping)
            or not item.get("source")
            or item.get("lexical_rank") is None
        ):
            continue
        source = str(item["source"])
        rank = int(str(item["lexical_rank"]))
        previous = best.get(source)
        if previous is None or rank < previous:
            best[source] = rank
    return best


def _best_optional_rank(
    items: list[Mapping[str, Any]],
    key: str,
) -> int | None:
    values: list[int] = []
    for item in items:
        value = item.get(key)
        if value is None:
            continue
        try:
            values.append(int(str(value)))
        except ValueError:
            continue
    return min(values) if values else None


def _source_rows(call: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    order = call.get("lexical_order", [])
    if not isinstance(order, list):
        return {}
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in order:
        if isinstance(item, Mapping) and item.get("source"):
            grouped[str(item["source"])].append(item)
    rows: dict[str, dict[str, Any]] = {}
    for source, items in grouped.items():
        rows[source] = {
            "source": source,
            "lexical_rank": _best_optional_rank(items, "lexical_rank"),
            "fused_rank": _best_optional_rank(items, "fused_rank"),
            "dense_rank": _best_optional_rank(items, "dense_rank"),
            "candidate_count_for_source": len(items),
        }
    return rows


def _pair_status(lexical: Mapping[str, Any], hybrid: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    lexical_ranks = _rank_map(lexical)
    hybrid_ranks = _rank_map(hybrid)
    all_sources = sorted(set(lexical_ranks) | set(hybrid_ranks))
    differences = [
        {
            "source": source,
            "lexical_only_rank": lexical_ranks.get(source),
            "hybrid_lexical_rank": hybrid_ranks.get(source),
        }
        for source in all_sources
        if lexical_ranks.get(source) != hybrid_ranks.get(source)
    ]
    return (
        "equivalent" if not differences else "backend-inconsistent",
        {
            "lexical_call_ordinal": lexical.get("ordinal"),
            "hybrid_call_ordinal": hybrid.get("ordinal"),
            "fingerprint": hybrid.get("fingerprint"),
            "mode": hybrid.get("mode"),
            "need": hybrid.get("need"),
            "lexical_candidates_compared": len(lexical_ranks),
            "hybrid_lexical_candidates_compared": len(hybrid_ranks),
            "differences": differences,
        },
    )


def audit(
    lexical_execution: Mapping[str, Any],
    hybrid_execution: Mapping[str, Any],
    ground_truth: tuple[str, ...],
) -> dict[str, Any]:
    lexical_calls = _calls(lexical_execution, arm="lexical")
    hybrid_calls = _calls(hybrid_execution, arm="hybrid")
    lexical_by_fp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    hybrid_by_fp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for call in lexical_calls:
        lexical_by_fp[str(call["fingerprint"])].append(call)
    for call in hybrid_calls:
        hybrid_by_fp[str(call["fingerprint"])].append(call)

    pair_rows: list[dict[str, Any]] = []
    hybrid_unmatched: list[dict[str, Any]] = []
    lexical_unmatched: list[dict[str, Any]] = []
    all_fingerprints = sorted(set(lexical_by_fp) | set(hybrid_by_fp))
    for fingerprint in all_fingerprints:
        left = lexical_by_fp.get(fingerprint, [])
        right = hybrid_by_fp.get(fingerprint, [])
        pair_count = min(len(left), len(right))
        for index in range(pair_count):
            status, row = _pair_status(left[index], right[index])
            row["status"] = status
            pair_rows.append(row)
        for call in right[pair_count:]:
            hybrid_unmatched.append(
                {
                    "hybrid_call_ordinal": call["ordinal"],
                    "fingerprint": fingerprint,
                    "mode": call["mode"],
                    "need": call["need"],
                    "reason": "no equivalent lexical-only provider call",
                }
            )
        for call in left[pair_count:]:
            lexical_unmatched.append(
                {
                    "lexical_call_ordinal": call["ordinal"],
                    "fingerprint": fingerprint,
                    "mode": call["mode"],
                    "need": call["need"],
                    "reason": "no equivalent hybrid provider call",
                }
            )

    pair_by_hybrid_ordinal = {
        int(row["hybrid_call_ordinal"]): row for row in pair_rows
    }
    gt_support: list[dict[str, Any]] = []
    gt_set = set(ground_truth)
    for call in hybrid_calls:
        pair = pair_by_hybrid_ordinal.get(int(call["ordinal"]))
        source_rows = _source_rows(call)
        for source in sorted(gt_set & set(source_rows)):
            item = source_rows[source]
            row: dict[str, Any] = {
                "source": source,
                "hybrid_call_ordinal": call["ordinal"],
                "mode": call["mode"],
                "need": call["need"],
                "hybrid_lexical_rank": item.get("lexical_rank"),
                "hybrid_fused_rank": item.get("fused_rank"),
                "hybrid_dense_rank": item.get("dense_rank"),
                "candidate_count_for_source": item.get("candidate_count_for_source"),
                "call_fingerprint": call["fingerprint"],
            }
            if pair is None:
                row["comparability"] = "execution-diverged"
                row["lexical_only_rank"] = None
            else:
                lexical_call = next(
                    candidate
                    for candidate in lexical_calls
                    if candidate["ordinal"] == pair["lexical_call_ordinal"]
                )
                lexical_rank = _rank_map(lexical_call).get(source)
                row["lexical_only_rank"] = lexical_rank
                if pair["status"] == "backend-inconsistent":
                    row["comparability"] = "backend-inconsistent"
                elif lexical_rank == row["hybrid_lexical_rank"]:
                    row["comparability"] = "equivalent"
                else:
                    row["comparability"] = "backend-inconsistent"
            gt_support.append(row)

    inconsistent_pairs = [row for row in pair_rows if row["status"] == "backend-inconsistent"]
    if inconsistent_pairs:
        classification = "backend-inconsistent"
    elif hybrid_unmatched or lexical_unmatched:
        classification = "execution-diverged"
    else:
        classification = "equivalent"

    return {
        "schema_version": 1,
        "classification": classification,
        "interpretation": {
            "equivalent": (
                "Every logically equivalent lexical-only and hybrid lexical provider call "
                "produced the same bounded lexical ordering."
            ),
            "execution-diverged": (
                "No backend inconsistency was observed in equivalent calls, but at least one "
                "arm executed a different logical provider call. Lexical ranks from those calls "
                "must not be compared as if they came from lexical-only."
            ),
            "backend-inconsistent": (
                "At least one logically equivalent provider call produced a different lexical "
                "ordering between lexical-only and the hybrid lexical channel."
            ),
        }[classification],
        "summary": {
            "lexical_calls": len(lexical_calls),
            "hybrid_calls": len(hybrid_calls),
            "equivalent_pairs": sum(row["status"] == "equivalent" for row in pair_rows),
            "backend_inconsistent_pairs": len(inconsistent_pairs),
            "hybrid_only_calls": len(hybrid_unmatched),
            "lexical_only_calls": len(lexical_unmatched),
            "ground_truth_hybrid_lexical_support_events": len(gt_support),
            "ground_truth_support_equivalent": sum(
                row["comparability"] == "equivalent" for row in gt_support
            ),
            "ground_truth_support_execution_diverged": sum(
                row["comparability"] == "execution-diverged" for row in gt_support
            ),
            "ground_truth_support_backend_inconsistent": sum(
                row["comparability"] == "backend-inconsistent" for row in gt_support
            ),
        },
        "paired_calls": pair_rows,
        "hybrid_only_calls": hybrid_unmatched,
        "lexical_only_calls": lexical_unmatched,
        "ground_truth_hybrid_lexical_support": gt_support,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit lexical-only vs hybrid lexical-channel call equivalence"
    )
    parser.add_argument("lexical_execution", type=Path)
    parser.add_argument("hybrid_execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    truth = _load(args.ground_truth)
    raw_gt = truth.get("ground_truth_sources", [])
    ground_truth = tuple(str(item) for item in raw_gt) if isinstance(raw_gt, list) else ()
    payload = audit(
        _load(args.lexical_execution),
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
