"""Adapt persisted native context-resolution evidence into evaluator-only metrics.

This module runs after product execution. It consumes frozen evaluator annotations
and persisted runtime evidence; it never participates in query planning, retrieval,
resolution, satisfaction, projection, or executor behavior.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from benchmarks.evaluation.core import ContextEvaluationError, build_context_evaluation

ADAPTER_VERSION = "native-context-evaluation-v1"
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
    """Return a deterministic identity for the frozen evaluator annotation document."""

    return f"sha256:{hashlib.sha256(_canonical_bytes(annotations)).hexdigest()}"


def treatment_identity(retrieval_arm: Mapping[str, Any] | None) -> str | None:
    """Return a deterministic evaluator identity for the observed retrieval treatment."""

    if retrieval_arm is None:
        return None
    return f"sha256:{hashlib.sha256(_canonical_bytes(retrieval_arm)).hexdigest()}"


def _scenario_truth(
    annotations: Mapping[str, Any], scenario_id: str
) -> Mapping[str, Any]:
    raw_scenarios = annotations.get("scenarios")
    if isinstance(raw_scenarios, Mapping):
        raw = raw_scenarios.get(scenario_id)
        if not isinstance(raw, Mapping):
            raise ContextEvaluationError(
                f"evaluator annotations do not define scenario {scenario_id!r}"
            )
        return raw

    # Historical Benchmark 006 also has a single-scenario ground-truth document.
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
    raw_sources = satisfying.get(role)
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ContextEvaluationError(
            f"scenario annotations lack satisfying sources for role {role!r}"
        )
    alternatives: list[dict[str, Any]] = []
    for source in raw_sources:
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


def _provider_stage_sources(
    report: Mapping[str, Any], need_id: str
) -> tuple[list[str] | None, list[str] | None]:
    raw_providers = report.get("providers")
    if not isinstance(raw_providers, list):
        return None, None

    acquired: set[str] = set()
    ranked: set[str] = set()
    observed_need = False
    pre_cutoff_observed = False
    for raw_provider in raw_providers:
        if not isinstance(raw_provider, Mapping):
            continue
        metadata = raw_provider.get("metadata", {})
        if not isinstance(metadata, Mapping):
            metadata = {}
        if metadata.get("context_need_ref") != need_id:
            continue
        observed_need = True

        candidates = raw_provider.get("candidates", [])
        if isinstance(candidates, list):
            for candidate in candidates:
                if not isinstance(candidate, Mapping):
                    continue
                source = candidate.get("source", candidate.get("source_ref"))
                if isinstance(source, str) and source:
                    ranked.add(source)
                    acquired.add(source)

        raw_order = metadata.get("candidate_order_before_cutoff")
        if isinstance(raw_order, list):
            pre_cutoff_observed = True
            for row in raw_order:
                if not isinstance(row, Mapping):
                    continue
                source = row.get("source")
                if isinstance(source, str) and source:
                    acquired.add(source)

    if not observed_need:
        return None, None
    # Returned provider candidates are exact evidence of the ranked set admitted to
    # downstream resolution. Pre-cutoff telemetry broadens acquisition when present.
    return sorted(acquired), sorted(ranked) if pre_cutoff_observed or ranked else []


def _resolver_need_observation(
    report: Mapping[str, Any], need_id: str
) -> tuple[list[str] | None, list[str] | None]:
    need_resolution = report.get("need_resolution")
    if not isinstance(need_resolution, Mapping):
        return None, None
    raw = need_resolution.get("candidate_need_evaluations")
    if not isinstance(raw, list):
        return None, None

    evaluated: set[str] = set()
    satisfying: set[str] = set()
    for row in raw:
        if not isinstance(row, Mapping) or row.get("requirement_id") != need_id:
            continue
        source = row.get("source")
        if not isinstance(source, str) or not source:
            continue
        evaluated.add(source)
        if row.get("satisfied") is True:
            satisfying.add(source)
    return sorted(evaluated), sorted(satisfying)


def _candidate_source_map(report: Mapping[str, Any]) -> dict[str, str]:
    by_id: dict[str, str] = {}

    def observe(candidate: object) -> None:
        if not isinstance(candidate, Mapping):
            return
        candidate_id = candidate.get("id", candidate.get("candidate_id"))
        source = candidate.get("source", candidate.get("source_ref"))
        if isinstance(candidate_id, str) and candidate_id and isinstance(source, str) and source:
            by_id[candidate_id] = source

    raw_candidates = report.get("candidates", [])
    if isinstance(raw_candidates, list):
        for candidate in raw_candidates:
            observe(candidate)
    raw_selected = report.get("selected", [])
    if isinstance(raw_selected, list):
        for candidate in raw_selected:
            observe(candidate)
    raw_providers = report.get("providers", [])
    if isinstance(raw_providers, list):
        for provider in raw_providers:
            if not isinstance(provider, Mapping):
                continue
            candidates = provider.get("candidates", [])
            if isinstance(candidates, list):
                for candidate in candidates:
                    observe(candidate)
    need_resolution = report.get("need_resolution", {})
    if isinstance(need_resolution, Mapping):
        rows = need_resolution.get("candidate_need_evaluations", [])
        if isinstance(rows, list):
            for row in rows:
                observe(row)
    return by_id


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
    calls = final_state.get("executor_calls")
    produced = final_state.get("execution_result_produced")
    if calls == 0 and produced is False:
        return "not_evaluated"
    return "unknown"


def _classification_for_source(
    source: str,
    groups: list[dict[str, Any]],
) -> tuple[str, str | None]:
    for group in groups:
        alternatives = group.get("alternatives", [])
        if any(
            isinstance(item, Mapping) and item.get("evidence_id") == source
            for item in alternatives
        ):
            return "required", str(group["group_id"])
    # Unlabeled evidence is deliberately not declared irrelevant. The evaluator
    # cannot infer irrelevance from absence in Ground Truth.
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
    if isinstance(value, int) and value > 0:
        return value
    return None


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
    measurement_mode, measurement_gaps = _context_measurement_mode(view)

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
    source_meta.setdefault("repository_sha", runtime_repository_sha)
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
        role = _need_role(need)
        groups = _required_groups(scenario, role)
        acquired, ranked = _provider_stage_sources(report, need_id)
        resolver_evaluated, satisfying = _resolver_need_observation(report, need_id)
        context_items, view_gaps = _context_items_for_need(
            view=view,
            need_id=need_id,
            groups=groups,
            source_by_id=source_by_id,
            measurement_mode=measurement_mode,
            need_count=len(needs),
        )
        instrumentation_gaps.extend(view_gaps)
        if resolver_evaluated is None:
            instrumentation_gaps.append(
                f"{need_id}: per-Need Resolver candidate-evaluation evidence unavailable"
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
                    # In v1 this field means evidence that survived into the
                    # per-Need Resolver evaluation boundary. It is not a claim
                    # that the evidence satisfied the Need.
                    "selected_evidence_ids": resolver_evaluated,
                    "satisfying_evidence_ids": satisfying,
                    "executor_status": _executor_status(final_state),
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
    """CLI entry point used only after a benchmark/runtime artifact exists."""

    args = _args()
    execution = _load_json(args.execution)
    annotations = _load_json(args.annotations)
    retrieval_arm = _load_json(args.retrieval_arm) if args.retrieval_arm else None
    source_execution = {
        "execution_identity": args.execution_identity,
        "manifest_fingerprint": args.manifest_fingerprint,
        "repository_sha": args.repository_sha,
    }
    artifact = build_native_context_evaluation(
        execution=execution,
        annotations=annotations,
        scenario_id=args.scenario,
        benchmark_id=args.benchmark_id,
        retrieval_arm=retrieval_arm,
        source_execution=source_execution,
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
