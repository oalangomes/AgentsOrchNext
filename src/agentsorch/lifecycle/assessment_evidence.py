"""Governed evidence aggregation and configured assessment gate predicates."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from agentsorch.context.resolution import EvidenceCandidate
from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    ConfiguredValidationResult,
    GateDefinition,
    GateEvaluation,
    SourceArtifact,
    StageDefinition,
    StageInstance,
)
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository

if TYPE_CHECKING:
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime


def input_evidence(
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
) -> tuple[EvidenceCandidate, ...]:
    """Project only configured current inputs and their durable validation facts."""
    refs = set(runtime._governed_input_artifact_refs(repository, state, definition, stage))
    artifacts = runtime._current_stage_candidates(repository, state, stage.id, definition)
    records = [item.to_mapping() for item in artifacts if item.id in refs]
    records.extend(item for item in state.source_artifact_refs if item.get("id") in refs)
    records.extend(
        item for item in state.configured_validation_refs if item.get("artifact_id") in refs
    )
    return tuple(
        EvidenceCandidate(
            id=str(item["id"]),
            content=json.dumps(item, sort_keys=True),
            provider="governed-inputs",
            source=str(item["id"]),
            source_ref=str(item["id"]),
            knowledge_type="governed-inputs",
            score=1.0,
            query_alignment_score=1.0,
            trust_level="trusted",
            exact_reference=True,
            metadata={"reused_governed_evidence": True},
        )
        for item in records
    )


def evaluate_assessment_predicate(
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
    candidates: tuple[ArtifactCandidate, ...],
    sources: tuple[SourceArtifact, ...],
    gate: GateDefinition,
) -> GateEvaluation | None:
    """Evaluate generic configured evidence predicates without external effects."""
    symbolic = set(gate.input_refs)
    outputs = tuple(item for item in candidates if item.stage_instance_id == stage.id)
    output_ids = {item.id for item in outputs}
    results = tuple(
        ConfiguredValidationResult.from_mapping(item)
        for item in state.configured_validation_refs
        if item.get("artifact_id") in output_ids
    )
    reasons: list[str] = []
    refs: tuple[str, ...] = ()
    outcome = "PASS"
    if "configured-validation-results" in symbolic:
        policy = runtime.catalog.policy(definition.execution_policy_ref)
        required = {str(item["capability"]) for item in policy.validations}
        recorded = {item.capability for item in results}
        reasons.extend(f"validation_missing:{cap}" for cap in sorted(required - recorded))
        reasons.extend(
            f"validation_unavailable:{item.capability}"
            for item in results
            if item.requirement == "required" and item.outcome == "UNAVAILABLE"
        )
        if reasons:
            outcome = "BLOCKED"
        failed = tuple(
            item for item in results if item.outcome == "FAIL" and item.requirement != "optional"
        )
        if failed:
            reasons.extend(f"validation_fail:{item.capability}" for item in failed)
            if outcome != "BLOCKED":
                outcome = "NEEDS_REVISION"
        refs = tuple(item.id for item in results)
    elif "governed-input-traceability" in symbolic:
        inputs = runtime._governed_input_artifact_refs(repository, state, definition, stage)
        by_contract = {
            f"{item.contract_id}@{item.contract_version}"
            for item in candidates
            if item.id in inputs
        }
        by_contract.update(
            f"{item.type}@{item.contract_version}" for item in sources if item.id in inputs
        )
        reasons.extend(
            f"required_input_missing:{ref}"
            for ref in definition.required_inputs
            if ref not in by_contract
        )
        contracts = tuple(
            runtime.catalog.contract(ref)
            for ref in definition.required_inputs
            if any(f"{item.contract_id}@{item.contract_version}" == ref for item in candidates)
        )
        reasons.extend(runtime._traceability_errors(contracts, candidates, sources))
        source_checksums = {
            str(item["id"]): item.get("checksum") for item in state.source_artifact_refs
        }
        reasons.extend(
            f"source_input_changed:{item.id}"
            for item in sources
            if item.id in inputs and source_checksums.get(item.id) != item.checksum
        )
        known_artifacts = {str(item["id"]) for item in state.artifact_refs}
        for candidate in candidates:
            referenced = candidate.provenance.get("input_artifact_refs", [])
            if isinstance(referenced, list) and not set(map(str, referenced)).issubset(
                known_artifacts | set(source_checksums)
            ):
                reasons.append(f"input_provenance_broken:{candidate.id}")
        governed = (
            runtime._governed_evidence_refs(state)
            | frozenset(inputs)
            | frozenset(item.id for item in results)
        )
        for candidate in outputs:
            evidence = candidate.payload.get("evidence_refs", [])
            if (
                not isinstance(evidence, list)
                or not evidence
                or not set(map(str, evidence)).issubset(governed)
            ):
                reasons.append("assessment_evidence_missing_or_not_governed")
        input_results = tuple(
            ConfiguredValidationResult.from_mapping(item)
            for item in state.configured_validation_refs
            if item.get("artifact_id") in inputs
        )
        for item in (*results, *input_results):
            if item.outcome in {"PASS", "FAIL"} and (
                not item.evidence_refs
                or not item.execution_ref
                or not item.execution_result_checksum
                or item.reason == "validation_evidence_invalid"
            ):
                reasons.append(f"validation_traceability_invalid:{item.id}")
        assessed_refs: set[str] = set()
        for assessment_output in outputs:
            raw_refs = assessment_output.payload.get("evidence_refs", [])
            if isinstance(raw_refs, list):
                assessed_refs.update(map(str, raw_refs))
        for candidate in candidates:
            producer_stage = (
                state.stage(candidate.stage_instance_id) if candidate.stage_instance_id else None
            )
            if producer_stage is None:
                continue
            producer_definition = runtime.catalog.lifecycle.stage(producer_stage.stage_id)
            if producer_definition.join != "all" or not candidate.provenance.get(
                "input_artifact_refs"
            ):
                continue
            supporting = {candidate.id}
            for item in input_results:
                if item.artifact_id == candidate.id:
                    supporting.update((item.id, *item.evidence_refs))
            if not supporting.intersection(assessed_refs):
                reasons.append(f"assessment_coverage_missing:{candidate.id}")
        for producer in runtime.catalog.lifecycle.stages:
            if (
                producer.join == "all"
                and set(producer.outputs).intersection(definition.required_inputs)
                and not runtime._current_join_satisfied(repository, state, producer)
            ):
                reasons.append("current_input_join_not_satisfied")
        outcome = "BLOCKED" if reasons else "PASS"
        refs = (*inputs, *(item.id for item in results), *(item.id for item in input_results))
    elif "unresolved-gaps" in symbolic:
        executions = {item.execution_id for item in outputs}
        reasons.extend(
            "rejected_gap_candidate"
            for event in repository.events.read_all()
            if event.type == "execution.output.rejected"
            and event.execution_id in executions
            and (
                "gap" in str(event.payload.get("diagnostic", ""))
                or "affected_scopes" in str(event.payload.get("diagnostic", ""))
            )
        )
        open_gaps = tuple(item for item in state.gap_refs if item.get("status") == "open")
        reasons.extend(f"unresolved_gap:{item['id']}" for item in open_gaps)
        reasons.extend(
            f"pending_action:{item['id']}"
            for item in state.pending_actions
            if item.get("status") != "resolved"
        )
        outcome = "BLOCKED" if reasons else "PASS"
        refs = tuple(str(item["id"]) for item in open_gaps)
    else:
        return None
    return GateEvaluation.create(
        gate=gate,
        stage_instance_id=stage.id,
        outcome=outcome,
        reasons=tuple(sorted(set(reasons))),
        evaluated_input_refs=refs,
        diagnostics=tuple(
            {"validation_ref": item.id, "outcome": item.outcome, "limitation": item.limitation}
            for item in results
        ),
    )


def validations_pending(
    runtime: ConfiguredLifecycleRuntime,
    state: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
) -> bool:
    """Report unfinished validation work without executing recovery effects."""
    required = {
        str(item["capability"])
        for item in runtime.catalog.policy(definition.execution_policy_ref).validations
    }
    candidates = [
        item
        for item in state.artifact_refs
        if item.get("stage_instance_id") == stage.id and item.get("status") != "superseded"
    ]
    return any(
        required
        - {
            str(item["capability"])
            for item in state.configured_validation_refs
            if item.get("artifact_id") == candidate["id"]
        }
        for candidate in candidates
    )
