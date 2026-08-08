"""Core typed contracts for the new AgentsOrch runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, cast

AgentSourceType = Literal["builtin", "repo-owned", "adopted", "external"]
AgentType = Literal["ux", "functional", "architecture", "developer", "qa", "review"]
_AGENT_TYPES = {"ux", "functional", "architecture", "developer", "qa", "review"}
_SOURCE_TYPES = {"builtin", "repo-owned", "adopted", "external"}


@dataclass(frozen=True)
class AgentDefinition:
    """Canonical agent contract, independent from its implementation binding."""

    id: str
    type: AgentType
    source_type: AgentSourceType
    source_ref: str
    capabilities: tuple[str, ...]
    accepts_context_profiles: tuple[str, ...]
    produces: tuple[str, ...]
    compatible_coders: tuple[str, ...] = ()
    trust_level: str = "trusted"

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
            trust_level=str(data.get("trust_level", "trusted")),
        )


@dataclass(frozen=True)
class FlowStep:
    id: str
    agent: str
    context_profile: str
    type: str = "agent"
    coder: str | None = None
    needs: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> FlowStep:
        return cls(
            id=_required_str(data, "id"),
            agent=_required_str(data, "agent"),
            context_profile=_required_str(data, "context_profile"),
            type=str(data.get("type", "agent")),
            coder=_optional_str(data, "coder"),
            needs=_tuple_of_str(data, "needs", required=False),
        )


@dataclass(frozen=True)
class FlowDefinition:
    id: str
    intents: tuple[str, ...]
    steps: tuple[FlowStep, ...]
    defaults: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, flow_id: str, data: dict[str, object]) -> FlowDefinition:
        trigger = data.get("trigger", {})
        if not isinstance(trigger, dict):
            raise ValueError(f"flow {flow_id!r} trigger must be a mapping")

        raw_steps = data.get("steps", [])
        if not isinstance(raw_steps, list):
            raise ValueError(f"flow {flow_id!r} steps must be a list")

        defaults = data.get("defaults", {})
        if defaults is None:
            defaults = {}
        if not isinstance(defaults, dict):
            raise ValueError(f"flow {flow_id!r} defaults must be a mapping")

        return cls(
            id=flow_id,
            intents=_tuple_of_str(trigger, "intents", required=False),
            steps=tuple(FlowStep.from_mapping(_expect_mapping(step)) for step in raw_steps),
            defaults={str(key): str(value) for key, value in defaults.items()},
        )


@dataclass(frozen=True)
class UserRequest:
    text: str
    intent: str | None = None
    repo: str = "current"


@dataclass(frozen=True)
class PlanStep:
    id: str
    agent: str
    context_profile: str
    coder: str | None
    needs: tuple[str, ...]


@dataclass(frozen=True)
class ExecutionPlan:
    id: str
    request: UserRequest
    flow: str
    steps: tuple[PlanStep, ...]


def _required_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key!r} is required and must be a non-empty string")
    return value


def _optional_str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key!r} must be a non-empty string when provided")
    return value


def _tuple_of_str(
    data: dict[str, object], key: str, *, required: bool = True
) -> tuple[str, ...]:
    value = data.get(key)
    if value is None:
        if required:
            raise ValueError(f"{key!r} is required")
        return ()
    if not isinstance(value, list | tuple):
        raise ValueError(f"{key!r} must be a list of strings")
    values = tuple(str(item) for item in value if str(item))
    if required and not values:
        raise ValueError(f"{key!r} must not be empty")
    return values


def _expect_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected mapping")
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
