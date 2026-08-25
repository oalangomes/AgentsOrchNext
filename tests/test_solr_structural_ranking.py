from __future__ import annotations

import json
from importlib.resources import files

from agentsorch.knowledge.backends.solr import (
    SOLR_PROJECTION_VERSION,
    SolrSettings,
    _typed_query_clause,
)


def _builtin_solr_settings() -> SolrSettings:
    provider = json.loads(
        files("agentsorch")
        .joinpath("defaults/context-providers/solr-knowledge.json")
        .read_text(encoding="utf-8")
    )
    backend_settings = provider["settings"]["backend_settings"]
    return SolrSettings.from_mapping(backend_settings)


def test_builtin_exact_identifier_ranking_prioritizes_symbol_declarations() -> None:
    settings = _builtin_solr_settings()

    clause = _typed_query_clause(
        "exact",
        "getUserSubscription",
        1.0,
        settings,
    )

    assert settings.projection_version == SOLR_PROJECTION_VERSION
    assert settings.field_boosts["symbols"] == 50
    assert 'symbols:"getusersubscription"^50' in clause
    assert 'content_identifiers_exact:"getusersubscription"^14' in clause
    assert clause.index('symbols:"getusersubscription"^50') > -1


def test_semantic_query_does_not_gain_symbol_declaration_boost() -> None:
    settings = _builtin_solr_settings()

    clause = _typed_query_clause(
        "semantic",
        "user subscription",
        1.0,
        settings,
    )

    assert "symbols:" not in clause
    assert 'content:"user subscription"^1' in clause
    assert 'path_text:"user subscription"^0.6' in clause
    assert 'technical_role:"user subscription"^0.5' in clause


def test_reference_queries_keep_structural_symbol_authority() -> None:
    settings = _builtin_solr_settings()

    clause = _typed_query_clause(
        "reference",
        "getUserSubscription",
        1.0,
        settings,
    )

    assert 'symbols:"getusersubscription"^37.5' in clause
    assert 'content:"getusersubscription"^0.25' in clause
