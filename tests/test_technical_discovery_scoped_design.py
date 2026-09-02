"""Golden Engineering Harness for Issue #43 / lifecycle Slice 03."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    EvidenceObservation,
    register_context_provider_adapter,
)
from agentsorch.contracts import Demand, ExecutionResult, stable_id
from agentsorch.lifecycle import (
    ArtifactCandidate,
    ExecutionContextEnvelope,
    ImplementationUnit,
    SourceArtifact,
    StageInstance,
    ValidationReport,
)
from agentsorch.lifecycle.canonical import (
    read_canonical_demand_state,
    to_canonical_demand_state,
    validate_canonical_contract,
)
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    LifecycleConfigurationCatalog,
)
from agentsorch.lifecycle.execution_attempts import ExecutionAttemptStore
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.state import StateConflictError


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"
EXECUTABLE = (
    "solution-definition",
    "functional-design",
    "technical-discovery",
    "implementation-design",
)
AVAILABILITY = {"fake-design": True, "governed-agent": False}


def _catalog() -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(
        PACK, executable_stage_refs=EXECUTABLE
    )


def _demand() -> Demand:
    return Demand(id="demand-slice03", goal="deliver governed checkout slices")


def _source(
    *,
    knowledge_types: tuple[str, ...] = ("requirements",),
    scope_refs: tuple[str, ...] = (),
    context_need_refs: tuple[str, ...] = (),
    identifier: str = "source-slice03",
) -> SourceArtifact:
    return SourceArtifact(
        id=identifier,
        type="requirement-gathering",
        contract_version=1,
        content={
            "requirements": [{"id": "req-1", "statement": "checkout is governed"}],
            "open_questions": [],
        },
        source=f"fixture://{identifier}",
        revision="r1",
        provenance={
            "origin": "slice03-harness",
            "knowledge_types": list(knowledge_types),
            **({"scope_refs": list(scope_refs)} if scope_refs else {}),
            **(
                {"context_need_refs": list(context_need_refs)}
                if context_need_refs
                else {}
            ),
        },
        media_type="text/plain",
        content_ref=f"source-store://{identifier}-r1",
    ).with_checksum()


def _solution_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="solution",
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
                                "outcome": "checkout",
                            }
                        ]
                    },
                    "provenance": {"producer": "slice03-harness"},
                },
                {
                    "contract_id": "high-level-solution",
                    "contract_version": 1,
                    "payload": {
                        "summary": "checkout boundaries",
                        "components": ["api", "web"],
                        "constraints": [],
                    },
                    "relations": [
                        {"type": "addresses", "target_ref": "product-breakdown@1"}
                    ],
                    "provenance": {"producer": "slice03-harness"},
                },
            ]
        },
    )


def _functional_result() -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary="functional",
        outputs={
            "artifacts": [
                {
                    "contract_id": "functional-specification",
                    "contract_version": 1,
                    "payload": {
                        "rules": [
                            {
                                "id": "rule-1",
                                "description": "checkout completes",
                                "requirement_refs": ["item-1"],
                            }
                        ],
                        "acceptance_criteria": ["observable"],
                    },
                    "provenance": {"producer": "slice03-harness"},
                },
                {
                    "contract_id": "bdd-specification",
                    "contract_version": 1,
                    "payload": {
                        "scenarios": [
                            {
                                "id": "scenario-1",
                                "rule_ref": "rule-1",
                                "given": "a cart",
                                "when": "checkout runs",
                                "then": "an order exists",
                            }
                        ]
                    },
                    "provenance": {"producer": "slice03-harness"},
                },
            ]
        },
    )


def _technical_result(
    *,
    units: list[dict[str, object]] | None = None,
    valid_shape: bool = True,
    malicious_outcome: str | None = None,
) -> ExecutionResult:
    payload: dict[str, object]
    if valid_shape:
        payload = {
            "implementation_units": units
            if units is not None
            else [
                {"id": "A", "scope": "checkout API", "depends_on": []},
                {"id": "B", "scope": "checkout web UI", "depends_on": ["A"]},
            ],
            "risks": [],
        }
    else:
        payload = {"implementation_units": [], "risks": []}
    outputs: dict[str, object] = {
        "artifacts": [
            {
                "contract_id": "technical-discovery",
                "contract_version": 1,
                "payload": payload,
                "provenance": {"producer": "slice03-harness"},
            }
        ]
    }
    if malicious_outcome is not None:
        outputs["stage_outcome"] = malicious_outcome
    return ExecutionResult(status="succeeded", summary="technical discovery", outputs=outputs)


def _iuc_result(unit_ref: str) -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary=f"IUC {unit_ref}",
        outputs={
            "artifacts": [
                {
                    "contract_id": "implementation-unit-context",
                    "contract_version": 1,
                    "payload": {
                        "unit_ref": unit_ref,
                        "change_targets": [f"component/{unit_ref.lower()}"],
                        "constraints": [],
                        "validation_refs": ["scenario-1"],
                    },
                    "relations": [
                        {"type": "scoped-to", "target_ref": unit_ref}
                    ],
                    "provenance": {"producer": "slice03-harness", "scope_ref": unit_ref},
                }
            ]
        },
    )


def _gap_result(gap_type: str, evidence_ref: str) -> ExecutionResult:
    return ExecutionResult(
        status="succeeded",
        summary=gap_type,
        outputs={
            "gap_candidates": [
                {
                    "type": gap_type,
                    "evidence_refs": [evidence_ref],
                    "affected_scope_refs": [],
                    "provenance": {"producer": "slice03-harness"},
                }
            ]
        },
    )


class Slice03Provider:
    adapter_id = "slice03-context-fixture"

    def __init__(
        self,
        *,
        unresolved: frozenset[str] = frozenset(),
        evidence_scope_ref: str = "",
    ) -> None:
        self.calls = 0
        self.requests: list[ContextResolutionRequest] = []
        self.unresolved = unresolved
        self.evidence_scope_ref = evidence_scope_ref

    def resolve(
        self, definition: ContextProviderDefinition, request: ContextResolutionRequest
    ) -> ContextProviderResult:
        self.calls += 1
        self.requests.append(request)
        candidates = tuple(
            EvidenceCandidate(
                id=f"evidence-{kind}-{self.calls}",
                provider=definition.id,
                source=f"fixture://{kind}",
                source_ref=f"fixture://{kind}",
                knowledge_type=kind,
                content=f"governed {kind} evidence",
                score=1.0,
                query_alignment_score=1.0,
                trust_level="trusted",
                observations=tuple(
                    EvidenceObservation(
                        category="identifier",
                        subtype="content_identifier",
                        value=value,
                        source_ref=f"fixture://{kind}",
                    )
                    for value in request.query.exact_terms
                ),
                metadata=(
                    {"scope_ref": self.evidence_scope_ref}
                    if self.evidence_scope_ref
                    else {}
                ),
            )
            for kind in request.knowledge_types
            if kind not in self.unresolved
        )
        return ContextProviderResult(
            provider=definition.id, status="success", candidates=candidates
        )


def _resolver(
    tmp_path: Path,
    *,
    unresolved: frozenset[str] = frozenset(),
    provider_id: str = "p",
    evidence_scope_ref: str = "",
) -> tuple[ContextResolver, Slice03Provider]:
    provider = Slice03Provider(
        unresolved=unresolved, evidence_scope_ref=evidence_scope_ref
    )
    register_context_provider_adapter(provider, replace=True)
    config = load_config(tmp_path, include_global=False)
    return (
        ContextResolver(
            providers={
                provider_id: ContextProviderDefinition(
                    id=provider_id,
                    adapter=provider.adapter_id,
                    capabilities=(
                        "discovery",
                        "targeted",
                        "requirements",
                        "architecture",
                        "domain-rules",
                        "source",
                        "dependencies",
                        "contracts",
                        "tests",
                    ),
                )
            },
            policy=replace(config.context_resolution, providers=(provider_id,)),
        ),
        provider,
    )


@dataclass
class SequenceExecutor:
    results: list[ExecutionResult]
    calls: int = 0
    envelopes: list[ExecutionContextEnvelope] = field(default_factory=list)

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        self.envelopes.append(envelope)
        index = self.calls
        self.calls += 1
        if index >= len(self.results):
            raise AssertionError("executor called past the configured Slice 03 sequence")
        return self.results[index]


def _advance(
    runtime: ConfiguredLifecycleRuntime,
    resolver: ContextResolver,
    executor: SequenceExecutor,
    run_id: str,
    source: SourceArtifact | tuple[SourceArtifact, ...] | None = None,
):
    sources = source if isinstance(source, tuple) else (source or _source(),)
    return runtime.advance(
        demand=_demand(),
        sources=sources,
        run_id=run_id,
        executor=executor,
        binding_availability=AVAILABILITY,
        context_resolver=resolver,
    )


def _through_functional(
    tmp_path: Path, later: list[ExecutionResult]
) -> tuple[
    ConfiguredLifecycleRuntime, ContextResolver, Slice03Provider, SequenceExecutor
]:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    resolver, provider = _resolver(tmp_path)
    executor = SequenceExecutor([_solution_result(), _functional_result(), *later])
    _advance(runtime, resolver, executor, "run-solution")
    result = _advance(runtime, resolver, executor, "run-functional")
    assert result.state is not None
    assert result.state.current_applicable_stage_instance(
        "technical-discovery", ""
    ).status == "ready"
    return runtime, resolver, provider, executor


def _through_technical(
    tmp_path: Path, later: list[ExecutionResult] | None = None
) -> tuple[
    ConfiguredLifecycleRuntime, ContextResolver, Slice03Provider, SequenceExecutor
]:
    runtime, resolver, provider, executor = _through_functional(
        tmp_path, [_technical_result(), *(later or [])]
    )
    result = _advance(runtime, resolver, executor, "run-technical")
    assert result.state is not None
    assert {unit.id for unit in result.state.current_applicable_implementation_units()} == {
        "A",
        "B",
    }
    return runtime, resolver, provider, executor


def _unit_for_set(
    state,
    *,
    unit_id: str,
    set_ref: str,
    scope: str,
    depends_on: tuple[str, ...] = (),
) -> ImplementationUnit:
    governing = state.current_applicable_implementation_units()[0]
    return ImplementationUnit.create(
        id=unit_id,
        demand_ref=state.demand_id,
        scope=scope,
        depends_on=depends_on,
        technical_discovery_ref=governing.technical_discovery_ref,
        set_ref=set_ref,
        provenance={
            "derived_from_artifact_ref": governing.technical_discovery_ref,
            "producer_stage_instance_ref": governing.provenance[
                "producer_stage_instance_ref"
            ],
            "governed_candidate_checksum": f"candidate-{unit_id}-{set_ref}",
        },
    )


def _append_identified_unit(
    repository: DemandRepository,
    state,
    unit: ImplementationUnit,
    *,
    run_id: str,
):
    producer = str(unit.provenance["producer_stage_instance_ref"])
    return repository.append(
        event_type="implementation-unit.identified",
        payload={"implementation_unit": unit.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=producer,
        causation_id=unit.technical_discovery_ref,
        correlation_id=unit.set_ref,
    )


def test_01_td_happy_canonicalizes_a_b_then_fans_out(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(tmp_path, [_technical_result()])
    result = _advance(runtime, resolver, executor, "run-technical")
    assert result.state is not None
    units = result.state.current_applicable_implementation_units()
    assert [(item.id, item.depends_on) for item in units] == [("A", ()), ("B", ("A",))]
    scoped = result.state.current_applicable_stage_instances("implementation-design")
    assert [(item.scope_ref, item.status) for item in scoped] == [("A", "ready"), ("B", "ready")]


def test_02_invalid_td_has_no_units_or_fanout(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_technical_result(valid_shape=False)]
    )
    result = _advance(runtime, resolver, executor, "run-invalid-technical")
    assert result.state is not None
    assert result.state.implementation_units == ()
    assert result.state.current_applicable_stage_instances("implementation-design") == ()


@pytest.mark.parametrize(
    ("units", "reason"),
    [
        (
            [
                {"id": "A", "scope": "api", "depends_on": []},
                {"id": "A", "scope": "web", "depends_on": []},
            ],
            "implementation_unit_id_duplicate:A",
        ),
        (
            [{"id": "A", "scope": "api", "depends_on": ["missing"]}],
            "implementation_unit_dependency_unknown:A:missing",
        ),
    ],
)
def test_03_04_invalid_candidate_identity_or_relationship_never_canonicalizes(
    tmp_path: Path, units: list[dict[str, object]], reason: str
) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_technical_result(units=units)]
    )
    result = _advance(runtime, resolver, executor, "run-invalid-candidates")
    assert result.state is not None
    assert result.state.implementation_units == ()
    assert any(reason in evaluation.reasons for evaluation in result.state.gate_evaluations)


def test_tc_01_frozen_technical_discovery_v1_payload_remains_schema_valid() -> None:
    contract = _catalog().contract("technical-discovery@1")
    candidate = ArtifactCandidate.create(
        execution_id="execution-td-v1-compat",
        contract=contract,
        stage_instance_id="stage-td-v1-compat",
        payload={
            "implementation_units": [
                {"id": "", "scope": "", "depends_on": ["", ""]}
            ],
            "risks": [],
        },
        provenance={"producer": "td-v1-compat"},
    )
    assert ValidationReport.for_candidate(candidate, contract).valid


@pytest.mark.parametrize(
    ("units", "reason"),
    [
        (
            [{"id": "", "scope": "api", "depends_on": []}],
            "implementation_unit_id_missing",
        ),
        (
            [{"id": "A", "scope": "api", "depends_on": ["B", "B"]}],
            "implementation_unit_dependencies_duplicate:A",
        ),
    ],
)
def test_tc_02_03_schema_compatible_candidates_fail_governance_without_fanout(
    tmp_path: Path,
    units: list[dict[str, object]],
    reason: str,
) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_technical_result(units=units)]
    )
    result = _advance(runtime, resolver, executor, "run-td-v1-candidate-invalid")
    assert result.state is not None
    technical = result.state.current_applicable_stage_instance(
        "technical-discovery", ""
    )
    artifact_ref = result.state.current_applicable_artifact_refs(
        technical.id, "technical-discovery@1"
    )
    assert len(artifact_ref) == 1 and artifact_ref[0]["status"] == "validated"
    assert any(
        reason in evaluation.reasons
        for evaluation in result.state.gate_evaluations
        if evaluation.stage_instance_id == technical.id
    )
    assert result.state.implementation_units == ()
    assert result.state.current_applicable_stage_instances("implementation-design") == ()


@pytest.mark.parametrize(
    "unit",
    [
        {"id": "A", "scope": "api", "repository_ref": "repo://api", "depends_on": []},
        {"id": "A", "scope": "api", "depends_on": []},
    ],
)
def test_tc_04_05_repository_ref_present_or_absent_is_governable(
    tmp_path: Path, unit: dict[str, object]
) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_technical_result(units=[unit])]
    )
    result = _advance(runtime, resolver, executor, "run-td-v1-repository-optional")
    assert result.state is not None
    canonical = result.state.current_applicable_implementation_units()
    assert len(canonical) == 1
    assert canonical[0].repository_ref == unit.get("repository_ref")


def test_05_repository_is_optional_and_unit_checksum_is_deterministic() -> None:
    unit = ImplementationUnit.create(
        id="A",
        demand_ref="d",
        scope="api",
        depends_on=(),
        technical_discovery_ref="td",
        set_ref="set",
        provenance={"source": "test"},
    )
    assert unit.repository_ref is None
    assert unit.checksum_is_valid()
    assert ImplementationUnit.from_mapping(unit.to_mapping()) == unit


@pytest.mark.parametrize(
    "arguments",
    [
        {"id": "", "scope": "api", "provenance": {"source": "test"}},
        {"id": "A", "scope": "", "provenance": {"source": "test"}},
        {"id": "A", "scope": "api", "provenance": {}},
        {
            "id": "A",
            "scope": "api",
            "depends_on": ("B", "B"),
            "provenance": {"source": "test"},
        },
        {
            "id": "A",
            "scope": "api",
            "depends_on": ("A",),
            "provenance": {"source": "test"},
        },
    ],
)
def test_05_invalid_unit_identity_relationship_or_provenance_fails_closed(
    arguments: dict[str, object],
) -> None:
    values: dict[str, object] = {
        "id": "A",
        "demand_ref": "d",
        "scope": "api",
        "depends_on": (),
        "technical_discovery_ref": "td",
        "set_ref": "set",
        "provenance": {"source": "test"},
        **arguments,
    }
    with pytest.raises(ValueError):
        ImplementationUnit.create(**values)  # type: ignore[arg-type]


def test_05_repository_hint_is_semantic_query_input_not_unit_identity(
    tmp_path: Path,
) -> None:
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    unit = ImplementationUnit.create(
        id="opaque-unit-id",
        demand_ref="d",
        scope="checkout API",
        depends_on=(),
        technical_discovery_ref="td",
        set_ref="set",
        provenance={"source": "test"},
        repository_ref="org/checkout-api",
    )
    assert runtime._scope_query_inputs(unit) == ("checkout API", "org/checkout-api")
    assert "opaque-unit-id" not in runtime._scope_query_inputs(unit)


def test_06_depends_on_does_not_schedule_or_block_fanout(tmp_path: Path) -> None:
    _, _, _, executor = _through_technical(tmp_path, [_iuc_result("A")])
    assert executor.calls == 3
    state = DemandRepository(tmp_path, _demand().id).current()
    assert state.current_applicable_stage_instance("implementation-design", "A").status == "ready"
    assert state.current_applicable_stage_instance("implementation-design", "B").status == "ready"


def test_07_unresolved_scoped_context_prevents_executor_call(tmp_path: Path) -> None:
    runtime, _, _, executor = _through_technical(tmp_path, [_iuc_result("A")])
    resolver, provider = _resolver(tmp_path, unresolved=frozenset({"source"}))
    before = executor.calls
    result = _advance(runtime, resolver, executor, "run-a-unresolved")
    assert result.state is not None
    assert executor.calls == before
    assert provider.calls >= 1
    stage = result.state.current_applicable_stage_instance("implementation-design", "A")
    assert stage.status == "blocked"
    repository = DemandRepository(tmp_path, _demand().id)
    assert ExecutionAttemptStore(repository.directory).attempts_for_stage(stage.id) == ()


def test_scoped_implementation_unit_reuse_does_not_satisfy_context_need(
    tmp_path: Path,
) -> None:
    runtime, resolver, provider, executor = _through_technical(tmp_path, [_iuc_result("A")])
    before = provider.calls
    result = _advance(runtime, resolver, executor, "run-a")
    assert result.state is not None
    assert provider.calls - before == 4
    scoped_needs = tuple(
        item
        for item in result.state.context_need_refs
        if item.get("stage_instance_id")
        == result.state.current_applicable_stage_instance(
            "implementation-design", "A"
        ).id
    )
    assert {item["status"] for item in scoped_needs} == {"satisfied"}
    assert all(
        all(str(ref).startswith("evidence-") for ref in item["evidence_refs"])
        for item in scoped_needs
    )


def test_08_approved_governed_scoped_knowledge_uses_zero_provider_calls(
    tmp_path: Path,
) -> None:
    sources = tuple(
        _source(
            knowledge_types=(kind,),
            scope_refs=("A",),
            identifier=f"source-{kind}",
        )
        for kind in (
            "requirements",
            "architecture",
            "domain-rules",
            "source",
            "dependencies",
            "contracts",
            "tests",
        )
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    resolver, provider = _resolver(tmp_path)
    executor = SequenceExecutor(
        [_solution_result(), _functional_result(), _technical_result(), _iuc_result("A")]
    )
    _advance(runtime, resolver, executor, "run-solution", sources)
    _advance(runtime, resolver, executor, "run-functional", sources)
    technical = _advance(runtime, resolver, executor, "run-technical", sources)
    assert technical.state is not None
    stage = technical.state.current_applicable_stage_instance(
        "implementation-design", "A"
    )
    bound_sources = tuple(
        _source(
            knowledge_types=(kind,),
            scope_refs=("A",),
            context_need_refs=(
                stable_id("context-need", {"stage": stage.id, "kind": kind}),
            ),
            identifier=f"bound-source-{kind}",
        )
        for kind in ("source", "dependencies", "contracts", "tests")
    )
    before = provider.calls
    result = _advance(runtime, resolver, executor, "run-a", bound_sources)
    assert result.state is not None
    assert provider.calls == before
    view = next(
        item
        for item in result.state.context_view_refs
        if item.get("scope_ref") == "A"
    )
    assert view["reusable_evidence_refs"]

def test_scoped_source_without_explicit_need_binding_does_not_grant_grounding(
    tmp_path: Path,
) -> None:
    runtime, _, _, executor = _through_technical(tmp_path, [_iuc_result("A")])
    resolver, provider = _resolver(
        tmp_path,
        unresolved=frozenset({"source", "dependencies", "contracts", "tests"}),
    )
    sources = tuple(
        _source(
            knowledge_types=(kind,),
            scope_refs=("A",),
            identifier=f"unbound-source-{kind}",
        )
        for kind in ("source", "dependencies", "contracts", "tests")
    )

    before = executor.calls
    result = _advance(runtime, resolver, executor, "run-a-unbound-reuse", sources)

    assert result.state is not None
    assert provider.calls >= 1
    assert executor.calls == before
    stage = result.state.current_applicable_stage_instance(
        "implementation-design", "A"
    )
    assert stage.status == "blocked"
    scoped_needs = tuple(
        item
        for item in result.state.context_need_refs
        if item.get("stage_instance_id") == stage.id
    )
    assert scoped_needs
    assert {item["status"] for item in scoped_needs} == {"unresolved"}



def test_10_provider_identity_does_not_change_lifecycle_semantics(tmp_path: Path) -> None:
    semantics: list[tuple[object, ...]] = []
    for provider_id in ("provider-a", "provider-b"):
        workspace = tmp_path / provider_id
        runtime = ConfiguredLifecycleRuntime(workspace, _catalog())
        resolver, _ = _resolver(workspace, provider_id=provider_id)
        executor = SequenceExecutor(
            [
                _solution_result(),
                _functional_result(),
                _technical_result(),
                _iuc_result("A"),
            ]
        )
        for stage_name in ("solution", "functional", "technical", "a"):
            result = _advance(runtime, resolver, executor, f"run-{stage_name}")
        assert result.state is not None
        semantics.append(
            (
                tuple(
                    (item.id, item.scope, item.depends_on)
                    for item in result.state.current_applicable_implementation_units()
                ),
                tuple(
                    (item.stage_id, item.scope_ref, item.status)
                    for item in result.state.current_applicable_stage_instances()
                ),
                tuple(item.status for item in result.state.stage_outcomes),
                tuple(
                    sorted(
                        (
                            str(item["contract_id"]),
                            int(item["contract_version"]),
                            str(item["status"]),
                        )
                        for item in result.state.artifact_refs
                        if item["status"] == "approved"
                    )
                ),
            )
        )
    assert semantics[0] == semantics[1]


def test_11_12_gate_pass_precedes_canonicalization_and_fanout(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(tmp_path, [_technical_result()])
    result = _advance(runtime, resolver, executor, "run-order")
    assert result.state is not None
    events = DemandRepository(tmp_path, _demand().id).events.read_all()
    proposed = next(item.sequence for item in events if item.type == "artifact.proposed" and item.stage_instance_id == result.state.current_applicable_stage_instance("technical-discovery", "").id)
    validated = next(item.sequence for item in events if item.type == "artifact.validated" and item.sequence > proposed)
    gate = next(item.sequence for item in events if item.type == "gate.evaluated" and item.payload["gate_evaluation"]["gate_id"] == "technical-discovery-ready")
    approved = next(item.sequence for item in events if item.type == "artifact.approved" and item.sequence > gate)
    identified = tuple(
        item.sequence for item in events if item.type == "implementation-unit.identified"
    )
    activated = next(
        item.sequence
        for item in events
        if item.type == "implementation-unit-set.activated"
    )
    fanout = next(item.sequence for item in events if item.type == "stage.created" and item.payload.get("fan_out_set_ref"))
    assert proposed < validated < gate < approved < min(identified)
    assert max(identified) < activated < fanout


def test_ua_02_partial_first_set_replays_without_activation_or_fanout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, provider, executor = _through_functional(
        tmp_path, [_technical_result()]
    )
    original_append = DemandRepository.append
    identified_calls = 0

    def crash_after_first_identified(self, **kwargs):
        nonlocal identified_calls
        if kwargs.get("event_type") == "implementation-unit.identified":
            identified_calls += 1
            if identified_calls == 2:
                raise RuntimeError("simulated crash during unit materialization")
        return original_append(self, **kwargs)

    monkeypatch.setattr(DemandRepository, "append", crash_after_first_identified)
    with pytest.raises(RuntimeError, match="simulated crash"):
        _advance(runtime, resolver, executor, "run-first-set-partial")
    monkeypatch.setattr(DemandRepository, "append", original_append)

    repository = DemandRepository(tmp_path, _demand().id)
    effect_counts = (provider.calls, executor.calls, len(repository.events.read_all()))
    replayed = repository.replay()
    assert replayed.implementation_unit_set_ref == ""
    assert replayed.implementation_unit_set_members == ()
    assert len(replayed.implementation_units) == 1
    assert replayed.current_applicable_implementation_units() == ()
    assert replayed.current_applicable_stage_instances("implementation-design") == ()
    assert (provider.calls, executor.calls, len(repository.events.read_all())) == effect_counts

    stage = replayed.current_applicable_stage_instance("technical-discovery", "")
    definition = _catalog().lifecycle.stage(stage.stage_id)
    artifacts = runtime._current_stage_candidates(
        repository, replayed, stage.id, definition
    )
    unit_candidates, candidate_errors, relationship_errors = (
        runtime._derive_implementation_unit_candidates(stage, definition, artifacts)
    )
    activated = runtime._canonicalize_implementation_units(
        repository=repository,
        state=replayed,
        stage=stage,
        definition=definition,
        artifacts=artifacts,
        candidates=unit_candidates,
        candidate_errors=candidate_errors,
        relationship_errors=relationship_errors,
        run_id="run-first-set-complete",
        execution_id=str(replayed.execution_refs[-1]["id"]),
    )
    assert {item.id for item in activated.current_applicable_implementation_units()} == {
        "A",
        "B",
    }
    assert activated.current_applicable_stage_instances("implementation-design") == ()


def test_ua_01_03_04_05_partial_new_set_is_safe_and_activation_fails_closed(
    tmp_path: Path,
) -> None:
    _, _, provider, executor = _through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    s1 = repository.current()
    s1_ref = s1.implementation_unit_set_ref
    s2_ref = "implementation-unit-set_pending-s2"
    a_s2 = _unit_for_set(s1, unit_id="A", set_ref=s2_ref, scope="api-v2")
    partial = _append_identified_unit(
        repository, s1, a_s2, run_id="run-s2-identify-a"
    )
    assert partial.implementation_unit_set_ref == s1_ref
    assert {item.id for item in partial.current_applicable_implementation_units()} == {
        "A",
        "B",
    }
    assert len([item for item in partial.implementation_units if item["id"] == "A"]) == 2

    replay_effects = (provider.calls, executor.calls, len(repository.events.read_all()))
    replayed = repository.replay()
    assert replayed.implementation_unit_set_ref == s1_ref
    assert (provider.calls, executor.calls, len(repository.events.read_all())) == replay_effects

    producer = str(a_s2.provenance["producer_stage_instance_ref"])
    before_failed_activation = (
        replayed.checksum,
        replayed.state_version,
        len(repository.events.read_all()),
    )
    with pytest.raises(StateConflictError, match="incomplete or ambiguous"):
        repository.activate_implementation_unit_set(
            set_ref=s2_ref,
            members=("A", "B"),
            technical_discovery_ref=a_s2.technical_discovery_ref,
            producer_stage_instance_ref=producer,
            run_id="run-s2-activate-incomplete",
        )
    after_failed_activation = repository.current()
    assert (
        after_failed_activation.checksum,
        after_failed_activation.state_version,
        len(repository.events.read_all()),
    ) == before_failed_activation

    b_s2 = _unit_for_set(
        after_failed_activation,
        unit_id="B",
        set_ref=s2_ref,
        scope="web-v2",
        depends_on=("A",),
    )
    materialized = _append_identified_unit(
        repository, after_failed_activation, b_s2, run_id="run-s2-identify-b"
    )
    extra_before = (materialized.checksum, len(repository.events.read_all()))
    with pytest.raises(StateConflictError, match="incomplete or ambiguous"):
        repository.activate_implementation_unit_set(
            set_ref=s2_ref,
            members=("A",),
            technical_discovery_ref=a_s2.technical_discovery_ref,
            producer_stage_instance_ref=producer,
            run_id="run-s2-activate-omits-materialized-member",
        )
    assert (
        repository.current().checksum,
        len(repository.events.read_all()),
    ) == extra_before
    activated = repository.activate_implementation_unit_set(
        set_ref=s2_ref,
        members=("A", "B"),
        technical_discovery_ref=a_s2.technical_discovery_ref,
        producer_stage_instance_ref=producer,
        run_id="run-s2-activate",
    )
    assert materialized.implementation_unit_set_ref == s1_ref
    assert activated.implementation_unit_set_ref == s2_ref
    activation_events = len(
        [
            item
            for item in repository.events.read_all()
            if item.type == "implementation-unit-set.activated"
        ]
    )
    retried = repository.activate_implementation_unit_set(
        set_ref=s2_ref,
        members=("B", "A"),
        technical_discovery_ref=a_s2.technical_discovery_ref,
        producer_stage_instance_ref=producer,
        run_id="run-s2-activate-retry",
    )
    assert retried.to_mapping() == activated.to_mapping()
    assert len(
        [
            item
            for item in repository.events.read_all()
            if item.type == "implementation-unit-set.activated"
        ]
    ) == activation_events
    with pytest.raises(StateConflictError, match="members changed"):
        repository.activate_implementation_unit_set(
            set_ref=s2_ref,
            members=("A",),
            technical_discovery_ref=a_s2.technical_discovery_ref,
            producer_stage_instance_ref=producer,
            run_id="run-s2-activate-conflict",
        )


def test_13_14_fanout_is_exact_and_repeated_advance_is_idempotent(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    before = repository.current()
    scoped = before.current_applicable_stage_instances("implementation-design")
    assert [item.scope_ref for item in scoped] == ["A", "B"]
    events = repository.events.read_all()
    assert len([item for item in events if item.type == "implementation-unit.identified"]) == 2
    assert executor.calls == 3
    created_before = tuple(
        item.id
        for item in events
        if item.type == "stage.created" and item.payload.get("fan_out_set_ref")
    )
    retried = runtime._release_target_stages(
        repository=repository,
        state=before,
        target_ref="implementation-design",
        run_id="run-same-fanout-retry",
        causation_id=next(
            str(item.causation_id)
            for item in events
            if item.type == "stage.created" and item.payload.get("fan_out_set_ref")
        ),
    )
    created_after = tuple(
        item.id
        for item in repository.events.read_all()
        if item.type == "stage.created" and item.payload.get("fan_out_set_ref")
    )
    assert retried.to_mapping() == before.to_mapping()
    assert created_after == created_before
    assert executor.calls == 3
    del resolver


def test_15_16_scopes_have_isolated_needs_and_distinct_query_inputs(tmp_path: Path) -> None:
    runtime, resolver, provider, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    first = _advance(runtime, resolver, executor, "run-a")
    second = _advance(runtime, resolver, executor, "run-b")
    assert first.state is not None and second.state is not None
    views = [item for item in second.state.context_view_refs if item.get("stage_ref") == "implementation-design"]
    assert {item["scope_ref"] for item in views} == {"A", "B"}
    assert len({item["id"] for item in views}) == 2
    for view in views:
        scoped_needs = tuple(
            need
            for need in second.state.context_need_refs
            if need["id"] in view["context_need_refs"]
        )
        assert {str(need["stage_instance_id"]) for need in scoped_needs} == {
            view["stage_instance_ref"]
        }
        assert {int(str(need["schema_version"])) for need in scoped_needs} == {3}
        assert {
            str(need["semantics"]["scope"]["scope_ref"])
            for need in scoped_needs
        } == {view["scope_ref"]}
    query_terms = [request.query_terms for request in provider.requests]
    rendered = [" ".join(terms).lower() for terms in query_terms]
    assert any("api" in terms for terms in rendered)
    assert any("web" in terms for terms in rendered)
    assert not any(terms.strip() in {"a", "b"} for terms in rendered)


def test_15_evidence_exclusive_to_b_does_not_satisfy_a(tmp_path: Path) -> None:
    runtime, _, _, executor = _through_technical(tmp_path, [_iuc_result("A")])
    resolver, provider = _resolver(tmp_path, evidence_scope_ref="B")
    before = executor.calls
    result = _advance(runtime, resolver, executor, "run-a-with-b-evidence")
    assert result.state is not None
    assert provider.calls == 4
    assert executor.calls == before
    assert result.state.current_applicable_stage_instance(
        "implementation-design", "A"
    ).status == "blocked"


def test_17_iuc_a_b_approved_only_after_scoped_gate_pass(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    first = _advance(runtime, resolver, executor, "run-a")
    assert first.state is not None
    assert len(first.state.approved_artifact_ids) == 6
    assert first.state.current_applicable_stage_instance("implementation-design", "B").status == "ready"
    second = _advance(runtime, resolver, executor, "run-b")
    assert second.state is not None
    assert len(second.state.approved_artifact_ids) == 7


def test_18_wrong_unit_iuc_is_validated_but_not_approved(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_technical(tmp_path, [_iuc_result("B")])
    result = _advance(runtime, resolver, executor, "run-wrong-unit")
    assert result.state is not None
    stage = result.state.current_applicable_stage_instance("implementation-design", "A")
    artifact = result.state.current_applicable_artifact_refs(stage.id, "implementation-unit-context@1")
    assert len(artifact) == 1 and artifact[0]["status"] == "validated"
    assert stage.status == "ready"


def test_19_21_join_waits_for_all_then_releases_ready_implementation(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    first = _advance(runtime, resolver, executor, "run-a")
    assert first.state is not None
    assert first.state.current_applicable_stage_instances("implementation") == ()
    second = _advance(runtime, resolver, executor, "run-b")
    assert second.state is not None
    downstream = second.state.current_applicable_stage_instances("implementation")
    assert [(item.scope_ref, item.status) for item in downstream] == [("A", "ready"), ("B", "ready")]


def test_20_superseded_historical_pass_does_not_satisfy_current_join(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    passed = _advance(runtime, resolver, executor, "run-a")
    assert passed.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    prior = passed.state.current_applicable_stage_instance("implementation-design", "A")
    replacement = StageInstance.create(
        passed.state.lifecycle_instance,
        prior.stage_id,
        visit=2,
        scope_ref="A",
        supersedes_stage_instance_ref=prior.id,
        schema_version=2,
    )
    replaced = repository.append(
        event_type="stage.created",
        payload={
            "stage_instance": replacement.to_mapping(),
            "fan_out_set_ref": passed.state.implementation_unit_set_ref,
        },
        run_id="run-revisit-a",
        lifecycle_instance_id=passed.state.lifecycle_instance.id,
        stage_instance_id=replacement.id,
        causation_id=passed.state.implementation_unit_set_ref,
        correlation_id=passed.state.implementation_unit_set_ref,
        expected_state_version=passed.state.state_version,
        expected_event_sequence=passed.state.event_sequence,
    )
    replaced = repository.append(
        event_type="stage.blocked",
        payload={"stage_instance_id": replacement.id, "reason": "test-current-block"},
        run_id="run-revisit-a",
        lifecycle_instance_id=replaced.lifecycle_instance.id,
        stage_instance_id=replacement.id,
    )
    # A is now the current blocked occurrence; the historical completed A is irrelevant.
    assert replaced.current_applicable_stage_instance(
        "implementation-design", "A"
    ).id == replacement.id
    assert not runtime._current_join_satisfied(
        repository, replaced, _catalog().lifecycle.stage("implementation-design")
    )


def test_zs_01_removed_scope_stays_historical_but_never_runs_or_joins(
    tmp_path: Path,
) -> None:
    runtime, resolver, provider, executor = _through_technical(
        tmp_path,
        [
            _gap_result("functional_gap", "evidence-source-6"),
            _functional_result(),
            _technical_result(
                units=[{"id": "A", "scope": "api-v2", "depends_on": []}]
            ),
            _iuc_result("A"),
        ],
    )
    repository = DemandRepository(tmp_path, _demand().id)
    s1 = repository.current()
    s1_ref = s1.implementation_unit_set_ref
    old_b = s1.current_applicable_stage_instance("implementation-design", "B")

    _advance(runtime, resolver, executor, "run-a-gap")
    _advance(runtime, resolver, executor, "run-functional-revisit")
    revisited = _advance(runtime, resolver, executor, "run-technical-s2-a")
    assert revisited.state is not None
    s2 = revisited.state
    assert s2.implementation_unit_set_ref != s1_ref
    assert {item.id for item in s2.current_applicable_implementation_units()} == {"A"}
    assert s2.stage(old_b.id) == old_b
    applicable = runtime.current_applicable_stage_instances_for_execution(
        repository, s2, "implementation-design"
    )
    assert [(item.scope_ref, item.visit) for item in applicable] == [("A", 2)]
    assert not runtime.is_stage_instance_applicable(
        repository,
        s2,
        old_b,
        _catalog().lifecycle.stage("implementation-design"),
    )

    b_gate_count = len(
        [item for item in s2.gate_evaluations if item.stage_instance_id == old_b.id]
    )
    before_execution = executor.calls
    before_provider_requests = len(provider.requests)
    completed = _advance(runtime, resolver, executor, "run-design-a-s2")
    assert completed.state is not None
    assert executor.calls == before_execution + 1
    assert all(
        envelope.stage_instance_id != old_b.id
        for envelope in executor.envelopes[before_execution:]
    )
    assert len(
        [
            item
            for item in completed.state.gate_evaluations
            if item.stage_instance_id == old_b.id
        ]
    ) == b_gate_count
    assert not any(
        item.get("stage_instance_id") == old_b.id
        and item.get("contract_id") == "implementation-unit-context"
        for item in completed.state.artifact_refs
    )
    downstream = runtime.current_applicable_stage_instances_for_execution(
        repository, completed.state, "implementation"
    )
    assert [item.scope_ref for item in downstream] == ["A"]
    new_queries = (
        " ".join(request.query_terms).lower()
        for request in provider.requests[before_provider_requests:]
    )
    assert all("web" not in query for query in new_queries)


def test_zs_02_new_set_supersedes_retained_scope_and_waits_for_added_scope(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path,
        [
            _technical_result(
                units=[{"id": "A", "scope": "api-v1", "depends_on": []}]
            ),
            _iuc_result("A"),
            _functional_result(),
            _technical_result(
                units=[
                    {"id": "A", "scope": "api-v2", "depends_on": []},
                    {"id": "C", "scope": "worker", "depends_on": ["A"]},
                ]
            ),
            _iuc_result("A"),
            _iuc_result("C"),
        ],
    )
    _advance(runtime, resolver, executor, "run-technical-s1-a")
    first_join = _advance(runtime, resolver, executor, "run-design-s1-a")
    assert first_join.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    old_a = first_join.state.current_applicable_stage_instance(
        "implementation-design", "A"
    )
    s1_ref = first_join.state.implementation_unit_set_ref
    revisiting = runtime._release_target_stages(
        repository=repository,
        state=first_join.state,
        target_ref="functional-design",
        run_id="run-force-governed-revisit",
        causation_id="review-revisit-cause",
    )
    assert revisiting.current_applicable_stage_instance(
        "functional-design", ""
    ).visit == 2
    _advance(runtime, resolver, executor, "run-functional-s2")
    discovered = _advance(runtime, resolver, executor, "run-technical-s2-a-c")
    assert discovered.state is not None
    assert discovered.state.implementation_unit_set_ref != s1_ref
    current = runtime.current_applicable_stage_instances_for_execution(
        repository, discovered.state, "implementation-design"
    )
    assert [(item.scope_ref, item.visit) for item in current] == [("A", 2), ("C", 1)]
    current_a = next(item for item in current if item.scope_ref == "A")
    assert current_a.supersedes_stage_instance_ref == old_a.id
    assert discovered.state.stage(old_a.id).status == "completed"

    after_a = _advance(runtime, resolver, executor, "run-design-s2-a")
    assert after_a.state is not None
    assert runtime.current_applicable_stage_instances_for_execution(
        repository, after_a.state, "implementation"
    ) == ()
    after_c = _advance(runtime, resolver, executor, "run-design-s2-c")
    assert after_c.state is not None
    assert [
        item.scope_ref
        for item in runtime.current_applicable_stage_instances_for_execution(
            repository, after_c.state, "implementation"
        )
    ] == ["A", "C"]


def test_zs_04_removed_scope_pass_and_artifact_cannot_authorize_new_set(
    tmp_path: Path,
) -> None:
    runtime, resolver, provider, executor = _through_technical(
        tmp_path, [_iuc_result("A")]
    )
    passed_a = _advance(runtime, resolver, executor, "run-s1-design-a")
    assert passed_a.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    old_a = passed_a.state.current_applicable_stage_instance(
        "implementation-design", "A"
    )
    assert old_a.status == "completed"
    assert any(
        item.stage_instance_id == old_a.id
        and item.gate_id == "implementation-unit-ready"
        and item.outcome == "PASS"
        for item in passed_a.state.gate_evaluations
    )
    assert any(
        item.get("stage_instance_id") == old_a.id
        and item.get("contract_id") == "implementation-unit-context"
        and item.get("status") == "approved"
        for item in passed_a.state.artifact_refs
    )

    executor.results.extend(
        [
            _gap_result(
                "functional_gap", f"evidence-source-{provider.calls + 1}"
            ),
            _functional_result(),
            _technical_result(
                units=[{"id": "B", "scope": "web-v2", "depends_on": []}]
            ),
            _iuc_result("B"),
        ]
    )

    _advance(runtime, resolver, executor, "run-s1-design-b-gap")
    _advance(runtime, resolver, executor, "run-functional-after-b-gap")
    discovered = _advance(runtime, resolver, executor, "run-technical-s2-b")
    assert discovered.state is not None
    assert not runtime.is_stage_instance_applicable(
        repository,
        discovered.state,
        old_a,
        _catalog().lifecycle.stage("implementation-design"),
    )
    assert [
        item.scope_ref
        for item in runtime.current_applicable_stage_instances_for_execution(
            repository, discovered.state, "implementation-design"
        )
    ] == ["B"]
    completed = _advance(runtime, resolver, executor, "run-s2-design-b")
    assert completed.state is not None
    assert [
        item.scope_ref
        for item in runtime.current_applicable_stage_instances_for_execution(
            repository, completed.state, "implementation"
        )
    ] == ["B"]


def test_22_downstream_release_and_replay_are_idempotent(tmp_path: Path) -> None:
    runtime, resolver, provider, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    _advance(runtime, resolver, executor, "run-a")
    result = _advance(runtime, resolver, executor, "run-b")
    assert result.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    before = (repository.current().checksum, len(repository.events.read_all()), provider.calls, executor.calls)
    replayed = repository.replay()
    assert (replayed.checksum, len(repository.events.read_all()), provider.calls, executor.calls) == before


def test_22_repeated_advance_after_join_adds_no_release_or_execution(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    _advance(runtime, resolver, executor, "run-a")
    completed = _advance(runtime, resolver, executor, "run-b")
    assert completed.state is not None
    repository = DemandRepository(tmp_path, _demand().id)
    before = (len(repository.events.read_all()), executor.calls)
    repeated = _advance(runtime, resolver, executor, "run-b")
    assert repeated.state is not None
    assert (len(repository.events.read_all()), executor.calls) == before
    assert len(repeated.state.current_applicable_stage_instances("implementation")) == 2


@pytest.mark.parametrize(
    ("gap_type", "evidence_ref", "target"),
    [
        ("functional_gap", "evidence-dependencies-5", "functional-design"),
        ("architecture_gap", "evidence-architecture-3", "solution-definition"),
    ],
)
def test_23_24_td_governed_gap_has_zero_units_and_unscoped_transition(
    tmp_path: Path, gap_type: str, evidence_ref: str, target: str
) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_gap_result(gap_type, evidence_ref)]
    )
    result = _advance(runtime, resolver, executor, f"run-td-{gap_type}")
    assert result.state is not None
    assert result.state.implementation_units == ()
    assert result.state.current_applicable_stage_instances("implementation-design") == ()
    assert result.state.current_applicable_stage_instance(target, "").status == "ready"


@pytest.mark.parametrize(
    ("gap_type", "evidence_ref", "target"),
    [
        ("functional_gap", "evidence-source-6", "functional-design"),
        ("architecture_gap", "evidence-source-6", "solution-definition"),
    ],
)
def test_25_scoped_id_gap_preserves_a_but_routes_upstream_unscoped(
    tmp_path: Path, gap_type: str, evidence_ref: str, target: str
) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_gap_result(gap_type, evidence_ref)]
    )
    result = _advance(runtime, resolver, executor, f"run-id-a-{gap_type}")
    assert result.state is not None
    gap = result.state.gap_refs[-1]
    assert gap["affected_scope_refs"] == ["A"]
    assert result.state.current_applicable_stage_instance(target, "").status == "ready"


def test_27_third_backward_transition_use_is_blocked(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path,
        [
            _gap_result("functional_gap", "evidence-dependencies-5"),
            _functional_result(),
            _gap_result("functional_gap", "evidence-dependencies-9"),
            _functional_result(),
            _gap_result("functional_gap", "evidence-dependencies-13"),
        ],
    )
    for index in range(5):
        last = _advance(runtime, resolver, executor, f"run-loop-{index}")
    assert last.state is not None
    transition = _catalog().lifecycle.transition_for(
        "technical-discovery", "functional_gap"
    )
    count = next(
        item["count"]
        for item in last.state.transition_uses
        if item["transition_definition_id"] == transition.identity
    )
    assert count == 2
    stage = last.state.current_applicable_stage_instance("technical-discovery", "")
    assert stage.status == "blocked"


def test_28_third_automatic_td_correction_does_not_execute(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path,
        [
            _technical_result(valid_shape=False),
            _technical_result(valid_shape=False),
            _technical_result(valid_shape=False),
        ],
    )
    for index in range(3):
        result = _advance(runtime, resolver, executor, f"run-correction-{index}")
    assert result.state is not None
    before = executor.calls
    blocked = _advance(runtime, resolver, executor, "run-correction-blocked")
    assert blocked.state is not None
    assert executor.calls == before
    assert blocked.state.current_applicable_stage_instance(
        "technical-discovery", ""
    ).status == "blocked"


def test_sc_01_02_03_scoped_design_correction_bound_is_per_stage_instance(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path,
        [_iuc_result("B"), _iuc_result("B"), _iuc_result("B")],
    )
    definition = _catalog().lifecycle.stage("implementation-design")
    assert definition.max_correction_attempts == 2
    for index in range(3):
        result = _advance(runtime, resolver, executor, f"run-design-a-invalid-{index}")
    assert result.state is not None
    before = executor.calls
    blocked = _advance(runtime, resolver, executor, "run-design-a-correction-limit")
    assert blocked.state is not None
    assert executor.calls == before
    a = blocked.state.current_applicable_stage_instance("implementation-design", "A")
    b = blocked.state.current_applicable_stage_instance("implementation-design", "B")
    counts = {
        str(item["stage_instance_id"]): int(item["count"])
        for item in blocked.state.correction_attempts
    }
    assert a.status == "blocked"
    assert counts[a.id] == 2
    assert counts.get(b.id, 0) == 0
    assert not any(
        item.get("stage_instance_id") == b.id
        for item in blocked.state.correction_attempts
    )


def test_26_malicious_executor_outcome_string_has_no_authority(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_functional(
        tmp_path, [_technical_result(valid_shape=False, malicious_outcome="architecture_gap")]
    )
    result = _advance(runtime, resolver, executor, "run-malicious")
    assert result.state is not None
    assert not any(item.status == "architecture_gap" for item in result.state.stage_outcomes)
    assert result.state.implementation_units == ()


def test_29_complete_replay_preserves_units_scopes_views_gates_and_release(tmp_path: Path) -> None:
    runtime, resolver, _, executor = _through_technical(
        tmp_path, [_iuc_result("A"), _iuc_result("B")]
    )
    _advance(runtime, resolver, executor, "run-a")
    final = _advance(runtime, resolver, executor, "run-b")
    assert final.state is not None
    replayed = DemandRepository(tmp_path, _demand().id).replay()
    assert replayed.to_mapping() == final.state.to_mapping()


def test_30_canonical_state_v6_schema_and_v1_v5_readers_remain_supported(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, executor = _through_technical(tmp_path)
    del runtime, resolver, executor
    state = DemandRepository(tmp_path, _demand().id).current()
    mapping = to_canonical_demand_state(state, last_event_sequence=state.event_sequence)
    validate_canonical_contract("canonical-demand-state.schema.json", mapping, version=6)
    assert read_canonical_demand_state(mapping) == mapping
    assert (ROOT / "docs" / "schemas" / "v5" / "canonical-demand-state.schema.json").is_file()


def test_30_existing_v5_demand_is_explicitly_migrated_before_slice03(
    tmp_path: Path,
) -> None:
    slice02_catalog = LifecycleConfigurationCatalog.from_reference_pack(
        PACK, executable_stage_refs=EXECUTABLE[:2]
    )
    slice02 = ConfiguredLifecycleRuntime(tmp_path, slice02_catalog)
    resolver, _ = _resolver(tmp_path)
    executor = SequenceExecutor(
        [_solution_result(), _functional_result(), _technical_result()]
    )
    _advance(slice02, resolver, executor, "run-v5-solution")
    v5 = _advance(slice02, resolver, executor, "run-v5-functional")
    assert v5.state is not None and v5.state.state_schema_version == 5

    slice03 = ConfiguredLifecycleRuntime(tmp_path, _catalog())
    migrated = _advance(slice03, resolver, executor, "run-v6-technical")
    assert migrated.state is not None and migrated.state.state_schema_version == 6
    assert any(
        event.type == "lifecycle.definition.migrated"
        and event.payload["state_schema_version"] == 6
        for event in DemandRepository(tmp_path, _demand().id).events.read_all()
    )


def test_30_context_resolver_and_provider_request_remain_unit_neutral() -> None:
    resolution_source = (
        ROOT / "src" / "agentsorch" / "context" / "resolution.py"
    ).read_text(encoding="utf-8")
    assert "from agentsorch.lifecycle" not in resolution_source
    assert "ImplementationUnit" not in ContextResolutionRequest.__annotations__
