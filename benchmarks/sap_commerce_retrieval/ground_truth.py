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
    """Compile arm-neutral EvidenceRequirements to ADR-0034 annotations.

    The resulting annotations contain concrete acceptable source identities only
    for evaluator use. They are never runtime/query inputs.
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

        satisfying_sources: dict[str, list[str]] = {}
        requirement_facts: dict[str, object] = {}
        source_families: dict[str, str] = {}
        supporting_sources: dict[str, list[str]] = {}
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
            if requirement_id in requirement_facts:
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
            if required and not sources:
                raise SapBenchmarkContractError(
                    f"required EvidenceRequirement {requirement_id!r} "
                    "must have frozen acceptable evidence alternatives"
                )

            requirement_facts[requirement_id] = {
                "description": description,
                "required": required,
            }
            source_families[requirement_id] = source_family
            if required:
                satisfying_sources[requirement_id] = list(sources)
            elif sources:
                supporting_sources[requirement_id] = list(sources)

        scenarios[scenario_id] = {
            "family": family,
            "demand": demand,
            "satisfying_sources": satisfying_sources,
            "requirement_facts": requirement_facts,
            "source_families": source_families,
            "supporting_sources": supporting_sources,
        }

    annotations: dict[str, object] = {
        "schema_version": 1,
        "benchmark_id": BENCHMARK_ID,
        "semantics": "arm-neutral-evidence-requirements-v1",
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
