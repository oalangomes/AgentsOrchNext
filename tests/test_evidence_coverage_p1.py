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
