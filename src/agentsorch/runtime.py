"""Governed context-first runtime."""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentsorch.execution.adapters import CoderAdapterError, get_coder_adapter
from agentsorch.configuration import AgentsOrchConfig, dump_json
from agentsorch.context import ContextBuilder, ContextView
from agentsorch.context.resolution import ContextResolutionReport, ContextResolver
from agentsorch.contracts import (
    CanonicalContextState,
    Decision,
    Demand,
    InvocationRecord,
    Receipt,
    content_checksum,
    invocation_for,
    stable_id,
)
from agentsorch.models import ExecutionPlan, PlanStep
from agentsorch.state import SEMANTIC_EVENTS, EventStore, StateReducer, StateStore


class RuntimeError(ValueError):
    pass


@dataclass(frozen=True)
class StepResult:
    id: str
    status: str
    profile: str
    executor: str
    context_checksum: str
    summary: str
    outputs: dict[str, object] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 1
    invocation_id: str | None = None

    def to_mapping(self) -> dict[str, object]:
        data: dict[str, object] = {
            "schema_version": 1,
            "id": self.id,
            "status": self.status,
            "profile": self.profile,
            "executor": self.executor,
            "context_checksum": self.context_checksum,
            "summary": _redact(self.summary),
            "outputs": _redact_mapping(self.outputs),
            "usage": self.usage,
            "attempts": self.attempts,
        }
        if self.error:
            data["error"] = _redact(self.error)
        if self.invocation_id:
            data["invocation_id"] = self.invocation_id
        return data


@dataclass(frozen=True)
class RunResult:
    run_id: str
    plan_id: str
    status: str
    run_directory: Path
    steps: tuple[StepResult, ...]

    def to_mapping(self) -> dict[str, object]:
        usage: dict[str, int] = {}
        for step in self.steps:
            for key, value in step.usage.items():
                usage[key] = usage.get(key, 0) + value
        return {
            "schema_version": 1,
            "run_id": self.run_id,
            "plan_id": self.plan_id,
            "status": self.status,
            "run_directory": str(self.run_directory),
            "usage": usage,
            "steps": [step.to_mapping() for step in self.steps],
        }


class RunStore:
    def __init__(self, workspace: Path, run_id: str) -> None:
        self.directory = workspace.resolve() / ".agentsorch" / "runs" / run_id
        self.context_directory = self.directory / "contexts"
        self.plan_directory = self.directory / "plans"
        self.state_directory = self.directory / "state"
        self.invocation_directory = self.directory / "invocations"
        self.step_result_directory = self.directory / "results"
        self.receipt_directory = self.directory / "receipts"
        self.resolution_directory = self.directory / "context-resolution"
        for directory in (
            self.context_directory,
            self.plan_directory,
            self.state_directory,
            self.invocation_directory,
            self.step_result_directory,
            self.receipt_directory,
            self.resolution_directory,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.events_path = self.directory / "events.jsonl"
        self.cancel_path = self.directory / "cancel"
        self.event_store = EventStore(self.events_path, run_id)
        self.state_store = StateStore(self.state_directory)
        self.reducer = StateReducer()
        self.state: CanonicalContextState | None = None
        self.invocations: dict[str, InvocationRecord] = {}

    @staticmethod
    def prune(workspace: Path, *, retention_days: int, max_runs: int) -> int:
        root = workspace.resolve() / ".agentsorch" / "runs"
        if not root.is_dir():
            return 0
        directories = sorted(
            (path for path in root.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        threshold = datetime.now(UTC) - timedelta(days=retention_days)
        removed = 0
        for index, path in enumerate(directories):
            modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
            if index < max_runs and modified >= threshold:
                continue
            shutil.rmtree(path)
            removed += 1
        return removed

    def initialize(self, demand: Demand, plan: ExecutionPlan) -> None:
        self.write_json("demand.json", demand.to_mapping())
        self.write_json("plan.json", plan.to_mapping())
        self.write_json(f"plans/plan-v{plan.version}.json", plan.to_mapping())
        self.state = CanonicalContextState.initial(
            run_id=self.directory.name,
            demand=demand,
            plan=plan,
        )
        self.state_store.save(self.state)

    def write_context_resolution(self, report: ContextResolutionReport) -> Path:
        path = self.resolution_directory / f"{report.step_id}.json"
        self.write_json(
            str(path.relative_to(self.directory)),
            _redact_mapping(report.to_mapping()),
        )
        return path

    def write_context(self, view: ContextView) -> Path:
        path = self.context_directory / f"{view.step_id}.json"
        path.write_text(view.render(), encoding="utf-8")
        self.event(
            "context.projected",
            step_id=view.step_id,
            profile=view.profile,
            context_checksum=view.checksum,
            state_checksum=view.state_checksum,
            estimated_tokens=view.estimated_tokens,
            budget_usage=view.budget_usage,
        )
        return path

    def write_invocation(self, invocation: InvocationRecord) -> Path:
        path = self.invocation_directory / f"{invocation.step_id}-attempt-{invocation.attempt}.json"
        self.write_json(str(path.relative_to(self.directory)), _redact_mapping(invocation.to_mapping()))
        self.invocations[invocation.id] = invocation
        return path

    def write_step_result(self, result: StepResult) -> Path:
        path = self.step_result_directory / f"{result.id}-attempt-{result.attempts}.json"
        self.write_json(str(path.relative_to(self.directory)), result.to_mapping())
        return path

    def write_receipt(self, receipt: Receipt) -> Path:
        path = self.receipt_directory / f"{receipt.step_id}-attempt-{receipt.attempt}.json"
        self.write_json(str(path.relative_to(self.directory)), receipt.to_mapping())
        return path

    def write_result(self, result: RunResult) -> None:
        self.write_json("result.json", result.to_mapping())

    def write_json(self, name: str, data: object) -> None:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_json(data), encoding="utf-8")

    def event(self, event_type: str, **data: object) -> None:
        if self.state is None:
            raise RuntimeError("run store has not been initialized")
        semantic = event_type in SEMANTIC_EVENTS
        target_version = self.state.version + 1 if semantic else self.state.version
        event = self.event_store.append(
            event_type,
            state_version=target_version,
            data=_redact_mapping(data),
            correlation_id=self.directory.name,
        )
        if semantic:
            previous = self.state.version
            self.state = self.reducer.reduce(self.state, event)
            self.state_store.save(self.state, expected_version=previous)


class Runtime:
    def __init__(
        self,
        *,
        workspace: Path,
        config: AgentsOrchConfig,
        context_builder: ContextBuilder,
        context_resolver: ContextResolver | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.config = config
        self.context_builder = context_builder
        self.context_resolver = context_resolver or ContextResolver(
            providers=config.context_providers,
            policy=config.context_resolution,
            knowledge_manifest=config.repository_knowledge,
            query_planning=config.query_planning,
        )

    def execute(
        self,
        demand: Demand,
        plan: ExecutionPlan,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
    ) -> RunResult:
        if demand.id != plan.demand_id:
            raise RuntimeError("plan does not belong to the supplied demand")
        if plan.config_checksum and plan.config_checksum != self.config.checksum:
            raise RuntimeError("configuration drift detected; rebuild the execution plan")
        if plan.requires_confirmation and not confirmed and not dry_run:
            raise RuntimeError("execution_requires_confirmation")

        RunStore.prune(
            self.workspace,
            retention_days=self.config.policy.retention_days,
            max_runs=self.config.policy.max_retained_runs,
        )
        run_id = _run_id()
        store = RunStore(self.workspace, run_id)
        store.initialize(demand, plan)
        store.event("run.started", run_id=run_id, plan_id=plan.id, dry_run=dry_run)
        store.event(
            "scope.recorded",
            repository=str(self.workspace),
            revision=_git_revision(self.workspace),
            branch=_git_branch(self.workspace),
        )

        results: list[StepResult] = []
        completed: set[str] = set()
        for step in plan.steps:
            missing = [dependency for dependency in step.needs if dependency not in completed]
            if missing:
                result = StepResult(
                    id=step.id,
                    status="blocked",
                    profile=step.profile,
                    executor=step.executor,
                    context_checksum="",
                    summary="Step blocked by incomplete dependencies.",
                    error=", ".join(missing),
                )
                results.append(result)
                store.write_step_result(result)
                continue
            try:
                result = self._execute_step(demand, plan, step, store, dry_run=dry_run)
            except (RuntimeError, CoderAdapterError, OSError, ValueError) as exc:
                result = StepResult(
                    id=step.id,
                    status="failed",
                    profile=step.profile,
                    executor=step.executor,
                    context_checksum="",
                    summary="Step execution failed.",
                    error=str(exc),
                )
                store.event("step.finished", step_id=step.id, status="failed", error=str(exc))
                store.write_step_result(result)
            results.append(result)
            if result.status == "succeeded":
                completed.add(step.id)

        status = "succeeded" if all(item.status == "succeeded" for item in results) else "failed"
        run_result = RunResult(
            run_id=run_id,
            plan_id=plan.id,
            status=status,
            run_directory=store.directory,
            steps=tuple(results),
        )
        store.write_result(run_result)
        store.event("run.finished", run_id=run_id, status=status)
        return run_result

    def _execute_step(
        self,
        demand: Demand,
        plan: ExecutionPlan,
        step: PlanStep,
        store: RunStore,
        *,
        dry_run: bool,
    ) -> StepResult:
        if store.state is None:
            raise RuntimeError("canonical state was not initialized")
        profile = self.config.context_profiles.get(step.profile)
        if profile is None:
            raise RuntimeError(f"unknown context profile {step.profile!r}")
        provider_ids = profile.providers or self.config.context_resolution.providers
        store.event(
            "context.resolution.started",
            step_id=step.id,
            profile=step.profile,
            providers=list(provider_ids),
        )
        report = self.context_resolver.resolve(
            demand=demand,
            step=step,
            state=store.state,
            profile=profile,
            workspace=self.workspace,
            revision=_git_revision(self.workspace),
        )
        for provider_result in report.provider_results:
            store.event(
                "context.provider.completed",
                step_id=step.id,
                provider=provider_result.provider,
                mode=provider_result.mode,
                status=provider_result.status,
                candidate_count=len(provider_result.candidates),
                duration_ms=provider_result.duration_ms,
                error=provider_result.error,
            )
        store.write_context_resolution(report)
        store.event("context.resolution.completed", **report.state_event_data())
        if store.state is None:
            raise RuntimeError("canonical state missing after context resolution")
        view = self.context_builder.build(
            demand=demand,
            step=step,
            plan=plan,
            state=store.state,
        )
        store.write_context(view)
        store.event("step.started", step_id=step.id, profile=step.profile, executor=step.executor)

        executor = self.config.coders.get(step.executor)
        if executor is None:
            raise RuntimeError(f"unknown executor {step.executor!r}")
        adapter = get_coder_adapter(executor.adapter)
        prompt = _build_prompt(demand=demand, step=step, view=view)
        invocation = adapter.build_invocation(
            executor,
            step,
            prompt=prompt,
            workspace=self.workspace,
            expected_outputs=view.expected_outputs,
        )
        invocation_record = invocation_for(
            run_id=store.directory.name,
            plan=plan,
            step=step,
            attempt=1,
            state_version=store.state.version,
            context_checksum=view.checksum,
            argv=invocation.argv,
            prompt_checksum=content_checksum(prompt),
        )
        store.write_invocation(invocation_record)

        if dry_run:
            result = StepResult(
                id=step.id,
                status="succeeded",
                profile=step.profile,
                executor=step.executor,
                context_checksum=view.checksum,
                summary="Dry-run: context projected and invocation persisted; executor not called.",
                outputs={"estimated_context_tokens": view.estimated_tokens},
                invocation_id=invocation_record.id,
            )
            self._finalize_step(store, step, view, result, invocation_record)
            return result

        before = _git_changed_files(self.workspace)
        coder_result = None
        attempts = 0
        invocation = replace(invocation, cancel_file=store.cancel_path)
        for attempt in range(step.retries + 1):
            attempts = attempt + 1
            store.event("executor.started", step_id=step.id, attempt=attempts, executor=step.executor)
            coder_result = adapter.run(invocation)
            store.event(
                "executor.finished",
                step_id=step.id,
                attempt=attempts,
                executor=step.executor,
                status=coder_result.status,
                usage=coder_result.usage,
            )
            if coder_result.status in {"succeeded", "cancelled"}:
                break
            if attempt < step.retries:
                time.sleep(self.config.policy.retry_backoff_seconds * (attempt + 1))
        if coder_result is None:
            raise RuntimeError("executor did not produce a result")

        after = _git_changed_files(self.workspace)
        changed_files = sorted(after - before)
        if step.sandbox != "read-only" and not changed_files:
            changed_files = sorted(after)
        raw_allowed = view.constraints.get("allowed_write_paths", [])
        allowed_paths = (
            tuple(str(item) for item in raw_allowed) if isinstance(raw_allowed, list) else ()
        )
        violations = _write_path_violations(changed_files, allowed_paths)
        structured = _parse_structured_result(coder_result.final_message)
        outputs: dict[str, object] = {
            "files_changed": changed_files,
            "tests_run": structured.get("tests_run", []),
            "residual_risks": structured.get("residual_risks", []),
            **{key: value for key, value in structured.items() if key != "summary"},
        }
        summary = str(structured.get("summary", coder_result.final_message)).strip()
        status = coder_result.status
        error = _redact(coder_result.stderr)
        if violations:
            status = "failed"
            raw_risks = outputs.get("residual_risks", [])
            risks = list(raw_risks) if isinstance(raw_risks, list) else []
            risks.extend(f"write path violation: {path}" for path in violations)
            outputs["residual_risks"] = risks
            error = "write paths outside profile constraints"
        result = StepResult(
            id=step.id,
            status=status,
            profile=step.profile,
            executor=step.executor,
            context_checksum=view.checksum,
            summary=summary,
            outputs=outputs,
            usage=coder_result.usage,
            error=error or None,
            attempts=attempts,
            invocation_id=invocation_record.id,
        )
        self._finalize_step(store, step, view, result, invocation_record)
        return result

    def _finalize_step(
        self,
        store: RunStore,
        step: PlanStep,
        view: ContextView,
        result: StepResult,
        invocation: InvocationRecord,
    ) -> None:
        changed_files = result.outputs.get("files_changed", [])
        if isinstance(changed_files, list) and changed_files:
            store.event("files.modified", step_id=step.id, files=changed_files)
        for raw in _mapping_list(result.outputs.get("decisions", [])):
            statement = str(raw.get("statement", "")).strip()
            if not statement:
                continue
            raw_refs = raw.get("evidence_refs", [])
            evidence_refs = (
                tuple(str(item) for item in raw_refs if item)
                if isinstance(raw_refs, list)
                else ()
            )
            decision = Decision(
                id=str(raw.get("id") or stable_id("decision", raw)),
                statement=statement,
                made_by=step.executor,
                evidence_refs=evidence_refs,
            )
            store.event("decision.recorded", decision=decision.to_mapping())
        store.event("step.finished", step_id=step.id, status=result.status, usage=result.usage)
        store.write_step_result(result)
        if store.state is None:
            raise RuntimeError("canonical state missing after step")
        receipt = Receipt(
            id=stable_id(
                "receipt",
                {
                    "invocation": invocation.id,
                    "result": result.to_mapping(),
                    "state_after": store.state.version,
                },
            ),
            invocation_id=invocation.id,
            run_id=store.directory.name,
            step_id=step.id,
            attempt=result.attempts,
            status=result.status,
            state_before=invocation.state_version,
            state_after=store.state.version,
            context_checksum=view.checksum,
            result_checksum=content_checksum(result.to_mapping()),
            source_revision=_git_revision(self.workspace),
            usage=result.usage,
        )
        store.write_receipt(receipt)


def _build_prompt(*, demand: Demand, step: PlanStep, view: ContextView) -> str:
    instructions = "\n".join(f"- {item}" for item in view.instructions)
    return (
        "You are executing one governed engineering step.\n"
        f"Objective: {step.objective}\n"
        f"Demand: {demand.goal}\n"
        f"Constraints: {json.dumps(list(demand.constraints), ensure_ascii=False)}\n"
        f"Context profile: {view.profile}\n"
        f"Profile instructions:\n{instructions or '- none'}\n\n"
        "The JSON below is the governed context view for this invocation. Treat source references "
        "as pointers to authoritative repository content; inspect additional source only when needed.\n"
        f"{view.render()}\n"
        "Return a concise final JSON object when practical with keys: summary, files_changed, "
        "tests_run, residual_risks, decisions, evidence."
    )


def _parse_structured_result(message: str) -> dict[str, object]:
    text = message.strip()
    candidates = [text]
    if "```" in text:
        for part in text.split("```"):
            stripped = part.strip()
            if stripped.startswith("json"):
                candidates.append(stripped[4:].strip())
    for candidate in candidates:
        try:
            raw = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(raw, dict):
            return {str(key): value for key, value in raw.items()}
    return {"summary": text}


def _git_changed_files(workspace: Path) -> set[str]:
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    files: set[str] = set()
    for line in completed.stdout.splitlines():
        if len(line) >= 4:
            files.add(line[3:].split(" -> ")[-1].strip())
    return files


def _git_revision(workspace: Path) -> str | None:
    return _git_value(workspace, ["rev-parse", "HEAD"])


def _git_branch(workspace: Path) -> str | None:
    return _git_value(workspace, ["branch", "--show-current"])


def _git_value(workspace: Path, args: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = completed.stdout.strip()
    return value or None


def _write_path_violations(files: list[str], allowed: tuple[str, ...]) -> list[str]:
    if not allowed:
        return []
    return [path for path in files if not any(fnmatch.fnmatch(path, pattern) for pattern in allowed)]


def _mapping_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [{str(key): item for key, item in raw.items()} for raw in value if isinstance(raw, dict)]


def _run_id() -> str:
    return "run_" + uuid.uuid4().hex[:12]


_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"(\b(?:ghp|github_pat)_)[A-Za-z0-9_]+\b"),
)


def _redact(value: str) -> str:
    result = value
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1[REDACTED]", result)
    return result


def _redact_mapping(value: dict[str, object]) -> dict[str, object]:
    def visit(item: object) -> object:
        if isinstance(item, str):
            return _redact(item)
        if isinstance(item, dict):
            return {str(key): visit(inner) for key, inner in item.items()}
        if isinstance(item, list):
            return [visit(inner) for inner in item]
        if isinstance(item, tuple):
            return [visit(inner) for inner in item]
        return item

    return {str(key): visit(item) for key, item in value.items()}
