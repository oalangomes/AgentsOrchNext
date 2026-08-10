"""Deterministic validation and planning for declarative AgentsOrch flows."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace

from agentsorch.contracts import Demand, stable_id
from agentsorch.models import (
    AgentDefinition,
    CoderDefinition,
    ContextProfileDefinition,
    ExecutionPlan,
    FlowDefinition,
    PlanStep,
    PolicyDefinition,
    UserRequest,
)


class Planner:
    def __init__(
        self,
        *,
        agents: dict[str, AgentDefinition],
        flows: dict[str, FlowDefinition],
        coders: dict[str, CoderDefinition] | None = None,
        context_profiles: dict[str, ContextProfileDefinition] | None = None,
        policy: PolicyDefinition | None = None,
        config_checksum: str | None = None,
        gate_ids: set[str] | None = None,
    ) -> None:
        if not agents:
            raise ValueError("at least one agent definition is required")
        if not flows:
            raise ValueError("at least one flow definition is required")
        self._agents = agents
        self._flows = flows
        self._coders = coders or {}
        self._profiles = context_profiles or {}
        self._policy = policy or PolicyDefinition()
        self._config_checksum = config_checksum
        self._gate_ids = gate_ids or set()

    def select_flow(self, request: UserRequest, *, flow_id: str | None = None) -> FlowDefinition:
        if flow_id:
            try:
                return self._flows[flow_id]
            except KeyError as exc:
                raise ValueError(f"unknown flow {flow_id!r}") from exc
        if request.intent:
            for flow in self._flows.values():
                if request.intent in flow.intents:
                    return flow
            raise ValueError(f"no flow accepts intent {request.intent!r}")
        return next(iter(self._flows.values()))

    def plan(
        self,
        request: UserRequest,
        *,
        flow_id: str | None = None,
        coder: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        max_context_tokens: int | None = None,
        sandbox: str | None = None,
        timeout_seconds: int | None = None,
        agent_overrides: dict[str, str] | None = None,
        context_profile_overrides: dict[str, str] | None = None,
        flow_override: FlowDefinition | None = None,
        planning_evidence: tuple[dict[str, object], ...] = (),
    ) -> ExecutionPlan:
        if flow_override and flow_id:
            raise ValueError("flow_id and flow_override are mutually exclusive")
        flow = flow_override or self.select_flow(request, flow_id=flow_id)
        if len(flow.steps) > self._policy.max_steps:
            raise ValueError(f"flow {flow.id!r} exceeds policy max_steps={self._policy.max_steps}")
        steps: list[PlanStep] = []
        seen_step_ids: set[str] = set()
        agent_overrides = agent_overrides or {}
        context_profile_overrides = context_profile_overrides or {}
        flow_step_ids = {step.id for step in flow.steps}
        unknown_override_steps = sorted(
            (set(agent_overrides) | set(context_profile_overrides)) - flow_step_ids
        )
        if unknown_override_steps:
            raise ValueError(f"overrides reference unknown steps {unknown_override_steps}")

        for source_step in flow.steps:
            if source_step.id in seen_step_ids:
                raise ValueError(f"duplicated flow step id {source_step.id!r}")
            seen_step_ids.add(source_step.id)

            resolved_agent_id = agent_overrides.get(source_step.id, source_step.agent)
            resolved_profile_id = context_profile_overrides.get(
                source_step.id, source_step.context_profile
            )
            agent = self._agents.get(resolved_agent_id)
            if agent is None:
                raise ValueError(f"flow {flow.id!r} references unknown agent {resolved_agent_id!r}")
            if resolved_profile_id not in agent.accepts_context_profiles:
                raise ValueError(
                    f"agent {agent.id!r} does not accept context profile {resolved_profile_id!r}"
                )
            if agent.trust_level == "untrusted" and not self._policy.allow_untrusted_agents:
                raise ValueError(f"agent {agent.id!r} is untrusted and blocked by policy")
            profile = self._profiles.get(resolved_profile_id)
            if self._profiles and profile is None:
                raise ValueError(f"unknown context profile {resolved_profile_id!r}")
            if profile and agent.type not in profile.target_agent_types:
                raise ValueError(
                    f"context profile {profile.id!r} does not target agent type {agent.type!r}"
                )
            for dependency in source_step.needs:
                if dependency not in seen_step_ids:
                    raise ValueError(
                        f"step {source_step.id!r} depends on unknown or later step {dependency!r}"
                    )
            if self._gate_ids:
                unknown_gates = sorted(set(source_step.gates) - self._gate_ids)
                if unknown_gates:
                    raise ValueError(
                        f"step {source_step.id!r} references unknown gates {unknown_gates}"
                    )

            default_coder = _optional_default(flow, "coder")
            if coder and agent.compatible_coders:
                resolved_coder = coder
            elif source_step.coder:
                resolved_coder = source_step.coder
            elif default_coder in agent.compatible_coders:
                resolved_coder = default_coder
            else:
                resolved_coder = None
            if resolved_coder and resolved_coder not in agent.compatible_coders:
                raise ValueError(
                    f"agent {agent.id!r} is not compatible with coder {resolved_coder!r}"
                )
            coder_definition = self._coders.get(resolved_coder) if resolved_coder else None
            if resolved_coder and self._coders and coder_definition is None:
                raise ValueError(f"unknown coder {resolved_coder!r}")

            resolved_model = (
                (
                    model
                    or _optional_default(flow, "model")
                    or (coder_definition.default_model if coder_definition else None)
                )
                if resolved_coder
                else None
            )
            resolved_reasoning = (
                (
                    reasoning_effort
                    or _optional_default(flow, "reasoning_effort")
                    or _coder_default(coder_definition, "reasoning_effort")
                )
                if resolved_coder
                else None
            )
            resolved_sandbox = (
                sandbox
                or _optional_default(flow, "sandbox")
                or _coder_default(coder_definition, "sandbox")
                or ("workspace-write" if resolved_coder else "read-only")
            )
            requested_context = (
                max_context_tokens
                or _integer_default(flow, "max_context_tokens")
                or _coder_default_int(coder_definition, "max_context_tokens")
                or (profile.max_input_tokens if profile else 24_000)
            )
            resolved_context = min(requested_context, self._policy.max_step_context_tokens)
            requested_timeout = (
                timeout_seconds
                or _integer_default(flow, "timeout_seconds")
                or _coder_default_int(coder_definition, "timeout_seconds")
                or 900
            )
            resolved_timeout = min(requested_timeout, self._policy.max_timeout_seconds)

            if resolved_sandbox not in self._policy.allowed_sandboxes:
                raise ValueError(f"sandbox {resolved_sandbox!r} is not allowed by policy")
            if coder_definition:
                if (
                    resolved_reasoning
                    and "reasoning_effort" not in coder_definition.allowed_options
                ):
                    raise ValueError(
                        f"coder {coder_definition.id!r} does not support reasoning_effort"
                    )
                coder_definition.validate_option("model", resolved_model)
                coder_definition.validate_option("reasoning_effort", resolved_reasoning)
                coder_definition.validate_option("sandbox", resolved_sandbox)

            steps.append(
                PlanStep(
                    id=source_step.id,
                    agent=resolved_agent_id,
                    context_profile=resolved_profile_id,
                    coder=resolved_coder,
                    needs=source_step.needs,
                    gates=source_step.gates,
                    handoff=source_step.handoff,
                    model=resolved_model,
                    reasoning_effort=resolved_reasoning,
                    max_context_tokens=resolved_context,
                    sandbox=resolved_sandbox,
                    timeout_seconds=resolved_timeout,
                    agent_checksum=agent.checksum,
                    retries=min(source_step.retries, self._policy.max_retries),
                )
            )

        total_context = sum(step.max_context_tokens for step in steps)
        if total_context > self._policy.max_context_tokens:
            raise ValueError(
                f"plan context budget {total_context} exceeds policy maximum "
                f"{self._policy.max_context_tokens}"
            )
        plan_steps = tuple(steps)
        demand = Demand.from_request(request)
        return ExecutionPlan(
            id=_plan_id(
                request=request,
                flow=flow,
                steps=plan_steps,
                config_checksum=self._config_checksum,
                planning_evidence=planning_evidence,
            ),
            request=request,
            flow=flow.id,
            steps=plan_steps,
            requires_confirmation=self._policy.require_confirmation,
            config_checksum=self._config_checksum,
            planning_evidence=planning_evidence,
            demand_id=demand.id,
        )

    def replan(
        self,
        previous: ExecutionPlan,
        *,
        reason: str,
        flow_id: str | None = None,
        evidence_refs: tuple[str, ...] = (),
    ) -> ExecutionPlan:
        """Create an immutable successor plan linked to the previous version."""

        if not reason.strip():
            raise ValueError("replan reason must not be empty")
        candidate = (
            previous
            if flow_id is None or flow_id == previous.flow
            else self.plan(previous.request, flow_id=flow_id)
        )
        version = previous.version + 1
        plan_id = stable_id(
            "plan",
            {
                "parent": previous.id,
                "version": version,
                "reason": reason,
                "evidence_refs": evidence_refs,
                "candidate": candidate.to_mapping(),
            },
        )
        return replace(
            candidate,
            id=plan_id,
            version=version,
            demand_id=previous.demand_id or Demand.from_request(previous.request).id,
            parent_plan_id=previous.id,
            replan_reason=reason.strip(),
            replan_evidence_refs=evidence_refs,
        )


def _plan_id(
    *,
    request: UserRequest,
    flow: FlowDefinition,
    steps: tuple[PlanStep, ...],
    config_checksum: str | None = None,
    planning_evidence: tuple[dict[str, object], ...] = (),
) -> str:
    payload = {
        "request": {
            "text": request.text,
            "intent": request.intent,
            "repo": request.repo,
            "target": request.target,
            "constraints": list(request.constraints),
        },
        "flow": flow.id,
        "config_checksum": config_checksum,
        "steps": [step.to_mapping() for step in steps],
        "planning_evidence": list(planning_evidence),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return f"plan_{digest[:12]}"


def _optional_default(flow: FlowDefinition, key: str) -> str | None:
    value = flow.defaults.get(key)
    if value is None or not str(value).strip():
        return None
    return str(value).strip()


def _integer_default(flow: FlowDefinition, key: str) -> int | None:
    value = flow.defaults.get(key)
    if value is None:
        return None
    return int(str(value))


def _coder_default(coder: CoderDefinition | None, key: str) -> str | None:
    if coder is None:
        return None
    value = coder.defaults.get(key)
    return str(value) if value is not None else None


def _coder_default_int(coder: CoderDefinition | None, key: str) -> int | None:
    value = coder.defaults.get(key) if coder else None
    return int(str(value)) if value is not None else None
