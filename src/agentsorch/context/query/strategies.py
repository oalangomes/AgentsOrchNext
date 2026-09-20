"""Provider-independent query-planning strategies over the existing planner."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import Protocol, runtime_checkable

from agentsorch.context.query.planning import (
    QueryInput,
    QueryPlanningPolicy,
    QuerySignal,
    QueryTranslationPolicy,
    plan_query_terms,
)
from agentsorch.context.resolution import (
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextQuerySignalProvenance,
    ContextReference,
    QueryPlanningInput,
    QueryPlanningObservedSignal,
    QueryPlanningStrategySelection,
    QuerySignalKnowledgeKind,
    QuerySignalGroup,
)


@runtime_checkable
class QueryPlanningStrategyProtocol(Protocol):
    """Small strategy boundary that accepts governed planning input only."""

    name: str

    def plan(self, planning_input: QueryPlanningInput) -> ContextQueryPlan:
        """Build one deterministic context query plan."""
        ...

    def plan_many(
        self, planning_inputs: tuple[QueryPlanningInput, ...]
    ) -> tuple[ContextQueryPlan, ...]:
        """Build deterministic context query plans for multiple inputs."""
        ...


@dataclass(frozen=True)
class DeterministicQueryPlanningConfig:
    """Bounded strategy configuration shared across all inputs in one call."""

    max_query_signals: int = 16

    def __post_init__(self) -> None:
        if not 1 <= self.max_query_signals <= 64:
            raise ValueError("max_query_signals must be between 1 and 64")

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {"max_query_signals": self.max_query_signals}


@dataclass(frozen=True)
class _AcceptedSignal:
    signal: QuerySignal
    provenance: ContextQuerySignalProvenance
    reference: ContextReference | None = None


@dataclass(frozen=True)
class DeterministicQueryPlanningStrategy:
    """Need-driven strategy that reuses deterministic query-term planning."""

    config: DeterministicQueryPlanningConfig = field(
        default_factory=DeterministicQueryPlanningConfig
    )
    planner_policy: QueryPlanningPolicy = field(default_factory=QueryPlanningPolicy)
    name: str = "deterministic"

    def __post_init__(self) -> None:
        if self.name != "deterministic":
            raise ValueError("deterministic strategy name cannot be changed")
        if self.planner_policy.translation.enabled:
            raise ValueError(
                "deterministic strategy translation must be disabled"
            )

    def plan(self, planning_input: QueryPlanningInput) -> ContextQueryPlan:
        """Build one deterministic context query plan."""
        return self.plan_many((planning_input,))[0]

    def plan_many(
        self, planning_inputs: tuple[QueryPlanningInput, ...]
    ) -> tuple[ContextQueryPlan, ...]:
        """Build deterministic context query plans for multiple inputs."""
        if not planning_inputs:
            return ()
        need_refs = tuple(item.context_need_ref for item in planning_inputs)
        if len(need_refs) != len(set(need_refs)):
            raise ValueError("planning batch context_need_ref values must be unique")
        if len(planning_inputs) > self.config.max_query_signals:
            raise ValueError(
                "global signal budget cannot allocate at least one signal per ContextNeed"
            )
        base, extra = divmod(self.config.max_query_signals, len(planning_inputs))
        allocations = tuple(base + (1 if index < extra else 0) for index in range(len(planning_inputs)))
        return tuple(
            self._plan_one(
                planning_input,
                signal_budget=allocations[index],
                batch_index=index,
                batch_size=len(planning_inputs),
            )
            for index, planning_input in enumerate(planning_inputs)
        )

    def _plan_one(
        self,
        planning_input: QueryPlanningInput,
        *,
        signal_budget: int,
        batch_index: int,
        batch_size: int,
    ) -> ContextQueryPlan:
        digest = _planning_input_digest(
            planning_input,
            config=self.config,
            policy=self.planner_policy,
            signal_budget=signal_budget,
            batch_index=batch_index,
            batch_size=batch_size,
        )
        accepted = self._accepted_signals(planning_input, signal_budget=signal_budget)
        signals = tuple(item.signal for item in accepted)
        signal_provenance = tuple(
            replace(item.provenance, signal_index=index)
            for index, item in enumerate(accepted)
        )
        signal_groups = _signal_groups(
            planning_input,
            signals=signals,
            provenance=signal_provenance,
        )
        query = ContextQuery(
            exact_terms=tuple(item.value for item in signals if item.type == "exact"),
            semantic_terms=tuple(
                item.value for item in signals if item.type == "semantic"
            ),
            references=tuple(
                item.reference
                for item in accepted
                if item.reference is not None
            ),
            hints=tuple(item.value for item in signals if item.type == "hint"),
            signals=signals,
        )
        digest_value = digest.removeprefix("sha256:")
        return ContextQueryPlan(
            id=f"context-query-plan:{digest_value}",
            context_need_ref=planning_input.context_need_ref,
            strategy=QueryPlanningStrategySelection(
                requested="deterministic",
                selected="deterministic",
                reason="explicit deterministic strategy",
            ),
            query=query,
            signal_provenance=signal_provenance,
            provenance=ContextQueryPlanProvenance(
                source="deterministic",
                input_refs=(
                    _need_source_ref(planning_input.context_need_ref),
                    f"query-planning-input:{digest_value}",
                ),
            ),
            input_digest=digest,
            signal_groups=signal_groups,
            schema_version=3,
        )

    def _accepted_signals(
        self,
        planning_input: QueryPlanningInput,
        *,
        signal_budget: int,
    ) -> tuple[_AcceptedSignal, ...]:
        if signal_budget == 0:
            return ()
        need_source_ref = _need_source_ref(planning_input.context_need_ref)
        accepted: dict[tuple[str, str], _AcceptedSignal] = {}

        def offer(item: _AcceptedSignal) -> None:
            accepted.setdefault(_accepted_signal_identity(item), item)

        def matching_keys(value: str) -> tuple[tuple[str, str], ...]:
            normalized = value.casefold()
            return tuple(key for key in accepted if key[0] == normalized)

        for identifier in planning_input.requested_identifiers:
            offer(
                _AcceptedSignal(
                    signal=QuerySignal(
                        value=identifier,
                        type="exact",
                        classification="exact_identifier",
                        priority=100,
                        weight=1.0,
                        origin="requested_identifier",
                        source=need_source_ref,
                        section="requested_identifier",
                        protected=True,
                        required=True,
                    ),
                    provenance=ContextQuerySignalProvenance(
                        signal_index=0,
                        knowledge_kind="requested_identifier",
                        grounding="ungrounded",
                        source_ref=need_source_ref,
                    ),
                )
            )

        explicit_references = tuple(
            dict.fromkeys(
                (*planning_input.explicit_references, *planning_input.need_semantics.scope.path_refs)
            )
        )
        for reference in explicit_references:
            offer(
                _AcceptedSignal(
                    signal=QuerySignal(
                        value=reference,
                        type="reference",
                        classification="direct_reference",
                        priority=100,
                        weight=1.0,
                        origin="explicit_reference",
                        source=need_source_ref,
                        section="explicit_reference",
                        protected=True,
                    ),
                    provenance=ContextQuerySignalProvenance(
                        signal_index=0,
                        knowledge_kind="explicit_reference",
                        grounding="ungrounded",
                        source_ref=reference,
                    ),
                    reference=_structural_reference(reference),
                )
            )

        for observed in planning_input.observed_signals:
            grounded_keys = tuple(
                key
                for key in matching_keys(observed.value)
                if accepted[key].provenance.knowledge_kind
                in {"requested_identifier", "explicit_reference"}
            )
            if grounded_keys:
                for key in grounded_keys:
                    current = accepted[key]
                    accepted[key] = replace(
                        current,
                        provenance=replace(
                            current.provenance,
                            grounding="grounded",
                            grounding_evidence_ref=observed.source_ref,
                            pass_index=observed.pass_index,
                        ),
                    )
                continue
            offer(_observed_signal(observed))

        semantic_inputs = tuple(
            QueryInput(value, origin)
            for value, origin in (
                (planning_input.need_semantics.subject, "context_need_subject"),
                (planning_input.need_semantics.question, "context_need_question"),
                (planning_input.need_semantics.objective, "context_need_objective"),
                *(
                    (item, "requested_identifier")
                    for item in planning_input.requested_identifiers
                ),
                *((item.value, item.kind) for item in planning_input.observed_signals),
            )
            if value.strip()
        )
        planned = plan_query_terms(
            semantic_inputs,
            limit=signal_budget,
            identifier_budget=self.planner_policy.identifier_budget,
            translation=QueryTranslationPolicy(enabled=False),
        )
        normalized_subject = _normalized_subject(
            planning_input.need_semantics.subject
        )
        subject_identifier_components = {
            _normalized_subject(item.value)
            for item in planned.report.considered
            if item.origin == "context_need_subject"
            and item.source == "identifier_derived"
            and item.destination == "semantic"
            and _normalized_subject(item.derived_from or "") == normalized_subject
        }
        selected_subject_identifier_components = {
            _normalized_subject(signal.value)
            for signal in planned.signals
            if signal.origin == "context_need_subject"
            and signal.source == "identifier_derived"
            and _normalized_subject(signal.derived_from or "") == normalized_subject
        }
        subject_has_identifier_decomposition = (
            bool(subject_identifier_components)
            and selected_subject_identifier_components == subject_identifier_components
        )
        for signal in planned.signals:
            if matching_keys(signal.value):
                continue
            semantic_signal = (
                signal
                if signal.type == "semantic"
                else replace(
                    signal,
                    type="semantic",
                    classification="semantic_term",
                    protected=False,
                    required=False,
                )
            )
            provenance_kind = _need_semantic_provenance_kind(
                semantic_signal,
                subject=planning_input.need_semantics.subject,
            )
            if (
                subject_has_identifier_decomposition
                and semantic_signal.origin == "context_need_subject"
                and semantic_signal.source != "identifier_derived"
                and _normalized_subject(semantic_signal.value) == normalized_subject
            ):
                provenance_kind = "planner_inferred_alias"
            offer(
                _AcceptedSignal(
                    signal=semantic_signal,
                    provenance=ContextQuerySignalProvenance(
                        signal_index=0,
                        knowledge_kind=provenance_kind,
                        grounding="ungrounded",
                        source_ref=need_source_ref,
                        pass_index=planning_input.pass_index,
                    ),
                )
            )

        for governed_ref in planning_input.allowed_governed_context_refs:
            governed_matches = matching_keys(governed_ref)
            if governed_matches:
                for key in governed_matches:
                    current = accepted[key]
                    if current.provenance.grounding != "ungrounded":
                        continue
                    accepted[key] = replace(
                        current,
                        provenance=replace(
                            current.provenance,
                            grounding="grounded",
                            grounding_evidence_ref=governed_ref,
                        ),
                    )
                continue
            offer(
                _AcceptedSignal(
                    signal=QuerySignal(
                        value=governed_ref,
                        type="hint",
                        classification="scope_hint",
                        priority=40,
                        weight=0.4,
                        origin="governed_context",
                        source=governed_ref,
                        section="governed_context",
                    ),
                    provenance=ContextQuerySignalProvenance(
                        signal_index=0,
                        knowledge_kind="governed_artifact",
                        grounding="grounded",
                        source_ref=governed_ref,
                        grounding_evidence_ref=governed_ref,
                    ),
                )
            )

        return tuple(sorted(accepted.values(), key=_accepted_signal_order)[:signal_budget])


def _accepted_signal_identity(item: _AcceptedSignal) -> tuple[str, str]:
    return item.signal.value.casefold(), item.signal.type


def _need_semantic_provenance_kind(
    signal: QuerySignal,
    *,
    subject: str,
) -> QuerySignalKnowledgeKind:
    """Classify only deterministic direct subject semantics as Need-owned."""

    normalized_subject = _normalized_subject(subject)
    if signal.origin != "context_need_subject":
        return "planner_inferred_alias"
    if signal.source == "identifier_derived" and (
        _normalized_subject(signal.derived_from or "") == normalized_subject
    ):
        return "context_need_semantic"
    if _normalized_subject(signal.value) == normalized_subject:
        return "context_need_semantic"
    return "planner_inferred_alias"


def _normalized_subject(value: str) -> str:
    """Normalize only whitespace and case for deterministic subject lineage."""

    return " ".join(value.split()).casefold()


def _signal_groups(
    planning_input: QueryPlanningInput,
    *,
    signals: tuple[QuerySignal, ...],
    provenance: tuple[ContextQuerySignalProvenance, ...],
) -> tuple[QuerySignalGroup, ...]:
    """Persist explicit investigation branches without flattening protected intent.

    Observed repository signals are independent refinement branches. Protected
    identifier-derived concepts that share one source identifier are a coherent
    conjunction: all of those concepts describe the same structural identity.
    Other protected/required signals remain explicit singleton branches rather
    than being silently conjoined. Unprotected semantic support is retained as a
    broad retrieval branch, but it is distinguishable from protected Need intent
    during satisfaction.
    """

    claimed: set[int] = set()
    groups: list[QuerySignalGroup] = []
    for branch_index, observed in enumerate(planning_input.observed_signals):
        indexes = tuple(
            index
            for index, (signal, item) in enumerate(
                zip(signals, provenance, strict=True)
            )
            if index not in claimed
            and signal.value.casefold() == observed.value.casefold()
            and item.grounding_evidence_ref == observed.source_ref
        )
        if not indexes:
            continue
        claimed.update(indexes)
        groups.append(
            QuerySignalGroup(
                id=(
                    f"observed-branch:{planning_input.pass_index}:"
                    f"{branch_index}:{indexes[0]}"
                ),
                operator="any",
                signal_indexes=indexes,
                source_refs=(observed.source_ref,),
                pass_index=observed.pass_index,
                derived_from=(observed.value,),
            )
        )

    need_semantic_buckets: dict[str, list[int]] = {}
    for index, (signal, item) in enumerate(zip(signals, provenance, strict=True)):
        if index in claimed or item.knowledge_kind != "context_need_semantic":
            continue
        need_semantic_buckets.setdefault(
            _normalized_subject(signal.derived_from or signal.value), []
        ).append(index)
    for bucket_index, (derived_key, indexes_list) in enumerate(
        sorted(need_semantic_buckets.items(), key=lambda item: min(item[1]))
    ):
        indexes = tuple(indexes_list)
        claimed.update(indexes)
        groups.append(
            QuerySignalGroup(
                id=(
                    f"context-need-semantic:{planning_input.pass_index}:"
                    f"{bucket_index}:{indexes[0]}"
                ),
                operator="all" if len(indexes) > 1 else "any",
                signal_indexes=indexes,
                source_refs=tuple(
                    dict.fromkeys(provenance[index].source_ref for index in indexes)
                ),
                pass_index=planning_input.pass_index,
                derived_from=(derived_key,),
            )
        )

    protected_buckets: dict[str, list[int]] = {}
    protected_singletons: list[int] = []
    for index, signal in enumerate(signals):
        if index in claimed or not (signal.protected or signal.required):
            continue
        if signal.derived_from:
            protected_buckets.setdefault(signal.derived_from.casefold(), []).append(index)
        else:
            protected_singletons.append(index)

    ordered_buckets = sorted(
        protected_buckets.items(),
        key=lambda item: min(item[1]),
    )
    for bucket_index, (derived_key, indexes_list) in enumerate(ordered_buckets):
        indexes = tuple(indexes_list)
        claimed.update(indexes)
        source_value = signals[indexes[0]].derived_from or derived_key
        groups.append(
            QuerySignalGroup(
                id=(
                    f"need-protected-derived:{planning_input.pass_index}:"
                    f"{bucket_index}:{indexes[0]}"
                ),
                operator="all" if len(indexes) > 1 else "any",
                signal_indexes=indexes,
                source_refs=tuple(
                    dict.fromkeys(provenance[index].source_ref for index in indexes)
                ),
                pass_index=planning_input.pass_index,
                derived_from=(source_value,),
            )
        )

    for singleton_index in protected_singletons:
        claimed.add(singleton_index)
        signal = signals[singleton_index]
        groups.append(
            QuerySignalGroup(
                id=(
                    f"need-protected:{planning_input.pass_index}:"
                    f"{singleton_index}"
                ),
                operator="any",
                signal_indexes=(singleton_index,),
                source_refs=(provenance[singleton_index].source_ref,),
                pass_index=planning_input.pass_index,
                derived_from=(
                    (signal.derived_from,) if signal.derived_from else ()
                ),
            )
        )

    remaining = tuple(index for index in range(len(signals)) if index not in claimed)
    if remaining:
        groups.append(
            QuerySignalGroup(
                id=f"need-broad:{planning_input.pass_index}",
                operator="any",
                signal_indexes=remaining,
                source_refs=tuple(
                    dict.fromkeys(provenance[index].source_ref for index in remaining)
                ),
                pass_index=planning_input.pass_index,
            )
        )
    return tuple(groups)


def _need_source_ref(context_need_ref: str) -> str:
    return (
        context_need_ref
        if context_need_ref.startswith("context-need:")
        else f"context-need:{context_need_ref}"
    )


def _structural_reference(value: str) -> ContextReference:
    return ContextReference(
        provider="unbound",
        source_type="explicit_reference",
        source_ref=value,
        raw=value,
    )


def _observed_signal(observed: QueryPlanningObservedSignal) -> _AcceptedSignal:
    if observed.kind == "observed_repository":
        signal = QuerySignal(
            value=observed.value,
            type="exact",
            classification="exact_identifier",
            priority=98,
            weight=0.98,
            origin="observed_repository",
            source=observed.source_ref,
            section="observed",
            protected=True,
        )
    else:
        signal = QuerySignal(
            value=observed.value,
            type="semantic",
            classification=(
                "semantic_phrase" if " " in observed.value.strip() else "semantic_term"
            ),
            priority=82,
            weight=0.82,
            origin="governed_artifact",
            source=observed.source_ref,
            section="governed_context",
        )
    return _AcceptedSignal(
        signal=signal,
        provenance=ContextQuerySignalProvenance(
            signal_index=0,
            knowledge_kind=observed.kind,
            grounding="grounded",
            source_ref=observed.source_ref,
            grounding_evidence_ref=observed.source_ref,
            pass_index=observed.pass_index,
        ),
    )


def _accepted_signal_order(item: _AcceptedSignal) -> tuple[int, int, int, str]:
    type_order = {"reference": 0, "exact": 1, "semantic": 2, "hint": 3}
    return (
        -item.signal.priority,
        type_order[item.signal.type],
        -len(item.signal.value),
        item.signal.value.casefold(),
    )


def _planning_input_digest(
    planning_input: QueryPlanningInput,
    *,
    config: DeterministicQueryPlanningConfig,
    policy: QueryPlanningPolicy,
    signal_budget: int,
    batch_index: int,
    batch_size: int,
) -> str:
    payload = {
        "planning_input": planning_input.to_mapping(),
        "strategy": {
            "name": "deterministic",
            "config": config.to_mapping(),
        },
        "planner_policy": {
            "identifier_budget": {
                "max_structural_signals": policy.identifier_budget.max_structural_signals,
                "max_exact_identifiers": policy.identifier_budget.max_exact_identifiers,
                "max_derived_concepts": policy.identifier_budget.max_derived_concepts,
                "max_concepts_per_identifier": (
                    policy.identifier_budget.max_concepts_per_identifier
                ),
            },
            "translation_enabled": policy.translation.enabled,
        },
        "batch": {
            "index": batch_index,
            "size": batch_size,
            "allocated_signal_budget": signal_budget,
        },
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"
