#!/usr/bin/env python3
"""Persist and replay benchmark #120 paired reranking evidence without acquisition I/O."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.reranking import (
    RERANK_INPUT_SCHEMA_VERSION,
    RerankCandidate,
    RerankInput,
    RerankedCandidate,
    RerankResult,
    RerankScorer,
    RerankingConfigurationError,
    RerankingKernel,
)
from agentsorch.knowledge.reranking_query import RerankQuerySerializer


CAPTURE_SCHEMA_VERSION = 1
ARM_SCHEMA_VERSION = 1
PAIR_SCHEMA_VERSION = 1
PROTOCOL = "reranking-r0-r1-v1"
QUERY_SERIALIZER_ID = "agentsorch.rerank-query"
QUERY_SERIALIZER_VERSION = "1"
MAX_CANDIDATE_CEILING = 80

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

_SCENARIO_FIELDS = {
    "scenario_id",
    "corpus_id",
    "corpus_revision",
    "demand_fingerprint",
    "query_plan_fingerprint",
    "p6_trajectory_fingerprint",
}
_ACQUISITION_FIELDS = {
    "backend_id",
    "backend_version",
    "retrieval_mode",
    "retrieval_config_fingerprint",
    "projection_id",
    "projection_version",
    "projection_fingerprint",
    "candidate_budget",
    "backend_top_k",
    "embedding_identity",
}
_QUERY_FIELDS = {"exact_terms", "semantic_terms", "hints", "signals"}
_CANDIDATE_FIELDS = {
    "candidate_id",
    "source",
    "rank",
    "score",
    "score_provenance",
    "content",
    "revision",
    "checksum",
}


class CaptureReplayError(ValueError):
    """Fail-closed capture/replay contract violation."""


class ScorerFactory(Protocol):
    """Callable boundary used by CLI code to construct only the frozen scorer."""

    def __call__(self, scorer_key: str, *, device: str) -> RerankScorer:
        """Return a scorer implementation for one frozen scorer key."""
        ...


def _fingerprint(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _require_mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CaptureReplayError(f"{field} must be an object")
    return value


def _require_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise CaptureReplayError(f"{field} must be a non-empty string")
    return value


def _require_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CaptureReplayError(f"{field} must be an integer")
    return value


def _require_list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise CaptureReplayError(f"{field} must be a list")
    return value


def _strict_fields(value: Mapping[str, object], expected: set[str], field: str) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing or unknown:
        raise CaptureReplayError(
            f"{field} shape drifted: missing={missing}, unknown={unknown}"
        )


def _reject_forbidden_keys(value: object, *, path: str = "$") -> None:
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            key = str(raw_key).strip().lower()
            if key in _FORBIDDEN_KEYS:
                raise CaptureReplayError(
                    f"forbidden Ground-Truth/quality field {raw_key!r} at {path}"
                )
            _reject_forbidden_keys(item, path=f"{path}.{raw_key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_forbidden_keys(item, path=f"{path}[{index}]")


def load_json(path: Path) -> dict[str, object]:
    """Load one JSON object from disk."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise CaptureReplayError(f"{path} must contain a JSON object")
    return value


def write_json(path: Path, value: Mapping[str, object]) -> None:
    """Write stable human-readable JSON evidence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def validate_primary_manifest(manifest: Mapping[str, object]) -> dict[str, object]:
    """Validate the already-frozen AC-12b scorer manifest."""
    if manifest.get("status") != "FROZEN":
        raise CaptureReplayError("primary scorer manifest must have status=FROZEN")
    if manifest.get("quality_evidence_used") is not False:
        raise CaptureReplayError("primary scorer selection must remain quality-blind")
    if manifest.get("target_corpus_ground_truth_used") is not False:
        raise CaptureReplayError("primary scorer selection must not use target GT")

    experiment = _require_mapping(manifest.get("experiment_contract"), "experiment_contract")
    if experiment.get("protocol") != PROTOCOL:
        raise CaptureReplayError("primary scorer manifest protocol drifted")
    if experiment.get("query_serializer_id") != QUERY_SERIALIZER_ID:
        raise CaptureReplayError("primary scorer query serializer id drifted")
    if str(experiment.get("query_serializer_version")) != QUERY_SERIALIZER_VERSION:
        raise CaptureReplayError("primary scorer query serializer version drifted")
    if experiment.get("window_rule") != "min(80, captured_candidate_count)":
        raise CaptureReplayError("primary scorer window rule drifted")
    if experiment.get("product_promoted") is not False:
        raise CaptureReplayError("AC-12 scorer must remain experimental")

    scorer = dict(_require_mapping(manifest.get("selected_scorer"), "selected_scorer"))
    _require_string(scorer.get("scorer_id"), "selected_scorer.scorer_id")
    _require_string(scorer.get("scorer_version"), "selected_scorer.scorer_version")
    _require_string(scorer.get("model_id"), "selected_scorer.model_id")
    revision = _require_string(
        scorer.get("model_revision"), "selected_scorer.model_revision"
    )
    if len(revision) != 40:
        raise CaptureReplayError("selected scorer model revision must be a full commit SHA")
    parameters = _require_mapping(scorer.get("parameters"), "selected_scorer.parameters")
    for name, parameter in parameters.items():
        if not isinstance(name, str) or not name:
            raise CaptureReplayError("selected scorer parameter names must be non-empty")
        if not isinstance(parameter, (str, int, float, bool)):
            raise CaptureReplayError(
                f"selected scorer parameter {name!r} must be scalar"
            )
    return scorer


def _normalize_snapshot(snapshot: Mapping[str, object]) -> tuple[
    dict[str, object],
    dict[str, object],
    dict[str, object],
    list[dict[str, object]],
]:
    _reject_forbidden_keys(snapshot)
    _strict_fields(snapshot, {"scenario", "acquisition", "query", "candidates"}, "snapshot")

    scenario_raw = _require_mapping(snapshot.get("scenario"), "scenario")
    acquisition_raw = _require_mapping(snapshot.get("acquisition"), "acquisition")
    query_raw = _require_mapping(snapshot.get("query"), "query")
    candidates_raw = _require_list(snapshot.get("candidates"), "candidates")

    _strict_fields(scenario_raw, _SCENARIO_FIELDS, "scenario")
    _strict_fields(acquisition_raw, _ACQUISITION_FIELDS, "acquisition")
    _strict_fields(query_raw, _QUERY_FIELDS, "query")

    scenario = {name: scenario_raw[name] for name in sorted(_SCENARIO_FIELDS)}
    for field in _SCENARIO_FIELDS:
        _require_string(scenario[field], f"scenario.{field}")

    acquisition = {name: acquisition_raw[name] for name in sorted(_ACQUISITION_FIELDS)}
    for field in (
        "backend_id",
        "backend_version",
        "retrieval_mode",
        "retrieval_config_fingerprint",
        "projection_id",
        "projection_version",
        "projection_fingerprint",
    ):
        _require_string(acquisition[field], f"acquisition.{field}")
    candidate_budget = _require_int(acquisition["candidate_budget"], "acquisition.candidate_budget")
    backend_top_k = _require_int(acquisition["backend_top_k"], "acquisition.backend_top_k")
    if candidate_budget < 1 or candidate_budget > MAX_CANDIDATE_CEILING:
        raise CaptureReplayError("candidate_budget must be within 1..80 for protocol v1")
    if backend_top_k < 1 or backend_top_k > MAX_CANDIDATE_CEILING:
        raise CaptureReplayError("backend_top_k must be within 1..80 for protocol v1")
    embedding_identity = acquisition["embedding_identity"]
    if embedding_identity is not None and (
        not isinstance(embedding_identity, str) or not embedding_identity
    ):
        raise CaptureReplayError("embedding_identity must be a non-empty string or null")

    exact_terms = _string_list(query_raw["exact_terms"], "query.exact_terms")
    semantic_terms = _string_list(query_raw["semantic_terms"], "query.semantic_terms")
    hints = _string_list(query_raw["hints"], "query.hints")
    raw_signals = _require_list(query_raw["signals"], "query.signals")
    signals = tuple(QuerySignal.from_mapping(item) for item in raw_signals)
    serialized = RerankQuerySerializer().serialize(
        exact_terms=tuple(exact_terms),
        semantic_terms=tuple(semantic_terms),
        hints=tuple(hints),
        signals=signals,
    )
    query = serialized.to_mapping()

    candidates: list[dict[str, object]] = []
    for index, item in enumerate(candidates_raw, start=1):
        candidate_raw = _require_mapping(item, f"candidates[{index - 1}]")
        _strict_fields(candidate_raw, _CANDIDATE_FIELDS, f"candidates[{index - 1}]")
        rank = _require_int(candidate_raw["rank"], f"candidates[{index - 1}].rank")
        if rank != index:
            raise CaptureReplayError("captured candidate ranks must be contiguous and ordered")
        score = candidate_raw["score"]
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise CaptureReplayError("candidate score must be numeric")
        candidate = RerankCandidate(
            candidate_id=_require_string(
                candidate_raw["candidate_id"], f"candidates[{index - 1}].candidate_id"
            ),
            source=_require_string(
                candidate_raw["source"], f"candidates[{index - 1}].source"
            ),
            original_rank=rank,
            original_score=float(score),
            original_score_provenance=_require_string(
                candidate_raw["score_provenance"],
                f"candidates[{index - 1}].score_provenance",
            ),
            scoring_payload=_require_string(
                candidate_raw["content"], f"candidates[{index - 1}].content"
            ),
            revision=_nullable_string(
                candidate_raw["revision"], f"candidates[{index - 1}].revision"
            ),
            checksum=_nullable_string(
                candidate_raw["checksum"], f"candidates[{index - 1}].checksum"
            ),
        )
        candidates.append(candidate.to_mapping())

    if len(candidates) > candidate_budget:
        raise CaptureReplayError("captured candidate count exceeds candidate_budget")
    if len(candidates) > backend_top_k:
        raise CaptureReplayError("captured candidate count exceeds backend_top_k")
    return scenario, acquisition, query, candidates


def _string_list(value: object, field: str) -> list[str]:
    items = _require_list(value, field)
    result: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, str):
            raise CaptureReplayError(f"{field}[{index}] must be a string")
        result.append(item)
    return result


def _nullable_string(value: object, field: str) -> str | None:
    if value is None:
        return None
    return _require_string(value, field)


def _parameters_from_manifest(
    scorer: Mapping[str, object],
) -> tuple[tuple[str, str | int | float | bool], ...]:
    raw = _require_mapping(scorer.get("parameters"), "selected_scorer.parameters")
    result: list[tuple[str, str | int | float | bool]] = []
    for name, value in sorted(raw.items(), key=lambda item: str(item[0])):
        if not isinstance(name, str) or not isinstance(value, (str, int, float, bool)):
            raise CaptureReplayError("selected scorer parameters must be scalar")
        result.append((name, value))
    return tuple(result)


def _candidate_from_capture(value: Mapping[str, object]) -> RerankCandidate:
    raw_score = value.get("original_score")
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        raise CaptureReplayError("candidate.original_score must be numeric")
    return RerankCandidate(
        candidate_id=_require_string(value.get("candidate_id"), "candidate.candidate_id"),
        source=_require_string(value.get("source"), "candidate.source"),
        original_rank=_require_int(value.get("original_rank"), "candidate.original_rank"),
        original_score=float(raw_score),
        original_score_provenance=_require_string(
            value.get("original_score_provenance"), "candidate.original_score_provenance"
        ),
        scoring_payload=_require_string(value.get("scoring_payload"), "candidate.scoring_payload"),
        revision=_nullable_string(value.get("revision"), "candidate.revision"),
        checksum=_nullable_string(value.get("checksum"), "candidate.checksum"),
    )


def capture_snapshot(
    snapshot: Mapping[str, object],
    manifest: Mapping[str, object],
) -> dict[str, object]:
    """Create an immutable persisted capture from one already-acquired candidate pool."""
    scorer = validate_primary_manifest(manifest)
    scenario, acquisition, query, candidate_mappings = _normalize_snapshot(snapshot)
    candidates = tuple(
        _candidate_from_capture(candidate) for candidate in candidate_mappings
    )

    if candidates:
        rerank_input = RerankInput(
            candidates=candidates,
            scoring_query=_require_string(query.get("text"), "query.text"),
            window_size=min(MAX_CANDIDATE_CEILING, len(candidates)),
            scorer_id=_require_string(scorer.get("scorer_id"), "selected_scorer.scorer_id"),
            scorer_version=_require_string(
                scorer.get("scorer_version"), "selected_scorer.scorer_version"
            ),
            scorer_parameters=_parameters_from_manifest(scorer),
        )
        candidate_set_fingerprint = rerank_input.candidate_set_fingerprint
        rerank_mapping: dict[str, object] | None = rerank_input.to_mapping()
    else:
        candidate_set_fingerprint = _fingerprint(
            {"schema_version": RERANK_INPUT_SCHEMA_VERSION, "candidates": []}
        )
        rerank_mapping = None

    payload: dict[str, object] = {
        "schema_version": CAPTURE_SCHEMA_VERSION,
        "protocol": PROTOCOL,
        "scenario": scenario,
        "acquisition": acquisition,
        "query": query,
        "candidate_count": len(candidates),
        "candidates": candidate_mappings,
        "candidate_set_fingerprint": candidate_set_fingerprint,
        "rerank_input": rerank_mapping,
        "capture_contract": {
            "acquisition_executions": 1,
            "product_reranking_enabled_during_acquisition": False,
            "ground_truth_present": False,
        },
    }
    payload["capture_fingerprint"] = _fingerprint(payload)
    return payload


def validate_capture(capture: Mapping[str, object]) -> None:
    """Validate capture integrity and restore the canonical RerankInput when applicable."""
    allowed = {
        "schema_version",
        "protocol",
        "scenario",
        "acquisition",
        "query",
        "candidate_count",
        "candidates",
        "candidate_set_fingerprint",
        "rerank_input",
        "capture_contract",
        "capture_fingerprint",
    }
    _strict_fields(capture, allowed, "capture")
    if capture.get("schema_version") != CAPTURE_SCHEMA_VERSION:
        raise CaptureReplayError("unsupported capture schema version")
    if capture.get("protocol") != PROTOCOL:
        raise CaptureReplayError("capture protocol drifted")
    captured_fingerprint = _require_string(
        capture.get("capture_fingerprint"), "capture.capture_fingerprint"
    )
    semantic = dict(capture)
    semantic.pop("capture_fingerprint")
    if _fingerprint(semantic) != captured_fingerprint:
        raise CaptureReplayError("capture fingerprint does not match persisted content")

    candidate_count = _require_int(capture.get("candidate_count"), "capture.candidate_count")
    candidates = _require_list(capture.get("candidates"), "capture.candidates")
    if candidate_count != len(candidates):
        raise CaptureReplayError("capture candidate_count does not match candidates")

    contract = _require_mapping(capture.get("capture_contract"), "capture.capture_contract")
    if contract != {
        "acquisition_executions": 1,
        "product_reranking_enabled_during_acquisition": False,
        "ground_truth_present": False,
    }:
        raise CaptureReplayError("capture contract drifted")

    query = _require_mapping(capture.get("query"), "capture.query")
    _strict_fields(
        query,
        {"serializer_id", "serializer_version", "fingerprint", "groups", "text"},
        "capture.query",
    )
    if query.get("serializer_id") != QUERY_SERIALIZER_ID:
        raise CaptureReplayError("capture query serializer id drifted")
    if str(query.get("serializer_version")) != QUERY_SERIALIZER_VERSION:
        raise CaptureReplayError("capture query serializer version drifted")
    query_text = _require_string(query.get("text"), "capture.query.text")
    expected_query_fingerprint = "sha256:" + hashlib.sha256(
        query_text.encode("utf-8")
    ).hexdigest()
    if query.get("fingerprint") != expected_query_fingerprint:
        raise CaptureReplayError("capture query fingerprint does not match query text")
    groups = _require_mapping(query.get("groups"), "capture.query.groups")
    expected_group_names = {"exact", "reference", "semantic", "hint"}
    _strict_fields(groups, expected_group_names, "capture.query.groups")
    canonical_groups: dict[str, list[str]] = {}
    for group_name in ("exact", "reference", "semantic", "hint"):
        canonical_groups[group_name] = _string_list(
            groups[group_name], f"capture.query.groups.{group_name}"
        )
    canonical_query_text = json.dumps(
        {
            "contract": QUERY_SERIALIZER_ID,
            "version": QUERY_SERIALIZER_VERSION,
            "groups": canonical_groups,
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=False,
    )
    if query_text != canonical_query_text:
        raise CaptureReplayError("capture query text is not canonical serializer v1 output")

    scenario = _require_mapping(capture.get("scenario"), "capture.scenario")
    acquisition = _require_mapping(capture.get("acquisition"), "capture.acquisition")
    _strict_fields(scenario, _SCENARIO_FIELDS, "capture.scenario")
    _strict_fields(acquisition, _ACQUISITION_FIELDS, "capture.acquisition")
    for field in _SCENARIO_FIELDS:
        _require_string(scenario[field], f"capture.scenario.{field}")
    for field in (
        "backend_id",
        "backend_version",
        "retrieval_mode",
        "retrieval_config_fingerprint",
        "projection_id",
        "projection_version",
        "projection_fingerprint",
    ):
        _require_string(acquisition[field], f"capture.acquisition.{field}")
    candidate_budget = _require_int(
        acquisition["candidate_budget"], "capture.acquisition.candidate_budget"
    )
    backend_top_k = _require_int(
        acquisition["backend_top_k"], "capture.acquisition.backend_top_k"
    )
    if not 1 <= candidate_budget <= MAX_CANDIDATE_CEILING:
        raise CaptureReplayError("captured candidate_budget drifted outside 1..80")
    if not 1 <= backend_top_k <= MAX_CANDIDATE_CEILING:
        raise CaptureReplayError("captured backend_top_k drifted outside 1..80")
    if candidate_count > candidate_budget or candidate_count > backend_top_k:
        raise CaptureReplayError("captured candidate count exceeds persisted acquisition limits")

    if candidate_count == 0:
        if capture.get("rerank_input") is not None:
            raise CaptureReplayError("zero-candidate capture must not contain rerank_input")
        expected_empty = _fingerprint(
            {"schema_version": RERANK_INPUT_SCHEMA_VERSION, "candidates": []}
        )
        if capture.get("candidate_set_fingerprint") != expected_empty:
            raise CaptureReplayError("zero-candidate fingerprint drifted")
        return

    rerank_mapping = _require_mapping(capture.get("rerank_input"), "capture.rerank_input")
    try:
        restored = RerankInput.from_mapping(rerank_mapping)
    except RerankingConfigurationError as exc:
        raise CaptureReplayError("captured rerank_input is invalid") from exc
    if restored.scoring_query != query_text:
        raise CaptureReplayError("capture query text differs from persisted RerankInput")
    if restored.candidate_set_fingerprint != capture.get("candidate_set_fingerprint"):
        raise CaptureReplayError("capture and RerankInput candidate-set fingerprints differ")
    if [candidate.to_mapping() for candidate in restored.candidates] != candidates:
        raise CaptureReplayError("capture candidates differ from persisted RerankInput")


def build_r0(capture: Mapping[str, object]) -> dict[str, object]:
    """Build the R0 baseline arm as the exact persisted capture ordering."""
    validate_capture(capture)
    candidates = _require_list(capture.get("candidates"), "capture.candidates")
    payload: dict[str, object] = {
        "schema_version": ARM_SCHEMA_VERSION,
        "protocol": PROTOCOL,
        "arm": "R0",
        "status": "COMPLETE" if candidates else "NO_CANDIDATES",
        "capture_fingerprint": capture["capture_fingerprint"],
        "candidate_set_fingerprint": capture["candidate_set_fingerprint"],
        "candidate_count": len(candidates),
        "candidates": candidates,
        "scorer_invoked": False,
    }
    payload["semantic_fingerprint"] = _fingerprint(payload)
    return payload


def _validate_manifest_against_capture(
    capture: Mapping[str, object],
    manifest: Mapping[str, object],
) -> dict[str, object]:
    scorer = validate_primary_manifest(manifest)
    query = _require_mapping(capture.get("query"), "capture.query")
    if query.get("serializer_id") != QUERY_SERIALIZER_ID:
        raise CaptureReplayError("capture query serializer id drifted")
    if str(query.get("serializer_version")) != QUERY_SERIALIZER_VERSION:
        raise CaptureReplayError("capture query serializer version drifted")

    if int(capture.get("candidate_count", 0)) == 0:
        return scorer
    rerank_mapping = _require_mapping(capture.get("rerank_input"), "capture.rerank_input")
    restored = RerankInput.from_mapping(rerank_mapping)
    if restored.scorer_id != scorer["scorer_id"]:
        raise CaptureReplayError("capture scorer id differs from frozen manifest")
    if restored.scorer_version != scorer["scorer_version"]:
        raise CaptureReplayError("capture scorer version differs from frozen manifest")
    if restored.scorer_parameters != _parameters_from_manifest(scorer):
        raise CaptureReplayError("capture scorer parameters differ from frozen manifest")
    if restored.window_size != min(MAX_CANDIDATE_CEILING, len(restored.candidates)):
        raise CaptureReplayError("capture rerank window differs from frozen window rule")
    return scorer


def run_r1(
    capture: Mapping[str, object],
    manifest: Mapping[str, object],
    scorer: RerankScorer,
) -> dict[str, object]:
    """Replay R1 from persisted input only; no acquisition dependency is accepted."""
    validate_capture(capture)
    frozen_scorer = _validate_manifest_against_capture(capture, manifest)
    candidate_count = _require_int(capture.get("candidate_count"), "capture.candidate_count")

    replay_contract = {
        "acquisition_dependency_exposed": False,
        "query_plan_mutation_exposed": False,
        "ground_truth_input_exposed": False,
        "candidate_admission_exposed": False,
    }
    if candidate_count == 0:
        payload: dict[str, object] = {
            "schema_version": ARM_SCHEMA_VERSION,
            "protocol": PROTOCOL,
            "arm": "R1",
            "status": "NOT_APPLICABLE",
            "reason": "captured candidate pool is empty",
            "capture_fingerprint": capture["capture_fingerprint"],
            "candidate_set_fingerprint": capture["candidate_set_fingerprint"],
            "candidate_count": 0,
            "scorer_invoked": False,
            "replay_contract": replay_contract,
        }
        payload["semantic_fingerprint"] = _fingerprint(payload)
        return payload

    rerank_mapping = _require_mapping(capture.get("rerank_input"), "capture.rerank_input")
    rerank_input = RerankInput.from_mapping(rerank_mapping)
    started = time.perf_counter()
    result = RerankingKernel().rerank(rerank_input, scorer)
    elapsed_ms = (time.perf_counter() - started) * 1000

    semantic: dict[str, object] = {
        "schema_version": ARM_SCHEMA_VERSION,
        "protocol": PROTOCOL,
        "arm": "R1",
        "status": "COMPLETE",
        "capture_fingerprint": capture["capture_fingerprint"],
        "candidate_set_fingerprint": result.candidate_set_fingerprint,
        "candidate_count": len(result.candidates),
        "input_fingerprint": result.input_fingerprint,
        "output_fingerprint": result.output_fingerprint,
        "scorer": {
            "scorer_id": frozen_scorer["scorer_id"],
            "scorer_version": frozen_scorer["scorer_version"],
            "model_id": frozen_scorer["model_id"],
            "model_revision": frozen_scorer["model_revision"],
            "parameters": frozen_scorer["parameters"],
        },
        "candidates": [candidate.to_mapping() for candidate in result.candidates],
        "scorer_invoked": True,
        "replay_contract": replay_contract,
    }
    return {
        **semantic,
        "semantic_fingerprint": _fingerprint(semantic),
        "observations": {
            "rerank_scorer_latency_ms": round(elapsed_ms, 3),
            "total_r1_added_latency_ms": round(elapsed_ms, 3),
        },
    }


def _r0_integrity_valid(
    capture: Mapping[str, object],
    r0: Mapping[str, object],
) -> bool:
    try:
        return dict(r0) == build_r0(capture)
    except (CaptureReplayError, TypeError, ValueError):
        return False


def _r1_integrity_valid(
    capture: Mapping[str, object],
    r1: Mapping[str, object],
) -> bool:
    try:
        candidate_count = _require_int(
            capture.get("candidate_count"), "capture.candidate_count"
        )
        if candidate_count == 0:
            expected = {
                "schema_version": ARM_SCHEMA_VERSION,
                "protocol": PROTOCOL,
                "arm": "R1",
                "status": "NOT_APPLICABLE",
                "reason": "captured candidate pool is empty",
                "capture_fingerprint": capture["capture_fingerprint"],
                "candidate_set_fingerprint": capture["candidate_set_fingerprint"],
                "candidate_count": 0,
                "scorer_invoked": False,
                "replay_contract": {
                    "acquisition_dependency_exposed": False,
                    "query_plan_mutation_exposed": False,
                    "ground_truth_input_exposed": False,
                    "candidate_admission_exposed": False,
                },
            }
            expected["semantic_fingerprint"] = _fingerprint(expected)
            return dict(r1) == expected

        allowed = {
            "schema_version",
            "protocol",
            "arm",
            "status",
            "capture_fingerprint",
            "candidate_set_fingerprint",
            "candidate_count",
            "input_fingerprint",
            "output_fingerprint",
            "scorer",
            "candidates",
            "scorer_invoked",
            "replay_contract",
            "semantic_fingerprint",
            "observations",
        }
        _strict_fields(r1, allowed, "r1")
        if (
            r1.get("schema_version") != ARM_SCHEMA_VERSION
            or r1.get("protocol") != PROTOCOL
            or r1.get("arm") != "R1"
            or r1.get("status") != "COMPLETE"
            or r1.get("candidate_count") != candidate_count
        ):
            return False

        semantic = dict(r1)
        semantic.pop("semantic_fingerprint")
        observations = semantic.pop("observations")
        if r1.get("semantic_fingerprint") != _fingerprint(semantic):
            return False
        observation_map = _require_mapping(observations, "r1.observations")
        _strict_fields(
            observation_map,
            {"rerank_scorer_latency_ms", "total_r1_added_latency_ms"},
            "r1.observations",
        )
        for name in ("rerank_scorer_latency_ms", "total_r1_added_latency_ms"):
            value = observation_map[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            if float(value) < 0:
                return False

        rerank_input = RerankInput.from_mapping(
            _require_mapping(capture.get("rerank_input"), "capture.rerank_input")
        )
        if r1.get("input_fingerprint") != rerank_input.fingerprint:
            return False
        if r1.get("candidate_set_fingerprint") != rerank_input.candidate_set_fingerprint:
            return False

        raw_candidates = _require_list(r1.get("candidates"), "r1.candidates")
        if len(raw_candidates) != candidate_count:
            return False
        restored_candidates: list[RerankedCandidate] = []
        expected_fields = {
            "candidate_id",
            "source",
            "original_rank",
            "reranked_rank",
            "original_score",
            "original_score_provenance",
            "rerank_score",
            "in_rerank_window",
            "revision",
            "checksum",
        }
        for expected_rank, raw in enumerate(raw_candidates, start=1):
            candidate = _require_mapping(raw, "r1 candidate")
            _strict_fields(candidate, expected_fields, "r1 candidate")
            rerank_score = candidate["rerank_score"]
            if isinstance(rerank_score, bool) or not isinstance(rerank_score, (int, float)):
                return False
            original_score = candidate["original_score"]
            if isinstance(original_score, bool) or not isinstance(
                original_score, (int, float)
            ):
                return False
            if candidate["reranked_rank"] != expected_rank:
                return False
            restored_candidates.append(
                RerankedCandidate(
                    candidate_id=_require_string(
                        candidate["candidate_id"], "r1 candidate.candidate_id"
                    ),
                    source=_require_string(candidate["source"], "r1 candidate.source"),
                    original_rank=_require_int(
                        candidate["original_rank"], "r1 candidate.original_rank"
                    ),
                    reranked_rank=_require_int(
                        candidate["reranked_rank"], "r1 candidate.reranked_rank"
                    ),
                    original_score=float(original_score),
                    original_score_provenance=_require_string(
                        candidate["original_score_provenance"],
                        "r1 candidate.original_score_provenance",
                    ),
                    rerank_score=float(rerank_score),
                    in_rerank_window=candidate["in_rerank_window"] is True,
                    revision=_nullable_string(
                        candidate["revision"], "r1 candidate.revision"
                    ),
                    checksum=_nullable_string(
                        candidate["checksum"], "r1 candidate.checksum"
                    ),
                )
            )

        reconstructed = RerankResult(
            candidates=tuple(restored_candidates),
            scorer_id=rerank_input.scorer_id,
            scorer_version=rerank_input.scorer_version,
            window_size=rerank_input.window_size,
            input_fingerprint=rerank_input.fingerprint,
            candidate_set_fingerprint=rerank_input.candidate_set_fingerprint,
        )
        return reconstructed.output_fingerprint == r1.get("output_fingerprint")
    except (
        CaptureReplayError,
        RerankingConfigurationError,
        KeyError,
        TypeError,
        ValueError,
    ):
        return False


def validate_pair(
    capture: Mapping[str, object],
    manifest: Mapping[str, object],
    r0: Mapping[str, object],
    r1: Mapping[str, object],
) -> dict[str, object]:
    """Validate paired-arm invariants without consulting Ground Truth."""
    validate_capture(capture)
    scorer = _validate_manifest_against_capture(capture, manifest)
    captured_candidates = _require_list(capture.get("candidates"), "capture.candidates")
    captured_by_id = {
        str(_require_mapping(item, "capture candidate")["candidate_id"]): _require_mapping(
            item, "capture candidate"
        )
        for item in captured_candidates
    }
    candidate_ids = list(captured_by_id)

    r0_candidates = _require_list(r0.get("candidates"), "r0.candidates")
    r1_candidates_raw = r1.get("candidates", [])
    r1_candidates = _require_list(r1_candidates_raw, "r1.candidates")

    gates: dict[str, bool] = {
        "V0_r0_integrity": _r0_integrity_valid(capture, r0),
        "V0_r1_integrity": _r1_integrity_valid(capture, r1),
        "V1_same_capture_fingerprint": (
            r0.get("capture_fingerprint")
            == r1.get("capture_fingerprint")
            == capture.get("capture_fingerprint")
        ),
        "V2_same_candidate_set_fingerprint": (
            r0.get("candidate_set_fingerprint")
            == r1.get("candidate_set_fingerprint")
            == capture.get("candidate_set_fingerprint")
        ),
        "V3_r0_is_exact_capture_order": r0_candidates == captured_candidates,
        "V4_candidate_identity_preserved": (
            [
                str(_require_mapping(item, "r0 candidate").get("candidate_id"))
                for item in r0_candidates
            ]
            == candidate_ids
            and sorted(
                str(_require_mapping(item, "r1 candidate").get("candidate_id"))
                for item in r1_candidates
            )
            == sorted(candidate_ids)
        ),
        "V5_original_evidence_preserved": _r1_original_evidence_preserved(
            captured_by_id, r1_candidates
        ),
        "V6_frozen_scorer_identity": _r1_scorer_matches(r1, scorer),
        "V7_frozen_query_serializer": _query_matches_protocol(capture),
        "V8_no_acquisition_dependency_in_r1": r1.get("replay_contract")
        == {
            "acquisition_dependency_exposed": False,
            "query_plan_mutation_exposed": False,
            "ground_truth_input_exposed": False,
            "candidate_admission_exposed": False,
        },
        "V9_no_gt_in_capture": _contains_forbidden_key(capture) is False,
        "V10_no_silent_fallback": (
            (not candidate_ids and r1.get("status") == "NOT_APPLICABLE")
            or (
                bool(candidate_ids)
                and r1.get("status") == "COMPLETE"
                and r1.get("scorer_invoked") is True
                and isinstance(r1.get("output_fingerprint"), str)
            )
        ),
    }
    status = "VALID" if all(gates.values()) else "INVALID"
    payload: dict[str, object] = {
        "schema_version": PAIR_SCHEMA_VERSION,
        "protocol": PROTOCOL,
        "status": status,
        "scenario_id": _require_mapping(capture.get("scenario"), "capture.scenario").get(
            "scenario_id"
        ),
        "capture_fingerprint": capture["capture_fingerprint"],
        "candidate_set_fingerprint": capture["candidate_set_fingerprint"],
        "candidate_count": len(candidate_ids),
        "gates": gates,
        "quality_evidence_used": False,
        "ground_truth_used": False,
    }
    payload["semantic_fingerprint"] = _fingerprint(payload)
    return payload


def _r1_original_evidence_preserved(
    captured_by_id: Mapping[str, Mapping[str, object]],
    r1_candidates: list[object],
) -> bool:
    if not captured_by_id:
        return not r1_candidates
    for item in r1_candidates:
        candidate = _require_mapping(item, "r1 candidate")
        candidate_id = str(candidate.get("candidate_id"))
        original = captured_by_id.get(candidate_id)
        if original is None:
            return False
        if (
            candidate.get("source") != original.get("source")
            or candidate.get("original_rank") != original.get("original_rank")
            or candidate.get("original_score") != original.get("original_score")
            or candidate.get("original_score_provenance")
            != original.get("original_score_provenance")
            or candidate.get("revision") != original.get("revision")
            or candidate.get("checksum") != original.get("checksum")
        ):
            return False
    return True


def _r1_scorer_matches(
    r1: Mapping[str, object], scorer: Mapping[str, object]
) -> bool:
    if r1.get("status") == "NOT_APPLICABLE":
        return r1.get("scorer_invoked") is False
    raw = r1.get("scorer")
    if not isinstance(raw, Mapping):
        return False
    return (
        raw.get("scorer_id") == scorer.get("scorer_id")
        and raw.get("scorer_version") == scorer.get("scorer_version")
        and raw.get("model_id") == scorer.get("model_id")
        and raw.get("model_revision") == scorer.get("model_revision")
        and raw.get("parameters") == scorer.get("parameters")
    )


def _query_matches_protocol(capture: Mapping[str, object]) -> bool:
    query = capture.get("query")
    return isinstance(query, Mapping) and (
        query.get("serializer_id") == QUERY_SERIALIZER_ID
        and str(query.get("serializer_version")) == QUERY_SERIALIZER_VERSION
        and isinstance(query.get("fingerprint"), str)
        and isinstance(query.get("text"), str)
    )


def _contains_forbidden_key(value: object) -> bool:
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            if str(raw_key).strip().lower() in _FORBIDDEN_KEYS:
                return True
            if _contains_forbidden_key(item):
                return True
    elif isinstance(value, list):
        return any(_contains_forbidden_key(item) for item in value)
    return False
