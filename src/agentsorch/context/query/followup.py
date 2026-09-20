"""Bounded P6 query follow-up through the existing strategy and Execution boundaries."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from agentsorch.context.query.durability import (
    ContextQueryPlanAuditStore,
    PersistedContextQueryPlan,
    context_query_plan_ref,
    persist_context_query_plan,
    replay_context_query_plan,
)
from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.query.strategies import (
    DeterministicQueryPlanningConfig,
    DeterministicQueryPlanningStrategy,
)
from agentsorch.context.resolution import (
    ContextFollowUpPlanningOutcome,
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextQuerySignalProvenance,
    QueryPlanningInput,
    QueryPlanningStrategySelection,
    QuerySignalGroup,
)
from agentsorch.contracts import content_checksum, stable_id
from agentsorch.execution.governed import (
    ConditionalInferenceFallback,
    ExecutionSelectionPolicy,
    GovernedExecutionError,
    GovernedExecutionRuntime,
    InferenceAcceptancePolicy,
    InferenceAdapterCompatibility,
    InferenceExecutionPolicy,
    InferenceAuditStore,
    inference_failure_cause,
)
from agentsorch.execution.inference import InferenceRequest
from agentsorch.lifecycle.definitions import CapabilityBinding
from agentsorch.models import CoderDefinition


_OUTPUT_SCHEMA_ID = "context-query-follow-up-proposal"
_SEMANTIC_ALIAS_TEXT = re.compile(r"^[A-Za-z0-9_./ -]{1,128}$")
_EXECUTED_INFERENCE_FALLBACK_CAUSES = frozenset(
    {
        "timed_out",
        "cancelled",
        "execution_failed",
        "bounded_output_invalid",
        "declaration_invalid",
        "parse_invalid",
        "schema_invalid",
        "policy_invalid",
        "provenance_invalid",
    }
)


class GovernedQueryPlanningAuditStore(
    ContextQueryPlanAuditStore, InferenceAuditStore, Protocol
):
    """One Demand-owned store carrying both P4 audit record families."""


@dataclass(frozen=True)
class GovernedInferencePlanningConfiguration:
    """Explicit P3/P4 resources; no discovery or planner-owned executor runtime."""

    runtime: GovernedExecutionRuntime
    selection_policy: ExecutionSelectionPolicy
    binding: CapabilityBinding
    binding_available: bool
    executor: CoderDefinition
    adapter: object
    execution_policy: InferenceExecutionPolicy
    model: str
    enabled: bool = True
    max_output_bytes: int = 4_096
    timeout_seconds: int = 15

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("inference planning model must be explicit")
        if self.model != self.execution_policy.model:
            raise ValueError("inference planning model must match execution policy")
        if not 1 <= self.max_output_bytes <= 65_536:
            raise ValueError("inference planning output bound is invalid")
        if not 1 <= self.timeout_seconds <= 300:
            raise ValueError("inference planning timeout is invalid")


@dataclass(frozen=True)
class GovernedQueryPlanningCoordinator:
    """Compose deterministic, LLM-assisted, and hybrid plans and commit them first."""

    workspace: Path
    audit_store: GovernedQueryPlanningAuditStore
    run_id: str
    demand_ref: str
    inference: GovernedInferencePlanningConfiguration | None = None
    max_query_signals: int = 16
    deterministic: DeterministicQueryPlanningStrategy = field(init=False)

    def __post_init__(self) -> None:
        if not self.run_id.strip() or not self.demand_ref.strip():
            raise ValueError("follow-up coordinator requires demand/run refs")
        object.__setattr__(
            self,
            "deterministic",
            DeterministicQueryPlanningStrategy(
                DeterministicQueryPlanningConfig(
                    max_query_signals=self.max_query_signals
                )
            ),
        )

    def plan_follow_up(
        self,
        *,
        planning_input: QueryPlanningInput,
        prior_plan: ContextQueryPlan,
        selection: QueryPlanningStrategySelection,
        max_new_signals: int,
        inference_allowed: bool,
    ) -> ContextFollowUpPlanningOutcome:
        """Build a bounded follow-up query plan."""
        if planning_input.context_need_ref != prior_plan.context_need_ref:
            raise ValueError("follow-up planning must retain the same ContextNeed")
        if planning_input.pass_index < 1:
            raise ValueError("follow-up planning requires pass_index greater than zero")
        if max_new_signals < 1:
            return ContextFollowUpPlanningOutcome(
                persisted_plan=None,
                strategy=selection.selected,
                reason="planning_signal_budget_exhausted",
            )

        deterministic = self.deterministic.plan(planning_input)
        deterministic = _bounded_plan(
            deterministic,
            prior_plan=prior_plan,
            max_new_signals=max_new_signals,
        )
        if selection.selected == "deterministic":
            accepted = _with_deterministic_selection(deterministic, selection)
            return ContextFollowUpPlanningOutcome(
                persisted_plan=self._persist(accepted),
                strategy="deterministic",
                reason="deterministic_follow_up_persisted",
            )

        unavailable_reason = self._inference_unavailable_reason(inference_allowed)
        if unavailable_reason:
            return self._pre_execution_fallback(
                deterministic=deterministic,
                selection=selection,
                reason=unavailable_reason,
            )
        assert self.inference is not None
        request = _inference_request(
            planning_input=planning_input,
            prior_plan=prior_plan,
            selection=selection,
            configuration=self.inference,
            run_id=self.run_id,
            demand_ref=self.demand_ref,
            max_new_signals=max_new_signals,
        )
        acceptance_policy = _acceptance_policy(
            planning_input=planning_input,
            max_new_signals=max_new_signals,
        )
        adapter = self.inference.adapter
        try:
            result = self.inference.runtime.execute_inference(
                request=request,
                selection_policy=self.inference.selection_policy,
                binding=self.inference.binding,
                binding_available=self.inference.binding_available,
                executor=self.inference.executor,
                adapter=adapter,
                inference_policy=self.inference.execution_policy,
            )
        except GovernedExecutionError as exc:
            cause = _governed_execution_fallback_cause(exc)
            if cause is None:
                raise
            return self._pre_execution_fallback(
                deterministic=deterministic,
                selection=selection,
                reason=cause,
            )
        compatibility = getattr(adapter, "inference_compatibility", None)
        if not isinstance(compatibility, InferenceAdapterCompatibility):
            raise GovernedExecutionError(
                "inference_compatibility_missing_after_execution"
            )

        conditional_fallbacks = tuple(
            _conditional_fallback(
                deterministic=deterministic,
                selection=selection,
                cause=cause,
                request_ref=request.id,
                execution_ref=result.execution_id,
                run_id=self.run_id,
            )
            for cause in selection.inference_fallback_on
            if cause in _EXECUTED_INFERENCE_FALLBACK_CAUSES
        )
        outcome = self.inference.runtime.persist_inference_result(
            request=request,
            result=result,
            selection_policy=self.inference.selection_policy,
            binding=self.inference.binding,
            executor=self.inference.executor,
            adapter_id=str(getattr(adapter, "adapter_id", "")),
            inference_policy=self.inference.execution_policy,
            compatibility=compatibility,
            acceptance_policy=acceptance_policy,
            audit_store=self.audit_store,
            conditional_fallbacks=conditional_fallbacks,
        )
        if outcome.accepted_proposal is None:
            cause = inference_failure_cause(outcome.result, outcome.validation)
            assert cause is not None
            if outcome.audit.fallback != "deterministic":
                return ContextFollowUpPlanningOutcome(
                    persisted_plan=None,
                    strategy=selection.selected,
                    reason=cause,
                    inference_attempted=True,
                )
            return ContextFollowUpPlanningOutcome(
                persisted_plan=replay_context_query_plan(
                    audit_store=self.audit_store,
                    run_id=self.run_id,
                    plan_ref=outcome.audit.fallback_plan_ref,
                ),
                strategy=selection.selected,
                fallback_status="deterministic",
                reason=cause,
                inference_attempted=True,
            )

        accepted = _inference_plan(
            deterministic=deterministic,
            prior_plan=prior_plan,
            planning_input=planning_input,
            selection=selection,
            proposal=outcome.accepted_proposal,
            proposal_ref=outcome.audit.accepted_proposal_ref,
            request_ref=request.id,
            execution_ref=result.execution_id,
            max_new_signals=max_new_signals,
        )
        return ContextFollowUpPlanningOutcome(
            persisted_plan=self._persist(accepted),
            strategy=selection.selected,
            reason="inference_follow_up_persisted",
            inference_attempted=True,
        )

    def _inference_unavailable_reason(self, inference_allowed: bool) -> str:
        if not inference_allowed:
            return "inference_attempt_budget_exhausted"
        if self.inference is None or not self.inference.enabled:
            return "inference_disabled"
        return ""

    def _pre_execution_fallback(
        self,
        *,
        deterministic: ContextQueryPlan,
        selection: QueryPlanningStrategySelection,
        reason: str,
    ) -> ContextFollowUpPlanningOutcome:
        if not selection.allows_inference_fallback(reason):
            return ContextFollowUpPlanningOutcome(
                persisted_plan=None,
                strategy=selection.selected,
                reason=reason,
            )
        fallback_selection = QueryPlanningStrategySelection(
            requested=selection.requested,
            selected="deterministic",
            reason=f"deterministic pre-execution fallback: {reason}",
            deterministic_fallback_allowed=True,
            inference_fallback_on=selection.inference_fallback_on,
            fallback_cause=reason,  # type: ignore[arg-type]
        )
        fallback = _with_deterministic_selection(
            deterministic, fallback_selection
        )
        return ContextFollowUpPlanningOutcome(
            persisted_plan=self._persist(fallback),
            strategy=selection.selected,
            fallback_status="deterministic_pre_execution",
            reason=reason,
        )

    def _persist(self, plan: ContextQueryPlan) -> PersistedContextQueryPlan:
        return persist_context_query_plan(
            audit_store=self.audit_store,
            run_id=self.run_id,
            plan=plan,
        )


def _inference_request(
    *,
    planning_input: QueryPlanningInput,
    prior_plan: ContextQueryPlan,
    selection: QueryPlanningStrategySelection,
    configuration: GovernedInferencePlanningConfiguration,
    run_id: str,
    demand_ref: str,
    max_new_signals: int,
) -> InferenceRequest:
    bounded_inputs = {
        "planning_input": planning_input.to_mapping(),
        "prior_plan_ref": prior_plan.id,
        "allowed_observed_terms": [
            item.value
            for item in planning_input.observed_signals
            if item.kind == "observed_repository"
        ],
        "max_new_signals": max_new_signals,
        "response_contract": {
            "observed_terms": "subset of allowed_observed_terms",
            "semantic_aliases": "provider-independent semantic phrases only",
        },
    }
    request_id = stable_id(
        "inference-request",
        {
            "purpose": "context_query_follow_up",
            "run_id": run_id,
            "need": planning_input.context_need_ref,
            "pass_index": planning_input.pass_index,
            "strategy": selection.to_mapping(),
            "bounded_inputs": bounded_inputs,
        },
    )
    return InferenceRequest(
        id=request_id,
        purpose="context_query_follow_up",
        caller="context-query-planning-strategy",
        output_schema_id=_OUTPUT_SCHEMA_ID,
        output_schema_version=1,
        max_output_bytes=configuration.max_output_bytes,
        timeout_seconds=configuration.timeout_seconds,
        max_attempts=1,
        input_refs=tuple(
            dict.fromkeys(
                (
                    *prior_plan.provenance.input_refs,
                    *(item.source_ref for item in planning_input.observed_signals),
                )
            )
        ),
        bounded_inputs=bounded_inputs,
        demand_ref=demand_ref,
        run_ref=run_id,
        context_need_ref=planning_input.context_need_ref,
        causation_ref=planning_input.context_need_ref,
        correlation_ref=request_id,
        binding_ref=configuration.binding.id,
        executor_ref=configuration.executor.id,
        model=configuration.model,
        audit_metadata={
            "pass_index": planning_input.pass_index,
            "strategy": selection.selected,
        },
    )


def _acceptance_policy(
    *, planning_input: QueryPlanningInput, max_new_signals: int
) -> InferenceAcceptancePolicy:
    observed = {
        item.value.casefold(): item.value
        for item in planning_input.observed_signals
        if item.kind == "observed_repository"
    }

    def validate(payload: Mapping[str, object]) -> tuple[str, ...]:
        failures: list[str] = []
        raw_observed = payload.get("observed_terms", [])
        raw_aliases = payload.get("semantic_aliases", [])
        if not isinstance(raw_observed, list) or not isinstance(raw_aliases, list):
            return ("proposal_collections_invalid",)
        observed_terms = [str(item).strip() for item in raw_observed]
        aliases = [str(item).strip() for item in raw_aliases]
        if any(item.casefold() not in observed for item in observed_terms):
            failures.append("proposal_claims_unobserved_repository_term")
        if len({item.casefold() for item in observed_terms}) != len(observed_terms):
            failures.append("proposal_observed_terms_not_unique")
        if len({item.casefold() for item in aliases}) != len(aliases):
            failures.append("proposal_semantic_aliases_not_unique")
        if len(observed_terms) + len(aliases) > max_new_signals:
            failures.append("proposal_new_signal_budget_exceeded")
        if any(not _SEMANTIC_ALIAS_TEXT.fullmatch(item) for item in aliases):
            failures.append("proposal_alias_not_provider_independent_semantic_text")
        if any(item.casefold() in observed for item in aliases):
            failures.append("observed_term_must_retain_observed_provenance")
        return tuple(failures)

    fingerprint = content_checksum(
        {
            "policy": "context-query-follow-up-v2",
            "observed_terms": sorted(observed),
            "max_new_signals": max_new_signals,
        }
    )
    array_schema = {
        "type": "array",
        "items": {"type": "string", "minLength": 1, "maxLength": 128},
        "maxItems": max_new_signals,
        "uniqueItems": True,
    }
    return InferenceAcceptancePolicy(
        id="context-query-follow-up-acceptance-v2",
        policy_version=2,
        policy_fingerprint=fingerprint,
        output_schema_id=_OUTPUT_SCHEMA_ID,
        output_schema_version=1,
        json_schema={
            "type": "object",
            "required": ["observed_terms", "semantic_aliases"],
            "properties": {
                "observed_terms": array_schema,
                "semantic_aliases": array_schema,
            },
            "additionalProperties": False,
        },
        policy_validator=validate,
    )


def _with_deterministic_selection(
    plan: ContextQueryPlan,
    selection: QueryPlanningStrategySelection,
) -> ContextQueryPlan:
    return replace(
        plan,
        strategy=selection,
        provenance=replace(plan.provenance, source="deterministic"),
    )


def _inference_fallback_plan(
    deterministic: ContextQueryPlan,
    *,
    selection: QueryPlanningStrategySelection,
    cause: str,
    request_ref: str,
    execution_ref: str,
) -> ContextQueryPlan:
    return replace(
        deterministic,
        strategy=QueryPlanningStrategySelection(
            requested=selection.requested,
            selected="deterministic",
            reason="deterministic fallback after rejected inference",
            deterministic_fallback_allowed=True,
            inference_fallback_on=selection.inference_fallback_on,
            fallback_cause=cause,  # type: ignore[arg-type]
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic_fallback",
            input_refs=deterministic.provenance.input_refs,
            inference_request_ref=request_ref,
            inference_result_ref=execution_ref,
            validation_ref=execution_ref,
        ),
    )


def _conditional_fallback(
    *,
    deterministic: ContextQueryPlan,
    selection: QueryPlanningStrategySelection,
    cause: str,
    request_ref: str,
    execution_ref: str,
    run_id: str,
) -> ConditionalInferenceFallback:
    plan = _inference_fallback_plan(
        deterministic,
        selection=selection,
        cause=cause,
        request_ref=request_ref,
        execution_ref=execution_ref,
    )
    mapping = plan.to_mapping()
    return ConditionalInferenceFallback(
        cause=cause,
        plan_ref=context_query_plan_ref(run_id=run_id, plan=plan),
        plan_digest=content_checksum(mapping),
        plan=mapping,
    )


def _inference_plan(
    *,
    deterministic: ContextQueryPlan,
    prior_plan: ContextQueryPlan,
    planning_input: QueryPlanningInput,
    selection: QueryPlanningStrategySelection,
    proposal: Mapping[str, object],
    proposal_ref: str,
    request_ref: str,
    execution_ref: str,
    max_new_signals: int,
) -> ContextQueryPlan:
    raw_observed_terms = proposal.get("observed_terms", [])
    raw_semantic_aliases = proposal.get("semantic_aliases", [])
    if not isinstance(raw_observed_terms, (list, tuple)) or not isinstance(
        raw_semantic_aliases, (list, tuple)
    ):
        raise ValueError("accepted inference proposal collections are invalid")
    observed_selected = {
        str(item).casefold() for item in raw_observed_terms
    }
    pairs = list(zip(deterministic.query.signals, deterministic.signal_provenance))
    if selection.selected == "internal_inference":
        pairs = [
            pair
            for pair in pairs
            if pair[1].knowledge_kind
            in {
                "requested_identifier",
                "explicit_reference",
                "context_need_semantic",
            }
            or (
                pair[1].knowledge_kind == "observed_repository"
                and pair[0].value.casefold() in observed_selected
            )
        ]
    for raw_alias in raw_semantic_aliases:
        alias = str(raw_alias).strip()
        pairs.append(
            (
                QuerySignal(
                    value=alias,
                    type="semantic",
                    classification=(
                        "semantic_phrase" if " " in alias else "semantic_term"
                    ),
                    priority=78,
                    weight=0.78,
                    origin="internal_inference",
                    source=proposal_ref,
                    section="inference_proposal",
                ),
                ContextQuerySignalProvenance(
                    signal_index=0,
                    knowledge_kind="planner_inferred_alias",
                    grounding="ungrounded",
                    source_ref=proposal_ref,
                    pass_index=planning_input.pass_index,
                ),
            )
        )
    pairs = _bounded_pairs(
        pairs,
        prior_plan=prior_plan,
        max_new_signals=max_new_signals,
    )
    query, provenance, signal_groups = _query_from_pairs(deterministic, pairs)
    input_digest = content_checksum(
        {
            "planning_input": planning_input.to_mapping(),
            "strategy": selection.to_mapping(),
            "accepted_proposal": dict(proposal),
        }
    )
    plan_id = stable_id(
        "context-query-plan",
        {
            "need": planning_input.context_need_ref,
            "input_digest": input_digest,
            "signals": [item.to_mapping() for item in query.signals],
        },
    )
    return ContextQueryPlan(
        id=plan_id,
        context_need_ref=planning_input.context_need_ref,
        strategy=selection,
        query=query,
        signal_provenance=provenance,
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=deterministic.provenance.input_refs,
            inference_request_ref=request_ref,
            inference_result_ref=execution_ref,
            validation_ref=execution_ref,
        ),
        input_digest=input_digest,
        signal_groups=signal_groups,
        schema_version=deterministic.schema_version,
    )


def _bounded_plan(
    plan: ContextQueryPlan,
    *,
    prior_plan: ContextQueryPlan,
    max_new_signals: int,
) -> ContextQueryPlan:
    """Build a bounded deterministic successor without replacing prior Need intent.

    Follow-up is refinement, not a fresh wider semantic planning pass. The
    previously durable plan therefore remains the semantic baseline. A
    deterministic follow-up may upgrade grounding on an existing signal and add
    newly observed repository identifiers, but it must not use the larger
    single-Need planning window to replace prior Need-owned signals with newly
    generated semantic phrases.

    The successor remains bounded by the larger of the prior/fresh deterministic
    plan sizes. Protected/required prior signals and conjunctive groups are
    retained before optional prior signals; observed additions use only the
    remaining capacity and the explicit max_new_signals budget.
    """

    pairs = _deterministic_successor_pairs(
        plan,
        prior_plan=prior_plan,
        max_new_signals=max_new_signals,
    )
    query, provenance, signal_groups = _query_from_pairs(prior_plan, pairs)
    return replace(
        plan,
        query=query,
        signal_provenance=provenance,
        signal_groups=signal_groups,
        schema_version=plan.schema_version,
    )


def _pair_identity(
    pair: tuple[QuerySignal, ContextQuerySignalProvenance],
) -> tuple[str, str]:
    return pair[0].value.casefold(), pair[0].type


def _prefer_grounding_upgrade(
    prior_pair: tuple[QuerySignal, ContextQuerySignalProvenance],
    fresh_pair: tuple[QuerySignal, ContextQuerySignalProvenance] | None,
) -> tuple[QuerySignal, ContextQuerySignalProvenance]:
    if fresh_pair is None:
        return prior_pair
    prior_signal, prior_provenance = prior_pair
    _fresh_signal, fresh_provenance = fresh_pair
    if (
        prior_provenance.knowledge_kind == fresh_provenance.knowledge_kind
        and prior_provenance.source_ref == fresh_provenance.source_ref
        and prior_provenance.grounding == "ungrounded"
        and fresh_provenance.grounding == "grounded"
    ):
        return prior_signal, fresh_provenance
    return prior_pair


def _deterministic_successor_pairs(
    fresh_plan: ContextQueryPlan,
    *,
    prior_plan: ContextQueryPlan,
    max_new_signals: int,
) -> list[tuple[QuerySignal, ContextQuerySignalProvenance]]:
    prior_pairs = list(zip(prior_plan.query.signals, prior_plan.signal_provenance))
    fresh_pairs = list(zip(fresh_plan.query.signals, fresh_plan.signal_provenance))
    fresh_by_identity = {_pair_identity(pair): pair for pair in fresh_pairs}

    upgraded_prior = [
        _prefer_grounding_upgrade(pair, fresh_by_identity.get(_pair_identity(pair)))
        for pair in prior_pairs
    ]
    prior_identities = {_pair_identity(pair) for pair in prior_pairs}

    new_observed: list[tuple[QuerySignal, ContextQuerySignalProvenance]] = []
    seen_new: set[tuple[str, str]] = set()
    for pair in fresh_pairs:
        identity = _pair_identity(pair)
        if (
            identity in prior_identities
            or identity in seen_new
            or pair[1].knowledge_kind != "observed_repository"
        ):
            continue
        new_observed.append(pair)
        seen_new.add(identity)
        if len(new_observed) >= max_new_signals:
            break

    max_total_signals = max(
        len(prior_plan.query.signals),
        len(fresh_plan.query.signals),
    )
    mandatory_prior_indexes = {
        index
        for index, (signal, provenance) in enumerate(upgraded_prior)
        if (
            signal.protected
            or signal.required
            or provenance.knowledge_kind
            in {
                "requested_identifier",
                "explicit_reference",
                "governed_artifact",
                "observed_repository",
                "context_need_semantic",
            }
        )
    }
    for group in prior_plan.signal_groups:
        if group.operator == "all":
            mandatory_prior_indexes.update(group.signal_indexes)

    available_new = max(
        0,
        max_total_signals - len(mandatory_prior_indexes),
    )
    new_observed = new_observed[:available_new]
    prior_capacity = max_total_signals - len(new_observed)

    optional_prior_indexes = [
        index
        for index in range(len(upgraded_prior))
        if index not in mandatory_prior_indexes
    ]
    optional_slots = max(
        0,
        prior_capacity - len(mandatory_prior_indexes),
    )
    retained_indexes = mandatory_prior_indexes.union(
        optional_prior_indexes[:optional_slots]
    )
    retained_prior = [
        pair
        for index, pair in enumerate(upgraded_prior)
        if index in retained_indexes
    ]
    return [*retained_prior, *new_observed]


def _bounded_pairs(
    pairs: list[tuple[QuerySignal, ContextQuerySignalProvenance]],
    *,
    prior_plan: ContextQueryPlan,
    max_new_signals: int,
) -> list[tuple[QuerySignal, ContextQuerySignalProvenance]]:
    prior = {(item.value.casefold(), item.type) for item in prior_plan.query.signals}
    accepted: list[tuple[QuerySignal, ContextQuerySignalProvenance]] = []
    identities: set[tuple[str, str]] = set()
    new_used = 0
    for pair in pairs:
        identity = (pair[0].value.casefold(), pair[0].type)
        if identity in identities:
            continue
        is_new = identity not in prior
        if is_new and new_used >= max_new_signals:
            continue
        accepted.append(pair)
        identities.add(identity)
        new_used += int(is_new)
    return accepted


def _query_from_pairs(
    source_plan: ContextQueryPlan,
    pairs: list[tuple[QuerySignal, ContextQuerySignalProvenance]],
) -> tuple[
    ContextQuery,
    tuple[ContextQuerySignalProvenance, ...],
    tuple[QuerySignalGroup, ...],
]:
    signals = tuple(pair[0] for pair in pairs)
    provenance = tuple(
        replace(pair[1], signal_index=index) for index, pair in enumerate(pairs)
    )
    reference_values = {
        item.value for item in signals if item.type == "reference"
    }
    query = ContextQuery(
        exact_terms=tuple(item.value for item in signals if item.type == "exact"),
        semantic_terms=tuple(
            item.value for item in signals if item.type == "semantic"
        ),
        references=tuple(
            item
            for item in source_plan.query.references
            if item.raw in reference_values or item.source_ref in reference_values
        ),
        hints=tuple(item.value for item in signals if item.type == "hint"),
        signals=signals,
    )
    return query, provenance, _remap_signal_groups(source_plan, signals, provenance)


def _remap_signal_groups(
    source_plan: ContextQueryPlan,
    signals: tuple[QuerySignal, ...],
    provenance: tuple[ContextQuerySignalProvenance, ...],
) -> tuple[QuerySignalGroup, ...]:
    if source_plan.schema_version < 2:
        if not signals:
            return ()
        return (
            QuerySignalGroup(
                id="legacy-successor-branch",
                operator="all",
                signal_indexes=tuple(range(len(signals))),
                source_refs=tuple(dict.fromkeys(item.source_ref for item in provenance)),
            ),
        )
    old_identities = [
        (
            signal.value.casefold(),
            signal.type,
            item.knowledge_kind,
            item.source_ref,
        )
        for signal, item in zip(
            source_plan.query.signals, source_plan.signal_provenance, strict=True
        )
    ]
    new_identities = [
        (signal.value.casefold(), signal.type, item.knowledge_kind, item.source_ref)
        for signal, item in zip(signals, provenance, strict=True)
    ]
    claimed: set[int] = set()
    groups: list[QuerySignalGroup] = []
    for group in source_plan.signal_groups:
        identities = {old_identities[index] for index in group.signal_indexes}
        indexes = tuple(
            index
            for index, identity in enumerate(new_identities)
            if index not in claimed and identity in identities
        )
        if not indexes:
            continue
        claimed.update(indexes)
        groups.append(replace(group, signal_indexes=indexes))
    unmatched = tuple(index for index in range(len(signals)) if index not in claimed)
    observed_unmatched = tuple(
        index
        for index in unmatched
        if provenance[index].knowledge_kind == "observed_repository"
    )
    for index in observed_unmatched:
        item = provenance[index]
        groups.append(
            QuerySignalGroup(
                id=f"observed-successor:{item.pass_index}:{index}",
                operator="any",
                signal_indexes=(index,),
                source_refs=(item.source_ref,),
                pass_index=item.pass_index,
                derived_from=(signals[index].value,),
            )
        )
        claimed.add(index)

    remaining_unmatched = tuple(
        index for index in unmatched if index not in claimed
    )
    if remaining_unmatched:
        pass_indexes = [
            pass_index
            for index in remaining_unmatched
            if (pass_index := provenance[index].pass_index) is not None
        ]
        groups.append(
            QuerySignalGroup(
                id="inference-branch",
                operator="any",
                signal_indexes=remaining_unmatched,
                source_refs=tuple(
                    dict.fromkeys(
                        provenance[index].source_ref for index in remaining_unmatched
                    )
                ),
                pass_index=max(pass_indexes, default=None),
            )
        )
    return tuple(groups)


def _governed_execution_fallback_cause(
    error: GovernedExecutionError,
) -> str | None:
    code = str(error)
    if code == "inference_binding_unavailable":
        return "inference_unavailable"
    if code.startswith("adapter_not_inference_compatible:"):
        return "incompatible_adapter"
    if code in {
        "inference_compatibility_profile_mismatch",
        "inference_structured_output_not_supported",
    }:
        return "incompatible_adapter"
    return None
