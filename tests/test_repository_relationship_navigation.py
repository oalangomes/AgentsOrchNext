"""Governed repository-local relationship navigation regressions."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    ContextResolver,
    EvidenceCandidate,
    EvidenceRelationship,
    RepositorySourceReference,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, PlanStep


class RepositoryNavigationProvider:
    def __init__(
        self,
        adapter_id: str,
        *,
        root: EvidenceCandidate,
        sources: dict[
            str,
            EvidenceCandidate | tuple[EvidenceCandidate, ...],
        ],
    ) -> None:
        self.adapter_id = adapter_id
        self.root = root
        self.sources = {key.casefold(): value for key, value in sources.items()}
        self.calls: list[ContextResolutionRequest] = []

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls.append(request)
        if request.mode == "discovery":
            candidates = (self.root,)
        elif request.mode == "repository_source":
            path = request.repository_sources[0].source_ref.casefold()
            resolved = self.sources.get(path)
            candidates = (
                resolved
                if isinstance(resolved, tuple)
                else (resolved,) if resolved is not None else ()
            )
        else:
            candidates = ()
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=candidates,
        )


def _candidate(
    candidate_id: str,
    source_ref: str,
    *,
    relationships: tuple[EvidenceRelationship, ...] = (),
    revision: str = "abc123",
    capabilities: tuple[str, ...] = (),
    knowledge_type: str = "code",
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id=candidate_id,
        provider="repository-navigation",
        source=source_ref,
        source_ref=source_ref,
        source_type="repository_file",
        knowledge_type=knowledge_type,
        content=f"source evidence for {candidate_id}",
        score=0.95,
        query_alignment_score=0.95 if relationships else 0.0,
        capabilities=capabilities,
        capability_sources={item: "provider_classification" for item in capabilities},
        revision=revision,
        checksum=f"sha256:{candidate_id}",
        relationships=relationships,
    )


def _resolve(
    tmp_path: Path,
    provider: RepositoryNavigationProvider,
    *,
    provider_capabilities: tuple[str, ...] = (
        "discovery",
        "repository_source",
        "code",
    ),
    max_depth: int = 2,
    max_nodes: int = 20,
    max_candidates: int = 100,
    max_candidates_per_provider: int = 80,
    allowed_relationship_types: tuple[str, ...] = ("depends_on",),
    requirement: EvidenceRequirement | None = None,
):
    register_context_provider_adapter(provider, replace=True)
    provider_id = "repository-navigation"
    definition = ContextProviderDefinition(
        id=provider_id,
        adapter=provider.adapter_id,
        capabilities=provider_capabilities,
    )
    config = load_config(tmp_path, include_global=False)
    policy = replace(
        config.context_resolution,
        providers=(provider_id,),
        relationship_max_depth=max_depth,
        relationship_max_nodes=max_nodes,
        allowed_relationship_types=allowed_relationship_types,
        max_targeted_passes=0,
        max_candidates=max_candidates,
        max_candidates_per_provider=max_candidates_per_provider,
    )
    demand = Demand(
        id="demand-repository-navigation",
        goal="Find governed order history evidence",
        repository="owner/repo",
    )
    state = CanonicalContextState(
        run_id="run-repository-navigation",
        demand_id=demand.id,
        plan_id="plan-repository-navigation",
        plan_version=1,
        version=0,
        scope={"repositories": ["owner/repo"]},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="Inspect repository relationships",
        profile="developer",
        executor="codex",
        max_context_tokens=2_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=(provider_id,),
        knowledge_types=("code",),
        evidence_requirements=(requirement,) if requirement else (),
    )
    return ContextResolver(
        providers={provider_id: definition},
        policy=policy,
    ).resolve(
        demand=demand,
        step=step,
        state=state,
        profile=profile,
        workspace=tmp_path,
        revision="abc123",
    )


@pytest.mark.parametrize(
    ("origin", "target", "expected"),
    [
        (
            "src/domain/controllers/orderController.js",
            "../services/orderHistoryService.js",
            "src/domain/services/orderHistoryService.js",
        ),
        (
            "src/domain/services/orderService.js",
            "./helpers/foo.js",
            "src/domain/services/helpers/foo.js",
        ),
        (
            "src/domain/controllers/admin/orderController.js",
            "../../shared/foo.js",
            "src/domain/shared/foo.js",
        ),
        (
            "src/domain/controllers/orderController.js",
            r"..\services\.\orderHistoryService.js",
            "src/domain/services/orderHistoryService.js",
        ),
    ],
)
def test_default_policy_allows_tested_by_without_enabling_tests_direction(
    tmp_path: Path,
) -> None:
    policy = load_config(tmp_path, include_global=False).context_resolution

    assert "tested_by" in policy.allowed_relationship_types
    assert "tests" not in policy.allowed_relationship_types


def test_relative_relationship_target_is_canonicalized_from_origin_source(
    tmp_path: Path,
    origin: str,
    target: str,
    expected: str,
) -> None:
    root = _candidate(
        "root",
        origin,
        relationships=(EvidenceRelationship("depends_on", target, 0.95),),
    )
    related = _candidate("related", expected)
    provider = RepositoryNavigationProvider(
        "repository-navigation-canonicalization",
        root=root,
        sources={expected: related},
    )

    report = _resolve(tmp_path, provider)

    request = next(item for item in provider.calls if item.mode == "repository_source")
    reference = request.repository_sources[0]
    assert reference.source_ref == expected
    assert reference.raw == target
    assert reference.origin_source_ref == origin
    assert reference.repository == "owner/repo"
    assert reference.revision == "abc123"
    assert report.relationships_followed[0]["raw_target"] == target
    assert report.relationships_followed[0]["canonical_target"] == expected
    assert report.relationships_followed[0]["target_resolution"] == (
        "canonical_repository_target"
    )


def test_repository_source_reference_round_trip_preserves_navigation_provenance() -> None:
    reference = RepositorySourceReference(
        repository="owner/repo",
        source_ref="src/domain/services/orderHistoryService.js",
        raw="../services/orderHistoryService.js",
        origin_source_ref="src/domain/controllers/orderController.js",
        revision="abc123",
    )

    assert RepositorySourceReference.from_mapping(reference.to_mapping()) == reference


def test_relationship_target_that_escapes_repository_is_rejected_without_provider_call(
    tmp_path: Path,
) -> None:
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "../../../../outside.js", 0.95),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-escape",
        root=root,
        sources={},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "target_escapes_repository"
    )


@pytest.mark.parametrize("target", ["", "/absolute/outside.js", r"C:\outside.js"])
def test_invalid_relative_target_is_rejected_without_provider_call(
    tmp_path: Path,
    target: str,
) -> None:
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", target, 0.95),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-invalid",
        root=root,
        sources={},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "invalid_relative_target"
    )


def test_relative_navigation_cannot_cross_repository_policy_boundary(
    tmp_path: Path,
) -> None:
    root = _candidate(
        "root",
        "repository://other/repo/src/domain/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "./orderService.js", 0.95),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-cross-repository",
        root=root,
        sources={},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "cross_repository_not_allowed"
    )


def test_stale_relationship_origin_cannot_navigate_fresher_repository_snapshot(
    tmp_path: Path,
) -> None:
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        revision="older-revision",
        relationships=(EvidenceRelationship("depends_on", "../services/orderService.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-stale-origin",
        root=root,
        sources={},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "origin_revision_mismatch"
    )


def test_repository_relationship_traversal_stops_at_max_depth(tmp_path: Path) -> None:
    root_path = "src/domain/controllers/orderController.js"
    service_path = "src/domain/services/orderService.js"
    helper_path = "src/domain/helpers/orderHelper.js"
    root = _candidate(
        "root",
        root_path,
        relationships=(EvidenceRelationship("depends_on", "../services/orderService.js"),),
    )
    service = _candidate(
        "service",
        service_path,
        relationships=(EvidenceRelationship("depends_on", "../helpers/orderHelper.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-depth",
        root=root,
        sources={service_path: service, helper_path: _candidate("helper", helper_path)},
    )

    report = _resolve(tmp_path, provider, max_depth=1)

    assert [item.mode for item in provider.calls].count("repository_source") == 1
    assert any(
        item["reason"] == "max_depth" for item in report.relationships_not_followed
    )


def test_repository_relationship_traversal_stops_at_max_nodes(tmp_path: Path) -> None:
    first = "src/domain/services/first.js"
    second = "src/domain/services/second.js"
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(
            EvidenceRelationship("depends_on", "../services/first.js"),
            EvidenceRelationship("depends_on", "../services/second.js"),
        ),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-nodes",
        root=root,
        sources={first: _candidate("first", first), second: _candidate("second", second)},
    )

    report = _resolve(tmp_path, provider, max_nodes=1)

    assert [item.mode for item in provider.calls].count("repository_source") == 1
    assert any(
        item["reason"] == "max_nodes" for item in report.relationships_not_followed
    )


def test_repository_relationship_cycle_is_blocked_before_repeating_provider_effect(
    tmp_path: Path,
) -> None:
    first = "src/domain/first.js"
    second = "src/domain/second.js"
    root = _candidate(
        "first",
        first,
        relationships=(EvidenceRelationship("depends_on", "./second.js"),),
    )
    related = _candidate(
        "second",
        second,
        relationships=(EvidenceRelationship("depends_on", "./first.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-cycle",
        root=root,
        sources={second: related, first: root},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls].count("repository_source") == 1
    assert any(
        item["reason"] == "already_resolved_or_cycle"
        for item in report.relationships_not_followed
    )


def test_disallowed_relationship_is_not_used_for_repository_navigation(
    tmp_path: Path,
) -> None:
    target = "src/domain/services/orderService.js"
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("imports", "../services/orderService.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-policy",
        root=root,
        sources={target: _candidate("target", target)},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "relationship_type_not_allowed"
    )


def test_navigation_recovers_candidate_without_automatically_satisfying_need(
    tmp_path: Path,
) -> None:
    target = "src/domain/services/orderHistoryService.js"
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "../services/orderHistoryService.js"),),
    )
    related = _candidate("related", target)
    provider = RepositoryNavigationProvider(
        "repository-navigation-no-satisfaction",
        root=root,
        sources={target: related},
    )
    requirement = EvidenceRequirement(
        id="implementation",
        knowledge_type="code",
        capabilities=("implementation",),
        minimum_relevant=1,
        target=1,
        min_alignment_score=0.45,
    )

    report = _resolve(tmp_path, provider, requirement=requirement)

    recovered = next(item for item in report.selected if item.id == related.id)
    assert recovered.revision == "abc123"
    assert recovered.checksum == "sha256:related"
    assert recovered.resolved_via_relationships[0].type == "depends_on"
    assert recovered.resolved_via_relationships[0].discovered_from == root.source_identity
    assert report.coverage.requirements[0].status == "gap"
    assert report.coverage.requirements[0].satisfied_by == ()


def test_tested_by_navigation_recovers_and_satisfies_test_requirement(
    tmp_path: Path,
) -> None:
    test_path = "tests/history.test.js"
    root = _candidate(
        "service",
        "src/services/historyService.js",
        relationships=(
            EvidenceRelationship(
                "tested_by",
                "../../tests/history.test.js",
                1.0,
            ),
        ),
    )
    related = _candidate(
        "test",
        test_path,
        knowledge_type="tests",
        capabilities=(),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-tested-by",
        root=root,
        sources={test_path: related},
    )
    requirement = EvidenceRequirement(
        id="tests",
        knowledge_type="tests",
        minimum_relevant=1,
        target=1,
        min_alignment_score=0.45,
    )

    report = _resolve(
        tmp_path,
        provider,
        provider_capabilities=(
            "discovery",
            "repository_source",
            "code",
            "tests",
        ),
        allowed_relationship_types=("tested_by",),
        requirement=requirement,
    )

    recovered = next(item for item in report.selected if item.id == related.id)
    assert recovered.knowledge_type == "tests"
    assert recovered.resolved_via_relationships[0].type == "tested_by"
    assert recovered.resolved_via_relationships[0].discovered_from == root.source_identity
    assert report.coverage.requirements[0].status == "satisfied"
    assert [item.candidate_id for item in report.coverage.requirements[0].satisfied_by] == [
        related.id
    ]


def test_provider_without_repository_source_capability_is_not_invoked_for_target(
    tmp_path: Path,
) -> None:
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "../services/orderService.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-unsupported",
        root=root,
        sources={},
    )

    report = _resolve(
        tmp_path,
        provider,
        provider_capabilities=("discovery", "code"),
    )

    assert [item.mode for item in provider.calls] == ["discovery"]
    assert report.relationships_not_followed[0]["reason"] == (
        "no_capable_authorized_provider"
    )


def test_provider_candidate_for_an_unrelated_source_is_rejected_fail_closed(
    tmp_path: Path,
) -> None:
    target = "src/domain/services/orderService.js"
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "../services/orderService.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-mismatched-result",
        root=root,
        sources={target: _candidate("unrelated", "src/domain/services/otherService.js")},
    )

    report = _resolve(tmp_path, provider)

    assert [item.mode for item in provider.calls] == [
        "discovery",
        "repository_source",
    ]
    assert report.relationships_followed == ()
    assert report.relationships_not_followed[0]["reason"] == (
        "provider_returned_no_evidence"
    )


def test_case_insensitive_repository_source_ambiguity_is_rejected_fail_closed(
    tmp_path: Path,
) -> None:
    target = "src/domain/services/orderservice.js"
    root = _candidate(
        "root",
        "src/domain/controllers/orderController.js",
        relationships=(EvidenceRelationship("depends_on", "../services/orderservice.js"),),
    )
    provider = RepositoryNavigationProvider(
        "repository-navigation-ambiguous-result",
        root=root,
        sources={
            target: (
                _candidate("mixed-case", "src/domain/services/OrderService.js"),
                _candidate("upper-case", "src/domain/services/ORDERSERVICE.js"),
            )
        },
    )

    report = _resolve(tmp_path, provider)

    assert report.relationships_followed == ()
    assert report.relationships_not_followed[0]["reason"] == (
        "ambiguous_repository_source"
    )
