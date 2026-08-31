from __future__ import annotations

import json
from pathlib import Path
from dataclasses import fields, replace

import pytest

from agentsorch.configuration import AgentsOrchConfig, load_config
from agentsorch.context import ContextBuilder
from agentsorch.context.resolution import (
    BootstrapContextResolutionAdapter,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionInput,
    ContextResolutionRequest,
    ContextResolutionRequirement,
    ContextResolver,
    build_query_terms,
    evaluate_context_quality,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.runtime import Runtime
from agentsorch.schemas import validate
from agentsorch.state import load_run_state, replay_run


BENCHMARK_002_PRECISION_BASELINE = 5 / 7


class LegacyCompatibilityProvider:
    adapter_id = "legacy-compatibility"

    def __init__(self) -> None:
        self.requests: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        assert request.step is not None
        assert request.state is not None
        self.requests.append(request)
        return ContextProviderResult(
            provider=definition.id,
            status="not_found",
            metadata={
                "objective": request.step.objective,
                "relevant_files": list(request.state.relevant_files),
            },
        )


class NativeCompatibilityProbeProvider:
    adapter_id = "native-compatibility-probe"

    def __init__(self) -> None:
        self.requests: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.requests.append(request)
        return ContextProviderResult(provider=definition.id, status="not_found")


def _write_benchmark_002_corpus(root: Path) -> None:
    files = {
        "src/payments/client.py": """
class PaymentClient:
    def request(self, method: str, status: int, idempotency_key: str | None = None) -> int:
        return status
""",
        "src/payments/retry_policy.py": """
RETRYABLE = {429, 502, 503}

def should_retry(status: int) -> bool:
    return status in RETRYABLE
""",
        "tests/test_payments.py": """
def test_payment_retry_policy():
    assert True
""",
        "docs/business-rules/payment-retries.md": """
# Payment retry business rules
Payment retry is allowed for 429, 502 and 503. A POST requires an idempotency key.
""",
        "docs/adr/retry-backoff.md": """
# Retry backoff decision
Use exponential backoff for payment retries. Keep the sleeper injectable for tests.
""",
        "legacy/old_payment_client.py": """
# Legacy only: retry payment calls five times with fixed sleep.
RETRYABLE = {500, 502, 503, 504}
""",
        "README.md": "Payment service example repository.\n",
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.strip() + "\n", encoding="utf-8")


def _app(root: Path) -> tuple[AgentsOrchConfig, Planner, Runtime]:
    config = load_config(root, include_global=False)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    builder = ContextBuilder(root, config.context_profiles)
    runtime = Runtime(workspace=root, config=config, context_builder=builder)
    return config, planner, runtime


def test_query_builder_is_deterministic_and_keeps_identifiers(tmp_path: Path) -> None:
    config, planner, _ = _app(tmp_path)
    request = UserRequest(text="Implement retry policy for PaymentClient without changing legacy code")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    state = CanonicalContextState.initial(run_id="run-test", demand=demand, plan=plan)

    terms = build_query_terms(demand=demand, state=state, limit=16)

    assert "retry" in terms
    assert "PaymentClient" in terms
    assert "Payment" in terms
    assert "Client" in terms
    assert len(terms) <= config.context_resolution.max_query_terms


def test_benchmark_002_offline_regression_discovers_authoritative_context(
    tmp_path: Path,
) -> None:
    _write_benchmark_002_corpus(tmp_path)
    config, planner, _ = _app(tmp_path)
    request = UserRequest(
        text="Implement the payment client retry policy with idempotency and backoff"
    )
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    state = CanonicalContextState.initial(run_id="run-test", demand=demand, plan=plan)
    profile = config.context_profiles[plan.steps[0].profile]
    resolver = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
    )

    report = resolver.resolve(
        demand=demand,
        step=plan.steps[0],
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )

    selected_sources = {item.source for item in report.selected}
    assert any(item.knowledge_type == "business_rules" for item in report.selected)
    assert any(item.knowledge_type == "decisions" for item in report.selected)

    relevant_sources = {
        "src/payments/client.py",
        "src/payments/retry_policy.py",
        "tests/test_payments.py",
        "docs/business-rules/payment-retries.md",
        "docs/adr/retry-backoff.md",
    }
    assert relevant_sources <= selected_sources
    quality = evaluate_context_quality(report, relevant_sources=relevant_sources)
    assert quality.recall == 1.0
    assert quality.precision >= BENCHMARK_002_PRECISION_BASELINE

    legacy = [
        item
        for result in report.provider_results
        for item in result.candidates
        if item.source == "legacy/old_payment_client.py"
    ]
    assert legacy
    composed_legacy = [
        item for item in report.selected if item.source == "legacy/old_payment_client.py"
    ]
    if composed_legacy:
        evaluations = {item.candidate_id: item for item in report.evaluations}
        assert all(evaluations[item.id].trust == 0 for item in composed_legacy)


def test_bootstrap_adapter_and_neutral_input_select_identical_evidence(
    tmp_path: Path,
) -> None:
    _write_benchmark_002_corpus(tmp_path)
    config, planner, _ = _app(tmp_path)
    request = UserRequest(
        text="Implement the payment client retry policy with idempotency and backoff"
    )
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    step = plan.steps[0]
    state = CanonicalContextState.initial(run_id="run-equivalence", demand=demand, plan=plan)
    profile = config.context_profiles[step.profile]
    resolver = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
    )

    bootstrap = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )
    neutral_input = BootstrapContextResolutionAdapter.to_input(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )
    neutral = resolver.resolve_input(neutral_input)

    assert neutral.query == bootstrap.query
    assert neutral.selected == bootstrap.selected
    assert neutral.coverage == bootstrap.coverage
    assert [item.status for item in neutral.provider_results] == [
        item.status for item in bootstrap.provider_results
    ]


def test_bootstrap_adapter_preserves_explicit_profile_provider_selection(
    tmp_path: Path,
) -> None:
    config, planner, _ = _app(tmp_path)
    request = UserRequest(text="Preserve bootstrap provider compatibility")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    step = plan.steps[0]
    state = CanonicalContextState.initial(
        run_id="run-bootstrap-provider-selection",
        demand=demand,
        plan=plan,
    )
    profile = replace(
        config.context_profiles[step.profile],
        providers=("explicit-profile-provider",),
    )

    resolution_input = BootstrapContextResolutionAdapter.to_input(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )

    assert resolution_input.provider_ids == ("explicit-profile-provider",)


def test_bootstrap_provider_request_preserves_legacy_step_and_state(
    tmp_path: Path,
) -> None:
    config, planner, _ = _app(tmp_path)
    request = UserRequest(text="Inspect legacy provider compatibility")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    step = plan.steps[0]
    state = replace(
        CanonicalContextState.initial(
            run_id="run-legacy-provider", demand=demand, plan=plan
        ),
        relevant_files=("src/legacy_provider.py",),
    ).with_checksum()
    provider = LegacyCompatibilityProvider()
    register_context_provider_adapter(provider)
    definition = ContextProviderDefinition(
        id="legacy-provider",
        adapter=provider.adapter_id,
        capabilities=("discovery",),
    )
    resolver = ContextResolver(
        providers={definition.id: definition},
        policy=replace(
            config.context_resolution,
            providers=(definition.id,),
            max_targeted_passes=0,
        ),
    )

    report = resolver.resolve(
        demand=demand,
        step=step,
        state=state,
        profile=replace(
            config.context_profiles[step.profile], providers=(definition.id,)
        ),
        workspace=tmp_path,
        revision="fixture-revision",
    )

    assert report.provider_results[0].metadata == {
        "objective": step.objective,
        "relevant_files": ["src/legacy_provider.py"],
    }
    assert provider.requests[0].step is step
    assert provider.requests[0].state is state


def test_lifecycle_neutral_provider_request_leaves_bootstrap_fields_empty(
    tmp_path: Path,
) -> None:
    config = load_config(tmp_path, include_global=False)
    provider = NativeCompatibilityProbeProvider()
    register_context_provider_adapter(provider)
    definition = ContextProviderDefinition(
        id="native-provider",
        adapter=provider.adapter_id,
        capabilities=("discovery",),
    )
    resolution_input = ContextResolutionInput(
        demand=Demand(
            id="demand-native-provider",
            goal="Inspect lifecycle-native provider request",
        ),
        request_ref="native-provider-request",
        workspace=tmp_path,
        revision="fixture-revision",
        provider_ids=(definition.id,),
        knowledge_types=("code",),
    )
    resolver = ContextResolver(
        providers={definition.id: definition},
        policy=replace(
            config.context_resolution,
            providers=(definition.id,),
            max_targeted_passes=0,
        ),
    )

    resolver.resolve_input(resolution_input)

    assert len(provider.requests) == 1
    assert provider.requests[0].step is None
    assert provider.requests[0].state is None


def test_scope_query_inputs_change_intent_without_searching_opaque_scope_ref(
    tmp_path: Path,
) -> None:
    config = load_config(tmp_path, include_global=False)
    resolver = ContextResolver(
        providers={},
        policy=replace(config.context_resolution, enabled=False, providers=()),
    )
    base = ContextResolutionInput(
        demand=Demand(id="demand-scoped-query", goal="Prepare governed work"),
        request_ref="scoped-query",
        workspace=tmp_path,
        revision="fixture-revision",
        provider_ids=(),
        knowledge_types=("code",),
        requirements=(
            ContextResolutionRequirement(
                id="need-code",
                knowledge_type="code",
                required=True,
            ),
        ),
    )

    unscoped = resolver.resolve_input(base)
    opaque_only = resolver.resolve_input(replace(base, scope_ref="unit-123"))
    scope_a = resolver.resolve_input(
        replace(
            base,
            scope_ref="unit-a",
            scope_query_inputs=("PaymentClient", "retry policy"),
        )
    )
    scope_b = resolver.resolve_input(
        replace(
            base,
            scope_ref="unit-b",
            scope_query_inputs=("BillingRepository", "persistence"),
        )
    )

    assert opaque_only.query == unscoped.query
    assert "unit-123" not in opaque_only.query.terms
    assert scope_a.query != scope_b.query
    assert "PaymentClient" in scope_a.query.exact_terms
    assert "BillingRepository" in scope_b.query.exact_terms
    payment_signal = next(
        item for item in scope_a.query.signals if item.value == "PaymentClient"
    )
    assert payment_signal.type == "exact"
    assert payment_signal.protected
    assert payment_signal.required


def test_provider_request_contract_is_neutral_with_explicit_legacy_fields() -> None:
    assert {item.name for item in fields(ContextResolutionRequest)} == {
        "demand",
        "workspace",
        "revision",
        "query",
        "knowledge_types",
        "max_candidates",
        "mode",
        "references",
        "repository_sources",
        "resolution_depth",
        "required_knowledge_types",
        "evidence_requirements",
        "knowledge_manifest",
        "step",
        "state",
    }
    assert "reusable_evidence_refs" not in {
        item.name for item in fields(ContextResolutionInput)
    }


def test_local_provider_preserves_provenance_redaction_and_scan_audit(tmp_path: Path) -> None:
    source = tmp_path / "src" / "PaymentClient.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "api_key=fixture-sensitive-value\nclass PaymentClient:\n    pass\n",
        encoding="utf-8",
    )
    config, planner, _ = _app(tmp_path)
    request = UserRequest(text="Inspect PaymentClient")
    demand = Demand.from_request(request)
    plan = planner.plan(request)
    state = CanonicalContextState.initial(run_id="run-test", demand=demand, plan=plan)

    report = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
    ).resolve(
        demand=demand,
        step=plan.steps[0],
        state=state,
        profile=config.context_profiles[plan.steps[0].profile],
        workspace=tmp_path,
        revision="fixture-revision",
    )

    candidate = next(item for item in report.selected if item.source == "src/PaymentClient.py")
    assert "fixture-sensitive-value" not in candidate.content
    assert "[REDACTED]" in candidate.content
    assert candidate.revision == "fixture-revision"
    assert candidate.checksum and candidate.checksum.startswith("sha256:")
    provider = report.provider_results[0]
    assert provider.metadata["safe_scan"] == {
        "discovered_files": 1,
        "eligible_files": 1,
        "files_read": 1,
        "bytes_read": source.stat().st_size,
        "skipped": {},
        "truncated": False,
        "truncation_reasons": [],
    }


def test_runtime_resolves_context_before_projection_and_persists_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_benchmark_002_corpus(tmp_path)
    _, planner, runtime = _app(tmp_path)
    request = UserRequest(
        text="Implement the payment client retry policy with idempotency and backoff"
    )
    demand = Demand.from_request(request)
    plan = planner.plan(request)

    result = runtime.execute(demand, plan, dry_run=True)

    assert result.status == "succeeded"
    run = result.run_directory
    resolution_path = run / "context-resolution" / "execute.json"
    assert resolution_path.is_file()
    resolution = json.loads(resolution_path.read_text(encoding="utf-8"))
    assert resolution["schema_version"] == 2
    assert set(resolution["query"]) == {
        "exact_terms",
        "semantic_terms",
        "references",
        "hints",
        "signals",
    }
    assert "protection" in resolution["query_plan"]
    validate("context-resolution.schema.json", resolution)

    legacy_without_signals = json.loads(json.dumps(resolution))
    del legacy_without_signals["query"]["signals"]
    validate("context-resolution.schema.json", legacy_without_signals)

    legacy_without_protection = json.loads(json.dumps(resolution))
    del legacy_without_protection["query_plan"]["protection"]
    validate("context-resolution.schema.json", legacy_without_protection)

    legacy_without_both = json.loads(json.dumps(legacy_without_signals))
    del legacy_without_both["query_plan"]["protection"]
    validate("context-resolution.schema.json", legacy_without_both)
    assert "context_tokens_by_source_type" in resolution["telemetry"]
    assert resolution["metrics"]["selected_count"] > 0
    assert resolution["providers"][0]["provider"] == "local-semantic-code"

    state = load_run_state(run)
    assert "src/payments/client.py" in state.relevant_files
    assert "docs/business-rules/payment-retries.md" in state.relevant_files
    assert "docs/adr/retry-backoff.md" in state.relevant_files
    assert state.evidence

    context = json.loads((run / "contexts" / "execute.json").read_text(encoding="utf-8"))
    sources = {item["source"] for item in context["items"]}
    assert "src/payments/client.py" in sources
    assert "docs/business-rules/payment-retries.md" in sources

    def unexpected_resolution(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("replay must not invoke context providers")

    monkeypatch.setattr(ContextResolver, "resolve", unexpected_resolution)
    assert replay_run(run).checksum == state.checksum

    events = [
        json.loads(line)
        for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    event_types = [event["type"] for event in events]
    assert "context.resolution.started" in event_types
    assert "context.provider.completed" in event_types
    assert "context.resolution.completed" in event_types
    assert event_types.index("context.resolution.completed") < event_types.index(
        "context.projected"
    )
