from __future__ import annotations

import ast
import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from agentsorch.configuration import load_config
from agentsorch.context.query.followup import GovernedQueryPlanningCoordinator
from agentsorch.context.resolution import (
    ContextFollowUpPolicy,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    EvidenceCandidate,
    EvidenceRelationship,
    register_context_provider_adapter,
)
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
from agentsorch.lifecycle.state import DemandRepository

from harness import (
    EXPECTED_NATIVE_QUERY_SIGNALS,
    ObservedContextResolver,
    ObservedGovernedQueryPlanningCoordinator,
    PassiveFollowUpObservation,
    PassiveResolutionObservation,
    TripwireExecutor,
    _all_plan_audits,
    assert_native_defaults,
    build_demand,
    configure_solr_retrieval_arm,
    create_temporary_benchmark_config,
    environment_for_native_run,
    load_context_need_fixture,
    minimal_catalog,
    seed_context_needs,
)
from validate import FROZEN_PROVIDERS, validate as validate_native_artifact


HERE = Path(__file__).resolve().parent
BENCHMARK_ROOT = HERE.parent
FIXTURE = HERE / "context-needs.json"
DEMAND = BENCHMARK_ROOT / "demand.txt"
ARM_A_CONFIG = BENCHMARK_ROOT / "config" / "config.yaml"


class SyntheticProvider:
    adapter_id = "benchmark006-native-synthetic"

    def __init__(
        self,
        *,
        satisfy: bool = True,
        follow_up_recovery: bool = False,
    ) -> None:
        self.satisfy = satisfy
        self.follow_up_recovery = follow_up_recovery
        self.requests: list[ContextResolutionRequest] = []

    @staticmethod
    def _candidate(
        definition: ContextProviderDefinition,
        *,
        knowledge_type: str,
        source: str,
        content: str,
        symbol: str,
        implementation: bool = False,
        relationship_type: str | None = None,
    ) -> EvidenceCandidate:
        capabilities = ("implementation",) if implementation else ()
        capability_sources = (
            {"implementation": "provider_declared"} if implementation else {}
        )
        return EvidenceCandidate(
            id=f"synthetic-{knowledge_type}-{symbol}",
            provider=definition.id,
            source=source,
            source_ref=source,
            knowledge_type=knowledge_type,
            content=content,
            score=1.0,
            query_alignment_score=1.0,
            capabilities=capabilities,
            capability_sources=capability_sources,
            metadata={"symbols": [symbol]},
            resolved_via_relationships=(
                (
                    EvidenceRelationship(
                        type=relationship_type,
                        target=source,
                        provider=definition.id,
                        discovered_from=source,
                    ),
                )
                if relationship_type is not None
                else ()
            ),
        )

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.requests.append(request)
        kind = request.evidence_requirements[0].knowledge_type
        candidates: tuple[EvidenceCandidate, ...]
        if not self.satisfy and not self.follow_up_recovery:
            candidates = ()
        elif (
            kind == "code"
            and self.follow_up_recovery
            and request.mode == "discovery"
        ):
            candidates = (
                self._candidate(
                    definition,
                    knowledge_type="code",
                    source="src/example/nearby.py",
                    content="def observed_service(): pass",
                    symbol="observed_service",
                    implementation=False,
                ),
            )
        elif kind == "code":
            candidates = (
                self._candidate(
                    definition,
                    knowledge_type="code",
                    source="src/example/service.py",
                    content="def existing_service(): pass",
                    symbol="existing_service",
                    implementation=True,
                    relationship_type="implements",
                ),
            )
        else:
            candidates = (
                self._candidate(
                    definition,
                    knowledge_type="tests",
                    source="tests/test_example.py",
                    content="def test_existing_service(): pass",
                    symbol="test_existing_service",
                    relationship_type="tests",
                ),
            )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=candidates,
            mode=request.mode,
        )


def _synthetic_resolver(
    tmp_path: Path,
    observation: PassiveResolutionObservation,
    provider: SyntheticProvider,
    *,
    max_candidates_per_provider: int = 80,
) -> ObservedContextResolver:
    register_context_provider_adapter(provider, replace=True)
    base = load_config(tmp_path, include_global=False)
    policy = replace(
        base.context_resolution,
        providers=("synthetic",),
        allow_network=False,
        max_candidates_per_provider=max_candidates_per_provider,
        max_candidates=100,
        max_evidence=30,
        max_targeted_passes=1,
    )
    return ObservedContextResolver(
        providers={
            "synthetic": ContextProviderDefinition(
                id="synthetic",
                adapter=provider.adapter_id,
                capabilities=(
                    "discovery",
                    "structured",
                    "code",
                    "implementation",
                    "tests",
                ),
            )
        },
        policy=policy,
        observation=observation,
    )


def _seed_and_advance(
    tmp_path: Path,
    *,
    provider: SyntheticProvider,
    max_candidates_per_provider: int = 80,
) -> dict[str, object]:
    catalog = minimal_catalog()
    demand = build_demand(DEMAND, "oalangomes/Synthetic")
    run_id = "synthetic-native"
    repository, needs, _stage = seed_context_needs(
        workspace=tmp_path,
        demand=demand,
        catalog=catalog,
        fixture_path=FIXTURE,
        run_id=run_id,
    )
    resolution_observation = PassiveResolutionObservation()
    resolver = _synthetic_resolver(
        tmp_path,
        resolution_observation,
        provider,
        max_candidates_per_provider=max_candidates_per_provider,
    )
    follow_up_policy = ContextFollowUpPolicy(enabled=True)
    follow_up_observation = PassiveFollowUpObservation()
    coordinator = ObservedGovernedQueryPlanningCoordinator(
        workspace=tmp_path,
        audit_store=repository,
        run_id=run_id,
        demand_ref=demand.id,
        inference=None,
        observation=follow_up_observation,
    )
    runtime = ConfiguredLifecycleRuntime(
        tmp_path,
        catalog,
        follow_up_policy=follow_up_policy,
        follow_up_planner=coordinator,
    )
    executor = TripwireExecutor()
    advanced = runtime.advance(
        demand=demand,
        sources=(),
        run_id=run_id,
        executor=executor,
        binding_availability={"benchmark-context-binding": False},
        context_resolver=resolver,
    )
    return {
        "catalog": catalog,
        "demand": demand,
        "repository": repository,
        "needs": needs,
        "resolver": resolver,
        "resolution_observation": resolution_observation,
        "follow_up_policy": follow_up_policy,
        "coordinator": coordinator,
        "follow_up_observation": follow_up_observation,
        "executor": executor,
        "advanced": advanced,
        "provider": provider,
    }


def test_fixture_is_exactly_two_v3_needs_without_ground_truth_or_observed_aliases() -> None:
    needs = load_context_need_fixture(FIXTURE)
    assert len(needs) == 2
    assert [item["kind"] for item in needs] == ["code", "tests"]
    assert all(item["schema_version"] == 3 for item in needs)
    by_role = {item["provenance"]["benchmark_role"]: item for item in needs}
    implementation = by_role["implementation"]
    tests = by_role["tests"]
    assert implementation["requirement"] == "required"
    assert implementation["semantics"]["satisfaction"] == {
        "minimum_relevant": 1,
        "target": 2,
        "priority": 100,
        "min_alignment_score": 0.45,
        "required_capabilities": ["implementation"],
    }
    assert tests["requirement"] == "required"
    assert tests["semantics"]["satisfaction"] == {
        "minimum_relevant": 1,
        "target": 1,
        "priority": 90,
        "min_alignment_score": 0.45,
        "required_capabilities": [],
    }
    assert all(
        item["semantics"]["scope"]["repository_refs"] == []
        and item["semantics"]["scope"]["path_refs"] == []
        and item["derivation"]["source"] == "benchmarks/006/demand.txt"
        for item in needs
    )
    rendered = FIXTURE.read_text(encoding="utf-8")
    for forbidden in (
        "medicationUsageHistoryService.js",
        "medicationUsageController.js",
        "getUsageHistory",
        "MedicationUsageHistoryService",
        '"requested_identifiers"',
    ):
        assert forbidden not in rendered
    demand_text = DEMAND.read_text(encoding="utf-8")
    assert implementation["semantics"]["subject"] in demand_text
    assert tests["semantics"]["subject"].removeprefix("tests for ") in demand_text


def test_public_lifecycle_observer_sees_real_initial_inputs_without_requested_ids(
    tmp_path: Path,
) -> None:
    run = _seed_and_advance(tmp_path, provider=SyntheticProvider())
    observation = run["resolution_observation"]
    assert isinstance(observation, PassiveResolutionObservation)
    observed = observation.initial_query_planning_inputs
    assert len(observed) == 2
    assert all(item["requested_identifiers"] == [] for item in observed)
    assert all(item["observed_signals"] == [] for item in observed)
    assert all(item["prior_pass_evidence_refs"] == [] for item in observed)
    assert all(item["pass_index"] == 0 for item in observed)
    assert all(item["explicit_references"] == [] for item in observed)


def test_native_initial_planner_uses_real_global_budget(tmp_path: Path) -> None:
    assert_native_defaults()
    run = _seed_and_advance(tmp_path, provider=SyntheticProvider())
    observation = run["resolution_observation"]
    assert isinstance(observation, PassiveResolutionObservation)
    plans = observation.initial_query_plans
    assert len(plans) == 2
    signal_counts = [len(item["query"]["signals"]) for item in plans]
    assert all(count <= 8 for count in signal_counts)
    assert sum(signal_counts) <= EXPECTED_NATIVE_QUERY_SIGNALS
    repository = run["repository"]
    assert isinstance(repository, DemandRepository)
    persisted = [
        item["plan"]
        for item in _all_plan_audits(repository, "synthetic-native")
    ]
    assert all(plan in persisted for plan in plans)


def test_follow_up_uses_real_deterministic_coordinator_without_inference(
    tmp_path: Path,
) -> None:
    run = _seed_and_advance(
        tmp_path,
        provider=SyntheticProvider(follow_up_recovery=True),
    )
    policy = run["follow_up_policy"]
    coordinator = run["coordinator"]
    observation = run["follow_up_observation"]
    assert isinstance(policy, ContextFollowUpPolicy)
    assert isinstance(coordinator, GovernedQueryPlanningCoordinator)
    assert isinstance(observation, PassiveFollowUpObservation)
    assert policy.enabled is True
    assert policy.max_observed_signals_per_pass == 4
    assert policy.max_planning_signals == 16
    assert policy.max_inference_attempts == 1
    assert policy.strategy.selected == "deterministic"
    assert coordinator.inference is None
    assert coordinator.max_query_signals == 16
    assert observation.planning_inputs
    assert observation.outcomes
    assert any(
        signal["kind"] == "observed_repository"
        for item in observation.planning_inputs
        for signal in item["observed_signals"]
    )
    assert all(
        not item["inference_attempted"] for item in observation.outcomes
    )


def test_context_view_precedes_binding_unavailable_and_executor_stays_zero(
    tmp_path: Path,
) -> None:
    run = _seed_and_advance(tmp_path, provider=SyntheticProvider())
    repository = run["repository"]
    assert isinstance(repository, DemandRepository)
    events = repository.events.read_all()
    assert any(item.type == "context.view.recorded" for item in events)
    executor = run["executor"]
    assert isinstance(executor, TripwireExecutor)
    assert executor.calls == 0
    assert not any(item.type == "execution.recorded" for item in events)
    assert not any(
        item.type
        in {
            "artifact.approved",
            "artifact.proposed",
            "artifact.validated",
            "gate.evaluated",
            "stage.outcome.recorded",
            "transition.applied",
            "transition.use.recorded",
        }
        for item in events
    )
    assert any(
        item.type == "stage.blocked"
        and item.payload.get("reason") == "required_binding_unavailable"
        for item in events
    )
    run_dir = repository.directory / "runs" / "synthetic-native"
    executions = run_dir / "executions"
    results = run_dir / "results"
    assert not executions.exists() or not tuple(executions.glob("*.json"))
    assert not results.exists() or not tuple(results.glob("*.json"))
    advanced = run["advanced"]
    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"


def test_unresolved_required_need_blocks_before_context_view(
    tmp_path: Path,
) -> None:
    run = _seed_and_advance(
        tmp_path,
        provider=SyntheticProvider(satisfy=False),
    )
    repository = run["repository"]
    assert isinstance(repository, DemandRepository)
    events = repository.events.read_all()
    assert not any(item.type == "context.view.recorded" for item in events)
    executor = run["executor"]
    assert isinstance(executor, TripwireExecutor)
    assert executor.calls == 0
    advanced = run["advanced"]
    assert advanced.state is not None
    assert advanced.state.stage_instances[0].status == "blocked"


def test_request_global_provider_budget_is_not_reset_between_needs_or_passes(
    tmp_path: Path,
) -> None:
    provider = SyntheticProvider()
    run = _seed_and_advance(
        tmp_path,
        provider=provider,
        max_candidates_per_provider=1,
    )
    assert len(provider.requests) == 1
    advanced = run["advanced"]
    state = advanced.state
    assert state is not None
    statuses = {
        item["provenance"]["benchmark_role"]: item["status"]
        for item in state.context_need_refs
    }
    assert statuses["implementation"] == "satisfied"
    assert statuses["tests"] != "satisfied"


def test_temporary_config_changes_only_projection_and_preserves_provider_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = ARM_A_CONFIG.read_bytes()
    target = create_temporary_benchmark_config(ARM_A_CONFIG.parent, tmp_path)
    assert ARM_A_CONFIG.read_bytes() == original
    before = yaml.safe_load(original)
    after = yaml.safe_load(target.read_text(encoding="utf-8"))
    expected = copy.deepcopy(before)
    expected["context_providers"]["solr-knowledge"]["settings"][
        "backend_settings"
    ]["projection_version"] = "3"
    assert after == expected
    monkeypatch.setenv("BENCHMARK_CANDIDATE_BUDGET", "80")
    monkeypatch.setenv("BENCHMARK_KNOWLEDGE_PROVIDER", "solr-knowledge")
    monkeypatch.setenv("BENCHMARK_DIAGNOSTIC_WINDOW", "200")
    monkeypatch.setenv("SOLR_URL", "http://localhost:18983/solr")
    monkeypatch.setenv("SOLR_COLLECTION", "synthetic")
    loaded = load_config(
        tmp_path,
        config_dir=tmp_path,
        include_global=False,
    )
    assert tuple(loaded.context_resolution.providers) == (
        "solr-knowledge",
        "repository-knowledge",
        "github-issues",
    )
    assert tuple(loaded.context_profiles["developer"].providers) == (
        "solr-knowledge",
        "repository-knowledge",
        "github-issues",
    )


@pytest.mark.parametrize(
    ("mode", "dense_enabled", "hybrid_enabled"),
    (
        ("lexical", False, False),
        ("dense", True, False),
        ("hybrid", True, True),
    ),
)
def test_solr_retrieval_arms_change_only_neutral_retrieval_policy(
    tmp_path: Path,
    mode: str,
    dense_enabled: bool,
    hybrid_enabled: bool,
) -> None:
    target_dir = tmp_path / mode
    target = create_temporary_benchmark_config(ARM_A_CONFIG.parent, target_dir)
    before = yaml.safe_load(target.read_text(encoding="utf-8"))
    backend_before = copy.deepcopy(
        before["context_providers"]["solr-knowledge"]["settings"]["backend_settings"]
    )

    configure_solr_retrieval_arm(
        target,
        mode=mode,
        embedding_provider="ollama",
        embedding_model="embeddinggemma",
    )

    after = yaml.safe_load(target.read_text(encoding="utf-8"))
    settings = after["context_providers"]["solr-knowledge"]["settings"]
    assert settings["backend_settings"] == backend_before
    assert settings["retrieval"] == {
        "dense": {
            "enabled": dense_enabled,
            "embedding": {
                "provider": "ollama",
                "model": "embeddinggemma",
            },
        },
        "hybrid": {
            "enabled": hybrid_enabled,
            "strategy": "rrf",
        },
        "reranking": {"enabled": False},
        "ltr": {"enabled": False},
    }



@pytest.mark.parametrize(
    ("mode", "dense_enabled", "hybrid_enabled"),
    (
        ("lexical", False, False),
        ("dense", True, False),
        ("hybrid", True, True),
    ),
)
def test_opensearch_retrieval_arms_change_only_backend_and_neutral_retrieval_policy(
    tmp_path: Path,
    mode: str,
    dense_enabled: bool,
    hybrid_enabled: bool,
) -> None:
    target_dir = tmp_path / mode
    target = create_temporary_benchmark_config(ARM_A_CONFIG.parent, target_dir)
    before = yaml.safe_load(target.read_text(encoding="utf-8"))
    provider_before = copy.deepcopy(
        before["context_providers"]["solr-knowledge"]
    )
    backend_settings_before = copy.deepcopy(provider_before["settings"]["backend_settings"])

    payload = yaml.safe_load(target.read_text(encoding="utf-8"))
    provider = payload["context_providers"]["solr-knowledge"]
    provider["settings"]["backend"] = "opensearch"
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    configure_solr_retrieval_arm(
        target,
        mode=mode,
        embedding_provider="ollama",
        embedding_model="embeddinggemma",
    )

    after = yaml.safe_load(target.read_text(encoding="utf-8"))
    provider_after = after["context_providers"]["solr-knowledge"]
    settings = provider_after["settings"]

    assert settings["backend"] == "opensearch"
    assert settings["backend_settings"] == backend_settings_before
    assert settings["retrieval"] == {
        "dense": {
            "enabled": dense_enabled,
            "embedding": {
                "provider": "ollama",
                "model": "embeddinggemma",
            },
        },
        "hybrid": {
            "enabled": hybrid_enabled,
            "strategy": "rrf",
        },
        "reranking": {"enabled": False},
        "ltr": {"enabled": False},
    }
    assert provider_after["adapter"] == provider_before["adapter"]
    assert provider_after["enabled"] == provider_before["enabled"]


def test_execution_modules_do_not_import_validator_or_ground_truth() -> None:
    for filename in ("run.py", "harness.py"):
        source = (HERE / filename).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.append(node.module or "")
        assert not any(name.endswith("validate") for name in imported)
        assert "ground-truth.json" not in source
        assert "ground_truth.json" not in source


def test_harness_uses_public_advance_and_not_legacy_or_private_entrypoints() -> None:
    source = (HERE / "harness.py").read_text(encoding="utf-8")
    assert ".advance(" in source
    assert "._resolve_context(" not in source
    assert "Planner.plan" not in source
    assert "BootstrapContextResolutionAdapter" not in source


def test_candidate_budget_argument_is_frozen() -> None:
    values = environment_for_native_run(
        candidate_budget=80,
        solr_url="http://localhost:8983/solr",
        solr_collection="agentsorch-knowledge",
    )
    assert values["BENCHMARK_CANDIDATE_BUDGET"] == "80"
    with pytest.raises(ValueError, match="frozen at 80"):
        environment_for_native_run(
            candidate_budget=79,
            solr_url="http://localhost:8983/solr",
            solr_collection="agentsorch-knowledge",
        )


def test_native_metric_language_does_not_claim_multi_call_recall_at_80() -> None:
    source = (HERE / "validate.py").read_text(encoding="utf-8")
    assert "Initial GT recovery under frozen native retrieval budgets" in source
    assert "Final GT recovery after bounded follow-up" in source
    assert '"native_final"' in source
    assert "Final Recall@80" not in source


def test_validator_separates_initial_final_recovery_and_false_coverage(
    tmp_path: Path,
) -> None:
    initial_source = "src/example/initial.py"
    follow_up_source = "tests/test_example.py"
    rejected_source = "src/example/rejected.py"
    execution = {
        "context_needs": [
            {
                "id": "implementation-need",
                "provenance": {"benchmark_role": "implementation"},
            },
            {
                "id": "tests-need",
                "provenance": {"benchmark_role": "tests"},
            },
        ],
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [
                        {
                            "provider": "synthetic",
                            "mode": "discovery",
                            "candidates": [
                                {"id": "initial", "source": initial_source},
                                {"id": "rejected", "source": rejected_source},
                            ],
                        },
                        {
                            "provider": "synthetic",
                            "mode": "targeted",
                            "candidates": [
                                {"id": "follow-up", "source": follow_up_source}
                            ],
                        },
                    ],
                    "coverage": {
                        "requirements": [
                            {
                                "requirement_id": "implementation-need",
                                "satisfied_by": [{"source": initial_source}],
                            },
                            {
                                "requirement_id": "tests-need",
                                "satisfied_by": [{"source": follow_up_source}],
                            },
                        ]
                    },
                    "selected": [
                        {"source": initial_source},
                        {"source": follow_up_source},
                    ],
                }
            }
        },
    }
    truth = {
        "ground_truth_sources": [initial_source, follow_up_source],
        "satisfying_sources": {
            "implementation": [initial_source],
            "tests": [follow_up_source],
        },
    }
    execution_path = tmp_path / "execution.json"
    truth_path = tmp_path / "truth.json"
    execution_path.write_text(json.dumps(execution), encoding="utf-8")
    truth_path.write_text(json.dumps(truth), encoding="utf-8")

    _valid, result = validate_native_artifact(execution_path, truth_path)
    metrics = result["metrics"]
    assert metrics["native_initial"]["sources"] == [initial_source]
    assert metrics["native_final"]["sources"] == [
        initial_source,
        follow_up_source,
    ]
    assert metrics["false_coverage_total"] == 0

    execution["production_audits"]["context_resolution"]["report"][
        "coverage"
    ]["requirements"][0]["satisfied_by"] = [{"source": rejected_source}]
    execution_path.write_text(json.dumps(execution), encoding="utf-8")
    _valid, result = validate_native_artifact(execution_path, truth_path)
    assert result["metrics"]["false_coverage"] == {
        "implementation": [rejected_source],
        "tests": [],
    }
    assert result["metrics"]["false_coverage_total"] == 1


def test_validator_rejects_non_policy_providers_and_reports_composition(
    tmp_path: Path,
) -> None:
    execution = {
        "controls": {"configured_providers": FROZEN_PROVIDERS},
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [
                        {
                            "provider": "local-semantic-code",
                            "mode": "discovery",
                            "status": "success",
                            "metadata": {"candidates_admitted": 80},
                        },
                        {
                            "provider": "local",
                            "mode": "discovery",
                            "status": "success",
                            "metadata": {"candidates_admitted": 20},
                        },
                        {
                            "provider": "solr-knowledge",
                            "mode": "discovery",
                            "status": "skipped",
                            "metadata": {
                                "external_call_performed": False,
                                "reason": "global_budget_exhausted",
                            },
                        },
                    ],
                    "need_resolution": {
                        "budget": {
                            "candidates_by_provider": {
                                "local-semantic-code": 80,
                                "local": 20,
                            }
                        }
                    },
                }
            }
        },
    }
    execution_path = tmp_path / "execution.json"
    truth_path = tmp_path / "truth.json"
    execution_path.write_text(json.dumps(execution), encoding="utf-8")
    truth_path.write_text(
        json.dumps({"ground_truth_sources": [], "satisfying_sources": {}}),
        encoding="utf-8",
    )

    valid, result = validate_native_artifact(execution_path, truth_path)

    assert valid is False
    assert result["classification"] == "E / invalid controlled measurement"
    assert result["verdict"]["reason"] == (
        "provider-policy bypass / budget starvation"
    )
    assert result["provider_composition"] == {
        "configured_provider_policy": FROZEN_PROVIDERS,
        "actual_provider_ids_considered": [
            "local-semantic-code",
            "local",
            "solr-knowledge",
        ],
        "actual_provider_calls": ["local-semantic-code", "local"],
        "actual_provider_skips": [
            {
                "provider": "solr-knowledge",
                "status": "skipped",
                "reason": "global_budget_exhausted",
            }
        ],
        "documented_runtime_exceptions": [],
        "unauthorized_provider_ids_considered": [
            "local-semantic-code",
            "local",
        ],
        "unauthorized_provider_calls": ["local-semantic-code", "local"],
    }
    assert result["validity"]["configured_provider_policy_frozen"] is True
    assert (
        result["validity"]["actual_provider_ids_considered_authorized"]
        is False
    )
    assert result["validity"]["actual_provider_calls_authorized"] is False
