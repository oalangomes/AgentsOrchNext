from __future__ import annotations

import inspect
from copy import deepcopy
from dataclasses import dataclass, fields, replace
from pathlib import Path

import pytest
from jsonschema import ValidationError

from agentsorch.context.resolution import (
    ContextNeedSemantics,
    ContextNeedSatisfactionRequirements,
    ContextNeedScope,
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    ContextQuerySignalProvenance,
    QueryPlanningInput,
    QueryPlanningObservedSignal,
    QueryPlanningStrategySelection,
)
from agentsorch.context.query.planning import QueryPlanningReport, QuerySignal
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.contracts import ExecutionResult
from agentsorch.execution import inference as inference_contracts
from agentsorch.execution.adapters import (
    CoderInvocation,
    CodexCliAdapter,
    MechanicalInvocation,
    _run_process,
)
from agentsorch.execution.inference import (
    InferenceAuditFacts,
    InferencePermissionBounds,
    InferenceRequest,
    InferenceResult,
    InferenceValidationOutcome,
)
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.configured import ContextNeed
from agentsorch.models import CoderDefinition, PlanStep


def _need_semantics() -> ContextNeedSemantics:
    return ContextNeedSemantics(
        subject="checkout authorization",
        question="Where is authorization enforced for checkout commands?",
        scope=ContextNeedScope(
            scope_ref="stage:implementation-design",
            repository_refs=("current",),
            path_refs=("src/checkout",),
        ),
        satisfaction=ContextNeedSatisfactionRequirements(
            minimum_relevant=2,
            target=3,
            priority=90,
            min_alignment_score=0.7,
            required_capabilities=("semantic", "reference"),
        ),
    )


def _v3_need() -> ContextNeed:
    return ContextNeed(
        id="need-1",
        demand_id="demand-1",
        lifecycle_instance_id="lifecycle-1",
        stage_instance_id="stage-1",
        kind="architecture",
        requirement="required",
        schema_version=3,
        semantics=_need_semantics(),
        derivation={"owner": "lifecycle-context-foundation"},
        provenance={"derived_from": "governed-stage-input"},
    )


def test_context_need_v3_semantics_round_trip_without_dynamic_planning_state() -> None:
    need = _v3_need()

    mapping = need.to_mapping()
    validate_canonical_contract("context-need.schema.json", mapping, version=3)
    restored = ContextNeed.from_mapping(mapping)

    assert restored == need
    assert restored.to_mapping() == mapping
    assert restored.semantics == _need_semantics()
    assert set(restored.to_mapping()["semantics"]) == {
        "subject",
        "question",
        "objective",
        "scope",
        "satisfaction",
    }
    dynamic_need = deepcopy(mapping)
    dynamic_semantics = dynamic_need["semantics"]
    assert isinstance(dynamic_semantics, dict)
    dynamic_semantics["observed_signals"] = []
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-need.schema.json", dynamic_need, version=3
        )
    requirement = restored.resolution_requirement()
    assert requirement.need_semantics is restored.semantics
    assert requirement.resolution_requirement is not None
    assert requirement.resolution_requirement.minimum_relevant == 2
    assert requirement.resolution_requirement.target == 3
    assert requirement.resolution_requirement.priority == 90
    assert requirement.resolution_requirement.min_alignment_score == pytest.approx(0.7)


def test_query_planning_input_owns_pass_context_without_mutating_context_need() -> None:
    need = _v3_need()
    stable_need = need.to_mapping()
    first_pass = QueryPlanningInput(
        context_need_ref=need.id,
        need_semantics=need.semantics,
        allowed_governed_context_refs=("artifact:design-1",),
        requested_identifiers=("CHECKOUT-42",),
        explicit_references=("repo://src/checkout/policy.py",),
        pass_index=0,
    )
    follow_up = QueryPlanningInput(
        context_need_ref=need.id,
        need_semantics=need.semantics,
        allowed_governed_context_refs=("artifact:design-1",),
        requested_identifiers=("CHECKOUT-42",),
        explicit_references=("repo://src/checkout/policy.py",),
        observed_signals=(
            QueryPlanningObservedSignal(
                value="authorize_checkout",
                kind="observed_repository",
                source_ref="evidence:repository-symbol-1",
                pass_index=0,
            ),
        ),
        prior_pass_evidence_refs=("evidence:repository-symbol-1",),
        pass_index=1,
    )

    validate_canonical_contract(
        "query-planning-input.schema.json", first_pass.to_mapping(), version=1
    )
    validate_canonical_contract(
        "query-planning-input.schema.json", follow_up.to_mapping(), version=1
    )
    assert QueryPlanningInput.from_mapping(first_pass.to_mapping()) == first_pass
    assert QueryPlanningInput.from_mapping(follow_up.to_mapping()) == follow_up
    assert need.to_mapping() == stable_need
    assert "observed_signals" not in stable_need["semantics"]
    assert "prior_pass_evidence_refs" not in stable_need["semantics"]
    assert "pass_index" not in stable_need["semantics"]


def test_context_need_v2_remains_lossless_and_v3_semantics_are_not_invented() -> None:
    previous = {
        "schema_version": 2,
        "id": "need-v2",
        "demand_id": "demand-1",
        "lifecycle_instance_id": "lifecycle-1",
        "stage_instance_id": "stage-1",
        "kind": "architecture",
        "requirement": "required",
        "status": "pending",
        "evidence_refs": [],
        "derivation": {"subject": "opaque-is-not-upcastable"},
        "provenance": {"question": "opaque-is-not-upcastable"},
    }

    restored = ContextNeed.from_mapping(previous)

    assert restored.schema_version == 2
    assert restored.semantics is None
    assert restored.to_mapping() == previous
    validate_canonical_contract("context-need.schema.json", previous, version=2)
    with pytest.raises(ValueError, match="v3/v4 requires typed semantics"):
        ContextNeed.from_mapping({**previous, "schema_version": 3})
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-need.schema.json", _v3_need().to_mapping(), version=2
        )


def test_context_need_semantics_are_not_query_or_demand_derivation() -> None:
    need = _v3_need()
    requirement = need.resolution_requirement()

    assert isinstance(requirement.need_semantics, ContextNeedSemantics)
    assert not isinstance(requirement.need_semantics, ContextQuery)
    assert not isinstance(requirement.need_semantics, QueryPlanningInput)
    assert "exact_terms" not in need.to_mapping()["semantics"]
    assert tuple(inspect.signature(ContextNeed.resolution_requirement).parameters) == (
        "self",
        "scope_ref",
    )
    assert requirement.need_semantics == need.semantics
    assert need.derivation == {"owner": "lifecycle-context-foundation"}


def test_accepted_context_query_plan_and_strategy_round_trip_without_origin_collapse() -> None:
    plan = ContextQueryPlan(
        id="query-plan-1",
        context_need_ref="need-1",
        strategy=QueryPlanningStrategySelection(
            requested="hybrid",
            selected="internal_inference",
            reason="explicit caller policy",
            deterministic_fallback_allowed=True,
            inference_fallback_on=("timed_out", "schema_invalid"),
        ),
        query=ContextQuery(
            exact_terms=("CHECKOUT-42", "authorize_checkout"),
            semantic_terms=("authorization policy", "checkout permission"),
            signals=(
                QuerySignal(
                    value="CHECKOUT-42",
                    type="exact",
                    classification="exact_identifier",
                    priority=100,
                    weight=1.0,
                    origin="user",
                    source="context-need:need-1",
                    section="subject",
                    protected=True,
                    required=True,
                ),
                QuerySignal(
                    value="repo://src/checkout/policy.py",
                    type="reference",
                    classification="direct_reference",
                    priority=95,
                    weight=1.0,
                    origin="user",
                    source="context-need:need-1",
                    section="reference",
                    required=True,
                ),
                QuerySignal(
                    value="authorization policy",
                    type="semantic",
                    classification="semantic_phrase",
                    priority=70,
                    weight=0.7,
                    origin="state",
                    source="artifact:design-1",
                    section="governed_context",
                ),
                QuerySignal(
                    value="authorize_checkout",
                    type="exact",
                    classification="exact_identifier",
                    priority=80,
                    weight=0.8,
                    origin="state",
                    source="repository:evidence-1",
                    section="observed",
                ),
                QuerySignal(
                    value="checkout permission",
                    type="semantic",
                    classification="semantic_phrase",
                    priority=70,
                    weight=0.7,
                    origin="user",
                    source="inference-result:result-1",
                    section="proposal",
                    derived_from="CHECKOUT-42",
                ),
            ),
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="requested_identifier",
                grounding="ungrounded",
                source_ref="demand:demand-1",
            ),
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="explicit_reference",
                grounding="ungrounded",
                source_ref="demand:demand-1",
            ),
            ContextQuerySignalProvenance(
                signal_index=2,
                knowledge_kind="governed_artifact",
                grounding="grounded",
                source_ref="artifact:design-1",
                grounding_evidence_ref="artifact:design-1",
            ),
            ContextQuerySignalProvenance(
                signal_index=3,
                knowledge_kind="observed_repository",
                grounding="grounded",
                source_ref="evidence:repository-symbol-1",
                grounding_evidence_ref="evidence:repository-symbol-1",
                pass_index=0,
            ),
            ContextQuerySignalProvenance(
                signal_index=4,
                knowledge_kind="planner_inferred_alias",
                grounding="ungrounded",
                source_ref="inference-result:result-1",
                pass_index=1,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=("context-need:need-1",),
            inference_request_ref="inference-request:request-1",
            inference_result_ref="inference-result:result-1",
            validation_ref="inference-validation:validation-1",
        ),
        input_digest="sha256:input",
    )

    mapping = plan.to_mapping()
    validate_canonical_contract("context-query-plan.schema.json", mapping, version=1)
    restored = ContextQueryPlan.from_mapping(mapping)

    assert restored == plan
    assert restored.to_mapping() == mapping
    assert tuple(item.knowledge_kind for item in restored.signal_provenance) == (
        "requested_identifier",
        "explicit_reference",
        "governed_artifact",
        "observed_repository",
        "planner_inferred_alias",
    )
    assert restored.query.signals[0].origin == restored.query.signals[4].origin == "user"
    assert restored.signal_provenance[0].grounding_evidence_ref is None
    assert restored.signal_provenance[3].pass_index == 0
    assert restored.strategy.inference_fallback_on == (
        "timed_out",
        "schema_invalid",
    )
    assert (
        restored.signal_provenance[3].grounding_evidence_ref
        == "evidence:repository-symbol-1"
    )
    assert restored.signal_provenance[4].grounding == "ungrounded"
    assert restored.signal_provenance[4].grounding_evidence_ref is None
    assert restored.strategy.selected == "internal_inference"

    without_signal_provenance = deepcopy(mapping)
    without_signal_provenance.pop("signal_provenance")
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-query-plan.schema.json",
            without_signal_provenance,
            version=1,
        )

    invalid_grounding = deepcopy(mapping)
    mapped_provenance = invalid_grounding["signal_provenance"]
    assert isinstance(mapped_provenance, list)
    inferred = mapped_provenance[4]
    assert isinstance(inferred, dict)
    inferred["grounding"] = "grounded"
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-query-plan.schema.json", invalid_grounding, version=1
        )

    with pytest.raises(ValueError, match="transient planning report"):
        ContextQueryPlan(
            id="lossy-plan",
            context_need_ref="need-1",
            strategy=plan.strategy,
            query=ContextQuery(
                planning=QueryPlanningReport(schema_version=1, limit=1, considered=())
            ),
            signal_provenance=(),
            provenance=plan.provenance,
            input_digest="sha256:input",
        )

    without_version = {key: value for key, value in mapping.items() if key != "schema_version"}
    with pytest.raises(ValueError, match="unsupported ContextQueryPlan schema_version"):
        ContextQueryPlan.from_mapping(without_version)

    previous_mapping = deepcopy(mapping)
    previous_strategy = previous_mapping["strategy"]
    assert isinstance(previous_strategy, dict)
    previous_strategy.pop("inference_fallback_on")
    previous_strategy.pop("fallback_cause")
    validate_canonical_contract(
        "context-query-plan.schema.json", previous_mapping, version=1
    )
    previous_plan = ContextQueryPlan.from_mapping(previous_mapping)
    assert previous_plan.strategy.deterministic_fallback_allowed is True
    assert previous_plan.strategy.inference_fallback_on == ()
    assert previous_plan.strategy.fallback_cause is None
    assert previous_plan.strategy.allows_inference_fallback("timed_out") is False


def test_previous_query_strategy_reader_does_not_invent_reason_policy() -> None:
    restored = QueryPlanningStrategySelection.from_mapping(
        {
            "requested": "internal_inference",
            "selected": "internal_inference",
            "reason": "legacy boolean-only policy",
            "deterministic_fallback_allowed": True,
        }
    )

    assert restored.deterministic_fallback_allowed is True
    assert restored.inference_fallback_on == ()
    assert restored.fallback_cause is None
    assert restored.allows_inference_fallback("timed_out") is False


def test_fallback_cause_schema_matches_python_membership_contract() -> None:
    strategy = QueryPlanningStrategySelection(
        requested="internal_inference",
        selected="deterministic",
        reason="reason-specific deterministic fallback",
        deterministic_fallback_allowed=True,
        inference_fallback_on=("timed_out", "schema_invalid"),
        fallback_cause="timed_out",
    )
    plan = replace(
        DeterministicQueryPlanningStrategy().plan(
            QueryPlanningInput(
                context_need_ref="need-fallback-schema-membership",
                need_semantics=_need_semantics(),
            )
        ),
        strategy=strategy,
    )
    matching = plan.to_mapping()

    validate_canonical_contract(
        "context-query-plan.schema.json", matching, version=plan.schema_version
    )
    restored = ContextQueryPlan.from_mapping(matching)
    assert restored.strategy == strategy
    assert restored.to_mapping() == matching

    mismatching = deepcopy(matching)
    mapped_strategy = mismatching["strategy"]
    assert isinstance(mapped_strategy, dict)
    mapped_strategy["inference_fallback_on"] = ["schema_invalid"]

    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-query-plan.schema.json",
            mismatching,
            version=plan.schema_version,
        )
    with pytest.raises(ValueError, match="fallback cause must be allowed"):
        QueryPlanningStrategySelection.from_mapping(mapped_strategy)


def test_context_query_plan_rejects_ungrounded_inferred_alias_as_exact() -> None:
    provenance = ContextQuerySignalProvenance(
        signal_index=0,
        knowledge_kind="planner_inferred_alias",
        grounding="ungrounded",
        source_ref="inference-result:result-1",
    )

    assert provenance.knowledge_kind == "planner_inferred_alias"
    assert provenance.grounding == "ungrounded"
    assert provenance.grounding_evidence_ref is None

    with pytest.raises(
        ValueError, match="ungrounded planner-inferred alias must remain semantic"
    ):
        ContextQueryPlan(
            id="invalid-plan",
            context_need_ref="need-1",
            strategy=QueryPlanningStrategySelection(
                requested="deterministic",
                selected="deterministic",
                reason="explicit policy",
            ),
            query=ContextQuery(
                exact_terms=("checkout permission",),
                signals=(
                    QuerySignal(
                        value="checkout permission",
                        type="exact",
                        classification="exact_identifier",
                        priority=50,
                        weight=0.5,
                        origin="user",
                        source="planner:proposal-1",
                        section="proposal",
                    ),
                ),
            ),
            signal_provenance=(provenance,),
            provenance=ContextQueryPlanProvenance(
                source="deterministic",
                input_refs=("context-need:need-1",),
            ),
            input_digest="sha256:input",
        )


def test_grounded_inferred_alias_requires_evidence_and_preserves_origin() -> None:
    with pytest.raises(ValueError, match="grounded signal requires grounding evidence"):
        ContextQuerySignalProvenance(
            signal_index=0,
            knowledge_kind="planner_inferred_alias",
            grounding="grounded",
            source_ref="inference-result:result-1",
        )

    plan = ContextQueryPlan(
        id="grounded-alias-plan",
        context_need_ref="need-1",
        strategy=QueryPlanningStrategySelection(
            requested="hybrid",
            selected="internal_inference",
            reason="explicit caller policy",
        ),
        query=ContextQuery(
            exact_terms=("authorize_checkout",),
            signals=(
                QuerySignal(
                    value="authorize_checkout",
                    type="exact",
                    classification="exact_identifier",
                    priority=80,
                    weight=0.8,
                    origin="user",
                    source="inference-result:result-1",
                    section="proposal",
                    derived_from="checkout permission",
                ),
            ),
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="planner_inferred_alias",
                grounding="grounded",
                source_ref="inference-result:result-1",
                grounding_evidence_ref="evidence:candidate-17",
                pass_index=1,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="internal_inference",
            input_refs=("context-need:need-1",),
            inference_request_ref="inference-request:request-1",
            inference_result_ref="inference-result:result-1",
            validation_ref="inference-validation:validation-1",
        ),
        input_digest="sha256:input",
    )

    mapping = plan.to_mapping()
    validate_canonical_contract("context-query-plan.schema.json", mapping, version=1)
    restored = ContextQueryPlan.from_mapping(mapping)

    assert restored == plan
    assert restored.query.signals[0].type == "exact"
    assert restored.signal_provenance[0].knowledge_kind == "planner_inferred_alias"
    assert restored.signal_provenance[0].source_ref == "inference-result:result-1"
    assert restored.signal_provenance[0].grounding == "grounded"
    assert (
        restored.signal_provenance[0].grounding_evidence_ref
        == "evidence:candidate-17"
    )


def test_requested_and_explicit_origins_can_be_grounded_without_provenance_collapse() -> None:
    plan = ContextQueryPlan(
        id="grounded-declared-inputs",
        context_need_ref="need-1",
        strategy=QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="explicit policy",
        ),
        query=ContextQuery(
            exact_terms=("CHECKOUT-42",),
            signals=(
                QuerySignal(
                    value="CHECKOUT-42",
                    type="exact",
                    classification="exact_identifier",
                    priority=100,
                    weight=1.0,
                    origin="user",
                    source="context-need:need-1",
                    section="subject",
                ),
                QuerySignal(
                    value="repo://src/checkout/policy.py",
                    type="reference",
                    classification="direct_reference",
                    priority=95,
                    weight=1.0,
                    origin="user",
                    source="context-need:need-1",
                    section="reference",
                ),
            ),
        ),
        signal_provenance=(
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind="requested_identifier",
                grounding="grounded",
                source_ref="context-need:need-1",
                grounding_evidence_ref="evidence:repository-symbol-1",
                pass_index=1,
            ),
            ContextQuerySignalProvenance(
                signal_index=1,
                knowledge_kind="explicit_reference",
                grounding="grounded",
                source_ref="context-need:need-1",
                grounding_evidence_ref="evidence:resolved-reference-1",
                pass_index=1,
            ),
        ),
        provenance=ContextQueryPlanProvenance(
            source="deterministic",
            input_refs=("context-need:need-1",),
        ),
        input_digest="sha256:input",
    )

    mapping = plan.to_mapping()
    validate_canonical_contract("context-query-plan.schema.json", mapping, version=1)
    restored = ContextQueryPlan.from_mapping(mapping)

    assert restored == plan
    assert tuple(item.knowledge_kind for item in restored.signal_provenance) == (
        "requested_identifier",
        "explicit_reference",
    )
    assert tuple(item.grounding for item in restored.signal_provenance) == (
        "grounded",
        "grounded",
    )
    assert tuple(item.source_ref for item in restored.signal_provenance) == (
        "context-need:need-1",
        "context-need:need-1",
    )
    assert tuple(
        item.grounding_evidence_ref for item in restored.signal_provenance
    ) == (
        "evidence:repository-symbol-1",
        "evidence:resolved-reference-1",
    )

    grounded_without_evidence = deepcopy(mapping)
    grounded_provenance = grounded_without_evidence["signal_provenance"]
    assert isinstance(grounded_provenance, list)
    assert isinstance(grounded_provenance[0], dict)
    grounded_provenance[0]["grounding_evidence_ref"] = None
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-query-plan.schema.json", grounded_without_evidence, version=1
        )

    ungrounded_with_evidence = deepcopy(mapping)
    ungrounded_provenance = ungrounded_with_evidence["signal_provenance"]
    assert isinstance(ungrounded_provenance, list)
    assert isinstance(ungrounded_provenance[1], dict)
    ungrounded_provenance[1]["grounding"] = "ungrounded"
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "context-query-plan.schema.json", ungrounded_with_evidence, version=1
        )


def test_declared_origins_require_evidence_to_gain_grounding() -> None:
    for knowledge_kind in ("requested_identifier", "explicit_reference"):
        with pytest.raises(
            ValueError, match="grounded signal requires grounding evidence"
        ):
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind=knowledge_kind,
                grounding="grounded",
                source_ref="context-need:need-1",
            )

        with pytest.raises(
            ValueError, match="ungrounded signal cannot claim grounding evidence"
        ):
            ContextQuerySignalProvenance(
                signal_index=0,
                knowledge_kind=knowledge_kind,
                grounding="ungrounded",
                source_ref="context-need:need-1",
                grounding_evidence_ref="evidence:candidate-17",
            )


def test_declared_origins_keep_their_query_signal_types_after_grounding() -> None:
    base_strategy = QueryPlanningStrategySelection(
        requested="deterministic",
        selected="deterministic",
        reason="explicit policy",
    )
    base_plan_provenance = ContextQueryPlanProvenance(
        source="deterministic",
        input_refs=("context-need:need-1",),
    )

    with pytest.raises(ValueError, match="requested identifier must remain an exact signal"):
        ContextQueryPlan(
            id="invalid-requested-type",
            context_need_ref="need-1",
            strategy=base_strategy,
            query=ContextQuery(
                semantic_terms=("CHECKOUT-42",),
                signals=(
                    QuerySignal(
                        value="CHECKOUT-42",
                        type="semantic",
                        classification="semantic_phrase",
                        priority=100,
                        weight=1.0,
                        origin="user",
                        source="context-need:need-1",
                        section="subject",
                    ),
                ),
            ),
            signal_provenance=(
                ContextQuerySignalProvenance(
                    signal_index=0,
                    knowledge_kind="requested_identifier",
                    grounding="grounded",
                    source_ref="context-need:need-1",
                    grounding_evidence_ref="evidence:repository-symbol-1",
                ),
            ),
            provenance=base_plan_provenance,
            input_digest="sha256:input",
        )

    with pytest.raises(ValueError, match="explicit reference must remain a reference signal"):
        ContextQueryPlan(
            id="invalid-reference-type",
            context_need_ref="need-1",
            strategy=base_strategy,
            query=ContextQuery(
                exact_terms=("repo://src/checkout/policy.py",),
                signals=(
                    QuerySignal(
                        value="repo://src/checkout/policy.py",
                        type="exact",
                        classification="exact_identifier",
                        priority=95,
                        weight=1.0,
                        origin="user",
                        source="context-need:need-1",
                        section="reference",
                    ),
                ),
            ),
            signal_provenance=(
                ContextQuerySignalProvenance(
                    signal_index=0,
                    knowledge_kind="explicit_reference",
                    grounding="grounded",
                    source_ref="context-need:need-1",
                    grounding_evidence_ref="evidence:resolved-reference-1",
                ),
            ),
            provenance=base_plan_provenance,
            input_digest="sha256:input",
        )


def test_observed_repository_origin_remains_grounded_and_pass_indexed() -> None:
    with pytest.raises(ValueError, match="observed repository signal requires pass_index"):
        ContextQuerySignalProvenance(
            signal_index=0,
            knowledge_kind="observed_repository",
            grounding="grounded",
            source_ref="repository:scan-1",
            grounding_evidence_ref="evidence:repository-symbol-1",
        )

    observed = ContextQuerySignalProvenance(
        signal_index=0,
        knowledge_kind="observed_repository",
        grounding="grounded",
        source_ref="repository:scan-1",
        grounding_evidence_ref="evidence:repository-symbol-1",
        pass_index=0,
    )

    assert observed.knowledge_kind == "observed_repository"
    assert observed.grounding == "grounded"
    assert observed.grounding_evidence_ref == "evidence:repository-symbol-1"


def test_existing_plan_step_to_coder_invocation_uses_mechanical_seam(
    tmp_path: Path,
) -> None:
    definition = CoderDefinition(
        id="codex",
        adapter="codex-cli",
        command="codex",
    )
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1_000,
        sandbox="read-only",
        timeout_seconds=30,
    )

    invocation = CodexCliAdapter().build_invocation(
        definition,
        step,
        prompt="bounded prompt",
        workspace=tmp_path,
    )

    assert isinstance(invocation, CoderInvocation)
    assert isinstance(invocation, MechanicalInvocation)
    assert invocation.executor == step.executor
    assert invocation.timeout_seconds == step.timeout_seconds
    assert inspect.signature(CodexCliAdapter.build_invocation).parameters["step"].annotation in {
        "PlanStep",
        PlanStep,
    }


@dataclass(frozen=True)
class _InferenceMechanicalInvocation:
    executor: str
    adapter: str
    argv: tuple[str, ...]
    stdin: str
    workspace: Path
    timeout_seconds: int
    environment: dict[str, str]
    cancel_file: Path | None = None


def test_mechanical_seam_is_structural_and_has_no_lifecycle_authority(
    tmp_path: Path,
) -> None:
    invocation = _InferenceMechanicalInvocation(
        executor="configured-executor",
        adapter="explicitly-compatible-adapter",
        argv=("executor", "--structured"),
        stdin="bounded input",
        workspace=tmp_path,
        timeout_seconds=10,
        environment={},
    )

    assert isinstance(invocation, MechanicalInvocation)
    assert inspect.signature(_run_process).parameters["invocation"].annotation in {
        "MechanicalInvocation",
        MechanicalInvocation,
    }
    assert {
        name
        for name, value in vars(MechanicalInvocation).items()
        if isinstance(value, property)
    } == {
        "argv",
        "stdin",
        "workspace",
        "timeout_seconds",
        "environment",
        "cancel_file",
    }
    assert set(MechanicalInvocation.__annotations__).isdisjoint(
        {
            "plan_step",
            "stage_outcome",
            "transition",
            "gate_evaluation",
            "artifact_approval",
            "requirement_satisfaction",
        }
    )


def test_inference_request_and_result_are_versioned_and_not_lifecycle_contracts() -> None:
    request = InferenceRequest(
        id="inference-request-1",
        purpose="context-query-planning",
        caller="context-query-planner",
        output_schema_id="context-query-plan-proposal",
        output_schema_version=1,
        max_output_bytes=16_384,
        timeout_seconds=20,
        max_attempts=1,
        input_refs=("context-need:need-1",),
        bounded_inputs={"context_need": _v3_need().to_mapping()},
        demand_ref="demand-1",
        run_ref="run-1",
        context_need_ref="need-1",
        correlation_ref="context-resolution-1",
        executor_ref="configured-executor",
        model="configured-model",
        permissions=InferencePermissionBounds(),
    )
    result = InferenceResult(
        request_id=request.id,
        execution_id="execution-1",
        status="succeeded",
        output_schema_id=request.output_schema_id,
        output_schema_version=request.output_schema_version,
        payload={"signals": []},
        executor_ref="configured-executor",
        model="configured-model",
        result_digest="sha256:result",
    )

    assert InferenceRequest.from_mapping(request.to_mapping()) == request
    assert InferenceResult.from_mapping(result.to_mapping()) == result
    validate_canonical_contract(
        "inference-request.schema.json", request.to_mapping(), version=1
    )
    validate_canonical_contract(
        "inference-result.schema.json", result.to_mapping(), version=1
    )
    assert request.schema_version == 1
    assert result.schema_version == 1
    assert request.permissions.requested == ()
    assert set(request.permissions.denied) == {
        "workspace_read",
        "workspace_write",
        "shell",
        "direct_web_tools",
        "external_directories",
        "plugins",
        "mcp",
        "persistent_sessions",
        "subagents",
    }
    assert not isinstance(request, PlanStep)
    assert not isinstance(result, ExecutionResult)
    assert {"stdout", "stderr", "final_message"}.isdisjoint(result.to_mapping())
    assert {
        "stage_outcome",
        "transition",
        "gate_evaluation",
        "artifact_approval",
        "effective_permissions",
    }.isdisjoint(request.to_mapping())


def test_inference_request_and_result_are_deeply_stable_snapshots() -> None:
    input_values = ["original"]
    bounded_inputs: dict[str, object] = {
        "context_need": {"values": input_values}
    }
    audit_labels = ["initial"]
    audit_metadata: dict[str, object] = {"labels": audit_labels}
    request = InferenceRequest(
        id="request-snapshot",
        purpose="contract-test",
        caller="test",
        output_schema_id="proposal",
        output_schema_version=1,
        max_output_bytes=1_024,
        timeout_seconds=10,
        max_attempts=1,
        bounded_inputs=bounded_inputs,
        audit_metadata=audit_metadata,
    )
    expected_request = request.to_mapping()

    input_values.append("external-mutation")
    audit_labels.append("external-mutation")
    assert request.to_mapping() == expected_request
    with pytest.raises(TypeError):
        request.bounded_inputs["new"] = True  # type: ignore[index]

    mutable_request = request.to_mapping()
    mapped_inputs = mutable_request["bounded_inputs"]
    assert isinstance(mapped_inputs, dict)
    mapped_need = mapped_inputs["context_need"]
    assert isinstance(mapped_need, dict)
    mapped_values = mapped_need["values"]
    assert isinstance(mapped_values, list)
    mapped_values.append("mapping-mutation")
    mapped_audit = mutable_request["audit_metadata"]
    assert isinstance(mapped_audit, dict)
    mapped_audit["new"] = True
    assert request.to_mapping() == expected_request
    assert InferenceRequest.from_mapping(expected_request).to_mapping() == expected_request

    payload_items = [{"value": "original"}]
    usage: dict[str, int] = {"input_tokens": 10}
    normalization_metadata: dict[str, object] = {"steps": ["bounded"]}
    provenance: dict[str, object] = {"input_refs": ["need:1"]}
    result = InferenceResult(
        request_id=request.id,
        execution_id="execution-1",
        status="succeeded",
        output_schema_id="proposal",
        output_schema_version=1,
        payload={"items": payload_items},
        usage=usage,
        normalization_metadata=normalization_metadata,
        provenance=provenance,
        result_digest="sha256:result",
    )
    expected_result = result.to_mapping()

    payload_items[0]["value"] = "external-mutation"
    usage["input_tokens"] = 999
    assert result.to_mapping() == expected_result
    with pytest.raises(TypeError):
        result.usage["input_tokens"] = 999  # type: ignore[index]

    mutable_result = result.to_mapping()
    mapped_payload = mutable_result["payload"]
    assert isinstance(mapped_payload, dict)
    mapped_payload["items"] = []
    mapped_usage = mutable_result["usage"]
    assert isinstance(mapped_usage, dict)
    mapped_usage["input_tokens"] = 999
    mapped_provenance = mutable_result["provenance"]
    assert isinstance(mapped_provenance, dict)
    mapped_provenance["input_refs"] = []
    assert result.to_mapping() == expected_result
    assert InferenceResult.from_mapping(expected_result).to_mapping() == expected_result

    with pytest.raises(ValueError, match="usage values must be integers"):
        InferenceResult(
            request_id=request.id,
            execution_id="execution-invalid-usage",
            status="failed",
            output_schema_id="proposal",
            output_schema_version=1,
            usage={"input_tokens": True},  # type: ignore[dict-item]
            result_digest="sha256:invalid-usage",
        )


def test_validation_and_audit_fact_contracts_round_trip_without_event_authority() -> None:
    outcome = InferenceValidationOutcome(
        request_id="inference-request-1",
        execution_id="execution-1",
        result_digest="sha256:result",
        parse="passed",
        schema="passed",
        policy="passed",
        provenance="passed",
        accepted=True,
    )
    facts = InferenceAuditFacts(
        request_id=outcome.request_id,
        execution_id=outcome.execution_id,
        receipt_ref="receipt-1",
        request_digest="sha256:request",
        effective_config_digest="sha256:config",
        result_digest=outcome.result_digest,
        validation=outcome,
        accepted_proposal_ref="proposal-1",
        attempt=1,
        fallback="not_used",
    )

    assert InferenceValidationOutcome.from_mapping(outcome.to_mapping()) == outcome
    assert InferenceAuditFacts.from_mapping(facts.to_mapping()) == facts
    validate_canonical_contract(
        "inference-validation-outcome.schema.json", outcome.to_mapping(), version=1
    )
    validate_canonical_contract(
        "inference-audit-facts.schema.json", facts.to_mapping(), version=1
    )
    assert facts.schema_version == 1
    assert {item.name for item in fields(InferenceAuditFacts)}.isdisjoint(
        {"event_stream", "scheduler", "aggregate", "stage_outcome", "transition"}
    )
    module_source = inspect.getsource(inference_contracts)
    assert "PlanStep" not in module_source
    assert "EventStore" not in module_source
    assert "subprocess" not in module_source


def test_validation_outcome_fails_closed_when_acceptance_disagrees() -> None:
    with pytest.raises(ValueError, match="accepted requires every validation to pass"):
        InferenceValidationOutcome(
            request_id="inference-request-1",
            execution_id="execution-1",
            result_digest="sha256:result",
            parse="passed",
            schema="failed",
            policy="passed",
            provenance="passed",
            accepted=True,
        )

    request_mapping = InferenceRequest(
        id="request",
        purpose="contract-test",
        caller="test",
        output_schema_id="proposal",
        output_schema_version=1,
        max_output_bytes=1,
        timeout_seconds=1,
        max_attempts=1,
    ).to_mapping()
    request_mapping.pop("schema_version")
    with pytest.raises(ValueError, match="unsupported InferenceRequest schema_version"):
        InferenceRequest.from_mapping(request_mapping)

    request_mapping["schema_version"] = 1
    request_mapping["permissions"] = {"requested": []}
    with pytest.raises(ValueError, match="requires requested and denied"):
        InferenceRequest.from_mapping(request_mapping)
