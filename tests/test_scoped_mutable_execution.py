"""Golden Engineering Harness: governed source mutation stops at a proposal."""

from __future__ import annotations

import json
import multiprocessing
from queue import Empty
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock

import pytest

from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSemantics,
    ContextNeedSatisfactionRequirements,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolver,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.execution.mutable import (
    DeterministicMutableFake,
    FakeMutableOperation,
    LocalMutableSource,
    MutableCapabilities,
    MutablePolicyViolation,
    MutableSourceRequest,
)
from agentsorch.lifecycle import (
    ArtifactCandidate,
    ExecutionContextEnvelope,
    StageInstance,
    ValidationReport,
)
from agentsorch.lifecycle.canonical import (
    from_canonical_execution_context_envelope,
    read_canonical_execution_context_envelope,
    to_canonical_execution_context_envelope,
    validate_canonical_contract,
)
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    LifecycleConfigurationCatalog,
)
from agentsorch.lifecycle.state import DemandRepository
from tests.test_technical_discovery_scoped_design import (
    EXECUTABLE,
    PACK,
    _advance,
    _demand,
    _iuc_result,
    _source,
    _technical_result,
    _through_functional,
)


def _proposal(envelope, facts):
    contract = envelope.expected_artifact_contracts[0]
    return ExecutionResult(
        status="succeeded",
        summary="operational coder facts",
        outputs={
            "artifacts": [
                {
                    "contract_id": contract.id,
                    "contract_version": contract.version,
                    "payload": {
                        "unit_ref": envelope.scope_ref,
                        "change_refs": [facts["change_ref"]],
                        "validation_evidence_refs": [],
                        "limitations": [],
                    },
                }
            ]
        },
    )


def _ready(tmp_path, *, shared=False, release=True):
    handoffs = [_iuc_result("A"), _iuc_result("B")]
    if shared:
        for handoff in handoffs:
            handoff.outputs["artifacts"][0]["payload"]["change_targets"] = ["component/shared"]
    runtime, resolver, provider, design = _through_functional(
        tmp_path, [_technical_result(), *handoffs]
    )
    _advance(runtime, resolver, design, "technical")
    _advance(runtime, resolver, design, "design-a")
    if release:
        _advance(runtime, resolver, design, "design-b")
    catalog = LifecycleConfigurationCatalog.from_reference_pack(
        PACK, executable_stage_refs=(*EXECUTABLE, "implementation")
    )
    runtime = ConfiguredLifecycleRuntime(tmp_path, catalog)
    root = tmp_path / "source"
    root.mkdir()
    (root / "unchanged.txt").write_text("original source", encoding="utf-8")
    adapter = LocalMutableSource(root)
    return runtime, resolver, provider, adapter


def _fake(
    unit="A",
    *,
    path=None,
    result_factory=_proposal,
    on_enter=None,
    on_operation_complete=None,
):
    return DeterministicMutableFake(
        (
            FakeMutableOperation(
                "code-editing",
                path or f"component/{unit.lower()}/feature.py",
                f"SOURCE_CONTENT_{unit} = 1\n",
            ),
        ),
        result_factory=result_factory,
        on_enter=on_enter,
        on_operation_complete=on_operation_complete,
    )


def _run(
    runtime,
    resolver,
    adapter,
    fake,
    *,
    unit="A",
    run="mutable",
    scope=None,
    expected_base=None,
    secret_environment=(),
):
    repository = DemandRepository(runtime.workspace, _demand().id)
    state = repository.current()
    stage = state.current_applicable_stage_instance("implementation", unit)
    return runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id=run,
        executor=fake,
        binding_availability={"fake-implementation": True},
        context_resolver=resolver,
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(
            adapter,
            ("**",),
            scope or (f"component/{unit.lower()}/**",),
            expected_base,
            secret_environment,
        ),
    )


def _assert_stop(repository, *, proposals=1):
    state = repository.current()
    artifacts = [
        ref for ref in state.artifact_refs if ref["contract_id"] == "implementation-result"
    ]
    assert len(artifacts) == proposals
    assert all(ref["status"] == "proposed" for ref in artifacts)
    stages = {stage.id for stage in state.stage_instances if stage.stage_id == "implementation"}
    assert not any(item.stage_instance_id in stages for item in state.stage_outcomes)
    assert not any(item.stage_instance_id in stages for item in state.gate_evaluations)
    assert not any(stage.stage_id == "quality-assurance" for stage in state.stage_instances)
    assert not any(ref["id"] in state.approved_artifact_ids for ref in artifacts)
    return state


def test_current_handoff_mutates_real_source_and_proposes_addressable_result(tmp_path):
    runtime, resolver, provider, adapter = _ready(tmp_path)
    before_calls = provider.calls
    fake = _fake()
    base = adapter.revision
    result = _run(runtime, resolver, adapter, fake)
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository)
    assert result.state == state
    assert fake.calls == adapter.mutations == 1
    assert provider.calls == before_calls
    envelope = fake.envelopes[0]
    assert envelope.base_revision == base
    assert envelope.schema_version == 5
    assert envelope.scope_ref == "A"
    assert envelope.effective_discovery == "restricted"
    primary = next(
        ref for ref in state.artifact_refs if ref["id"] == envelope.input_artifact_refs[0]
    )
    assert primary["contract_id"] == "implementation-unit-context"
    assert primary["status"] == "approved"
    assert (adapter.workspace / "component/a/feature.py").read_text() == "SOURCE_CONTENT_A = 1\n"
    events = repository.events.read_all()
    execution = next(e for e in reversed(events) if e.type == "execution.recorded")
    facts = execution.payload["accepted_result"]["evidence"][0]
    assert adapter.verify_change(facts)
    assert facts["base_revision"] == base
    assert facts["result_revision"] == adapter.revision
    assert facts["touched_refs"] == ["component/a/feature.py"]
    artifact = next(
        e.payload["artifact"] for e in reversed(events) if e.type == "artifact.proposed"
    )
    assert artifact["payload"]["change_refs"] == [facts["change_ref"]]
    assert artifact["provenance"]["envelope_checksum"] == envelope.checksum
    assert artifact["provenance"]["binding_ref"] == "fake-implementation"
    assert artifact["provenance"]["execution_ref"] == envelope.execution_id
    assert artifact["provenance"]["run_ref"] == "mutable"
    assert artifact["provenance"]["demand_ref"] == _demand().id
    assert artifact["relations"] == [
        {"type": "implements", "target_ref": envelope.input_artifact_refs[0]},
        {"type": "changes", "target_ref": facts["change_ref"]},
    ]
    assert "SOURCE_CONTENT_A" not in json.dumps(state.to_mapping())
    assert "SOURCE_CONTENT_A" not in json.dumps([e.to_mapping() for e in events])
    assert "summary" not in artifact["payload"]


def test_before_join_has_zero_coder_calls_and_source_writes(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path, release=False)
    fake = _fake()
    before = adapter.revision
    runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="too-early",
        executor=fake,
        context_resolver=resolver,
        binding_availability={"fake-implementation": True},
        stage_instance_id="implementation/A-not-released",
        mutable_source=MutableSourceRequest(adapter, ("**",), ("component/a/**",)),
    )
    assert fake.calls == adapter.mutations == 0
    assert adapter.revision == before
    _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)


def test_superseded_stage_cannot_execute_even_when_historical_status_is_ready(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    old = state.current_applicable_stage_instance("implementation", "A")
    new = StageInstance.create(
        state.lifecycle_instance,
        old.stage_id,
        visit=2,
        scope_ref="A",
        schema_version=2,
        supersedes_stage_instance_ref=old.id,
    )
    repository.append(
        event_type="stage.created",
        run_id="supersede",
        stage_instance_id=new.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
        payload={
            "stage_instance": new.to_mapping(),
            "fan_out_set_ref": state.implementation_unit_set_ref,
        },
    )
    fake = _fake()
    before = adapter.revision
    runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id="stale",
        executor=fake,
        context_resolver=resolver,
        stage_instance_id=old.id,
        binding_availability={"fake-implementation": True},
        mutable_source=MutableSourceRequest(adapter, ("**",), ("component/a/**",)),
    )
    assert fake.calls == adapter.mutations == 0
    assert adapter.revision == before
    _assert_stop(repository, proposals=0)

    _run(runtime, resolver, adapter, fake, run="current-occurrence")
    assert fake.calls == adapter.mutations == 1
    assert fake.envelopes[0].stage_instance_id == new.id
    _assert_stop(repository)


@pytest.mark.parametrize(
    "operation",
    [
        FakeMutableOperation("code-editing", "outside.txt", "denied"),
        FakeMutableOperation("code-editing", "../escape.txt", "denied"),
        FakeMutableOperation("network"),
    ],
)
def test_scope_escape_and_unauthorized_capability_are_policy_violations(tmp_path, operation):
    runtime, resolver, _, adapter = _ready(tmp_path)
    fake = DeterministicMutableFake((operation,), result_factory=_proposal)
    before = adapter.revision
    _run(runtime, resolver, adapter, fake)
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    assert fake.calls == 1
    assert adapter.mutations == 0
    assert adapter.revision == before
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert state.current_applicable_stage_instance("implementation", "A").status == "blocked"
    _run(runtime, resolver, adapter, fake, run="cannot-retry")
    assert fake.calls == 1


@pytest.mark.parametrize(
    "damage", ["malformed", "empty", "nonaddressable", "wrong-unit", "base", "scope", "grant"]
)
def test_untrusted_proposal_cannot_rewrite_scope_base_grants_or_change_evidence(tmp_path, damage):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def corrupt(envelope, facts):
        result = _proposal(envelope, facts)
        proposal = result.outputs["artifacts"][0]
        if damage == "malformed":
            proposal["payload"]["extra"] = "forbidden"
        elif damage == "empty":
            proposal["payload"]["change_refs"] = []
        elif damage == "nonaddressable":
            proposal["payload"]["change_refs"] = ["imaginary://change"]
        elif damage == "wrong-unit":
            proposal["payload"]["unit_ref"] = "B"
        elif damage == "base":
            proposal["provenance"] = {"base_revision": "executor-chosen-base"}
        elif damage == "scope":
            result.outputs["write_scope"] = ["**"]
        else:
            result.outputs["capability_grants"] = ["network"]
        return result

    fake = _fake(result_factory=corrupt)
    _run(runtime, resolver, adapter, fake)
    state = _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert adapter.mutations == 1
    assert fake.envelopes[0].write_scope == ("component/a/**",)


def test_secret_environment_uses_handles_and_sentinel_never_reaches_records(tmp_path, monkeypatch):
    sentinel = "CREDENTIAL_SENTINEL_NO_PERSIST_456"
    monkeypatch.setenv("MUTABLE_TEST_CREDENTIAL", sentinel)
    runtime, resolver, _, adapter = _ready(tmp_path)

    def with_secret(envelope, facts):
        result = _proposal(envelope, facts)
        result.outputs["token"] = sentinel
        result.outputs["artifacts"][0]["payload"]["limitations"] = [sentinel]
        return replace(result, summary=sentinel, evidence=({"token": sentinel},))

    _run(
        runtime,
        resolver,
        adapter,
        _fake(result_factory=with_secret),
        secret_environment=("MUTABLE_TEST_CREDENTIAL",),
    )
    repository = DemandRepository(tmp_path, _demand().id)
    _assert_stop(repository)
    for path in repository.directory.rglob("*"):
        if path.is_file():
            assert sentinel.encode() not in path.read_bytes(), path


def test_resource_identity_rejects_spoofed_coordinates_and_detects_aliases(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "base").write_text("base")
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    adapter = LocalMutableSource(source)
    other = LocalMutableSource(alias)
    assert adapter.workspace_ref == other.workspace_ref
    assert adapter.source_ref == other.source_ref
    assert other.isolation_ref is None
    coordinates = adapter.resolve(read_scope=("**",), write_scope=("**",))
    for bad in (
        replace(coordinates, workspace_ref="description-only"),
        replace(coordinates, isolation_ref="pretend-isolated"),
        replace(coordinates, base_revision="old"),
    ):
        with pytest.raises(MutablePolicyViolation):
            adapter.verify(bad)
    isolated = adapter.isolate(tmp_path / "isolated")
    assert isolated.source_ref == adapter.source_ref
    assert isolated.workspace_ref != adapter.workspace_ref
    assert isolated.isolation_ref
    assert isolated.revision == adapter.revision
    assert adapter.mutations == isolated.mutations == 0


def test_conflicting_same_resource_executions_serialize(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path, shared=True)
    entered = Event()
    release = Event()
    second_entered = Event()

    def first_enter():
        entered.set()
        assert release.wait(10)

    first = _fake(path="component/shared/value.py", on_enter=first_enter)
    second = _fake("B", path="component/shared/value.py", on_enter=second_entered.set)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(_run, runtime, resolver, adapter, first, scope=("component/shared/**",))
        assert entered.wait(10)
        two = pool.submit(
            _run,
            runtime,
            resolver,
            adapter,
            second,
            unit="B",
            run="mutable-b",
            scope=("component/shared/**",),
        )
        try:
            assert not second_entered.wait(0.2)
        finally:
            release.set()
        one.result(timeout=20)
        two.result(timeout=20)
    assert first.calls == second.calls == 1
    assert adapter.mutations == 2
    assert first.envelopes[0].base_revision != second.envelopes[0].base_revision
    _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=2)


def test_explicit_isolated_sources_execute_in_parallel_under_policy(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path, shared=True)
    isolated = adapter.isolate(tmp_path / "isolated")
    rendezvous = Barrier(2)
    observed = []
    lock = Lock()

    def enter():
        with lock:
            observed.append("entered")
        rendezvous.wait(timeout=10)

    first = _fake(path="component/shared/value.py", on_enter=enter)
    second = _fake("B", path="component/shared/value.py", on_enter=enter)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(_run, runtime, resolver, adapter, first, scope=("component/shared/**",))
        two = pool.submit(
            _run,
            runtime,
            resolver,
            isolated,
            second,
            unit="B",
            run="isolated-b",
            scope=("component/shared/**",),
        )
        one.result(timeout=20)
        two.result(timeout=20)
    assert observed == ["entered", "entered"]
    assert first.calls == second.calls == 1
    assert adapter.mutations == isolated.mutations == 1
    _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=2)


def test_replay_has_zero_executor_source_event_and_audit_rewrite(tmp_path, monkeypatch):
    runtime, resolver, provider, adapter = _ready(tmp_path)
    fake = _fake()
    _run(runtime, resolver, adapter, fake)
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository)

    def forbidden(*args, **kwargs):
        raise AssertionError("replay attempted an external effect")

    monkeypatch.setattr(adapter, "manifest", forbidden)
    monkeypatch.setattr(fake, "execute_mutable", forbidden)
    monkeypatch.setattr(provider, "resolve", forbidden)
    before = {
        str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*") if p.is_file()
    }
    assert repository.replay().checksum == state.checksum
    after = {
        str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*") if p.is_file()
    }
    assert after == before


def test_mutable_envelope_roundtrip_and_semantic_checksum_boundaries(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    fake = _fake()
    _run(runtime, resolver, adapter, fake)
    envelope = fake.envelopes[0]
    canonical = to_canonical_execution_context_envelope(envelope)
    validate_canonical_contract("execution-context-envelope.schema.json", canonical, version=5)
    assert from_canonical_execution_context_envelope(canonical) == envelope
    assert read_canonical_execution_context_envelope(canonical) == canonical
    with pytest.raises(TypeError, match="immutable"):
        envelope.effective_permissions["workspace_write"] = False
    with pytest.raises(TypeError, match="immutable"):
        envelope.provenance.update({"policy_ref": "untrusted"})
    tampered = {**canonical, "base_revision": "tampered-base"}
    with pytest.raises(ValueError, match="checksum"):
        from_canonical_execution_context_envelope(tampered)
    with pytest.raises(ValueError, match="checksum"):
        read_canonical_execution_context_envelope(tampered)

    def create(**changes):
        fields = {
            name: value
            for name, value in vars(envelope).items()
            if name not in {"id", "checksum", "schema_version", "expected_artifact_contract"}
        }
        fields.update(changes)
        return ExecutionContextEnvelope.create(**fields)

    assert create().checksum == envelope.checksum
    operational = create(
        run_id="other-run",
        execution_id="other-execution",
        base_state_version=900,
        base_state_checksum="different-audit-snapshot",
        provenance={
            **envelope.provenance,
            "run_id": "other",
            "executor": "other-vendor",
            "model": "other-model",
            "reasoning_effort": "high",
            "cli_flags": ["--new"],
            "execution_attempt_ref": "other-attempt",
            "created_at": "tomorrow",
        },
    )
    assert operational.id != envelope.id
    assert operational.checksum == envelope.checksum
    for change in (
        {"source_ref": "other-source"},
        {"workspace_ref": "other-workspace"},
        {"base_revision": "other-base"},
        {"write_scope": ("component/a/other/**",)},
        {"read_scope": ("component/a/**",)},
        {"scope_ref": "B"},
        {"stage_instance_id": "other-stage"},
        {"input_artifact_refs": ("other-iuc",)},
        {"context_view_checksum": "other-context"},
        {"objective": "other-objective"},
        {"effective_permissions": {"workspace_write": False}},
        {"capability_grants": ("other-capability",)},
        {"isolation_ref": "different-isolation"},
        {
            "expected_artifact_contracts": (
                replace(envelope.expected_artifact_contracts[0], version=2),
            )
        },
    ):
        assert create(**change).checksum != envelope.checksum, change
    legacy = create(
        source_ref="",
        workspace_ref="",
        base_revision="",
        read_scope=(),
        write_scope=(),
        scope_ref="",
        isolation_ref=None,
    )
    assert legacy.schema_version == 4
    mapping = to_canonical_execution_context_envelope(legacy)
    assert read_canonical_execution_context_envelope(mapping) == mapping
    assert from_canonical_execution_context_envelope(mapping) == legacy
    assert content_checksum(canonical) != envelope.checksum  # semantic, not transport checksum


def _record_targeted_need(repository):
    state = repository.current()
    stage = state.current_applicable_stage_instance("implementation", "A")
    need = ContextNeed(
        id="inspect-targeted-contract",
        demand_id=state.demand_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        kind="source",
        requirement="required",
        schema_version=3,
        semantics=ContextNeedSemantics(
            subject="source contract",
            objective="Inspect source contract",
            scope=ContextNeedScope(scope_ref="A", path_refs=("component/a/contract.py",)),
            satisfaction=ContextNeedSatisfactionRequirements(
                minimum_relevant=1, target=1, priority=100, min_alignment_score=0.45
            ),
        ),
        derivation={"requested_by": "governed-targeted-inspection"},
        provenance={"scope_ref": "A"},
    )
    repository.append(
        event_type="context.need.recorded",
        payload={"context_need": need.to_mapping()},
        run_id="need",
        stage_instance_id=stage.id,
    )
    return need


class TargetedSourceProvider:
    adapter_id = "mutable-targeted-reference"

    def __init__(self):
        self.calls = []

    def resolve(self, definition, request):
        self.calls.append(request)
        assert request.mode == "reference"
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="targeted-contract-evidence",
                    provider=definition.id,
                    source="component/a/contract.py",
                    source_ref="component/a/contract.py",
                    knowledge_type="source",
                    content="source contract for component/a/contract.py",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                    exact_reference=True,
                    metadata={"scope_ref": "A"},
                ),
            ),
        )


def test_required_targeted_need_blocks_mutation_then_resolves_in_same_stage(tmp_path):
    runtime, resolver, broad, adapter = _ready(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    need = _record_targeted_need(repository)
    original_semantics = need.semantics.to_mapping()
    fake = _fake()
    base = adapter.revision
    broad_calls = broad.calls
    _run(runtime, resolver, adapter, fake, run="unresolved")
    blocked = repository.current()
    assert blocked.stage(need.stage_instance_id).status == "blocked"
    assert fake.calls == adapter.mutations == 0
    assert adapter.revision == base
    assert broad.calls == broad_calls
    _assert_stop(repository, proposals=0)
    provider = TargetedSourceProvider()
    register_context_provider_adapter(provider, replace=True)
    targeted = ContextResolver(
        providers={
            "target": ContextProviderDefinition(
                id="target", adapter=provider.adapter_id, capabilities=("reference", "source")
            )
        },
        policy=replace(resolver.policy, providers=("target",)),
    )
    result = _run(runtime, targeted, adapter, fake, run="resolved")
    assert result.state.stage(need.stage_instance_id).status == "running"
    assert fake.calls == adapter.mutations == 1
    assert provider.calls
    assert all(call.mode == "reference" for call in provider.calls)
    envelope = fake.envelopes[0]
    assert envelope.stage_instance_id == need.stage_instance_id
    view = next(v for v in result.state.context_view_refs if v["id"] == envelope.context_view_ref)
    assert "targeted-contract-evidence" in view["evidence_refs"]
    persisted = next(n for n in result.state.context_need_refs if n["id"] == need.id)
    assert persisted["status"] == "satisfied"
    assert persisted["semantics"] == original_semantics
    _assert_stop(repository)


def _revise_handoff(runtime, repository, *, wrong_unit=False, approve=True):
    state = repository.current()
    producer = state.current_applicable_stage_instance("implementation-design", "A")
    ref = state.current_applicable_artifact_refs(producer.id, "implementation-unit-context@1")[0]
    prior = next(
        ArtifactCandidate.from_mapping(e.payload["artifact"])
        for e in repository.events.read_all()
        if e.type == "artifact.proposed" and e.payload["artifact"]["id"] == ref["id"]
    )
    contract = runtime.catalog.contract("implementation-unit-context@1")
    candidate = ArtifactCandidate.create(
        execution_id=prior.execution_id,
        contract=contract,
        payload={**prior.payload, "unit_ref": "B" if wrong_unit else "A"},
        provenance=prior.provenance,
        relations=prior.relations,
        stage_instance_id=producer.id,
        artifact_revision=prior.artifact_revision + 1,
        supersedes_artifact_ref=prior.id,
    )
    repository.append(
        event_type="artifact.proposed",
        payload={"artifact": candidate.to_mapping()},
        run_id="revised-handoff",
        stage_instance_id=producer.id,
    )
    repository.append(
        event_type="artifact.superseded",
        payload={"artifact_id": prior.id},
        run_id="revised-handoff",
        stage_instance_id=producer.id,
        causation_id=candidate.id,
    )
    if approve:
        validation = ValidationReport.for_candidate(candidate, contract)
        assert validation.valid
        repository.append(
            event_type="artifact.validated",
            payload={"validation": validation.to_mapping()},
            run_id="revised-handoff",
            stage_instance_id=producer.id,
        )
        repository.append(
            event_type="artifact.approved",
            payload={"artifact_id": candidate.id},
            run_id="revised-handoff",
            stage_instance_id=producer.id,
        )


@pytest.mark.parametrize("wrong_unit,approve", [(True, True), (False, False)])
def test_wrong_unit_or_unapproved_current_handoff_prevents_coder_and_source_effects(
    tmp_path, wrong_unit, approve
):
    runtime, resolver, provider, adapter = _ready(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    _revise_handoff(runtime, repository, wrong_unit=wrong_unit, approve=approve)
    fake = _fake()
    before = adapter.revision
    calls = provider.calls
    with pytest.raises(MutablePolicyViolation):
        _run(runtime, resolver, adapter, fake)
    assert fake.calls == adapter.mutations == 0
    assert adapter.revision == before
    assert provider.calls == calls
    _assert_stop(repository, proposals=0)


def test_source_revision_drift_rejects_before_coder_call(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    base = adapter.revision
    (adapter.workspace / "changed-by-other.txt").write_text("external source revision")
    fake = _fake()
    with pytest.raises(MutablePolicyViolation, match="base_revision"):
        _run(runtime, resolver, adapter, fake, expected_base=base)
    assert fake.calls == adapter.mutations == 0
    _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)


def test_source_drift_after_executor_entry_rejects_before_first_governed_write(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    external = adapter.workspace / "changed-by-other.txt"
    fake = _fake(on_enter=lambda: external.write_text("external source revision"))

    _run(runtime, resolver, adapter, fake)

    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    execution = next(
        event for event in reversed(repository.events.read_all()) if event.type == "execution.recorded"
    )
    assert fake.calls == 1
    assert adapter.mutations == 0
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert not execution.payload["accepted_result"]["evidence"]
    assert external.read_text() == "external source revision"


def test_external_drift_between_executor_operations_is_not_absorbed(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    external = adapter.workspace / "component/a/changed-by-other.py"

    def mutate_after_first(operation):
        if operation.path == "component/a/first.py":
            external.write_text("EXTERNAL = True\n", encoding="utf-8")

    fake = DeterministicMutableFake(
        (
            FakeMutableOperation("code-editing", "component/a/first.py", "FIRST = True\n"),
            FakeMutableOperation("code-editing", "component/a/second.py", "SECOND = True\n"),
        ),
        result_factory=_proposal,
        on_operation_complete=mutate_after_first,
    )

    _run(runtime, resolver, adapter, fake)

    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    execution = next(
        event for event in reversed(repository.events.read_all()) if event.type == "execution.recorded"
    )
    facts = execution.payload["accepted_result"]["evidence"][0]
    assert fake.calls == 1
    assert adapter.mutations == 1
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert facts["touched_refs"] == ["component/a/first.py"]
    assert facts["result_revision"] != adapter.revision
    assert external.read_text() == "EXTERNAL = True\n"
    assert not (adapter.workspace / "component/a/second.py").exists()


def test_source_drift_before_read_is_rejected_without_consuming_new_source(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    target = adapter.workspace / "unchanged.txt"
    fake = DeterministicMutableFake(
        (FakeMutableOperation("inspect-targeted-source", "unchanged.txt"),),
        result_factory=_proposal,
        on_enter=lambda: target.write_text("external source revision", encoding="utf-8"),
    )

    _run(runtime, resolver, adapter, fake)

    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    execution = next(
        event for event in reversed(repository.events.read_all()) if event.type == "execution.recorded"
    )
    assert fake.calls == 1
    assert adapter.mutations == 0
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert not execution.payload["accepted_result"]["evidence"]
    assert target.read_text() == "external source revision"


def test_source_links_cannot_escape_write_scope_or_fabricate_isolation(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.write_text("unchanged")
    link = root / "link"
    link.symlink_to(outside)
    adapter = LocalMutableSource(root)
    with pytest.raises(MutablePolicyViolation, match="symlink"):
        adapter.resolve(read_scope=("**",), write_scope=("**",))
    link.unlink()
    link.hardlink_to(outside)
    with pytest.raises(MutablePolicyViolation, match="alias"):
        adapter.resolve(read_scope=("**",), write_scope=("**",))
    assert outside.read_text() == "unchanged"
    assert adapter.mutations == 0


def test_recovery_after_accepted_result_stops_at_proposal_without_source_access(
    tmp_path, monkeypatch
):
    runtime, resolver, provider, adapter = _ready(tmp_path)
    fake = _fake()
    original = runtime._record_proposals

    def crash(*args, **kwargs):
        raise RuntimeError("simulated process loss after accepted operational result")

    monkeypatch.setattr(runtime, "_record_proposals", crash)
    with pytest.raises(RuntimeError, match="process loss"):
        _run(runtime, resolver, adapter, fake)
    repository = DemandRepository(tmp_path, _demand().id)
    _assert_stop(repository, proposals=0)
    monkeypatch.setattr(runtime, "_record_proposals", original)
    before = {
        str(path): (path.read_bytes(), path.stat().st_mtime_ns)
        for area in (adapter.workspace, adapter.store, repository.directory / "runs")
        for path in area.rglob("*")
        if path.is_file()
    }

    def forbidden(*args, **kwargs):
        raise AssertionError("recovery attempted source/provider/executor access")

    monkeypatch.setattr(adapter, "manifest", forbidden)
    monkeypatch.setattr(fake, "execute_mutable", forbidden)
    monkeypatch.setattr(provider, "resolve", forbidden)
    _run(runtime, resolver, adapter, fake, run="recovery")
    _assert_stop(repository)
    assert fake.calls == adapter.mutations == 1
    for filename, facts in before.items():
        path = Path(filename)
        assert (path.read_bytes(), path.stat().st_mtime_ns) == facts
    artifact_count = len(repository.current().artifact_refs)
    _run(runtime, resolver, adapter, fake, run="repeat-recovery")
    assert len(repository.current().artifact_refs) == artifact_count


def test_isolated_parallel_permission_false_serializes_even_distinct_workspaces(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path, shared=True)
    runtime.catalog = replace(
        runtime.catalog,
        policies=tuple(
            replace(
                policy,
                mutable_execution=replace(policy.mutable_execution, allow_isolated_parallel=False),
            )
            if policy.mutable_execution
            else policy
            for policy in runtime.catalog.policies
        ),
    )
    isolated = adapter.isolate(tmp_path / "isolated")
    entered, release, second_entered = Event(), Event(), Event()

    def first_enter():
        entered.set()
        assert release.wait(10)

    one_fake = _fake(path="component/shared/value.py", on_enter=first_enter)
    two_fake = _fake("B", path="component/shared/value.py", on_enter=second_entered.set)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(
            _run, runtime, resolver, adapter, one_fake, scope=("component/shared/**",)
        )
        assert entered.wait(10)
        two = pool.submit(
            _run,
            runtime,
            resolver,
            isolated,
            two_fake,
            unit="B",
            run="isolated-b",
            scope=("component/shared/**",),
        )
        try:
            assert not second_entered.wait(0.2)
        finally:
            release.set()
        one.result(timeout=20)
        two.result(timeout=20)
    assert one_fake.calls == two_fake.calls == 1
    _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=2)


def test_fabricated_ready_stage_still_requires_the_current_upstream_join(tmp_path):
    runtime, resolver, provider, adapter = _ready(tmp_path, release=False)
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    premature = StageInstance.create(
        state.lifecycle_instance, "implementation", visit=1, scope_ref="A", schema_version=2
    )
    repository.append(
        event_type="stage.created",
        run_id="premature",
        stage_instance_id=premature.id,
        payload={
            "stage_instance": premature.to_mapping(),
            "fan_out_set_ref": state.implementation_unit_set_ref,
        },
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    fake = _fake()
    calls = provider.calls
    with pytest.raises(MutablePolicyViolation, match="join"):
        _run(runtime, resolver, adapter, fake)
    assert fake.calls == adapter.mutations == 0
    assert provider.calls == calls
    _assert_stop(repository, proposals=0)


def test_partial_write_followed_by_denied_capability_keeps_mutation_provenance(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    fake = _fake()
    fake.operations += (FakeMutableOperation("unauthorized-tool"),)
    base = adapter.revision
    _run(runtime, resolver, adapter, fake)
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    event = next(
        e for e in reversed(repository.events.read_all()) if e.type == "execution.recorded"
    )
    facts = event.payload["accepted_result"]["evidence"][0]
    assert facts["base_revision"] == base
    assert facts["result_revision"] == adapter.revision
    assert facts["touched_refs"] == ["component/a/feature.py"]
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert adapter.mutations == 1


def test_unexpected_executor_failure_after_write_is_recorded_without_message_leak(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    sentinel = "SECRET-EXECUTOR-FAILURE-123"

    def fail_after_write(operation):
        del operation
        raise RuntimeError(sentinel)

    fake = _fake(on_operation_complete=fail_after_write)
    base = adapter.revision
    _run(runtime, resolver, adapter, fake)

    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository, proposals=0)
    events = repository.events.read_all()
    execution = next(
        event for event in reversed(events) if event.type == "execution.recorded"
    )
    accepted_result = execution.payload["accepted_result"]
    facts = accepted_result["evidence"][0]
    envelope = fake.envelopes[0]

    assert fake.calls == adapter.mutations == 1
    assert accepted_result["status"] == "failed"
    assert accepted_result["summary"] == "mutable execution failed"
    assert facts["source_ref"] == envelope.source_ref
    assert facts["workspace_ref"] == envelope.workspace_ref
    assert facts["base_revision"] == base
    assert facts["result_revision"] == adapter.revision
    assert facts["touched_refs"] == ["component/a/feature.py"]
    assert facts["file_checksums"] == {
        "component/a/feature.py": adapter.manifest()["component/a/feature.py"]
    }
    assert facts["isolation_ref"] is None
    assert state.stage(envelope.stage_instance_id).status == "blocked"

    result_audit_path = (
        repository.directory
        / "runs"
        / "mutable"
        / "results"
        / f"{envelope.execution_id}.json"
    )
    assert json.loads(result_audit_path.read_text(encoding="utf-8")) == accepted_result
    audit_records = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (repository.directory / "runs").rglob("*.json")
    )
    assert sentinel not in audit_records
    assert sentinel not in json.dumps([event.to_mapping() for event in events])
    assert sentinel not in json.dumps(state.to_mapping())


@pytest.mark.parametrize("field", ["base_revision", "effective_permissions"])
def test_mutating_the_envelope_object_is_a_policy_violation(tmp_path, field):
    runtime, resolver, _, adapter = _ready(tmp_path)

    def corrupt(envelope, facts):
        if field == "base_revision":
            envelope.base_revision = "executor-rewritten"
        else:
            envelope.effective_permissions["workspace_write"] = True
        return _proposal(envelope, facts)

    fake = _fake(result_factory=corrupt)
    base = adapter.revision
    _run(runtime, resolver, adapter, fake)
    state = _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert fake.envelopes[0].base_revision == base


def test_read_and_write_permissions_are_enforced_by_capability_operations(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    fake = _fake()
    _run(runtime, resolver, adapter, fake)
    envelope = fake.envelopes[0]
    capabilities = MutableCapabilities(
        adapter,
        replace(
            envelope,
            base_revision=adapter.revision,
            read_scope=("component/a/**",),
            effective_permissions={"workspace_write": False},
        ),
        fenced_write=lambda effect: effect(),
    )
    assert "SOURCE_CONTENT_A" in capabilities.read("component/a/feature.py")
    before = adapter.revision
    with pytest.raises(MutablePolicyViolation, match="read_scope"):
        capabilities.read("unchanged.txt")
    with pytest.raises(MutablePolicyViolation, match="write_scope"):
        capabilities.write("component/a/feature.py", "denied")
    assert adapter.revision == before
    _assert_stop(DemandRepository(tmp_path, _demand().id))


def _lock_in_process(source, entered, release):
    adapter = LocalMutableSource(Path(source))
    with adapter.locked(allow_isolated_parallel=True):
        entered.put(adapter.workspace_ref)
        assert release.wait(10)


def test_resource_serialization_is_process_safe_and_alias_independent(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    context = multiprocessing.get_context("spawn")
    entered = context.Queue()
    release = context.Event()
    first = context.Process(target=_lock_in_process, args=(str(source), entered, release))
    second = context.Process(target=_lock_in_process, args=(str(alias), entered, release))
    first.start()
    first_ref = entered.get(timeout=10)
    second.start()
    try:
        with pytest.raises(Empty):
            entered.get(timeout=0.3)
    finally:
        release.set()
        first.join(timeout=10)
        second.join(timeout=10)
    assert first.exitcode == second.exitcode == 0
    assert entered.get(timeout=2) == first_ref
    entered.close()


def test_policy_reader_preserves_old_versions_and_explicit_mutable_configuration(tmp_path):
    from agentsorch.lifecycle.configured import ExecutionPolicy
    from agentsorch.lifecycle.execution_attempts import ExecutionAttemptPolicy

    legacy = ExecutionPolicy(id="old", selection="required", eligible_binding_refs=("fake",))
    assert ExecutionPolicy.from_mapping(legacy.to_mapping()) == legacy
    attempted = replace(
        legacy,
        schema_version=2,
        attempt_policy=ExecutionAttemptPolicy(
            lease_seconds=30, heartbeat_seconds=5, max_attempts=1, abandoned_action="block"
        ),
    )
    assert ExecutionPolicy.from_mapping(attempted.to_mapping()) == attempted
    catalog = LifecycleConfigurationCatalog.from_reference_pack(PACK)
    current = catalog.policy("developer-default")
    validate_canonical_contract("execution-policy.schema.json", current.to_mapping(), version=3)
    assert ExecutionPolicy.from_mapping(current.to_mapping()) == current
    assert current.mutable_execution.result_boundary == "proposal"
    with pytest.raises(ValueError, match="explicit"):
        replace(current, schema_version=2)


def test_unrelated_binding_and_run_change_does_not_change_semantic_work(tmp_path):
    runtime, resolver, _, adapter = _ready(tmp_path)
    fake = _fake()
    _run(runtime, resolver, adapter, fake)
    envelope = fake.envelopes[0]
    state = DemandRepository(tmp_path, _demand().id).current()
    binding = runtime.catalog.binding("fake-implementation")
    other = replace(binding, id="another-fake-vendor")
    stage = state.stage(envelope.stage_instance_id)
    first = runtime._allocate_execution(
        state=state, stage=stage, run_id="vendor-a", binding=binding
    )
    second = runtime._allocate_execution(state=state, stage=stage, run_id="vendor-b", binding=other)
    fields = {
        name: value
        for name, value in vars(envelope).items()
        if name not in {"id", "checksum", "schema_version", "expected_artifact_contract"}
    }
    one = ExecutionContextEnvelope.create(
        **{**fields, "execution_id": first["id"], "run_id": "vendor-a"}
    )
    two = ExecutionContextEnvelope.create(
        **{**fields, "execution_id": second["id"], "run_id": "vendor-b"}
    )
    assert one.id != two.id
    assert first["binding_id"] != second["binding_id"]
    assert one.checksum == two.checksum == envelope.checksum
