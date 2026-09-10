"""Context-first AgentsOrch command-line interface."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import click

from agentsorch.execution.adapters import get_coder_adapter
from agentsorch.configuration import AgentsOrchConfig, config_template, dump_json, dump_yaml, load_config
from agentsorch.context import ContextBuilder
from agentsorch.lifecycle.persistence_selection import local_persistence_report
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import ExecutionPlan, UserRequest
from agentsorch.planner import Planner
from agentsorch.runtime import RunResult, Runtime
from agentsorch.schemas import export_schemas


@dataclass(frozen=True)
class CLIContext:
    """Resolved command-line workspace and optional configuration directory."""

    workspace: Path
    config_dir: Path | None


@dataclass(frozen=True)
class Application:
    """Composed CLI application services for one effective configuration."""

    config: AgentsOrchConfig
    planner: Planner
    context_builder: ContextBuilder
    runtime: Runtime


def _execution_options(function: Any) -> Any:
    options = [
        click.option("--profile", default=None, help="Context profile; defaults to configured profile."),
        click.option("--executor", default=None, help="Executor; defaults to configured executor."),
        click.option("--target", default=None, help="Repository path or target hint."),
        click.option(
            "--constraint", "constraints", multiple=True, help="Immutable demand constraint; repeatable."
        ),
        click.option(
            "--model",
            default=None,
            help="Executor model identifier; validated by the selected executor when constrained.",
        ),
        click.option(
            "--reasoning-effort",
            default=None,
            help="Executor-specific reasoning setting; validated by executor configuration.",
        ),
        click.option("--max-context-tokens", type=click.IntRange(min=1), default=None),
        click.option(
            "--sandbox",
            default=None,
            help="Executor sandbox/mutation mode; validated by policy and executor configuration.",
        ),
        click.option("--timeout-seconds", type=click.IntRange(min=1), default=None),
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
)
@click.pass_context
def main(ctx: click.Context, workspace: Path, config_dir: Path | None) -> None:
    """Build governed context and execute it through interchangeable executors."""

    ctx.obj = CLIContext(workspace=workspace.resolve(), config_dir=config_dir)


@main.command("init")
@click.option("--force", is_flag=True)
@click.pass_obj
def init_command(cli: CLIContext, force: bool) -> None:
    """Create only the minimal human-owned repository configuration."""

    directory = cli.config_dir or cli.workspace / ".agentsorch"
    directory.mkdir(parents=True, exist_ok=True)
    config_path = directory / "config.yaml"
    ignore_path = directory / ".gitignore"
    if config_path.exists() and not force:
        raise click.ClickException(f"configuration already exists: {config_path}")
    config_path.write_text(dump_yaml(config_template()), encoding="utf-8")
    if not ignore_path.exists():
        ignore_path.write_text("runs/\n", encoding="utf-8")
    click.echo(str(config_path))


@main.command()
@click.argument("request_text")
@_execution_options
@click.option("--output", type=click.Path(path_type=Path, dir_okay=False), default=None)
@click.pass_obj
def plan(
    cli: CLIContext,
    request_text: str,
    profile: str | None,
    executor: str | None,
    target: str | None,
    constraints: tuple[str, ...],
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
    output: Path | None,
) -> None:
    """Create a Demand and a one-step context-first ExecutionPlan."""

    app = _application(cli)
    demand, execution_plan = _create_plan(
        app,
        request_text=request_text,
        profile=profile,
        executor=executor,
        target=target,
        constraints=constraints,
        model=model,
        reasoning_effort=reasoning_effort,
        max_context_tokens=max_context_tokens,
        sandbox=sandbox,
        timeout_seconds=timeout_seconds,
    )
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(dump_json(execution_plan.to_mapping()), encoding="utf-8")
        demand_path = output.with_name("demand.json")
        demand_path.write_text(dump_json(demand.to_mapping()), encoding="utf-8")
        click.echo(dump_json({"demand": str(demand_path), "plan": str(output)}), nl=False)
        return
    click.echo(
        dump_json({"demand": demand.to_mapping(), "plan": execution_plan.to_mapping()}),
        nl=False,
    )


@main.command()
@click.argument("request_text")
@_execution_options
@click.option("--execute", is_flag=True)
@click.option("--confirmed", is_flag=True)
@click.option("--dry-run", is_flag=True)
@click.pass_obj
def ask(
    cli: CLIContext,
    request_text: str,
    profile: str | None,
    executor: str | None,
    target: str | None,
    constraints: tuple[str, ...],
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
    execute: bool,
    confirmed: bool,
    dry_run: bool,
) -> None:
    """Plan a request and optionally execute the governed context view."""

    app = _application(cli)
    demand, execution_plan = _create_plan(
        app,
        request_text=request_text,
        profile=profile,
        executor=executor,
        target=target,
        constraints=constraints,
        model=model,
        reasoning_effort=reasoning_effort,
        max_context_tokens=max_context_tokens,
        sandbox=sandbox,
        timeout_seconds=timeout_seconds,
    )
    click.echo(
        dump_json({"demand": demand.to_mapping(), "plan": execution_plan.to_mapping()}),
        nl=False,
    )
    if execute or dry_run:
        result = _execute(app, demand, execution_plan, confirmed=confirmed, dry_run=dry_run)
        click.echo(dump_json({"result": result.to_mapping()}), nl=False)
        _raise_for_failed_run(result)


@main.command("run")
@click.argument("plan_path", type=click.Path(path_type=Path, dir_okay=False, exists=True))
@click.option("--demand", "demand_path", type=click.Path(path_type=Path, dir_okay=False), default=None)
@click.option("--confirmed", is_flag=True)
@click.option("--dry-run", is_flag=True)
@click.pass_obj
def run_command(
    cli: CLIContext,
    plan_path: Path,
    demand_path: Path | None,
    confirmed: bool,
    dry_run: bool,
) -> None:
    """Execute a frozen plan with its Demand JSON."""

    demand_file = demand_path or plan_path.with_name("demand.json")
    if not demand_file.is_file():
        raise click.ClickException(f"demand JSON not found: {demand_file}")
    try:
        execution_plan = ExecutionPlan.from_mapping(_read_json(plan_path))
        demand = Demand.from_mapping(_read_json(demand_file))
        result = _application(cli).runtime.execute(
            demand,
            execution_plan,
            confirmed=confirmed,
            dry_run=dry_run,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(dump_json(result.to_mapping()), nl=False)
    _raise_for_failed_run(result)


@main.group("context")
def context_group() -> None:
    """Build and inspect context projections without invoking an executor."""


@context_group.command("build")
@click.argument("request_text")
@click.option("--profile", default=None)
@click.option("--executor", default=None)
@click.option("--target", default=None)
@click.pass_obj
def context_build(
    cli: CLIContext,
    request_text: str,
    profile: str | None,
    executor: str | None,
    target: str | None,
) -> None:
    """Build and print one governed context projection without executor invocation."""

    app = _application(cli)
    demand, execution_plan = _create_plan(
        app,
        request_text=request_text,
        profile=profile,
        executor=executor,
        target=target,
        constraints=(),
        model=None,
        reasoning_effort=None,
        max_context_tokens=None,
        sandbox=None,
        timeout_seconds=None,
    )
    state = CanonicalContextState.initial(
        run_id="context-preview",
        demand=demand,
        plan=execution_plan,
    )
    view = app.context_builder.build(
        demand=demand,
        step=execution_plan.steps[0],
        plan=execution_plan,
        state=state,
    )
    click.echo(view.render(), nl=False)


@main.group("doctor")
def doctor_group() -> None:
    """Inspect local runtime component availability and effective configuration."""


@doctor_group.command("executor")
@click.argument("executor_id", required=False, default=None)
@click.pass_obj
def doctor_executor(cli: CLIContext, executor_id: str | None) -> None:
    """Inspect availability of one configured executor adapter."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    selected = executor_id or config.default_executor
    definition = config.coders.get(selected)
    if definition is None:
        raise click.ClickException(f"unknown executor {selected!r}")
    adapter = get_coder_adapter(definition.adapter)
    result = adapter.doctor(definition)
    click.echo(dump_json(result), nl=False)
    if not bool(result.get("available")):
        raise click.ClickException(f"executor_cli_command_not_found:{definition.command}")


@doctor_group.command("persistence")
@click.pass_obj
def doctor_persistence(cli: CLIContext) -> None:
    """Report the effective local persistence backend and supported schema."""

    config = load_config(cli.workspace, config_dir=cli.config_dir)
    report = local_persistence_report(cli.workspace, config.persistence)
    click.echo(dump_json(report.to_mapping()), nl=False)
    if not report.available:
        raise click.ClickException(report.error or "local persistence is unavailable")


@main.group("schemas")
def schemas_group() -> None:
    """Export versioned JSON Schemas for public run artifacts."""


@schemas_group.command("export")
@click.option("--output", type=click.Path(path_type=Path, file_okay=False), required=True)
def schemas_export(output: Path) -> None:
    """Export public JSON schemas into the requested directory."""

    export_schemas(output)
    click.echo(str(output))


def _application(cli: CLIContext) -> Application:
    config = load_config(cli.workspace, config_dir=cli.config_dir)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    builder = ContextBuilder(cli.workspace, config.context_profiles)
    runtime = Runtime(workspace=cli.workspace, config=config, context_builder=builder)
    return Application(config=config, planner=planner, context_builder=builder, runtime=runtime)


def _create_plan(
    app: Application,
    *,
    request_text: str,
    profile: str | None,
    executor: str | None,
    target: str | None,
    constraints: tuple[str, ...],
    model: str | None,
    reasoning_effort: str | None,
    max_context_tokens: int | None,
    sandbox: str | None,
    timeout_seconds: int | None,
) -> tuple[Demand, ExecutionPlan]:
    try:
        request = UserRequest(text=request_text, target=target, constraints=constraints)
        demand = Demand.from_request(request)
        execution_plan = app.planner.plan(
            request,
            profile=profile,
            executor=executor,
            model=model,
            reasoning_effort=reasoning_effort,
            max_context_tokens=max_context_tokens,
            sandbox=sandbox,
            timeout_seconds=timeout_seconds,
        )
        if demand.id != execution_plan.demand_id:
            raise ValueError("planner produced a plan for a different demand")
        return demand, execution_plan
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


def _execute(
    app: Application,
    demand: Demand,
    plan: ExecutionPlan,
    *,
    confirmed: bool,
    dry_run: bool,
) -> RunResult:
    try:
        return app.runtime.execute(demand, plan, confirmed=confirmed, dry_run=dry_run)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


def _read_json(path: Path) -> dict[str, object]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(f"invalid JSON file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise click.ClickException(f"expected JSON object: {path}")
    return {str(key): value for key, value in raw.items()}


def _raise_for_failed_run(result: RunResult) -> None:
    if result.status != "succeeded":
        detail = "; ".join(
            item.error or item.summary for item in result.steps if item.status != "succeeded"
        )
        raise click.ClickException(detail or "execution failed")


if __name__ == "__main__":
    main()
