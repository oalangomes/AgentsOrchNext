from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import cast

from agentsorch.configuration import load_config
from agentsorch.context import (
    ContextItem,
    ContextProjector,
    ContextView,
    evaluate_projection_recall,
)
from agentsorch.models import ContextProfileDefinition, EvidenceRequirement


def _profile() -> ContextProfileDefinition:
    return ContextProfileDefinition(
        id="developer",
        max_items=20,
        max_input_tokens=500,
        category_budgets={"business_rules": 20, "code": 80, "tests": 80},
        priorities={"business_rules": 100, "code": 90, "tests": 80},
        evidence_requirements=(
            EvidenceRequirement("rules", "business_rules", minimum_relevant=1, priority=100),
            EvidenceRequirement("code", "code", minimum_relevant=1, priority=90),
            EvidenceRequirement("tests", "tests", minimum_relevant=1, priority=80),
        ),
    )


def _evidence(
    item_id: str,
    knowledge_type: str,
    content: str,
    *,
    authority: float = 0.5,
    metadata: dict[str, object] | None = None,
) -> ContextItem:
    return ContextItem(
        id=item_id,
        knowledge_type=knowledge_type,
        source=f"{knowledge_type}/{item_id}.txt",
        content=content,
        metadata={
            "canonical_state": True,
            "state_field": "evidence",
            "evidence_id": item_id,
            "evaluation": {"authority": authority, "relevance": 0.9},
            "query_terms": ["authorized subject"],
            **(metadata or {}),
        },
    )


def test_composer_reallocates_budget_preserves_canonical_and_required_coverage() -> None:
    late_rule = "\n".join(
        [*(f"background line {index}" for index in range(60)), "Authorized subject must be active"]
    )
    items = [
        _evidence("canonical-rule", "business_rules", late_rule, authority=0.95),
        _evidence("code", "code", "def get_history(): return []"),
        _evidence("tests", "tests", "def test_get_history(): assert True"),
    ]

    result = ContextProjector().compose(items=items, profile=_profile(), max_tokens=500)

    assert {item.id for item in result.items} == {"canonical-rule", "code", "tests"}
    assert any("Authorized subject" in item.content for item in result.items)
    assert result.estimated_tokens <= 500
    assert result.budget_usage["business_rules"] > 20
    assert result.telemetry["dynamic_budget_reallocation"] is True
    assert result.telemetry["coverage_requirements_lost"] == []
    assert result.telemetry["unused_budget"] == 500 - result.estimated_tokens


def test_composer_compaction_preserves_higher_authority_canonical_source() -> None:
    identity = "api:account-history"
    source = _evidence(
        "openapi",
        "contract",
        '{"path":"/history","operation":"read_account_history","description":"canonical"}',
        authority=0.9,
        metadata={
            "knowledge_identity": identity,
            "knowledge_source_id": "api-contract",
            "source_of_truth": True,
        },
    )
    derived = _evidence(
        "api-docs",
        "contract",
        '{"path":"/history","name":"read_account_history","classification":"api","noise":"'
        + "x" * 1000
        + '"}',
        authority=0.5,
        metadata={
            "knowledge_identity": identity,
            "artifact_id": "generated-api-docs",
            "derived_from": ["api-contract"],
            "structured": True,
            "artifact_freshness": "fresh",
            "artifact_validation": "valid",
        },
    )
    profile = replace(_profile(), evidence_requirements=(), category_budgets={})

    result = ContextProjector().compose(
        items=[source, derived], profile=profile, max_tokens=200
    )

    assert len(result.items) == 1
    retained = result.items[0]
    assert retained.id == "openapi"
    assert "noise" not in retained.content
    representations = cast(list[object], retained.metadata["compacted_representations"])
    assert representations == [
        {
            "id": "openapi",
            "source": "contract/openapi.txt",
            "source_ref": "contract/openapi.txt",
            "derived_from": [],
        },
        {
            "id": "api-docs",
            "source": "contract/api-docs.txt",
            "source_ref": "contract/api-docs.txt",
            "derived_from": ["api-contract"],
        },
    ]
    assert result.telemetry["source_derived_compaction_performed"] is True
    assert result.estimated_tokens <= 200


def test_composer_uses_validation_after_equal_authority_and_freshness() -> None:
    identity = "index:service-inventory"
    unknown = _evidence(
        "unknown-inventory",
        "code",
        '{"symbol":"process_record","validation":"unknown"}',
        metadata={
            "knowledge_identity": identity,
            "artifact_id": "inventory-unknown",
            "structured": True,
            "artifact_freshness": "fresh",
            "artifact_validation": "unknown",
        },
    )
    valid = _evidence(
        "valid-inventory",
        "code",
        '{"symbol":"process_record","validation":"valid"}',
        metadata={
            "knowledge_identity": identity,
            "artifact_id": "inventory-valid",
            "structured": True,
            "artifact_freshness": "fresh",
            "artifact_validation": "valid",
        },
    )
    profile = replace(_profile(), evidence_requirements=(), category_budgets={})

    result = ContextProjector().compose(
        items=[unknown, valid], profile=profile, max_tokens=200
    )

    assert [item.id for item in result.items] == ["valid-inventory"]
    representations = cast(
        list[dict[str, object]],
        result.items[0].metadata["compacted_representations"],
    )
    assert {item["id"] for item in representations} == {
        "unknown-inventory",
        "valid-inventory",
    }


def test_projection_recall_is_offline_and_uses_resolver_selected_refs(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    view = ContextView(
        schema_version=2,
        profile="developer",
        step_id="execute",
        demand_id="demand",
        plan_id="plan",
        plan_version=1,
        state_version=1,
        state_checksum="sha256:state",
        objective="implement",
        repository=str(tmp_path),
        items=(),
        constraints={},
        expected_outputs=(),
        evidence_refs=("a", "b"),
        estimated_tokens=0,
        budget_usage={},
        truncated=False,
        checksum="sha256:view",
        generated_at="2026-01-01T00:00:00Z",
        instructions=config.context_profiles["developer"].instructions,
        projection={},
    )

    metrics = evaluate_projection_recall(("a", "b", "c"), view)

    assert metrics.projected_selected == 2
    assert metrics.recall == 2 / 3


def test_projector_uses_resolver_satisfaction_instead_of_type_overlap() -> None:
    profile = replace(
        _profile(),
        max_items=1,
        evidence_requirements=(
            EvidenceRequirement("code", "code", minimum_relevant=1, priority=90),
        ),
        category_budgets={},
    )
    generic = _evidence(
        "generic",
        "code",
        "def get_history(): return []",
        authority=1.0,
        metadata={"satisfied_requirements": []},
    )
    satisfying = _evidence(
        "exact",
        "code",
        "def get_order_history(): return []",
        authority=0.1,
        metadata={"satisfied_requirements": ["code"]},
    )

    result = ContextProjector().compose(
        items=[generic, satisfying], profile=profile, max_tokens=200
    )

    assert [item.id for item in result.items] == ["exact"]
    assert result.telemetry["coverage_requirements_lost"] == []


def test_projector_does_not_report_loss_when_resolver_never_had_satisfaction() -> None:
    profile = replace(
        _profile(),
        max_items=1,
        evidence_requirements=(
            EvidenceRequirement("code", "code", minimum_relevant=1, priority=90),
        ),
        category_budgets={},
    )
    generic = _evidence(
        "generic",
        "code",
        "def get_history(): return []",
        metadata={"satisfied_requirements": []},
    )

    result = ContextProjector().compose(
        items=[generic], profile=profile, max_tokens=200
    )

    assert result.telemetry["coverage_requirements_lost"] == []


def test_projector_reports_real_satisfying_evidence_lost_to_budget() -> None:
    profile = replace(
        _profile(),
        max_items=2,
        evidence_requirements=(
            EvidenceRequirement("code", "code", minimum_relevant=1, priority=90),
        ),
        category_budgets={},
    )
    satisfying = _evidence(
        "exact",
        "code",
        "x" * 400,
        metadata={"satisfied_requirements": ["code"]},
    )
    generic = _evidence(
        "generic",
        "code",
        "ok",
        metadata={"satisfied_requirements": []},
    )

    result = ContextProjector().compose(
        items=[satisfying, generic], profile=profile, max_tokens=2
    )

    assert [item.id for item in result.items] == ["generic"]
    assert result.telemetry["coverage_requirements_lost"] == ["code"]


def test_projector_does_not_use_legacy_type_or_capability_fallback() -> None:
    requirement = EvidenceRequirement(
        "implementation",
        "code",
        minimum_relevant=1,
        capabilities=("implementation",),
        priority=90,
    )
    profile = replace(
        _profile(),
        evidence_requirements=(requirement,),
        category_budgets={},
    )
    legacy = _evidence(
        "legacy",
        "code",
        "def generic(): return []",
        metadata={"capabilities": ["implementation"]},
    )

    result = ContextProjector().compose(
        items=[legacy], profile=profile, max_tokens=200
    )

    assert [item.id for item in result.items] == ["legacy"]
    assert result.telemetry["coverage_requirements_lost"] == []


def test_projector_detects_satisfaction_lost_before_compaction() -> None:
    profile = replace(
        _profile(),
        state_exclude=("code",),
        evidence_requirements=(
            EvidenceRequirement("code", "code", minimum_relevant=1, priority=90),
        ),
        category_budgets={},
    )
    satisfying = _evidence(
        "exact",
        "code",
        "def get_order_history(): return []",
        metadata={"satisfied_requirements": ["code"]},
    )

    result = ContextProjector().compose(
        items=[satisfying], profile=profile, max_tokens=200
    )

    assert result.items == ()
    assert result.telemetry["coverage_requirements_lost"] == ["code"]
