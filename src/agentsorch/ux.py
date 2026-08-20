"""UX interpretation of natural-language requests before deterministic planning."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol, cast

from agentsorch.execution.adapters import CoderAdapter, CoderAdapterError
from agentsorch.models import CoderDefinition, FlowDefinition, PlanStep, UserRequest


class UXError(ValueError):
    pass


@dataclass(frozen=True)
class UXDecision:
    request: UserRequest
    flow_id: str
    confidence: float
    interpreted_by: str
    explanation: str


class UXInterpreter(Protocol):
    def interpret(self, text: str, *, repo: str = "current") -> UXDecision: ...


class RuleBasedUXAgent:
    """Cheap deterministic interpretation for clear, common engineering intents."""

    _INTENT_TERMS: ClassVar[dict[str, set[str]]] = {
        "tests": {
            "test",
            "tests",
            "teste",
            "testes",
            "cobertura",
            "cobrir",
            "coverage",
            "pytest",
            "unitario",
            "unitarios",
        },
        "feature": {
            "feature",
            "implementar",
            "implement",
            "adicionar",
            "add",
            "criar",
            "create",
            "funcionalidade",
        },
    }

    def __init__(self, flows: dict[str, FlowDefinition]) -> None:
        self.flows = flows

    def interpret(self, text: str, *, repo: str = "current") -> UXDecision:
        words = {word.lower() for word in re.findall(r"[\w-]+", text)}
        scores = {intent: len(words & terms) for intent, terms in self._INTENT_TERMS.items()}
        intent = max(scores, key=scores.__getitem__) if any(scores.values()) else None
        flow = _flow_for_intent(self.flows, intent)
        if flow is None:
            flow = next(iter(self.flows.values()))
        confidence = 0.95 if intent and scores[intent] >= 2 else 0.75 if intent else 0.25
        request = UserRequest(
            text=text,
            intent=intent,
            repo=repo,
            target=_infer_target(text),
        )
        return UXDecision(
            request=request,
            flow_id=flow.id,
            confidence=confidence,
            interpreted_by="rules",
            explanation=(
                f"Intent {intent!r} selected from explicit terms."
                if intent
                else f"No explicit intent found; using default flow {flow.id!r}."
            ),
        )


class CoderUXAgent:
    """LLM-backed interpreter using a configured coder in a read-only sandbox."""

    def __init__(
        self,
        *,
        flows: dict[str, FlowDefinition],
        coder: CoderDefinition,
        adapter: CoderAdapter,
        workspace: Path,
        model: str | None = None,
        reasoning_effort: str | None = "low",
        timeout_seconds: int = 120,
    ) -> None:
        self.flows = flows
        self.coder = coder
        self.adapter = adapter
        self.workspace = workspace.resolve()
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds

    def interpret(self, text: str, *, repo: str = "current") -> UXDecision:
        flow_catalog = {flow.id: {"intents": list(flow.intents)} for flow in self.flows.values()}
        prompt = (
            "You are the AgentsOrch UX interpreter. Classify the engineering request using only "
            "the provided flow catalog. Do not inspect or modify files. Return exactly one JSON "
            "object with keys intent, flow_id, target, confidence, explanation. confidence must "
            "be between 0 and 1.\n\n"
            f"Flow catalog:\n{json.dumps(flow_catalog, ensure_ascii=False)}\n\n"
            f"Request:\n{text}"
        )
        step = PlanStep(
            id="ux-interpretation",
            agent="ux-intake",
            context_profile="functional",
            coder=self.coder.id,
            needs=(),
            model=self.model or self.coder.default_model,
            reasoning_effort=self.reasoning_effort,
            max_context_tokens=4_000,
            sandbox="read-only",
            timeout_seconds=self.timeout_seconds,
        )
        invocation = self.adapter.build_invocation(
            self.coder,
            step,
            prompt=prompt,
            workspace=self.workspace,
            expected_outputs=("intent", "flow_id", "target", "confidence", "explanation"),
        )
        result = self.adapter.run(invocation)
        if result.status != "succeeded":
            raise UXError(f"UX coder failed: {result.stderr.strip() or result.final_message}")
        payload = _parse_json_object(result.final_message)
        flow_id = str(payload.get("flow_id", ""))
        if flow_id not in self.flows:
            raise UXError(f"UX coder selected unknown flow {flow_id!r}")
        intent = str(payload.get("intent", "")).strip() or None
        target = str(payload.get("target", "")).strip() or _infer_target(text)
        try:
            confidence = float(cast(float | int | str, payload.get("confidence", 0.5)))
        except (TypeError, ValueError) as exc:
            raise UXError("UX coder returned invalid confidence") from exc
        return UXDecision(
            request=UserRequest(text=text, intent=intent, repo=repo, target=target),
            flow_id=flow_id,
            confidence=max(0.0, min(1.0, confidence)),
            interpreted_by=f"coder:{self.coder.id}",
            explanation=str(payload.get("explanation", "LLM flow selection")),
        )


class HybridUXAgent:
    def __init__(
        self,
        rules: RuleBasedUXAgent,
        llm: CoderUXAgent | None,
        *,
        confidence_threshold: float = 0.8,
    ) -> None:
        self.rules = rules
        self.llm = llm
        self.confidence_threshold = confidence_threshold

    def interpret(self, text: str, *, repo: str = "current") -> UXDecision:
        decision = self.rules.interpret(text, repo=repo)
        if decision.confidence >= self.confidence_threshold or self.llm is None:
            return decision
        try:
            return self.llm.interpret(text, repo=repo)
        except (UXError, CoderAdapterError):
            return decision


def _flow_for_intent(flows: dict[str, FlowDefinition], intent: str | None) -> FlowDefinition | None:
    if not intent:
        return None
    for flow in flows.values():
        if intent in flow.intents:
            return flow
    return None


def _infer_target(text: str) -> str | None:
    path = re.search(r"(?:[\w.-]+/)+[\w.-]+", text)
    if path:
        return path.group(0).rstrip(".,:;")
    named = re.search(
        r"(?:classe|class|servico|service|funcao|function|metodo|method)\s+"
        r"[`'\"]?([A-Za-z_][A-Za-z0-9_]*)",
        text,
        flags=re.IGNORECASE,
    )
    return named.group(1) if named else None


def _parse_json_object(value: str) -> dict[str, object]:
    stripped = value.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.DOTALL)
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            raise UXError("UX coder did not return a JSON object") from None
        try:
            payload = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError as exc:
            raise UXError("UX coder returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise UXError("UX coder response must be a JSON object")
    return {str(key): item for key, item in payload.items()}
