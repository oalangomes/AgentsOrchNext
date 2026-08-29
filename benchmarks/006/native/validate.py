from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping


FROZEN_PROJECTION_FINGERPRINT = (
    "sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462"
)
FROZEN_PROVIDERS = ["solr-knowledge", "repository-knowledge", "github-issues"]


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _role_by_need(execution: Mapping[str, Any]) -> dict[str, str]:
    roles: dict[str, str] = {}
    raw_needs = execution.get("context_needs", [])
    if not isinstance(raw_needs, list):
        return roles
    for need in raw_needs:
        if not isinstance(need, Mapping):
            continue
        provenance = need.get("provenance", {})
        if not isinstance(provenance, Mapping):
            continue
        role = str(provenance.get("benchmark_role", ""))
        need_id = str(need.get("id", ""))
        if role and need_id:
            roles[need_id] = role
    return roles


def _resolution_report(execution: Mapping[str, Any]) -> dict[str, Any]:
    audits = execution.get("production_audits", {})
    if not isinstance(audits, Mapping):
        return {}
    resolution = audits.get("context_resolution")
    if not isinstance(resolution, Mapping):
        return {}
    report = resolution.get("report")
    return dict(report) if isinstance(report, Mapping) else {}


def _provider_candidates(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    providers = report.get("providers", [])
    if not isinstance(providers, list):
        return rows
    for call_index, raw in enumerate(providers):
        if not isinstance(raw, Mapping):
            continue
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        candidates = raw.get("candidates", [])
        if not isinstance(candidates, list):
            continue
        for rank, candidate in enumerate(candidates, start=1):
            if not isinstance(candidate, Mapping):
                continue
            rows.append(
                {
                    "call_index": call_index,
                    "provider": str(raw.get("provider", "")),
                    "mode": str(raw.get("mode", "")),
                    "need": metadata.get("context_need_ref"),
                    "rank": rank,
                    "source": str(
                        candidate.get("source", candidate.get("source_ref", ""))
                    ),
                    "candidate_id": str(candidate.get("id", "")),
                }
            )
    return rows


def _pre_cutoff_rows(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    providers = report.get("providers", [])
    if not isinstance(providers, list):
        return rows
    for call_index, raw in enumerate(providers):
        if not isinstance(raw, Mapping):
            continue
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        ordered = metadata.get("candidate_order_before_cutoff", [])
        if not isinstance(ordered, list):
            continue
        for item in ordered:
            if not isinstance(item, Mapping):
                continue
            rows.append(
                {
                    "call_index": call_index,
                    "provider": str(raw.get("provider", "")),
                    "mode": str(raw.get("mode", "")),
                    "need": metadata.get("context_need_ref"),
                    "pre_cutoff_rank": item.get("pre_cutoff_rank"),
                    "returned": bool(item.get("returned")),
                    "source": str(item.get("source", "")),
                    "score": item.get(
                        "score", item.get("normalized_diagnostic_score")
                    ),
                }
            )
    return rows


def _coverage_by_role(
    execution: Mapping[str, Any],
    report: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    role_by_need = _role_by_need(execution)
    raw_coverage = report.get("coverage", {})
    requirements = (
        raw_coverage.get("requirements", [])
        if isinstance(raw_coverage, Mapping)
        else []
    )
    result: dict[str, dict[str, Any]] = {}
    if not isinstance(requirements, list):
        return result
    for row in requirements:
        if not isinstance(row, Mapping):
            continue
        need_id = str(row.get("requirement_id", ""))
        role = role_by_need.get(need_id, need_id)
        result[role] = dict(row)
    return result


def _signal_counts(initial_plans: object) -> list[int]:
    if not isinstance(initial_plans, list):
        return []
    counts: list[int] = []
    for plan in initial_plans:
        if not isinstance(plan, Mapping):
            continue
        query = plan.get("query", {})
        if not isinstance(query, Mapping):
            continue
        signals = query.get("signals", [])
        if isinstance(signals, list):
            counts.append(len(signals))
    return counts


def validate(
    execution_path: Path,
    truth_path: Path,
) -> tuple[bool, dict[str, Any]]:
    execution = _load(execution_path)
    truth = _load(truth_path)
    report = _resolution_report(execution)
    candidate_rows = _provider_candidates(report)
    pre_cutoff = _pre_cutoff_rows(report)

    ground_truth = [str(item) for item in truth.get("ground_truth_sources", [])]
    ground_truth_set = set(ground_truth)

    initial_rows = [item for item in candidate_rows if item["mode"] == "discovery"]
    final_rows = candidate_rows
    initial_sources = {item["source"] for item in initial_rows}
    final_sources = {item["source"] for item in final_rows}

    initial_recovered = sorted(ground_truth_set & initial_sources)
    final_recovered = sorted(ground_truth_set & final_sources)
    coverage = _coverage_by_role(execution, report)

    false_coverage: dict[str, list[str]] = {}
    satisfying = truth.get("satisfying_sources", {})
    satisfying = satisfying if isinstance(satisfying, Mapping) else {}
    for role in ("implementation", "tests"):
        allowed = set(str(item) for item in satisfying.get(role, []))
        satisfied_by = coverage.get(role, {}).get("satisfied_by", [])
        actual = [
            str(item.get("source", ""))
            for item in satisfied_by
            if isinstance(item, Mapping)
        ]
        false_coverage[role] = [
            source for source in actual if source and source not in allowed
        ]

    selected = (
        report.get("selected", [])
        if isinstance(report.get("selected"), list)
        else []
    )
    selected_sources = {
        str(item.get("source", item.get("source_ref", "")))
        for item in selected
        if isinstance(item, Mapping)
    }

    gt_details: list[dict[str, Any]] = []
    for source in ground_truth:
        matches = [item for item in candidate_rows if item["source"] == source]
        pre = [item for item in pre_cutoff if item["source"] == source]
        first = min(matches, key=lambda item: item["call_index"], default=None)
        best_pre = min(
            pre,
            key=lambda item: (
                int(item["pre_cutoff_rank"])
                if item["pre_cutoff_rank"] is not None
                else 10**9
            ),
            default=None,
        )
        gt_details.append(
            {
                "source": source,
                "initial_recovered": source in initial_sources,
                "final_recovered": source in final_sources,
                "selected_as_evidence": source in selected_sources,
                "first_observed": first,
                "best_pre_cutoff": best_pre,
            }
        )

    passive = execution.get("passive_observation", {})
    initial_inputs = (
        passive.get("initial_query_planning_inputs", [])
        if isinstance(passive, Mapping)
        else []
    )
    initial_plans = (
        passive.get("initial_query_plans", [])
        if isinstance(passive, Mapping)
        else []
    )
    follow_up_outcomes = (
        passive.get("follow_up_outcomes", [])
        if isinstance(passive, Mapping)
        else []
    )
    needs = execution.get("context_needs", [])
    controls = execution.get("controls", {})
    final_state = execution.get("final_state", {})
    signal_counts = _signal_counts(initial_plans)

    validity: dict[str, bool] = {
        "exactly_two_context_needs": isinstance(needs, list) and len(needs) == 2,
        "all_needs_v3": isinstance(needs, list)
        and all(
            isinstance(item, Mapping)
            and int(str(item.get("schema_version", 0))) == 3
            for item in needs
        ),
        "no_v2_need": isinstance(needs, list)
        and not any(
            isinstance(item, Mapping)
            and int(str(item.get("schema_version", 0))) == 2
            for item in needs
        ),
        "two_initial_plans": isinstance(initial_plans, list)
        and len(initial_plans) == 2,
        "initial_global_signal_allocation_respected": len(signal_counts) == 2
        and all(count <= 8 for count in signal_counts)
        and sum(signal_counts) <= 16,
        "initial_inputs_observed_not_production_persisted": isinstance(
            passive, Mapping
        )
        and passive.get("production_persisted") is False
        and passive.get("source") == "passive benchmark observation",
        "requested_identifiers_empty": isinstance(initial_inputs, list)
        and len(initial_inputs) == 2
        and all(
            isinstance(item, Mapping)
            and item.get("requested_identifiers", []) == []
            for item in initial_inputs
        ),
        "native_initial_budget_16": isinstance(controls, Mapping)
        and controls.get("native_initial_max_query_signals") == 16,
        "native_follow_up_budget_16": isinstance(controls, Mapping)
        and controls.get("native_follow_up_max_planning_signals") == 16,
        "native_coordinator_budget_16": isinstance(controls, Mapping)
        and controls.get("native_coordinator_max_query_signals") == 16,
        "projection_v3": isinstance(controls, Mapping)
        and controls.get("projection_version") == "3",
        "projection_fingerprint_frozen": isinstance(controls, Mapping)
        and controls.get("projection_fingerprint")
        == FROZEN_PROJECTION_FINGERPRINT,
        "providers_preserved": isinstance(controls, Mapping)
        and controls.get("configured_providers") == FROZEN_PROVIDERS,
        "request_global_provider_budget_80": isinstance(controls, Mapping)
        and controls.get("max_candidates_per_provider") == 80
        and controls.get("max_candidates_per_provider_semantics")
        == "request-global cumulative per-provider admission limit",
        "request_global_budget_100": isinstance(controls, Mapping)
        and controls.get("max_candidates") == 100
        and controls.get("max_candidates_semantics")
        == "request-global candidate admission limit",
        "no_inference_configured": isinstance(controls, Mapping)
        and controls.get("inference_configured") is False,
        "no_inference_attempted": isinstance(follow_up_outcomes, list)
        and all(
            not bool(item.get("inference_attempted"))
            for item in follow_up_outcomes
            if isinstance(item, Mapping)
        ),
        "executor_not_called": isinstance(final_state, Mapping)
        and final_state.get("executor_calls") == 0,
        "execution_envelope_absent": isinstance(final_state, Mapping)
        and final_state.get("execution_envelope_produced") is False,
        "execution_result_absent": isinstance(final_state, Mapping)
        and final_state.get("execution_result_produced") is False,
    }
    valid_harness = all(validity.values())

    implementation_allowed = set(
        str(item) for item in satisfying.get("implementation", [])
    )
    tests_allowed = set(str(item) for item in satisfying.get("tests", []))
    false_total = sum(len(items) for items in false_coverage.values())
    outcome = {
        "implementation_recovered": bool(implementation_allowed & final_sources),
        "tests_recovered": bool(tests_allowed & final_sources),
        "false_coverage": false_total,
    }
    product_goal = (
        len(final_recovered) == len(ground_truth_set)
        and outcome["false_coverage"] == 0
    )

    result = {
        "schema_version": 1,
        "benchmark": "006-native-context-resolution-v2",
        "classification": "valid" if valid_harness else "E / invalid harness",
        "validity": validity,
        "metrics": {
            "historical_arm_a": {
                "historical_recall_at_80": "1/3",
                "final_gt_recovery": "1/3",
                "false_coverage": 1,
            },
            "native_initial": {
                "metric_name": (
                    "Initial GT recovery under frozen native retrieval budgets"
                ),
                "recovered": len(initial_recovered),
                "total": len(ground_truth),
                "sources": initial_recovered,
            },
            "native_final": {
                "metric_name": "Final GT recovery after bounded follow-up",
                "recovered": len(final_recovered),
                "total": len(ground_truth),
                "sources": final_recovered,
            },
            "false_coverage": false_coverage,
            "false_coverage_total": false_total,
            "requirements": coverage,
            "ground_truth": gt_details,
            "provider_calls": execution.get("provider_calls", []),
            "outcome": outcome,
            "product_goal_3_of_3_false_coverage_zero": product_goal,
        },
    }
    return valid_harness, result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Benchmark 006 native execution artifact"
    )
    parser.add_argument("execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    valid, result = validate(
        args.execution.resolve(),
        args.ground_truth.resolve(),
    )
    rendered = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
