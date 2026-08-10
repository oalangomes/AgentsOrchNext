"""AgentsOrch command-line interface."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, cast

import click
import yaml

from agentsorch.adapters import get_coder_adapter
from agentsorch.advisor import (
    CoderConfigurationAdvisor,
    RuleBasedConfigurationAdvisor,
    apply_configuration_proposal,
)
from agentsorch.cache import PersistentCache
from agentsorch.configuration import (
    AgentsOrchConfig,
    config_template,
    dump_yaml,
    load_config,
)
from agentsorch.context import ContextBuilder, build_knowledge_providers
from agentsorch.decomposition import MultiAgentDecomposer
from agentsorch.executors import BUILTIN_EXECUTORS, ExecutorResult, ExecutorRuntime
from agentsorch.knowledge import SolrKnowledgeIndexer
from agentsorch.memory import LocalMemoryProvider
from agentsorch.models import AgentType, CoderDefinition, ExecutionPlan, PlanStep, UserRequest
from agentsorch.planner import Planner
from agentsorch.registry import LocalRegistry
from agentsorch.runtime import RunResult, RunStore, Runtime
from agentsorch.schemas import export_schemas
from agentsorch.state import (
    EventStore,
    fork_run,
    load_run_state,
    merge_runs,
    migrate_legacy_run,
    replay_run,
)
from agentsorch.ux import CoderUXAgent, HybridUXAgent, RuleBasedUXAgent, UXDecision


@dataclass(frozen=True)
class CLIContext:
    workspace: Path
    config_dir: Path | None


@dataclass(frozen=True)
class Application:
    config: AgentsOrchConfig
    registry: LocalRegistry
    planner: Planner
    context_builder: ContextBuilder
    runtime: Runtime


def _planning_options(function: Any) -> Any:
    options = [
        click.option("--intent", default=None, help="Explicit intent override."),
        click.option(
            "--constraint",
            "constraints",
            multiple=True,
            help="Immutable demand constraint; may be repeated.",
        ),
        click.option("--flow", "flow_id", default=None, help="Explicit flow override."),
        click.option(
            "--agent",
            "agent_overrides",
            multiple=True,
            metavar="STEP=AGENT",
            help="Override an agent for a specific flow step.",
        ),
        click.option(
            "--context-profile",
            "context_profile_overrides",
            multiple=True,
            metavar="STEP=PROFILE",
            help="Override a context profile for a specific flow step.",
        ),
        click.option("--coder", default=None, help="Coder override for compatible steps."),
        click.option("--model", default=None, help="Model override."),
        click.option(
            "--reasoning-effort",
            type=click.Choice(["low", "medium", "high"]),
            default=None,
        ),
        click.option("--max-context-tokens", type=click.IntRange(min=1), default=None),
        click.option(
            "--sandbox",
            type=click.Choice(["read-only", "workspace-write", "danger-full-access"]),
            default=None,
        ),
        click.option("--timeout-seconds", type=click.IntRange(min=1), default=None),
        click.option(
            "--planning-mode",
            type=click.Choice(["deterministic", "assisted"]),
            default=None,
            help="Use deterministic planning or a validated multi-advisor panel.",
        ),
    ]
    for option in reversed(options):
        function = option(function)
    return function


@click.group()
@click.option(
    "--workspace",
    "-C",
    type=click.Path(path_type=Path, file_okay=False),
    default=Path("."),
    help="Repository workspace.",
)
@click.option(
    "--config-dir",
    type=click.Path(path_type=Path, file_okay=False),
    default=None,
    help="Override the repository .agentsorch directory.",
)
@click.pass_context
def main(ctx: click.Context, workspace: Path, config_dir: Path | None) -> None:
    """Turn engineering requests into governed agent and coder executions."""

    ctx.obj = CLIContext(workspace=workspace.resolve(), config_dir=config_dir)


@main.command("init")
@click.option("--force", is_flag=True, help="Replace the generated config file.")
@click.pass_obj
def init_command(cli: CLIContext, force: bool) -> None:
    """Create a minimal repository configuration without generated scaffolding."""

    directory = cli.config_dir or cli.workspace / ".agentsorch"
    directory.mkdir(parents=True, exist_ok=True)
    config_path = directory / "config.yaml"
    ignore_path = directory / ".gitignore"
    if config_path.exists() and not force:
        raise click.ClickException(f"configuration already exists: {config_path}")
    config_path.write_text(dump_yaml(config_template()), encoding="utf-8")
    if not ignore_path.exists():
        ignore_path.write_text("runs/\ncache/\n", encoding="utf-8")
    click.echo(str(config_path))


@main.command()
@click.argument("request_text")
@_planning_options
@click.option(
    "--output",
    type=click.Path(path_type=Path, dir_okay=False),
    help="Write the plan to a YAML file.",
)
@click.pass_obj
def plan(
    cli: CLIContext,
    request_text: str,
    intent: str | None,
    constraints: tuple[str, ...],
    flow_id: str | None,
    agent_overrides: tuple[str, ...],
    context_profile_overrides: tuple[str, ...],
    coder: str | None,
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
    planning_mode: str | None,
    output: Path | None,
) -> None:
    """Build and print a validated execution plan."""

    app = _application(cli)
    if intent or flow_id:
        request = UserRequest(text=request_text, intent=intent, constraints=constraints)
        selected_flow = flow_id
    else:
        decision = RuleBasedUXAgent(app.config.flows).interpret(request_text)
        request = replace(decision.request, constraints=constraints)
        selected_flow = decision.flow_id
    try:
        execution_plan = _create_plan(
            app=app,
            cli=cli,
            request=request,
            flow_id=selected_flow,
            agent_overrides=_key_value_overrides(agent_overrides, "agent"),
            context_profile_overrides=_key_value_overrides(
                context_profile_overrides, "context profile"
            ),
            coder=coder,
            model=model,
            reasoning_effort=reasoning_effort,
            max_context_tokens=max_context_tokens,
            sandbox=sandbox,
            timeout_seconds=timeout_seconds,
            planning_mode=planning_mode,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    rendered = dump_yaml(execution_plan.to_mapping())
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    click.echo(rendered, nl=False)


@main.command()
@click.argument("request_text")
@_planning_options
@click.option("--ux", "ux_mode", type=click.Choice(["rules", "llm", "hybrid"]), default=None)
@click.option("--execute", is_flag=True, help="Execute after planning.")
@click.option("--confirmed", is_flag=True, help="Confirm a policy-gated execution.")
@click.option("--dry-run", is_flag=True, help="Build all context packs without invoking agents.")
@click.pass_obj
def ask(
    cli: CLIContext,
    request_text: str,
    intent: str | None,
    constraints: tuple[str, ...],
    flow_id: str | None,
    agent_overrides: tuple[str, ...],
    context_profile_overrides: tuple[str, ...],
    coder: str | None,
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
    planning_mode: str | None,
    ux_mode: str | None,
    execute: bool,
    confirmed: bool,
    dry_run: bool,
) -> None:
    """Interpret a request, select a flow, and optionally execute it."""

    app = _application(cli)
    try:
        if intent or flow_id:
            selected = (
                flow_id
                or app.planner.select_flow(
                    UserRequest(text=request_text, intent=intent, constraints=constraints)
                ).id
            )
            decision = UXDecision(
                request=UserRequest(text=request_text, intent=intent, constraints=constraints),
                flow_id=selected,
                confidence=1.0,
                interpreted_by="user-override",
                explanation="Intent or flow was supplied explicitly.",
            )
        else:
            decision = _ux_interpreter(app, cli, ux_mode, coder, model).interpret(request_text)
            decision = replace(
                decision,
                request=replace(decision.request, constraints=constraints),
            )
        execution_plan = _create_plan(
            app=app,
            cli=cli,
            request=decision.request,
            flow_id=decision.flow_id,
            agent_overrides=_key_value_overrides(agent_overrides, "agent"),
            context_profile_overrides=_key_value_overrides(
                context_profile_overrides, "context profile"
            ),
            coder=coder,
            model=model,
            reasoning_effort=reasoning_effort,
            max_context_tokens=max_context_tokens,
            sandbox=sandbox,
            timeout_seconds=timeout_seconds,
            planning_mode=planning_mode,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        dump_yaml(
            {
                "ux": asdict(decision),
                "plan": execution_plan.to_mapping(),
            }
        ),
        nl=False,
    )
    if execute or dry_run:
        try:
            result = app.runtime.execute(
                execution_plan,
                confirmed=confirmed,
                dry_run=dry_run,
            )
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(dump_yaml({"result": result.to_mapping()}), nl=False)
        _raise_for_failed_run(result)


@main.command("run")
@click.argument("plan_path", type=click.Path(path_type=Path, dir_okay=False, exists=True))
@click.option("--confirmed", is_flag=True, help="Confirm a policy-gated execution.")
@click.option("--dry-run", is_flag=True, help="Build context without invoking agents.")
@click.pass_obj
def run_command(cli: CLIContext, plan_path: Path, confirmed: bool, dry_run: bool) -> None:
    """Execute an existing frozen plan."""

    payload = _read_yaml(plan_path)
    try:
        execution_plan = ExecutionPlan.from_mapping(payload)
        result = _application(cli).runtime.execute(
            execution_plan, confirmed=confirmed, dry_run=dry_run
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(result.to_mapping()), nl=False)
    _raise_for_failed_run(result)


@main.group("context")
def context_group() -> None:
    """Build and inspect profile context packs."""


@context_group.command("build")
@click.argument("request_text")
@click.option("--profile", required=True)
@click.option("--agent", default=None)
@click.pass_obj
def context_build(cli: CLIContext, request_text: str, profile: str, agent: str | None) -> None:
    """Build one context pack without invoking a coder."""

    app = _application(cli)
    profile_definition = app.config.context_profiles.get(profile)
    if profile_definition is None:
        raise click.ClickException(f"unknown context profile {profile!r}")
    selected_agent = agent or next(
        (
            item.id
            for item in app.registry.agents.values()
            if item.type in profile_definition.target_agent_types
            and profile in item.accepts_context_profiles
        ),
        None,
    )
    if selected_agent is None:
        raise click.ClickException(f"no agent accepts context profile {profile!r}")
    request = UserRequest(text=request_text)
    step = PlanStep(
        id="context-preview",
        agent=selected_agent,
        context_profile=profile,
        coder=None,
        needs=(),
        max_context_tokens=profile_definition.max_input_tokens,
        sandbox="read-only",
    )
    preview_plan = ExecutionPlan(
        id="context-preview",
        request=request,
        flow="context-preview",
        steps=(step,),
        requires_confirmation=False,
    )
    try:
        pack = app.context_builder.build(
            request=request,
            step=step,
            plan=preview_plan,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(pack.render(), nl=False)


@context_group.command("clear-cache")
@click.pass_obj
def context_clear_cache(cli: CLIContext) -> None:
    """Remove persisted context packs."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    cache = _context_cache(cli.workspace, config)
    removed = cache.clear() if cache else 0
    click.echo(dump_yaml({"removed": removed}), nl=False)


@main.group("configure")
def configure_group() -> None:
    """Propose and explicitly apply repository configuration."""


@configure_group.command("suggest")
@click.argument("request_text", required=False, default="")
@click.option("--mode", type=click.Choice(["rules", "llm"]), default="rules")
@click.option("--coder", "coder_id", default="codex")
@click.option("--model", default=None)
@click.option("--output", type=click.Path(path_type=Path, dir_okay=False), default=None)
@click.pass_obj
def configure_suggest(
    cli: CLIContext,
    request_text: str,
    mode: str,
    coder_id: str,
    model: str | None,
    output: Path | None,
) -> None:
    """Inspect the repository and emit a reviewable config proposal."""

    try:
        if mode == "rules":
            proposal = RuleBasedConfigurationAdvisor(cli.workspace).propose(request_text)
        else:
            app = _application(cli)
            coder = app.config.coders.get(coder_id)
            if coder is None:
                raise ValueError(f"unknown configuration coder {coder_id!r}")
            proposal = CoderConfigurationAdvisor(
                workspace=cli.workspace,
                coder=coder,
                adapter=get_coder_adapter(coder.adapter),
                model=model,
                reasoning_effort=_supported_reasoning(coder, "low"),
            ).propose(request_text)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    rendered = dump_yaml(proposal.to_mapping())
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    click.echo(rendered, nl=False)


@configure_group.command("apply")
@click.argument("proposal", type=click.Path(path_type=Path, dir_okay=False, exists=True))
@click.option("--confirmed", is_flag=True, required=True)
@click.pass_obj
def configure_apply(cli: CLIContext, proposal: Path, confirmed: bool) -> None:
    """Merge a reviewed proposal into repository configuration."""

    if not confirmed:
        raise click.ClickException("configuration_apply_requires_confirmation")
    config_path = (cli.config_dir or cli.workspace / ".agentsorch") / "config.yaml"
    previous = config_path.read_bytes() if config_path.is_file() else None
    try:
        apply_configuration_proposal(config_path, proposal)
        load_config(cli.workspace, config_dir=cli.config_dir)
    except (OSError, ValueError) as exc:
        if previous is None:
            config_path.unlink(missing_ok=True)
        else:
            config_path.write_bytes(previous)
        raise click.ClickException(str(exc)) from exc
    click.echo(str(config_path))


@main.group("schemas")
def schemas_group() -> None:
    """Export versioned public contract schemas."""


@schemas_group.command("export")
@click.option("--output", type=click.Path(path_type=Path, file_okay=False), required=True)
def schemas_export(output: Path) -> None:
    """Write JSON Schemas for public AgentsOrch contracts."""

    paths = export_schemas(output)
    click.echo(dump_yaml({"schemas": [str(path) for path in paths]}), nl=False)


@main.group("knowledge")
def knowledge_group() -> None:
    """Bootstrap and ingest external knowledge providers."""


def _solr_indexer(cli: CLIContext, provider_id: str) -> SolrKnowledgeIndexer:
    config = load_config(cli.workspace, config_dir=cli.config_dir)
    provider = config.providers.get(provider_id)
    if provider is None:
        raise click.ClickException(f"unknown provider {provider_id!r}")
    if str(provider.get("adapter")) != "solr":
        raise click.ClickException(f"provider {provider_id!r} is not a Solr provider")
    return SolrKnowledgeIndexer(
        provider_id=provider_id,
        config=provider,
        workspace=cli.workspace,
        chunk_size=int(str(config.knowledge.get("chunk_size", 4000))),
        chunk_overlap=int(str(config.knowledge.get("chunk_overlap", 400))),
    )


@knowledge_group.command("bootstrap")
@click.option("--provider", "provider_id", required=True)
@click.option("--confirmed", is_flag=True, required=True)
@click.pass_obj
def knowledge_bootstrap(cli: CLIContext, provider_id: str, confirmed: bool) -> None:
    """Create configured Solr collections when missing."""

    if not confirmed:
        raise click.ClickException("knowledge_bootstrap_requires_confirmation")
    try:
        collections = _solr_indexer(cli, provider_id).ensure_collections()
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml({"collections": list(collections)}), nl=False)


@knowledge_group.command("ingest")
@click.option("--provider", "provider_id", required=True)
@click.option("--path", "paths", type=click.Path(path_type=Path), multiple=True)
@click.option("--tag", "tags", multiple=True)
@click.option("--acl", "acl", multiple=True)
@click.option(
    "--trust",
    "trust_level",
    type=click.Choice(["trusted", "reviewed", "untrusted"]),
    default="trusted",
)
@click.option("--delete-stale", is_flag=True)
@click.option("--confirmed", is_flag=True, required=True)
@click.pass_obj
def knowledge_ingest(
    cli: CLIContext,
    provider_id: str,
    paths: tuple[Path, ...],
    tags: tuple[str, ...],
    acl: tuple[str, ...],
    trust_level: str,
    delete_stale: bool,
    confirmed: bool,
) -> None:
    """Chunk, embed when configured, and index repository knowledge in Solr."""

    if not confirmed:
        raise click.ClickException("knowledge_ingest_requires_confirmation")
    try:
        result = _solr_indexer(cli, provider_id).ingest(
            paths,
            delete_stale=delete_stale,
            tags=tags,
            acl=acl or ("repository",),
            trust_level=trust_level,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(result.to_mapping()), nl=False)


@main.group("doctor")
def doctor_group() -> None:
    """Diagnose configured integrations."""


@doctor_group.command("coder")
@click.argument("coder_id", default="codex")
@click.pass_obj
def doctor_coder(cli: CLIContext, coder_id: str) -> None:
    """Check whether a coder CLI is available in the runtime environment."""

    app = _application(cli)
    coder = app.config.coders.get(coder_id)
    if coder is None:
        raise click.ClickException(f"unknown coder {coder_id!r}")
    try:
        result = get_coder_adapter(coder.adapter).doctor(coder)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(result), nl=False)
    if not bool(result.get("available")):
        raise click.ClickException(f"coder_cli_command_not_found:{coder.command}")


@main.group("executors")
def executors_group() -> None:
    """Inspect and invoke governed builtin delivery executors."""


@executors_group.command("list")
def executors_list() -> None:
    """List builtin executor IDs."""

    click.echo(dump_yaml({"executors": sorted(BUILTIN_EXECUTORS)}), nl=False)


@executors_group.command("inspect")
@click.argument("executor_id")
def executors_inspect(executor_id: str) -> None:
    """Inspect one builtin executor contract."""

    definition = BUILTIN_EXECUTORS.get(executor_id)
    if definition is None:
        raise click.ClickException(f"unknown executor {executor_id!r}")
    click.echo(dump_yaml({"executor": definition.to_mapping()}), nl=False)


@executors_group.command("run")
@click.argument("executor_id")
@click.option(
    "--input",
    "input_payload",
    default="{}",
    help="JSON or YAML object with executor inputs.",
)
@click.option("--dry-run", is_flag=True, help="Plan the executor without side effects.")
@click.option("--confirmed", is_flag=True, help="Confirm a mutating executor.")
@click.pass_obj
def executors_run(
    cli: CLIContext,
    executor_id: str,
    input_payload: str,
    dry_run: bool,
    confirmed: bool,
) -> None:
    """Run a builtin executor under repository policy."""

    result = _invoke_executor(cli, executor_id, input_payload, dry_run, confirmed)
    click.echo(dump_yaml(result.to_mapping()), nl=False)
    _raise_for_failed_executor(result)


@main.command("list")
@click.argument(
    "kind",
    type=click.Choice(
        ["agents", "flows", "coders", "profiles", "providers", "scripts", "gates", "repos"]
    ),
)
@click.pass_obj
def list_command(cli: CLIContext, kind: str) -> None:
    """List registry entries."""

    app = _application(cli)
    values: dict[str, object] = {
        "agents": sorted(app.registry.agents),
        "flows": sorted(app.config.flows),
        "coders": sorted(app.config.coders),
        "profiles": sorted(app.config.context_profiles),
        "providers": sorted(app.config.providers),
        "scripts": sorted(app.config.scripts),
        "gates": sorted(app.config.gates),
        "repos": sorted(app.config.repositories),
    }
    click.echo(dump_yaml({kind: values[kind]}), nl=False)


@main.command("inspect")
@click.argument(
    "kind",
    type=click.Choice(["agent", "flow", "coder", "profile", "provider", "script", "gate", "repo"]),
)
@click.argument("item_id")
@click.pass_obj
def inspect_command(cli: CLIContext, kind: str, item_id: str) -> None:
    """Inspect one resolved registry entry."""

    app = _application(cli)
    registries: dict[str, dict[str, object]] = {
        "agent": cast(dict[str, object], app.registry.agents),
        "flow": cast(dict[str, object], app.config.flows),
        "coder": cast(dict[str, object], app.config.coders),
        "profile": cast(dict[str, object], app.config.context_profiles),
        "provider": cast(dict[str, object], app.config.providers),
        "script": cast(dict[str, object], app.config.scripts),
        "gate": cast(dict[str, object], app.config.gates),
        "repo": cast(dict[str, object], app.config.repositories),
    }
    item = registries[kind].get(item_id)
    if item is None:
        raise click.ClickException(f"unknown {kind} {item_id!r}")
    if isinstance(item, dict):
        data = item
    elif hasattr(item, "to_mapping"):
        data = cast(Any, item).to_mapping()
    else:
        data = asdict(cast(Any, item))
    click.echo(dump_yaml({kind: data}), nl=False)


@main.group("agents")
def agents_group() -> None:
    """Discover and adopt repository-owned agent definitions."""


@agents_group.command("discover")
@click.pass_obj
def agents_discover(cli: CLIContext) -> None:
    """Discover unregistered .agentsorch/agents and .github/agents files."""

    discovered = _application(cli).registry.discover_agents()
    click.echo(dump_yaml({"agents": [agent.to_mapping() for agent in discovered]}), nl=False)


@agents_group.command("adopt")
@click.argument("source", type=click.Path(path_type=Path, dir_okay=False, exists=True))
@click.option("--id", "agent_id", required=True)
@click.option(
    "--type",
    "agent_type",
    type=click.Choice(
        [
            "ux",
            "configuration",
            "planning",
            "functional",
            "architecture",
            "developer",
            "qa",
            "review",
        ]
    ),
    default="developer",
)
@click.option("--coder", default="codex")
@click.pass_obj
def agents_adopt(
    cli: CLIContext,
    source: Path,
    agent_id: str,
    agent_type: str,
    coder: str,
) -> None:
    """Register an existing repository agent source as untrusted until reviewed."""

    source = source.resolve()
    try:
        source_ref = source.relative_to(cli.workspace).as_posix()
    except ValueError as exc:
        raise click.ClickException("agent source must remain inside the workspace") from exc
    directory = cli.config_dir or cli.workspace / ".agentsorch"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "agents.yaml"
    payload = _read_yaml(path) if path.exists() else {"agents": []}
    raw_agents = payload.setdefault("agents", [])
    if not isinstance(raw_agents, list):
        raise click.ClickException(f"{path} must contain an agents list")
    if any(isinstance(item, dict) and item.get("id") == agent_id for item in raw_agents):
        raise click.ClickException(f"agent {agent_id!r} is already registered")
    raw_agents.append(
        {
            "id": agent_id,
            "type": cast(AgentType, agent_type),
            "source_type": "adopted",
            "source_ref": source_ref,
            "capabilities": ["implementation"],
            "accepts_context_profiles": [agent_type],
            "produces": ["files_changed", "tests_run", "residual_risks"],
            "compatible_coders": [coder] if coder else [],
            "trust_level": "untrusted",
        }
    )
    path.write_text(dump_yaml(payload), encoding="utf-8")
    click.echo(str(path))


@agents_group.command("export-catalog")
@click.argument("output", type=click.Path(path_type=Path, dir_okay=False))
@click.pass_obj
def agents_export_catalog(cli: CLIContext, output: Path) -> None:
    """Export a checksum-bearing catalog for read-only federation."""

    path = _application(cli).registry.export_catalog(output)
    click.echo(str(path))


@agents_group.command("inspect-catalog")
@click.argument("catalog", type=click.Path(path_type=Path, dir_okay=False, exists=True))
@click.pass_obj
def agents_inspect_catalog(cli: CLIContext, catalog: Path) -> None:
    """Validate an external catalog without changing repository configuration."""

    agents = _application(cli).registry.import_catalog(catalog)
    click.echo(dump_yaml({"agents": [agent.to_mapping() for agent in agents]}), nl=False)


@main.group("runs")
def runs_group() -> None:
    """Inspect local execution records."""


@runs_group.command("show")
@click.argument("run_id")
@click.pass_obj
def runs_show(cli: CLIContext, run_id: str) -> None:
    """Show the normalized result for a run."""

    path = cli.workspace / ".agentsorch" / "runs" / run_id / "result.yaml"
    if not path.is_file():
        raise click.ClickException(f"run not found: {run_id}")
    click.echo(path.read_text(encoding="utf-8"), nl=False)


@runs_group.command("cancel")
@click.argument("run_id")
@click.pass_obj
def runs_cancel(cli: CLIContext, run_id: str) -> None:
    """Request cooperative cancellation of an active run."""

    directory = cli.workspace / ".agentsorch" / "runs" / run_id
    if not directory.is_dir():
        raise click.ClickException(f"run not found: {run_id}")
    path = directory / "cancel"
    path.write_text("cancel requested\n", encoding="utf-8")
    click.echo(str(path))


@runs_group.command("prune")
@click.pass_obj
def runs_prune(cli: CLIContext) -> None:
    """Apply configured local run retention immediately."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    removed = RunStore.prune(
        cli.workspace,
        retention_days=config.policy.retention_days,
        max_runs=config.policy.max_retained_runs,
    )
    click.echo(dump_yaml({"removed": removed}), nl=False)


@runs_group.command("state")
@click.argument("run_id")
@click.pass_obj
def runs_state(cli: CLIContext, run_id: str) -> None:
    """Show the current canonical context state."""

    try:
        state = load_run_state(_run_directory(cli, run_id))
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(state.to_mapping()), nl=False)


@runs_group.command("events")
@click.argument("run_id")
@click.option("--type", "event_type", default=None)
@click.pass_obj
def runs_events(cli: CLIContext, run_id: str, event_type: str | None) -> None:
    """Show typed append-only events for a run."""

    directory = _run_directory(cli, run_id)
    try:
        events = EventStore(directory / "events.jsonl", run_id).read_all()
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    selected = [event for event in events if event_type is None or event.type == event_type]
    click.echo(dump_yaml({"events": [event.to_mapping() for event in selected]}), nl=False)


@runs_group.command("replay")
@click.argument("run_id")
@click.pass_obj
def runs_replay(cli: CLIContext, run_id: str) -> None:
    """Rebuild canonical state from demand, plan v1, and events."""

    directory = _run_directory(cli, run_id)
    try:
        replayed = replay_run(directory)
        persisted = load_run_state(directory)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        dump_yaml(
            {
                "matches_persisted": replayed.checksum == persisted.checksum,
                "replayed": replayed.to_mapping(),
            }
        ),
        nl=False,
    )
    if replayed.checksum != persisted.checksum:
        raise click.ClickException("replayed state does not match persisted state")


@runs_group.command("resume")
@click.argument("run_id")
@click.option("--confirmed", is_flag=True)
@click.option("--dry-run", is_flag=True)
@click.pass_obj
def runs_resume(cli: CLIContext, run_id: str, confirmed: bool, dry_run: bool) -> None:
    """Resume pending or failed steps from persisted governed state."""

    try:
        result = _application(cli).runtime.resume(run_id, confirmed=confirmed, dry_run=dry_run)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(result.to_mapping()), nl=False)
    _raise_for_failed_run(result)


@runs_group.command("replan")
@click.argument("run_id")
@click.option("--reason", required=True)
@click.option("--flow", "flow_id", default=None)
@click.option("--evidence", "evidence_refs", multiple=True)
@click.pass_obj
def runs_replan(
    cli: CLIContext,
    run_id: str,
    reason: str,
    flow_id: str | None,
    evidence_refs: tuple[str, ...],
) -> None:
    """Create an immutable successor plan for a run."""

    app = _application(cli)
    directory = _run_directory(cli, run_id)
    try:
        current = _latest_run_plan(directory)
        state = load_run_state(directory)
        known_evidence = {item.id for item in state.evidence}
        unknown = sorted(set(evidence_refs) - known_evidence)
        if unknown:
            raise ValueError(f"unknown replan evidence refs: {unknown}")
        successor = app.planner.replan(
            current,
            reason=reason,
            flow_id=flow_id,
            evidence_refs=evidence_refs,
        )
        RunStore(cli.workspace, run_id, create=False).write_plan(successor)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(successor.to_mapping()), nl=False)


@runs_group.command("receipt")
@click.argument("run_id")
@click.option("--step", "step_id", default=None)
@click.pass_obj
def runs_receipt(cli: CLIContext, run_id: str, step_id: str | None) -> None:
    """Show immutable execution receipts."""

    directory = _run_directory(cli, run_id) / "receipts"
    paths = sorted(directory.glob(f"{step_id or '*'}-attempt-*.yaml"))
    if not paths:
        raise click.ClickException("no receipts found")
    click.echo(
        dump_yaml({"receipts": [_read_yaml(path) for path in paths]}),
        nl=False,
    )


@runs_group.command("fork")
@click.argument("run_id")
@click.argument("fork_id")
@click.pass_obj
def runs_fork(cli: CLIContext, run_id: str, fork_id: str) -> None:
    """Fork a run from its canonical state for executor comparisons."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    if not config.policy.allow_forks:
        raise click.ClickException("run forks are disabled by policy")
    source = _run_directory(cli, run_id)
    destination = cli.workspace / ".agentsorch" / "runs" / fork_id
    try:
        created = fork_run(source, destination)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(str(created))


@runs_group.command("compare")
@click.argument("run_ids", nargs=-1, required=True)
@click.pass_obj
def runs_compare(cli: CLIContext, run_ids: tuple[str, ...]) -> None:
    """Compare executor forks by governed state, status, evidence, and usage."""

    if len(run_ids) < 2:
        raise click.ClickException("compare requires at least two run ids")
    comparisons: list[dict[str, object]] = []
    for run_id in run_ids:
        directory = _run_directory(cli, run_id)
        state = load_run_state(directory)
        result_path = directory / "result.yaml"
        result = _read_yaml(result_path) if result_path.is_file() else {}
        comparisons.append(
            {
                "run_id": run_id,
                "plan_id": state.plan_id,
                "plan_version": state.plan_version,
                "state_checksum": state.checksum,
                "status": result.get("status", state.execution.get("run_status")),
                "evidence_count": len(state.evidence),
                "decision_count": len(state.decisions),
                "relevant_files": list(state.relevant_files),
                "usage": result.get("usage", {}),
            }
        )
    click.echo(dump_yaml({"runs": comparisons}), nl=False)


@runs_group.command("merge")
@click.argument("left_run_id")
@click.argument("right_run_id")
@click.argument("merged_run_id")
@click.pass_obj
def runs_merge(
    cli: CLIContext,
    left_run_id: str,
    right_run_id: str,
    merged_run_id: str,
) -> None:
    """Create a deterministic merged run while preserving both inputs."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    if not config.policy.allow_forks:
        raise click.ClickException("run forks and merges are disabled by policy")
    destination = cli.workspace / ".agentsorch" / "runs" / merged_run_id
    try:
        created = merge_runs(
            _run_directory(cli, left_run_id),
            _run_directory(cli, right_run_id),
            destination,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(str(created))


@runs_group.command("drift")
@click.argument("run_id")
@click.pass_obj
def runs_drift(cli: CLIContext, run_id: str) -> None:
    """Report source, configuration, and agent-definition drift before resume."""

    directory = _run_directory(cli, run_id)
    try:
        drift = _application(cli).runtime.detect_resume_drift(
            directory, _latest_run_plan(directory)
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml({"drift_detected": bool(drift), "drift": drift}), nl=False)


@runs_group.command("migrate")
@click.argument("run_id")
@click.option("--confirmed", is_flag=True, required=True)
@click.pass_obj
def runs_migrate(cli: CLIContext, run_id: str, confirmed: bool) -> None:
    """Upgrade a legacy local run to governed-state artifacts."""

    if not confirmed:
        raise click.ClickException("run_migration_requires_confirmation")
    try:
        state = migrate_legacy_run(_run_directory(cli, run_id))
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(state.to_mapping()), nl=False)


@main.group("memory")
def memory_group() -> None:
    """Manage optional reusable knowledge with explicit writes."""


@memory_group.command("extract")
@click.argument("run_id")
@click.pass_obj
def memory_extract(cli: CLIContext, run_id: str) -> None:
    """Extract reviewable candidates from a successful run."""

    provider = LocalMemoryProvider(cli.workspace / ".agentsorch" / "memory")
    try:
        candidates = provider.extract(load_run_state(_run_directory(cli, run_id)))
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml({"candidates": [item.to_mapping() for item in candidates]}), nl=False)


@memory_group.command("candidates")
@click.pass_obj
def memory_candidates(cli: CLIContext) -> None:
    """List memory candidates awaiting explicit approval."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    if not config.policy.memory_read:
        raise click.ClickException("memory reads are disabled by policy")
    provider = LocalMemoryProvider(cli.workspace / ".agentsorch" / "memory")
    click.echo(
        dump_yaml({"candidates": [item.to_mapping() for item in provider.candidates()]}), nl=False
    )


@memory_group.command("approve")
@click.argument("candidate_id")
@click.option("--confirmed", is_flag=True, required=True)
@click.pass_obj
def memory_approve(cli: CLIContext, candidate_id: str, confirmed: bool) -> None:
    """Promote one reviewed candidate to reusable knowledge."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    if not confirmed:
        raise click.ClickException("memory_write_requires_confirmation")
    if config.policy.memory_write == "disabled":
        raise click.ClickException("memory writes are disabled by policy")
    provider = LocalMemoryProvider(cli.workspace / ".agentsorch" / "memory")
    try:
        approved = provider.approve(candidate_id)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_yaml(approved.to_mapping()), nl=False)


def _run_directory(cli: CLIContext, run_id: str) -> Path:
    directory = cli.workspace / ".agentsorch" / "runs" / run_id
    if not directory.is_dir():
        raise click.ClickException(f"run not found: {run_id}")
    return directory


def _invoke_executor(
    cli: CLIContext,
    executor_id: str,
    input_payload: str,
    dry_run: bool,
    confirmed: bool,
) -> ExecutorResult:
    try:
        raw = yaml.safe_load(input_payload) if input_payload.strip() else {}
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError("executor input must be a JSON/YAML object")
        config = load_config(cli.workspace, config_dir=cli.config_dir)
        runtime = ExecutorRuntime(
            cli.workspace,
            allow_network=config.policy.allow_network,
        )
        return runtime.invoke(
            executor_id,
            cast(dict[str, object], raw),
            dry_run=dry_run,
            confirmed=confirmed,
        )
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise click.ClickException(str(exc)) from exc


def _raise_for_failed_executor(result: ExecutorResult) -> None:
    if result.status in {"failed", "blocked"}:
        detail = "; ".join(result.errors) or result.summary
        raise click.ClickException(detail)


def _latest_run_plan(directory: Path) -> ExecutionPlan:
    paths = sorted(
        (directory / "plans").glob("plan-v*.yaml"),
        key=lambda path: int(path.stem.rsplit("v", 1)[-1]),
    )
    path = paths[-1] if paths else directory / "plan.yaml"
    return ExecutionPlan.from_mapping(_read_yaml(path))


def _application(cli: CLIContext) -> Application:
    try:
        config = load_config(cli.workspace, config_dir=cli.config_dir)
        registry = LocalRegistry(config, cli.workspace)
        context_builder = ContextBuilder(
            workspace=cli.workspace,
            profiles=config.context_profiles,
            scripts=config.scripts,
            providers=build_knowledge_providers(
                config.providers,
                workspace=cli.workspace,
                allow_memory=config.policy.memory_read,
            ),
            cache=_context_cache(cli.workspace, config),
        )
        planner = Planner(
            agents=registry.agents,
            flows=config.flows,
            coders=config.coders,
            context_profiles=config.context_profiles,
            policy=config.policy,
            config_checksum=config.checksum,
            gate_ids=set(config.scripts) | set(config.gates),
        )
        runtime = Runtime(
            workspace=cli.workspace,
            config=config,
            registry=registry,
            context_builder=context_builder,
        )
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    return Application(
        config=config,
        registry=registry,
        planner=planner,
        context_builder=context_builder,
        runtime=runtime,
    )


def _context_cache(workspace: Path, config: AgentsOrchConfig) -> PersistentCache | None:
    raw = config.context.get("cache", {})
    if not isinstance(raw, dict) or not bool(raw.get("enabled", True)):
        return None
    ttl_seconds = int(str(raw.get("ttl_seconds", 3600)))
    return PersistentCache(workspace / ".agentsorch" / "cache" / "context", ttl_seconds=ttl_seconds)


def _create_plan(
    *,
    app: Application,
    cli: CLIContext,
    request: UserRequest,
    flow_id: str | None,
    agent_overrides: dict[str, str],
    context_profile_overrides: dict[str, str],
    coder: str | None,
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
    planning_mode: str | None,
) -> ExecutionPlan:
    mode = planning_mode or str(app.config.planning.get("mode", "deterministic"))
    if mode == "deterministic":
        return app.planner.plan(
            request,
            flow_id=flow_id,
            agent_overrides=agent_overrides,
            context_profile_overrides=context_profile_overrides,
            coder=coder,
            model=model,
            reasoning_effort=reasoning_effort,
            max_context_tokens=max_context_tokens,
            sandbox=sandbox,
            timeout_seconds=timeout_seconds,
        )
    if mode != "assisted":
        raise ValueError(f"unsupported planning mode {mode!r}")
    baseline = app.planner.select_flow(request, flow_id=flow_id)
    planning_coder_id = str(app.config.planning.get("coder", "codex"))
    planning_coder = app.config.coders.get(planning_coder_id)
    if planning_coder is None:
        raise ValueError(f"unknown planning coder {planning_coder_id!r}")
    raw_advisors = app.config.planning.get("advisors", [])
    if not isinstance(raw_advisors, list) or not raw_advisors:
        raise ValueError("assisted planning requires at least one configured advisor")
    decomposer = MultiAgentDecomposer(
        workspace=cli.workspace,
        agents=app.registry.agents,
        coders=app.config.coders,
        profiles=app.config.context_profiles,
        flows=app.config.flows,
        planner=app.planner,
        adapter=get_coder_adapter(planning_coder.adapter),
        coder_id=planning_coder_id,
        advisor_ids=tuple(str(item) for item in raw_advisors),
        gate_ids=tuple(sorted(set(app.config.scripts) | set(app.config.gates))),
        source_text=app.registry.source_text,
        model=(str(app.config.planning["model"]) if app.config.planning.get("model") else None),
        reasoning_effort=(
            str(app.config.planning["reasoning_effort"])
            if app.config.planning.get("reasoning_effort")
            else None
        ),
        timeout_seconds=int(str(app.config.planning.get("timeout_seconds", 120))),
    )
    decomposition = decomposer.decompose(request, baseline_flow=baseline)
    return app.planner.plan(
        request,
        flow_override=decomposition.flow,
        planning_evidence=decomposition.evidence,
        agent_overrides=agent_overrides,
        context_profile_overrides=context_profile_overrides,
        coder=coder,
        model=model,
        reasoning_effort=reasoning_effort,
        max_context_tokens=max_context_tokens,
        sandbox=sandbox,
        timeout_seconds=timeout_seconds,
    )


def _key_value_overrides(values: tuple[str, ...], label: str) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for value in values:
        step, separator, selected = value.partition("=")
        if not separator or not step.strip() or not selected.strip():
            raise ValueError(f"{label} override must use STEP=VALUE")
        if step in overrides:
            raise ValueError(f"duplicated {label} override for step {step!r}")
        overrides[step.strip()] = selected.strip()
    return overrides


def _ux_interpreter(
    app: Application,
    cli: CLIContext,
    mode: str | None,
    coder_id: str | None,
    model: str | None,
) -> RuleBasedUXAgent | CoderUXAgent | HybridUXAgent:
    resolved_mode = mode or str(app.config.ux.get("mode", "hybrid"))
    rules = RuleBasedUXAgent(app.config.flows)
    if resolved_mode == "rules":
        return rules
    selected_coder_id = coder_id or str(app.config.ux.get("coder", "codex"))
    coder = app.config.coders.get(selected_coder_id)
    if coder is None:
        if resolved_mode == "llm":
            raise click.ClickException(f"unknown UX coder {selected_coder_id!r}")
        return HybridUXAgent(rules, None)
    llm = CoderUXAgent(
        flows=app.config.flows,
        coder=coder,
        adapter=get_coder_adapter(coder.adapter),
        workspace=cli.workspace,
        model=model,
        reasoning_effort=_supported_reasoning(
            coder,
            str(app.config.ux.get("reasoning_effort", "low")),
        ),
        timeout_seconds=int(str(app.config.ux.get("timeout_seconds", 120))),
    )
    return llm if resolved_mode == "llm" else HybridUXAgent(rules, llm)


def _supported_reasoning(coder: CoderDefinition, requested: str) -> str | None:
    return requested if "reasoning_effort" in coder.allowed_options else None


def _read_yaml(path: Path) -> dict[str, object]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise click.ClickException(f"file not found: {path}") from exc
    if not isinstance(raw, dict):
        raise click.ClickException(f"{path} must contain a YAML mapping")
    return {str(key): value for key, value in raw.items()}


def _raise_for_failed_run(result: RunResult) -> None:
    if result.status != "succeeded":
        raise click.ClickException(
            f"run {result.run_id} failed; inspect {result.run_directory / 'result.yaml'}"
        )


if __name__ == "__main__":
    main()
