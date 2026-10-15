"""Small typed contracts for the context-first AgentsOrch core.

Agent and flow definitions remain extension contracts, but the core planning and
execution path does not require either of them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal, cast

TrustLevel = Literal["trusted", "reviewed", "untrusted"]


@dataclass(frozen=True)
class EvidenceProofExpectation:
    """One explicit, Need-owned proof obligation (initial bounded contract)."""

    id: str
    kind: Literal["governed_reference", "observed_identifier"]
    value: str

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.value.strip():
            raise ValueError("proof expectation id and value must not be empty")
        if self.kind not in {"governed_reference", "observed_identifier"}:
            raise ValueError("unsupported governed proof expectation kind")

    @classmethod
    def from_mapping(cls, data: object) -> EvidenceProofExpectation:
        if not isinstance(data, dict):
            raise ValueError("proof expectation must be an object")
        kind = str(data.get("kind", ""))
        if kind not in {"governed_reference", "observed_identifier"}:
            raise ValueError("unsupported governed proof expectation kind")
        return cls(
            id=str(data.get("id", "")),
            kind=cast(Literal["governed_reference", "observed_identifier"], kind),
            value=str(data.get("value", "")),
        )

    def to_mapping(self) -> dict[str, str]:
        return {"id": self.id, "kind": self.kind, "value": self.value}


@dataclass(frozen=True)
class EvidenceRequirement:
    """Information need declared by a profile, independent of provider identity."""

    id: str
    knowledge_type: str
    required: bool = True
    minimum_relevant: int = 0
    target: int = 0
    priority: int = 0
    capabilities: tuple[str, ...] = ()
    min_alignment_score: float = 0.45
    # Explicit-only. Absent on v2/v3; no historical Satisfaction reinterpretation.
    proof_expectation: EvidenceProofExpectation | None = None

    @classmethod
    def from_mapping(cls, requirement_id: str, data: object) -> EvidenceRequirement:
        raw = _mapping(data, f"evidence_requirements.{requirement_id}")
        optional = bool(raw.get("optional", False))
        required = bool(raw.get("required", not optional))
        minimum = _non_negative_int(raw, "minimum_relevant", 0)
        target = _non_negative_int(raw, "target", minimum)
        if target < minimum:
            raise ValueError(
                f"evidence requirement {requirement_id!r} target cannot be below minimum"
            )
        return cls(
            id=requirement_id,
            knowledge_type=str(raw.get("knowledge_type", requirement_id)),
            required=required,
            minimum_relevant=minimum,
            target=target,
            priority=int(str(raw.get("priority", 0))),
            capabilities=_tuple_of_str(raw, "capabilities", required=False),
            min_alignment_score=_bounded_float(raw, "min_alignment_score", 0.45),
            proof_expectation=(
                EvidenceProofExpectation.from_mapping(raw["proof_expectation"])
                if "proof_expectation" in raw
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "knowledge_type": self.knowledge_type,
            "required": self.required,
            "minimum_relevant": self.minimum_relevant,
            "target": self.target,
            "priority": self.priority,
            "capabilities": list(self.capabilities),
            "min_alignment_score": self.min_alignment_score,
        }
        if self.proof_expectation is not None:
            mapping["proof_expectation"] = self.proof_expectation.to_mapping()
        return mapping


@dataclass(frozen=True)
class AgentDefinition:
    """Optional extension contract for repo-owned/adopted agents.

    No AgentDefinition is created by the builtin configuration.
    """

    id: str
    type: str
    source_type: str
    source_ref: str
    capabilities: tuple[str, ...] = ()
    accepts_context_profiles: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    compatible_coders: tuple[str, ...] = ()
    trust_level: TrustLevel = "trusted"
    schema_version: int = 1
    version: str = "1.0.0"
    checksum: str | None = None
    visibility: str = "repository"
    binding: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> AgentDefinition:
        return cls(
            id=_required_str(data, "id"),
            type=_required_str(data, "type"),
            source_type=_required_str(data, "source_type"),
            source_ref=_required_str(data, "source_ref"),
            capabilities=_tuple_of_str(data, "capabilities", required=False),
            accepts_context_profiles=_tuple_of_str(
                data, "accepts_context_profiles", required=False
            ),
            produces=_tuple_of_str(data, "produces", required=False),
            compatible_coders=_tuple_of_str(data, "compatible_coders", required=False),
            trust_level=cast(TrustLevel, str(data.get("trust_level", "trusted"))),
            schema_version=_positive_int(data, "schema_version", 1),
            version=str(data.get("version", "1.0.0")),
            checksum=_optional_str(data, "checksum"),
            visibility=str(data.get("visibility", "repository")),
            binding=_mapping(data.get("binding"), "binding"),
        )

    def to_mapping(self) -> dict[str, object]:
        return _without_none(asdict(self))


@dataclass(frozen=True)
class CoderDefinition:
    """Executor configuration. `coder` is retained as a compatibility name."""

    id: str
    adapter: str
    command: str
    default_model: str | None = None
    defaults: dict[str, object] = field(default_factory=dict)
    allowed_options: dict[str, tuple[str, ...]] = field(default_factory=dict)
    environment: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, coder_id: str, data: dict[str, object]) -> CoderDefinition:
        raw_allowed = _mapping(data.get("allowed_options"), "allowed_options")
        return cls(
            id=coder_id,
            adapter=_required_str(data, "adapter"),
            command=_required_str(data, "command"),
            default_model=_optional_str(data, "default_model"),
            defaults=_mapping(data.get("defaults"), "defaults"),
            allowed_options={
                str(key): _string_tuple(value, f"allowed_options.{key}")
                for key, value in raw_allowed.items()
            },
            environment={
                str(key): str(value)
                for key, value in _mapping(data.get("environment"), "environment").items()
            },
        )

    def validate_option(self, name: str, value: object | None) -> None:
        if value is None:
            return
        allowed = self.allowed_options.get(name, ())
        if allowed and str(value) not in allowed:
            raise ValueError(f"executor {self.id!r} does not allow {name}={value!r}")


@dataclass(frozen=True)
class ContextProfileDefinition:
    """Declarative projection preferences; not an agent identity."""

    id: str
    collectors: tuple[str, ...] = ()
    knowledge_types: tuple[str, ...] = ()
    allowed_write_paths: tuple[str, ...] = ()
    expected_outputs: tuple[str, ...] = ()
    max_items: int = 40
    max_input_tokens: int = 24_000
    state_include: tuple[str, ...] = ()
    state_exclude: tuple[str, ...] = ()
    category_budgets: dict[str, int] = field(default_factory=dict)
    priorities: dict[str, int] = field(default_factory=dict)
    instructions: tuple[str, ...] = ()
    target_agent_types: tuple[str, ...] = ()
    providers: tuple[str, ...] = ("local",)
    max_depth: int = 1
    retrieval_filters: dict[str, object] = field(default_factory=dict)
    summarize_oversized: bool = True
    evidence_requirements: tuple[EvidenceRequirement, ...] = ()

    @classmethod
    def from_mapping(cls, profile_id: str, data: dict[str, object]) -> ContextProfileDefinition:
        limits = _mapping(data.get("limits"), "limits")
        projection = _mapping(data.get("state_projection"), "state_projection")
        budget = _mapping(data.get("budget"), "budget")
        priorities = _mapping(data.get("priorities"), "priorities")
        graph = _mapping(data.get("graph_retrieval"), "graph_retrieval")
        raw_requirements = _mapping(data.get("evidence_requirements"), "evidence_requirements")
        return cls(
            id=profile_id,
            collectors=_tuple_of_str(data, "collectors", required=False),
            knowledge_types=_tuple_of_str(data, "knowledge_types", required=False),
            allowed_write_paths=_tuple_of_str(data, "allowed_write_paths", required=False),
            expected_outputs=_tuple_of_str(data, "expected_outputs", required=False),
            max_items=_positive_int(limits, "max_items", 40),
            max_input_tokens=_positive_int(limits, "max_input_tokens", 24_000),
            state_include=_tuple_of_str(projection, "include", required=False),
            state_exclude=_tuple_of_str(projection, "exclude", required=False),
            category_budgets={str(key): int(str(value)) for key, value in budget.items()},
            priorities={str(key): int(str(value)) for key, value in priorities.items()},
            instructions=_tuple_of_str(data, "instructions", required=False),
            target_agent_types=_tuple_of_str(data, "target_agent_types", required=False),
            providers=_tuple_of_str(data, "providers", required=False) or ("local",),
            max_depth=_positive_int(graph, "max_depth", 1),
            retrieval_filters=_mapping(data.get("retrieval_filters"), "retrieval_filters"),
            summarize_oversized=bool(limits.get("summarize_oversized", True)),
            evidence_requirements=tuple(
                EvidenceRequirement.from_mapping(requirement_id, value)
                for requirement_id, value in sorted(raw_requirements.items())
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "collectors": list(self.collectors),
            "knowledge_types": list(self.knowledge_types),
            "allowed_write_paths": list(self.allowed_write_paths),
            "expected_outputs": list(self.expected_outputs),
            "limits": {
                "max_items": self.max_items,
                "max_input_tokens": self.max_input_tokens,
                "summarize_oversized": self.summarize_oversized,
            },
            "state_projection": {
                "include": list(self.state_include),
                "exclude": list(self.state_exclude),
            },
            "budget": self.category_budgets,
            "priorities": self.priorities,
            "instructions": list(self.instructions),
            "evidence_requirements": {
                item.id: item.to_mapping() for item in self.evidence_requirements
            },
        }


@dataclass(frozen=True)
class PolicyDefinition:
    require_confirmation: bool = True
    max_context_tokens: int = 32_000
    max_step_context_tokens: int = 24_000
    max_timeout_seconds: int = 1_800
    allowed_sandboxes: tuple[str, ...] = ("read-only", "workspace-write")
    allow_network: bool = False
    max_retries: int = 1
    retry_backoff_seconds: int = 1
    retention_days: int = 30
    max_retained_runs: int = 100

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> PolicyDefinition:
        return cls(
            require_confirmation=bool(data.get("require_confirmation", True)),
            max_context_tokens=_positive_int(data, "max_context_tokens", 32_000),
            max_step_context_tokens=_positive_int(data, "max_step_context_tokens", 24_000),
            max_timeout_seconds=_positive_int(data, "max_timeout_seconds", 1_800),
            allowed_sandboxes=_tuple_of_str(data, "allowed_sandboxes", required=False)
            or ("read-only", "workspace-write"),
            allow_network=bool(data.get("allow_network", False)),
            max_retries=_non_negative_int(data, "max_retries", 1),
            retry_backoff_seconds=_non_negative_int(data, "retry_backoff_seconds", 1),
            retention_days=_positive_int(data, "retention_days", 30),
            max_retained_runs=_positive_int(data, "max_retained_runs", 100),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class UserRequest:
    text: str
    repo: str = "current"
    target: str | None = None
    constraints: tuple[str, ...] = ()
    intent: str | None = None


@dataclass(frozen=True)
class PlanStep:
    id: str
    objective: str
    profile: str
    executor: str
    max_context_tokens: int
    sandbox: str
    timeout_seconds: int
    needs: tuple[str, ...] = ()
    gates: tuple[str, ...] = ()
    model: str | None = None
    reasoning_effort: str | None = None
    retries: int = 0
    agent: str | None = None
    agent_checksum: str | None = None
    handoff: tuple[str, ...] = ()

    @property
    def context_profile(self) -> str:
        return self.profile

    @property
    def coder(self) -> str:
        return self.executor

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> PlanStep:
        profile = data.get("profile", data.get("context_profile"))
        executor = data.get("executor", data.get("coder"))
        objective = data.get("objective", "Execute the demand using the projected context.")
        if not isinstance(profile, str) or not profile.strip():
            raise ValueError("'profile' is required")
        if not isinstance(executor, str) or not executor.strip():
            raise ValueError("'executor' is required")
        return cls(
            id=_required_str(data, "id"),
            objective=str(objective).strip(),
            profile=profile.strip(),
            executor=executor.strip(),
            max_context_tokens=_positive_int(data, "max_context_tokens", 0),
            sandbox=_required_str(data, "sandbox"),
            timeout_seconds=_positive_int(data, "timeout_seconds", 0),
            needs=_tuple_of_str(data, "needs", required=False),
            gates=_tuple_of_str(data, "gates", required=False),
            model=_optional_str(data, "model"),
            reasoning_effort=_optional_str(data, "reasoning_effort"),
            retries=_non_negative_int(data, "retries", 0),
            agent=_optional_str(data, "agent"),
            agent_checksum=_optional_str(data, "agent_checksum"),
            handoff=_tuple_of_str(data, "handoff", required=False),
        )

    def to_mapping(self) -> dict[str, object]:
        return _without_none(
            {
                "id": self.id,
                "objective": self.objective,
                "profile": self.profile,
                "executor": self.executor,
                "needs": list(self.needs),
                "gates": list(self.gates),
                "model": self.model,
                "reasoning_effort": self.reasoning_effort,
                "max_context_tokens": self.max_context_tokens,
                "sandbox": self.sandbox,
                "timeout_seconds": self.timeout_seconds,
                "retries": self.retries,
                "agent": self.agent,
                "agent_checksum": self.agent_checksum,
                "handoff": list(self.handoff),
            }
        )


@dataclass(frozen=True)
class ExecutionPlan:
    id: str
    demand_id: str
    steps: tuple[PlanStep, ...]
    requires_confirmation: bool = True
    config_checksum: str | None = None
    version: int = 1
    parent_plan_id: str | None = None
    replan_reason: str | None = None
    replan_evidence_refs: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> ExecutionPlan:
        raw_steps = data.get("steps", [])
        if not isinstance(raw_steps, list) or not raw_steps:
            raise ValueError("execution plan steps must be a non-empty list")
        return cls(
            id=_required_str(data, "id"),
            demand_id=_required_str(data, "demand_id"),
            steps=tuple(PlanStep.from_mapping(_expect_mapping(step)) for step in raw_steps),
            requires_confirmation=bool(data.get("requires_confirmation", True)),
            config_checksum=_optional_str(data, "config_checksum"),
            version=_positive_int(data, "version", 1),
            parent_plan_id=_optional_str(data, "parent_plan_id"),
            replan_reason=_optional_str(data, "replan_reason"),
            replan_evidence_refs=_tuple_of_str(data, "replan_evidence_refs", required=False),
        )

    def to_mapping(self) -> dict[str, object]:
        return _without_none(
            {
                "schema_version": 1,
                "id": self.id,
                "demand_id": self.demand_id,
                "version": self.version,
                "requires_confirmation": self.requires_confirmation,
                "config_checksum": self.config_checksum,
                "parent_plan_id": self.parent_plan_id,
                "replan_reason": self.replan_reason,
                "replan_evidence_refs": list(self.replan_evidence_refs),
                "steps": [step.to_mapping() for step in self.steps],
            }
        )


@dataclass(frozen=True)
class FlowStep:
    id: str
    context_profile: str
    coder: str | None = None
    agent: str | None = None
    needs: tuple[str, ...] = ()
    gates: tuple[str, ...] = ()
    handoff: tuple[str, ...] = ()
    retries: int = 0


@dataclass(frozen=True)
class FlowDefinition:
    id: str
    intents: tuple[str, ...]
    steps: tuple[FlowStep, ...]
    defaults: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ScriptDefinition:
    id: str
    command: tuple[str, ...]
    source: str = "repo"
    timeout_seconds: int = 120
    read_only: bool = True


@dataclass(frozen=True)
class GateDefinition:
    id: str
    scripts: tuple[str, ...]
    mode: Literal["all", "any"] = "all"


@dataclass(frozen=True)
class RepositoryDefinition:
    id: str
    path: str
    role: str = "member"
    trust_level: TrustLevel = "trusted"
    tags: tuple[str, ...] = ()


def _required_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key!r} is required and must be a non-empty string")
    return value.strip()


def _optional_str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key!r} must be a non-empty string when provided")
    return value.strip()


def _tuple_of_str(data: dict[str, object], key: str, *, required: bool = True) -> tuple[str, ...]:
    value = data.get(key)
    if value is None:
        if required:
            raise ValueError(f"{key!r} is required")
        return ()
    values = _string_tuple(value, key)
    if required and not values:
        raise ValueError(f"{key!r} must not be empty")
    return values


def _string_tuple(value: object, name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{name!r} must be a list of strings")
    return tuple(str(item).strip() for item in value if str(item).strip())


def _expect_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected mapping")
    return {str(key): item for key, item in value.items()}


def _mapping(value: object, name: str) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{name!r} must be a mapping")
    return {str(key): item for key, item in value.items()}


def _positive_int(data: dict[str, object], key: str, default: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f"{key!r} must be a positive integer")
    try:
        result = int(cast(int | str, value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key!r} must be a positive integer") from exc
    if result <= 0:
        raise ValueError(f"{key!r} must be a positive integer")
    return result


def _non_negative_int(data: dict[str, object], key: str, default: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f"{key!r} must be a non-negative integer")
    try:
        result = int(cast(int | str, value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key!r} must be a non-negative integer") from exc
    if result < 0:
        raise ValueError(f"{key!r} must be a non-negative integer")
    return result


def _bounded_float(data: dict[str, object], key: str, default: float) -> float:
    value = data.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f"{key!r} must be a number between 0 and 1")
    try:
        result = float(cast(float | int | str, value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key!r} must be a number between 0 and 1") from exc
    if not 0.0 <= result <= 1.0:
        raise ValueError(f"{key!r} must be a number between 0 and 1")
    return result


def _without_none(data: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in data.items() if value is not None}
