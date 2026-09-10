#!/usr/bin/env python3
"""Export one real Benchmark 006 acquisition unit into the frozen #120 capture schema."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path


PROTOCOL = "reranking-r0-r1-v1"
EXPECTED_BENCHMARK = "006-native-context-resolution-v2"
EXPECTED_CORPUS_REVISION = "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_PROVIDER = "solr-knowledge"
_FORBIDDEN_KEYS = {
    "ground_truth",
    "ground-truth",
    "groundtruth",
    "expected_rank",
    "expected_ranks",
    "relevance_label",
    "relevance_labels",
    "promotion_decision",
    "benchmark_answer",
    "benchmark_answers",
}


class SmokeExportError(ValueError):
    """Fail-closed export error for the Benchmark 006 infrastructure smoke."""


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise SmokeExportError(f"{field} must be an object")
    return value


def _list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise SmokeExportError(f"{field} must be a list")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise SmokeExportError(f"{field} must be a non-empty string")
    return value


def _reject_forbidden_keys(value: object, *, path: str = "$") -> None:
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            key = str(raw_key).strip().lower()
            if key in _FORBIDDEN_KEYS:
                raise SmokeExportError(f"forbidden quality/GT field {raw_key!r} at {path}")
            _reject_forbidden_keys(item, path=f"{path}.{raw_key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_forbidden_keys(item, path=f"{path}[{index}]")


def _canonical_fingerprint(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _file_fingerprint(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _candidate(candidate: Mapping[str, object], *, rank: int, mode: str) -> dict[str, object]:
    candidate_id = _string(candidate.get("id"), "candidate.id")
    source = candidate.get("source_ref") or candidate.get("source")
    score = candidate.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise SmokeExportError(f"candidate {candidate_id!r} score must be numeric")
    content = _string(candidate.get("content"), f"candidate {candidate_id}.content")
    revision = candidate.get("revision")
    checksum = candidate.get("checksum")
    if revision is not None and not isinstance(revision, str):
        raise SmokeExportError("candidate revision must be a string or null")
    if checksum is not None and not isinstance(checksum, str):
        raise SmokeExportError("candidate checksum must be a string or null")
    return {
        "candidate_id": candidate_id,
        "source": _string(source, f"candidate {candidate_id}.source"),
        "rank": rank,
        "score": float(score),
        "score_provenance": f"provider-native:{EXPECTED_PROVIDER}:{mode}",
        "content": content,
        "revision": revision,
        "checksum": checksum,
    }


def _initial_plans(execution: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
    passive = _mapping(execution.get("passive_observation"), "passive_observation")
    result: dict[str, Mapping[str, object]] = {}
    for raw in _list(passive.get("initial_query_plans"), "initial_query_plans"):
        plan = _mapping(raw, "initial_query_plan")
        need = _string(plan.get("context_need_ref"), "query_plan.context_need_ref")
        if need in result:
            raise SmokeExportError(f"duplicate initial QueryPlan for ContextNeed {need!r}")
        result[need] = plan
    return result


def export_snapshot(
    execution: Mapping[str, object],
    retrieval_arm: Mapping[str, object],
    solr_index: Mapping[str, object],
    *,
    demand_fingerprint: str,
    backend_version: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """Export the first eligible initial Solr Need/provider unit without consulting GT."""
    _reject_forbidden_keys(execution)
    if execution.get("benchmark") != EXPECTED_BENCHMARK:
        raise SmokeExportError("execution artifact is not Benchmark 006 native")
    identity = _mapping(execution.get("identity"), "identity")
    if identity.get("corpus_revision") != EXPECTED_CORPUS_REVISION:
        raise SmokeExportError("Benchmark 006 corpus revision drifted")
    if retrieval_arm.get("backend") != "solr" or retrieval_arm.get("retrieval_mode") != "lexical":
        raise SmokeExportError("infrastructure smoke requires the frozen Solr lexical arm")
    snapshot = _mapping(solr_index.get("snapshot"), "solr_index.snapshot")
    if snapshot.get("snapshot_revision") != EXPECTED_CORPUS_REVISION:
        raise SmokeExportError("Solr snapshot revision drifted")
    if snapshot.get("snapshot_status") != "ready":
        raise SmokeExportError("Solr snapshot is not ready")

    audits = _mapping(execution.get("production_audits"), "production_audits")
    resolution_audit = _mapping(audits.get("context_resolution"), "context_resolution")
    report = _mapping(resolution_audit.get("report"), "context_resolution.report")
    providers = _list(report.get("providers"), "context_resolution.report.providers")
    call_observations = _list(execution.get("provider_calls"), "provider_calls")
    plans = _initial_plans(execution)

    selected: tuple[int, Mapping[str, object], Mapping[str, object]] | None = None
    for ordinal, raw in enumerate(providers):
        provider_result = _mapping(raw, f"providers[{ordinal}]")
        candidates = provider_result.get("candidates")
        metadata = _mapping(provider_result.get("metadata", {}), f"providers[{ordinal}].metadata")
        need = metadata.get("context_need_ref")
        mode = provider_result.get("mode")
        if (
            provider_result.get("provider") == EXPECTED_PROVIDER
            and provider_result.get("status") == "success"
            and mode != "targeted"
            and isinstance(candidates, list)
            and candidates
            and isinstance(need, str)
            and need in plans
        ):
            selected = (ordinal, provider_result, plans[need])
            break
    if selected is None:
        raise SmokeExportError(
            "no eligible non-empty initial Solr Need/provider acquisition unit found"
        )

    ordinal, provider_result, plan = selected
    raw_candidates = _list(provider_result.get("candidates"), "selected candidates")
    mode = _string(provider_result.get("mode"), "selected provider mode")
    metadata = _mapping(provider_result.get("metadata", {}), "selected provider metadata")
    need_ref = _string(metadata.get("context_need_ref"), "selected context_need_ref")
    if ordinal >= len(call_observations):
        raise SmokeExportError("provider call observation missing for selected provider result")
    observed_call = _mapping(call_observations[ordinal], "selected provider call observation")
    if (
        observed_call.get("provider") != EXPECTED_PROVIDER
        or observed_call.get("context_need_ref") != need_ref
        or observed_call.get("mode") != mode
    ):
        raise SmokeExportError("provider call observation drifted from selected provider result")
    requested_max = observed_call.get("requested_max_candidates_best_evidence")
    if isinstance(requested_max, bool) or not isinstance(requested_max, int) or requested_max < 1:
        raise SmokeExportError("selected provider call lacks directly observed max_candidates")
    if len(raw_candidates) > requested_max:
        raise SmokeExportError("selected provider returned more candidates than observed call bound")

    query = _mapping(plan.get("query"), "selected query plan query")
    query_fields = {
        "exact_terms": list(_list(query.get("exact_terms", []), "query.exact_terms")),
        "semantic_terms": list(_list(query.get("semantic_terms", []), "query.semantic_terms")),
        "hints": list(_list(query.get("hints", []), "query.hints")),
        "signals": list(_list(query.get("signals", []), "query.signals")),
    }
    candidates = [
        _candidate(_mapping(raw, "provider candidate"), rank=rank, mode=mode)
        for rank, raw in enumerate(raw_candidates, start=1)
    ]
    passive = _mapping(execution.get("passive_observation"), "passive_observation")
    p6_fingerprint = _canonical_fingerprint(
        {
            "follow_up_query_planning_inputs": passive.get("follow_up_query_planning_inputs", []),
            "follow_up_outcomes": passive.get("follow_up_outcomes", []),
        }
    )
    controls = _mapping(execution.get("controls"), "controls")
    max_provider = controls.get("max_candidates_per_provider")
    if isinstance(max_provider, bool) or not isinstance(max_provider, int) or max_provider != 80:
        raise SmokeExportError("Benchmark 006 provider candidate budget drifted")

    acquisition_snapshot = {
        "scenario": {
            "scenario_id": f"006:{need_ref}:{EXPECTED_PROVIDER}:{mode}:call-{ordinal}",
            "corpus_id": _string(identity.get("corpus_repository"), "identity.corpus_repository"),
            "corpus_revision": EXPECTED_CORPUS_REVISION,
            "demand_fingerprint": demand_fingerprint,
            "query_plan_fingerprint": _canonical_fingerprint(plan),
            "p6_trajectory_fingerprint": p6_fingerprint,
        },
        "acquisition": {
            "backend_id": "solr",
            "backend_version": backend_version,
            "retrieval_mode": "lexical",
            "retrieval_config_fingerprint": _string(
                identity.get("temporary_config_checksum"), "identity.temporary_config_checksum"
            ),
            "projection_id": "projection-v3",
            "projection_version": _string(controls.get("projection_version"), "controls.projection_version"),
            "projection_fingerprint": _string(
                controls.get("projection_fingerprint"), "controls.projection_fingerprint"
            ),
            "candidate_budget": max_provider,
            "backend_top_k": requested_max,
            "embedding_identity": None,
        },
        "query": query_fields,
        "candidates": candidates,
    }
    receipt = {
        "schema_version": 1,
        "protocol": PROTOCOL,
        "status": "EXPORTED",
        "source_benchmark": EXPECTED_BENCHMARK,
        "source_run_id": _string(execution.get("run_id"), "execution.run_id"),
        "acquisition_execution_count": 1,
        "selected_provider_result_ordinal": ordinal,
        "selected_context_need_ref": need_ref,
        "selected_provider": EXPECTED_PROVIDER,
        "selected_mode": mode,
        "selection_scope": "initial_query_plan_only",
        "candidate_count": len(candidates),
        "observed_backend_top_k": requested_max,
        "ground_truth_read_by_exporter": False,
        "quality_metrics_computed": False,
        "snapshot_fingerprint": _canonical_fingerprint(acquisition_snapshot),
    }
    return acquisition_snapshot, receipt


def export_files(
    *,
    execution_path: Path,
    retrieval_arm_path: Path,
    solr_index_path: Path,
    demand_path: Path,
    backend_version: str,
    snapshot_output: Path,
    receipt_output: Path,
) -> None:
    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    retrieval_arm = json.loads(retrieval_arm_path.read_text(encoding="utf-8"))
    solr_index = json.loads(solr_index_path.read_text(encoding="utf-8"))
    if not all(isinstance(item, dict) for item in (execution, retrieval_arm, solr_index)):
        raise SmokeExportError("all source artifacts must be JSON objects")
    snapshot, receipt = export_snapshot(
        execution,
        retrieval_arm,
        solr_index,
        demand_fingerprint=_file_fingerprint(demand_path),
        backend_version=_string(backend_version, "backend_version"),
    )
    snapshot_output.parent.mkdir(parents=True, exist_ok=True)
    receipt_output.parent.mkdir(parents=True, exist_ok=True)
    snapshot_output.write_text(
        json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    receipt_output.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
