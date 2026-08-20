"""Optional multi-advisor flow decomposition with deterministic validation and selection."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agentsorch.execution.adapters import CoderAdapter, CoderAdapterError
from agentsorch.models import (
    AgentDefinition,
    CoderDefinition,
    ContextProfileDefinition,
    FlowDefinition,
    PlanStep,
    UserRequest,
)
from agentsorch.planner import Planner


class DecompositionError(ValueError):
    pass


@dataclass(frozen=True)
class DecompositionResult:
    flow: FlowDefinition
    evidence: tuple[dict[str, object], ...]


class MultiAgentDecomposer:
    def __init__(
        self,
        *,
        workspace: Path,
        agents: dict[str, AgentDefinition],
        coders: dict[str, CoderDefinition],
        profiles: dict[str, ContextProfileDefinition],
        flows: dict[str, FlowDefinition],
        planner: Planner,
        adapter: CoderAdapter,
        coder_id: str,
        advisor_ids: tuple[str, ...],
        gate_ids: tuple[str, ...] = (),
        source_text: Callable[[AgentDefinition], str],
        model: str | None = None,
        reasoning_effort: str | None = "low",
        timeout_seconds: int = 120,
    ) -> None:
        self.workspace = workspace.resolve()
        self.agents = agents
        self.coders = coders
        self.profiles = profiles
        self.flows = flows
        self.planner = planner
        self.adapter = adapter
        self.coder_id = coder_id
        self.advisor_ids = advisor_ids
        self.gate_ids = gate_ids
        self.source_text = source_text
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds

    def decompose(
        self, request: UserRequest, *, baseline_flow: FlowDefinition
    ) -> DecompositionResult:
        coder = self.coders.get(self.coder_id)
        if coder is None:
            raise DecompositionError(f"unknown planning coder {self.coder_id!r}")
        proposals: list[tuple[str, FlowDefinition]] = [("deterministic-baseline", baseline_flow)]
        evidence: list[dict[str, object]] = [
            {
                "advisor": "deterministic-baseline",
                "status": "accepted",
                "flow": baseline_flow.id,
                "signature": _flow_signature(baseline_flow),
            }
        ]
        for advisor_id in self.advisor_ids:
            agent = self.agents.get(advisor_id)
            if agent is None or agent.type != "planning":
                evidence.append(
                    {"advisor": advisor_id, "status": "rejected", "error": "invalid planner agent"}
                )
                continue
            if self.coder_id not in agent.compatible_coders:
                evidence.append(
                    {"advisor": advisor_id, "status": "rejected", "error": "incompatible coder"}
                )
                continue
            try:
                flow = self._proposal(agent, coder, request, baseline_flow)
                self.planner.plan(request, flow_override=flow)
            except (ValueError, CoderAdapterError, DecompositionError) as exc:
                evidence.append({"advisor": advisor_id, "status": "rejected", "error": str(exc)})
                continue
            proposals.append((advisor_id, flow))
            evidence.append(
                {
                    "advisor": advisor_id,
                    "status": "accepted",
                    "flow": flow.id,
                    "signature": _flow_signature(flow),
                }
            )
        selected_advisor, selected = _select_consensus(proposals)
        evidence.append(
            {
                "advisor": "consensus",
                "status": "selected",
                "selected_advisor": selected_advisor,
                "flow": selected.id,
                "signature": _flow_signature(selected),
            }
        )
        return DecompositionResult(flow=selected, evidence=tuple(evidence))

    def _proposal(
        self,
        agent: AgentDefinition,
        coder: CoderDefinition,
        request: UserRequest,
        baseline_flow: FlowDefinition,
    ) -> FlowDefinition:
        catalog = {
            "agents": {
                item.id: {
                    "type": item.type,
                    "profiles": list(item.accepts_context_profiles),
                    "coders": list(item.compatible_coders),
                }
                for item in self.agents.values()
                if item.type not in {"planning", "configuration", "ux"}
            },
            "profiles": sorted(self.profiles),
            "gates": list(self.gate_ids),
            "flows": {item.id: _flow_mapping(item) for item in self.flows.values()},
        }
        prompt = (
            "You are one advisor in an AgentsOrch planning panel. Do not inspect or modify files. "
            "Propose a concise declarative flow using only catalog agents and profiles. Return "
            "exactly one JSON object with keys id, trigger, steps, defaults, rationale. Each step "
            "must contain id, agent, context_profile and may contain coder, needs, gates, handoff, "
            "retries. Dependencies must refer only to earlier steps. Use only gates explicitly "
            "listed in the catalog; when the list is empty, emit no gates.\n\n"
            f"Advisor instructions:\n{self.source_text(agent)}\n\n"
            f"Request:\n{request.text}\n\n"
            f"Baseline flow:\n{json.dumps(_flow_mapping(baseline_flow))}\n\n"
            f"Catalog:\n{json.dumps(catalog)}"
        )
        step = PlanStep(
            id=f"planning-{agent.id}",
            agent=agent.id,
            context_profile="planning",
            coder=coder.id,
            needs=(),
            model=self.model or coder.default_model,
            reasoning_effort=self.reasoning_effort,
            max_context_tokens=8_000,
            sandbox="read-only",
            timeout_seconds=self.timeout_seconds,
        )
        invocation = self.adapter.build_invocation(
            coder,
            step,
            prompt=prompt,
            workspace=self.workspace,
            expected_outputs=("flow_proposal", "rationale"),
        )
        result = self.adapter.run(invocation)
        if result.status != "succeeded":
            raise DecompositionError(result.stderr.strip() or "planning advisor failed")
        payload = _json_object(result.final_message)
        payload.pop("rationale", None)
        proposed_id = str(payload.get("id", f"assisted-{agent.id}"))
        return FlowDefinition.from_mapping(proposed_id, payload)


def _select_consensus(
    proposals: list[tuple[str, FlowDefinition]],
) -> tuple[str, FlowDefinition]:
    counts: dict[str, int] = {}
    for _, flow in proposals:
        signature = _flow_signature(flow)
        counts[signature] = counts.get(signature, 0) + 1
    return min(
        proposals,
        key=lambda item: (
            -counts[_flow_signature(item[1])],
            len(item[1].steps),
            item[0] != "deterministic-baseline",
            item[0],
        ),
    )


def _flow_signature(flow: FlowDefinition) -> str:
    payload = [
        {
            "agent": step.agent,
            "profile": step.context_profile,
            "coder": step.coder,
            "needs": list(step.needs),
            "gates": list(step.gates),
            "handoff": list(step.handoff),
            "retries": step.retries,
        }
        for step in flow.steps
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def _flow_mapping(flow: FlowDefinition) -> dict[str, object]:
    return {
        "trigger": {"intents": list(flow.intents)},
        "steps": [
            {
                "id": step.id,
                "agent": step.agent,
                "context_profile": step.context_profile,
                "type": step.type,
                "coder": step.coder,
                "needs": list(step.needs),
                "gates": list(step.gates),
                "handoff": list(step.handoff),
                "retries": step.retries,
            }
            for step in flow.steps
        ],
        "defaults": flow.defaults,
    }


def _json_object(value: str) -> dict[str, object]:
    stripped = value.strip()
    if stripped.startswith("```"):
        stripped = stripped.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise DecompositionError("planning advisor did not return JSON") from exc
    if not isinstance(payload, dict):
        raise DecompositionError("planning advisor response must be an object")
    return {str(key): item for key, item in payload.items()}
