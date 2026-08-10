from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import yaml
from click.testing import CliRunner

from agentsorch.cli import main
from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder, ContextItem, build_knowledge_providers
from agentsorch.contracts import CanonicalContextState, Decision, Demand, GraphQueryIntent
from agentsorch.memory import LocalMemoryProvider
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.registry import LocalRegistry
from agentsorch.retrieval import InMemoryGraphProvider
from agentsorch.runtime import Runtime
from agentsorch.state import (
    EventStore,
    StateConflictError,
    StateMerger,
    StateStore,
    load_run_state,
    replay_run,
)


def test_run_materializes_governed_artifacts_and_replays(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "ask",
            "cobrir testes",
            "--intent",
            "tests",
            "--constraint",
            "alterar somente testes",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    run = next((tmp_path / ".agentsorch" / "runs").iterdir())
    state = load_run_state(run)
    replayed = replay_run(run)

    assert replayed.checksum == state.checksum
    assert state.execution["run_status"] == "succeeded"
    assert state.evidence
    assert (run / "demand.yaml").is_file()
    demand = yaml.safe_load((run / "demand.yaml").read_text(encoding="utf-8"))
    assert demand["constraints"] == ["alterar somente testes"]
    assert (run / "plans" / "plan-v1.yaml").is_file()
    assert (run / "state" / "state-v0.yaml").is_file()
    assert len(list((run / "invocations").glob("*.yaml"))) == 2
    assert len(list((run / "receipts").glob("*.yaml"))) == 2
    pack = yaml.safe_load((run / "context" / "qa.yaml").read_text(encoding="utf-8"))
    assert pack["state_version"] > 0
    assert pack["evidence_refs"]
    assert isinstance(pack["budget_usage"], dict)
    plan_view = next(item for item in pack["items"] if item["knowledge_type"] == "plan")
    assert "current_step: qa" in plan_view["content"]
    assert "steps:" not in plan_view["content"]


def test_replan_fork_compare_and_resume_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    created = runner.invoke(
        main,
        ["-C", str(tmp_path), "ask", "cobrir testes", "--intent", "tests", "--dry-run"],
    )
    assert created.exit_code == 0, created.output
    run_directory = next((tmp_path / ".agentsorch" / "runs").iterdir())
    run_id = run_directory.name
    evidence_id = load_run_state(run_directory).evidence[0].id

    replanned = runner.invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "runs",
            "replan",
            run_id,
            "--reason",
            "new dependency",
            "--evidence",
            evidence_id,
        ],
    )
    forked = runner.invoke(main, ["-C", str(tmp_path), "runs", "fork", run_id, "fork-comparison"])
    replayed = runner.invoke(main, ["-C", str(tmp_path), "runs", "replay", "fork-comparison"])
    compared = runner.invoke(
        main,
        ["-C", str(tmp_path), "runs", "compare", run_id, "fork-comparison"],
    )
    drifted = runner.invoke(main, ["-C", str(tmp_path), "runs", "drift", run_id])
    merged = runner.invoke(
        main,
        ["-C", str(tmp_path), "runs", "merge", run_id, "fork-comparison", "merged-run"],
    )
    merged_replay = runner.invoke(main, ["-C", str(tmp_path), "runs", "replay", "merged-run"])
    resumed = runner.invoke(
        main,
        ["-C", str(tmp_path), "runs", "resume", run_id, "--confirmed", "--dry-run"],
    )

    for result in (
        replanned,
        forked,
        replayed,
        compared,
        drifted,
        merged,
        merged_replay,
        resumed,
    ):
        assert result.exit_code == 0, result.output
    assert "version: 2" in replanned.output
    assert evidence_id in replanned.output
    assert "matches_persisted: true" in replayed.output
    assert "drift_detected: false" in drifted.output
    assert "matches_persisted: true" in merged_replay.output
    assert (
        load_run_state(tmp_path / ".agentsorch" / "runs" / "merged-run").execution["run_status"]
        == "merged"
    )
    assert (tmp_path / ".agentsorch" / "runs" / run_id / "plans" / "plan-v2.yaml").is_file()


def test_structured_agent_result_evolves_state(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    coder = tmp_path / "structured-coder"
    coder.write_text(
        '#!/bin/sh\nprintf \'%s\\n\' \'{"summary":"dependency discovered",'
        '"outputs":{"analysis":"done"},'
        '"decisions":[{"statement":"preserve public API"}],'
        '"evidence":[{"kind":"analysis","source":"agent://result",'
        '"content":"API is externally consumed"}],'
        '"replan_requested":{"reason":"new dependency"}}\'\n',
        encoding="utf-8",
    )
    coder.chmod(0o755)
    _write_config(
        tmp_path,
        {
            "coders": {"codex": {"adapter": "generic-cli", "command": str(coder)}},
            "flows": {
                "structured": {
                    "trigger": {"intents": ["structured"]},
                    "steps": [
                        {
                            "id": "analysis",
                            "agent": "engineering-delivery",
                            "context_profile": "developer",
                            "coder": "codex",
                        }
                    ],
                }
            },
        },
    )
    app = _runtime(tmp_path)
    plan = app[1].plan(UserRequest(text="analyze", intent="structured"), sandbox="read-only")
    result = app[0].execute(plan, confirmed=True)
    state = load_run_state(result.run_directory)

    assert result.status == "replan_requested"
    assert result.steps[0].status == "replan_requested"
    assert state.decisions[0].statement == "preserve public API"
    assert any(item.source == "agent://result" for item in state.evidence)
    assert set(state.decisions[0].evidence_refs) <= {item.id for item in state.evidence}
    replan_request = state.execution["replan_requested"]
    assert isinstance(replan_request, dict)
    assert replan_request["reason"] == "new dependency"
    assert replay_run(result.run_directory).checksum == state.checksum


def test_read_only_independent_steps_run_in_parallel(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    coder = tmp_path / "slow-coder"
    coder.write_text("#!/bin/sh\nsleep 0.2\nprintf 'done\\n'\n", encoding="utf-8")
    coder.chmod(0o755)
    _write_config(
        tmp_path,
        {
            "coders": {"codex": {"adapter": "generic-cli", "command": str(coder)}},
            "policies": {"max_parallel_steps": 2},
            "flows": {
                "parallel": {
                    "trigger": {"intents": ["parallel"]},
                    "steps": [
                        {
                            "id": "left",
                            "agent": "engineering-delivery",
                            "context_profile": "developer",
                            "coder": "codex",
                        },
                        {
                            "id": "right",
                            "agent": "engineering-delivery",
                            "context_profile": "developer",
                            "coder": "codex",
                        },
                    ],
                }
            },
        },
    )
    runtime, planner = _runtime(tmp_path)
    plan = planner.plan(UserRequest(text="parallel", intent="parallel"), sandbox="read-only")
    result = runtime.execute(plan, confirmed=True)
    events = [
        json.loads(line)
        for line in (result.run_directory / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    coder_events = [event["type"] for event in events if event["type"].startswith("coder.")]

    assert result.status == "succeeded"
    assert coder_events[:2] == ["coder.started", "coder.started"]
    assert (
        replay_run(result.run_directory).checksum == load_run_state(result.run_directory).checksum
    )


def test_memory_requires_candidate_approval_and_state_merge_detects_conflicts(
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
    plan = planner.plan(UserRequest(text="tests", intent="tests"))
    base = CanonicalContextState.initial(
        run_id="run-memory", demand=Demand.from_request(plan.request), plan=plan
    )
    decision = Decision(id="decision-1", statement="Run focused tests first", made_by="qa")
    successful = replace(
        base,
        decisions=(decision,),
        execution={**base.execution, "run_status": "succeeded"},
        checksum="",
    ).with_checksum()
    provider = LocalMemoryProvider(tmp_path / ".agentsorch" / "memory")
    candidate = provider.extract(successful)[0]

    assert provider.approved() == ()
    assert provider.approve(candidate.id).approved is True
    assert provider.approved()[0].statement == "Run focused tests first"

    branch = replace(successful, relevant_files=("tests/test_api.py",), checksum="").with_checksum()
    merged = StateMerger().merge(successful, (branch,))
    assert merged.relevant_files == ("tests/test_api.py",)
    conflict = replace(
        successful,
        decisions=(replace(decision, statement="Skip tests"),),
        checksum="",
    ).with_checksum()
    try:
        StateMerger().merge(successful, (conflict,))
    except StateConflictError:
        pass
    else:
        raise AssertionError("conflicting decisions must be rejected")


def test_graph_intent_is_provider_independent_and_bounded() -> None:
    nodes = {
        node_id: ContextItem(
            id=node_id,
            knowledge_type="code",
            source=f"repo://{node_id}",
            content=node_id,
            metadata={"language": "python" if node_id != "d" else "java"},
        )
        for node_id in ("a", "b", "c", "d")
    }
    provider = InMemoryGraphProvider(
        "local-graph",
        nodes=nodes,
        edges={"a": ("b",), "b": ("c", "d")},
    )

    outgoing = provider.graph_query(
        GraphQueryIntent(
            relationship="dependency",
            subject="a",
            depth=2,
            filters={"language": "python"},
        ),
        scope={},
    )
    incoming = provider.graph_query(
        GraphQueryIntent(
            relationship="dependency",
            subject="c",
            direction="dependents",
            depth=2,
        ),
        scope={},
    )

    assert [item.id for item in outgoing] == ["b", "c"]
    assert [item.id for item in incoming] == ["b", "a"]


def test_configured_local_graph_honors_relation_types_direction_and_limits(
    tmp_path: Path,
) -> None:
    providers = build_knowledge_providers(
        {
            "architecture": {
                "adapter": "local-graph",
                "max_depth": 3,
                "max_items": 2,
                "nodes": {
                    "api": {"content": "API", "metadata": {"team": "platform"}},
                    "service": {"content": "Service", "metadata": {"team": "platform"}},
                    "db": {"content": "Database", "metadata": {"team": "data"}},
                    "worker": "Worker",
                },
                "edges": [
                    {"source": "api", "target": "service", "type": "calls"},
                    {"source": "service", "target": "db", "type": "stores"},
                    {"source": "worker", "target": "service", "type": "calls"},
                ],
            }
        },
        workspace=tmp_path,
    )
    provider = providers["architecture"]
    assert isinstance(provider, InMemoryGraphProvider)

    result = provider.graph_query(
        GraphQueryIntent(
            relationship="dependency",
            subject="service",
            direction="both",
            depth=3,
            limit=1,
            relationship_types=("calls",),
        ),
        scope={},
    )

    assert [item.id for item in result] == ["api"]


def test_event_store_round_trips_malformed_unicode(tmp_path: Path) -> None:
    store = EventStore(tmp_path / "events.jsonl", "run-unicode")
    malformed = "credential-\ud800-value"

    store.append("audit.recorded", state_version=0, data={"value": malformed})

    assert store.read_all()[0].data["value"] == malformed


def test_state_store_rejects_stale_optimistic_write(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
    )
    plan = planner.plan(UserRequest(text="tests", intent="tests"))
    state = CanonicalContextState.initial(
        run_id="run-lock", demand=Demand.from_request(plan.request), plan=plan
    )
    store = StateStore(tmp_path / "state")
    store.save(state)
    next_state = replace(state, version=1, checksum="").with_checksum()
    store.save(next_state, expected_version=0)

    try:
        store.save(next_state, expected_version=0)
    except StateConflictError:
        pass
    else:
        raise AssertionError("stale state writes must be rejected")


def test_resume_rejects_repository_revision_drift(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    runtime, planner = _runtime(tmp_path)
    plan = planner.plan(UserRequest(text="tests", intent="tests"))
    result = runtime.execute(plan, dry_run=True)
    (tmp_path / "README.md").write_text("changed revision\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "AgentsOrch Test",
            "GIT_AUTHOR_EMAIL": "agentsorch@example.test",
            "GIT_COMMITTER_NAME": "AgentsOrch Test",
            "GIT_COMMITTER_EMAIL": "agentsorch@example.test",
        }
    )
    subprocess.run(["git", "commit", "-qm", "drift"], cwd=tmp_path, check=True, env=env)

    try:
        runtime.resume(result.run_id, dry_run=True)
    except ValueError as exc:
        assert "revision drift" in str(exc)
    else:
        raise AssertionError("resume must reject a different source revision")


def test_legacy_run_migration_preserves_log_and_enables_replay(tmp_path: Path) -> None:
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
    )
    plan = planner.plan(UserRequest(text="tests", intent="tests"))
    run = tmp_path / ".agentsorch" / "runs" / "legacy-run"
    (run / "context").mkdir(parents=True)
    (run / "plan.yaml").write_text(
        yaml.safe_dump(plan.to_mapping(), sort_keys=False), encoding="utf-8"
    )
    (run / "request.yaml").write_text("text: tests\n", encoding="utf-8")
    (run / "result.yaml").write_text(
        yaml.safe_dump(
            {
                "run_id": "legacy-run",
                "plan_id": plan.id,
                "status": "succeeded",
                "run_directory": str(run),
                "steps": [
                    {
                        "id": step.id,
                        "status": "succeeded",
                        "agent": step.agent,
                        "context_checksum": "legacy",
                        "summary": "done",
                        "outputs": {},
                    }
                    for step in plan.steps
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (run / "events.jsonl").write_text('{"type":"legacy.finished"}\n', encoding="utf-8")

    migrated = CliRunner().invoke(
        main,
        ["-C", str(tmp_path), "runs", "migrate", "legacy-run", "--confirmed"],
    )
    replayed = CliRunner().invoke(main, ["-C", str(tmp_path), "runs", "replay", "legacy-run"])

    assert migrated.exit_code == 0, migrated.output
    assert replayed.exit_code == 0, replayed.output
    assert "matches_persisted: true" in replayed.output
    assert (
        (run / "events.legacy.jsonl")
        .read_text(encoding="utf-8")
        .startswith('{"type":"legacy.finished"}')
    )
    assert (run / "migration.yaml").is_file()


def _runtime(tmp_path: Path) -> tuple[Runtime, Planner]:
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    planner = Planner(
        agents=registry.agents,
        flows=config.flows,
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
    )
    runtime = Runtime(
        workspace=tmp_path,
        config=config,
        registry=registry,
        context_builder=ContextBuilder(
            workspace=tmp_path,
            profiles=config.context_profiles,
            scripts=config.scripts,
        ),
    )
    return runtime, planner


def _write_config(path: Path, payload: dict[str, object]) -> None:
    directory = path / ".agentsorch"
    directory.mkdir(exist_ok=True)
    (directory / "config.yaml").write_text(
        yaml.safe_dump(payload, sort_keys=False), encoding="utf-8"
    )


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
