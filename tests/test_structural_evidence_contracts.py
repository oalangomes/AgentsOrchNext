from __future__ import annotations

import inspect

from agentsorch.context import resolution
from agentsorch.context.resolution import (
    ContextNeedScope,
    ContextNeedSemantics,
    ContextNeedSatisfactionRequirements,
    EvidenceCandidate,
    EvidenceObservation,
    EvidenceRelationship,
    QueryPlanningInput,
    _candidate_composition_key,
    _follow_up_planning_input,
)
from agentsorch.knowledge.backends.solr import (
    _MatchEvidence,
    _solr_query_matches,
    _solr_relationships,
    _solr_structural_observations,
)
from agentsorch.context.query.planning import QuerySignal
from agentsorch.context.query.strategies import DeterministicQueryPlanningStrategy


def _planning_input() -> QueryPlanningInput:
    return QueryPlanningInput(
        context_need_ref="need-implementation",
        need_semantics=ContextNeedSemantics(
            subject="implementation",
            objective="locate the implementation evidence",
            scope=ContextNeedScope(scope_ref="repository:current"),
            satisfaction=ContextNeedSatisfactionRequirements(
                minimum_relevant=1,
                target=1,
                priority=100,
                min_alignment_score=0.45,
                required_capabilities=("implementation",),
            ),
        ),
    )


def _candidate(
    *,
    content: str,
    observations: tuple[EvidenceObservation, ...] = (),
    metadata: dict[str, object] | None = None,
) -> EvidenceCandidate:
    return EvidenceCandidate(
        id="candidate-a",
        provider="fixture",
        source="src/catalog.py",
        source_ref="repository-source:catalog",
        knowledge_type="code",
        content=content,
        score=0.9,
        observations=observations,
        metadata=metadata or {},
    )


def _follow_up(
    candidate: EvidenceCandidate,
) -> QueryPlanningInput | None:
    prior_input = _planning_input()
    planned, _ = _follow_up_planning_input(
        prior_input=prior_input,
        prior_plan=DeterministicQueryPlanningStrategy().plan(prior_input),
        candidates=(candidate,),
        causal_need_refs={
            _candidate_composition_key(candidate): {"need-implementation"}
        },
        need_id="need-implementation",
        evidence_pass_index=0,
        limit=8,
    )
    return planned


def test_symbol_observation_remains_available_to_follow_up_planning() -> None:
    source_ref = "repository-source:catalog"
    candidate = _candidate(
        content="def CatalogLookup():\n    return True",
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="CatalogLookup",
                source_ref=source_ref,
                provenance="canonical_repository_knowledge",
            ),
        ),
    )

    planned = _follow_up(candidate)

    assert planned is not None
    assert [item.value for item in planned.observed_signals] == ["CatalogLookup"]


def test_non_symbol_canonical_identifier_can_drive_follow_up_planning() -> None:
    source_ref = "repository-source:catalog"
    candidate = _candidate(
        content="service.fetchCatalogEntries(request)",
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="content_identifier",
                value="fetchCatalogEntries",
                source_ref=source_ref,
                provenance="canonical_repository_knowledge",
            ),
        ),
    )

    planned = _follow_up(candidate)

    assert planned is not None
    observed = planned.observed_signals[0]
    assert observed.value == "fetchCatalogEntries"
    assert observed.source_ref == source_ref
    assert observed.pass_index == 0


def test_documentation_prose_and_arbitrary_metadata_do_not_create_observations() -> None:
    document = {
        "source_ref": "repository-source:guide",
        "documentation_text": "Call fetchCatalogEntries to retrieve all entries.",
    }
    candidate = _candidate(
        content="# Call fetchCatalogEntries to retrieve all entries.",
        metadata={
            "symbols": ["fetchCatalogEntries"],
            "content_identifiers_exact": ["fetchCatalogEntries"],
        },
    )

    observations = _solr_structural_observations(
        document,
        source_ref="repository-source:guide",
        revision="revision-a",
    )

    assert observations == ()
    assert _follow_up(candidate) is None


def test_observation_round_trip_preserves_canonical_source_slice_and_provenance() -> None:
    observation = EvidenceObservation(
        category="identifier",
        subtype="symbol",
        value="CatalogLookup",
        source_ref="repository-source:catalog",
        slice_ref="repository-slice:catalog:20-30",
        revision="revision-a",
        checksum="sha256:catalog",
        line_start=20,
        line_end=30,
        provenance="canonical_repository_projection_v3",
        attributes={"symbol_type": "function"},
    )

    restored = EvidenceObservation.from_mapping(observation.to_mapping())

    assert restored == observation


def test_projection_fields_map_to_typed_neutral_observations_and_relationships() -> None:
    document = {
        "source_ref": "repository-source:catalog",
        "chunk_ref": "repository-slice:catalog:1-40",
        "source_checksum": "sha256:catalog",
        "line_start": 1,
        "line_end": 40,
        "symbols": ["CatalogLookup"],
        "symbol_types": ["function"],
        "content_identifiers_exact": ["fetchCatalogEntries"],
        "filename_exact": ["catalog.py"],
        "path_text": ["src/catalog.py"],
        "path_segments": ["src", "catalog.py"],
        "technical_role": ["service"],
        "route_methods": ["GET"],
        "route_paths": ["/catalog"],
        "route_mechanisms": ["http"],
        "import_targets": ["catalog.types"],
        "dependency_targets": ["catalog.store"],
        "relation_targets": ["CatalogStore"],
        "relation_tokens": ["calls:CatalogStore"],
    }

    observations = _solr_structural_observations(
        document,
        source_ref="repository-source:catalog",
        revision="revision-a",
    )
    relationships = _solr_relationships(document)

    assert {
        (item.category, item.subtype)
        for item in observations
    } >= {
        ("identifier", "symbol"),
        ("identifier", "content_identifier"),
        ("path", "filename"),
        ("path", "file"),
        ("path", "segment"),
        ("technical_role", "technical_role"),
        ("route", "method"),
        ("route", "path"),
        ("route", "mechanism"),
        ("reference", "import"),
        ("dependency", "dependency_target"),
        ("reference", "relation_target"),
    }
    symbol = next(item for item in observations if item.subtype == "symbol")
    assert symbol.attributes == {"symbol_type": "function"}
    assert symbol.source_ref == "repository-source:catalog"
    assert relationships[0].type == "calls"
    assert relationships[0].target.casefold() == "catalogstore"


def test_relationships_remain_distinct_from_source_observations() -> None:
    candidate = EvidenceCandidate(
        id="candidate",
        provider="fixture",
        source="src/catalog.py",
        knowledge_type="code",
        content="CatalogLookup calls CatalogStore",
        score=0.9,
        observations=(
            EvidenceObservation(
                category="identifier",
                subtype="symbol",
                value="CatalogLookup",
                source_ref="src/catalog.py",
            ),
        ),
        relationships=(
            EvidenceRelationship(type="calls", target="CatalogStore"),
        ),
    )

    restored = EvidenceCandidate.from_mapping(candidate.to_mapping())

    assert restored.observations == candidate.observations
    assert restored.relationships == candidate.relationships
    assert restored.observations[0].value != restored.relationships[0].target


def test_query_match_evidence_uses_neutral_channels_and_carries_no_authority() -> None:
    signal = QuerySignal(
        value="CatalogLookup",
        type="exact",
        classification="exact_identifier",
        priority=100,
        weight=1.0,
        origin="context_need.requested_identifiers",
        source="requested_identifier",
        section="context_need",
        protected=True,
        required=True,
    )
    match = _MatchEvidence(
        channels=("symbol",),
        channel_values={"symbol": ("CatalogLookup",)},
        channel_boosts={"symbol": 1.0},
        matched_terms=("CatalogLookup",),
        matched_signals=(signal,),
        signal_matches=(
            {
                "query_signal": signal.to_mapping(),
                "channels": {"symbol": ["CatalogLookup"]},
            },
        ),
        relation_edges=(),
        diagnostics_truncated=False,
        alignment=1.0,
        structural_alignment=1.0,
        auxiliary_alignment=0.0,
        semantic_alignment=0.0,
        hint_alignment=0.0,
        protected_semantic_alignment=0.0,
        protected_identity_alignment=1.0,
        semantic_reuse_alignment=0.0,
        structural_candidate_confidence=1.0,
        implementation_evidence=(),
        channels_by_signal_type={"exact": ("symbol",)},
    )

    query_matches = _solr_query_matches(
        match,
        source_ref="repository-source:catalog",
    )

    assert query_matches[0].channels == ("identifier_symbol",)
    assert tuple(item.casefold() for item in query_matches[0].matched_values) == (
        "cataloglookup",
    )
    assert "authority" not in query_matches[0].to_mapping()


def test_resolver_policy_does_not_depend_on_projection_field_names() -> None:
    resolver_source = inspect.getsource(resolution)

    assert "content_identifiers_exact" not in resolver_source
    assert "filename_exact" not in resolver_source
    assert "route_mechanisms" not in resolver_source
