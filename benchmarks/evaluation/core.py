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
    errors = sorted(
        validator.iter_errors(dict(payload)),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        detail = "; ".join(error.message for error in errors[:5])
        raise ContextEvaluationError(
            f"context evaluation schema validation failed: {detail}"
        )


def _canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _evaluation_identity(payload_without_identity: Mapping[str, Any]) -> str:
    digest = hashlib.sha256(_canonical_bytes(payload_without_identity)).hexdigest()
    return f"sha256:{digest}"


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
    if (
        not isinstance(token_count, int)
        or isinstance(token_count, bool)
        or token_count < 0
    ):
        raise ContextEvaluationError(
            "token_weighted evaluation requires non-negative integer token_count "
            "for every context item"
        )
    return float(token_count)


def _declared_evidence_ids(required_group: Mapping[str, Any]) -> set[str]:
    alternatives = required_group.get("alternatives")
    if not isinstance(alternatives, list) or not alternatives:
        raise ContextEvaluationError(
            "required evidence group must contain at least one alternative"
        )

    declared: set[str] = set()
    for alternative in alternatives:
        if not isinstance(alternative, Mapping):
            raise ContextEvaluationError(
                "required evidence alternative must be an object"
            )
        evidence_id = alternative.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise ContextEvaluationError(
                "required evidence alternative must define evidence_id"
            )
        declared.add(evidence_id)
    return declared


def _matched_evidence_ids(
    required_group: Mapping[str, Any], evidence_ids: set[str]
) -> list[str]:
    return sorted(_declared_evidence_ids(required_group).intersection(evidence_ids))


def _normalize_optional_id_set(
    raw: object,
    *,
    field_name: str,
    need_id: str,
) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ContextEvaluationError(
            f"need {need_id!r} stage observation {field_name} must be a list or null"
        )
    normalized: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item:
            raise ContextEvaluationError(
                f"need {need_id!r} stage observation {field_name} contains invalid id"
            )
        normalized.append(item)
    if len(normalized) != len(set(normalized)):
        raise ContextEvaluationError(
            f"need {need_id!r} stage observation {field_name} contains duplicates"
        )
    return sorted(normalized)


def _normalize_stage_observation(
    raw_need: Mapping[str, Any], need_id: str
) -> dict[str, Any]:
    raw = raw_need.get("stage_observation")
    if raw is None:
        return {
            "acquired_evidence_ids": None,
            "ranked_evidence_ids": None,
            "selected_evidence_ids": None,
            "satisfying_evidence_ids": None,
            "executor_status": "not_evaluated",
            "projection_status": "unknown",
            "projection_blocker_need_ids": [],
        }
    if not isinstance(raw, Mapping):
        raise ContextEvaluationError(
            f"need {need_id!r} stage_observation must be an object"
        )

    observation = {
        "acquired_evidence_ids": _normalize_optional_id_set(
            raw.get("acquired_evidence_ids"),
            field_name="acquired_evidence_ids",
            need_id=need_id,
        ),
        "ranked_evidence_ids": _normalize_optional_id_set(
            raw.get("ranked_evidence_ids"),
            field_name="ranked_evidence_ids",
            need_id=need_id,
        ),
        "selected_evidence_ids": _normalize_optional_id_set(
            raw.get("selected_evidence_ids"),
            field_name="selected_evidence_ids",
            need_id=need_id,
        ),
        "satisfying_evidence_ids": _normalize_optional_id_set(
            raw.get("satisfying_evidence_ids"),
            field_name="satisfying_evidence_ids",
            need_id=need_id,
        ),
        "executor_status": raw.get("executor_status", "not_evaluated"),
        "projection_status": raw.get("projection_status", "unknown"),
        "projection_blocker_need_ids": _normalize_optional_id_set(
            raw.get("projection_blocker_need_ids", []),
            field_name="projection_blocker_need_ids",
            need_id=need_id,
        )
        or [],
    }
    if observation["executor_status"] not in {
        "success",
        "failed",
        "not_evaluated",
        "unknown",
    }:
        raise ContextEvaluationError(
            f"need {need_id!r} stage observation has invalid executor_status"
        )
    if observation["projection_status"] not in {
        "completed",
        "completed_required_coverage_lost",
        "not_attempted_required_need_unresolved",
        "unknown",
    }:
        raise ContextEvaluationError(
            f"need {need_id!r} stage observation has invalid projection_status"
        )

    acquired = observation["acquired_evidence_ids"]
    ranked = observation["ranked_evidence_ids"]
    selected = observation["selected_evidence_ids"]
    if acquired is not None and ranked is not None and not set(ranked).issubset(acquired):
        raise ContextEvaluationError(
            f"need {need_id!r} ranked evidence must be a subset of acquired evidence"
        )
    if ranked is not None and selected is not None and not set(selected).issubset(ranked):
        raise ContextEvaluationError(
            f"need {need_id!r} selected evidence must be a subset of ranked evidence"
        )

    # Satisfaction evidence is intentionally not required to be a subset of Resolver
    # selection: lifecycle-owned, human or reusable governed evidence may satisfy a Need
    # without traversing the repository acquisition path measured by this evaluator.
    return observation


def _set_or_none(value: object) -> set[str] | None:
    return set(value) if isinstance(value, list) else None


def _failure_attribution_for_group(
    group: Mapping[str, Any],
    *,
    context_ids: set[str],
    observation: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Attribute a missing ContextView group to the narrowest evidenced boundary.

    Downstream observations take precedence over upstream absence. For example, if
    evidence is explicitly recorded as satisfying the Need but is absent from the
    ContextView, that is a projection/composition loss even if repository selection
    telemetry is incomplete.
    """
    group_id = str(group["group_id"])
    alternatives = _declared_evidence_ids(group)
    if alternatives.intersection(context_ids):
        return None

    acquired = _set_or_none(observation["acquired_evidence_ids"])
    ranked = _set_or_none(observation["ranked_evidence_ids"])
    selected = _set_or_none(observation["selected_evidence_ids"])
    satisfying = _set_or_none(observation["satisfying_evidence_ids"])

    if satisfying is not None and alternatives.intersection(satisfying):
        projection_status = observation["projection_status"]
        if projection_status == "completed":
            return {
                "group_id": group_id,
                "stage": "context_projector",
                "reason": (
                    "acceptable satisfying evidence was absent from the bounded ContextView"
                ),
            }
        if projection_status == "completed_required_coverage_lost":
            return {
                "group_id": group_id,
                "stage": "context_projector",
                "reason": (
                    "ContextView projection completed but post-projection "
                    "RequirementSatisfaction lost required coverage"
                ),
            }
        if projection_status == "not_attempted_required_need_unresolved":
            return {
                "group_id": group_id,
                "stage": "lifecycle_gate",
                "reason": (
                    "ContextView projection was not attempted because another required "
                    "ContextNeed remained unresolved"
                ),
            }
        return {
            "group_id": group_id,
            "stage": "unknown",
            "reason": (
                "acceptable satisfying evidence was observed but ContextView projection "
                "execution could not be established"
            ),
        }

    if selected is not None and alternatives.intersection(selected):
        if satisfying is not None:
            return {
                "group_id": group_id,
                "stage": "satisfaction",
                "reason": (
                    "acceptable selected evidence was not recorded as satisfying evidence"
                ),
            }
        return {
            "group_id": group_id,
            "stage": "unknown",
            "reason": (
                "acceptable evidence was selected but satisfaction evidence was not observed"
            ),
        }

    if ranked is not None and alternatives.intersection(ranked):
        if selected is not None:
            return {
                "group_id": group_id,
                "stage": "resolver_selection",
                "reason": (
                    "acceptable ranked evidence was absent from the observed selected set"
                ),
            }
        return {
            "group_id": group_id,
            "stage": "unknown",
            "reason": (
                "acceptable evidence was ranked but Resolver selection evidence was not observed"
            ),
        }

    if acquired is not None and alternatives.intersection(acquired):
        if ranked is not None:
            return {
                "group_id": group_id,
                "stage": "ranking_fusion",
                "reason": (
                    "acceptable evidence was acquired but absent from the observed ranked set"
                ),
            }
        return {
            "group_id": group_id,
            "stage": "unknown",
            "reason": (
                "acceptable evidence was acquired but ranking/fusion evidence was not observed"
            ),
        }

    if acquired is not None:
        return {
            "group_id": group_id,
            "stage": "acquisition",
            "reason": "no acceptable evidence entered the observed acquired candidate set",
        }

    return {
        "group_id": group_id,
        "stage": "unknown",
        "reason": "available stage observations are insufficient to isolate the loss boundary",
    }


def _evaluate_context_items(
    raw_items: object,
    *,
    need_id: str,
    measurement_mode: str,
) -> tuple[list[dict[str, Any]], set[str], dict[str, float | None]]:
    if not isinstance(raw_items, list):
        raise ContextEvaluationError(f"need {need_id!r} context_items must be a list")

    context_items: list[dict[str, Any]] = []
    context_ids: set[str] = set()
    seen_evidence_ids: set[str] = set()
    seen_equivalence_groups: set[str] = set()
    total_weight = 0.0
    useful_weight = 0.0
    irrelevant_weight = 0.0
    duplicate_weight = 0.0

    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            raise ContextEvaluationError(
                f"need {need_id!r} contains a non-object context item"
            )
        item = dict(raw_item)
        evidence_id = item.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            raise ContextEvaluationError(
                f"need {need_id!r} context item lacks evidence_id"
            )
        classification = item.get("classification")
        if classification not in {
            "required",
            "supporting",
            "irrelevant",
            "unclassified",
        }:
            raise ContextEvaluationError(
                f"need {need_id!r} context item {evidence_id!r} "
                "has invalid classification"
            )

        equivalence_group = item.get("equivalence_group")
        if equivalence_group is not None and (
            not isinstance(equivalence_group, str) or not equivalence_group
        ):
            raise ContextEvaluationError(
                f"need {need_id!r} context item {evidence_id!r} "
                "has invalid equivalence_group"
            )

        duplicate = evidence_id in seen_evidence_ids
        if equivalence_group is not None:
            duplicate = duplicate or equivalence_group in seen_equivalence_groups
        item["duplicate"] = duplicate
        item["equivalence_group"] = equivalence_group
        item.setdefault("token_count", None)

        weight = _item_weight(item, measurement_mode)
        total_weight += weight
        if classification in {"required", "supporting"} and not duplicate:
            useful_weight += weight
        if classification == "irrelevant":
            irrelevant_weight += weight
        if duplicate:
            duplicate_weight += weight

        seen_evidence_ids.add(evidence_id)
        if equivalence_group is not None:
            seen_equivalence_groups.add(equivalence_group)
        context_ids.add(evidence_id)
        context_items.append(item)

    ratios = {
        "useful_context_yield": _ratio(useful_weight, total_weight),
        "irrelevant_context_ratio": _ratio(irrelevant_weight, total_weight),
        "duplicate_context_ratio": _ratio(duplicate_weight, total_weight),
    }
    return context_items, context_ids, ratios


def _evaluate_required_groups(
    raw_groups: object,
    *,
    need_id: str,
    context_ids: set[str],
) -> tuple[list[dict[str, Any]], float]:
    if not isinstance(raw_groups, list) or not raw_groups:
        raise ContextEvaluationError(
            f"need {need_id!r} must contain at least one required evidence group"
        )

    groups: list[dict[str, Any]] = []
    covered = 0
    for raw_group in raw_groups:
        if not isinstance(raw_group, Mapping):
            raise ContextEvaluationError(
                f"need {need_id!r} required evidence group must be an object"
            )
        group = dict(raw_group)
        group_id = group.get("group_id")
        if not isinstance(group_id, str) or not group_id:
            raise ContextEvaluationError(
                f"need {need_id!r} required evidence group lacks group_id"
            )
        matched = _matched_evidence_ids(group, context_ids)
        group["matched_evidence_ids"] = matched
        group["covered"] = bool(matched)
        covered += int(bool(matched))
        groups.append(group)

    return groups, covered / len(groups)


def _evaluate_need(
    raw_need: Mapping[str, Any], measurement_mode: str
) -> tuple[dict[str, Any], list[str]]:
    need_id = raw_need.get("need_id")
    if not isinstance(need_id, str) or not need_id:
        raise ContextEvaluationError("need evaluation requires non-empty need_id")

    system_status = raw_need.get("system_status")
    if system_status not in {"covered", "unresolved", "unknown"}:
        raise ContextEvaluationError(f"need {need_id!r} has invalid system_status")

    context_items, context_ids, context_ratios = _evaluate_context_items(
        raw_need.get("context_items"),
        need_id=need_id,
        measurement_mode=measurement_mode,
    )
    required_groups, required_coverage = _evaluate_required_groups(
        raw_need.get("required_evidence_groups"),
        need_id=need_id,
        context_ids=context_ids,
    )
    observation = _normalize_stage_observation(raw_need, need_id)

    failure_attributions: list[dict[str, Any]] = []
    instrumentation_gaps: list[str] = []
    for group in required_groups:
        attribution = _failure_attribution_for_group(
            group,
            context_ids=context_ids,
            observation=observation,
        )
        if attribution is None:
            continue
        failure_attributions.append(attribution)
        if attribution["stage"] == "unknown":
            instrumentation_gaps.append(
                f"{need_id}: stage attribution unavailable for required group "
                f"{group['group_id']}"
            )

    if required_coverage == 1.0 and observation["executor_status"] == "failed":
        failure_attributions.append(
            {
                "group_id": None,
                "stage": "executor",
                "reason": (
                    "required ContextView evidence was complete but observed "
                    "executor status failed"
                ),
            }
        )

    false_coverage: bool | None
    if system_status != "covered":
        false_coverage = False
    elif observation["projection_status"] != "completed":
        false_coverage = None
    else:
        false_coverage = required_coverage < 1.0

    metrics = {
        "required_evidence_coverage": required_coverage,
        **context_ratios,
        "false_coverage": false_coverage,
        "unresolved": system_status == "unresolved",
    }
    return (
        {
            "need_id": need_id,
            "system_status": system_status,
            "required_evidence_groups": required_groups,
            "context_items": context_items,
            "metrics": metrics,
            "stage_observation": observation,
            "failure_attributions": failure_attributions,
        },
        instrumentation_gaps,
    )


def _aggregate(
    needs: Sequence[Mapping[str, Any]], measurement_mode: str
) -> dict[str, Any]:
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
            sum(1 for need in needs if need["metrics"]["false_coverage"] is True),
            sum(
                1
                for need in needs
                if need["system_status"] == "covered"
                and need["metrics"]["false_coverage"] is not None
            ),
        ),
        "unresolved_need_rate": sum(
            1 for need in needs if need["metrics"]["unresolved"]
        )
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
            sum(1 for need in needs if need["metrics"]["false_coverage"] is True),
            sum(
                1
                for need in needs
                if need["system_status"] == "covered"
                and need["metrics"]["false_coverage"] is not None
            ),
        ),
        "unresolved_need_rate": sum(
            1 for need in needs if need["metrics"]["unresolved"]
        )
        / len(needs),
    }
    return {"macro": macro, "micro": micro}


def build_context_evaluation(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Build deterministic evaluator-only context-quality evidence.

    Inputs are frozen evaluator annotations plus observations emitted by the
    governed runtime/benchmark. This function performs no retrieval, resolution,
    satisfaction or ContextView mutation and must never influence runtime behavior.
    """
    source = deepcopy(dict(raw))
    evaluator = source.get("evaluator")
    if not isinstance(evaluator, Mapping):
        raise ContextEvaluationError(
            "context evaluation requires evaluator metadata"
        )
    measurement_mode = evaluator.get("measurement_mode")
    if measurement_mode not in {"token_weighted", "item_weighted_approximation"}:
        raise ContextEvaluationError(
            "unsupported context evaluation measurement_mode"
        )

    raw_needs = source.get("needs")
    if not isinstance(raw_needs, list) or not raw_needs:
        raise ContextEvaluationError(
            "context evaluation requires at least one need"
        )

    needs: list[dict[str, Any]] = []
    derived_gaps: list[str] = []
    for raw_need in raw_needs:
        if not isinstance(raw_need, Mapping):
            raise ContextEvaluationError("need evaluation must be an object")
        need, gaps = _evaluate_need(raw_need, str(measurement_mode))
        needs.append(need)
        derived_gaps.extend(gaps)

    raw_gaps = source.get("instrumentation_gaps", [])
    if not isinstance(raw_gaps, list) or any(
        not isinstance(gap, str) or not gap for gap in raw_gaps
    ):
        raise ContextEvaluationError(
            "instrumentation_gaps must contain non-empty strings"
        )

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
            "comparability",
            {"status": "insufficient_evidence", "reasons": []},
        ),
        "instrumentation_gaps": sorted(set(raw_gaps).union(derived_gaps)),
    }
    if "operational" in source:
        artifact["operational"] = source["operational"]

    identity_material = dict(artifact)
    artifact["evaluation_identity"] = _evaluation_identity(identity_material)
    validate_context_evaluation(artifact)
    return artifact
