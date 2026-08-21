from __future__ import annotations

import json
from pathlib import Path
from dataclasses import fields

import pytest

from agentsorch.configuration import AgentsOrchConfig, load_config
from agentsorch.context import ContextBuilder
from agentsorch.context.resolution import (
    BootstrapContextResolutionAdapter,
    ContextResolutionRequest,
    ContextResolver,
    build_query_terms,
    evaluate_context_quality,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.runtime import Runtime
from agentsorch.schemas import validate
from agentsorch.state import load_run_state, replay_run


BENCHMARK_002_PRECISION_BASELINE = 5 / 7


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


def test_provider_request_contract_contains_only_retrieval_neutral_fields() -> None:
    assert {item.name for item in fields(ContextResolutionRequest)} == {
        "demand",
        "workspace",
        "revision",
        "query",
        "knowledge_types",
        "max_candidates",
        "mode",
        "references",
        "resolution_depth",
        "required_knowledge_types",
        "evidence_requirements",
        "knowledge_manifest",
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
