"""Deterministic context-first planning.

The first vertical intentionally plans a single governed execution step from a
Demand, a context profile, and an executor. No agent registry or flow catalog is
required.
"""

from __future__ import annotations

from dataclasses import replace

from agentsorch.contracts import Demand, stable_id
from agentsorch.models import (
    CoderDefinition,
    ContextProfileDefinition,
    ExecutionPlan,
    PlanStep,
    PolicyDefinition,
    UserRequest,
)


class Planner:
    def __init__(
        self,
        *,
        coders: dict[str, CoderDefinition],
        context_profiles: dict[str, ContextProfileDefinition],
        policy: PolicyDefinition,
        default_profile: str,
        default_executor: str,
        config_checksum: str | None = None,
    ) -> None:
        if not context_profiles:
            raise ValueError("at least one context profile is required")
        if not coders:
            raise ValueError("at least one executor is required")
        if default_profile not in context_profiles:
            raise ValueError(f"unknown default context profile {default_profile!r}")
        if default_executor not in coders:
            raise ValueError(f"unknown default executor {default_executor!r}")
        self._coders = coders
        self._profiles = context_profiles
        self._policy = policy
        self._config_checksum = config_checksum
        self._default_profile = default_profile
        self._default_executor = default_executor

    def plan(
        self,
        request: UserRequest,
        *,
        profile: str | None = None,
        executor: str | None = None,
        objective: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        max_context_tokens: int | None = None,
        sandbox: str | None = None,
        timeout_seconds: int | None = None,
    ) -> ExecutionPlan:
        demand = Demand.from_request(request)
        profile_id = profile or self._default_profile
        executor_id = executor or self._default_executor
        step = self._build_step(
            request=request,
            profile_id=profile_id,
            executor_id=executor_id,
            objective=objective,
            model=model,
            reasoning_effort=reasoning_effort,
            max_context_tokens=max_context_tokens,
            sandbox=sandbox,
            timeout_seconds=timeout_seconds,
        )
        plan_id = stable_id(
            "plan",
            {
                "demand_id": demand.id,
                "profile": profile_id,
                "executor": executor_id,
                "step": step.to_mapping(),
                "config": self._config_checksum,
            },
        )
        return ExecutionPlan(
            id=plan_id,
            demand_id=demand.id,
            steps=(step,),
            requires_confirmation=self._policy.require_confirmation,
            config_checksum=self._config_checksum,
        )

    def replan(
        self,
        previous: ExecutionPlan,
        *,
        reason: str,
        profile: str | None = None,
        executor: str | None = None,
        evidence_refs: tuple[str, ...] = (),
    ) -> ExecutionPlan:
        if not reason.strip():
            raise ValueError("replan reason must not be empty")
        previous_step = previous.steps[0]
        profile_id = profile or previous_step.profile
        executor_id = executor or previous_step.executor
        if profile_id not in self._profiles:
            raise ValueError(f"unknown context profile {profile_id!r}")
        if executor_id not in self._coders:
            raise ValueError(f"unknown executor {executor_id!r}")

        next_step = replace(previous_step, profile=profile_id)
        if executor_id != previous_step.executor:
            request = UserRequest(text=previous_step.objective)
            rebound = self._build_step(
                request=request,
                profile_id=profile_id,
                executor_id=executor_id,
                objective=previous_step.objective,
            )
            next_step = replace(
                rebound,
                id=previous_step.id,
                needs=previous_step.needs,
                gates=previous_step.gates,
                agent=previous_step.agent,
                agent_checksum=previous_step.agent_checksum,
                handoff=previous_step.handoff,
            )

        version = previous.version + 1
        plan_id = stable_id(
            "plan",
            {
                "parent": previous.id,
                "version": version,
                "reason": reason.strip(),
                "step": next_step.to_mapping(),
                "evidence_refs": evidence_refs,
            },
        )
        return replace(
            previous,
            id=plan_id,
            version=version,
            steps=(next_step,),
            parent_plan_id=previous.id,
            replan_reason=reason.strip(),
            replan_evidence_refs=evidence_refs,
        )

    def _build_step(
        self,
        *,
        request: UserRequest,
        profile_id: str,
        executor_id: str,
        objective: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        max_context_tokens: int | None = None,
        sandbox: str | None = None,
        timeout_seconds: int | None = None,
    ) -> PlanStep:
        profile_definition = self._profiles.get(profile_id)
        if profile_definition is None:
            raise ValueError(f"unknown context profile {profile_id!r}")
        executor_definition = self._coders.get(executor_id)
        if executor_definition is None:
            raise ValueError(f"unknown executor {executor_id!r}")

        resolved_model = model or executor_definition.default_model
        resolved_reasoning = (
            reasoning_effort
            or _optional_default(executor_definition, "reasoning_effort")
        )
        resolved_sandbox = sandbox or _optional_default(executor_definition, "sandbox")
        if resolved_sandbox is None:
            raise ValueError(
                f"executor {executor_id!r} must define a sandbox default or receive one explicitly"
            )
        if resolved_sandbox not in self._policy.allowed_sandboxes:
            raise ValueError(f"sandbox {resolved_sandbox!r} is not allowed by policy")
        executor_definition.validate_option("reasoning_effort", resolved_reasoning)
        executor_definition.validate_option("sandbox", resolved_sandbox)

        requested_context = (
            max_context_tokens
            or _optional_int(executor_definition, "max_context_tokens")
            or profile_definition.max_input_tokens
        )
        resolved_context = min(requested_context, self._policy.max_step_context_tokens)

        requested_timeout = timeout_seconds or _optional_int(executor_definition, "timeout_seconds")
        if requested_timeout is None:
            raise ValueError(
                f"executor {executor_id!r} must define timeout_seconds or receive it explicitly"
            )
        resolved_timeout = min(requested_timeout, self._policy.max_timeout_seconds)

        return PlanStep(
            id="execute",
            objective=(objective or request.text).strip(),
            profile=profile_id,
            executor=executor_id,
            model=resolved_model,
            reasoning_effort=resolved_reasoning,
            max_context_tokens=resolved_context,
            sandbox=resolved_sandbox,
            timeout_seconds=resolved_timeout,
            retries=self._policy.max_retries,
        )


def _optional_default(definition: CoderDefinition, key: str) -> str | None:
    value = definition.defaults.get(key)
    return str(value) if value is not None else None


def _optional_int(definition: CoderDefinition, key: str) -> int | None:
    value = definition.defaults.get(key)
    return int(str(value)) if value is not None else None
