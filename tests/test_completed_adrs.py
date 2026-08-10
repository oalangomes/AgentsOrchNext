from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from agentsorch.adapters import (
    BaseProcessAdapter,
    ClaudeCliAdapter,
    CoderAdapterError,
    CoderInvocation,
    CoderResult,
    GeminiCliAdapter,
)
from agentsorch.advisor import (
    CoderConfigurationAdvisor,
    RuleBasedConfigurationAdvisor,
    apply_configuration_proposal,
)
from agentsorch.cache import PersistentCache
from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder, ContextItem, SolrKnowledgeProvider
from agentsorch.decomposition import MultiAgentDecomposer
from agentsorch.knowledge import SolrKnowledgeIndexer
from agentsorch.models import (
    CoderDefinition,
    ContextProfileDefinition,
    ExecutionPlan,
    PlanStep,
    UserRequest,
)
from agentsorch.planner import Planner
from agentsorch.registry import LocalRegistry
from agentsorch.runtime import RunStore, Runtime
from agentsorch.schemas import export_schemas


class ProposalAdapter:
    adapter_id = "proposal"

    def __init__(self, messages: list[str]) -> None:
        self.messages = messages

    def doctor(self, definition: CoderDefinition) -> dict[str, object]:
        return {"available": True, "coder": definition.id}

    def build_invocation(
        self,
        definition: CoderDefinition,
        step: PlanStep,
        *,
        prompt: str,
        workspace: Path,
        expected_outputs: tuple[str, ...] = (),
    ) -> CoderInvocation:
        del prompt
        return CoderInvocation(
            coder=definition.id,
            adapter=self.adapter_id,
            argv=("fake",),
            stdin="",
            workspace=workspace,
            timeout_seconds=step.timeout_seconds,
            expected_outputs=expected_outputs,
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        del invocation
        return CoderResult(
            status="succeeded",
            returncode=0,
            stdout="",
            stderr="",
            final_message=self.messages.pop(0),
        )


def test_versioned_schemas_are_exportable(tmp_path: Path) -> None:
    paths = export_schemas(tmp_path / "schemas")

    assert {path.name for path in paths} == {
        "agent-definition.v1.schema.json",
        "agent-result.v1.schema.json",
        "coder-definition.v1.schema.json",
        "configuration.v1.schema.json",
        "context-profile.v1.schema.json",
        "execution-plan.v1.schema.json",
        "flow.v1.schema.json",
        "policy.v1.schema.json",
        "profile-context-pack.v1.schema.json",
        "repository.v1.schema.json",
        "run-result.v1.schema.json",
        "canonical-context-state.v1.schema.json",
        "demand.v1.schema.json",
        "decision.v1.schema.json",
        "evidence.v1.schema.json",
        "handoff.v1.schema.json",
        "invocation.v1.schema.json",
        "receipt.v1.schema.json",
        "run-event.v1.schema.json",
        "semantic-search-intent.v1.schema.json",
        "graph-query-intent.v1.schema.json",
        "memory-candidate.v1.schema.json",
    }
    assert all(json.loads(path.read_text())["$schema"].endswith("2020-12/schema") for path in paths)


def test_configuration_advisor_proposes_then_explicitly_applies(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    proposal = RuleBasedConfigurationAdvisor(tmp_path).propose("configure quality gates")
    proposal_path = tmp_path / "proposal.yaml"
    proposal_path.write_text(yaml.safe_dump(proposal.to_mapping()), encoding="utf-8")
    config_path = tmp_path / ".agentsorch" / "config.yaml"

    apply_configuration_proposal(config_path, proposal_path)
    config = load_config(tmp_path, include_global=False)

    assert set(config.scripts) >= {"test", "lint", "typecheck"}
    assert config.gates["quality"].mode == "all"
    assert "pyproject.toml" in config.context_profiles["developer"].allowed_write_paths


def test_llm_configuration_advisor_returns_a_constrained_proposal(tmp_path: Path) -> None:
    message = json.dumps(
        {
            "rationale": ["Use the repository test command."],
            "config_patch": {
                "scripts": {
                    "test": {
                        "command": ["python3", "-m", "pytest", "-q"],
                        "read_only": True,
                    }
                }
            },
        }
    )
    coder = CoderDefinition(
        "codex",
        "proposal",
        "fake",
        allowed_options={"reasoning_effort": ("low",)},
    )

    proposal = CoderConfigurationAdvisor(
        workspace=tmp_path,
        coder=coder,
        adapter=ProposalAdapter([message]),
        reasoning_effort="low",
    ).propose("configure tests")

    assert proposal.generated_by == "coder:codex"
    assert proposal.config_patch["scripts"]


def test_context_cache_hits_and_invalidates_on_workspace_change(tmp_path: Path) -> None:
    source = tmp_path / "src" / "service.py"
    source.parent.mkdir()
    source.write_text("class Service:\n    pass\n", encoding="utf-8")
    config = load_config(tmp_path, include_global=False)
    request = UserRequest(text="testar classe Service")
    step = PlanStep(
        id="implementation",
        agent="engineering-delivery",
        context_profile="developer",
        coder="codex",
        needs=(),
    )
    plan = ExecutionPlan(
        id="plan-cache",
        request=request,
        flow="test_coverage",
        steps=(step,),
        requires_confirmation=False,
    )
    builder = ContextBuilder(
        workspace=tmp_path,
        profiles=config.context_profiles,
        cache=PersistentCache(tmp_path / ".agentsorch" / "cache", ttl_seconds=60),
    )

    first = builder.build(request=request, step=step, plan=plan)
    second = builder.build(request=request, step=step, plan=plan)
    source.write_text("class Service:\n    changed = True\n", encoding="utf-8")
    third = builder.build(request=request, step=step, plan=plan)

    assert first.cache_hit is False
    assert second.cache_hit is True
    assert third.cache_hit is False
    assert third.checksum != first.checksum


def test_context_summarizes_oversized_evidence(tmp_path: Path) -> None:
    source = tmp_path / "src" / "large_service.py"
    source.parent.mkdir()
    source.write_text(
        "\n".join(f"Service important line {index}" for index in range(1000)),
        encoding="utf-8",
    )
    profile = ContextProfileDefinition(
        id="developer",
        target_agent_types=("developer",),
        collectors=("target_files",),
        max_items=10,
        max_input_tokens=400,
        summarize_oversized=True,
    )
    request = UserRequest(text="alterar classe Service")
    step = PlanStep(
        id="implementation",
        agent="engineering-delivery",
        context_profile="developer",
        coder="codex",
        needs=(),
        max_context_tokens=400,
    )
    plan = ExecutionPlan("plan-summary", request, "feature", (step,), False)

    pack = ContextBuilder(workspace=tmp_path, profiles={"developer": profile}).build(
        request=request, step=step, plan=plan
    )

    assert pack.items
    assert pack.items[0].metadata["summarized"] is True
    assert pack.items[0].metadata["summary_strategy"] == "extractive-query-aware-v1"


def test_solr_uses_dynamic_vector_and_scoped_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = SolrKnowledgeProvider(
        "knowledge",
        {
            "endpoint": "http://solr.test/solr",
            "collection": "knowledge",
            "embedding": {"endpoint": "http://embedding.test", "model": "embed"},
            "filters": {"acl": ["engineering"]},
        },
    )
    captured: list[dict[str, object]] = []
    monkeypatch.setattr(provider, "_embed_query", lambda query: (0.1, 0.2))

    def fake_request(collection: str, params: dict[str, object]) -> tuple[ContextItem, ...]:
        del collection
        captured.append(params)
        return ()

    monkeypatch.setattr(provider, "_request", fake_request)
    profile = ContextProfileDefinition(
        id="developer",
        target_agent_types=("developer",),
        collectors=(),
        providers=("knowledge",),
        knowledge_types=("code",),
        retrieval_filters={"repository": "${repository}", "trust_level": "trusted"},
    )

    provider.search(
        query="payment",
        profile=profile,
        scope={"repository": "billing"},
        limit=5,
    )

    assert str(captured[0]["q"]).startswith("{!knn")
    filter_queries = captured[0]["fq"]
    assert isinstance(filter_queries, list)
    assert set(filter_queries) == {
        'knowledge_type:("code")',
        'acl:("engineering")',
        'repository:("billing")',
        'trust_level:("trusted")',
    }


def test_solr_indexer_chunks_and_posts_documents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "docs" / "architecture.md"
    source.parent.mkdir()
    source.write_text("A" * 150)
    indexer = SolrKnowledgeIndexer(
        provider_id="knowledge",
        config={
            "endpoint": "http://solr.test/solr",
            "collections": {"decisions": "decisions"},
        },
        workspace=tmp_path,
        chunk_size=60,
        chunk_overlap=10,
    )
    posted: list[tuple[str, object]] = []
    monkeypatch.setattr(
        indexer, "_post_update", lambda collection, payload: posted.append((collection, payload))
    )

    result = indexer.ingest((source,), tags=("architecture",), acl=("team-a",))

    assert result.documents == 3
    documents = posted[0][1]
    assert isinstance(documents, list)
    assert documents[0]["knowledge_type"] == "decisions"
    assert documents[0]["acl"] == ["team-a"]
    assert documents[0]["related_ids"]


def test_solr_indexer_bootstraps_missing_collections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    indexer = SolrKnowledgeIndexer(
        provider_id="knowledge",
        config={
            "endpoint": "http://solr.test/solr",
            "collection": "knowledge",
            "collections": {"code": "code"},
        },
        workspace=tmp_path,
    )
    urls: list[str] = []

    def fake_request(url: str) -> dict[str, object]:
        urls.append(url)
        return {"collections": ["code"]} if "action=LIST" in url else {}

    monkeypatch.setattr(indexer, "_request_json", fake_request)

    assert indexer.ensure_collections() == ("code", "knowledge")
    assert any("action=CREATE" in url and "name=knowledge" in url for url in urls)


def test_claude_and_gemini_adapters_translate_supported_options(tmp_path: Path) -> None:
    step = PlanStep(
        id="implementation",
        agent="engineering-delivery",
        context_profile="developer",
        coder="other",
        needs=(),
        model="model-x",
        sandbox="read-only",
    )
    claude = ClaudeCliAdapter().build_invocation(
        CoderDefinition("claude", "claude-cli", "claude"), step, prompt="x", workspace=tmp_path
    )
    gemini = GeminiCliAdapter().build_invocation(
        CoderDefinition("gemini", "gemini-cli", "gemini"), step, prompt="x", workspace=tmp_path
    )

    assert claude.argv[-2:] == ("--permission-mode", "plan")
    assert ("--model", "model-x") == claude.argv[claude.argv.index("--model") :][:2]
    assert ("--approval-mode", "plan") == gemini.argv[gemini.argv.index("--approval-mode") :][:2]
    with pytest.raises(CoderAdapterError, match="reasoning_effort"):
        ClaudeCliAdapter().build_invocation(
            CoderDefinition("claude", "claude-cli", "claude"),
            replace(step, reasoning_effort="high"),
            prompt="x",
            workspace=tmp_path,
        )


def test_multiagent_decomposition_uses_consensus_and_deterministic_validation(
    tmp_path: Path,
) -> None:
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
    )
    baseline = config.flows["test_coverage"]
    proposal = json.dumps(
        {
            "id": "focused-tests",
            "trigger": {"intents": ["tests"]},
            "steps": [
                {
                    "id": "implementation",
                    "agent": "engineering-delivery",
                    "context_profile": "developer",
                    "coder": "codex",
                },
                {
                    "id": "qa",
                    "agent": "qa-spec",
                    "context_profile": "qa",
                    "needs": ["implementation"],
                },
            ],
            "rationale": "focused",
        }
    )
    decomposer = MultiAgentDecomposer(
        workspace=tmp_path,
        agents=registry.agents,
        coders=config.coders,
        profiles=config.context_profiles,
        flows=config.flows,
        planner=planner,
        adapter=ProposalAdapter([proposal, proposal]),
        coder_id="codex",
        advisor_ids=("functional-planner", "architecture-planner"),
        gate_ids=(),
        source_text=registry.source_text,
    )

    result = decomposer.decompose(
        UserRequest("cobrir testes", intent="tests"), baseline_flow=baseline
    )

    assert result.flow.id == "focused-tests"
    assert result.evidence[-1]["selected_advisor"] in {
        "functional-planner",
        "architecture-planner",
    }


def test_runtime_retries_and_composite_any_gate(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    fake_coder = tmp_path / "fake-coder"
    fake_coder.write_text(
        "#!/bin/sh\n"
        "mkdir -p tests\n"
        "count=$(cat tests/.attempt 2>/dev/null || printf 0)\n"
        "count=$((count + 1))\n"
        "printf '%s' \"$count\" > tests/.attempt\n"
        'if [ "$count" -eq 1 ]; then exit 1; fi\n'
        "printf done > tests/generated.txt; printf success\n"
    )
    fake_coder.chmod(0o755)
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "coders": {"codex": {"adapter": "generic-cli", "command": str(fake_coder)}},
                "flows": {
                    "test_coverage": {
                        "steps": [
                            {
                                "id": "implementation",
                                "agent": "engineering-delivery",
                                "context_profile": "developer",
                                "coder": "codex",
                                "retries": 1,
                                "gates": ["quality"],
                            }
                        ]
                    }
                },
                "scripts": {
                    "fail": {"command": ["python3", "-c", "raise SystemExit(1)"]},
                    "pass": {"command": ["python3", "-c", "raise SystemExit(0)"]},
                },
                "gates": {"quality": {"mode": "any", "scripts": ["fail", "pass"]}},
                "policies": {"retry_backoff_seconds": 0},
            }
        )
    )
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        gate_ids=set(config.scripts) | set(config.gates),
    )
    plan = planner.plan(UserRequest("cobrir testes", intent="tests"))
    result = Runtime(
        workspace=tmp_path,
        config=config,
        registry=registry,
        context_builder=ContextBuilder(
            workspace=tmp_path, profiles=config.context_profiles, scripts=config.scripts
        ),
    ).execute(plan, confirmed=True)

    assert result.status == "succeeded"
    assert result.steps[0].attempts == 2
    assert result.steps[0].gates[0].status == "passed"


def test_process_cancellation_and_run_retention(tmp_path: Path) -> None:
    command = tmp_path / "slow"
    command.write_text("#!/bin/sh\nsleep 5\n")
    command.chmod(0o755)
    cancel = tmp_path / "cancel"
    cancel.write_text("cancel")
    invocation = CoderInvocation(
        coder="slow",
        adapter="generic-cli",
        argv=(str(command),),
        stdin="",
        workspace=tmp_path,
        timeout_seconds=10,
        cancel_file=cancel,
    )

    started = time.monotonic()
    result = BaseProcessAdapter().run(invocation)

    assert result.status == "cancelled"
    assert time.monotonic() - started < 2
    runs = tmp_path / ".agentsorch" / "runs"
    for index in range(3):
        directory = runs / f"run-{index}"
        directory.mkdir(parents=True)
        (directory / "result.yaml").write_text("status: succeeded\n", encoding="utf-8")
        modified = time.time() + index
        os.utime(directory, (modified, modified))
    assert RunStore.prune(tmp_path, retention_days=10_000, max_runs=1) == 2


def _initialize_git_repository(path: Path) -> None:
    (path / "README.md").write_text("test repository\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "AgentsOrch Test",
            "GIT_AUTHOR_EMAIL": "agentsorch@example.test",
            "GIT_COMMITTER_NAME": "AgentsOrch Test",
            "GIT_COMMITTER_EMAIL": "agentsorch@example.test",
        }
    )
    subprocess.run(["git", "init", "-q"], cwd=path, check=True, env=env)
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True, env=env)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=path, check=True, env=env)
