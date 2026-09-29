from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from agentsorch.configuration import AgentsOrchConfig, load_config
from agentsorch.contracts import Demand, ExecutionResult
from agentsorch.context.query.followup import GovernedQueryPlanningCoordinator
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy
from agentsorch.context.resolution import (
    ContextFollowUpPlanningOutcome,
    ContextFollowUpPolicy,
    ContextNeedSemantics,
    ContextProviderDefinition,
    ContextResolutionPolicy,
    ContextQueryPlan,
    ContextResolutionInput,
    ContextResolutionReport,
    ContextResolver,
    QueryPlanningInput,
    QueryPlanningStrategySelection,
)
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
from agentsorch.knowledge.repository.knowledge import RepositoryKnowledgeManifest
from agentsorch.models import UserRequest


EXPECTED_CORPUS_REVISION = "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
EXPECTED_CORPUS_CHECKSUM = "f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4"
EXPECTED_PROJECTION_FINGERPRINT = (
    "sha256:cfd4a63f85c8e4034bf17f0f82f08a47c717d52e75a9180ffb1eb6cad719e039"
)
EXPECTED_PROVIDER_IDS = ("solr-knowledge", "repository-knowledge", "github-issues")
EXPECTED_MAX_CANDIDATES_PER_PROVIDER = 80
EXPECTED_MAX_CANDIDATES = 100
EXPECTED_MAX_EVIDENCE = 30
EXPECTED_MAX_TARGETED_PASSES = 1
EXPECTED_CONTEXT_TOKENS = 24_000
EXPECTED_NATIVE_QUERY_SIGNALS = 16
EXPECTED_LEGACY_QUERY_TERMS = 20


@dataclass
class TripwireExecutor:
    calls: int = 0

    def execute(self, envelope: object) -> ExecutionResult:
        del envelope
        self.calls += 1
        raise AssertionError("Benchmark 006 native TripwireExecutor was invoked")


@dataclass
class PassiveResolutionObservation:
    initial_query_planning_inputs: list[dict[str, object]] = field(default_factory=list)
    initial_query_plans: list[dict[str, object]] = field(default_factory=list)
    resolution_reports: list[dict[str, object]] = field(default_factory=list)


class ObservedContextResolver(ContextResolver):
    """Transparent benchmark observer at the public resolve_input boundary."""

    def __init__(
        self,
        *,
        providers: dict[str, ContextProviderDefinition],
        policy: ContextResolutionPolicy,
        observation: PassiveResolutionObservation,
        knowledge_manifest: RepositoryKnowledgeManifest | None = None,
    ) -> None:
        super().__init__(
            providers=providers,
            policy=policy,
            knowledge_manifest=knowledge_manifest,
        )
        self._benchmark_observation = observation

    def resolve_input(
        self,
        resolution_input: ContextResolutionInput,
    ) -> ContextResolutionReport:
        observation = self._benchmark_observation
        observation.initial_query_planning_inputs.extend(
            copy.deepcopy(item.to_mapping())
            for item in resolution_input.query_planning_inputs
        )
        observation.initial_query_plans.extend(
            copy.deepcopy(item.to_mapping())
            for item in resolution_input.query_plans
        )
        report = super().resolve_input(resolution_input)
        observation.resolution_reports.append(copy.deepcopy(report.to_mapping()))
        return report


@dataclass
class PassiveFollowUpObservation:
    planning_inputs: list[dict[str, object]] = field(default_factory=list)
    outcomes: list[dict[str, object]] = field(default_factory=list)


@dataclass(frozen=True)
class ObservedGovernedQueryPlanningCoordinator(GovernedQueryPlanningCoordinator):
    """Production coordinator with passive benchmark-only input observation."""

    observation: PassiveFollowUpObservation = field(
        default_factory=PassiveFollowUpObservation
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
        self.observation.planning_inputs.append(
            copy.deepcopy(planning_input.to_mapping())
        )
        outcome = super().plan_follow_up(
            planning_input=planning_input,
            prior_plan=prior_plan,
            selection=selection,
            max_new_signals=max_new_signals,
            inference_allowed=inference_allowed,
        )
        persisted = outcome.persisted_plan
        self.observation.outcomes.append(
            {
                "strategy": outcome.strategy,
                "reason": outcome.reason,
                "fallback_status": outcome.fallback_status,
                "inference_attempted": outcome.inference_attempted,
                "persisted_plan_ref": (
                    persisted.plan_ref if persisted is not None else None
                ),
                "persisted_plan": (
                    persisted.plan.to_mapping() if persisted is not None else None
                ),
            }
        )
        return outcome


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def git_output(repository: Path, *args: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repository), *args),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def load_context_need_fixture(path: Path) -> tuple[dict[str, object], ...]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("native ContextNeed fixture schema_version must be 1")
    raw_needs = payload.get("needs")
    if not isinstance(raw_needs, list) or len(raw_needs) != 2:
        raise ValueError("native ContextNeed fixture must contain exactly two Needs")
    needs: list[dict[str, object]] = []
    for item in raw_needs:
        if (
            not isinstance(item, dict)
            or int(str(item.get("schema_version", 0))) != 3
        ):
            raise ValueError("all native fixture Needs must be schema_version 3")
        needs.append({str(key): value for key, value in item.items()})
    rendered = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if "requested_identifiers" in rendered:
        raise ValueError("native fixture must not contain requested_identifiers")
    return tuple(needs)


def create_temporary_benchmark_config(source_dir: Path, target_dir: Path) -> Path:
    source = source_dir / "config.yaml"
    payload = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("benchmark config must be a YAML mapping")
    expected = copy.deepcopy(payload)
    providers = payload.get("context_providers")
    if not isinstance(providers, dict):
        raise ValueError("benchmark config lacks context_providers")
    solr = providers.get("solr-knowledge")
    if not isinstance(solr, dict):
        raise ValueError("benchmark config lacks solr-knowledge provider")
    settings = solr.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("benchmark config lacks solr settings")
    backend = settings.get("backend_settings")
    if not isinstance(backend, dict):
        raise ValueError("benchmark config lacks Solr backend settings")
    if str(backend.get("projection_version")) != "2":
        raise ValueError("tracked Arm A config no longer selects Projection v2")
    backend["projection_version"] = "3"

    expected_providers = expected["context_providers"]
    assert isinstance(expected_providers, dict)
    expected_solr = expected_providers["solr-knowledge"]
    assert isinstance(expected_solr, dict)
    expected_settings = expected_solr["settings"]
    assert isinstance(expected_settings, dict)
    expected_backend = expected_settings["backend_settings"]
    assert isinstance(expected_backend, dict)
    expected_backend["projection_version"] = "3"

    if payload != expected:
        raise AssertionError(
            "temporary config mutation exceeded projection_version v2->v3"
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "config.yaml"
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return target


def configure_solr_retrieval_arm(
    config_path: Path,
    *,
    mode: str,
    embedding_provider: str = "ollama",
    embedding_model: str = "embeddinggemma",
) -> Path:
    """Add only the neutral retrieval policy to an already isolated temp config."""

    if mode not in {"lexical", "dense", "hybrid"}:
        raise ValueError(f"unsupported Solr retrieval benchmark mode: {mode!r}")
    payload = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("native temporary config must be a YAML mapping")
    providers = payload.get("context_providers")
    if not isinstance(providers, dict):
        raise ValueError("native temporary config lacks context_providers")
    solr = providers.get("solr-knowledge")
    if not isinstance(solr, dict):
        raise ValueError("native temporary config lacks solr-knowledge provider")
    settings = solr.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("native temporary config lacks solr settings")
    before_backend = copy.deepcopy(settings.get("backend_settings"))
    settings["retrieval"] = {
        "dense": {
            "enabled": mode in {"dense", "hybrid"},
            "embedding": {
                "provider": embedding_provider,
                "model": embedding_model,
            },
        },
        "hybrid": {
            "enabled": mode == "hybrid",
            "strategy": "rrf",
        },
        "reranking": {"enabled": False},
        "ltr": {"enabled": False},
    }
    if settings.get("backend_settings") != before_backend:
        raise AssertionError("retrieval arm mutation changed Solr backend settings")
    config_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return config_path



def configure_retrieval_implementation(
    config_path: Path,
    *,
    implementation: str,
) -> None:
    """Select internal or FetchCore serving without changing other benchmark controls."""
    if implementation not in {"internal", "fetchcore"}:
        raise ValueError(
            "BENCHMARK_IMPLEMENTATION must be 'internal' or 'fetchcore'"
        )
    payload = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("benchmark config must be a YAML mapping")
    providers = payload.get("context_providers")
    if not isinstance(providers, dict):
        raise ValueError("benchmark config lacks context_providers")
    solr = providers.get("solr-knowledge")
    if not isinstance(solr, dict):
        raise ValueError("benchmark config lacks solr-knowledge provider")
    settings = solr.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("benchmark config lacks solr settings")
    expected_backend = "solr" if implementation == "internal" else "fetchcore-solr"
    settings["backend"] = expected_backend
    config_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def load_native_config(workspace: Path, config_dir: Path) -> AgentsOrchConfig:
    config = load_config(workspace, config_dir=config_dir, include_global=False)
    assert_frozen_controls(config)
    return config


def assert_frozen_controls(config: AgentsOrchConfig) -> None:
    policy = config.context_resolution
    if tuple(policy.providers) != EXPECTED_PROVIDER_IDS:
        raise ValueError(f"provider set drift: {tuple(policy.providers)!r}")
    developer = config.context_profiles.get("developer")
    if developer is None or tuple(developer.providers) != EXPECTED_PROVIDER_IDS:
        raise ValueError("developer context profile provider set drift")
    if developer.max_input_tokens != EXPECTED_CONTEXT_TOKENS:
        raise ValueError("developer context profile token budget drift")
    expected = {
        "max_query_terms": EXPECTED_LEGACY_QUERY_TERMS,
        "max_candidates_per_provider": EXPECTED_MAX_CANDIDATES_PER_PROVIDER,
        "max_candidates": EXPECTED_MAX_CANDIDATES,
        "max_evidence": EXPECTED_MAX_EVIDENCE,
        "max_targeted_passes": EXPECTED_MAX_TARGETED_PASSES,
    }
    for name, value in expected.items():
        actual = getattr(policy, name)
        if actual != value:
            raise ValueError(
                f"frozen context control drift: {name}={actual!r}, expected {value!r}"
            )
    solr = config.context_providers["solr-knowledge"]
    backend_settings = solr.settings.get("backend_settings", {})
    if not isinstance(backend_settings, Mapping):
        raise ValueError("Solr backend settings are invalid")
    if str(backend_settings.get("projection_version")) != "3":
        raise ValueError("native temporary config must select Projection v3")


def assert_native_defaults() -> None:
    strategy = DeterministicQueryPlanningStrategy()
    if strategy.config.max_query_signals != EXPECTED_NATIVE_QUERY_SIGNALS:
        raise ValueError("native deterministic max_query_signals drift")
    if strategy.planner_policy.translation.enabled:
        raise ValueError("native deterministic planner translation must remain disabled")
    policy = ContextFollowUpPolicy(enabled=True)
    if policy.max_planning_signals != EXPECTED_NATIVE_QUERY_SIGNALS:
        raise ValueError("native follow-up planning signal budget drift")
    if (
        policy.max_observed_signals_per_pass != 4
        or policy.max_inference_attempts != 1
    ):
        raise ValueError("native follow-up defaults drift")
    if policy.strategy.selected != "deterministic":
        raise ValueError("native follow-up default strategy must remain deterministic")


def minimal_catalog() -> LifecycleConfigurationCatalog:
    contract_ref = "benchmark-context-output@1"
    stage = StageDefinition(
        id="benchmark-context-resolution",
        role_profile_ref="benchmark-context-role@1",
        execution_policy_ref="benchmark-context-policy",
        outputs=(contract_ref,),
        output_contracts=(
            OutputContract(contract_ref=contract_ref, cardinality="singleton"),
        ),
        completion_gate_refs=("benchmark-context-gate",),
        allowed_outcomes=("completed",),
        schema_version=3,
        max_correction_attempts=0,
        context_need_kinds=("code", "tests"),
    )
    lifecycle = LifecycleDefinition(
        id="benchmark006-native-context",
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
    role = RoleProfile(
        id="benchmark-context-role",
        version=1,
        purpose="Own Benchmark 006 native ContextNeed resolution only",
        context_need_kinds=("code", "tests"),
        default_discovery="guided",
        default_budget=EXPECTED_CONTEXT_TOKENS,
    )
    policy = ExecutionPolicy(
        id="benchmark-context-policy",
        selection="required",
        eligible_binding_refs=("benchmark-context-binding",),
        required_capabilities=("benchmark-context-stop",),
    )
    binding = CapabilityBinding(
        id="benchmark-context-binding",
        capabilities=("benchmark-context-stop",),
        implementation_kind="fake_executor",
        availability_probe="benchmark006-native-tripwire",
    )
    contract = ArtifactContract(
        id="benchmark-context-output",
        version=1,
        required_fields=("unused",),
        provenance_required=False,
    )
    gate = GateDefinition(
        id="benchmark-context-gate",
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


def build_demand(demand_path: Path, repository: str) -> Demand:
    request = UserRequest(
        text=demand_path.read_text(encoding="utf-8").strip(),
        repo=repository,
    )
    return Demand.from_request(request)


def seed_context_needs(
    *,
    workspace: Path,
    demand: Demand,
    catalog: LifecycleConfigurationCatalog,
    fixture_path: Path,
    run_id: str,
) -> tuple[DemandRepository, tuple[ContextNeed, ...], StageInstance]:
    templates = load_context_need_fixture(fixture_path)
    repository = DemandRepository(workspace, demand.id)
    state = repository.ensure(
        demand=demand,
        lifecycle=catalog.lifecycle,
        run_id=run_id,
        state_schema_version=4,
    )
    if state.stage_instances:
        stage = state.stage_instances[0]
    else:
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
    needs: list[ContextNeed] = []
    for template in templates:
        raw_semantics = copy.deepcopy(template["semantics"])
        if not isinstance(raw_semantics, dict):
            raise ValueError("native fixture semantics must be an object")
        raw_scope = raw_semantics.get("scope")
        if not isinstance(raw_scope, dict):
            raise ValueError("native fixture scope must be an object")
        if raw_scope.get("path_refs"):
            raise ValueError("native fixture must not provide path_refs")
        raw_scope["scope_ref"] = stage.id
        semantics = ContextNeedSemantics.from_mapping(raw_semantics)
        need = ContextNeed(
            id=str(template["id"]),
            demand_id=state.demand_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            kind=str(template["kind"]),
            requirement=str(template["requirement"]),
            derivation=copy.deepcopy(template.get("derivation", {})),
            provenance=copy.deepcopy(template.get("provenance", {})),
            schema_version=3,
            semantics=semantics,
        )
        state = repository.append(
            event_type="context.need.recorded",
            payload={"context_need": need.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=stage.id,
        )
        needs.append(need)
    if len(needs) != 2:
        raise AssertionError("native benchmark must seed exactly two ContextNeeds")
    return repository, tuple(needs), stage


def build_observed_resolver(
    config: AgentsOrchConfig,
    observation: PassiveResolutionObservation,
) -> ObservedContextResolver:
    return ObservedContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
        knowledge_manifest=config.repository_knowledge,
        observation=observation,
    )


def _latest_resolution_audit(
    repository: DemandRepository,
    run_id: str,
) -> dict[str, object] | None:
    receipt_dir = repository.directory / "runs" / run_id / "receipts"
    if not receipt_dir.is_dir():
        return None
    candidates = sorted(receipt_dir.glob("context-resolution-audit_*.json"))
    if not candidates:
        return None
    resolution_ref = candidates[-1].stem
    return repository.read_context_resolution_audit(
        run_id=run_id,
        resolution_ref=resolution_ref,
    )


def _context_view(repository: DemandRepository) -> dict[str, object] | None:
    views = [
        item
        for item in repository.events.read_all()
        if item.type == "context.view.recorded"
    ]
    if not views:
        return None
    raw = views[-1].payload.get("context_view")
    if not isinstance(raw, Mapping):
        return None
    return {str(key): value for key, value in raw.items()}


def _execution_artifacts(
    repository: DemandRepository,
    run_id: str,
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
    events = repository.events.read_all()
    forbidden_event_types = {
        "artifact.approved",
        "artifact.proposed",
        "artifact.validated",
        "execution.recorded",
        "gate.evaluated",
        "lifecycle.completed",
        "lifecycle.terminated",
        "stage.outcome.recorded",
        "transition.applied",
        "transition.use.recorded",
    }
    return {
        "execution_envelopes": [path.name for path in executions],
        "execution_results": [path.name for path in results],
        "execution_recorded_events": sum(
            item.type == "execution.recorded" for item in events
        ),
        "forbidden_lifecycle_events": [
            item.type for item in events if item.type in forbidden_event_types
        ],
        "stage_block_reasons": [
            str(item.payload.get("reason", ""))
            for item in events
            if item.type == "stage.blocked"
        ],
    }


def _all_plan_audits(
    repository: DemandRepository,
    run_id: str,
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


def provider_call_observations(
    report: Mapping[str, object] | None,
) -> list[dict[str, object]]:
    if report is None:
        return []
    raw_providers = report.get("providers", [])
    if not isinstance(raw_providers, list):
        return []
    provider_cumulative: dict[str, int] = {}
    global_cumulative = 0
    observations: list[dict[str, object]] = []
    for index, raw in enumerate(raw_providers):
        if not isinstance(raw, Mapping):
            continue
        provider = str(raw.get("provider", ""))
        metadata = raw.get("metadata", {})
        metadata = metadata if isinstance(metadata, Mapping) else {}
        raw_candidates = raw.get("candidates", [])
        fallback_count = len(raw_candidates) if isinstance(raw_candidates, list) else 0
        admitted = int(str(metadata.get("candidates_admitted", fallback_count)))
        returned = int(str(metadata.get("candidates_returned", fallback_count)))
        provider_before = provider_cumulative.get(provider, 0)
        global_before = global_cumulative
        provider_after = provider_before + admitted
        global_after = global_before + admitted
        provider_cumulative[provider] = provider_after
        global_cumulative = global_after
        remaining = metadata.get("candidate_budget_remaining")
        requested_max = (
            int(str(remaining)) + admitted
            if remaining is not None and str(remaining).lstrip("-").isdigit()
            else None
        )
        observations.append(
            {
                "ordinal": index,
                "context_need_ref": metadata.get("context_need_ref"),
                "provider": provider,
                "mode": raw.get("mode"),
                "status": raw.get("status"),
                "reason": metadata.get("reason"),
                "requested_max_candidates_best_evidence": requested_max,
                "candidates_returned": returned,
                "candidates_admitted": admitted,
                "provider_cumulative_before": provider_before,
                "provider_cumulative_after": provider_after,
                "global_cumulative_before": global_before,
                "global_cumulative_after": global_after,
                "provider_candidate_budget_remaining": remaining,
                "global_candidate_budget_remaining_best_evidence": max(
                    0,
                    EXPECTED_MAX_CANDIDATES - global_after,
                ),
                "directly_observable": {
                    "requested_max_candidates": requested_max is not None,
                    "candidates_returned": "candidates_returned" in metadata,
                    "candidates_admitted": "candidates_admitted" in metadata,
                },
            }
        )
    return observations


def verify_solr_snapshot(solr_index_path: Path) -> dict[str, object]:
    payload = json.loads(solr_index_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("snapshot"), dict):
        raise ValueError("Solr rebuild artifact lacks snapshot")
    snapshot = payload["snapshot"]
    assert isinstance(snapshot, dict)
    checks = {
        "snapshot_revision": EXPECTED_CORPUS_REVISION,
        "corpus_checksum": EXPECTED_CORPUS_CHECKSUM,
        "projection_version": "3",
        "projection_fingerprint": EXPECTED_PROJECTION_FINGERPRINT,
        "snapshot_status": "ready",
    }
    for key, expected in checks.items():
        actual = snapshot.get(key)
        if actual != expected:
            raise ValueError(
                f"frozen Solr snapshot drift: {key}={actual!r}, expected {expected!r}"
            )
    return {str(key): value for key, value in snapshot.items()}


def run_native_context(
    *,
    workspace: Path,
    agentsorch_root: Path,
    config_dir: Path,
    demand_path: Path,
    fixture_path: Path,
    repository_id: str,
    solr_index_path: Path,
    output_dir: Path,
    candidate_budget: int,
) -> Path:
    if candidate_budget != EXPECTED_MAX_CANDIDATES_PER_PROVIDER:
        raise ValueError("Benchmark 006 native candidate budget is frozen at 80")
    assert_native_defaults()
    config = load_native_config(workspace, config_dir)
    snapshot = verify_solr_snapshot(solr_index_path)
    corpus_revision = git_output(workspace, "rev-parse", "HEAD")
    if corpus_revision != EXPECTED_CORPUS_REVISION:
        raise ValueError("corpus revision drift")

    fixture_checksum = sha256_file(fixture_path)
    demand = build_demand(demand_path, repository_id)
    catalog = minimal_catalog()
    run_id = "benchmark006-native-" + uuid.uuid4().hex[:12]
    repository, _needs, _stage = seed_context_needs(
        workspace=workspace,
        demand=demand,
        catalog=catalog,
        fixture_path=fixture_path,
        run_id=run_id,
    )

    resolution_observation = PassiveResolutionObservation()
    resolver = build_observed_resolver(config, resolution_observation)
    follow_up_policy = ContextFollowUpPolicy(enabled=True)
    follow_up_observation = PassiveFollowUpObservation()
    coordinator = ObservedGovernedQueryPlanningCoordinator(
        workspace=workspace,
        audit_store=repository,
        run_id=run_id,
        demand_ref=demand.id,
        inference=None,
        observation=follow_up_observation,
    )
    runtime = ConfiguredLifecycleRuntime(
        workspace,
        catalog,
        follow_up_policy=follow_up_policy,
        follow_up_planner=coordinator,
    )
    executor = TripwireExecutor()
    result = runtime.advance(
        demand=demand,
        sources=(),
        run_id=run_id,
        executor=executor,
        binding_availability={"benchmark-context-binding": False},
        context_resolver=resolver,
    )
    if result.state is None:
        raise AssertionError("native lifecycle admission unexpectedly failed")

    state = DemandRepository(workspace, demand.id).current()
    resolution_audit = _latest_resolution_audit(repository, run_id)
    report: Mapping[str, object] | None = None
    if resolution_audit is not None:
        raw_report = resolution_audit.get("report")
        report = raw_report if isinstance(raw_report, Mapping) else None
    context_view = _context_view(repository)
    execution_artifacts = _execution_artifacts(repository, run_id)
    if executor.calls != 0:
        raise AssertionError("TripwireExecutor must remain unused")
    if (
        execution_artifacts["execution_envelopes"]
        or execution_artifacts["execution_results"]
    ):
        raise AssertionError("context-only stop produced execution audit artifacts")
    if execution_artifacts["execution_recorded_events"]:
        raise AssertionError("context-only stop produced execution.recorded")
    if execution_artifacts["forbidden_lifecycle_events"]:
        raise AssertionError(
            "context-only stop crossed the execution/governance boundary"
        )

    required_needs_resolved = all(
        item.get("requirement") != "required"
        or item.get("status") in {"satisfied", "waived"}
        for item in state.context_need_refs
    )
    if required_needs_resolved:
        if context_view is None:
            raise AssertionError(
                "satisfied required Needs did not produce LifecycleContextView"
            )
        if "required_binding_unavailable" not in execution_artifacts[
            "stage_block_reasons"
        ]:
            raise AssertionError(
                "context-only stop did not block on unavailable binding"
            )
    elif context_view is not None:
        raise AssertionError("unresolved required Need reached LifecycleContextView")

    initial_inputs = copy.deepcopy(
        resolution_observation.initial_query_planning_inputs
    )
    for item in initial_inputs:
        if item.get("requested_identifiers") not in ([], ()):
            raise AssertionError("native lifecycle injected requested_identifiers")

    head = git_output(agentsorch_root, "rev-parse", "HEAD")
    artifact = {
        "schema_version": 1,
        "benchmark": "006-native-context-resolution-v2",
        "run_id": run_id,
        "identity": {
            "agentsorch_commit": head,
            "corpus_path": str(workspace),
            "corpus_repository": repository_id,
            "corpus_revision": corpus_revision,
            "corpus_checksum": snapshot["corpus_checksum"],
            "context_need_fixture_checksum": fixture_checksum,
            "temporary_config_checksum": config.checksum,
        },
        "controls": {
            "projection_version": snapshot["projection_version"],
            "projection_fingerprint": snapshot["projection_fingerprint"],
            "configured_providers": list(config.context_resolution.providers),
            "max_candidates_per_provider": EXPECTED_MAX_CANDIDATES_PER_PROVIDER,
            "max_candidates_per_provider_semantics": (
                "request-global cumulative per-provider admission limit"
            ),
            "max_candidates": EXPECTED_MAX_CANDIDATES,
            "max_candidates_semantics": "request-global candidate admission limit",
            "max_evidence": EXPECTED_MAX_EVIDENCE,
            "max_targeted_passes": EXPECTED_MAX_TARGETED_PASSES,
            "context_projection_tokens": EXPECTED_CONTEXT_TOKENS,
            "legacy_max_query_terms": EXPECTED_LEGACY_QUERY_TERMS,
            "native_initial_max_query_signals": EXPECTED_NATIVE_QUERY_SIGNALS,
            "native_follow_up_max_planning_signals": (
                follow_up_policy.max_planning_signals
            ),
            "native_follow_up_enabled": follow_up_policy.enabled,
            "native_follow_up_max_observed_signals_per_pass": (
                follow_up_policy.max_observed_signals_per_pass
            ),
            "native_follow_up_max_inference_attempts": (
                follow_up_policy.max_inference_attempts
            ),
            "native_follow_up_strategy": follow_up_policy.strategy.selected,
            "native_coordinator_max_query_signals": coordinator.max_query_signals,
            "inference_configured": False,
        },
        "context_needs": [
            copy.deepcopy(item) for item in state.context_need_refs
        ],
        "passive_observation": {
            "source": "passive benchmark observation",
            "production_persisted": False,
            "boundary": "ContextResolver.resolve_input",
            "producer": "ConfiguredLifecycleRuntime",
            "initial_query_planning_inputs": initial_inputs,
            "initial_query_plans": copy.deepcopy(
                resolution_observation.initial_query_plans
            ),
            "follow_up_query_planning_inputs": copy.deepcopy(
                follow_up_observation.planning_inputs
            ),
            "follow_up_outcomes": copy.deepcopy(
                follow_up_observation.outcomes
            ),
        },
        "production_audits": {
            "context_query_plans": _all_plan_audits(repository, run_id),
            "context_resolution": copy.deepcopy(resolution_audit),
        },
        "provider_calls": provider_call_observations(report),
        "final_state": {
            "demand_status": state.demand_status,
            "stage_instances": [
                item.to_mapping() for item in state.stage_instances
            ],
            "context_needs": [
                copy.deepcopy(item) for item in state.context_need_refs
            ],
            "context_view": copy.deepcopy(context_view),
            "executor_calls": executor.calls,
            "execution_envelope_produced": bool(
                execution_artifacts["execution_envelopes"]
            ),
            "execution_result_produced": bool(
                execution_artifacts["execution_results"]
            ),
            "execution_recorded_events": (
                execution_artifacts["execution_recorded_events"]
            ),
            "forbidden_lifecycle_events": copy.deepcopy(
                execution_artifacts["forbidden_lifecycle_events"]
            ),
            "stage_block_reasons": copy.deepcopy(
                execution_artifacts["stage_block_reasons"]
            ),
        },
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "execution.json"
    output_path.write_text(
        json.dumps(
            artifact,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return output_path


def environment_for_native_run(
    *,
    candidate_budget: int,
    solr_url: str,
    solr_collection: str,
) -> dict[str, str]:
    if candidate_budget != EXPECTED_MAX_CANDIDATES_PER_PROVIDER:
        raise ValueError("Benchmark 006 native candidate budget is frozen at 80")
    return {
        "BENCHMARK_CANDIDATE_BUDGET": str(candidate_budget),
        "BENCHMARK_KNOWLEDGE_PROVIDER": "solr-knowledge",
        "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
        "SOLR_URL": solr_url,
        "SOLR_COLLECTION": solr_collection,
    }


def apply_environment(values: Mapping[str, str]) -> None:
    for key, value in values.items():
        os.environ[key] = value
