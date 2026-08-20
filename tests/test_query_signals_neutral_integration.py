from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import cast

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.context.resolution import ContextProviderDefinition, ContextResolver
from agentsorch.contracts import Demand
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement, UserRequest
from agentsorch.planner import Planner
from agentsorch.context.query.planning import QueryPlanningPolicy, QueryTranslationPolicy
from agentsorch.runtime import Runtime
from agentsorch.state import replay_run


class HistoryTranslator:
    provider_id = "fixture"

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        del source_language, target_language
        return {"histórico": "history"}.get(text.casefold(), text)


def test_get_order_history_intent_survives_every_context_layer(tmp_path: Path) -> None:
    (tmp_path / ".agentsorch").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "orders.py").write_text(
        "def generic_history_report():\n"
        "    return 'audit history records'\n"
        "\n\n\n"
        "def get_order_history():\n"
        "    return ['order-history']\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "noise.py").write_text(
        "def medication_history():\n    return 'audit history records'\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_orders.py").write_text(
        "def test_get_order_history():\n    assert get_order_history()\n",
        encoding="utf-8",
    )

    base = load_config(tmp_path, include_global=False)
    provider = ContextProviderDefinition(
        id="local-semantic-code",
        adapter="local-semantic-code",
        capabilities=("discovery", "code", "tests", "implementation"),
        settings={
            "file_patterns": ["*.py"],
            "context_lines": 0,
            "merge_adjacent_lines": 0,
            "max_matches": 40,
            "knowledge_type_rules": [
                {"pattern": "tests/**", "knowledge_type": "tests"},
            ],
            "categorization_rules": [
                {
                    "name": "history-behavior",
                    "pattern": "audit history records",
                    "semantic_type": "behavior",
                }
            ],
        },
    )
    profile = ContextProfileDefinition(
        id="developer",
        providers=(provider.id,),
        knowledge_types=("code", "tests"),
        max_items=12,
        max_input_tokens=4_000,
        evidence_requirements=(
            EvidenceRequirement(
                "implementation",
                "code",
                required=True,
                minimum_relevant=1,
                capabilities=("implementation",),
                priority=100,
            ),
            EvidenceRequirement(
                "tests",
                "tests",
                required=True,
                minimum_relevant=1,
                priority=90,
            ),
        ),
    )
    query_policy = QueryPlanningPolicy(
        translation=QueryTranslationPolicy(
            enabled=True,
            provider="fixture",
            source_language="pt",
            target_languages=("en",),
        )
    )
    config = replace(
        base,
        context_profiles={"developer": profile},
        context_providers={provider.id: provider},
        context_resolution=replace(
            base.context_resolution,
            providers=(provider.id,),
            max_query_terms=16,
            max_targeted_passes=0,
        ),
        query_planning=query_policy,
        default_profile="developer",
    )
    request = UserRequest(
        text=(
            "Implemente get_order_history com histórico auditável e audit history records, "
            "incluindo testes focados."
        ),
        repo="current",
    )
    demand = Demand.from_request(request)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    plan = planner.plan(request)
    resolver = ContextResolver(
        providers=config.context_providers,
        policy=config.context_resolution,
        query_planning=query_policy,
        query_translator=HistoryTranslator(),
    )

    result = Runtime(
        workspace=tmp_path,
        config=config,
        context_builder=ContextBuilder(tmp_path, config.context_profiles),
        context_resolver=resolver,
    ).execute(demand, plan, confirmed=True, dry_run=True)

    resolution = json.loads(
        (result.run_directory / "context-resolution" / "execute.json").read_text(
            encoding="utf-8"
        )
    )
    view = json.loads(
        (result.run_directory / "contexts" / "execute.json").read_text(encoding="utf-8")
    )
    signals = {item["value"]: item for item in resolution["query"]["signals"]}
    assert signals["history"]["source"] == "identifier_derived"
    assert signals["history"]["derived_from"] == "get_order_history"
    assert signals["history"]["protected"] is True
    assert sum(
        item["protected"] and item["source"] == "identifier_derived"
        for item in resolution["query"]["signals"]
    ) == 2

    order_slices = [
        item for item in resolution["candidates"] if item["source"] == "src/orders.py"
    ]
    assert len(order_slices) >= 2
    assert resolution["conflicts"] == []
    coverage = {
        item["requirement_id"]: item for item in resolution["coverage"]["requirements"]
    }
    assert resolution["coverage"]["satisfied"] is True
    assert coverage["implementation"]["rejected_by_reason"].get(
        "insufficient_query_support", 0
    ) >= 1
    assert all(
        item["query_support"]["sufficient"]
        for item in coverage["implementation"]["satisfied_by"]
    )
    assert view["projection"]["coverage_requirements_lost"] == []
    assert any(
        "implementation" in item["metadata"].get("satisfied_requirements", [])
        for item in view["items"]
    )

    state = replay_run(result.run_directory)
    assert all(item.metadata.get("source_candidate_id") for item in state.evidence)
    assert any(
        "implementation"
        in cast(list[object], item.metadata.get("satisfied_requirements", []))
        for item in state.evidence
    )
