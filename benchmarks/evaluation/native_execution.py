"""Adapt persisted native context-resolution evidence into evaluator-only metrics.

The adapter runs only after product execution. Frozen evaluator annotations never
participate in query planning, retrieval, resolution, satisfaction, projection,
or executor behavior.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from benchmarks.evaluation.core import ContextEvaluationError, build_context_evaluation

ADAPTER_VERSION = "native-context-evaluation-v2"
ANNOTATION_SEMANTICS_VERSION = "need-role-any-of-v1"


def _mapping(value: object, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ContextEvaluationError(f"{field} must be an object")
    return value


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContextEvaluationError(f"unable to read JSON evaluator input: {path}") from exc
    if not isinstance(value, dict):
        raise ContextEvaluationError(f"{path} must contain a JSON object")
    return value


def _canonical_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def annotation_fingerprint(annotations: Mapping[str, Any]) -> str:
    """Return the deterministic identity of the frozen evaluator annotations."""

    digest = hashlib.sha256(_canonical_bytes(annotations)).hexdigest()
    return f"sha256:{digest}"


def treatment_identity(retrieval_arm: Mapping[str, Any] | None) -> str | None:
    """Return a deterministic identity for the observed treatment configuration."""

    if retrieval_arm is None:
        return None
    digest = hashlib.sha256(_canonical_bytes(retrieval_arm)).hexdigest()
    return f"sha256:{digest}"


def _scenario_truth(
    annotations: Mapping[str, Any], scenario_id: str
) -> Mapping[str, Any]:
    scenarios = annotations.get("scenarios")
    if isinstance(scenarios, Mapping):
        scenario = scenarios.get(scenario_id)
        if not isinstance(scenario, Mapping):
            raise ContextEvaluationError(
                f"evaluator annotations do not define scenario {scenario_id!r}"
            )
        return scenario
    if scenario_id == "006" and isinstance(annotations.get("satisfying_sources"), Mapping):
        return annotations
    raise ContextEvaluationError(
        f"evaluator annotations do not support scenario {scenario_id!r}"
    )


def _resolution_report(execution: Mapping[str, Any]) -> Mapping[str, Any]:
    audits = _mapping(execution.get("production_audits", {}), "production_audits")
    resolution = _mapping(audits.get("context_resolution", {}), "context_resolution")
    return _mapping(resolution.get("report", {}), "context_resolution.report")


def _final_state(execution: Mapping[str, Any]) -> Mapping[str, Any]:
    return _mapping(execution.get("final_state", {}), "final_state")


def _need_records(execution: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    final_state = _final_state(execution)
    raw = final_state.get("context_needs")
    if not isinstance(raw, list):
        raw = execution.get("context_needs")
    if not isinstance(raw, list) or not raw:
        raise ContextEvaluationError("native execution does not contain ContextNeed evidence")
    needs: list[Mapping[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise ContextEvaluationError("native execution ContextNeed must be an object")
        needs.append(item)
    return needs


def _need_role(need: Mapping[str, Any]) -> str:
    provenance = _mapping(need.get("provenance", {}), "ContextNeed.provenance")
    role = provenance.get("benchmark_role")
    if not isinstance(role, str) or not role:
        raise ContextEvaluationError(
            f"ContextNeed {need.get('id')!r} lacks evaluator-safe benchmark_role"
        )
    return role


def _required_groups(
    scenario: Mapping[str, Any], role: str
) -> list[dict[str, Any]]:
    satisfying = _mapping(scenario.get("satisfying_sources", {}), "satisfying_sources")
    sources = satisfying.get(role)
    if not isinstance(sources, list) or not sources:
        raise ContextEvaluationError(
            f"scenario annotations lack satisfying sources for role {role!r}"
        )
    alternatives: list[dict[str, Any]] = []
    for source in sources:
        if not isinstance(source, str) or not source:
            raise ContextEvaluationError(
                f"scenario satisfying source for role {role!r} must be a string"
            )
        alternatives.append({"evidence_id": source, "description": None})
    return [
        {
            "group_id": f"{role}-satisfying-evidence",
            "alternatives": alternatives,
        }
    ]


def _global_retrieval_sources(
    report: Mapping[str, Any],
) -> tuple[list[str] | None, list[str] | None]:
    """Return global acquisition and admitted/ranked candidate source identities.

    Resolver selection is global and may reuse a candidate discovered for another
    Need. Therefore acquisition/ranking diagnostics must describe the governed
    candidate pool, not pretend each selected candidate came from the same Need's
    provider call.
    """

    providers = report.get("providers")
    if not isinstance(providers, list):
        return None, None
    acquired: set[str] = set()
    ranked: set[str] = set()
    observed = False
    for provider in providers:
        if not isinstance(provider, Mapping):
            continue
        observed = True
        candidates = provider.get("candidates", [])
        if isinstance(candidates, list):
            for candidate in candidates:
                if not isinstance(candidate, Mapping):
                    continue
                source = candidate.get("source", candidate.get("source_ref"))
                if isinstance(source, str) and source:
                    acquired.add(source)
                    ranked.add(source)
        metadata = provider.get("metadata", {})
        if isinstance(metadata, Mapping):
            pre_cutoff = metadata.get("candidate_order_before_cutoff")
            if isinstance(pre_cutoff, list):
                for row in pre_cutoff:
                    if not isinstance(row, Mapping):
                        continue
                    source = row.get("source")
                    if isinstance(source, str) and source:
                        acquired.add(source)
    if not observed:
        return None, None
    return sorted(acquired), sorted(ranked)


def _candidate_source_map(report: Mapping[str, Any]) -> dict[str, str]:
    by_id: dict[str, str] = {}

    def observe(candidate: object) -> None:
        if not isinstance(candidate, Mapping):
            return
        candidate_id = candidate.get("id", candidate.get("candidate_id"))
        source = candidate.get("source", candidate.get("source_ref"))
        if (
            isinstance(candidate_id, str)
            and candidate_id
            and isinstance(source, str)
            and source
        ):
            by_id[candidate_id] = source

    candidates = report.get("candidates", [])
    if isinstance(candidates, list):
        for candidate in candidates:
            observe(candidate)
    selected = report.get("selected", [])
    if isinstance(selected, list):
        for candidate in selected:
            observe(candidate)
    providers = report.get("providers", [])
    if isinstance(providers, list):
        for provider in providers:
            if not isinstance(provider, Mapping):
                continue
            provider_candidates = provider.get("candidates", [])
            if isinstance(provider_candidates, list):
                for candidate in provider_candidates:
                    observe(candidate)
    need_resolution = report.get("need_resolution", {})
    if isinstance(need_resolution, Mapping):
        evaluations = need_resolution.get("candidate_need_evaluations", [])
        if isinstance(evaluations, list):
            for row in evaluations:
                observe(row)
    return by_id


def _resolver_need_observation(
    report: Mapping[str, Any], need_id: str, source_by_id: Mapping[str, str]
) -> tuple[list[str] | None, list[str] | None]:
    """Return exact per-Need selected and satisfying source identities when emitted."""

    need_resolution = report.get("need_resolution")
    if not isinstance(need_resolution, Mapping):
        return None, None

    associations = need_resolution.get("candidate_need_associations")
    selected_rows = report.get("selected")
    selected_sources: list[str] | None = None
    if isinstance(associations, list) and isinstance(selected_rows, list):
        selected_ids = {
            str(row.get("id"))
            for row in selected_rows
            if isinstance(row, Mapping) and isinstance(row.get("id"), str)
        }
        need_selected_ids = {
            str(row.get("candidate_id"))
            for row in associations
            if isinstance(row, Mapping)
            and row.get("context_need_ref") == need_id
            and isinstance(row.get("candidate_id"), str)
            and row.get("candidate_id") in selected_ids
        }
        selected_sources = sorted(
            {
                source_by_id[candidate_id]
                for candidate_id in need_selected_ids
                if candidate_id in source_by_id
            }
        )

    evaluations = need_resolution.get("candidate_need_evaluations")
    satisfying_sources: list[str] | None = None
    if isinstance(evaluations, list):
        satisfying_sources = sorted(
            {
                str(row.get("source"))
                for row in evaluations
                if isinstance(row, Mapping)
                and row.get("requirement_id") == need_id
                and row.get("satisfied") is True
                and isinstance(row.get("source"), str)
                and row.get("source")
            }
        )
    return selected_sources, satisfying_sources


def _projection_tokens(view: Mapping[str, Any]) -> dict[str, int]:
    projection = view.get("projection")
    if not isinstance(projection, Mapping):
        return {}
    actions = projection.get("actions")
    if not isinstance(actions, list):
        return {}
    tokens: dict[str, int] = {}
    for action in actions:
        if not isinstance(action, Mapping):
            continue
        if action.get("action") not in {"included", "compacted", "truncated"}:
            continue
        item_id = action.get("item_id")
        raw_tokens = action.get("tokens")
        if (
            isinstance(item_id, str)
            and item_id
            and isinstance(raw_tokens, int)
            and not isinstance(raw_tokens, bool)
            and raw_tokens >= 0
        ):
            tokens[item_id] = raw_tokens
    return tokens


def _view_evidence_refs(view: Mapping[str, Any] | None) -> list[str]:
    if view is None:
        return []
    raw = view.get("evidence_refs", [])
    if not isinstance(raw, list):
        raise ContextEvaluationError("ContextView evidence_refs must be a list")
    refs: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item:
            raise ContextEvaluationError("ContextView evidence_refs contain an invalid id")
        refs.append(item)
    return refs


def _context_measurement_mode(
    view: Mapping[str, Any] | None,
) -> tuple[str, list[str]]:
    if view is None:
        return "token_weighted", []
    refs = _view_evidence_refs(view)
    if not refs:
        return "token_weighted", []
    token_by_ref = _projection_tokens(view)
    missing = sorted(ref for ref in refs if ref not in token_by_ref)
    if missing:
        return (
            "item_weighted_approximation",
            [
                "ContextView item token accounting unavailable for: "
                + ", ".join(missing)
            ],
        )
    return "token_weighted", []


def _system_status(status: object) -> str:
    if status == "satisfied":
        return "covered"
    if status in {"pending", "partially_satisfied", "unresolved"}:
        return "unresolved"
    return "unknown"


def _executor_status(final_state: Mapping[str, Any]) -> str:
    if (
        final_state.get("executor_calls") == 0
        and final_state.get("execution_result_produced") is False
    ):
        return "not_evaluated"
    return "unknown"


def _projection_observation(
    view: Mapping[str, Any] | None,
    needs: list[Mapping[str, Any]],
    final_state: Mapping[str, Any],
) -> tuple[str, list[str]]:
    """Classify projection execution only from persisted runtime evidence."""

    if view is not None:
        return "completed", []

    required_unresolved = sorted(
        str(need["id"])
        for need in needs
        if need.get("requirement") == "required"
        and need.get("status") in {"pending", "partially_satisfied", "unresolved"}
        and isinstance(need.get("id"), str)
        and need.get("id")
    )
    block_reasons = final_state.get("stage_block_reasons", [])
    if isinstance(block_reasons, list) and "projection_coverage_lost" in {
        str(reason) for reason in block_reasons
    }:
        return "completed_required_coverage_lost", required_unresolved

    if required_unresolved:
        return "not_attempted_required_need_unresolved", required_unresolved
    return "unknown", []


def _classification_for_source(
    source: str, groups: list[dict[str, Any]]
) -> tuple[str, str | None]:
    for group in groups:
        alternatives = group.get("alternatives", [])
        if any(
            isinstance(item, Mapping) and item.get("evidence_id") == source
            for item in alternatives
        ):
            return "required", str(group["group_id"])
    # Absence from GT is not proof of irrelevance.
    return "unclassified", None


def _context_items_for_need(
    *,
    view: Mapping[str, Any] | None,
    need_id: str,
    groups: list[dict[str, Any]],
    source_by_id: Mapping[str, str],
    measurement_mode: str,
    need_count: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if view is None:
        return [], []

    gaps: list[str] = []
    raw_need_refs = view.get("context_need_refs", [])
    if isinstance(raw_need_refs, list) and raw_need_refs:
        if need_id not in raw_need_refs:
            return [], []
    elif need_count > 1:
        return [], [
            f"{need_id}: ContextView lacks per-Need association for a multi-Need evaluation"
        ]

    token_by_ref = _projection_tokens(view)
    items: list[dict[str, Any]] = []
    for ref in _view_evidence_refs(view):
        source = source_by_id.get(ref, ref)
        if source == ref and ref not in source_by_id:
            gaps.append(f"{need_id}: ContextView evidence source unavailable for {ref}")
        classification, equivalence_group = _classification_for_source(source, groups)
        items.append(
            {
                "evidence_id": source,
                "classification": classification,
                "token_count": (
                    token_by_ref.get(ref) if measurement_mode == "token_weighted" else None
                ),
                "equivalence_group": equivalence_group,
            }
        )
    return items, gaps


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) and value > 0 else None


def build_native_context_evaluation(
    *,
    execution: Mapping[str, Any],
    annotations: Mapping[str, Any],
    scenario_id: str,
    benchmark_id: str,
    retrieval_arm: Mapping[str, Any] | None = None,
    source_execution: Mapping[str, Any] | None = None,
    historical_source: str | None = None,
) -> dict[str, Any]:
    """Build North-Star evidence from persisted runtime and frozen evaluator data."""

    scenario = _scenario_truth(annotations, scenario_id)
    report = _resolution_report(execution)
    final_state = _final_state(execution)
    needs = _need_records(execution)
    raw_view = final_state.get("context_view")
    view = raw_view if isinstance(raw_view, Mapping) else None
    source_by_id = _candidate_source_map(report)
    acquired, ranked = _global_retrieval_sources(report)
    measurement_mode, measurement_gaps = _context_measurement_mode(view)
    projection_status, projection_blockers = _projection_observation(view, needs, final_state)

    identity = _mapping(execution.get("identity", {}), "identity")
    controls = _mapping(execution.get("controls", {}), "controls")
    candidate_budget = _positive_int(controls.get("max_candidates_per_provider"))
    if candidate_budget is None:
        candidate_budget = _positive_int(controls.get("max_candidates"))
    if candidate_budget is None:
        raise ContextEvaluationError("native execution lacks a positive acquisition budget")

    context_budget = _positive_int(controls.get("context_projection_tokens"))
    if context_budget is None and view is not None:
        limits = view.get("limits", {})
        if isinstance(limits, Mapping):
            context_budget = _positive_int(limits.get("max_input_tokens"))
    if context_budget is None:
        raise ContextEvaluationError("native execution lacks a positive ContextView budget")

    runtime_repository_sha = identity.get("agentsorch_commit")
    if not isinstance(runtime_repository_sha, str) or len(runtime_repository_sha) != 40:
        runtime_repository_sha = None
    source_meta = dict(source_execution or {})
    source_meta.setdefault("execution_identity", None)
    source_meta.setdefault("manifest_fingerprint", None)
    if not source_meta.get("repository_sha"):
        source_meta["repository_sha"] = runtime_repository_sha
    if historical_source is not None:
        source_meta["historical_source"] = historical_source

    configured_providers = controls.get("configured_providers", [])
    provider_count = len(configured_providers) if isinstance(configured_providers, list) else None

    evaluator_needs: list[dict[str, Any]] = []
    instrumentation_gaps = list(measurement_gaps)
    for need in needs:
        need_id = need.get("id")
        if not isinstance(need_id, str) or not need_id:
            raise ContextEvaluationError("native ContextNeed lacks id")
        groups = _required_groups(scenario, _need_role(need))
        selected, satisfying = _resolver_need_observation(report, need_id, source_by_id)
        context_items, view_gaps = _context_items_for_need(
            view=view,
            need_id=need_id,
            groups=groups,
            source_by_id=source_by_id,
            measurement_mode=measurement_mode,
            need_count=len(needs),
        )
        instrumentation_gaps.extend(view_gaps)
        if selected is None:
            instrumentation_gaps.append(
                f"{need_id}: per-Need Resolver selection evidence unavailable"
            )
        if satisfying is None:
            instrumentation_gaps.append(
                f"{need_id}: per-Need RequirementSatisfaction evidence unavailable"
            )
        evaluator_needs.append(
            {
                "need_id": need_id,
                "system_status": _system_status(need.get("status")),
                "required_evidence_groups": groups,
                "context_items": context_items,
                "stage_observation": {
                    "acquired_evidence_ids": acquired,
                    "ranked_evidence_ids": ranked,
                    "selected_evidence_ids": selected,
                    "satisfying_evidence_ids": satisfying,
                    "executor_status": _executor_status(final_state),
                    "projection_status": projection_status,
                    "projection_blocker_need_ids": projection_blockers,
                },
            }
        )

    corpus_repository = identity.get("corpus_repository")
    corpus_revision = identity.get("corpus_revision")
    if not isinstance(corpus_repository, str) or not corpus_repository:
        raise ContextEvaluationError("native execution lacks corpus repository identity")
    if not isinstance(corpus_revision, str) or len(corpus_revision) != 40:
        raise ContextEvaluationError("native execution lacks frozen corpus revision")
    corpus_checksum = identity.get("corpus_checksum")
    if not isinstance(corpus_checksum, str) or not corpus_checksum:
        corpus_checksum = None

    raw = {
        "benchmark_id": benchmark_id,
        "scenario_id": scenario_id,
        "source_execution": source_meta,
        "evaluator": {
            "annotation_version": (
                f"ground-truth-v{annotations.get('schema_version', 1)}+"
                f"{ANNOTATION_SEMANTICS_VERSION}"
            ),
            "annotation_fingerprint": annotation_fingerprint(annotations),
            "measurement_mode": measurement_mode,
            "implementation_version": ADAPTER_VERSION,
        },
        "controls": {
            "corpus": {
                "id": scenario_id,
                "repository": corpus_repository,
                "revision": corpus_revision,
                "checksum": corpus_checksum,
            },
            "acquisition_budget": {
                "candidate_count": candidate_budget,
                "provider_count": provider_count,
            },
            "context_budget": {"unit": "tokens", "limit": context_budget},
            "projection_fingerprint": controls.get("projection_fingerprint"),
            "treatment_identity": treatment_identity(retrieval_arm),
            "runtime_config_fingerprint": identity.get("temporary_config_checksum"),
        },
        "needs": evaluator_needs,
        "comparability": {
            "status": "insufficient_evidence",
            "reasons": ["single evaluation artifact; no comparison peer supplied"],
        },
        "instrumentation_gaps": sorted(set(instrumentation_gaps)),
    }
    return build_context_evaluation(raw)


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build evaluator-only ContextEvaluationEvidence from native artifacts"
    )
    parser.add_argument("--execution", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--benchmark-id", required=True)
    parser.add_argument("--retrieval-arm", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execution-identity")
    parser.add_argument("--manifest-fingerprint")
    parser.add_argument("--repository-sha")
    parser.add_argument("--historical-source")
    return parser.parse_args()


def main() -> int:
    """Build a post-execution evaluator artifact and write it deterministically."""

    args = _args()
    execution = _load_json(args.execution)
    annotations = _load_json(args.annotations)
    retrieval_arm = _load_json(args.retrieval_arm) if args.retrieval_arm else None
    artifact = build_native_context_evaluation(
        execution=execution,
        annotations=annotations,
        scenario_id=args.scenario,
        benchmark_id=args.benchmark_id,
        retrieval_arm=retrieval_arm,
        source_execution={
            "execution_identity": args.execution_identity,
            "manifest_fingerprint": args.manifest_fingerprint,
            "repository_sha": args.repository_sha,
        },
        historical_source=args.historical_source,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(artifact, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
