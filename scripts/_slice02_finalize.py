from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def write(path: str, content: str) -> None:
    (ROOT / path).write_text(content, encoding="utf-8")


def replace_once(path: str, old: str, new: str) -> None:
    text = read(path)
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"expected one match in {path}, got {count}: {old[:120]!r}")
    write(path, text.replace(old, new, 1))


def regex_once(path: str, pattern: str, replacement: str) -> None:
    text = read(path)
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.DOTALL)
    if count != 1:
        raise RuntimeError(f"expected one regex match in {path}, got {count}: {pattern[:120]!r}")
    write(path, updated)


# ---------------------------------------------------------------------------
# lifecycle_slice01.py: keep one generic runtime while hardening Slice 02.
# ---------------------------------------------------------------------------
PATH = "src/agentsorch/lifecycle_slice01.py"
replace_once(
    PATH,
    "from agentsorch.contracts import CanonicalContextState, Demand, ExecutionResult, content_checksum, stable_id",
    "from agentsorch.contracts import CanonicalContextState, Decision, Demand, ExecutionResult, content_checksum, stable_id",
)

# Restore the Slice-01 HumanInput invariant while allowing non-human pending
# actions (Decision) to remain blocking until explicitly resolved.
regex_once(
    PATH,
    r'''        if stage\.status == "blocked":\n            if self\._blocked_is_terminal\(state, stage\.id\):.*?        context_view = self\._project_context''',
    '''        blocked_with_pending_action = False
        if stage.status == "blocked":
            if self._blocked_is_terminal(state, stage.id):
                return Slice01AdvanceResult(admission=admission, state=state)
            active = [
                item
                for item in state.pending_actions
                if item.get("stage_instance_id") == stage.id and item.get("status") != "resolved"
            ]
            non_human = [item for item in active if item.get("type") != "human_input"]
            if non_human:
                return Slice01AdvanceResult(admission=admission, state=state)
            human_by_need = {
                str(item.get("context_need_id")): item for item in state.human_input_refs
            }
            evaluated_need_ids = {
                str(item.get("id"))
                for item in state.context_need_refs
                if any(
                    str(item.get("id")) == need_id
                    and str(human.get("id")) in _strings(item.get("evidence_refs", []))
                    for need_id, human in human_by_need.items()
                )
            }
            if active:
                blocked_with_pending_action = True
                if all(str(item.get("context_need_id")) in evaluated_need_ids for item in active):
                    return Slice01AdvanceResult(admission=admission, state=state)
            else:
                state = repository.append(
                    event_type="stage.ready",
                    payload={"stage_instance_id": stage.id, "reason": "block_recheck"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                )
                stage = state.stage(stage.id)
        state, needs, evidence = self._resolve_context(
            repository=repository,
            state=state,
            demand=demand,
            stage=stage,
            definition=definition,
            role=role,
            sources=sources,
            run_id=run_id,
            context_resolver=context_resolver,
        )
        required_unresolved = tuple(
            item
            for item in needs
            if item.requirement == "required" and item.status not in {"satisfied", "waived"}
        )
        if required_unresolved:
            for need in required_unresolved:
                if not any(
                    item.get("context_need_id") == need.id and item.get("status") != "resolved"
                    for item in state.pending_actions
                ):
                    pending: dict[str, object] = {
                        "id": stable_id("pending-action", {"need": need.id, "stage": stage.id}),
                        "type": "human_input",
                        "status": "open",
                        "context_need_id": need.id,
                        "stage_instance_id": stage.id,
                    }
                    state = repository.append(
                        event_type="pending.action.created",
                        payload={"pending_action": pending},
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        causation_id=need.id,
                    )
            if state.stage(stage.id).status != "blocked":
                state = repository.append(
                    event_type="stage.blocked",
                    payload={"stage_instance_id": stage.id, "reason": "unresolved_context"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                )
            return Slice01AdvanceResult(admission=admission, state=state)
        satisfied_by_need = {
            need.id: need.evidence_refs[0]
            for need in needs
            if need.status == "satisfied" and need.evidence_refs
        }
        for pending_action in state.pending_actions:
            need_id = str(pending_action.get("context_need_id", ""))
            if (
                pending_action.get("stage_instance_id") == stage.id
                and pending_action.get("status") != "resolved"
                and need_id in satisfied_by_need
            ):
                state = repository.append(
                    event_type="pending.action.resolved",
                    payload={
                        "pending_action_id": pending_action["id"],
                        "resolved_by": satisfied_by_need[need_id],
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=satisfied_by_need[need_id],
                )
        if blocked_with_pending_action:
            resolved_by = next(
                (
                    str(item.get("resolved_by"))
                    for item in state.pending_actions
                    if item.get("stage_instance_id") == stage.id
                    and item.get("status") == "resolved"
                    and item.get("resolved_by")
                ),
                stage.id,
            )
            state = repository.append(
                event_type="stage.ready",
                payload={"stage_instance_id": stage.id, "reason": "block_resolved"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=resolved_by,
            )
            stage = state.stage(stage.id)
        context_view = self._project_context''',
)

# Decision refs are governed inputs to an execution audit/provenance without
# pretending that a Decision is an Artifact.
replace_once(
    PATH,
    'provenance={"role_profile_ref": role.ref, "policy_ref": policy.id},',
    'provenance={"role_profile_ref": role.ref, "policy_ref": policy.id, "decision_refs": [str(item.get("id")) for item in state.decision_refs]},',
)

# A proposed organizational choice must block for a real Decision before any
# artifact proposal can become canonical.
replace_once(
    PATH,
    '''        state, _, _, proposal_errors = self._record_proposals(repository, state, stage, definition, contracts, result, run_id)\n''',
    '''        state, decision_pending = self._record_decision_candidates(\n            repository, state, stage, result, run_id\n        )\n        if decision_pending:\n            if state.stage(stage.id).status != "blocked":\n                state = repository.append(\n                    event_type="stage.blocked",\n                    payload={"stage_instance_id": stage.id, "reason": "human_decision_required"},\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=str(execution["id"]),\n                )\n            return Slice01AdvanceResult(admission=admission, state=state)\n        state, _, _, proposal_errors = self._record_proposals(\n            repository, state, stage, definition, contracts, result, run_id\n        )\n''',
)

# Only artifacts produced by the current StageInstance are approved by its
# completion gate. Approved upstream inputs are never re-approved downstream.
replace_once(
    PATH,
    '''                if validation is not None and validation.valid:\n                    state = repository.append(event_type="artifact.approved", payload={"artifact_id": candidate.id}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=str(execution["id"]), causation_id=terminal_gate.id)\n''',
    '''                if candidate.stage_instance_id == stage.id and validation is not None and validation.valid:\n                    state = repository.append(event_type="artifact.approved", payload={"artifact_id": candidate.id}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=str(execution["id"]), causation_id=terminal_gate.id)\n''',
)

# Selective correction, governed upstream applicability and cross-revisit
# artifact predecessor resolution.
regex_once(
    PATH,
    r'''    def _contracts_for_execution\(.*?    @staticmethod\n    def _validation_reports''',
    '''    def _contracts_for_execution(
        self, state: CanonicalDemandState, stage: StageInstance, definition: StageDefinition
    ) -> tuple[ArtifactContract, ...]:
        if not self._correction_needed(state, stage.id):
            return tuple(self.catalog.contract(ref) for ref in definition.outputs)
        validations = self._validation_reports(state)
        required: list[ArtifactContract] = []
        for output in definition.output_contracts:
            current = state.current_applicable_artifact_refs(stage.id, output.contract_ref)
            valid = (
                len(current) == 1
                and (report := validations.get(str(current[0].get("id")))) is not None
                and report.valid
            )
            if not valid:
                required.append(self.catalog.contract(output.contract_ref))
        if required:
            return tuple(required)

        # A gate can need revision even when JSON-schema validation passed
        # (for example traceability). Select the implicated output contract(s)
        # from governed diagnostics rather than creating an empty Envelope.
        implicated: list[ArtifactContract] = []
        for gate in reversed(state.gate_evaluations):
            if gate.stage_instance_id != stage.id or gate.outcome != "NEEDS_REVISION":
                continue
            rendered = " ".join(gate.reasons)
            for output in definition.output_contracts:
                if output.contract_ref in rendered and all(
                    item.id != self.catalog.contract(output.contract_ref).id for item in implicated
                ):
                    implicated.append(self.catalog.contract(output.contract_ref))
        if implicated:
            return tuple(implicated)
        return tuple(self.catalog.contract(ref) for ref in definition.outputs)

    def _governed_input_artifact_refs(
        self, state: CanonicalDemandState, definition: StageDefinition
    ) -> tuple[str, ...]:
        result: list[str] = []
        for source in state.source_artifact_refs:
            ref = f"{source.get('type')}@{source.get('contract_version')}"
            if ref in definition.required_inputs:
                result.append(str(source["id"]))
        for required_ref in definition.required_inputs:
            for producer in self.catalog.lifecycle.stages:
                if required_ref not in producer.outputs:
                    continue
                try:
                    producer_stage = state.current_applicable_stage_instance(producer.id, "")
                except ValueError:
                    continue
                current = state.current_applicable_artifact_refs(producer_stage.id, required_ref)
                approved = tuple(item for item in current if item.get("status") == "approved")
                if len(approved) > 1:
                    raise ValueError(f"multiple current approved artifacts for {required_ref}")
                if approved:
                    result.append(str(approved[0]["id"]))
        return tuple(sorted(set(result)))

    @staticmethod
    def _predecessor_artifact_ref(
        state: CanonicalDemandState, stage: StageInstance, contract_ref: str
    ) -> dict[str, object] | None:
        current = state.current_applicable_artifact_refs(stage.id, contract_ref)
        if len(current) > 1:
            raise ValueError(f"current artifact applicability is not unique for {contract_ref}")
        if current:
            return current[0]
        prior_id = stage.supersedes_stage_instance_ref
        while prior_id is not None:
            prior_stage = state.stage(prior_id)
            prior = state.current_applicable_artifact_refs(prior_stage.id, contract_ref)
            if len(prior) > 1:
                raise ValueError(f"historical artifact applicability is not unique for {contract_ref}")
            if prior:
                return prior[0]
            prior_id = prior_stage.supersedes_stage_instance_ref
        return None

    @staticmethod
    def _validation_reports''',
)

# Current Stage candidates contain only the current output set plus current
# approved upstream inputs. Historical/superseded upstream artifacts are not
# valid traceability targets.
regex_once(
    PATH,
    r'''    def _current_stage_candidates\(.*?    def _record_gap_candidates\(''',
    '''    def _current_stage_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_instance_id: str,
        definition: StageDefinition,
    ) -> tuple[ArtifactCandidate, ...]:
        wanted = set(self._governed_input_artifact_refs(state, definition))
        for output in definition.outputs:
            wanted.update(
                str(item["id"])
                for item in state.current_applicable_artifact_refs(stage_instance_id, output)
            )
        candidates: dict[str, ArtifactCandidate] = {}
        for event in repository.events.read_all():
            if event.type == "artifact.proposed":
                candidate = ArtifactCandidate.from_mapping(
                    _mapping(event.payload.get("artifact", {}))
                )
                if candidate.id in wanted:
                    candidates[candidate.id] = candidate
        return tuple(candidates[identifier] for identifier in sorted(candidates))

    @staticmethod
    def _governed_evidence_refs(state: CanonicalDemandState) -> frozenset[str]:
        refs = {str(item["id"]) for item in state.source_artifact_refs if item.get("id")}
        refs.update(state.approved_artifact_ids)
        refs.update(str(item["id"]) for item in state.human_input_refs if item.get("id"))
        refs.update(str(item["id"]) for item in state.decision_refs if item.get("id"))
        for view in state.context_view_refs:
            refs.update(_strings(view.get("evidence_refs", [])))
        return frozenset(refs)

    def _record_gap_candidates(''',
)

# Gap candidates must reference evidence that is already governed by the Demand.
replace_once(
    PATH,
    '''            try:\n                gap = Gap.create(\n                    type=str(proposal.get("type", "")), origin_stage_instance_ref=stage.id,\n                    affected_scope_refs=_strings(proposal.get("affected_scope_refs", [])),\n                    evidence_refs=_strings(proposal.get("evidence_refs", [])),\n                    provenance=_mapping(proposal.get("provenance", {})), causation_ref=execution_id,\n                )\n''',
    '''            evidence_refs = _strings(proposal.get("evidence_refs", []))\n            unknown_evidence = tuple(\n                ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state)\n            )\n            if unknown_evidence:\n                state = repository.append(\n                    event_type="execution.output.rejected",\n                    payload={\n                        "execution_id": execution_id,\n                        "diagnostic": "gap_evidence_not_governed:" + ",".join(unknown_evidence),\n                        "output_checksum": content_checksum(proposal),\n                    },\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n                continue\n            try:\n                gap = Gap.create(\n                    type=str(proposal.get("type", "")),\n                    origin_stage_instance_ref=stage.id,\n                    affected_scope_refs=_strings(proposal.get("affected_scope_refs", [])),\n                    evidence_refs=evidence_refs,\n                    provenance=_mapping(proposal.get("provenance", {})),\n                    causation_ref=execution_id,\n                )\n''',
)

replace_once(
    PATH,
    '''                    and gap.status == "open" and gap.evidence_refs\n''',
    '''                    and gap.status == "open"\n                    and gap.evidence_refs\n                    and set(gap.evidence_refs).issubset(self._governed_evidence_refs(state))\n''',
)

# Cross-StageInstance revisions supersede the prior applicable revision; local
# corrections still prefer the current artifact from the same StageInstance.
replace_once(
    PATH,
    '''                prior_refs = state.current_applicable_artifact_refs(stage.id, ref) if state.state_schema_version >= 5 else ()\n                prior = prior_refs[0] if len(prior_refs) == 1 else None\n                revision = int(str(prior.get("artifact_revision", 1))) + 1 if prior is not None else 1\n''',
    '''                prior = (\n                    self._predecessor_artifact_ref(state, stage, ref)\n                    if state.state_schema_version >= 5\n                    else None\n                )\n                revision = (\n                    int(str(prior.get("artifact_revision", 1))) + 1\n                    if prior is not None\n                    else 1\n                )\n''',
)

# Cardinality/missing-output validation is per execution contract. During a
# selective correction, already-valid sibling outputs remain in the Stage's
# current artifact set and are not required to be re-emitted.
replace_once(
    PATH,
    '''        for output in definition.output_contracts:\n            count = counts.get(output.contract_ref, 0)\n            if count == 0:\n                errors.append(f"required_output_missing:{output.contract_ref}")\n            if output.cardinality == "singleton" and count > 1:\n                errors.append(f"duplicate_singleton_output:{output.contract_ref}")\n''',
    '''        for contract in contracts:\n            ref = f"{contract.id}@{contract.version}"\n            output = definition.output_contract(ref)\n            count = counts.get(ref, 0)\n            if count == 0:\n                errors.append(f"required_output_missing:{ref}")\n            if output.cardinality == "singleton" and count > 1:\n                errors.append(f"duplicate_singleton_output:{ref}")\n''',
)

# Insert Decision and explicit Gap-resolution APIs before HumanInput recording.
replace_once(
    PATH,
    '''        return Slice01AdvanceResult(admission=admission, state=state)\n    def record_human_input''',
    '''        return Slice01AdvanceResult(admission=admission, state=state)\n\n    def _record_decision_candidates(\n        self,\n        repository: DemandRepository,\n        state: CanonicalDemandState,\n        stage: StageInstance,\n        result: ExecutionResult,\n        run_id: str,\n    ) -> tuple[CanonicalDemandState, bool]:\n        raw = result.outputs.get("decision_candidates", result.outputs.get("decision_candidate", []))\n        proposals = _mappings(raw) if isinstance(raw, (list, tuple)) else (_mapping(raw),)\n        execution_id = str(state.execution_refs[-1]["id"])\n        pending = False\n        for proposal in proposals:\n            if not proposal:\n                continue\n            statement = str(proposal.get("statement", "")).strip()\n            if not statement:\n                state = repository.append(\n                    event_type="execution.output.rejected",\n                    payload={\n                        "execution_id": execution_id,\n                        "diagnostic": "decision_candidate_statement_missing",\n                        "output_checksum": content_checksum(proposal),\n                    },\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n                continue\n            action_id = stable_id(\n                "pending-action",\n                {"stage": stage.id, "type": "human_decision", "statement": statement},\n            )\n            action = {\n                "id": action_id,\n                "type": "human_decision",\n                "status": "open",\n                "stage_instance_id": stage.id,\n                "candidate_statement": statement,\n                "evidence_refs": list(_strings(proposal.get("evidence_refs", []))),\n            }\n            if not any(\n                item.get("id") == action_id and item.get("status") != "resolved"\n                for item in state.pending_actions\n            ):\n                state = repository.append(\n                    event_type="pending.action.created",\n                    payload={"pending_action": action},\n                    run_id=run_id,\n                    lifecycle_instance_id=state.lifecycle_instance.id,\n                    stage_instance_id=stage.id,\n                    execution_id=execution_id,\n                    causation_id=execution_id,\n                )\n            pending = True\n        return state, pending\n\n    def record_decision(\n        self,\n        *,\n        demand_id: str,\n        run_id: str,\n        pending_action_id: str,\n        statement: str,\n        made_by: str,\n        evidence_refs: tuple[str, ...] = (),\n    ) -> CanonicalDemandState:\n        repository = DemandRepository(self.workspace, demand_id)\n        state = repository.current()\n        action = next(\n            (\n                item\n                for item in state.pending_actions\n                if item.get("id") == pending_action_id\n                and item.get("type") == "human_decision"\n                and item.get("status") != "resolved"\n            ),\n            None,\n        )\n        if action is None:\n            raise ValueError("unknown open human_decision PendingAction")\n        unknown = tuple(ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state))\n        if unknown:\n            raise ValueError(f"Decision evidence is not governed: {unknown!r}")\n        decision = Decision(\n            id=stable_id(\n                "decision",\n                {\n                    "pending_action_id": pending_action_id,\n                    "statement": statement,\n                    "made_by": made_by,\n                    "evidence_refs": list(evidence_refs),\n                },\n            ),\n            statement=statement,\n            made_by=made_by,\n            evidence_refs=evidence_refs,\n        )\n        stage_instance_id = str(action["stage_instance_id"])\n        state = repository.append(\n            event_type="decision.recorded",\n            payload={"decision": decision.to_mapping()},\n            run_id=run_id,\n            lifecycle_instance_id=state.lifecycle_instance.id,\n            stage_instance_id=stage_instance_id,\n            causation_id=pending_action_id,\n        )\n        return repository.append(\n            event_type="pending.action.resolved",\n            payload={"pending_action_id": pending_action_id, "resolved_by": decision.id},\n            run_id=run_id,\n            lifecycle_instance_id=state.lifecycle_instance.id,\n            stage_instance_id=stage_instance_id,\n            causation_id=decision.id,\n        )\n\n    def resolve_gap(\n        self, *, demand_id: str, run_id: str, gap_id: str, resolved_by_ref: str\n    ) -> CanonicalDemandState:\n        repository = DemandRepository(self.workspace, demand_id)\n        state = repository.current()\n        gap = next(\n            (item for item in state.gap_refs if item.get("id") == gap_id and item.get("status") == "open"),\n            None,\n        )\n        if gap is None:\n            raise ValueError("unknown open Gap")\n        return repository.append(\n            event_type="gap.resolved",\n            payload={"gap_id": gap_id},\n            run_id=run_id,\n            lifecycle_instance_id=state.lifecycle_instance.id,\n            stage_instance_id=str(gap["origin_stage_instance_ref"]),\n            causation_id=resolved_by_ref,\n        )\n\n    def record_human_input''',
)

# ---------------------------------------------------------------------------
# lifecycle_state.py: Decision refs are first-class in CDS v5 and replay.
# ---------------------------------------------------------------------------
PATH = "src/agentsorch/lifecycle_state.py"
replace_once(
    PATH,
    "from agentsorch.contracts import Demand, content_checksum, utc_now",
    "from agentsorch.contracts import Decision, Demand, content_checksum, utc_now",
)
replace_once(PATH, '        "human.input.recorded",\n', '        "human.input.recorded",\n        "decision.recorded",\n')
replace_once(
    PATH,
    "    human_input_refs: tuple[dict[str, object], ...] = ()\n    context_view_refs:",
    "    human_input_refs: tuple[dict[str, object], ...] = ()\n    decision_refs: tuple[dict[str, object], ...] = ()\n    context_view_refs:",
)
replace_once(
    PATH,
    '            human_input_refs=_mapping_tuple(data.get("human_input_refs", [])),\n            context_view_refs=',
    '            human_input_refs=_mapping_tuple(data.get("human_input_refs", [])),\n            decision_refs=_mapping_tuple(data.get("decision_refs", [])),\n            context_view_refs=',
)
replace_once(
    PATH,
    '            data.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses)})\n',
    '            data.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses), "decision_refs": list(self.decision_refs)})\n',
)
replace_once(
    PATH,
    '            semantic.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses)})\n',
    '            semantic.update({"gap_refs": list(self.gap_refs), "transition_uses": list(self.transition_uses), "decision_refs": list(self.decision_refs)})\n',
)
replace_once(
    PATH,
    "        human_inputs = state.human_input_refs\n        context_views = state.context_view_refs",
    "        human_inputs = state.human_input_refs\n        decisions = state.decision_refs\n        context_views = state.context_view_refs",
)
replace_once(
    PATH,
    '''        elif event.type == "human.input.recorded":\n            human_inputs = _append_unique_mapping(\n                human_inputs, _mapping(event.payload.get("human_input", {})), key="id"\n            )\n        elif event.type == "context.view.recorded":\n''',
    '''        elif event.type == "human.input.recorded":\n            human_inputs = _append_unique_mapping(\n                human_inputs, _mapping(event.payload.get("human_input", {})), key="id"\n            )\n        elif event.type == "decision.recorded":\n            decision = Decision.from_mapping(_mapping(event.payload.get("decision", {})))\n            decisions = _append_unique_mapping(decisions, decision.to_mapping(), key="id")\n        elif event.type == "context.view.recorded":\n''',
)
replace_once(
    PATH,
    "            human_input_refs=human_inputs,\n            context_view_refs=context_views,",
    "            human_input_refs=human_inputs,\n            decision_refs=decisions,\n            context_view_refs=context_views,",
)

# ---------------------------------------------------------------------------
# lifecycle_canonical.py: publish/read the versions the runtime now writes.
# ---------------------------------------------------------------------------
PATH = "src/agentsorch/lifecycle_canonical.py"
regex_once(
    PATH,
    r'''def to_canonical_gate_definition\(gate: GateDefinition\) -> dict\[str, object\]:.*?def from_canonical_gate_definition\(mapping: Mapping\[str, object\]\) -> GateDefinition:\n    validate_canonical_contract\("gate-definition\.schema\.json", mapping\)\n    return GateDefinition\.from_mapping\(mapping\)''',
    '''def to_canonical_gate_definition(gate: GateDefinition) -> dict[str, object]:
    """Serialize the gate without erasing v2 Gap semantics."""

    canonical: dict[str, object] = {
        "schema_version": gate.schema_version,
        "id": gate.id,
        "kind": gate.kind,
        "aggregation": gate.aggregation,
        "input_refs": list(gate.input_refs),
    }
    if gate.threshold is not None:
        canonical["threshold"] = gate.threshold
    if gate.schema_version == 2:
        canonical["gap_type"] = gate.gap_type
    validate_canonical_contract(
        "gate-definition.schema.json", canonical, version=gate.schema_version
    )
    return canonical


def from_canonical_gate_definition(mapping: Mapping[str, object]) -> GateDefinition:
    version = int(str(mapping.get("schema_version", 1)))
    validate_canonical_contract("gate-definition.schema.json", mapping, version=version)
    return GateDefinition.from_mapping(mapping)''',
)

replace_once(
    PATH,
    "    if stage.schema_version in {2, 3}:\n        mapping[\"output_contracts\"] = [item.to_mapping() for item in stage.output_contracts]\n        mapping[\"max_correction_attempts\"] = stage.max_correction_attempts\n    if stage.schema_version == 3:\n        mapping[\"context_need_kinds\"] = list(stage.context_need_kinds)\n",
    "    if stage.schema_version in {2, 3, 4}:\n        mapping[\"output_contracts\"] = [item.to_mapping() for item in stage.output_contracts]\n        mapping[\"max_correction_attempts\"] = stage.max_correction_attempts\n    if stage.schema_version in {3, 4}:\n        mapping[\"context_need_kinds\"] = list(stage.context_need_kinds)\n    if stage.schema_version == 4:\n        mapping[\"outcome_gate_refs\"] = {outcome: list(refs) for outcome, refs in stage.outcome_gate_refs.items()}\n",
)
replace_once(
    PATH,
    "version in {1, 2, 3}",
    "version in {1, 2, 3, 4}",
)

# Native CDS v5 branch before the existing v4 projection.
replace_once(
    PATH,
    "    if state.state_schema_version >= 4:\n        return {\n            \"schema_version\": 4,",
    "    if state.state_schema_version == 5:\n        return {\n            \"schema_version\": 5,\n            \"state_schema_version\": 5,\n            \"demand_id\": state.demand_id,\n            \"lifecycle_instance\": state.lifecycle_instance.to_mapping(),\n            \"state_version\": state.state_version,\n            \"event_sequence\": state.event_sequence,\n            \"status\": state.demand_status,\n            \"run_ids\": list(state.run_ids),\n            \"source_artifact_refs\": list(state.source_artifact_refs),\n            \"stage_instances\": [item.to_mapping() for item in state.stage_instances],\n            \"execution_refs\": list(state.execution_refs),\n            \"artifact_refs\": list(state.artifact_refs),\n            \"validation_refs\": list(state.validation_refs),\n            \"approved_artifact_ids\": list(state.approved_artifact_ids),\n            \"gate_evaluations\": [item.to_mapping() for item in state.gate_evaluations],\n            \"stage_outcomes\": [item.to_mapping() for item in state.stage_outcomes],\n            \"transitions\": [item.to_mapping() for item in state.transitions],\n            \"legacy_event_refs\": list(state.legacy_event_refs),\n            \"legacy_receipt_refs\": list(state.legacy_receipt_refs),\n            \"implementation_units\": list(state.implementation_units),\n            \"context_need_refs\": list(state.context_need_refs),\n            \"pending_actions\": list(state.pending_actions),\n            \"human_input_refs\": list(state.human_input_refs),\n            \"decision_refs\": list(state.decision_refs),\n            \"context_view_refs\": list(state.context_view_refs),\n            \"correction_attempts\": list(state.correction_attempts),\n            \"gap_refs\": list(state.gap_refs),\n            \"transition_uses\": list(state.transition_uses),\n            \"updated_at\": state.updated_at,\n            \"checksum\": state.checksum,\n            \"semantic_checksum\": state.semantic_checksum,\n            \"last_event_sequence\": last_event_sequence,\n        }\n    if state.state_schema_version == 4:\n        return {\n            \"schema_version\": 4,",
)
replace_once(
    PATH,
    '''    if version == 4:\n        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=4)\n        return dict(mapping)\n    raise ValueError''',
    '''    if version == 4:\n        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=4)\n        return dict(mapping)\n    if version == 5:\n        validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=5)\n        return dict(mapping)\n    raise ValueError''',
)

# LifecycleDefinition v3 preserves TransitionDefinition v2 policy.
regex_once(
    PATH,
    r'''def to_canonical_lifecycle_definition\(definition: LifecycleDefinition\) -> dict\[str, object\]:.*?    return mapping\n\n\ndef to_canonical_gate_evaluation''',
    '''def to_canonical_lifecycle_definition(definition: LifecycleDefinition) -> dict[str, object]:
    """Adapt routing without erasing bounded-loop policy."""

    terminal_outcomes = tuple(
        dict.fromkeys(
            str(transition.terminal_status)
            for transition in definition.transitions
            if transition.terminal_status is not None
        )
    )
    if not terminal_outcomes:
        raise ValueError("canonical lifecycle requires at least one terminal outcome")
    transitions: list[dict[str, object]] = []
    for transition in definition.transitions:
        item: dict[str, object] = {
            "from": transition.from_stage_id,
            "outcome": transition.outcome,
            "to": transition.target_stage_id or str(transition.terminal_status),
        }
        if transition.schema_version == 2:
            item.update(
                {
                    "schema_version": 2,
                    "scope_strategy": transition.scope_strategy,
                }
            )
            if transition.max_uses is not None:
                item["max_uses"] = transition.max_uses
        transitions.append(item)
    mapping: dict[str, object] = {
        "schema_version": definition.schema_version,
        "id": definition.id,
        "version": definition.version,
        "entry_stage": definition.entry_stage,
        "stages": [stage.id for stage in definition.stages],
        "terminal_outcomes": list(terminal_outcomes),
        "transitions": transitions,
    }
    if definition.schema_version in {2, 3}:
        mapping["entry"] = {
            "required_source_artifacts": [
                item.to_mapping() for item in definition.entry_requirements
            ]
        }
        validate_canonical_contract(
            "lifecycle-definition.schema.json", mapping, version=definition.schema_version
        )
    return mapping


def to_canonical_gate_evaluation''',
)

# ---------------------------------------------------------------------------
# CDS v5 schema: Decision refs are strict and required in the native v5 state.
# ---------------------------------------------------------------------------
schema_path = ROOT / "docs/schemas/v5/canonical-demand-state.schema.json"
schema = json.loads(schema_path.read_text(encoding="utf-8"))
required = schema["required"]
if "decision_refs" not in required:
    insert_at = required.index("context_view_refs")
    required.insert(insert_at, "decision_refs")
schema["properties"]["decision_refs"] = {
    "type": "array",
    "items": {"$ref": "#/$defs/decision_ref"},
}
schema["$defs"]["decision_ref"] = {
    "type": "object",
    "required": ["id", "statement", "made_by", "evidence_refs", "status", "created_at"],
    "properties": {
        "id": {"type": "string"},
        "statement": {"type": "string"},
        "made_by": {"type": "string"},
        "evidence_refs": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string"},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}
schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")

print("Slice 02 hardening patch applied")
