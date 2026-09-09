from __future__ import annotations

import argparse
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any


FROZEN_PROJECTION_FINGERPRINT = os.environ.get(
    "BENCHMARK_EXPECTED_PROJECTION_FINGERPRINT",
    "sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462",
)
BENCHMARK_ID = os.environ.get("BENCHMARK_ID", "006")
FROZEN_PROVIDERS = ["solr-knowledge", "repository-knowledge", "github-issues"]
# Benchmark 006 currently authorizes no runtime reason for considering a provider
# outside the frozen policy. Any future exception must be named and documented here.
DOCUMENTED_NON_POLICY_PROVIDER_REASONS: dict[str, frozenset[str]] = {}


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _is_positive_int(value: object) -> bool:
    try:
        return int(str(value)) > 0
    except ValueError:
        return False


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


def _provider_composition(
    execution: Mapping[str, Any],
    report: Mapping[str, Any],
) -> dict[str, Any]:
    controls = execution.get("controls", {})
    controls = controls if isinstance(controls, Mapping) else {}
    configured = controls.get("configured_providers", [])
    configured_policy = (
        [str(item) for item in configured]
        if isinstance(configured, list)
        else []
    )
    raw_providers = report.get("providers", [])
    raw_providers = raw_providers if isinstance(raw_providers, list) else []
    considered: list[str] = []
    called: list[str] = []
    skipped: list[dict[str, str]] = []
    allowed_exceptions: list[dict[str, str]] = []
    unauthorized_considered: list[str] = []

    for raw in raw_providers:
        if not isinstance(raw, Mapping):
            continue
        provider = str(raw.get("provider", ""))
        if not provider:
            continue
        if provider not in considered:
            considered.append(provider)
        status = str(raw.get("status", ""))
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        reason = str(metadata.get("reason", ""))
        external_call = metadata.get("external_call_performed")
        call_performed = external_call is True or (
            external_call is None and status not in {"blocked", "skipped"}
        )
        if call_performed and provider not in called:
            called.append(provider)
        if not call_performed:
            skipped.append(
                {"provider": provider, "status": status, "reason": reason}
            )
        if provider not in FROZEN_PROVIDERS:
            documented_reasons = DOCUMENTED_NON_POLICY_PROVIDER_REASONS.get(
                provider, ()
            )
            if not call_performed and reason in documented_reasons:
                allowed_exceptions.append({"provider": provider, "reason": reason})
            elif provider not in unauthorized_considered:
                unauthorized_considered.append(provider)

    unauthorized_called = [
        provider for provider in called if provider not in FROZEN_PROVIDERS
    ]
    return {
        "configured_provider_policy": configured_policy,
        "actual_provider_ids_considered": considered,
        "actual_provider_calls": called,
        "actual_provider_skips": skipped,
        "documented_runtime_exceptions": allowed_exceptions,
        "unauthorized_provider_ids_considered": unauthorized_considered,
        "unauthorized_provider_calls": unauthorized_called,
    }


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
            pre_cutoff_rank = item.get("pre_cutoff_rank")
            fused_rank = item.get("fused_rank")
            lexical_rank = item.get("lexical_rank")
            dense_rank = item.get("dense_rank")
            if pre_cutoff_rank is None and fused_rank is not None:
                pre_cutoff_rank = fused_rank
            channel = item.get("channel")
            if channel is None:
                if lexical_rank is not None and dense_rank is not None:
                    channel = "lexical+dense"
                elif lexical_rank is not None:
                    channel = "lexical"
                elif dense_rank is not None:
                    channel = "dense"
            rows.append(
                {
                    "call_index": call_index,
                    "provider": str(raw.get("provider", "")),
                    "mode": str(raw.get("mode", "")),
                    "need": metadata.get("context_need_ref"),
                    "pre_cutoff_rank": pre_cutoff_rank,
                    "fused_rank": fused_rank,
                    "lexical_rank": lexical_rank,
                    "dense_rank": dense_rank,
                    "channel": channel,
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


def _need_contracts_are_frozen(needs: object) -> bool:
    if not isinstance(needs, list) or len(needs) != 2:
        return False
    by_role: dict[str, Mapping[str, Any]] = {}
    for need in needs:
        if not isinstance(need, Mapping):
            return False
        provenance = need.get("provenance", {})
        if not isinstance(provenance, Mapping):
            return False
        role = str(provenance.get("benchmark_role", ""))
        by_role[role] = need
    expected = {
        "implementation": {
            "kind": "code",
            "minimum_relevant": 1,
            "target": 2,
            "priority": 100,
            "required_capabilities": ["implementation"],
        },
        "tests": {
            "kind": "tests",
            "minimum_relevant": 1,
            "target": 1,
            "priority": 90,
            "required_capabilities": [],
        },
    }
    if set(by_role) != set(expected):
        return False
    for role, contract in expected.items():
        need = by_role[role]
        semantics = need.get("semantics", {})
        semantics = semantics if isinstance(semantics, Mapping) else {}
        satisfaction = semantics.get("satisfaction", {})
        satisfaction = (
            satisfaction if isinstance(satisfaction, Mapping) else {}
        )
        scope = semantics.get("scope", {})
        scope = scope if isinstance(scope, Mapping) else {}
        if (
            int(str(need.get("schema_version", 0))) != 3
            or need.get("requirement") != "required"
            or need.get("kind") != contract["kind"]
            or satisfaction.get("minimum_relevant")
            != contract["minimum_relevant"]
            or satisfaction.get("target") != contract["target"]
            or satisfaction.get("priority") != contract["priority"]
            or satisfaction.get("min_alignment_score") != 0.45
            or satisfaction.get("required_capabilities")
            != contract["required_capabilities"]
            or scope.get("repository_refs", []) != []
            or scope.get("path_refs", []) != []
        ):
            return False
    return True


def _initial_plans_are_persisted(
    initial_plans: object,
    production_audits: object,
) -> bool:
    if not isinstance(initial_plans, list) or len(initial_plans) != 2:
        return False
    if not isinstance(production_audits, Mapping):
        return False
    raw_audits = production_audits.get("context_query_plans", [])
    if not isinstance(raw_audits, list):
        return False
    persisted = [
        item.get("plan")
        for item in raw_audits
        if isinstance(item, Mapping)
        and item.get("kind") == "context_query_plan"
        and isinstance(item.get("plan_ref"), str)
        and bool(item.get("plan_ref"))
        and isinstance(item.get("plan_digest"), str)
        and str(item.get("plan_digest")).startswith("sha256:")
    ]
    return all(plan in persisted for plan in initial_plans)


def _need_resolution(report: Mapping[str, Any]) -> Mapping[str, Any]:
    value = report.get("need_resolution", {})
    return value if isinstance(value, Mapping) else {}


def _required_needs_resolved(needs: object) -> bool:
    return isinstance(needs, list) and all(
        isinstance(item, Mapping)
        and (
            item.get("requirement") != "required"
            or item.get("status") in {"satisfied", "waived"}
        )
        for item in needs
    )


def validate(
    execution_path: Path,
    truth_path: Path,
) -> tuple[bool, dict[str, Any]]:
    execution = _load(execution_path)
    truth = _load(truth_path)
    report = _resolution_report(execution)
    provider_composition = _provider_composition(execution, report)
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
        allowed = {str(item) for item in satisfying.get(role, [])}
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
    production_audits = execution.get("production_audits", {})
    need_resolution = _need_resolution(report)
    resolution_budget = need_resolution.get("budget", {})
    resolution_budget = (
        resolution_budget if isinstance(resolution_budget, Mapping) else {}
    )
    follow_up = need_resolution.get("follow_up", {})
    follow_up = follow_up if isinstance(follow_up, Mapping) else {}
    follow_up_budget = follow_up.get("budget", {})
    follow_up_budget = (
        follow_up_budget if isinstance(follow_up_budget, Mapping) else {}
    )
    signal_counts = _signal_counts(initial_plans)
    required_resolved = _required_needs_resolved(needs)
    context_view = (
        final_state.get("context_view")
        if isinstance(final_state, Mapping)
        else None
    )
    stage_instances = (
        final_state.get("stage_instances", [])
        if isinstance(final_state, Mapping)
        else []
    )
    stage_block_reasons = (
        final_state.get("stage_block_reasons", [])
        if isinstance(final_state, Mapping)
        else []
    )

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
        "frozen_context_need_contracts": _need_contracts_are_frozen(needs),
        "two_initial_plans": isinstance(initial_plans, list)
        and len(initial_plans) == 2,
        "initial_plans_deterministic": isinstance(initial_plans, list)
        and len(initial_plans) == 2
        and all(
            isinstance(item, Mapping)
            and isinstance(item.get("strategy"), Mapping)
            and item["strategy"].get("selected") == "deterministic"
            for item in initial_plans
        ),
        "initial_plans_persisted": _initial_plans_are_persisted(
            initial_plans, production_audits
        ),
        "initial_global_signal_allocation_respected": len(signal_counts) == 2
        and all(count <= 8 for count in signal_counts)
        and sum(signal_counts) <= 16,
        "initial_inputs_observed_not_production_persisted": isinstance(
            passive, Mapping
        )
        and passive.get("production_persisted") is False
        and passive.get("source") == "passive benchmark observation",
        "initial_inputs_observed_at_lifecycle_boundary": isinstance(
            passive, Mapping
        )
        and passive.get("boundary") == "ContextResolver.resolve_input"
        and passive.get("producer") == "ConfiguredLifecycleRuntime",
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
        "native_follow_up_policy_frozen": isinstance(controls, Mapping)
        and controls.get("native_follow_up_enabled") is True
        and controls.get("native_follow_up_max_observed_signals_per_pass") == 4
        and controls.get("native_follow_up_max_inference_attempts") == 1
        and controls.get("native_follow_up_strategy") == "deterministic",
        "native_coordinator_budget_16": isinstance(controls, Mapping)
        and controls.get("native_coordinator_max_query_signals") == 16,
        "projection_v3": isinstance(controls, Mapping)
        and controls.get("projection_version") == "3",
        "projection_fingerprint_frozen": isinstance(controls, Mapping)
        and controls.get("projection_fingerprint")
        == FROZEN_PROJECTION_FINGERPRINT,
        "providers_preserved": isinstance(controls, Mapping)
        and controls.get("configured_providers") == FROZEN_PROVIDERS,
        "configured_provider_policy_frozen": (
            provider_composition["configured_provider_policy"] == FROZEN_PROVIDERS
        ),
        "actual_provider_ids_considered_authorized": not provider_composition[
            "unauthorized_provider_ids_considered"
        ],
        "actual_provider_calls_authorized": not provider_composition[
            "unauthorized_provider_calls"
        ],
        "request_global_provider_budget_80": isinstance(controls, Mapping)
        and controls.get("max_candidates_per_provider") == 80
        and controls.get("max_candidates_per_provider_semantics")
        == "request-global cumulative per-provider admission limit",
        "request_global_budget_100": isinstance(controls, Mapping)
        and controls.get("max_candidates") == 100
        and controls.get("max_candidates_semantics")
        == "request-global candidate admission limit",
        "production_candidate_budget_is_request_global": (
            resolution_budget.get("candidate_limit") == 100
            and int(str(resolution_budget.get("candidates_admitted", 101))) <= 100
            and isinstance(
                resolution_budget.get("candidates_by_provider", {}), Mapping
            )
            and all(
                int(str(value)) <= 80
                for value in resolution_budget.get(
                    "candidates_by_provider", {}
                ).values()
            )
        ),
        "no_inference_configured": isinstance(controls, Mapping)
        and controls.get("inference_configured") is False,
        "no_inference_attempted": isinstance(follow_up_outcomes, list)
        and all(
            not bool(item.get("inference_attempted"))
            for item in follow_up_outcomes
            if isinstance(item, Mapping)
        )
        and follow_up_budget.get("inference_attempts_used") == 0,
        "executor_not_called": isinstance(final_state, Mapping)
        and final_state.get("executor_calls") == 0,
        "execution_envelope_absent": isinstance(final_state, Mapping)
        and final_state.get("execution_envelope_produced") is False,
        "execution_result_absent": isinstance(final_state, Mapping)
        and final_state.get("execution_result_produced") is False,
        "execution_and_governance_events_absent": isinstance(
            final_state, Mapping
        )
        and final_state.get("execution_recorded_events") == 0
        and final_state.get("forbidden_lifecycle_events") == [],
        "context_stop_matches_need_outcome": (
            isinstance(stage_instances, list)
            and len(stage_instances) == 1
            and isinstance(stage_instances[0], Mapping)
            and stage_instances[0].get("status") == "blocked"
            and (
                (
                    required_resolved
                    and isinstance(context_view, Mapping)
                    and "required_binding_unavailable" in stage_block_reasons
                )
                or (not required_resolved and context_view is None)
            )
        ),
    }
    valid_harness = all(validity.values())
    runtime_execution_keys = (
        "executor_not_called",
        "execution_envelope_absent",
        "execution_result_absent",
        "execution_and_governance_events_absent",
        "context_stop_matches_need_outcome",
    )
    native_runtime_execution_valid = all(
        validity[key] for key in runtime_execution_keys
    )
    candidates_by_provider = resolution_budget.get("candidates_by_provider", {})
    candidates_by_provider = (
        candidates_by_provider
        if isinstance(candidates_by_provider, Mapping)
        else {}
    )
    unauthorized_budget_consumed = any(
        provider not in FROZEN_PROVIDERS and _is_positive_int(count)
        for provider, count in candidates_by_provider.items()
    )
    authorized_starved = any(
        item["provider"] in FROZEN_PROVIDERS
        and item["reason"] == "global_budget_exhausted"
        for item in provider_composition["actual_provider_skips"]
    )
    provider_policy_bypass = bool(
        provider_composition["unauthorized_provider_ids_considered"]
    )
    invalid_reason = (
        "provider-policy bypass / budget starvation"
        if provider_policy_bypass
        and unauthorized_budget_consumed
        and authorized_starved
        else "controlled measurement invariant failure"
    )

    implementation_allowed = {
        str(item) for item in satisfying.get("implementation", [])
    }
    tests_allowed = {str(item) for item in satisfying.get("tests", [])}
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
        "benchmark": f"{BENCHMARK_ID}-native-context-resolution-v2",
        "classification": (
            "valid" if valid_harness else "E / invalid controlled measurement"
        ),
        "verdict": {
            "native_runtime_execution": (
                "valid" if native_runtime_execution_valid else "invalid"
            ),
            "controlled_arm_a_b_measurement": (
                "valid" if valid_harness else "invalid"
            ),
            "reason": "none" if valid_harness else invalid_reason,
        },
        "provider_composition": provider_composition,
        "validity": validity,
        "metrics": {
            "historical_arm_a": (
                {
                    "historical_recall_at_80": "1/3",
                    "final_gt_recovery": "1/3",
                    "false_coverage": 1,
                }
                if BENCHMARK_ID == "006"
                else None
            ),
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
