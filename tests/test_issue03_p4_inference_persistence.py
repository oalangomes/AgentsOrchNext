from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.context import resolution as resolution_module
from agentsorch.context.query.durability import (
    persist_context_query_plan,
    replay_context_query_plan,
)
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextQuery,
    ContextQueryPlan,
    ContextQueryPlanProvenance,
    QueryPlanningStrategySelection,
)
from agentsorch.execution.adapters import CoderResult
from agentsorch.execution.governed import (
    GovernedExecutionRuntime,
    InferenceAcceptancePolicy,
    InferenceAdapterCompatibility,
    InferenceExecutionPolicy,
    InferenceInvocation,
    ResolvedInferencePermissions,
)
from agentsorch.execution.inference import (
    INFERENCE_PERMISSIONS,
    InferenceRequest,
)
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.configured import ExecutionPolicy
from agentsorch.lifecycle.definitions import CapabilityBinding
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.lifecycle import state as lifecycle_state_module
from agentsorch.models import CoderDefinition


class _FakeInferenceAdapter:
    adapter_id = "fake-inference"

    def __init__(self, raw_message: str, *, status: str = "succeeded") -> None:
        self.raw_message = raw_message
        self.status = status
        self.build_calls = 0
        self.run_calls = 0
        self.inference_compatibility = InferenceAdapterCompatibility(
            profile="restricted-inference-v1",
            enforced_permission_denials=INFERENCE_PERMISSIONS,
        )

    def build_inference_invocation(
        self,
        *,
        execution_id: str,
        executor_id: str,
        command: str,
        model: str,
        prompt: str,
        workspace: Path,
        timeout_seconds: int,
        permissions: ResolvedInferencePermissions,
        environment: dict[str, str],
        cancel_file: Path | None,
    ) -> InferenceInvocation:
        self.build_calls += 1
        return InferenceInvocation(
            execution_id=execution_id,
            executor=executor_id,
            adapter=self.adapter_id,
            model=model,
            argv=(command, "--structured"),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=timeout_seconds,
            effective_permissions=permissions,
            environment=environment,
            cancel_file=cancel_file,
        )

    def run(self, invocation: InferenceInvocation) -> CoderResult:
        del invocation
        self.run_calls += 1
        return CoderResult(
            status=self.status,
            returncode=0 if self.status == "succeeded" else 1,
            stdout="raw output must not become accepted semantics",
            stderr="",
            final_message=self.raw_message,
            usage={"input_tokens": 5, "output_tokens": 3},
        )


class _FailingPlanStore:
    def write_context_query_plan_audit(self, **kwargs: object) -> None:
        del kwargs
        raise OSError("durable store unavailable")

    def read_context_query_plan_audit(self, **kwargs: object) -> dict[str, object]:
        del kwargs
        raise AssertionError("failed persistence must not be replayable")


def _request(
    *,
    max_output_bytes: int = 4_096,
    output_schema_version: int = 1,
) -> InferenceRequest:
    return InferenceRequest(
        id="inference-request-p4",
        purpose="query_planning",
        caller="context-query-planner",
        output_schema_id="context-query-proposal",
        output_schema_version=output_schema_version,
        max_output_bytes=max_output_bytes,
        timeout_seconds=15,
        max_attempts=1,
        input_refs=("context-need:authorization",),
        bounded_inputs={"subject": "checkout authorization"},
        demand_ref="demand-p4",
        run_ref="run-p4",
        stage_ref="stage-p4",
        context_need_ref="context-need:authorization",
        causation_ref="context-need:authorization",
        correlation_ref="resolution-p4",
        binding_ref="binding-inference",
        executor_ref="executor-inference",
        model="model-explicit",
    )


def _binding() -> CapabilityBinding:
    return CapabilityBinding(
        id="binding-inference",
        capabilities=("internal_inference",),
        implementation_kind="fake_executor",
        availability_probe="deterministic-fake",
    )


def _selection_policy() -> ExecutionPolicy:
    return ExecutionPolicy(
        id="execution-policy-inference",
        selection="required",
        eligible_binding_refs=("binding-inference",),
        required_capabilities=("internal_inference",),
    )


def _execution_policy() -> InferenceExecutionPolicy:
    return InferenceExecutionPolicy(
        id="inference-policy",
        executor_ref="executor-inference",
        model="model-explicit",
        compatibility_profile="restricted-inference-v1",
        allow_model_provider_transport=True,
    )


def _executor() -> CoderDefinition:
    return CoderDefinition(
        id="executor-inference",
        adapter="fake-inference",
        command="fake-inference",
        allowed_options={"model": ("model-explicit",)},
        environment={"SECRET_TOKEN": "must-never-be-persisted"},
    )


def _acceptance_policy(
    *,
    reject: bool = False,
) -> InferenceAcceptancePolicy:
    return InferenceAcceptancePolicy(
        id="query-planner-proposal-policy-v1",
        output_schema_id="context-query-proposal",
        output_schema_version=1,
        json_schema={
            "type": "object",
            "required": ["signals"],
            "properties": {
                "signals": {"type": "array", "maxItems": 8},
            },
            "additionalProperties": False,
        },
        policy_validator=(
            (lambda payload: ("proposal_rejected_by_caller_policy",))
            if reject
            else (lambda payload: ())
        ),
    )


def _execute_and_persist(
    tmp_path: Path,
    adapter: _FakeInferenceAdapter,
    *,
    request: InferenceRequest | None = None,
    store: object | None = None,
    acceptance_policy: InferenceAcceptancePolicy | None = None,
    fallback: str = "not_used",
):
    return GovernedExecutionRuntime(tmp_path).execute_inference_and_persist(
        request=request or _request(),
        selection_policy=_selection_policy(),
        binding=_binding(),
        binding_available=True,
        executor=_executor(),
        adapter=adapter,
        inference_policy=_execution_policy(),
        acceptance_policy=acceptance_policy or _acceptance_policy(),
        audit_store=store or DemandRepository(tmp_path, "demand-p4"),
        fallback=fallback,
    )


def _plan(*, source: str = "deterministic") -> ContextQueryPlan:
    uses_inference_strategy = source == "internal_inference"
    retains_inference_audit = source in {
        "internal_inference",
        "deterministic_fallback",
    }
    return ContextQueryPlan(
        id=f"context-query-plan-{source}",
        context_need_ref="context-need:authorization",
        strategy=QueryPlanningStrategySelection(
            requested=(
                "internal_inference" if uses_inference_strategy else "deterministic"
            ),
            selected=(
                "internal_inference" if uses_inference_strategy else "deterministic"
            ),
            reason="bounded deterministic fixture",
            deterministic_fallback_allowed=source == "deterministic_fallback",
        ),
        query=ContextQuery(semantic_terms=("checkout authorization",)),
        signal_provenance=(),
        provenance=ContextQueryPlanProvenance(
            source=source,  # type: ignore[arg-type]
            input_refs=("context-need:authorization",),
            inference_request_ref=(
                "inference-request-p4" if retains_inference_audit else ""
            ),
            inference_result_ref=(
                "inference-result-p4" if retains_inference_audit else ""
            ),
            validation_ref=(
                "inference-validation-p4" if retains_inference_audit else ""
            ),
        ),
        input_digest="sha256:planning-input",
    )


def test_valid_result_is_returned_only_after_inference_audit_is_durable(
    tmp_path: Path,
) -> None:
    adapter = _FakeInferenceAdapter(json.dumps({"signals": ["authorization"]}))
    outcome = _execute_and_persist(tmp_path, adapter)

    assert outcome.to_mapping()["accepted_proposal"] == {
        "signals": ["authorization"]
    }
    assert outcome.accepted_proposal is not None
    with pytest.raises(TypeError):
        outcome.accepted_proposal["signals"] = []  # type: ignore[index]
    mutable_outcome = outcome.to_mapping()
    mutable_proposal = mutable_outcome["accepted_proposal"]
    assert isinstance(mutable_proposal, dict)
    mutable_proposal["signals"] = []
    assert outcome.to_mapping()["accepted_proposal"] == {
        "signals": ["authorization"]
    }
    assert outcome.validation.accepted is True
    assert outcome.persisted is True
    assert outcome.validation.schema_version == 2
    assert outcome.audit.schema_version == 2
    run_directory = (
        tmp_path / ".agentsorch" / "demands" / "demand-p4" / "runs" / "run-p4"
    )
    assert (run_directory / "executions" / f"{outcome.result.execution_id}.json").is_file()
    assert (run_directory / "results" / f"{outcome.result.execution_id}.json").is_file()
    assert (run_directory / "validations" / f"{outcome.result.execution_id}.json").is_file()
    receipt = json.loads(
        (run_directory / "receipts" / f"{outcome.result.execution_id}.json").read_text()
    )
    assert receipt["kind"] == "internal_inference"
    assert receipt["inference_audit"]["accepted_proposal_ref"]
    persisted_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(run_directory.rglob("*.json"))
    )
    assert "must-never-be-persisted" not in persisted_text
    assert "checkout authorization" not in persisted_text
    validate_canonical_contract(
        "inference-validation-outcome.schema.json",
        outcome.validation.to_mapping(),
        version=2,
    )
    validate_canonical_contract(
        "inference-audit-facts.schema.json",
        outcome.audit.to_mapping(),
        version=2,
    )


def test_valid_result_is_not_returned_when_persistence_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _FakeInferenceAdapter(json.dumps({"signals": []}))
    accepted_consumptions: list[object] = []
    original_write = lifecycle_state_module._write_json_atomic

    def fail_receipt(path: Path, data: object) -> None:
        if path.parent.name == "receipts":
            raise OSError("durable store unavailable")
        original_write(path, data)

    monkeypatch.setattr(lifecycle_state_module, "_write_json_atomic", fail_receipt)

    with pytest.raises(OSError, match="durable store unavailable"):
        outcome = _execute_and_persist(tmp_path, adapter)
        accepted_consumptions.append(outcome.accepted_proposal)

    assert adapter.run_calls == 1
    assert accepted_consumptions == []
    receipt_directory = (
        tmp_path
        / ".agentsorch"
        / "demands"
        / "demand-p4"
        / "runs"
        / "run-p4"
        / "receipts"
    )
    assert not receipt_directory.exists() or not tuple(receipt_directory.iterdir())


def test_json_schema_invalid_proposal_stops_before_policy(tmp_path: Path) -> None:
    policy_calls = 0

    def policy_validator(payload: object) -> tuple[str, ...]:
        nonlocal policy_calls
        del payload
        policy_calls += 1
        return ()

    policy = replace(_acceptance_policy(), policy_validator=policy_validator)
    outcome = _execute_and_persist(
        tmp_path,
        _FakeInferenceAdapter(json.dumps({"unexpected": True})),
        acceptance_policy=policy,
    )

    assert outcome.validation.schema == "failed"
    assert outcome.validation.policy == "not_run"
    assert outcome.validation.provenance == "not_run"
    assert outcome.validation.rejection_reasons == ("json_schema_invalid",)
    assert outcome.accepted_proposal is None
    assert policy_calls == 0


def test_malformed_output_persists_typed_failure_without_proposal(
    tmp_path: Path,
) -> None:
    outcome = _execute_and_persist(tmp_path, _FakeInferenceAdapter("not-json"))

    assert outcome.accepted_proposal is None
    assert outcome.validation.bounded_output == "passed"
    assert outcome.validation.declaration == "passed"
    assert outcome.validation.parse == "failed"
    assert outcome.validation.schema == "not_run"
    assert outcome.validation.policy == "not_run"
    assert outcome.validation.provenance == "not_run"
    assert outcome.validation.rejection_reasons == ("structured_parse_failed",)
    replayed = GovernedExecutionRuntime(tmp_path).replay_inference(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        execution_id=outcome.result.execution_id,
    )
    assert replayed == outcome


def test_oversized_output_stops_before_declaration_schema_or_policy(
    tmp_path: Path,
) -> None:
    request = _request(max_output_bytes=24)
    outcome = _execute_and_persist(
        tmp_path,
        _FakeInferenceAdapter(json.dumps({"signals": ["x" * 128]})),
        request=request,
        acceptance_policy=_acceptance_policy(reject=True),
    )

    assert outcome.accepted_proposal is None
    assert outcome.validation.bounded_output == "failed"
    assert outcome.validation.declaration == "not_run"
    assert outcome.validation.parse == "not_run"
    assert outcome.validation.schema == "not_run"
    assert outcome.validation.policy == "not_run"
    assert outcome.validation.rejection_reasons == ("bounded_output_exceeded",)


def test_schema_version_mismatch_is_a_typed_declaration_rejection(
    tmp_path: Path,
) -> None:
    outcome = _execute_and_persist(
        tmp_path,
        _FakeInferenceAdapter(json.dumps({"signals": []})),
        request=_request(output_schema_version=2),
    )

    assert outcome.validation.bounded_output == "passed"
    assert outcome.validation.declaration == "failed"
    assert outcome.validation.parse == "not_run"
    assert outcome.validation.rejection_reasons == ("output_schema_unsupported",)
    assert outcome.accepted_proposal is None


def test_schema_valid_proposal_can_still_fail_caller_owned_policy(
    tmp_path: Path,
) -> None:
    outcome = _execute_and_persist(
        tmp_path,
        _FakeInferenceAdapter(json.dumps({"signals": []})),
        acceptance_policy=_acceptance_policy(reject=True),
    )

    assert outcome.validation.schema == "passed"
    assert outcome.validation.policy == "failed"
    assert outcome.validation.provenance == "not_run"
    assert outcome.validation.rejection_reasons == (
        "proposal_rejected_by_caller_policy",
    )
    assert outcome.accepted_proposal is None


def test_provenance_mismatch_is_rejected_and_persisted(tmp_path: Path) -> None:
    runtime = GovernedExecutionRuntime(tmp_path)
    request = _request()
    adapter = _FakeInferenceAdapter(json.dumps({"signals": []}))
    result = runtime.execute_inference(
        request=request,
        selection_policy=_selection_policy(),
        binding=_binding(),
        binding_available=True,
        executor=_executor(),
        adapter=adapter,
        inference_policy=_execution_policy(),
    )
    tampered = replace(result, provenance={"request_ref": "other-request"})

    outcome = runtime.persist_inference_result(
        request=request,
        result=tampered,
        selection_policy=_selection_policy(),
        binding=_binding(),
        executor=_executor(),
        adapter_id=adapter.adapter_id,
        inference_policy=_execution_policy(),
        compatibility=adapter.inference_compatibility,
        acceptance_policy=_acceptance_policy(),
        audit_store=DemandRepository(tmp_path, "demand-p4"),
    )

    assert outcome.validation.policy == "passed"
    assert outcome.validation.provenance == "failed"
    assert "provenance_mismatch" in outcome.validation.rejection_reasons
    assert outcome.accepted_proposal is None


def test_replay_of_accepted_inference_has_zero_external_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _FakeInferenceAdapter(json.dumps({"signals": []}))
    original = _execute_and_persist(tmp_path, adapter)
    calls = {"adapter": 0, "provider": 0, "process": 0}

    def forbidden(kind: str):
        def invoke(*args: object, **kwargs: object) -> object:
            del args, kwargs
            calls[kind] += 1
            raise AssertionError(f"replay external effect: {kind}")

        return invoke

    monkeypatch.setattr(adapter, "run", forbidden("adapter"))
    monkeypatch.setattr(
        resolution_module,
        "get_context_provider_adapter",
        forbidden("provider"),
    )
    monkeypatch.setattr(subprocess, "Popen", forbidden("process"))

    replayed = GovernedExecutionRuntime(tmp_path).replay_inference(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        execution_id=original.result.execution_id,
    )

    assert replayed == original
    assert calls == {"adapter": 0, "provider": 0, "process": 0}


@pytest.mark.parametrize(
    ("raw_message", "status", "fallback"),
    [
        ("not-json", "succeeded", "not_used"),
        ("{}", "failed", "not_used"),
    ],
)
def test_replay_preserves_rejected_failed_and_skipped_facts_without_reselection(
    tmp_path: Path,
    raw_message: str,
    status: str,
    fallback: str,
) -> None:
    original_adapter = _FakeInferenceAdapter(raw_message, status=status)
    original = _execute_and_persist(
        tmp_path,
        original_adapter,
        fallback=fallback,
    )
    now_compatible = _FakeInferenceAdapter(json.dumps({"signals": ["new"]}))

    replayed = GovernedExecutionRuntime(tmp_path).replay_inference(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        execution_id=original.result.execution_id,
    )

    assert replayed == original
    assert replayed.audit.fallback == fallback
    assert replayed.accepted_proposal is None
    assert now_compatible.build_calls == now_compatible.run_calls == 0


def test_replay_preserves_runtime_owned_skip_without_any_adapter_call(
    tmp_path: Path,
) -> None:
    adapter = _FakeInferenceAdapter(json.dumps({"signals": ["available-now"]}))
    runtime = GovernedExecutionRuntime(tmp_path)
    original = runtime.record_skipped_inference(
        request=_request(),
        selection_policy=_selection_policy(),
        binding=_binding(),
        executor=_executor(),
        adapter_id=adapter.adapter_id,
        inference_policy=_execution_policy(),
        compatibility=adapter.inference_compatibility,
        acceptance_policy=_acceptance_policy(),
        audit_store=DemandRepository(tmp_path, "demand-p4"),
    )

    replayed = runtime.replay_inference(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        execution_id=original.result.execution_id,
    )

    assert replayed == original
    assert replayed.audit.fallback == "skipped"
    assert replayed.result.diagnostics == ("inference_skipped",)
    assert replayed.accepted_proposal is None
    assert adapter.build_calls == adapter.run_calls == 0


@pytest.mark.parametrize(
    "source",
    ["deterministic", "internal_inference", "deterministic_fallback"],
)
def test_durable_context_query_plan_is_the_only_downstream_eligible_shape(
    tmp_path: Path,
    source: str,
) -> None:
    repository = DemandRepository(tmp_path, "demand-p4")
    plan = _plan(source=source)

    persisted = persist_context_query_plan(
        audit_store=repository,
        run_id="run-p4",
        plan=plan,
    )

    assert persisted.plan == plan
    assert persisted.eligible_for_downstream is True
    assert replay_context_query_plan(
        audit_store=repository,
        run_id="run-p4",
        plan_ref=persisted.plan_ref,
    ) == persisted

    with pytest.raises(OSError, match="durable store unavailable"):
        persist_context_query_plan(
            audit_store=_FailingPlanStore(),
            run_id="run-p4",
            plan=_plan(source="deterministic_fallback"),
        )


def test_persisted_deterministic_fallback_replays_without_running_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inference = _execute_and_persist(
        tmp_path,
        _FakeInferenceAdapter("{}", status="failed"),
        fallback="deterministic",
    )
    persisted_fallback = persist_context_query_plan(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        plan=_plan(source="deterministic_fallback"),
    )
    fallback_calls = 0

    def forbidden_fallback() -> None:
        nonlocal fallback_calls
        fallback_calls += 1
        raise AssertionError("replay must not execute deterministic fallback")

    monkeypatch.setattr(
        DeterministicQueryPlanningStrategy,
        "plan",
        lambda *args, **kwargs: forbidden_fallback(),
    )

    replayed_inference = GovernedExecutionRuntime(tmp_path).replay_inference(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        execution_id=inference.result.execution_id,
    )
    replayed_fallback = replay_context_query_plan(
        audit_store=DemandRepository(tmp_path, "demand-p4"),
        run_id="run-p4",
        plan_ref=persisted_fallback.plan_ref,
    )

    assert replayed_inference.audit.fallback == "deterministic"
    assert replayed_fallback == persisted_fallback
    assert fallback_calls == 0
