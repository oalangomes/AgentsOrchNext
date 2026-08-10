"""Typed contracts shared by planning, context building, and execution."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal, cast

AgentSourceType = Literal["builtin", "repo-owned", "adopted", "external"]
AgentType = Literal[
    "ux",
    "configuration",
    "planning",
    "functional",
    "architecture",
    "developer",
    "qa",
    "security",
    "review",
]
TrustLevel = Literal["trusted", "reviewed", "untrusted"]
_AGENT_TYPES = {
    "ux",
    "configuration",
    "planning",
    "functional",
    "architecture",
    "developer",
    "qa",
    "security",
    "review",
}
_SOURCE_TYPES = {"builtin", "repo-owned", "adopted", "external"}
_TRUST_LEVELS = {"trusted", "reviewed", "untrusted"}


@dataclass(frozen=True)
class AgentDefinition:
    """Canonical agent contract, independent from its executable binding."""

    id: str
    type: AgentType
    source_type: AgentSourceType
    source_ref: str
    capabilities: tuple[str, ...]
    accepts_context_profiles: tuple[str, ...]
    produces: tuple[str, ...]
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
            type=_agent_type(data),
            source_type=_source_type(data),
            source_ref=_required_str(data, "source_ref"),
            capabilities=_tuple_of_str(data, "capabilities"),
            accepts_context_profiles=_tuple_of_str(data, "accepts_context_profiles"),
            produces=_tuple_of_str(data, "produces"),
            compatible_coders=_tuple_of_str(data, "compatible_coders", required=False),
            trust_level=_trust_level(data),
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
            raise ValueError(f"coder {self.id!r} does not allow {name}={value!r}")


@dataclass(frozen=True)
class ContextProfileDefinition:
    id: str
    target_agent_types: tuple[AgentType, ...]
    collectors: tuple[str, ...]
    providers: tuple[str, ...] = ("local",)
    knowledge_types: tuple[str, ...] = ()
    allowed_write_paths: tuple[str, ...] = ()
    expected_outputs: tuple[str, ...] = ()
    max_items: int = 40
    max_input_tokens: int = 24_000
    max_depth: int = 3
    retrieval_filters: dict[str, object] = field(default_factory=dict)
    summarize_oversized: bool = True
    state_include: tuple[str, ...] = ()
    state_exclude: tuple[str, ...] = ()
    category_budgets: dict[str, int] = field(default_factory=dict)
    priorities: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, profile_id: str, data: dict[str, object]) -> ContextProfileDefinition:
        raw_types = _tuple_of_str(data, "target_agent_types")
        for item in raw_types:
            if item not in _AGENT_TYPES:
                raise ValueError(f"unsupported target agent type {item!r}")
        limits = _mapping(data.get("limits"), "limits")
        graph = _mapping(data.get("graph_retrieval"), "graph_retrieval")
        projection = _mapping(data.get("state_projection"), "state_projection")
        raw_budget = _mapping(data.get("budget"), "budget")
        raw_priorities = _mapping(data.get("priorities"), "priorities")
        return cls(
            id=profile_id,
            target_agent_types=cast(tuple[AgentType, ...], raw_types),
            collectors=_tuple_of_str(data, "collectors", required=False),
            providers=_tuple_of_str(data, "providers", required=False) or ("local",),
            knowledge_types=_tuple_of_str(data, "knowledge_types", required=False),
            allowed_write_paths=_tuple_of_str(data, "allowed_write_paths", required=False),
            expected_outputs=_tuple_of_str(data, "expected_outputs", required=False),
            max_items=_positive_int(limits, "max_items", 40),
            max_input_tokens=_positive_int(limits, "max_input_tokens", 24_000),
            max_depth=_positive_int(graph, "max_depth", 3),
            retrieval_filters=_mapping(data.get("retrieval_filters"), "retrieval_filters"),
            summarize_oversized=bool(limits.get("summarize_oversized", True)),
            state_include=_tuple_of_str(projection, "include", required=False),
            state_exclude=_tuple_of_str(projection, "exclude", required=False),
            category_budgets={
                str(key): _non_negative_int(raw_budget, str(key), 0) for key in raw_budget
            },
            priorities={str(key): int(str(value)) for key, value in raw_priorities.items()},
        )


@dataclass(frozen=True)
class ScriptDefinition:
    id: str
    command: tuple[str, ...]
    source: str = "repo"
    timeout_seconds: int = 120
    read_only: bool = True

    @classmethod
    def from_mapping(cls, script_id: str, data: dict[str, object]) -> ScriptDefinition:
        raw_command = data.get("command")
        if isinstance(raw_command, str):
            import shlex

            command = tuple(shlex.split(raw_command))
        else:
            command = _string_tuple(raw_command, "command")
        if not command:
            raise ValueError(f"script {script_id!r} requires a command")
        return cls(
            id=script_id,
            command=command,
            source=str(data.get("source", "repo")),
            timeout_seconds=_positive_int(data, "timeout_seconds", 120),
            read_only=bool(data.get("read_only", True)),
        )


@dataclass(frozen=True)
class GateDefinition:
    id: str
    scripts: tuple[str, ...]
    mode: Literal["all", "any"] = "all"

    @classmethod
    def from_mapping(cls, gate_id: str, data: dict[str, object]) -> GateDefinition:
        mode = str(data.get("mode", "all"))
        if mode not in {"all", "any"}:
            raise ValueError(f"gate {gate_id!r} mode must be 'all' or 'any'")
        return cls(
            id=gate_id,
            scripts=_tuple_of_str(data, "scripts"),
            mode=cast(Literal["all", "any"], mode),
        )


@dataclass(frozen=True)
class RepositoryDefinition:
    id: str
    path: str
    role: str = "member"
    trust_level: TrustLevel = "trusted"
    tags: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, repo_id: str, data: dict[str, object]) -> RepositoryDefinition:
        trust = str(data.get("trust_level", "trusted"))
        if trust not in _TRUST_LEVELS:
            raise ValueError(f"unsupported repository trust level {trust!r}")
        return cls(
            id=repo_id,
            path=_required_str(data, "path"),
            role=str(data.get("role", "member")),
            trust_level=cast(TrustLevel, trust),
            tags=_tuple_of_str(data, "tags", required=False),
        )


@dataclass(frozen=True)
class FlowStep:
    id: str
    agent: str
    context_profile: str
    type: str = "agent"
    coder: str | None = None
    needs: tuple[str, ...] = ()
    gates: tuple[str, ...] = ()
    handoff: tuple[str, ...] = ()
    retries: int = 0

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> FlowStep:
        return cls(
            id=_required_str(data, "id"),
            agent=_required_str(data, "agent"),
            context_profile=_required_str(data, "context_profile"),
            type=str(data.get("type", "agent")),
            coder=_optional_str(data, "coder"),
            needs=_tuple_of_str(data, "needs", required=False),
            gates=_tuple_of_str(data, "gates", required=False),
            handoff=_tuple_of_str(data, "handoff", required=False),
            retries=_non_negative_int(data, "retries", 0),
        )


@dataclass(frozen=True)
class FlowDefinition:
    id: str
    intents: tuple[str, ...]
    steps: tuple[FlowStep, ...]
    defaults: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, flow_id: str, data: dict[str, object]) -> FlowDefinition:
        trigger = _mapping(data.get("trigger"), "trigger")
        raw_steps = data.get("steps", [])
        if not isinstance(raw_steps, list):
            raise ValueError(f"flow {flow_id!r} steps must be a list")
        return cls(
            id=flow_id,
            intents=_tuple_of_str(trigger, "intents", required=False),
            steps=tuple(FlowStep.from_mapping(_expect_mapping(step)) for step in raw_steps),
            defaults=_mapping(data.get("defaults"), "defaults"),
        )


@dataclass(frozen=True)
class PolicyDefinition:
    require_confirmation: bool = True
    max_steps: int = 8
    max_context_tokens: int = 120_000
    max_step_context_tokens: int = 32_000
    max_timeout_seconds: int = 1_800
    allowed_sandboxes: tuple[str, ...] = ("read-only", "workspace-write")
    allow_network: bool = False
    max_retries: int = 2
    retry_backoff_seconds: int = 1
    retention_days: int = 30
    max_retained_runs: int = 100
    allow_untrusted_agents: bool = False
    max_parallel_steps: int = 1
    allow_forks: bool = True
    memory_read: bool = True
    memory_write: Literal["disabled", "explicit"] = "explicit"

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> PolicyDefinition:
        memory = _mapping(data.get("memory"), "memory")
        memory_write = str(memory.get("write", "explicit"))
        if memory_write not in {"disabled", "explicit"}:
            raise ValueError("policies.memory.write must be 'disabled' or 'explicit'")
        return cls(
            require_confirmation=bool(data.get("require_confirmation", True)),
            max_steps=_positive_int(data, "max_steps", 8),
            max_context_tokens=_positive_int(data, "max_context_tokens", 120_000),
            max_step_context_tokens=_positive_int(data, "max_step_context_tokens", 32_000),
            max_timeout_seconds=_positive_int(data, "max_timeout_seconds", 1_800),
            allowed_sandboxes=_tuple_of_str(data, "allowed_sandboxes", required=False)
            or ("read-only", "workspace-write"),
            allow_network=bool(data.get("allow_network", False)),
            max_retries=_non_negative_int(data, "max_retries", 2),
            retry_backoff_seconds=_non_negative_int(data, "retry_backoff_seconds", 1),
            retention_days=_positive_int(data, "retention_days", 30),
            max_retained_runs=_positive_int(data, "max_retained_runs", 100),
            allow_untrusted_agents=bool(data.get("allow_untrusted_agents", False)),
            max_parallel_steps=_positive_int(data, "max_parallel_steps", 1),
            allow_forks=bool(data.get("allow_forks", True)),
            memory_read=bool(memory.get("read", True)),
            memory_write=cast(Literal["disabled", "explicit"], memory_write),
        )


@dataclass(frozen=True)
class UserRequest:
    text: str
    intent: str | None = None
    repo: str = "current"
    target: str | None = None
    constraints: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanStep:
    id: str
    agent: str
    context_profile: str
    coder: str | None
    needs: tuple[str, ...]
    gates: tuple[str, ...] = ()
    handoff: tuple[str, ...] = ()
    model: str | None = None
    reasoning_effort: str | None = None
    max_context_tokens: int = 24_000
    sandbox: str = "workspace-write"
    timeout_seconds: int = 900
    agent_checksum: str | None = None
    retries: int = 0

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> PlanStep:
        return cls(
            id=_required_str(data, "id"),
            agent=_required_str(data, "agent"),
            context_profile=_required_str(data, "context_profile"),
            coder=_optional_str(data, "coder"),
            needs=_tuple_of_str(data, "needs", required=False),
            gates=_tuple_of_str(data, "gates", required=False),
            handoff=_tuple_of_str(data, "handoff", required=False),
            model=_optional_str(data, "model"),
            reasoning_effort=_optional_str(data, "reasoning_effort"),
            max_context_tokens=_positive_int(data, "max_context_tokens", 24_000),
            sandbox=str(data.get("sandbox", "workspace-write")),
            timeout_seconds=_positive_int(data, "timeout_seconds", 900),
            agent_checksum=_optional_str(data, "agent_checksum"),
            retries=_non_negative_int(data, "retries", 0),
        )

    def to_mapping(self) -> dict[str, object]:
        return _without_none(asdict(self))


@dataclass(frozen=True)
class ExecutionPlan:
    id: str
    request: UserRequest
    flow: str
    steps: tuple[PlanStep, ...]
    requires_confirmation: bool = True
    config_checksum: str | None = None
    planning_evidence: tuple[dict[str, object], ...] = ()
    version: int = 1
    demand_id: str | None = None
    parent_plan_id: str | None = None
    replan_reason: str | None = None
    replan_evidence_refs: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> ExecutionPlan:
        request_data = _mapping(data.get("request"), "request")
        raw_steps = data.get("steps", [])
        if not isinstance(raw_steps, list):
            raise ValueError("execution plan steps must be a list")
        return cls(
            id=_required_str(data, "id"),
            request=UserRequest(
                text=_required_str(request_data, "text"),
                intent=_optional_str(request_data, "intent"),
                repo=str(request_data.get("repo", "current")),
                target=_optional_str(request_data, "target"),
                constraints=_tuple_of_str(request_data, "constraints", required=False),
            ),
            flow=_required_str(data, "flow"),
            steps=tuple(PlanStep.from_mapping(_expect_mapping(step)) for step in raw_steps),
            requires_confirmation=bool(data.get("requires_confirmation", True)),
            config_checksum=_optional_str(data, "config_checksum"),
            planning_evidence=tuple(
                _expect_mapping(item) for item in _list(data.get("planning_evidence"))
            ),
            version=_positive_int(data, "version", 1),
            demand_id=_optional_str(data, "demand_id"),
            parent_plan_id=_optional_str(data, "parent_plan_id"),
            replan_reason=_optional_str(data, "replan_reason"),
            replan_evidence_refs=_tuple_of_str(data, "replan_evidence_refs", required=False),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "id": self.id,
            "request": _without_none(asdict(self.request)),
            "flow": self.flow,
            "requires_confirmation": self.requires_confirmation,
            "config_checksum": self.config_checksum,
            "steps": [step.to_mapping() for step in self.steps],
            "planning_evidence": list(self.planning_evidence),
            "version": self.version,
            "demand_id": self.demand_id,
            "parent_plan_id": self.parent_plan_id,
            "replan_reason": self.replan_reason,
            "replan_evidence_refs": list(self.replan_evidence_refs),
        }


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
    if not isinstance(value, list | tuple):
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


def _list(value: object) -> list[object]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("expected list")
    return value


def _agent_type(data: dict[str, object]) -> AgentType:
    value = _required_str(data, "type")
    if value not in _AGENT_TYPES:
        raise ValueError(f"unsupported agent type {value!r}")
    return cast(AgentType, value)


def _source_type(data: dict[str, object]) -> AgentSourceType:
    value = _required_str(data, "source_type")
    if value not in _SOURCE_TYPES:
        raise ValueError(f"unsupported agent source_type {value!r}")
    return cast(AgentSourceType, value)


def _trust_level(data: dict[str, object]) -> TrustLevel:
    value = str(data.get("trust_level", "trusted"))
    if value not in _TRUST_LEVELS:
        raise ValueError(f"unsupported trust level {value!r}")
    return cast(TrustLevel, value)


def _without_none(data: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in data.items() if value is not None}
