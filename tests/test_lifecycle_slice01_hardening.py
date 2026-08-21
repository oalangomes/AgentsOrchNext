"""Final regression harness for PR #52 Slice 01 audit/contract hardening."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.lifecycle import ExecutionContextEnvelope, SourceArtifact
from agentsorch.lifecycle.canonical import (
    to_canonical_execution_context_envelope,
    validate_canonical_contract,
)
from agentsorch.lifecycle.runtime import DeterministicFakeExecutor
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    LifecycleConfigurationCatalog,
)
from agentsorch.lifecycle.state import DemandRepository


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"


def _catalog() -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(PACK)


def _demand() -> Demand:
    return Demand(id="demand-slice01-hardening", goal="final Slice 01 hardening")


def _source() -> SourceArtifact:
    return SourceArtifact(
        id="source-requirements-hardening",
        type="requirement-gathering",
        contract_version=1,
        content={
            "requirements": [
                {"id": "req-1", "statement": "A governed project exists"}
            ],
            "open_questions": [],
        },
        source="fixture://requirements-hardening",
        revision="r1",
        provenance={"origin": "hardening-harness", "knowledge_types": ["requirements"]},
        media_type="text/plain",
        content_ref="source-store://requirements-hardening-r1",
    ).with_checksum()


def _valid_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="configured hardening proposals",
        outputs={
            "artifacts": [
                {
                    "contract_id": "product-breakdown",
                    "contract_version": 1,
                    "payload": {
                        "items": [
                            {
                                "id": "item-1",
                                "requirement_refs": ["req-1"],
                                "outcome": "project",
                            }
                        ]
                    },
                    "provenance": {"producer": "hardening-harness"},
                },
                {
                    "contract_id": "high-level-solution",
                    "contract_version": 1,
                    "payload": {
                        "summary": "governed boundary",
                        "components": ["service"],
                        "constraints": [],
                    },
                    "provenance": {"producer": "hardening-harness"},
                    "relations": [
                        {"type": "addresses", "target_ref": "product-breakdown@1"}
                    ],
                },
            ]
        },
    )


class HardeningContextProvider:
    adapter_id = "slice01-hardening-context-fixture"

    def __init__(self, *, architecture: bool) -> None:
        self.architecture = architecture
        self.calls = 0

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        del request
        self.calls += 1
        candidates = (
            EvidenceCandidate(
                id="evidence-architecture-hardening",
                provider=definition.id,
                source="fixture://architecture-hardening",
                source_ref="fixture://architecture-hardening",
                knowledge_type="architecture",
                content="authoritative architecture",
                score=1.0,
                query_alignment_score=1.0,
                trust_level="trusted",
            ),
        ) if self.architecture else ()
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=candidates,
        )


def _resolver(
    tmp_path: Path, *, architecture: bool = False
) -> tuple[ContextResolver, HardeningContextProvider]:
    provider = HardeningContextProvider(architecture=architecture)
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    resolver = ContextResolver(
        providers={
            "slice01-hardening": ContextProviderDefinition(
                id="slice01-hardening",
                adapter=provider.adapter_id,
                capabilities=("discovery",),
            )
        },
        policy=replace(
            config.context_resolution,
            providers=("slice01-hardening",),
            max_evidence=8,
        ),
    )
    return resolver, provider


def _initial_block(
    tmp_path: Path,
) -> tuple[ConfiguredLifecycleRuntime, DeterministicFakeExecutor]:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    executor = DeterministicFakeExecutor(_valid_result())
    blocked = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="initial-block",
        executor=executor,
        binding_availability={"fake-design": True},
        context_resolver=_resolver(tmp_path, architecture=False)[0],
    )
    assert blocked.state is not None
    assert blocked.state.stage_instances[0].status == "blocked"
    assert blocked.state.pending_actions[0]["status"] == "open"
    assert executor.calls == 0
    return runtime, executor


def test_insufficient_human_input_never_records_false_block_resolved_ready(
    tmp_path: Path,
) -> None:
    runtime, executor = _initial_block(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    need = next(item for item in state.context_need_refs if item["status"] == "unresolved")

    runtime.record_human_input(
        demand_id=_demand().id,
        run_id="insufficient-human",
        context_need_id=str(need["id"]),
        content="non-empty but insufficient",
        source_ref="human://architect",
        provenance={
            "actor": "architect",
            "knowledge_type": "architecture",
            "relevance_score": 1.0,
            "alignment_score": 0.0,
            "trust_level": "trusted",
        },
    )
    event_count_before_resume = len(repository.events.read_all())

    continued = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="insufficient-human",
        executor=executor,
        binding_availability={"fake-design": True},
        context_resolver=_resolver(tmp_path, architecture=False)[0],
    )

    assert continued.state is not None
    assert continued.state.context_need_refs[0]["status"] == "unresolved"
    assert continued.state.pending_actions[0]["status"] == "open"
    assert continued.state.stage_instances[0].status == "blocked"
    assert executor.calls == 0
    resume_events = repository.events.read_all()[event_count_before_resume:]
    assert not any(event.type == "stage.ready" for event in resume_events)
    assert not any(
        event.type == "stage.ready"
        and event.payload.get("reason") == "block_resolved"
        for event in resume_events
    )


def test_sufficient_human_input_orders_satisfaction_before_stage_ready_and_execution(
    tmp_path: Path,
) -> None:
    runtime, executor = _initial_block(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    need = next(item for item in state.context_need_refs if item["status"] == "unresolved")

    recorded = runtime.record_human_input(
        demand_id=_demand().id,
        run_id="sufficient-human",
        context_need_id=str(need["id"]),
        content="reviewed factual architecture",
        source_ref="human://architect",
        provenance={
            "actor": "architect",
            "knowledge_type": "architecture",
            "relevance_score": 1.0,
            "alignment_score": 1.0,
            "trust_level": "reviewed",
        },
    )
    human_id = str(recorded.human_input_refs[-1]["id"])
    event_count_before_resume = len(repository.events.read_all())

    continued = runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="sufficient-human",
        executor=executor,
        binding_availability={"fake-design": True},
        context_resolver=_resolver(tmp_path, architecture=False)[0],
    )

    assert continued.state is not None
    assert continued.state.pending_actions[0]["status"] == "resolved"
    assert continued.state.pending_actions[0]["resolved_by"] == human_id
    assert executor.calls == 1

    resume_events = repository.events.read_all()[event_count_before_resume:]
    types = [event.type for event in resume_events]
    status_index = types.index("context.need.status.updated")
    resolved_index = types.index("pending.action.resolved")
    ready_index = types.index("stage.ready")
    execution_index = types.index("execution.recorded")
    assert status_index < resolved_index < ready_index < execution_index

    ready = resume_events[ready_index]
    assert ready.payload.get("reason") == "block_resolved"
    assert ready.causation_id == human_id


def test_context_need_preserves_canonical_minimum_alignment(tmp_path: Path) -> None:
    need = ContextNeed(
        id="need-architecture",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        kind="architecture",
        requirement="required",
    )
    resolver = _resolver(tmp_path, architecture=False)[0]
    requirement = resolver.evidence_requirement(need.resolution_requirement())
    assert requirement.minimum_relevant == 1
    assert requirement.target == 1
    assert requirement.priority == 100
    assert requirement.min_alignment_score == pytest.approx(0.45)
    misaligned = EvidenceCandidate(
        id="misaligned",
        provider="fixture",
        source="fixture://misaligned",
        source_ref="fixture://misaligned",
        knowledge_type="architecture",
        content="relevant-looking but unaligned",
        score=1.0,
        query_alignment_score=0.0,
        trust_level="trusted",
    )
    aligned = replace(misaligned, id="aligned", query_alignment_score=1.0)

    assert not ConfiguredLifecycleRuntime._satisfies(resolver, need, (misaligned,))
    assert ConfiguredLifecycleRuntime._satisfies(resolver, need, (aligned,))

    optional = replace(need, id="need-optional", requirement="optional")
    optional_requirement = resolver.evidence_requirement(
        optional.resolution_requirement(scope_ref="scope-a")
    )
    assert optional_requirement.minimum_relevant == 1
    assert optional_requirement.target == 1
    assert optional_requirement.priority == 0
    assert optional_requirement.min_alignment_score == pytest.approx(0.45)
    assert optional.resolution_requirement(scope_ref="scope-a").scope_ref == "scope-a"


def test_execution_context_envelope_v4_keeps_strict_contract_shapes() -> None:
    catalog = _catalog()
    stage = catalog.lifecycle.stage(catalog.lifecycle.entry_stage)
    role = catalog.role(stage.role_profile_ref)
    envelope = ExecutionContextEnvelope.create(
        execution_id="execution",
        demand_id="demand",
        lifecycle_instance_id="lifecycle",
        stage_instance_id="stage",
        run_id="run",
        base_state_version=1,
        base_state_checksum="sha256:state",
        objective="configured",
        capability_grants=("artifact-authoring",),
        source_artifact_refs=("source",),
        role_profile_ref=role.id,
        role_profile_version=role.version,
        input_artifact_refs=("source",),
        required_input_contract_refs=("requirement-gathering@1",),
        context_view_ref="context-view",
        context_view_checksum="sha256:context-view",
        effective_discovery=role.default_discovery,
        expected_artifact_contracts=(
            catalog.contract("product-breakdown@1"),
            catalog.contract("high-level-solution@1"),
        ),
        completion_criteria=("configured outputs proposed",),
        provenance={"policy_ref": stage.execution_policy_ref},
    )
    canonical = to_canonical_execution_context_envelope(envelope)
    assert canonical["schema_version"] == 4
    validate_canonical_contract(
        "execution-context-envelope.schema.json", canonical, version=4
    )

    malformed_contract = deepcopy(canonical)
    malformed_contract["expected_artifact_contracts"] = [{"banana": True}]
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "execution-context-envelope.schema.json",
            malformed_contract,
            version=4,
        )

    malformed_input_ref = deepcopy(canonical)
    malformed_input_ref["required_input_contract_refs"] = ["banana"]
    with pytest.raises(ValidationError):
        validate_canonical_contract(
            "execution-context-envelope.schema.json",
            malformed_input_ref,
            version=4,
        )
