from __future__ import annotations

from pathlib import Path
from typing import cast

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.solr import (
    SOLR_PROJECTION_VERSION,
    SolrIndexSnapshot,
    SolrSettings,
    _search_params,
    _typed_query_mapping_telemetry,
)
from agentsorch.knowledge.search import SearchIntent, SearchScope


def _signal(value: str, signal_type: str) -> QuerySignal:
    return QuerySignal(
        value=value,
        type=signal_type,  # type: ignore[arg-type]
        classification="direct_reference" if signal_type == "reference" else "scope_hint",
        priority=0,
        weight=1.0,
        origin="user",
        source="demand",
        section="objective",
    )


def _scope(*, max_results: int = 7) -> SearchScope:
    return SearchScope(
        workspace=Path("."),
        revision="rev-a",
        repository="example/repo",
        knowledge_types=("code",),
        max_results=max_results,
    )


def _snapshot() -> SolrIndexSnapshot:
    return SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum="corpus-checksum",
        document_count=1,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-25T12:00:00+00:00",
    )


def test_p4_existing_signal_types_reach_compatible_v3_channels() -> None:
    intent = SearchIntent(
        exact_terms=("NeutralIdentifier",),
        semantic_terms=("neutral documentation",),
        hints=("service",),
        signals=(_signal("SharedTarget", "reference"),),
    )
    settings = SolrSettings()

    params = _search_params(intent, _scope(), _snapshot(), settings)
    query = str(params["q"])
    telemetry = _typed_query_mapping_telemetry(intent, settings)
    fields = cast(dict[str, list[str]], telemetry["fields_by_signal_type"])

    assert {
        "content_identifiers_exact",
        "identifiers_exact",
        "symbols",
        "symbol_tokens",
    } <= set(fields["exact"])
    assert {"content", "documentation_text"} <= set(fields["semantic"])
    assert {
        "path_text",
        "path_segments",
        "technical_role",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "structural_tokens",
        "relation_targets",
        "relation_tokens",
    } <= set(fields["reference"])
    assert {
        "technical_role",
        "route_methods",
        "route_mechanisms",
        "structural_tokens",
    } <= set(fields["hint"])
    assert "relation_targets" not in fields["exact"]
    assert "relation_targets" not in fields["semantic"]
    assert "documentation_text" not in fields["reference"]

    for field_name in (
        "content_identifiers_exact",
        "identifiers_exact",
        "symbols",
        "symbol_tokens",
    ):
        assert f'{field_name}:"neutralidentifier"' in query
    assert 'content:"neutral documentation"' in query
    assert 'documentation_text:"neutral documentation"^1' in query
    for field_name in (
        "relation_targets",
        "relation_tokens",
        "route_paths",
        "import_targets",
        "dependency_targets",
        "path_segments",
        "technical_role",
    ):
        assert f'{field_name}:"sharedtarget"' in query

    assert 'content_identifiers_exact:"neutralidentifier"' in query
    assert 'content:"neutral documentation"' in query
    assert 'relation_targets:"sharedtarget"^1' in query


def test_p4_same_bounded_plan_compiles_deterministically_without_budget_change() -> None:
    intent = SearchIntent(
        exact_terms=("NeutralIdentifier", "NeutralIdentifier"),
        semantic_terms=("neutral documentation",),
        hints=("service",),
        signals=(
            _signal("SharedTarget", "reference"),
            _signal("SharedTarget", "reference"),
        ),
    )
    settings = SolrSettings()

    first = _search_params(intent, _scope(max_results=7), _snapshot(), settings)
    second = _search_params(intent, _scope(max_results=7), _snapshot(), settings)
    telemetry = _typed_query_mapping_telemetry(intent, settings)
    fields = cast(dict[str, list[str]], telemetry["fields_by_signal_type"])

    assert first == second
    assert first["rows"] == 7
    assert all(len(values) == len(set(values)) for values in fields.values())
    assert str(first["q"]).count("^") == sum(
        len(fields[signal_type])
        for signal_type in ("exact", "semantic", "hint", "reference")
    )


def test_p4_adds_no_channel_tuning_or_matched_channel_diagnostics() -> None:
    intent = SearchIntent(
        exact_terms=("NeutralIdentifier",),
        semantic_terms=("neutral documentation",),
        hints=("service",),
        signals=(_signal("SharedTarget", "reference"),),
    )
    settings = SolrSettings()
    params = _search_params(intent, _scope(), _snapshot(), settings)
    query = str(params["q"])
    telemetry = _typed_query_mapping_telemetry(intent, settings)
    fields = cast(dict[str, list[str]], telemetry["fields_by_signal_type"])
    new_fields = {
        "symbol_tokens",
        "path_segments",
        "route_methods",
        "route_paths",
        "route_mechanisms",
        "import_targets",
        "dependency_targets",
        "documentation_text",
        "structural_tokens",
        "relation_targets",
        "relation_tokens",
    }

    assert new_fields.isdisjoint(settings.field_boosts)
    assert all(
        f'{field_name}:"{value}"^1' in query
        for signal_type, value in (
            ("exact", "neutralidentifier"),
            ("reference", "sharedtarget"),
            ("semantic", "neutral documentation"),
            ("hint", "service"),
        )
        for field_name in fields[signal_type]
        if field_name in new_fields
    )
    assert new_fields.isdisjoint(str(params["fl"]).split(","))
