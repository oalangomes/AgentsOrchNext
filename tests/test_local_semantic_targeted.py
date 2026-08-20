from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import cast

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextQuery,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    ResolutionMode,
    build_context_query,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.knowledge.backends.local_semantic import LocalSemanticCodeProvider
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, PlanStep


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _contracts() -> tuple[Demand, CanonicalContextState, PlanStep]:
    demand = Demand(id="demand-targeted", goal="Implement get_medication_history with tests")
    state = CanonicalContextState(
        run_id="run-targeted",
        demand_id=demand.id,
        plan_id="plan-targeted",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="retrieve targeted local evidence",
        profile="developer",
        executor="codex",
        max_context_tokens=10_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    return demand, state, step


def _request(
    root: Path,
    *,
    required_knowledge_types: tuple[str, ...] = (),
    knowledge_types: tuple[str, ...] = ("code", "tests", "configuration"),
    mode: ResolutionMode = "targeted",
    max_candidates: int = 2,
) -> ContextResolutionRequest:
    demand, state, step = _contracts()
    return ContextResolutionRequest(
        demand=demand,
        step=step,
        state=state,
        workspace=root,
        revision="fixture-revision",
        query=ContextQuery(
            exact_terms=("get_medication_history",),
            semantic_terms=("medication history",),
        ),
        knowledge_types=knowledge_types,
        max_candidates=max_candidates,
        mode=mode,
        required_knowledge_types=required_knowledge_types,
    )


def _definition() -> ContextProviderDefinition:
    return ContextProviderDefinition(
        id="local-semantic-code",
        adapter="local-semantic-code",
        capabilities=(
            "discovery",
            "code",
            "implementation",
            "tests",
            "configuration",
        ),
        settings={
            "file_patterns": ["*.js", "*.json"],
            "exclude_dirs": [".git"],
            "max_files_scanned": 100,
            "max_file_bytes": 100_000,
            "max_total_bytes": 1_000_000,
            "max_matches": 10,
            "max_expanded_query_terms": 32,
            "context_lines": 0,
            "merge_adjacent_lines": 1,
            "default_knowledge_type": "code",
            "knowledge_type_rules": [
                {"pattern": "tests/**", "knowledge_type": "tests"},
                {"pattern": "docs/**", "knowledge_type": "configuration"},
            ],
            "technical_roles": [
                {
                    "token": "Service",
                    "role": "business_service",
                    "confidence": 0.95,
                }
            ],
        },
    )


def _write_targeted_fixture(root: Path) -> None:
    _write(
        root,
        "docs/postman.json",
        '{"operation": "get_medication_history"}\n',
    )
    _write(
        root,
        "src/medicationUsageHistoryService.js",
        "// medication history service\nexport const history = [];\n",
    )
    _write(
        root,
        "tests/medicationUsageHistoryService.test.js",
        "// medication history authorization test\nit('reads authorized history', () => {});\n",
    )


def test_targeted_local_retrieval_filters_required_knowledge_types_before_top_k(
    tmp_path: Path,
) -> None:
    _write_targeted_fixture(tmp_path)

    result = LocalSemanticCodeProvider().resolve(
        _definition(),
        _request(
            tmp_path,
            required_knowledge_types=("code", "tests"),
            max_candidates=2,
        ),
    )

    returned_types = {candidate.knowledge_type for candidate in result.candidates}
    returned_sources = {candidate.source for candidate in result.candidates}

    assert returned_types == {"code", "tests"}
    assert "src/medicationUsageHistoryService.js" in returned_sources
    assert "tests/medicationUsageHistoryService.test.js" in returned_sources
    assert "docs/postman.json" not in returned_sources
    assert result.metadata["candidates_eligible_by_knowledge_type"] == 2
    assert result.metadata["candidates_found_before_cutoff"] == 2
    assert result.metadata["candidates_returned"] == 2
    assert result.metadata["candidate_sources_before_cutoff"] == [
        "src/medicationUsageHistoryService.js",
        "tests/medicationUsageHistoryService.test.js",
    ]
    assert result.metadata["candidate_sources_returned"] == (
        result.metadata["candidate_sources_before_cutoff"]
    )
    assert result.metadata["cutoff_score"] is not None
    score_distribution = cast(
        dict[str, object], result.metadata["score_distribution_before_cutoff"]
    )
    assert score_distribution["count"] == 2
    assert score_distribution["min"] is not None
    assert score_distribution["max"] is not None
    channels = cast(dict[str, int], result.metadata["match_channels_before_cutoff"])
    assert channels["content"] == 2
    assert channels["filename"] == 0
    assert channels["symbol"] == 0
    assert result.metadata["query_signal_matches_before_cutoff"] == []
    assert result.metadata["output_truncated"] is False
    implementation = next(
        item for item in result.candidates if item.source == "src/medicationUsageHistoryService.js"
    )
    assert implementation.query_alignment_score is not None
    assert implementation.query_alignment_score >= 0.45
    assert implementation.capabilities == ("implementation",)
    assert implementation.capability_sources == {
        "implementation": "provider_classification"
    }


def test_generic_code_match_does_not_gain_implementation_capability(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "agents/legacy/ci-check.js",
        "// repository validation helper\nexport const check = true;\n",
    )
    request = replace(
        _request(
            tmp_path,
            mode="discovery",
            knowledge_types=("code",),
            max_candidates=5,
        ),
        query=ContextQuery(
            exact_terms=("get_medication_history",),
            semantic_terms=("repository",),
        ),
    )

    result = LocalSemanticCodeProvider().resolve(_definition(), request)

    candidate = next(item for item in result.candidates if item.source == "agents/legacy/ci-check.js")
    assert candidate.knowledge_type == "code"
    assert candidate.query_alignment_score == 0.18
    assert candidate.capabilities == ()


def _write_noisy_identifier_fixture(root: Path) -> dict[str, str]:
    relevant = {
        "src/medicationUsageHistoryService.js": (
            "export class MedicationUsageHistoryService {\n"
            "  // medication history application behavior\n"
            "}\n"
        ),
        "src/medicationHistoryController.js": (
            "export function medicationHistoryController() {\n"
            "  // expose medication history through transport\n"
            "}\n"
        ),
        "tests/medicationUsageHistoryService.test.js": (
            "it('returns medication history', () => { expect(true).toBe(true) })\n"
        ),
    }
    for relative, content in relevant.items():
        _write(root, relative, content)
    for index in range(40):
        _write(
            root,
            f"legacy/repository/noise_{index:02d}.js",
            "// repository project codebase legacy validation helper\n"
            f"export const legacyNoise{index} = true;\n",
        )
    return relevant


def _noisy_identifier_demand(demand: Demand) -> Demand:
    return replace(
        demand,
        goal=(
            "Implemente get_medication_history no repositório repository project "
            "codebase preservando compatibilidade e documentação"
        ),
    )


def test_noisy_real_provider_preserves_identifier_concepts_without_literal_exact_match(
    tmp_path: Path,
) -> None:
    relevant = _write_noisy_identifier_fixture(tmp_path)

    demand, state, _ = _contracts()
    demand = _noisy_identifier_demand(demand)
    query = build_context_query(demand=demand, state=state, limit=4)
    request = replace(
        _request(
            tmp_path,
            mode="discovery",
            knowledge_types=("code", "tests"),
            max_candidates=10,
        ),
        demand=demand,
        query=query,
    )

    result = LocalSemanticCodeProvider().resolve(_definition(), request)

    assert "get_medication_history" in query.exact_terms
    assert {"medication", "history"} <= {
        item.casefold() for item in query.semantic_terms
    }
    assert not {"repository", "project", "codebase"}.intersection(
        item.casefold() for item in query.terms
    )
    assert all(
        "get_medication_history" not in content for content in relevant.values()
    )
    returned_sources = {item.source for item in result.candidates}
    assert set(relevant) <= returned_sources
    assert not any(source.startswith("legacy/") for source in returned_sources)
    assert result.metadata["query_signals_used"]
    for candidate in result.candidates:
        matched = cast(
            list[dict[str, object]], candidate.metadata["matched_query_signals"]
        )
        assert any(
            item["classification"] in {"semantic_term", "domain_concept"}
            and item["protected"] is True
            and item["derived_from"] == "get_medication_history"
            for item in matched
        )


def test_noisy_identifier_signals_satisfy_real_implementation_and_tests_coverage(
    tmp_path: Path,
) -> None:
    relevant = _write_noisy_identifier_fixture(tmp_path)
    config = load_config(tmp_path, include_global=False)
    register_context_provider_adapter(LocalSemanticCodeProvider(), replace=True)
    demand, state, step = _contracts()
    demand = _noisy_identifier_demand(demand)
    profile = ContextProfileDefinition(
        id="developer",
        providers=("local-semantic-code",),
        knowledge_types=("code", "tests"),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                minimum_relevant=1,
                target=1,
                priority=100,
                capabilities=("implementation",),
            ),
            EvidenceRequirement(
                "tests",
                "tests",
                minimum_relevant=1,
                target=1,
                priority=90,
            ),
        ),
    )

    report = ContextResolver(
        providers={"local-semantic-code": _definition()},
        policy=replace(
            config.context_resolution,
            providers=("local-semantic-code",),
            max_query_terms=4,
            max_candidates_per_provider=20,
            max_candidates=20,
            max_evidence=10,
            max_targeted_passes=0,
        ),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )

    assert {"medication", "history"} <= {
        item.value.casefold()
        for item in report.query.signals
        if item.source == "identifier_derived" and item.protected
    }
    discovery = next(
        item
        for item in report.provider_results
        if item.provider == "local-semantic-code" and item.mode == "discovery"
    )
    discovered_sources = {item.source for item in discovery.candidates}
    assert set(relevant) <= discovered_sources
    assert not any(source.startswith("legacy/") for source in discovered_sources)

    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    implementation_sources = {
        item.source for item in coverage["implementation"].satisfied_by
    }
    test_sources = {item.source for item in coverage["tests"].satisfied_by}
    assert coverage["implementation"].status == "satisfied"
    assert "src/medicationUsageHistoryService.js" in implementation_sources
    assert coverage["tests"].status == "satisfied"
    assert "tests/medicationUsageHistoryService.test.js" in test_sources
    assert not any(
        source.startswith("legacy/")
        for source in implementation_sources | test_sources
    )


def test_discovery_without_required_types_keeps_profile_wide_knowledge_types(
    tmp_path: Path,
) -> None:
    _write_targeted_fixture(tmp_path)

    result = LocalSemanticCodeProvider().resolve(
        _definition(),
        _request(
            tmp_path,
            required_knowledge_types=(),
            mode="discovery",
            max_candidates=3,
        ),
    )

    returned_sources = {candidate.source for candidate in result.candidates}

    assert "docs/postman.json" in returned_sources
    assert {candidate.knowledge_type for candidate in result.candidates} == {
        "code",
        "tests",
        "configuration",
    }


class RecordingTargetedProvider:
    adapter_id = "recording-targeted-provider"

    def __init__(self) -> None:
        self.requests: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.requests.append(request)
        if request.mode != "targeted":
            return ContextProviderResult(
                provider=definition.id,
                status="success",
                candidates=(),
            )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="targeted-code",
                    provider=definition.id,
                    source="src/history.js",
                    knowledge_type="code",
                    content="medication history implementation",
                    score=0.9,
                    query_alignment_score=0.9,
                    query_terms=("get_medication_history",),
                    capabilities=("implementation",),
                    capability_sources={"implementation": "provider_declared"},
                ),
                EvidenceCandidate(
                    id="targeted-tests",
                    provider=definition.id,
                    source="tests/history.test.js",
                    knowledge_type="tests",
                    content="medication history tests",
                    score=0.9,
                    query_alignment_score=0.9,
                    query_terms=("get_medication_history",),
                ),
            ),
        )


def test_resolver_passes_missing_knowledge_types_to_targeted_provider(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    adapter = RecordingTargetedProvider()
    register_context_provider_adapter(adapter, replace=True)
    definition = ContextProviderDefinition(
        id="recording",
        adapter=adapter.adapter_id,
        capabilities=("discovery", "code", "implementation", "tests"),
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=("recording",),
        knowledge_types=("code", "tests", "configuration"),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                minimum_relevant=1,
                target=1,
                priority=100,
                capabilities=("implementation",),
            ),
            EvidenceRequirement(
                "tests",
                "tests",
                minimum_relevant=1,
                target=1,
                priority=90,
            ),
        ),
    )
    demand, state, step = _contracts()

    report = ContextResolver(
        providers={"recording": definition},
        policy=replace(
            config.context_resolution,
            providers=("recording",),
            max_targeted_passes=1,
        ),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="fixture-revision",
    )

    targeted_requests = [request for request in adapter.requests if request.mode == "targeted"]
    assert len(targeted_requests) == 1
    assert targeted_requests[0].required_knowledge_types == ("code", "tests")

    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    assert coverage["implementation"].status == "satisfied"
    assert coverage["tests"].status == "satisfied"
