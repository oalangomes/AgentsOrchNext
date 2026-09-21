"""Evaluator-only Ground Truth compiler for SAP Commerce benchmark v1."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from typing import Any

from .contracts import BENCHMARK_ID, SapBenchmarkContractError


_FORBIDDEN_PRIMARY_KEYS = frozenset(
    {
        "semantic_kind",
        "semantic_namespace",
        "sap_semantic_kind",
        "representation_kind",
        "backend_field",
    }
)


def compile_evaluator_annotations(spec: Mapping[str, Any]) -> dict[str, object]:
    """Compile arm-neutral EvidenceRequirements for evaluator-only use.

    V1 intentionally preserves fact-level selectors instead of collapsing
    requirements to source paths. A candidate must match an acceptable source
    *and* every frozen anchor for that alternative before it can prove the fact.
    The selectors remain evaluator-only and never participate in runtime query
    planning, retrieval, resolution, satisfaction, or ContextProjector behavior.
    """

    if spec.get("schema_version") != 1:
        raise SapBenchmarkContractError("Ground Truth schema_version must be 1")
    if spec.get("benchmark_id") != BENCHMARK_ID:
        raise SapBenchmarkContractError(
            f"Ground Truth benchmark_id must be {BENCHMARK_ID!r}"
        )
    raw_scenarios = spec.get("scenarios")
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise SapBenchmarkContractError("Ground Truth requires scenarios")

    scenarios: dict[str, object] = {}
    for raw_scenario in raw_scenarios:
        scenario = _mapping(raw_scenario, "scenario")
        scenario_id = _text(scenario.get("id"), "scenario.id")
        if scenario_id in scenarios:
            raise SapBenchmarkContractError(f"duplicate scenario id: {scenario_id!r}")
        family = _text(scenario.get("family"), f"{scenario_id}.family")
        demand = _text(scenario.get("demand"), f"{scenario_id}.demand")
        raw_requirements = scenario.get("requirements")
        if not isinstance(raw_requirements, list) or not raw_requirements:
            raise SapBenchmarkContractError(
                f"scenario {scenario_id!r} requires EvidenceRequirements"
            )

        evidence_requirements: list[dict[str, object]] = []
        for raw_requirement in raw_requirements:
            requirement = _mapping(
                raw_requirement,
                f"{scenario_id}.requirement",
            )
            forbidden = sorted(_FORBIDDEN_PRIMARY_KEYS.intersection(requirement))
            if forbidden:
                raise SapBenchmarkContractError(
                    f"primary requirement {scenario_id!r} contains "
                    f"representation-coupled fields: {forbidden}"
                )
            requirement_id = _text(
                requirement.get("id"),
                f"{scenario_id}.requirement.id",
            )
            if any(item["requirement_id"] == requirement_id for item in evidence_requirements):
                raise SapBenchmarkContractError(
                    f"duplicate requirement id {requirement_id!r} in {scenario_id!r}"
                )
            required = requirement.get("required")
            if not isinstance(required, bool):
                raise SapBenchmarkContractError(
                    f"{scenario_id}.{requirement_id}.required must be boolean"
                )
            fact = _mapping(
                requirement.get("fact"),
                f"{scenario_id}.{requirement_id}.fact",
            )
            description = _text(
                fact.get("description"),
                f"{scenario_id}.{requirement_id}.fact.description",
            )
            source_family = _text(
                requirement.get("source_family"),
                f"{scenario_id}.{requirement_id}.source_family",
            )
            sources = _sources(
                requirement.get("acceptable_sources"),
                f"{scenario_id}.{requirement_id}.acceptable_sources",
            )
            anchors = _anchors(
                requirement.get("anchors"),
                f"{scenario_id}.{requirement_id}.anchors",
            )
            if required and not sources:
                raise SapBenchmarkContractError(
                    f"required EvidenceRequirement {requirement_id!r} "
                    "must have frozen acceptable evidence alternatives"
                )
            if required and not anchors:
                raise SapBenchmarkContractError(
                    f"required EvidenceRequirement {requirement_id!r} "
                    "must have frozen fact anchors"
                )

            evidence_requirements.append(
                {
                    "requirement_id": requirement_id,
                    "required": required,
                    "fact": {"description": description},
                    "source_family": source_family,
                    "alternatives": [
                        {
                            "source": source,
                            "anchors": list(anchors),
                            "anchor_semantics": "all-of-case-sensitive",
                        }
                        for source in sources
                    ],
                }
            )

        scenarios[scenario_id] = {
            "family": family,
            "demand": demand,
            "evidence_requirements": evidence_requirements,
        }

    annotations: dict[str, object] = {
        "schema_version": 1,
        "benchmark_id": BENCHMARK_ID,
        "semantics": "arm-neutral-evidence-requirements-v2",
        "evidence_identity": "candidate-level-source-plus-anchors",
        "scenarios": scenarios,
    }
    annotations["annotation_fingerprint"] = annotation_fingerprint(annotations)
    return annotations

def annotation_fingerprint(value: Mapping[str, Any]) -> str:
    """Return a deterministic fingerprint without trusting an embedded value."""

    payload = {
        key: item
        for key, item in value.items()
        if key != "annotation_fingerprint"
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _anchors(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise SapBenchmarkContractError(f"{field} must be a non-empty list")
    anchors = tuple(_text(item, field) for item in value)
    if len(set(anchors)) != len(anchors):
        raise SapBenchmarkContractError(f"{field} contains duplicates")
    return anchors


def _sources(value: object, field: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise SapBenchmarkContractError(f"{field} must be a list")
    sources = tuple(_text(item, field) for item in value)
    if len(set(sources)) != len(sources):
        raise SapBenchmarkContractError(f"{field} contains duplicates")
    return sources


def _mapping(value: object, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SapBenchmarkContractError(f"{field} must be an object")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SapBenchmarkContractError(f"{field} must be a non-empty string")
    return value.strip()
