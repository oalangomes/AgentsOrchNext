"""Deterministic evaluator-only metrics for bounded ContextView quality."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).with_name("context-evaluation.schema.json")


class ContextEvaluationError(ValueError):
    """Raised when context-evaluation evidence cannot be built or validated."""


def _schema() -> dict[str, Any]:
    try:
        payload = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContextEvaluationError("unable to load context evaluation schema") from exc
    if not isinstance(payload, dict):
        raise ContextEvaluationError("context evaluation schema must be a JSON object")
    return payload


def validate_context_evaluation(payload: Mapping[str, Any]) -> None:
    """Validate a completed ContextEvaluationEvidence artifact."""
    validator = Draft202012Validator(_schema())
    errors = sorted(validator.iter_errors(dict(payload)), key=lambda error: list(error.absolute_path))
    if errors:
        detail = "; ".join(error.message for error in errors[:5])
        raise ContextEvaluationError(f"context evaluation schema validation failed: {detail}")


def _canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _evaluation_identity(payload_without_identity: Mapping[str, Any]) -> str:
    return f"sha256:{hashlib.sha256(_canonical_bytes(payload_without_identity)).hexdigest()}"


def _mean(values: Sequence[float | None]) -> float | None:
    concrete = [value for value in values if value is not None]
    if not concrete:
        return None
    return sum(concrete) / len(concrete)


def _ratio(numerator: float, denominator: float) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def _item_weight(item: Mapping[str, Any], measurement_mode: str) -> float:
    if measurement_mode == "item_weighted_approximation":
        return 1.0
    token_count = item.get("token_count")
    if not isinstance(token_count, int) or isinstance(token_count, bool) or token_count < 0:
        raise ContextEvaluationError(
            "token_weighted evaluation requires non-negative integer token_count for every context item"
        )
    return float(token_count)


def _matched_evidence_ids(
    required_group: Mapping[str, Any], context_evidence_ids: set[str]
) -> list[str]:
    alternatives = required_group.get("alternatives")
    if not isinstance(alternatives, list) or not alternatives:
        raise ContextEvaluationError("required evidence group must contain at least one alternative")

    declared: list[str] = []
    for alternative in alternatives:
        if not isinstance(alternative, Mapping):
            raise ContextEvaluationError("required evidence alternative must be an object")
        evidence_id = alternative.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise ContextEvaluationError("required evidence alternative must define evidence_id")
        declared.append(evidence_id)

    return sorted(set(declared).intersection(context_evidence_ids))


def _evaluate_need(raw_need: Mapping[str, Any], measurement_mode: str) -> dict[str, Any]:
    need_id = raw_need.get("need_id")
    if not isinstance(need_id, str) or not need_id:
        raise ContextEvaluationError("need evaluation requires non-empty need_id")

    system_status = raw_need.get("system_status")
    if system_status not in {"covered", "unresolved", "unknown"}:
        raise ContextEvaluationError(f"need {need_id!r} has invalid system_status")

    raw_items = raw_need.get("context_items")
    if not isinstance(raw_items, list):
        raise ContextEvaluationError(f"need {need_id!r} context_items must be a list")

    context_items: list[dict[str, Any]] = []
    context_evidence_ids: set[str] = set()
    total_weight = 0.0
    useful_weight = 0.0
    irrelevant_weight = 0.0
    duplicate_weight = 0.0

    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            raise ContextEvaluationError(f"need {need_id!r} contains a non-object context item")
        item = dict(raw_item)
        evidence_id = item.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise ContextEvaluationError(f"need {need_id!r} context item lacks evidence_id")
        classification = item.get("classification")
        if classification not in {"required", "supporting", "irrelevant", "unclassified"}:
            raise ContextEvaluationError(
                f"need {need_id!r} context item {evidence_id!r} has invalid classification"
            )
        duplicate = item.get("duplicate", False)
        if not isinstance(duplicate, bool):
            raise ContextEvaluationError(
                f"need {need_id!r} context item {evidence_id!r} duplicate must be boolean"
            )
        item["duplicate"] = duplicate
        item.setdefault("equivalence_group", None)
        item.setdefault("token_count", None)

        weight = _item_weight(item, measurement_mode)
        total_weight += weight
        if classification in {"required", "supporting"} and not duplicate:
            useful_weight += weight
        if classification == "irrelevant":
            irrelevant_weight += weight
        if duplicate:
            duplicate_weight += weight

        context_evidence_ids.add(evidence_id)
        context_items.append(item)

    raw_groups = raw_need.get("required_evidence_groups")
    if not isinstance(raw_groups, list) or not raw_groups:
        raise ContextEvaluationError(
            f"need {need_id!r} must contain at least one required evidence group"
        )

    required_groups: list[dict[str, Any]] = []
    covered_groups = 0
    for raw_group in raw_groups:
        if not isinstance(raw_group, Mapping):
            raise ContextEvaluationError(f"need {need_id!r} required evidence group must be an object")
        group = dict(raw_group)
        group_id = group.get("group_id")
        if not isinstance(group_id, str) or not group_id:
            raise ContextEvaluationError(f"need {need_id!r} required evidence group lacks group_id")
        matched = _matched_evidence_ids(group, context_evidence_ids)
        covered = bool(matched)
        if covered:
            covered_groups += 1
        group["matched_evidence_ids"] = matched
        group["covered"] = covered
        required_groups.append(group)

    required_coverage = covered_groups / len(required_groups)
    false_coverage = system_status == "covered" and required_coverage < 1.0
    unresolved = system_status == "unresolved"

    stage_attribution = raw_need.get("stage_attribution")
    if not isinstance(stage_attribution, Mapping):
        stage_attribution = {"stage": "unknown", "reason": None}
    else:
        stage_attribution = dict(stage_attribution)
        stage_attribution.setdefault("reason", None)

    metrics = {
        "required_evidence_coverage": required_coverage,
        "useful_context_yield": _ratio(useful_weight, total_weight),
        "irrelevant_context_ratio": _ratio(irrelevant_weight, total_weight),
        "duplicate_context_ratio": _ratio(duplicate_weight, total_weight),
        "false_coverage": false_coverage,
        "unresolved": unresolved,
    }

    return {
        "need_id": need_id,
        "system_status": system_status,
        "required_evidence_groups": required_groups,
        "context_items": context_items,
        "metrics": metrics,
        "stage_attribution": stage_attribution,
    }


def _aggregate(needs: Sequence[Mapping[str, Any]], measurement_mode: str) -> dict[str, Any]:
    if not needs:
        raise ContextEvaluationError("context evaluation requires at least one need")

    macro = {
        "required_evidence_coverage": _mean(
            [float(need["metrics"]["required_evidence_coverage"]) for need in needs]
        ),
        "useful_context_yield": _mean(
            [need["metrics"]["useful_context_yield"] for need in needs]
        ),
        "irrelevant_context_ratio": _mean(
            [need["metrics"]["irrelevant_context_ratio"] for need in needs]
        ),
        "duplicate_context_ratio": _mean(
            [need["metrics"]["duplicate_context_ratio"] for need in needs]
        ),
        "false_coverage_rate": _ratio(
            sum(1 for need in needs if need["metrics"]["false_coverage"]),
            sum(1 for need in needs if need["system_status"] == "covered"),
        ),
        "unresolved_need_rate": sum(1 for need in needs if need["metrics"]["unresolved"])
        / len(needs),
    }

    total_groups = 0
    covered_groups = 0
    total_weight = 0.0
    useful_weight = 0.0
    irrelevant_weight = 0.0
    duplicate_weight = 0.0

    for need in needs:
        groups = need["required_evidence_groups"]
        total_groups += len(groups)
        covered_groups += sum(1 for group in groups if group["covered"])
        for item in need["context_items"]:
            weight = _item_weight(item, measurement_mode)
            total_weight += weight
            classification = item["classification"]
            duplicate = item.get("duplicate", False)
            if classification in {"required", "supporting"} and not duplicate:
                useful_weight += weight
            if classification == "irrelevant":
                irrelevant_weight += weight
            if duplicate:
                duplicate_weight += weight

    micro = {
        "required_evidence_coverage": covered_groups / total_groups,
        "useful_context_yield": _ratio(useful_weight, total_weight),
        "irrelevant_context_ratio": _ratio(irrelevant_weight, total_weight),
        "duplicate_context_ratio": _ratio(duplicate_weight, total_weight),
        "false_coverage_rate": _ratio(
            sum(1 for need in needs if need["metrics"]["false_coverage"]),
            sum(1 for need in needs if need["system_status"] == "covered"),
        ),
        "unresolved_need_rate": sum(1 for need in needs if need["metrics"]["unresolved"])
        / len(needs),
    }

    return {"macro": macro, "micro": micro}


def build_context_evaluation(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Build and validate deterministic evaluator-only context-quality evidence.

    Input is expected to contain frozen evaluator annotations and observed ContextView
    items. This function does not call product runtime components and must never be
    used to influence retrieval, resolution or projection behavior.
    """
    source = deepcopy(dict(raw))
    evaluator = source.get("evaluator")
    if not isinstance(evaluator, Mapping):
        raise ContextEvaluationError("context evaluation requires evaluator metadata")
    measurement_mode = evaluator.get("measurement_mode")
    if measurement_mode not in {"token_weighted", "item_weighted_approximation"}:
        raise ContextEvaluationError("unsupported context evaluation measurement_mode")

    raw_needs = source.get("needs")
    if not isinstance(raw_needs, list) or not raw_needs:
        raise ContextEvaluationError("context evaluation requires at least one need")
    needs = [_evaluate_need(need, str(measurement_mode)) for need in raw_needs]

    artifact: dict[str, Any] = {
        "schema_version": 1,
        "kind": "ContextEvaluationEvidence",
        "benchmark_id": source.get("benchmark_id"),
        "scenario_id": source.get("scenario_id"),
        "source_execution": source.get("source_execution"),
        "evaluator": dict(evaluator),
        "controls": source.get("controls"),
        "needs": needs,
        "aggregate": _aggregate(needs, str(measurement_mode)),
        "comparability": source.get(
            "comparability", {"status": "insufficient_evidence", "reasons": []}
        ),
    }
    if "operational" in source:
        artifact["operational"] = source["operational"]
    if "instrumentation_gaps" in source:
        artifact["instrumentation_gaps"] = source["instrumentation_gaps"]

    identity_material = dict(artifact)
    artifact["evaluation_identity"] = _evaluation_identity(identity_material)
    validate_context_evaluation(artifact)
    return artifact
