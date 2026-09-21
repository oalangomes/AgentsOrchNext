"""Evaluator-only SAP Commerce Ground Truth adaptation for ADR 0034."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from benchmarks.evaluation.core import ContextEvaluationError, build_context_evaluation
from benchmarks.sap_commerce_retrieval.ground_truth import (
    annotation_fingerprint,
    compile_evaluator_annotations,
)


ADAPTER_VERSION = "sap-candidate-selector-evaluator-v1"


def _mapping(value: object, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ContextEvaluationError(f"{field} must be an object")
    return value


def _scenario(
    ground_truth: Mapping[str, Any], scenario_id: str
) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    annotations = compile_evaluator_annotations(ground_truth)
    scenarios = _mapping(annotations.get("scenarios"), "annotations.scenarios")
    scenario = _mapping(scenarios.get(scenario_id), f"scenario {scenario_id}")
    return annotations, scenario


def _resolution_report(execution: Mapping[str, Any]) -> Mapping[str, Any]:
    audits = _mapping(execution.get("production_audits"), "production_audits")
    resolution = _mapping(audits.get("context_resolution"), "context_resolution")
    return _mapping(resolution.get("report"), "context_resolution.report")


def _candidate_rows(report: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}

    def observe(value: object) -> None:
        if not isinstance(value, Mapping):
            return
        candidate_id = value.get("id", value.get("candidate_id"))
        if not isinstance(candidate_id, str) or not candidate_id:
            return
        current = rows.get(candidate_id, {})
        merged = {**current, **{str(key): item for key, item in value.items()}}
        if not merged.get("content") and current.get("content"):
            merged["content"] = current["content"]
        rows[candidate_id] = merged

    for key in ("candidates", "selected"):
        values = report.get(key, [])
        if isinstance(values, list):
            for value in values:
                observe(value)
    providers = report.get("providers", [])
    if isinstance(providers, list):
        for provider in providers:
            if not isinstance(provider, Mapping):
                continue
            values = provider.get("candidates", [])
            if isinstance(values, list):
                for value in values:
                    observe(value)
    need_resolution = report.get("need_resolution")
    if isinstance(need_resolution, Mapping):
        values = need_resolution.get("candidate_need_evaluations", [])
        if isinstance(values, list):
            for value in values:
                observe(value)
    return rows


def _source_matches(actual: object, expected: str) -> bool:
    if not isinstance(actual, str) or not actual:
        return False
    normalized = actual.replace("\\", "/").rstrip("/")
    expected_normalized = expected.replace("\\", "/").lstrip("/")
    return normalized == expected_normalized or normalized.endswith(
        "/" + expected_normalized
    )


def _candidate_matches_selector(
    candidate: Mapping[str, Any], alternative: Mapping[str, Any]
) -> bool:
    source = candidate.get("source", candidate.get("source_ref"))
    if not _source_matches(source, str(alternative.get("source", ""))):
        return False
    content = candidate.get("content")
    if not isinstance(content, str):
        return False
    anchors = alternative.get("anchors")
    if not isinstance(anchors, list) or not anchors:
        return False
    return all(isinstance(anchor, str) and anchor in content for anchor in anchors)


def _selector_identity(requirement_id: str, alternative: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        {
            "requirement_id": requirement_id,
            "source": alternative.get("source"),
            "anchors": alternative.get("anchors"),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sapgt:" + hashlib.sha256(encoded).hexdigest()


def _required_groups(
    scenario: Mapping[str, Any],
    candidates: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, ...]]]:
    raw_requirements = scenario.get("evidence_requirements")
    if not isinstance(raw_requirements, list):
        raise ContextEvaluationError("scenario lacks EvidenceRequirements")
    groups: list[dict[str, Any]] = []
    matches_by_requirement: dict[str, tuple[str, ...]] = {}
    for raw in raw_requirements:
        requirement = _mapping(raw, "evidence requirement")
        if requirement.get("required") is not True:
            continue
        requirement_id = str(requirement.get("requirement_id", ""))
        alternatives = requirement.get("alternatives")
        if not requirement_id or not isinstance(alternatives, list) or not alternatives:
            raise ContextEvaluationError("required evaluator selector is invalid")

        matched_ids = sorted(
            candidate_id
            for candidate_id, candidate in candidates.items()
            if any(
                isinstance(alternative, Mapping)
                and _candidate_matches_selector(candidate, alternative)
                for alternative in alternatives
            )
        )
        matches_by_requirement[requirement_id] = tuple(matched_ids)
        evidence_alternatives = [
            {"evidence_id": candidate_id, "description": str(requirement["fact"]["description"])}
            for candidate_id in matched_ids
        ]
        if not evidence_alternatives:
            evidence_alternatives = [
                {
                    "evidence_id": _selector_identity(requirement_id, alternative),
                    "description": str(requirement["fact"]["description"]),
                }
                for alternative in alternatives
                if isinstance(alternative, Mapping)
            ]
        groups.append(
            {
                "group_id": requirement_id,
                "alternatives": evidence_alternatives,
            }
        )
    if not groups:
        raise ContextEvaluationError("scenario has no required EvidenceRequirements")
    return groups, matches_by_requirement


def _provider_order(
    report: Mapping[str, Any],
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    ordered: list[str] = []
    telemetry: dict[str, dict[str, Any]] = {}
    providers = report.get("providers")
    if not isinstance(providers, list):
        return ordered, telemetry
    for provider_ordinal, provider in enumerate(providers):
        if not isinstance(provider, Mapping):
            continue
        metadata = provider.get("metadata")
        if not isinstance(metadata, Mapping):
            continue
        raw_order = metadata.get("candidate_order_before_cutoff")
        if not isinstance(raw_order, list):
            continue
        for row in raw_order:
            if not isinstance(row, Mapping):
                continue
            candidate_id = row.get("id")
            if not isinstance(candidate_id, str) or not candidate_id:
                continue
            if candidate_id not in ordered:
                ordered.append(candidate_id)
            rank = row.get("fused_rank", row.get("pre_cutoff_rank"))
            prior = telemetry.get(candidate_id)
            if (
                prior is None
                or (
                    isinstance(rank, int)
                    and isinstance(prior.get("rank"), int)
                    and rank < prior["rank"]
                )
            ):
                telemetry[candidate_id] = {
                    "provider_ordinal": provider_ordinal,
                    "rank": rank,
                    "lexical_rank": row.get("lexical_rank"),
                    "dense_rank": row.get("dense_rank"),
                    "rrf_score": row.get("rrf_score"),
                    "rrf_lexical_contribution": row.get("rrf_lexical_contribution"),
                    "rrf_dense_contribution": row.get("rrf_dense_contribution"),
                }
    return ordered, telemetry


def _selected_and_satisfying(
    report: Mapping[str, Any], need_id: str
) -> tuple[list[str] | None, list[str] | None]:
    selected_rows = report.get("selected")
    need_resolution = report.get("need_resolution")
    if not isinstance(need_resolution, Mapping):
        return None, None

    selected: list[str] | None = None
    associations = need_resolution.get("candidate_need_associations")
    if isinstance(selected_rows, list) and isinstance(associations, list):
        selected_ids = {
            str(row.get("id"))
            for row in selected_rows
            if isinstance(row, Mapping) and isinstance(row.get("id"), str)
        }
        selected = sorted(
            {
                str(row["candidate_id"])
                for row in associations
                if isinstance(row, Mapping)
                and row.get("context_need_ref") == need_id
                and isinstance(row.get("candidate_id"), str)
                and row.get("candidate_id") in selected_ids
            }
        )

    satisfying: list[str] | None = None
    evaluations = need_resolution.get("candidate_need_evaluations")
    if isinstance(evaluations, list):
        satisfying = sorted(
            {
                str(row["candidate_id"])
                for row in evaluations
                if isinstance(row, Mapping)
                and row.get("requirement_id") == need_id
                and row.get("satisfied") is True
                and isinstance(row.get("candidate_id"), str)
            }
        )
    return selected, satisfying


def _projection_tokens(view: Mapping[str, Any] | None) -> dict[str, int]:
    if view is None:
        return {}
    projection = view.get("projection")
    if not isinstance(projection, Mapping):
        return {}
    actions = projection.get("actions")
    if not isinstance(actions, list):
        return {}
    values: dict[str, int] = {}
    for action in actions:
        if not isinstance(action, Mapping):
            continue
        item_id = action.get("item_id")
        tokens = action.get("tokens")
        if (
            isinstance(item_id, str)
            and isinstance(tokens, int)
            and not isinstance(tokens, bool)
            and tokens >= 0
        ):
            values[item_id] = tokens
    return values


def _context_items(
    view: Mapping[str, Any] | None,
    matched_candidate_ids: set[str],
) -> tuple[list[dict[str, Any]], str, list[str]]:
    if view is None:
        return [], "token_weighted", []
    refs = view.get("evidence_refs")
    if not isinstance(refs, list):
        raise ContextEvaluationError("ContextView evidence_refs must be a list")
    token_by_ref = _projection_tokens(view)
    missing = [ref for ref in refs if isinstance(ref, str) and ref not in token_by_ref]
    mode = "token_weighted" if not missing else "item_weighted_approximation"
    items: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, str) or not ref:
            raise ContextEvaluationError("ContextView evidence ref is invalid")
        items.append(
            {
                "evidence_id": ref,
                "classification": "required" if ref in matched_candidate_ids else "unclassified",
                "token_count": token_by_ref.get(ref) if mode == "token_weighted" else None,
                "equivalence_group": None,
            }
        )
    gaps = (
        []
        if not missing
        else ["ContextView item token accounting unavailable for: " + ", ".join(sorted(missing))]
    )
    return items, mode, gaps


def _system_status(status: object) -> str:
    if status == "satisfied":
        return "covered"
    if status in {"pending", "partially_satisfied", "unresolved"}:
        return "unresolved"
    return "unknown"


def _projection_status(
    view: Mapping[str, Any] | None,
    need: Mapping[str, Any],
    final_state: Mapping[str, Any],
) -> tuple[str, list[str]]:
    if view is not None:
        return "completed", []
    reasons = final_state.get("stage_block_reasons", [])
    if isinstance(reasons, list) and "projection_coverage_lost" in reasons:
        return "completed_required_coverage_lost", [str(need.get("id", ""))]
    if need.get("status") != "satisfied":
        return "not_attempted_required_need_unresolved", [str(need.get("id", ""))]
    return "unknown", []


def _acquisition_metrics(
    groups: list[dict[str, Any]],
    matches_by_requirement: Mapping[str, tuple[str, ...]],
    telemetry: Mapping[str, Mapping[str, Any]],
    *,
    candidate_budget: int,
) -> dict[str, Any]:
    diagnostics: list[dict[str, Any]] = []
    reciprocal: list[float] = []
    observed_ranks: list[int] = []
    for group in groups:
        requirement_id = str(group["group_id"])
        matched = matches_by_requirement.get(requirement_id, ())
        ranked = [
            (candidate_id, telemetry[candidate_id])
            for candidate_id in matched
            if candidate_id in telemetry and isinstance(telemetry[candidate_id].get("rank"), int)
        ]
        ranked.sort(key=lambda item: int(item[1]["rank"]))
        best_id = ranked[0][0] if ranked else None
        best = ranked[0][1] if ranked else None
        rank = int(best["rank"]) if best is not None else None
        if rank is not None:
            reciprocal.append(1.0 / rank)
            observed_ranks.append(rank)
        else:
            reciprocal.append(0.0)
        diagnostics.append(
            {
                "requirement_id": requirement_id,
                "matched_candidate_ids": list(matched),
                "best_candidate_id": best_id,
                "final_rrf_rank": rank,
                "lexical_rank": None if best is None else best.get("lexical_rank"),
                "dense_rank": None if best is None else best.get("dense_rank"),
                "rrf_score": None if best is None else best.get("rrf_score"),
                "rrf_lexical_contribution": (
                    None if best is None else best.get("rrf_lexical_contribution")
                ),
                "rrf_dense_contribution": (
                    None if best is None else best.get("rrf_dense_contribution")
                ),
            }
        )
    count = len(groups)
    def recall_at(k: int) -> float:
        return sum(
            1
            for item in diagnostics
            if isinstance(item["final_rrf_rank"], int) and item["final_rrf_rank"] <= k
        ) / count

    channels = {
        "lexical_only": 0,
        "dense_only": 0,
        "both": 0,
        "missing": 0,
    }
    for item in diagnostics:
        lexical = isinstance(item["lexical_rank"], int)
        dense = isinstance(item["dense_rank"], int)
        key = "both" if lexical and dense else "lexical_only" if lexical else "dense_only" if dense else "missing"
        channels[key] += 1

    return {
        "requirement_recall": {
            "at_5": recall_at(5),
            "at_10": recall_at(10),
            "at_20": recall_at(20),
            "at_k": recall_at(candidate_budget),
            "k": candidate_budget,
        },
        "mrr": sum(reciprocal) / count,
        "mean_required_evidence_rank": (
            sum(observed_ranks) / len(observed_ranks) if observed_ranks else None
        ),
        "worst_required_evidence_rank": max(observed_ranks) if observed_ranks else None,
        "missing_required_evidence": count - len(observed_ranks),
        "channel_contribution": channels,
        "requirements": diagnostics,
    }


def build_sap_context_evaluation(
    *,
    execution: Mapping[str, Any],
    ground_truth: Mapping[str, Any],
    scenario_id: str,
    source_execution: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    annotations, scenario = _scenario(ground_truth, scenario_id)
    report = _resolution_report(execution)
    candidates = _candidate_rows(report)
    groups, matches_by_requirement = _required_groups(scenario, candidates)
    ordered, telemetry = _provider_order(report)

    final_state = _mapping(execution.get("final_state"), "final_state")
    needs = final_state.get("context_needs")
    if not isinstance(needs, list) or len(needs) != 1 or not isinstance(needs[0], Mapping):
        raise ContextEvaluationError("development smoke requires exactly one ContextNeed")
    need = needs[0]
    need_id = str(need.get("id", ""))
    if not need_id:
        raise ContextEvaluationError("ContextNeed lacks id")
    selected, satisfying = _selected_and_satisfying(report, need_id)
    raw_view = final_state.get("context_view")
    view = raw_view if isinstance(raw_view, Mapping) else None
    matched_ids = {
        candidate_id
        for ids in matches_by_requirement.values()
        for candidate_id in ids
    }
    context_items, measurement_mode, gaps = _context_items(view, matched_ids)
    projection_status, blockers = _projection_status(view, need, final_state)

    controls = _mapping(execution.get("arm_controls"), "arm_controls")
    candidate_budget = controls.get("candidate_budget")
    context_budget = controls.get("context_budget")
    if not isinstance(candidate_budget, int) or not isinstance(context_budget, int):
        raise ContextEvaluationError("arm controls lack benchmark budgets")

    raw = {
        "benchmark_id": "sap-commerce-retrieval-v1",
        "scenario_id": scenario_id,
        "source_execution": {
            **dict(source_execution or {}),
            "repository_sha": _mapping(execution.get("identity"), "identity").get(
                "agentsorch_commit"
            ),
        },
        "evaluator": {
            "annotation_version": str(annotations.get("semantics")),
            "annotation_fingerprint": annotation_fingerprint(annotations),
            "measurement_mode": measurement_mode,
            "implementation_version": ADAPTER_VERSION,
        },
        "controls": {
            "corpus": {
                "id": scenario_id,
                "repository": controls.get("corpus_repository"),
                "revision": controls.get("corpus_revision"),
                "checksum": controls.get("source_corpus_checksum"),
            },
            "acquisition_budget": {
                "candidate_count": candidate_budget,
                "provider_count": 1,
            },
            "context_budget": {"unit": "tokens", "limit": context_budget},
            "projection_fingerprint": controls.get("projection_fingerprint"),
            "treatment_identity": controls.get("indexing_fingerprint"),
            "runtime_config_fingerprint": controls.get("runtime_config_fingerprint"),
        },
        "needs": [
            {
                "need_id": need_id,
                "system_status": _system_status(need.get("status")),
                "required_evidence_groups": groups,
                "context_items": context_items,
                "stage_observation": {
                    "acquired_evidence_ids": ordered,
                    "ranked_evidence_ids": ordered,
                    "selected_evidence_ids": selected,
                    "satisfying_evidence_ids": satisfying,
                    "executor_status": (
                        "not_evaluated"
                        if final_state.get("executor_calls") == 0
                        and not final_state.get("execution_results")
                        else "unknown"
                    ),
                    "projection_status": projection_status,
                    "projection_blocker_need_ids": blockers,
                },
            }
        ],
        "comparability": {
            "status": "insufficient_evidence",
            "reasons": ["single arm evaluation; paired controls are compared separately"],
        },
        "instrumentation_gaps": gaps
        + ([] if selected is not None else [f"{need_id}: Resolver selection evidence unavailable"])
        + ([] if satisfying is not None else [f"{need_id}: satisfaction evidence unavailable"]),
    }
    artifact = build_context_evaluation(raw)
    artifact["acquisition"] = _acquisition_metrics(
        groups,
        matches_by_requirement,
        telemetry,
        candidate_budget=candidate_budget,
    )
    artifact["selector_resolution"] = {
        key: list(value) for key, value in sorted(matches_by_requirement.items())
    }
    return artifact
