from __future__ import annotations

from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder, ContextItem, SolrKnowledgeProvider
from agentsorch.models import (
    ContextProfileDefinition,
    ExecutionPlan,
    PlanStep,
    UserRequest,
)


class FakeKnowledgeProvider:
    provider_id = "knowledge"

    def search(
        self,
        *,
        query: str,
        profile: ContextProfileDefinition,
        scope: dict[str, object],
        limit: int,
    ) -> tuple[ContextItem, ...]:
        del profile, scope, limit
        return (
            ContextItem(
                id="issue:446",
                knowledge_type="work_items",
                source="github://issues/446",
                content=f"Evidence for {query}",
                revision="1",
            ),
        )


def test_context_builder_collects_target_file_and_tracks_provenance(tmp_path: Path) -> None:
    source = tmp_path / "src" / "payment_service.py"
    source.parent.mkdir()
    source.write_text("class PaymentService:\n    pass\n", encoding="utf-8")
    config = load_config(tmp_path, include_global=False)
    step = PlanStep(
        id="implementation",
        agent="engineering-delivery",
        context_profile="developer",
        coder="codex",
        needs=(),
    )
    request = UserRequest(text="cobrir testes da classe PaymentService", intent="tests")
    plan = ExecutionPlan(
        id="plan_test",
        request=request,
        flow="test_coverage",
        steps=(step,),
        requires_confirmation=False,
    )

    pack = ContextBuilder(
        workspace=tmp_path,
        profiles=config.context_profiles,
    ).build(request=request, step=step, plan=plan)

    assert any(item.source == "src/payment_service.py" for item in pack.items)
    assert pack.estimated_tokens <= pack.max_input_tokens
    assert pack.checksum.startswith("sha256:")
    assert pack.generated_at
    assert {item["id"] for item in pack.collector_metadata} >= {"target_files", "git_state"}


def test_context_builder_uses_profile_provider_and_handoff(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "context-profiles.yaml").write_text(
        """context_profiles:
  qa:
    providers: [local, knowledge]
""",
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    step = PlanStep(
        id="qa",
        agent="qa-spec",
        context_profile="qa",
        coder=None,
        needs=("implementation",),
        handoff=("files_changed",),
    )
    request = UserRequest(text="verify payment tests")
    plan = ExecutionPlan(
        id="plan_test",
        request=request,
        flow="test_coverage",
        steps=(step,),
        requires_confirmation=False,
    )

    pack = ContextBuilder(
        workspace=tmp_path,
        profiles=config.context_profiles,
        providers={"knowledge": FakeKnowledgeProvider()},
    ).build(
        request=request,
        step=step,
        plan=plan,
        previous_results={"implementation": {"files_changed": ["tests/test_payment.py"]}},
    )

    assert any(item.id == "issue:446" for item in pack.items)
    assert any(item.id == "handoff:implementation:files_changed" for item in pack.items)


def test_solr_provider_expands_relations_with_bounded_depth(
    monkeypatch: object,
) -> None:
    provider = SolrKnowledgeProvider(
        "knowledge",
        {
            "endpoint": "http://solr.test/solr",
            "collection": "knowledge",
        },
    )

    def fake_request(collection: str, params: dict[str, str | int]) -> tuple[ContextItem, ...]:
        del collection
        if str(params["q"]).startswith("{!terms"):
            return (
                ContextItem(
                    id="source:runtime",
                    knowledge_type="code",
                    source="repo://runtime.py",
                    content="runtime implementation",
                ),
            )
        return (
            ContextItem(
                id="issue:446",
                knowledge_type="work_items",
                source="github://issues/446",
                content="governed invocation",
                metadata={"related_ids": ["source:runtime"]},
            ),
        )

    from _pytest.monkeypatch import MonkeyPatch

    assert isinstance(monkeypatch, MonkeyPatch)
    monkeypatch.setattr(provider, "_request", fake_request)
    profile = ContextProfileDefinition(
        id="developer",
        target_agent_types=("developer",),
        collectors=(),
        providers=("knowledge",),
        knowledge_types=("work_items",),
        max_depth=2,
    )

    items = provider.search(query="runtime", profile=profile, limit=10)

    assert [item.id for item in items] == ["issue:446", "source:runtime"]
