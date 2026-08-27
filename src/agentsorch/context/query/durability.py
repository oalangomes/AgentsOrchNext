"""Persistence eligibility boundary for provider-independent ContextQueryPlan."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from agentsorch.context.resolution import ContextQueryPlan
from agentsorch.contracts import content_checksum, stable_id


class ContextQueryPlanAuditStore(Protocol):
    def write_context_query_plan_audit(
        self,
        *,
        run_id: str,
        plan_ref: str,
        plan_digest: str,
        plan: Mapping[str, object],
    ) -> None: ...

    def read_context_query_plan_audit(
        self,
        *,
        run_id: str,
        plan_ref: str,
    ) -> dict[str, object]: ...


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
    plan_ref = stable_id(
        "context-query-plan-audit",
        {"run_id": run_id, "plan_id": plan.id, "plan_digest": digest},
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
    audit_store: ContextQueryPlanAuditStore,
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
    return PersistedContextQueryPlan(
        plan_ref=plan_ref,
        plan_digest=digest,
        plan=plan,
    )
