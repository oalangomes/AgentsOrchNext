"""Persistence eligibility boundary for provider-independent ContextQueryPlan."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from agentsorch.context.resolution import ContextQueryPlan
from agentsorch.contracts import content_checksum, stable_id
from agentsorch.execution.inference import InferenceAuditFacts


class ContextQueryPlanAuditReader(Protocol):
    def read_context_query_plan_audit(
        self,
        *,
        run_id: str,
        plan_ref: str,
    ) -> dict[str, object]: ...

    def read_inference_execution_audit(
        self,
        *,
        run_id: str,
        execution_id: str,
    ) -> dict[str, object]: ...


class ContextQueryPlanAuditStore(ContextQueryPlanAuditReader, Protocol):
    def write_context_query_plan_audit(
        self,
        *,
        run_id: str,
        plan_ref: str,
        plan_digest: str,
        plan: Mapping[str, object],
    ) -> None: ...


@dataclass(frozen=True)
class PersistedContextQueryPlan:
    """Only this durable wrapper is eligible for later provider consumption."""

    plan_ref: str
    plan_digest: str
    plan: ContextQueryPlan
    eligible_for_downstream: bool = True

    def __post_init__(self) -> None:
        if not self.plan_ref.strip() or not self.plan_digest.strip():
            raise ValueError("PersistedContextQueryPlan identity is required")
        if not self.eligible_for_downstream:
            raise ValueError("PersistedContextQueryPlan cannot represent transient state")
        if content_checksum(self.plan.to_mapping()) != self.plan_digest:
            raise ValueError("PersistedContextQueryPlan digest mismatch")


def persist_context_query_plan(
    *,
    audit_store: ContextQueryPlanAuditStore,
    run_id: str,
    plan: ContextQueryPlan,
) -> PersistedContextQueryPlan:
    mapping = plan.to_mapping()
    digest = content_checksum(mapping)
    plan_ref = context_query_plan_ref(run_id=run_id, plan=plan)
    _validate_inference_backed_plan(
        audit_store=audit_store,
        run_id=run_id,
        plan_ref=plan_ref,
        plan=plan,
    )
    audit_store.write_context_query_plan_audit(
        run_id=run_id,
        plan_ref=plan_ref,
        plan_digest=digest,
        plan=mapping,
    )
    # Read-after-write makes durable storage, not method return order, the boundary.
    return replay_context_query_plan(
        audit_store=audit_store,
        run_id=run_id,
        plan_ref=plan_ref,
    )


def replay_context_query_plan(
    *,
    audit_store: ContextQueryPlanAuditReader,
    run_id: str,
    plan_ref: str,
) -> PersistedContextQueryPlan:
    record = audit_store.read_context_query_plan_audit(
        run_id=run_id,
        plan_ref=plan_ref,
    )
    raw_plan = record.get("plan")
    if not isinstance(raw_plan, dict):
        raise ValueError("persisted ContextQueryPlan must be an object")
    plan = ContextQueryPlan.from_mapping(raw_plan)
    digest = str(record.get("plan_digest", ""))
    _validate_inference_backed_plan(
        audit_store=audit_store,
        run_id=run_id,
        plan_ref=plan_ref,
        plan=plan,
    )
    return PersistedContextQueryPlan(
        plan_ref=plan_ref,
        plan_digest=digest,
        plan=plan,
    )


def context_query_plan_ref(*, run_id: str, plan: ContextQueryPlan) -> str:
    """Return the stable durable identity used by the plan audit boundary."""

    digest = content_checksum(plan.to_mapping())
    return stable_id(
        "context-query-plan-audit",
        {"run_id": run_id, "plan_id": plan.id, "plan_digest": digest},
    )


def replay_linked_fallback_plan(
    *,
    audit_store: ContextQueryPlanAuditReader,
    run_id: str,
    execution_id: str,
) -> PersistedContextQueryPlan:
    """Discover the exact persisted fallback without re-running planning."""

    record = audit_store.read_inference_execution_audit(
        run_id=run_id,
        execution_id=execution_id,
    )
    audit = InferenceAuditFacts.from_mapping(
        _object_mapping(record.get("inference_audit"), "inference audit")
    )
    if audit.fallback != "deterministic" or not audit.fallback_plan_ref:
        raise ValueError("inference audit has no completed deterministic fallback")
    return replay_context_query_plan(
        audit_store=audit_store,
        run_id=run_id,
        plan_ref=audit.fallback_plan_ref,
    )


def _validate_inference_backed_plan(
    *,
    audit_store: ContextQueryPlanAuditReader,
    run_id: str,
    plan_ref: str,
    plan: ContextQueryPlan,
) -> None:
    provenance = plan.provenance
    if provenance.source == "deterministic":
        return
    if not all(
        (
            provenance.inference_request_ref,
            provenance.inference_result_ref,
            provenance.validation_ref,
        )
    ):
        raise ValueError("inference-backed ContextQueryPlan requires durable refs")
    record = audit_store.read_inference_execution_audit(
        run_id=run_id,
        execution_id=provenance.inference_result_ref,
    )
    audit = InferenceAuditFacts.from_mapping(
        _object_mapping(record.get("inference_audit"), "inference audit")
    )
    execution_record = _object_mapping(record.get("execution"), "inference execution")
    request_facts = _object_mapping(
        execution_record.get("request"),
        "inference request facts",
    )
    if (
        provenance.inference_request_ref != audit.request_id
        or provenance.inference_result_ref != audit.execution_id
        or provenance.validation_ref != audit.execution_id
        or request_facts.get("context_need_ref") != plan.context_need_ref
    ):
        raise ValueError("ContextQueryPlan inference provenance is unresolvable")
    if provenance.source == "internal_inference":
        if (
            not audit.validation.accepted
            or not audit.accepted_proposal_ref
            or record.get("accepted_proposal") is None
            or audit.fallback == "deterministic"
            or audit.fallback_plan_ref
        ):
            raise ValueError("ContextQueryPlan requires accepted inference facts")
        return
    if (
        provenance.source != "deterministic_fallback"
        or audit.validation.accepted
        or audit.accepted_proposal_ref
        or record.get("accepted_proposal") is not None
        or audit.fallback != "deterministic"
        or audit.fallback_plan_ref != plan_ref
    ):
        raise ValueError("ContextQueryPlan requires correlated deterministic fallback facts")


def _object_mapping(value: object, field_name: str) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field_name} must be an object")
    return {str(key): item for key, item in value.items()}
