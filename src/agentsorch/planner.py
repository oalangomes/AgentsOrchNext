"""Deterministic planner for declarative AgentsOrch flows."""

from __future__ import annotations

import hashlib
import json

from agentsorch.models import AgentDefinition, ExecutionPlan, FlowDefinition, PlanStep, UserRequest


class Planner:
    def __init__(
        self,
        *,
        agents: dict[str, AgentDefinition],
        flows: dict[str, FlowDefinition],
    ) -> None:
        if not agents:
            raise ValueError("at least one agent definition is required")
        if not flows:
            raise ValueError("at least one flow definition is required")
        self._agents = agents
        self._flows = flows

    def select_flow(self, request: UserRequest) -> FlowDefinition:
        if request.intent:
            for flow in self._flows.values():
                if request.intent in flow.intents:
                    return flow
            raise ValueError(f"no flow accepts intent {request.intent!r}")

        return next(iter(self._flows.values()))

    def plan(self, request: UserRequest) -> ExecutionPlan:
        flow = self.select_flow(request)
        steps: list[PlanStep] = []
        seen_step_ids: set[str] = set()

        for step in flow.steps:
            if step.id in seen_step_ids:
                raise ValueError(f"duplicated flow step id {step.id!r}")
            seen_step_ids.add(step.id)

            agent = self._agents.get(step.agent)
            if agent is None:
                raise ValueError(f"flow {flow.id!r} references unknown agent {step.agent!r}")
            if step.context_profile not in agent.accepts_context_profiles:
                raise ValueError(
                    f"agent {agent.id!r} does not accept context profile "
                    f"{step.context_profile!r}"
                )
            for dependency in step.needs:
                if dependency not in seen_step_ids:
                    raise ValueError(
                        f"step {step.id!r} depends on unknown or later step {dependency!r}"
                    )
            if step.coder and step.coder not in agent.compatible_coders:
                raise ValueError(f"agent {agent.id!r} is not compatible with coder {step.coder!r}")

            steps.append(
                PlanStep(
                    id=step.id,
                    agent=step.agent,
                    context_profile=step.context_profile,
                    coder=step.coder,
                    needs=step.needs,
                )
            )

        return ExecutionPlan(
            id=_plan_id(request=request, flow=flow, steps=tuple(steps)),
            request=request,
            flow=flow.id,
            steps=tuple(steps),
        )


def _plan_id(*, request: UserRequest, flow: FlowDefinition, steps: tuple[PlanStep, ...]) -> str:
    payload = {
        "request": {"text": request.text, "intent": request.intent, "repo": request.repo},
        "flow": flow.id,
        "steps": [
            {
                "id": step.id,
                "agent": step.agent,
                "context_profile": step.context_profile,
                "coder": step.coder,
                "needs": list(step.needs),
            }
            for step in steps
        ],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return f"plan_{digest[:12]}"
