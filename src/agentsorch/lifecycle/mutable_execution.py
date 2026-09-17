"""Proposal-only mutable execution through the existing configured lifecycle."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from agentsorch.context.resolution import ContextResolver, EvidenceCandidate
from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.execution.mutable import (
    DeterministicMutableFake,
    LocalMutableSource,
    MutableCapabilities,
    MutablePolicyViolation,
    MutableSourceRequest,
    StagingWorkspaceExecutor,
    scope_contains,
)
from agentsorch.lifecycle.canonical import to_canonical_execution_context_envelope
from agentsorch.lifecycle.definitions import (
    ArtifactCandidate,
    ExecutionContextEnvelope,
    StageDefinition,
    StageInstance,
    ValidationReport,
)
from agentsorch.lifecycle.execution_attempts import ExecutionAttemptStore, execute_with_heartbeat
from agentsorch.lifecycle.state import CanonicalDemandState, DemandRepository
from agentsorch.state import StateConflictError

if TYPE_CHECKING:
    from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime, LifecycleContextView


def handoff_inputs(
    runtime: ConfiguredLifecycleRuntime,
    repository: DemandRepository,
    state: CanonicalDemandState,
    stage: StageInstance,
    definition: StageDefinition,
) -> tuple[ArtifactCandidate, ...]:
    """Return current governed handoff artifacts for mutable execution."""
    policy = runtime.catalog.policy(definition.execution_policy_ref).mutable_execution
    if policy is None or not runtime.is_stage_instance_applicable(repository, state, stage):
        raise MutablePolicyViolation("noncurrent_mutable_stage")
    refs = runtime._governed_input_artifact_refs(repository, state, definition, stage)
    artifacts = tuple(
        ArtifactCandidate.from_mapping(cast(dict[str, object], event.payload["artifact"]))
        for event in repository.events.read_all()
        if event.type == "artifact.proposed"
        and cast(dict[str, object], event.payload["artifact"]).get("id") in refs
    )
    by_contract = {f"{item.contract_id}@{item.contract_version}": item for item in artifacts}
    if not set(definition.required_inputs).issubset(by_contract):
        raise MutablePolicyViolation("current_approved_input_missing")
    handoff = by_contract[policy.handoff_contract_ref]
    if handoff.payload.get(policy.scope_field) != stage.scope_ref:
        raise MutablePolicyViolation("handoff_scope_mismatch")
    if {"type": "scoped-to", "target_ref": stage.scope_ref} not in handoff.relations:
        raise MutablePolicyViolation("handoff_scope_relation_missing")
    for producer in runtime.catalog.lifecycle.stages:
        if policy.handoff_contract_ref in producer.outputs and producer.join == "all":
            if not runtime._current_join_satisfied(repository, state, producer):
                raise MutablePolicyViolation("upstream_join_not_satisfied")
            for sibling in runtime.current_applicable_stage_instances_for_execution(
                repository, state, producer.id
            ):
                current = state.current_applicable_artifact_refs(
                    sibling.id, policy.handoff_contract_ref
                )
                if len(current) != 1 or current[0].get("status") != "approved":
                    raise MutablePolicyViolation("upstream_handoff_not_current_approved")
    return (handoff, *(item for item in artifacts if item.id != handoff.id))


def handoff_evidence(artifacts: tuple[ArtifactCandidate, ...]) -> tuple[EvidenceCandidate, ...]:
    """Project governed handoff artifacts into ContextView evidence."""
    return tuple(
        EvidenceCandidate(
            id=item.id,
            content=json.dumps(item.payload, sort_keys=True),
            provider="governed-artifact",
            source=item.id,
            source_ref=item.id,
            knowledge_type="handoff",
            score=1.0,
            query_alignment_score=1.0,
            checksum=item.checksum,
            trust_level="trusted",
            source_type="artifact",
            metadata={"reused_governed_evidence": True},
        )
        for item in artifacts
    )


def restricted_resolver(resolver: ContextResolver) -> ContextResolver:
    """Narrow provider eligibility through existing resolver contracts.

    Explicit references/reuse remain available. No discovery/targeted-search
    fallback is granted by the mutable caller. Need satisfaction is unchanged.
    """
    return ContextResolver(
        providers={
            key: replace(
                value,
                enabled=value.enabled
                and bool({"reference", "repository_source"} & set(value.capabilities)),
                capabilities=tuple(
                    cap for cap in value.capabilities if cap not in {"discovery", "targeted"}
                ),
            )
            for key, value in resolver.providers.items()
        },
        policy=resolver.policy,
        knowledge_manifest=resolver.knowledge_manifest,
        query_planning=resolver.query_planning,
        query_translator=resolver.query_translator,
    )


def recover_staged_mutable_execution(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    state: CanonicalDemandState,
    store: ExecutionAttemptStore,
    run_id: str,
    request: MutableSourceRequest,
) -> CanonicalDemandState:
    """Recover a prepared mutable completion without invoking its executor."""

    candidate = None
    for possible_stage in runtime.current_applicable_stage_instances_for_execution(
        repository, state
    ):
        possible_definition = runtime.catalog.lifecycle.stage(possible_stage.stage_id)
        possible_policy = runtime.catalog.policy(
            possible_definition.execution_policy_ref
        )
        possible_attempt = store.latest(possible_stage.id)
        if (
            possible_stage.status == "running"
            and possible_policy.mutable_execution is not None
            and possible_attempt is not None
            and possible_attempt.status == "active"
            and possible_attempt.phase == "executing"
            and possible_attempt.accepted_result is not None
        ):
            candidate = (
                possible_stage,
                possible_definition,
                possible_policy,
                possible_attempt,
            )
            break
    if candidate is None:
        return state
    stage, definition, policy, attempt = candidate
    try:
        record = repository.read_mutable_execution_preparation(attempt_id=attempt.id)
    except FileNotFoundError:
        # Older and deterministic-fake attempts have no external-staging
        # preparation and retain the existing conservative lease recovery.
        return state
    raw_envelope = record.get("envelope")
    raw_execution = record.get("execution")
    raw_currentness = record.get("currentness")
    if not isinstance(raw_envelope, Mapping) or not isinstance(raw_execution, Mapping):
        raise MutablePolicyViolation("mutable_preparation_invalid")
    if not isinstance(raw_currentness, Mapping):
        raise MutablePolicyViolation("mutable_preparation_currentness_invalid")
    envelope = ExecutionContextEnvelope.from_mapping(raw_envelope)
    execution = {str(key): value for key, value in raw_execution.items()}
    currentness = {str(key): value for key, value in raw_currentness.items()}
    if (
        envelope.execution_id != execution.get("id")
        or envelope.stage_instance_id != stage.id
        or envelope.demand_id != state.demand_id
        or envelope.lifecycle_instance_id != state.lifecycle_instance.id
        or envelope.provenance.get("execution_attempt_ref") != attempt.id
        or record.get("run_id") != envelope.run_id
    ):
        raise MutablePolicyViolation("mutable_preparation_correlation_mismatch")
    binding = runtime.catalog.binding(str(execution.get("binding_id", "")))
    if (
        binding.id not in policy.eligible_binding_refs
        or execution.get("binding_capabilities") != list(binding.capabilities)
        or execution.get("binding_implementation_kind") != binding.implementation_kind
        or not set(policy.required_capabilities).issubset(binding.capabilities)
    ):
        raise MutablePolicyViolation("mutable_preparation_binding_changed")
    expected_policy_checksum = content_checksum(policy.to_mapping())
    expected_needs = currentness.get("context_need_refs")
    raw_inputs = currentness.get("input_refs")
    if (
        currentness.get("execution_mode") != "external_staging"
        or not isinstance(expected_needs, list)
        or not isinstance(raw_inputs, list)
    ):
        raise MutablePolicyViolation("mutable_preparation_currentness_invalid")
    expected_inputs = tuple(str(item) for item in raw_inputs)

    def guard(current: CanonicalDemandState) -> None:
        current_stage = current.stage(stage.id)
        needs = [
            item
            for item in current.context_need_refs
            if item.get("stage_instance_id") == stage.id
        ]
        views = [
            item
            for item in current.context_view_refs
            if item.get("stage_instance_ref") == stage.id
        ]
        actual_inputs = handoff_inputs(
            runtime, repository, current, current_stage, definition
        )
        if (
            current_stage.status != "running"
            or needs != expected_needs
            or not views
            or views[-1].get("checksum") != envelope.context_view_checksum
            or tuple(item.id for item in actual_inputs) != expected_inputs
            or currentness.get("effective_policy_checksum")
            != expected_policy_checksum
            or envelope.provenance.get("effective_policy_checksum")
            != expected_policy_checksum
            or any(
                need.get("requirement") == "required"
                and need.get("status") not in {"satisfied", "waived"}
                for need in needs
            )
        ):
            raise MutablePolicyViolation("mutable_recovery_currentness_changed")

    source = request.adapter
    mutable = policy.mutable_execution
    assert mutable is not None
    with source.locked(allow_isolated_parallel=mutable.allow_isolated_parallel):
        if (
            source.source_ref != currentness.get("source_ref")
            or source.workspace_ref != currentness.get("canonical_workspace_ref")
            or tuple(request.read_scope) != envelope.read_scope
            or tuple(request.write_scope) != envelope.write_scope
            or (
                request.expected_base_revision is not None
                and request.expected_base_revision != envelope.base_revision
            )
        ):
            raise MutablePolicyViolation("mutable_recovery_source_changed")
        accepted_mapping = attempt.accepted_result
        if accepted_mapping is None:
            raise MutablePolicyViolation("mutable_recovery_result_missing")
        accepted = ExecutionResult.from_mapping(accepted_mapping)
        execution.update(
            {
                "status": accepted.status,
                "result_checksum": content_checksum(accepted_mapping),
            }
        )

        def promote() -> None:
            if accepted.status != "succeeded":
                return
            if not accepted.evidence:
                raise MutablePolicyViolation("mutable_change_evidence_missing")
            source.promote(dict(accepted.evidence[0]))

        state = store.recover_staged_result(
            repository=repository,
            attempt=attempt,
            execution=execution,
            expected_semantic_checksum=envelope.base_state_checksum,
            run_id=envelope.run_id,
            lifecycle_instance_id=envelope.lifecycle_instance_id,
            stage_instance_id=stage.id,
            causation_id=envelope.context_view_ref,
            current_guard=guard,
            before_record=promote,
        )
    if accepted.status != "succeeded":
        return repository.append(
            event_type="stage.blocked",
            payload={
                "stage_instance_id": stage.id,
                "reason": "mutable_policy_violation"
                if accepted.status == "policy_violation"
                else "mutable_execution_unsuccessful",
            },
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            execution_id=envelope.execution_id,
        )
    return state


class _GuardedProposals:
    def __init__(
        self, repository: DemandRepository, guard: Callable[[CanonicalDemandState], None]
    ) -> None:
        """Initialize the _GuardedProposals."""
        self.repository = repository
        self.guard = guard

    def append(
        self,
        *,
        event_type: str,
        payload: Mapping[str, object],
        run_id: str,
        lifecycle_instance_id: str | None = None,
        stage_instance_id: str | None = None,
        execution_id: str | None = None,
        causation_id: str | None = None,
    ) -> CanonicalDemandState:
        """Append one governed Demand event."""
        return self.repository.append_if_semantic_checksum(
            expected_semantic_checksum="",
            current_guard=self.guard,
            event_type=event_type,
            payload=payload,
            run_id=run_id,
            lifecycle_instance_id=lifecycle_instance_id,
            stage_instance_id=stage_instance_id,
            execution_id=execution_id,
            causation_id=causation_id,
        )


@dataclass
class _MutableTarget:
    fake: DeterministicMutableFake
    capabilities: MutableCapabilities
    normalize: Callable[[ExecutionResult], ExecutionResult]

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        """Execute the configured operation."""
        transport = deepcopy(envelope)
        before = deepcopy(transport.to_mapping())
        try:
            raw = self.fake.execute_mutable(transport, self.capabilities)
            if transport.to_mapping() != before:
                raise MutablePolicyViolation("executor_rewrote_envelope")
            return self.normalize(raw)
        except (MutablePolicyViolation, StateConflictError, TypeError, AttributeError):
            # Only fixed diagnostics reach persistence; executor strings and
            # untrusted operational claims never become authority/audit data.
            return ExecutionResult(
                status="policy_violation",
                summary="mutable policy violation",
                evidence=(dict(self.capabilities.change_facts),)
                if self.capabilities.change_facts
                else self.capabilities.failure_facts(),
            )
        except Exception:  # noqa: BLE001 - executor boundary must yield an auditable result
            return ExecutionResult(
                status="failed",
                summary="mutable execution failed",
                evidence=(dict(self.capabilities.change_facts),)
                if self.capabilities.change_facts
                else self.capabilities.failure_facts(),
            )


@dataclass
class _ExternalMutableTarget:
    """Observe one staging-bound executor without granting source authority."""

    executor: StagingWorkspaceExecutor
    staging: LocalMutableSource
    before: dict[str, str]
    envelope: ExecutionContextEnvelope
    canonical_workspace_ref: str
    canonical_base_manifest: dict[str, str]
    normalize: Callable[[ExecutionResult, dict[str, object], bool], ExecutionResult]

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        """Execute in staging and normalize only runtime-observed changes."""

        transport = deepcopy(envelope)
        before_envelope = deepcopy(transport.to_mapping())
        facts: dict[str, object] = {}
        try:
            raw = self.executor.execute_in_workspace(transport, self.staging.workspace)
            if transport.to_mapping() != before_envelope:
                raise MutablePolicyViolation("executor_rewrote_envelope")
            self.staging.verify_staging_boundary()
            if raw.status != "succeeded":
                return self.normalize(raw, facts, True)
            facts = self.staging.change(
                before=self.before,
                envelope=self.envelope,
                allow_deletes=False,
                canonical_workspace_ref=self.canonical_workspace_ref,
                canonical_base_manifest=self.canonical_base_manifest,
            )
            return self.normalize(raw, facts, True)
        except MutablePolicyViolation:
            return ExecutionResult(
                status="policy_violation",
                summary="mutable policy violation",
                evidence=(facts,) if facts else (),
            )
        except Exception:  # noqa: BLE001 - executor boundary yields an auditable failure
            return ExecutionResult(status="failed", summary="mutable execution failed")


def execute_mutable_proposal(
    runtime: ConfiguredLifecycleRuntime,
    *,
    repository: DemandRepository,
    stage: StageInstance,
    definition: StageDefinition,
    run_id: str,
    context_view: LifecycleContextView,
    request: MutableSourceRequest,
    executor: object,
    binding_availability: Mapping[str, bool],
) -> CanonicalDemandState:
    """Execute a proposal-only governed mutable implementation step."""
    policy = runtime.catalog.policy(definition.execution_policy_ref)
    mutable = policy.mutable_execution
    if mutable is None or policy.attempt_policy is None:
        raise MutablePolicyViolation("mutable_policy_missing")
    proposal_scope_field = mutable.scope_field
    proposal_change_refs_field = mutable.change_refs_field
    deterministic_fake = isinstance(executor, DeterministicMutableFake)
    external_executor = isinstance(executor, StagingWorkspaceExecutor)
    if not deterministic_fake and not external_executor:
        raise MutablePolicyViolation("mutable_executor_staging_boundary_missing")
    selection = runtime.catalog.select_binding(policy, binding_availability)
    if selection.binding is None:
        raise MutablePolicyViolation("mutable_binding_unavailable")
    if deterministic_fake and selection.binding.implementation_kind != "fake_executor":
        raise MutablePolicyViolation("mutable_fake_binding_unavailable")
    if external_executor and selection.binding.implementation_kind == "fake_executor":
        raise MutablePolicyViolation("mutable_external_binding_unavailable")
    source = request.adapter
    with ExitStack() as resources:
        resources.enter_context(
            source.locked(allow_isolated_parallel=mutable.allow_isolated_parallel)
        )
        coordinates = source.resolve(
            read_scope=request.read_scope,
            write_scope=request.write_scope,
            base_revision=request.expected_base_revision,
        )
        source.verify(coordinates)
        canonical_base_manifest = source.manifest()
        state = repository.current()
        inputs = handoff_inputs(runtime, repository, state, stage, definition)
        handoff = inputs[0]
        targets = handoff.payload.get(mutable.change_targets_field)
        if not isinstance(targets, list) or not targets:
            raise MutablePolicyViolation("handoff_change_targets_missing")
        allowed_targets = tuple(str(item).removesuffix("/**") + "/**" for item in targets)
        for scope in request.write_scope:
            if scope == "**" or not scope_contains(allowed_targets, scope.removesuffix("/**")):
                raise MutablePolicyViolation("write_scope_exceeds_handoff")
        secrets = tuple(
            os.environ[name] for name in request.secret_environment if os.environ.get(name)
        )
        contracts = runtime._contracts_for_execution(state, stage, definition)
        role = runtime.catalog.role(definition.role_profile_ref)
        input_refs = tuple(item.id for item in inputs)
        relevant_needs = tuple(
            item for item in state.context_need_refs if item.get("stage_instance_id") == stage.id
        )

        def current_context(current: CanonicalDemandState) -> None:
            needs = tuple(
                item
                for item in current.context_need_refs
                if item.get("stage_instance_id") == stage.id
            )
            views = tuple(
                item
                for item in current.context_view_refs
                if item.get("stage_instance_ref") == stage.id
            )
            if (
                needs != relevant_needs
                or not views
                or views[-1].get("checksum") != context_view.checksum
            ):
                raise MutablePolicyViolation("mutable_context_changed")
            if runtime.catalog.policy(definition.execution_policy_ref) != policy:
                raise MutablePolicyViolation("mutable_policy_changed")

        def guard(current: CanonicalDemandState) -> None:
            current_context(current)
            current_stage = current.stage(stage.id)
            if current_stage.status != "running":
                raise MutablePolicyViolation("mutable_stage_not_running")
            actual = handoff_inputs(runtime, repository, current, current_stage, definition)
            if tuple(item.id for item in actual) != input_refs:
                raise MutablePolicyViolation("mutable_inputs_changed")
            if any(
                need.get("stage_instance_id") == stage.id
                and need.get("requirement") == "required"
                and need.get("status") not in {"satisfied", "waived"}
                for need in current.context_need_refs
            ):
                raise MutablePolicyViolation("required_context_unresolved")

        # Retry only the pre-execution CAS, never a coder/source effect. A sibling
        # may have persisted context while this unit waited for its source lock.
        store = ExecutionAttemptStore(repository.directory)
        attempt = store.start(
            stage_instance_id=stage.id,
            owner_run_id=run_id,
            cycle_number=runtime._correction_count(state, stage.id),
            policy=policy.attempt_policy,
        )
        while True:
            state = repository.current()
            current_context(state)
            if state.stage(stage.id).status != "ready":
                raise MutablePolicyViolation("mutable_stage_not_ready")
            if (
                tuple(
                    item.id
                    for item in handoff_inputs(runtime, repository, state, stage, definition)
                )
                != input_refs
            ):
                raise MutablePolicyViolation("mutable_inputs_changed")
            try:
                state = repository.claim_ready_stage(
                    stage_instance_id=stage.id,
                    run_id=run_id,
                    expected_state_version=state.state_version,
                    expected_event_sequence=state.event_sequence,
                )
                break
            except StateConflictError:
                continue
        execution = runtime._allocate_execution(
            state=state, stage=stage, run_id=run_id, binding=selection.binding
        )
        execution_source = source
        execution_coordinates = coordinates
        if external_executor:
            execution_source = resources.enter_context(
                source.staging_workspace(read_scope=coordinates.read_scope)
            )
            projected_coordinates = execution_source.resolve(
                read_scope=coordinates.read_scope,
                write_scope=coordinates.write_scope,
            )
            execution_source.verify(projected_coordinates)
            execution_coordinates = replace(
                projected_coordinates, base_revision=coordinates.base_revision
            )
        envelope = ExecutionContextEnvelope.create(
            execution_id=str(execution["id"]),
            demand_id=state.demand_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            run_id=run_id,
            base_state_version=state.state_version,
            base_state_checksum=state.semantic_checksum,
            objective=f"Perform configured stage {definition.id} for {stage.scope_ref}",
            capability_grants=policy.required_capabilities,
            role_profile_ref=role.id,
            role_profile_version=role.version,
            input_artifact_refs=input_refs,
            required_input_contract_refs=definition.required_inputs,
            context_view_ref=context_view.id,
            context_view_checksum=context_view.checksum,
            effective_discovery=role.default_discovery,
            effective_permissions={
                "workspace_read": True,
                "workspace_write": "code-editing" in policy.required_capabilities,
                "network": False,
                "allow_isolated_parallel": mutable.allow_isolated_parallel,
                "secret_environment": list(request.secret_environment),
            },
            effective_constraints=tuple(
                str(item) for item in cast(list[object], handoff.payload.get("constraints", []))
            ),
            expected_artifact_contracts=contracts,
            completion_criteria=("outputs proposed",),
            provenance={
                "policy_ref": policy.id,
                "role_profile_ref": role.ref,
                "effective_policy_checksum": content_checksum(policy.to_mapping()),
                "execution_attempt_ref": attempt.id,
            },
            scope_ref=stage.scope_ref,
            source_ref=execution_coordinates.source_ref,
            workspace_ref=execution_coordinates.workspace_ref,
            base_revision=execution_coordinates.base_revision,
            read_scope=execution_coordinates.read_scope,
            write_scope=execution_coordinates.write_scope,
            isolation_ref=execution_coordinates.isolation_ref,
        )
        canonical = to_canonical_execution_context_envelope(envelope)
        if any(secret in json.dumps(canonical) for secret in secrets):
            raise MutablePolicyViolation("secret_in_execution_contract")
        execution.update(
            {
                "envelope_id": envelope.id,
                "envelope_checksum": envelope.checksum,
                "envelope_schema_version": 5,
                "role_profile_ref": role.ref,
                "selection_reason": selection.reason,
            }
        )
        repository.write_execution_envelope_audit(
            run_id=run_id, envelope=canonical, execution=execution
        )
        if external_executor:
            repository.write_mutable_execution_preparation(
                attempt_id=attempt.id,
                run_id=run_id,
                envelope=canonical,
                execution=execution,
                currentness={
                    "source_ref": coordinates.source_ref,
                    "canonical_workspace_ref": coordinates.workspace_ref,
                    "base_revision": coordinates.base_revision,
                    "input_refs": list(input_refs),
                    "context_need_refs": list(relevant_needs),
                    "effective_policy_checksum": content_checksum(policy.to_mapping()),
                    "execution_mode": "external_staging",
                },
            )
        capabilities = (
            MutableCapabilities(
                execution_source,
                envelope,
                fenced_write=lambda effect: repository.run_if_current(guard, effect),
                secret_values=secrets,
            )
            if deterministic_fake
            else None
        )

        def normalize(
            raw: ExecutionResult,
            facts: dict[str, object],
            observed_external: bool,
        ) -> ExecutionResult:
            if raw.status != "succeeded" and not facts:
                process = raw.outputs.get("process")
                return ExecutionResult(
                    status="failed",
                    summary="mutable execution failed",
                    outputs={"process": process} if isinstance(process, dict) else {},
                    usage=raw.usage,
                )
            if not source.verify_change(facts):
                raise MutablePolicyViolation("unverifiable_source_change")
            if raw.status != "succeeded":
                return ExecutionResult(
                    status="failed", summary="mutable execution failed", evidence=(facts,)
                )
            for field in (
                "source_ref",
                "workspace_ref",
                "base_revision",
                "write_scope",
                "capability_grants",
            ):
                if field in raw.outputs and raw.outputs[field] != canonical[field]:
                    raise MutablePolicyViolation("executor_rewrote_mutable_authority")
            proposals = raw.outputs.get("artifacts")
            if not isinstance(proposals, list) or len(proposals) != len(contracts):
                raise MutablePolicyViolation("mutable_proposal_missing")
            normalized: list[dict[str, object]] = []
            normalized_gaps: list[dict[str, object]] = []
            raw_gaps = raw.outputs.get("gap_candidates", [])
            if not isinstance(raw_gaps, list):
                raise MutablePolicyViolation("malformed_gap_candidates")
            if len(raw_gaps) > 1:
                raise MutablePolicyViolation("gap_candidate_cardinality_exceeded")
            for raw_gap in raw_gaps:
                if not isinstance(raw_gap, dict):
                    raise MutablePolicyViolation("malformed_gap_candidate")
                gap_type = raw_gap.get("type")
                affected = raw_gap.get("affected_scope_refs")
                evidence_refs = raw_gap.get("evidence_refs")
                if (
                    gap_type != "context_gap"
                    or (affected is not None and affected != [stage.scope_ref])
                    or not isinstance(evidence_refs, list)
                    or not evidence_refs
                    or any(not isinstance(item, str) for item in evidence_refs)
                ):
                    raise MutablePolicyViolation("malformed_gap_candidate")
                targeted_need = raw_gap.get("targeted_context_need")
                normalized_need: dict[str, object] | None = None
                if targeted_need is not None:
                    if not isinstance(targeted_need, dict):
                        raise MutablePolicyViolation("malformed_targeted_context_need")
                    kind = targeted_need.get("kind")
                    subject = targeted_need.get("subject")
                    objective = targeted_need.get("objective")
                    path_refs = targeted_need.get("path_refs", [])
                    if (
                        not isinstance(kind, str)
                        or not kind.strip()
                        or not isinstance(subject, str)
                        or not subject.strip()
                        or not isinstance(objective, str)
                        or not objective.strip()
                        or not isinstance(path_refs, list)
                        or any(
                            not isinstance(item, str) or not item.strip()
                            for item in path_refs
                        )
                    ):
                        raise MutablePolicyViolation("malformed_targeted_context_need")
                    normalized_need = {
                        "kind": kind,
                        "subject": subject,
                        "objective": objective,
                        "path_refs": list(path_refs),
                    }
                normalized_gaps.append(
                    {
                        "type": "context_gap",
                        "affected_scope_refs": [stage.scope_ref],
                        "evidence_refs": list(evidence_refs),
                        **(
                            {"targeted_context_need": normalized_need}
                            if normalized_need is not None
                            else {}
                        ),
                        "provenance": {
                            "execution_ref": envelope.execution_id,
                            "scope_ref": stage.scope_ref,
                        },
                    }
                )
            remaining = {f"{contract.id}@{contract.version}": contract for contract in contracts}
            for proposal in proposals:
                if not isinstance(proposal, dict):
                    raise MutablePolicyViolation("malformed_mutable_proposal")
                ref = f"{proposal.get('contract_id')}@{proposal.get('contract_version')}"
                contract = remaining.pop(ref, None)
                payload = proposal.get("payload")
                if contract is None or not isinstance(payload, dict):
                    raise MutablePolicyViolation("wrong_mutable_contract")
                payload = deepcopy(payload)
                for secret in secrets:
                    payload = json.loads(json.dumps(payload).replace(secret, "[REDACTED]"))
                if payload.get(proposal_scope_field) != stage.scope_ref:
                    raise MutablePolicyViolation("mutable_proposal_scope_mismatch")
                if (
                    not observed_external
                    and payload.get(proposal_change_refs_field) != [facts["change_ref"]]
                ):
                    raise MutablePolicyViolation("mutable_proposal_change_ref_mismatch")
                payload[proposal_change_refs_field] = [facts["change_ref"]]
                claimed = proposal.get("provenance", {})
                if not observed_external and isinstance(claimed, dict) and any(
                    key in claimed and claimed[key] != facts[key]
                    for key in ("source_ref", "workspace_ref", "base_revision")
                ):
                    raise MutablePolicyViolation("executor_rewrote_base_provenance")
                provenance = {
                    **facts,
                    "envelope_checksum": envelope.checksum,
                    "context_view_checksum": context_view.checksum,
                    "effective_policy_checksum": content_checksum(policy.to_mapping()),
                    "binding_ref": selection.binding.id if selection.binding else "",
                    "execution_ref": envelope.execution_id,
                    "run_ref": run_id,
                    "demand_ref": state.demand_id,
                    "input_artifact_refs": list(input_refs),
                }
                relations = (
                    {"type": "implements", "target_ref": handoff.id},
                    {"type": "changes", "target_ref": facts["change_ref"]},
                )
                candidate = ArtifactCandidate.create(
                    execution_id=envelope.execution_id,
                    contract=contract,
                    payload=payload,
                    provenance=provenance,
                    relations=relations,
                    stage_instance_id=stage.id,
                )
                if not ValidationReport.for_candidate(candidate, contract).valid:
                    raise MutablePolicyViolation("mutable_proposal_schema_invalid")
                normalized.append(
                    {
                        "contract_id": contract.id,
                        "contract_version": contract.version,
                        "payload": payload,
                        "provenance": provenance,
                        "relations": list(relations),
                    }
                )
            outputs: dict[str, object] = {"artifacts": normalized}
            if normalized_gaps:
                outputs["gap_candidates"] = normalized_gaps
            return ExecutionResult(
                status="succeeded",
                summary="mutable source change proposed",
                outputs=outputs,
                evidence=(facts,),
            )

        # Recheck immediately before the call as well as atomically around every write.
        repository.run_if_current(guard, lambda: None)
        if deterministic_fake:
            assert isinstance(executor, DeterministicMutableFake)
            assert capabilities is not None
            target: _MutableTarget | _ExternalMutableTarget = _MutableTarget(
                executor,
                capabilities,
                lambda raw: normalize(raw, capabilities.change_facts, False),
            )
        else:
            assert isinstance(executor, StagingWorkspaceExecutor)
            target = _ExternalMutableTarget(
                executor=executor,
                staging=execution_source,
                before=execution_source.manifest(),
                envelope=envelope,
                canonical_workspace_ref=coordinates.workspace_ref,
                canonical_base_manifest=canonical_base_manifest,
                normalize=normalize,
            )
        result = execute_with_heartbeat(
            store=store,
            attempt=attempt,
            invoke=lambda: runtime.execution_runtime.execute_lifecycle(
                execution=execution,
                envelope=envelope,
                executor=target,
            ),
        )
        execution.update(
            {"status": result.status, "result_checksum": content_checksum(result.to_mapping())}
        )
        repository.write_execution_result_audit(
            run_id=run_id, envelope=canonical, execution=execution, result=result.to_mapping()
        )

        def promote_observed_change() -> None:
            if not external_executor or result.status != "succeeded":
                return
            source.verify(coordinates)
            if not result.evidence:
                raise MutablePolicyViolation("mutable_change_evidence_missing")
            source.promote(dict(result.evidence[0]))

        state = store.record_result_if_active(
            repository=repository,
            attempt=attempt,
            execution=execution,
            expected_semantic_checksum=envelope.base_state_checksum,
            current_guard=guard,
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=context_view.id,
            before_record=promote_observed_change,
        )
        if result.status != "succeeded":
            return repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "mutable_policy_violation"
                    if result.status == "policy_violation"
                    else "mutable_execution_unsuccessful",
                },
                run_id=run_id,
                stage_instance_id=stage.id,
                execution_id=envelope.execution_id,
            )
        # Preserve causal identity if an independent sibling recorded its result.
        causal = replace(
            state,
            execution_refs=tuple(
                item for item in state.execution_refs if item["id"] != execution["id"]
            )
            + (execution,),
        )
        runtime._record_proposals(
            cast(DemandRepository, _GuardedProposals(repository, guard)),
            causal,
            stage,
            definition,
            contracts,
            result,
            run_id,
            validate_proposals=False,
        )
        return repository.current()
    return repository.current()
