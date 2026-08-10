"""Canonical governed-state contracts independent from coders and providers."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agentsorch.context import ContextItem
    from agentsorch.models import ExecutionPlan, PlanStep, UserRequest


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def stable_id(prefix: str, payload: object) -> str:
    rendered = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return f"{prefix}_{hashlib.sha256(rendered.encode('utf-8')).hexdigest()[:16]}"


def content_checksum(payload: object) -> str:
    rendered = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(rendered.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Demand:
    id: str
    goal: str
    repository: str = "current"
    target: str | None = None
    intent: str | None = None
    constraints: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    metadata: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_request(cls, request: UserRequest) -> Demand:
        payload = {
            "goal": request.text,
            "repository": request.repo,
            "target": request.target,
            "intent": request.intent,
            "constraints": list(request.constraints),
        }
        return cls(
            id=stable_id("demand", payload),
            goal=request.text,
            repository=request.repo,
            target=request.target,
            intent=request.intent,
            constraints=request.constraints,
        )

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> Demand:
        return cls(
            id=str(data["id"]),
            goal=str(data["goal"]),
            repository=str(data.get("repository", "current")),
            target=_optional_string(data.get("target")),
            intent=_optional_string(data.get("intent")),
            constraints=_string_tuple(data.get("constraints", [])),
            created_at=str(data.get("created_at", "")),
            metadata=_mapping(data.get("metadata", {})),
        )

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    source: str
    content: str
    revision: str | None = None
    checksum: str | None = None
    trust_level: str = "trusted"
    title: str | None = None
    selected_by: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_context_item(cls, item: ContextItem, *, selected_by: str) -> Evidence:
        checksum = item.metadata.get("original_checksum") or content_checksum(item.content)
        existing_id = item.metadata.get("evidence_id")
        return cls(
            id=(
                str(existing_id)
                if existing_id
                else stable_id(
                    "evidence",
                    {
                        "id": item.id,
                        "source": item.source,
                        "revision": item.revision,
                        "checksum": checksum,
                    },
                )
            ),
            kind=item.knowledge_type,
            source=item.source,
            content=item.content,
            revision=item.revision,
            checksum=str(checksum),
            trust_level=str(item.metadata.get("trust_level", "trusted")),
            title=item.title,
            selected_by=selected_by,
            metadata=dict(item.metadata),
        )

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> Evidence:
        return cls(
            id=str(data["id"]),
            kind=str(data["kind"]),
            source=str(data["source"]),
            content=str(data.get("content", "")),
            revision=_optional_string(data.get("revision")),
            checksum=_optional_string(data.get("checksum")),
            trust_level=str(data.get("trust_level", "trusted")),
            title=_optional_string(data.get("title")),
            selected_by=_optional_string(data.get("selected_by")),
            metadata=_mapping(data.get("metadata", {})),
        )

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class Decision:
    id: str
    statement: str
    made_by: str
    evidence_refs: tuple[str, ...] = ()
    status: str = "accepted"
    created_at: str = field(default_factory=utc_now)

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> Decision:
        return cls(
            id=str(data["id"]),
            statement=str(data["statement"]),
            made_by=str(data["made_by"]),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            status=str(data.get("status", "accepted")),
            created_at=str(data.get("created_at", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Handoff:
    id: str
    from_step: str
    to_step: str
    outputs: dict[str, object]
    evidence_refs: tuple[str, ...] = ()
    state_version: int = 0
    created_at: str = field(default_factory=utc_now)

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> Handoff:
        return cls(
            id=str(data["id"]),
            from_step=str(data["from_step"]),
            to_step=str(data["to_step"]),
            outputs=_mapping(data.get("outputs", {})),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            state_version=int(str(data.get("state_version", 0))),
            created_at=str(data.get("created_at", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class CanonicalContextState:
    run_id: str
    demand_id: str
    plan_id: str
    plan_version: int
    version: int
    scope: dict[str, object]
    evidence: tuple[Evidence, ...] = ()
    decisions: tuple[Decision, ...] = ()
    handoffs: tuple[Handoff, ...] = ()
    relationships: tuple[dict[str, object], ...] = ()
    relevant_files: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    business_rules: tuple[str, ...] = ()
    relevant_tests: tuple[str, ...] = ()
    execution: dict[str, object] = field(default_factory=dict)
    updated_at: str = field(default_factory=utc_now)
    checksum: str = ""

    @classmethod
    def initial(cls, *, run_id: str, demand: Demand, plan: ExecutionPlan) -> CanonicalContextState:
        state = cls(
            run_id=run_id,
            demand_id=demand.id,
            plan_id=plan.id,
            plan_version=plan.version,
            version=0,
            scope={"repositories": [demand.repository], "target": demand.target},
            execution={
                "run_status": "planned",
                "steps": {step.id: "pending" for step in plan.steps},
            },
        )
        return state.with_checksum()

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> CanonicalContextState:
        return cls(
            run_id=str(data["run_id"]),
            demand_id=str(data["demand_id"]),
            plan_id=str(data["plan_id"]),
            plan_version=int(str(data.get("plan_version", 1))),
            version=int(str(data.get("version", 0))),
            scope=_mapping(data.get("scope", {})),
            evidence=tuple(
                Evidence.from_mapping(item) for item in _mapping_list(data.get("evidence", []))
            ),
            decisions=tuple(
                Decision.from_mapping(item) for item in _mapping_list(data.get("decisions", []))
            ),
            handoffs=tuple(
                Handoff.from_mapping(item) for item in _mapping_list(data.get("handoffs", []))
            ),
            relationships=tuple(_mapping_list(data.get("relationships", []))),
            relevant_files=_string_tuple(data.get("relevant_files", [])),
            symbols=_string_tuple(data.get("symbols", [])),
            business_rules=_string_tuple(data.get("business_rules", [])),
            relevant_tests=_string_tuple(data.get("relevant_tests", [])),
            execution=_mapping(data.get("execution", {})),
            updated_at=str(data.get("updated_at", "")),
            checksum=str(data.get("checksum", "")),
        )

    def to_mapping(self, *, include_checksum: bool = True) -> dict[str, object]:
        data: dict[str, object] = {
            "schema_version": 1,
            "run_id": self.run_id,
            "demand_id": self.demand_id,
            "plan_id": self.plan_id,
            "plan_version": self.plan_version,
            "version": self.version,
            "scope": self.scope,
            "evidence": [item.to_mapping() for item in self.evidence],
            "decisions": [item.to_mapping() for item in self.decisions],
            "handoffs": [item.to_mapping() for item in self.handoffs],
            "relationships": list(self.relationships),
            "relevant_files": list(self.relevant_files),
            "symbols": list(self.symbols),
            "business_rules": list(self.business_rules),
            "relevant_tests": list(self.relevant_tests),
            "execution": self.execution,
            "updated_at": self.updated_at,
        }
        if include_checksum:
            data["checksum"] = self.checksum
        return data

    def with_checksum(self) -> CanonicalContextState:
        data = self.to_mapping(include_checksum=False)
        return CanonicalContextState.from_mapping({**data, "checksum": content_checksum(data)})


@dataclass(frozen=True)
class RunEvent:
    id: str
    sequence: int
    run_id: str
    type: str
    timestamp: str
    state_version: int
    data: dict[str, object]
    causation_id: str | None = None
    correlation_id: str | None = None

    @classmethod
    def create(
        cls,
        *,
        sequence: int,
        run_id: str,
        event_type: str,
        state_version: int,
        data: dict[str, object],
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> RunEvent:
        return cls(
            id=f"event_{uuid.uuid4().hex}",
            sequence=sequence,
            run_id=run_id,
            type=event_type,
            timestamp=utc_now(),
            state_version=state_version,
            data=data,
            causation_id=causation_id,
            correlation_id=correlation_id,
        )

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> RunEvent:
        return cls(
            id=str(data["id"]),
            sequence=int(str(data["sequence"])),
            run_id=str(data["run_id"]),
            type=str(data["type"]),
            timestamp=str(data["timestamp"]),
            state_version=int(str(data.get("state_version", 0))),
            data=_mapping(data.get("data", {})),
            causation_id=_optional_string(data.get("causation_id")),
            correlation_id=_optional_string(data.get("correlation_id")),
        )

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class InvocationRecord:
    id: str
    run_id: str
    plan_id: str
    plan_version: int
    state_version: int
    step_id: str
    attempt: int
    agent: str
    context_profile: str
    context_checksum: str
    coder: str | None
    model: str | None
    reasoning_effort: str | None
    sandbox: str
    timeout_seconds: int
    argv: tuple[str, ...] = ()
    prompt_checksum: str | None = None
    created_at: str = field(default_factory=utc_now)

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class Receipt:
    id: str
    invocation_id: str
    run_id: str
    step_id: str
    attempt: int
    status: str
    state_before: int
    state_after: int
    context_checksum: str
    result_checksum: str
    source_revision: str | None
    usage: dict[str, int] = field(default_factory=dict)
    gates: tuple[dict[str, object], ...] = ()
    created_at: str = field(default_factory=utc_now)

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class AgentResult:
    status: str
    summary: str
    outputs: dict[str, object] = field(default_factory=dict)
    evidence: tuple[dict[str, object], ...] = ()
    decisions: tuple[dict[str, object], ...] = ()
    replan_requested: dict[str, object] | None = None
    usage: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> AgentResult:
        return cls(
            status=str(data.get("status", "succeeded")),
            summary=str(data.get("summary", "")),
            outputs=_mapping(data.get("outputs", {})),
            evidence=tuple(_mapping_list(data.get("evidence", []))),
            decisions=tuple(_mapping_list(data.get("decisions", []))),
            replan_requested=(
                _mapping(data["replan_requested"])
                if data.get("replan_requested") is not None
                else None
            ),
            usage={
                str(key): int(str(value)) for key, value in _mapping(data.get("usage", {})).items()
            },
        )

    def to_mapping(self) -> dict[str, object]:
        return _compact(asdict(self))


@dataclass(frozen=True)
class ReplanRequest:
    requested_by: str
    reason: str
    evidence_refs: tuple[str, ...] = ()
    proposed_flow: str | None = None

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> ReplanRequest:
        return cls(
            requested_by=str(data["requested_by"]),
            reason=str(data["reason"]),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            proposed_flow=_optional_string(data.get("proposed_flow")),
        )


@dataclass(frozen=True)
class MemoryCandidate:
    id: str
    statement: str
    source_run_id: str
    evidence_refs: tuple[str, ...]
    tags: tuple[str, ...] = ()
    trust_level: str = "reviewed"
    approved: bool = False

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class SemanticSearchIntent:
    query: str
    top_k: int
    knowledge_types: tuple[str, ...] = ()
    filters: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class GraphQueryIntent:
    relationship: str
    subject: str
    direction: str = "outgoing"
    depth: int = 1
    limit: int = 100
    relationship_types: tuple[str, ...] = ()
    filters: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


def invocation_for(
    *,
    run_id: str,
    plan: ExecutionPlan,
    step: PlanStep,
    attempt: int,
    state_version: int,
    context_checksum: str,
    argv: tuple[str, ...] = (),
    prompt_checksum: str | None = None,
) -> InvocationRecord:
    payload = {
        "run": run_id,
        "plan": plan.id,
        "version": plan.version,
        "step": step.id,
        "attempt": attempt,
        "state": state_version,
        "context": context_checksum,
    }
    return InvocationRecord(
        id=stable_id("invocation", payload),
        run_id=run_id,
        plan_id=plan.id,
        plan_version=plan.version,
        state_version=state_version,
        step_id=step.id,
        attempt=attempt,
        agent=step.agent,
        context_profile=step.context_profile,
        context_checksum=context_checksum,
        coder=step.coder,
        model=step.model,
        reasoning_effort=step.reasoning_effort,
        sandbox=step.sandbox,
        timeout_seconds=step.timeout_seconds,
        argv=argv,
        prompt_checksum=prompt_checksum,
    )


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected mapping")
    return {str(key): item for key, item in value.items()}


def _mapping_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list | tuple):
        raise ValueError("expected list of mappings")
    return [_mapping(item) for item in value]


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list | tuple):
        raise ValueError("expected list of strings")
    return tuple(str(item) for item in value)


def _optional_string(value: object) -> str | None:
    return str(value) if value is not None else None


def _compact(data: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in data.items() if value not in (None, (), {}, [])}
