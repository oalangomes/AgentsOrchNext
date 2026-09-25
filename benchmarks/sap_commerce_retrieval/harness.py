"""Governed product-path harness for SAP Commerce paired retrieval development runs."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import time
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from agentsorch.configuration import AgentsOrchConfig, load_config
from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.context.query.followup import GovernedQueryPlanningCoordinator
from agentsorch.context.resolution import ContextFollowUpPolicy, ContextNeedSemantics, ContextResolver
from agentsorch.knowledge.backends.solr import (
    SolrIndexStore,
    SolrKnowledgeIndex,
    SolrSettings,
    UrllibSolrTransport,
    solr_embedding_provider,
)
from agentsorch.knowledge.fusion import DEFAULT_RRF_K
from agentsorch.knowledge.repository.index_contract import bind_indexing_contract_store
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.sap_commerce_pack import SapCommerceKnowledgePack
from agentsorch.knowledge.retrieval import RetrievalConfig
from agentsorch.lifecycle import (
    ArtifactContract,
    CapabilityBinding,
    GateDefinition,
    LifecycleDefinition,
    OutputContract,
    StageDefinition,
    StageInstance,
    TransitionDefinition,
)
from agentsorch.lifecycle.configured import (
    ConfiguredLifecycleRuntime,
    ContextNeed,
    ExecutionPolicy,
    LifecycleConfigurationCatalog,
    RoleProfile,
)
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.models import UserRequest

from benchmarks.sap_commerce_retrieval.contracts import (
    CANDIDATE_BUDGET,
    EMBEDDING_REQUEST_BATCH_SIZE,
    EMBEDDING_TIMEOUT_SECONDS,
    GENERIC_ARM,
    RRF_K,
    SAP_ARM,
    SapBenchmarkArmControls,
    source_tree_checksum,
)


KNOWLEDGE_TYPE_BY_FAMILY = {
    "type-system": "configuration",
    "spring": "configuration",
    "impex": "configuration",
    "sap-solr": "configuration",
    "occ-api": "code",
    "populator-converter": "code",
    "interceptor": "code",
    "events": "code",
    "cross-source": "code",
}


@dataclass
class TripwireExecutor:
    """Executor that proves the benchmark stops before code execution."""

    calls: int = 0

    def execute(self, envelope: object) -> ExecutionResult:
        del envelope
        self.calls += 1
        raise AssertionError("SAP retrieval benchmark TripwireExecutor was invoked")


def git_output(repository: Path, *args: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repository), *args),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def sha256_mapping(value: Mapping[str, object]) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def load_json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def scenario_from_ground_truth(
    ground_truth: Mapping[str, object], scenario_id: str
) -> dict[str, object]:
    scenarios = ground_truth.get("scenarios")
    if not isinstance(scenarios, list):
        raise ValueError("development Ground Truth has no scenarios")
    matches = [
        item
        for item in scenarios
        if isinstance(item, Mapping) and item.get("id") == scenario_id
    ]
    if len(matches) != 1:
        raise ValueError(f"scenario {scenario_id!r} is not uniquely frozen")
    return {str(key): copy.deepcopy(value) for key, value in matches[0].items()}


def knowledge_type_for_scenario(scenario: Mapping[str, object]) -> str:
    family = str(scenario.get("family", ""))
    try:
        return KNOWLEDGE_TYPE_BY_FAMILY[family]
    except KeyError as exc:
        raise ValueError(f"unsupported SAP benchmark scenario family: {family!r}") from exc


def context_need_semantics(
    scenario: Mapping[str, object],
    *,
    scope_ref: str,
) -> ContextNeedSemantics:
    """Derive runtime semantics only from scenario demand/family, never evaluator GT."""

    demand = str(scenario.get("demand", "")).strip()
    family = str(scenario.get("family", "")).strip()
    if not demand or not family:
        raise ValueError("scenario requires demand and family")
    return ContextNeedSemantics.from_mapping(
        {
            "subject": f"{family} engineering change",
            "question": demand,
            "objective": demand,
            "scope": {
                "scope_ref": scope_ref,
                "repository_refs": [],
                "path_refs": [],
            },
            "satisfaction": {
                "minimum_relevant": 1,
                "target": 3,
                "priority": 100,
                "min_alignment_score": 0.45,
                "required_capabilities": [],
            },
        }
    )


def write_arm_config(
    template_path: Path,
    target_dir: Path,
    *,
    solr_url: str,
    collection: str,
    context_budget: int,
    candidate_budget: int,
) -> Path:
    payload = yaml.safe_load(template_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("SAP benchmark config template must be a mapping")

    resolution = payload.get("context_resolution")
    profiles = payload.get("context_profiles")
    providers = payload.get("context_providers")
    if not isinstance(resolution, dict) or not isinstance(profiles, dict):
        raise ValueError("SAP benchmark config is missing resolution/profile controls")
    if not isinstance(providers, dict):
        raise ValueError("SAP benchmark config is missing providers")
    resolution["max_candidates_per_provider"] = candidate_budget
    resolution["max_candidates"] = candidate_budget

    developer = profiles.get("developer")
    if not isinstance(developer, dict):
        raise ValueError("SAP benchmark config lacks developer profile")
    limits = developer.get("limits")
    if not isinstance(limits, dict):
        raise ValueError("SAP benchmark developer profile lacks limits")
    limits["max_input_tokens"] = context_budget

    solr = providers.get("solr-knowledge")
    if not isinstance(solr, dict):
        raise ValueError("SAP benchmark config lacks solr-knowledge")
    settings = solr.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("SAP benchmark Solr provider lacks settings")
    backend = settings.get("backend_settings")
    if not isinstance(backend, dict):
        raise ValueError("SAP benchmark Solr provider lacks backend settings")
    backend["url"] = solr_url
    backend["collection"] = collection

    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "config.yaml"
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return target


def retrieval_config() -> RetrievalConfig:
    return RetrievalConfig.from_mapping(
        {
            "dense": {
                "enabled": True,
                "embedding": {
                    "provider": "ollama",
                    "model": "embeddinggemma",
                    "request_batch_size": EMBEDDING_REQUEST_BATCH_SIZE,
                    "timeout_seconds": EMBEDDING_TIMEOUT_SECONDS,
                },
            },
            "hybrid": {"enabled": True, "strategy": "rrf"},
            "reranking": {"enabled": False},
            "ltr": {"enabled": False},
        }
    )


def _runtime_config_fingerprint(
    config: AgentsOrchConfig,
    retrieval: RetrievalConfig,
    *,
    context_budget: int,
) -> str:
    resolution = asdict(config.context_resolution)
    query_planning = config.query_planning.to_mapping()
    profile = config.context_profiles["developer"].to_mapping()
    return sha256_mapping(
        {
            "context_resolution": resolution,
            "context_profile": profile,
            "query_planning": query_planning,
            "retrieval": retrieval.to_mapping(),
            "context_budget": context_budget,
        }
    )


def minimal_catalog(*, knowledge_type: str, context_budget: int) -> LifecycleConfigurationCatalog:
    contract_ref = "sap-benchmark-context-output@1"
    role = RoleProfile(
        id="sap-benchmark-context-role",
        version=1,
        purpose="Resolve one frozen SAP Commerce development scenario without execution",
        context_need_kinds=(knowledge_type,),
        default_discovery="guided",
        default_budget=context_budget,
    )
    stage = StageDefinition(
        id="sap-benchmark-context-resolution",
        role_profile_ref=role.ref,
        execution_policy_ref="sap-benchmark-context-policy",
        outputs=(contract_ref,),
        output_contracts=(
            OutputContract(contract_ref=contract_ref, cardinality="singleton"),
        ),
        completion_gate_refs=("sap-benchmark-context-gate",),
        allowed_outcomes=("completed",),
        schema_version=3,
        max_correction_attempts=0,
        context_need_kinds=(knowledge_type,),
    )
    lifecycle = LifecycleDefinition(
        id="sap-commerce-retrieval-development",
        version=1,
        stages=(stage,),
        transitions=(
            TransitionDefinition(
                from_stage_id=stage.id,
                outcome="completed",
                terminal_status="completed",
            ),
        ),
        entry_stage=stage.id,
    )
    policy = ExecutionPolicy(
        id="sap-benchmark-context-policy",
        selection="required",
        eligible_binding_refs=("sap-benchmark-context-binding",),
        required_capabilities=("sap-benchmark-context-stop",),
    )
    binding = CapabilityBinding(
        id="sap-benchmark-context-binding",
        capabilities=("sap-benchmark-context-stop",),
        implementation_kind="fake_executor",
        availability_probe="sap-benchmark-tripwire",
    )
    contract = ArtifactContract(
        id="sap-benchmark-context-output",
        version=1,
        required_fields=("unused",),
        provenance_required=False,
    )
    gate = GateDefinition(
        id="sap-benchmark-context-gate",
        kind="context",
        aggregation="all",
        input_refs=(contract_ref,),
    )
    return LifecycleConfigurationCatalog(
        lifecycle=lifecycle,
        roles=(role,),
        policies=(policy,),
        contracts=(contract,),
        gates=(gate,),
        bindings=(binding,),
    )


def _seed_context_need(
    *,
    workspace: Path,
    demand: Demand,
    catalog: LifecycleConfigurationCatalog,
    scenario: Mapping[str, object],
    run_id: str,
) -> tuple[DemandRepository, ContextNeed, StageInstance]:
    repository = DemandRepository(workspace, demand.id)
    state = repository.ensure(
        demand=demand,
        lifecycle=catalog.lifecycle,
        run_id=run_id,
        state_schema_version=4,
    )
    stage = StageInstance.create(
        state.lifecycle_instance,
        catalog.lifecycle.entry_stage,
        visit=1,
    )
    state = repository.append(
        event_type="stage.created",
        payload={"stage_instance": stage.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        expected_state_version=state.state_version,
        expected_event_sequence=state.event_sequence,
    )
    knowledge_type = knowledge_type_for_scenario(scenario)
    need = ContextNeed(
        id=f"sap-benchmark-{scenario['id']}",
        demand_id=state.demand_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        kind=knowledge_type,
        requirement="required",
        schema_version=3,
        semantics=context_need_semantics(scenario, scope_ref=stage.id),
        derivation={
            "owner": "sap-commerce-retrieval-v1",
            "source": "frozen-development-scenario-demand",
        },
        provenance={
            "derived_from": "scenario-demand",
            "benchmark_scenario": str(scenario["id"]),
        },
    )
    repository.append(
        event_type="context.need.recorded",
        payload={"context_need": need.to_mapping()},
        run_id=run_id,
        lifecycle_instance_id=state.lifecycle_instance.id,
        stage_instance_id=stage.id,
        causation_id=stage.id,
    )
    return repository, need, stage


def _latest_resolution_audit(
    repository: DemandRepository, run_id: str
) -> dict[str, object] | None:
    receipt_dir = repository.directory / "runs" / run_id / "receipts"
    if not receipt_dir.is_dir():
        return None
    candidates = sorted(receipt_dir.glob("context-resolution-audit_*.json"))
    if not candidates:
        return None
    return repository.read_context_resolution_audit(
        run_id=run_id,
        resolution_ref=candidates[-1].stem,
    )


def _context_view(repository: DemandRepository) -> dict[str, object] | None:
    views = [
        event
        for event in repository.events.read_all()
        if event.type == "context.view.recorded"
    ]
    if not views:
        return None
    raw = views[-1].payload.get("context_view")
    if not isinstance(raw, Mapping):
        return None
    return {str(key): copy.deepcopy(value) for key, value in raw.items()}


def _executor_proof(
    repository: DemandRepository,
    *,
    run_id: str,
    executor_calls: int,
) -> dict[str, object]:
    run_dir = repository.directory / "runs" / run_id
    executions = (
        tuple((run_dir / "executions").glob("*.json"))
        if (run_dir / "executions").is_dir()
        else ()
    )
    results = (
        tuple((run_dir / "results").glob("*.json"))
        if (run_dir / "results").is_dir()
        else ()
    )
    execution_events = [
        event.type
        for event in repository.events.read_all()
        if event.type == "execution.recorded"
    ]
    proof = {
        "executor_calls": executor_calls,
        "execution_envelopes": [path.name for path in executions],
        "execution_results": [path.name for path in results],
        "execution_recorded_events": execution_events,
    }
    if executor_calls or executions or results or execution_events:
        raise AssertionError("SAP context benchmark crossed the executor boundary")
    return proof


def _all_plan_audits(
    repository: DemandRepository, run_id: str
) -> list[dict[str, object]]:
    directory = repository.directory / "runs" / run_id / "context-query-plans"
    if not directory.is_dir():
        return []
    records: list[dict[str, object]] = []
    for path in sorted(directory.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            records.append(raw)
    return records


def index_arm(
    *,
    workspace: Path,
    repository_id: str,
    revision: str,
    arm: str,
    solr_url: str,
    collection: str,
    config: AgentsOrchConfig,
    context_budget: int,
    source_checksum: str,
    index_max_files: int,
    index_max_file_bytes: int,
    index_max_total_bytes: int,
) -> tuple[dict[str, object], SapBenchmarkArmControls]:
    packs = () if arm == GENERIC_ARM else (SapCommerceKnowledgePack(),)
    base_index_config = RepositoryIndexConfig(
        max_files=index_max_files,
        max_file_bytes=index_max_file_bytes,
        max_total_bytes=index_max_total_bytes,
    )
    runtime = prepare_repository_index_runtime(
        workspace,
        repository=repository_id,
        branch=None,
        revision=revision,
        knowledge_packs=packs,
        base_config=base_index_config,
    )
    actual_index_limits = (
        runtime.indexer.config.max_files,
        runtime.indexer.config.max_file_bytes,
        runtime.indexer.config.max_total_bytes,
    )
    expected_index_limits = (
        index_max_files,
        index_max_file_bytes,
        index_max_total_bytes,
    )
    if actual_index_limits != expected_index_limits:
        raise ValueError(
            "benchmark indexing capacity drift: "
            f"{actual_index_limits!r} != {expected_index_limits!r}"
        )
    retrieval = retrieval_config()
    if DEFAULT_RRF_K != RRF_K:
        raise ValueError(
            f"runtime RRF identity drift: {DEFAULT_RRF_K} != frozen benchmark {RRF_K}"
        )
    settings = SolrSettings.from_mapping(
        {
            "url": solr_url,
            "collection": collection,
            "projection_version": "3",
            "diagnostic_candidate_window": 200,
        }
    )
    store = SolrIndexStore(
        UrllibSolrTransport(settings),
        settings,
        embedding_provider=solr_embedding_provider(retrieval),
    )
    store.validate_schema(require_vectors=True)
    bound = bind_indexing_contract_store(store, runtime.indexer)
    started = time.monotonic()
    result = SolrKnowledgeIndex(bound, runtime.indexer).rebuild(workspace)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    snapshot = result.snapshot
    if snapshot.revision != revision:
        raise ValueError("indexed snapshot revision drift")
    if snapshot.projection_fingerprint is None:
        raise ValueError("indexed snapshot lacks Projection fingerprint")
    if (
        snapshot.embedding_provider is None
        or snapshot.embedding_model is None
        or snapshot.embedding_serializer_mode is None
        or snapshot.embedding_serializer_version is None
        or snapshot.embedding_serializer_fingerprint is None
    ):
        raise ValueError("hybrid snapshot lacks embedding identity")

    active = runtime.active_knowledge_packs
    runtime_fp = _runtime_config_fingerprint(
        config,
        retrieval,
        context_budget=context_budget,
    )
    serializer = (
        f"{snapshot.embedding_serializer_mode}@{snapshot.embedding_serializer_version}:"
        f"{snapshot.embedding_serializer_fingerprint}"
    )
    embedding = retrieval.dense.embedding
    if embedding.request_batch_size is None or embedding.timeout_seconds is None:
        raise ValueError("SAP benchmark embedding transport controls must be explicit")
    controls = SapBenchmarkArmControls(
        arm=arm,
        corpus_repository=repository_id,
        corpus_revision=revision,
        source_corpus_checksum=source_checksum,
        canonical_corpus_checksum=snapshot.corpus_checksum,
        backend="solr",
        retrieval_mode="hybrid",
        lexical_enabled=True,
        dense_enabled=True,
        hybrid_enabled=True,
        fusion_strategy="rrf",
        rrf_k=RRF_K,
        candidate_budget=CANDIDATE_BUDGET,
        index_max_files=runtime.indexer.config.max_files,
        index_max_file_bytes=runtime.indexer.config.max_file_bytes,
        index_max_total_bytes=runtime.indexer.config.max_total_bytes,
        embedding_provider=snapshot.embedding_provider,
        embedding_model=snapshot.embedding_model,
        embedding_request_batch_size=embedding.request_batch_size,
        embedding_timeout_seconds=int(embedding.timeout_seconds),
        embedding_serializer=serializer,
        projection_version=snapshot.projection_version,
        projection_fingerprint=snapshot.projection_fingerprint,
        runtime_config_fingerprint=runtime_fp,
        context_budget=context_budget,
        reranking_enabled=False,
        inference_enabled=False,
        executor_enabled=False,
        active_knowledge_packs=active,
        indexing_fingerprint=runtime.fingerprint,
    )
    return (
        {
            "arm": arm,
            "collection": collection,
            "runtime": runtime.to_mapping(),
            "snapshot": snapshot.to_solr(),
            "sync": result.to_mapping(),
            "timings": {
                "indexing_elapsed_ms": elapsed_ms,
                "backend_duration_ms": result.duration_ms,
            },
        },
        controls,
    )


def execute_context(
    *,
    workspace: Path,
    agentsorch_root: Path,
    repository_id: str,
    revision: str,
    scenario: Mapping[str, object],
    arm: str,
    config: AgentsOrchConfig,
    controls: SapBenchmarkArmControls,
) -> dict[str, object]:
    knowledge_type = knowledge_type_for_scenario(scenario)
    catalog = minimal_catalog(
        knowledge_type=knowledge_type,
        context_budget=controls.context_budget,
    )
    demand = Demand.from_request(
        UserRequest(text=str(scenario["demand"]), repo=repository_id)
    )
    run_id = f"sap-benchmark-{arm}-" + uuid.uuid4().hex[:12]
    repository, need, _stage = _seed_context_need(
        workspace=workspace,
        demand=demand,
        catalog=catalog,
        scenario=scenario,
        run_id=run_id,
    )
    resolver = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
        knowledge_manifest=config.repository_knowledge,
    )
    follow_up_policy = ContextFollowUpPolicy(enabled=True)
    coordinator = GovernedQueryPlanningCoordinator(
        workspace=workspace,
        audit_store=repository,
        run_id=run_id,
        demand_ref=demand.id,
        inference=None,
    )
    runtime = ConfiguredLifecycleRuntime(
        workspace,
        catalog,
        follow_up_policy=follow_up_policy,
        follow_up_planner=coordinator,
    )
    executor = TripwireExecutor()
    started = time.monotonic()
    result = runtime.advance(
        demand=demand,
        sources=(),
        run_id=run_id,
        executor=executor,
        binding_availability={"sap-benchmark-context-binding": False},
        context_resolver=resolver,
    )
    elapsed_ms = int((time.monotonic() - started) * 1000)
    if result.state is None:
        raise AssertionError("SAP benchmark lifecycle admission unexpectedly failed")

    state = DemandRepository(workspace, demand.id).current()
    resolution_audit = _latest_resolution_audit(repository, run_id)
    view = _context_view(repository)
    executor_proof = _executor_proof(
        repository,
        run_id=run_id,
        executor_calls=executor.calls,
    )
    current_need = next(
        (
            item
            for item in state.context_need_refs
            if item.get("id") == need.id
        ),
        None,
    )
    if current_need is None:
        raise AssertionError("SAP benchmark ContextNeed disappeared from canonical state")

    return {
        "schema_version": 1,
        "benchmark": "sap-commerce-retrieval-v1",
        "scenario_id": str(scenario["id"]),
        "arm": arm,
        "run_id": run_id,
        "identity": {
            "agentsorch_commit": git_output(agentsorch_root, "rev-parse", "HEAD"),
            "corpus_repository": repository_id,
            "corpus_revision": revision,
            "source_corpus_checksum": controls.source_corpus_checksum,
        },
        "arm_controls": controls.to_mapping(),
        "context_need": need.to_mapping(),
        "production_audits": {
            "context_query_plans": _all_plan_audits(repository, run_id),
            "context_resolution": copy.deepcopy(resolution_audit),
        },
        "final_state": {
            "demand_status": state.demand_status,
            "context_needs": [copy.deepcopy(item) for item in state.context_need_refs],
            "context_view": copy.deepcopy(view),
            **executor_proof,
        },
        "timings": {"context_execution_elapsed_ms": elapsed_ms},
    }


def verify_frozen_source(
    workspace: Path,
    *,
    revision: str,
    git_root_tree: str,
    source_checksum: str,
) -> None:
    actual_revision = git_output(workspace, "rev-parse", "HEAD")
    if actual_revision != revision:
        raise ValueError(
            f"frozen SAP corpus revision drift: {actual_revision!r} != {revision!r}"
        )
    actual_tree = git_output(workspace, "rev-parse", "HEAD^{tree}")
    if actual_tree != git_root_tree:
        raise ValueError("frozen SAP corpus root tree drift")
    actual_checksum = source_tree_checksum(actual_tree)
    if actual_checksum != source_checksum:
        raise ValueError("frozen SAP source corpus checksum drift")
