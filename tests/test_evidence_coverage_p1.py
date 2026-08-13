from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, PlanStep
from agentsorch.schemas import validate


class CoverageProvider:
    def __init__(self, adapter_id: str, knowledge_type: str, *, targeted_only: bool = False, score: float = 0.8) -> None:
        self.adapter_id = adapter_id
        self.knowledge_type = knowledge_type
        self.targeted_only = targeted_only
        self.score = score

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        if self.targeted_only and request.mode != "targeted":
            return ContextProviderResult(
                provider=definition.id,
                status="not_found",
                metadata={"phase": "initial"},
            )
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id=f"{definition.id}-{request.mode}",
                    provider=definition.id,
                    source=f"{self.knowledge_type}/{definition.id}.txt",
                    knowledge_type=self.knowledge_type,
                    content=f"relevant {self.knowledge_type} get_medication_history",
                    score=self.score,
                    query_alignment_score=self.score,
                    query_terms=("get_medication_history",),
                    metadata={"capabilities": [self.knowledge_type]},
                ),
            ),
            metadata={
                "artifacts_consulted": (
                    [{"artifact_id": "code-index", "status": "fresh"}]
                    if "structured" in definition.capabilities
                    else []
                )
            },
        )


class TargetedRequirementProvider:
    def __init__(
        self,
        adapter_id: str,
        *,
        source: str,
        alignment: float,
        capabilities: tuple[str, ...],
        discovery_candidate: bool = False,
    ) -> None:
        self.adapter_id = adapter_id
        self.source = source
        self.alignment = alignment
        self.capabilities = capabilities
        self.discovery_candidate = discovery_candidate

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        if request.mode != "targeted" and not self.discovery_candidate:
            return ContextProviderResult(provider=definition.id, status="not_found")
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id=f"{definition.id}-{request.mode}",
                    provider=definition.id,
                    source=self.source,
                    knowledge_type="code",
                    content="repository implementation evidence",
                    score=max(0.1, self.alignment),
                    query_alignment_score=self.alignment,
                    query_terms=("get_medication_history",),
                    capabilities=self.capabilities,
                    capability_sources={
                        item: "provider_classification" for item in self.capabilities
                    },
                ),
            ),
        )


def _contracts() -> tuple[Demand, CanonicalContextState, PlanStep]:
    demand = Demand(id="demand", goal="Implement get_medication_history with tests and rules")
    state = CanonicalContextState(
        run_id="run",
        demand_id=demand.id,
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1000,
        sandbox="read-only",
        timeout_seconds=10,
    )
    return demand, state, step


def _profile() -> ContextProfileDefinition:
    return ContextProfileDefinition(
        id="developer",
        providers=("external", "structured", "local"),
        knowledge_types=("code", "tests", "business_rules"),
        evidence_requirements=(
            EvidenceRequirement("code", "code", minimum_relevant=1, target=2, priority=100),
            EvidenceRequirement("tests", "tests", minimum_relevant=1, target=1, priority=90),
            EvidenceRequirement(
                "rules", "business_rules", minimum_relevant=1, target=1, priority=95
            ),
        ),
    )


def test_coverage_drives_bounded_capability_aware_targeted_retrieval(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    adapters = (
        CoverageProvider("coverage-external", "business_rules"),
        CoverageProvider("coverage-structured", "code", targeted_only=True),
        CoverageProvider("coverage-local", "tests", targeted_only=True),
    )
    for adapter in adapters:
        register_context_provider_adapter(adapter, replace=True)
    definitions = {
        "external": ContextProviderDefinition(
            id="external",
            adapter="coverage-external",
            capabilities=("discovery", "business_rules"),
        ),
        "structured": ContextProviderDefinition(
            id="structured",
            adapter="coverage-structured",
            capabilities=("discovery", "structured", "code"),
        ),
        "local": ContextProviderDefinition(
            id="local",
            adapter="coverage-local",
            capabilities=("discovery", "tests"),
        ),
    }
    demand, state, step = _contracts()
    report = ContextResolver(
        providers=definitions,
        policy=replace(
            config.context_resolution,
            providers=tuple(definitions),
            max_targeted_passes=1,
        ),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=_profile(),
        workspace=tmp_path,
        revision="abc",
    )

    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    assert all(item.status == "satisfied" for item in coverage.values())
    assert coverage["code"].artifacts_consulted == ("code-index",)
    assert coverage["code"].targeted_retrieval is True
    assert coverage["tests"].targeted_retrieval is True
    targeted = [item for item in report.provider_results if item.mode == "targeted"]
    assert [item.provider for item in targeted] == ["structured", "local"]
    assert report.coverage.targeted_passes[0]["structured_first"] is True


def test_coverage_keeps_gap_when_only_noise_exists(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    adapter = CoverageProvider("coverage-noise", "tests", score=0.01)
    register_context_provider_adapter(adapter, replace=True)
    definition = ContextProviderDefinition(
        id="noise",
        adapter="coverage-noise",
        capabilities=("discovery", "tests"),
    )
    demand, state, step = _contracts()
    profile = ContextProfileDefinition(
        id="developer",
        providers=("noise",),
        knowledge_types=("tests",),
        evidence_requirements=(
            EvidenceRequirement("tests", "tests", minimum_relevant=1, target=1),
            EvidenceRequirement("contracts", "contract", minimum_relevant=1, target=1),
        ),
    )
    report = ContextResolver(
        providers={"noise": definition},
        policy=replace(config.context_resolution, providers=("noise",), max_targeted_passes=1),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc",
    )

    coverage = {item.requirement_id: item for item in report.coverage.requirements}
    assert coverage["tests"].selected == 0
    assert coverage["tests"].missing == 1
    assert coverage["tests"].reason == "no_evidence_found"
    assert coverage["contracts"].reason == "provider_not_capable"
    assert not report.selected


def test_benchmark006_generic_code_does_not_satisfy_implementation(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    adapter = TargetedRequirementProvider(
        "benchmark006-noise",
        source="agents/legacy/ci-check.js",
        alignment=0.18,
        capabilities=(),
        discovery_candidate=True,
    )
    register_context_provider_adapter(adapter, replace=True)
    definition = ContextProviderDefinition(
        id="noise",
        adapter=adapter.adapter_id,
        capabilities=("discovery", "code", "implementation"),
    )
    demand, state, step = _contracts()
    profile = ContextProfileDefinition(
        id="developer",
        providers=("noise",),
        knowledge_types=("code",),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                minimum_relevant=1,
                capabilities=("implementation",),
            ),
        ),
    )

    report = ContextResolver(
        providers={"noise": definition},
        policy=replace(config.context_resolution, providers=("noise",)),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc",
    )

    coverage = report.coverage.requirements[0]
    assert coverage.status == "gap"
    assert coverage.missing == 1
    assert coverage.satisfied_by == ()
    assert coverage.rejected_by_reason["insufficient_alignment"] >= 1
    assert any(item.mode == "targeted" for item in report.provider_results)


def test_targeted_retrieval_keeps_gap_until_a_complete_match(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    weak = TargetedRequirementProvider(
        "targeted-weak",
        source="src/weak.py",
        alignment=0.2,
        capabilities=("implementation",),
    )
    valid = TargetedRequirementProvider(
        "targeted-valid",
        source="src/valid.py",
        alignment=0.9,
        capabilities=("implementation",),
    )
    register_context_provider_adapter(weak, replace=True)
    register_context_provider_adapter(valid, replace=True)
    definitions = {
        "a-weak": ContextProviderDefinition(
            id="a-weak",
            adapter=weak.adapter_id,
            capabilities=("discovery", "code", "implementation"),
        ),
        "b-valid": ContextProviderDefinition(
            id="b-valid",
            adapter=valid.adapter_id,
            capabilities=("discovery", "code", "implementation"),
        ),
    }
    demand, state, step = _contracts()
    profile = ContextProfileDefinition(
        id="developer",
        providers=tuple(definitions),
        knowledge_types=("code",),
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                minimum_relevant=1,
                capabilities=("implementation",),
            ),
        ),
    )

    report = ContextResolver(
        providers=definitions,
        policy=replace(
            config.context_resolution,
            providers=tuple(definitions),
            max_targeted_passes=1,
        ),
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc",
    )

    attempts = report.coverage.targeted_passes
    assert attempts[0]["provider"] == "a-weak"
    assert attempts[0]["gap_before"] == {"implementation": 1}
    assert attempts[0]["gap_after"] == {"implementation": 1}
    assert attempts[0]["rejected_by_reason"] == {"insufficient_alignment": 1}
    assert attempts[1]["provider"] == "b-valid"
    assert attempts[1]["gap_after"] == {}
    coverage = report.coverage.requirements[0]
    assert coverage.status == "satisfied"
    assert coverage.satisfied_by[0].source == "src/valid.py"
    assert coverage.satisfied_by[0].matched_capability_sources == {
        "implementation": "provider_classification"
    }
    validate("context-resolution.schema.json", report.to_mapping())
