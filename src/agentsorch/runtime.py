"""Governed execution runtime with context packs, gates, and local audit."""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from agentsorch.adapters import CoderAdapterError, get_coder_adapter
from agentsorch.configuration import AgentsOrchConfig
from agentsorch.context import ContextBuilder, ProfileContextPack
from agentsorch.contracts import (
    AgentResult,
    CanonicalContextState,
    Decision,
    Demand,
    Evidence,
    InvocationRecord,
    Receipt,
    content_checksum,
    invocation_for,
    stable_id,
)
from agentsorch.models import ExecutionPlan, PlanStep, ScriptDefinition
from agentsorch.registry import LocalRegistry, RegistryError
from agentsorch.state import (
    SEMANTIC_EVENTS,
    EventStore,
    StateReducer,
    StateStore,
    handoff_for,
    load_run_state,
    replay_run,
)


class RuntimeError(ValueError):
    pass


@dataclass(frozen=True)
class GateResult:
    id: str
    status: str
    returncode: int | None
    stdout: str = ""
    stderr: str = ""

    def to_mapping(self) -> dict[str, object]:
        return {
            "id": self.id,
            "status": self.status,
            "returncode": self.returncode,
            "stdout": _truncate(_redact(self.stdout), 4_000),
            "stderr": _truncate(_redact(self.stderr), 4_000),
        }

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> GateResult:
        return cls(
            id=str(data["id"]),
            status=str(data["status"]),
            returncode=(
                int(str(data["returncode"])) if data.get("returncode") is not None else None
            ),
            stdout=str(data.get("stdout", "")),
            stderr=str(data.get("stderr", "")),
        )


@dataclass(frozen=True)
class StepResult:
    id: str
    status: str
    agent: str
    context_checksum: str
    summary: str
    outputs: dict[str, object] = field(default_factory=dict)
    gates: tuple[GateResult, ...] = ()
    usage: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 1
    invocation_id: str | None = None

    def to_mapping(self) -> dict[str, object]:
        data: dict[str, object] = {
            "id": self.id,
            "status": self.status,
            "agent": self.agent,
            "context_checksum": self.context_checksum,
            "summary": _redact(self.summary),
            "outputs": _redact_mapping(self.outputs),
            "gates": [gate.to_mapping() for gate in self.gates],
            "usage": self.usage,
            "attempts": self.attempts,
        }
        if self.error:
            data["error"] = _redact(self.error)
        if self.invocation_id:
            data["invocation_id"] = self.invocation_id
        return data

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> StepResult:
        raw_gates = data.get("gates", [])
        if not isinstance(raw_gates, list):
            raise ValueError("step result gates must be a list")
        raw_usage = data.get("usage", {})
        raw_outputs = data.get("outputs", {})
        if not isinstance(raw_usage, dict) or not isinstance(raw_outputs, dict):
            raise ValueError("step result outputs and usage must be mappings")
        return cls(
            id=str(data["id"]),
            status=str(data["status"]),
            agent=str(data["agent"]),
            context_checksum=str(data.get("context_checksum", "")),
            summary=str(data.get("summary", "")),
            outputs={str(key): value for key, value in raw_outputs.items()},
            gates=tuple(
                GateResult.from_mapping({str(key): value for key, value in item.items()})
                for item in raw_gates
                if isinstance(item, dict)
            ),
            usage={str(key): int(str(value)) for key, value in raw_usage.items()},
            error=str(data["error"]) if data.get("error") is not None else None,
            attempts=int(str(data.get("attempts", 1))),
            invocation_id=(
                str(data["invocation_id"]) if data.get("invocation_id") is not None else None
            ),
        )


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
            "run_id": self.run_id,
            "plan_id": self.plan_id,
            "status": self.status,
            "run_directory": str(self.run_directory),
            "usage": usage,
            "steps": [step.to_mapping() for step in self.steps],
        }


class RunStore:
    def __init__(self, workspace: Path, run_id: str, *, create: bool = True) -> None:
        self.directory = workspace.resolve() / ".agentsorch" / "runs" / run_id
        self.context_directory = self.directory / "context"
        self.plan_directory = self.directory / "plans"
        self.state_directory = self.directory / "state"
        self.invocation_directory = self.directory / "invocations"
        self.step_result_directory = self.directory / "results"
        self.receipt_directory = self.directory / "receipts"
        self.context_directory.mkdir(parents=True, exist_ok=not create)
        for directory in (
            self.plan_directory,
            self.state_directory,
            self.invocation_directory,
            self.step_result_directory,
            self.receipt_directory,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.events_path = self.directory / "events.jsonl"
        self.cancel_path = self.directory / "cancel"
        self.event_store = EventStore(self.events_path, run_id)
        self.state_store = StateStore(self.state_directory)
        self.reducer = StateReducer()
        self.invocations: dict[str, InvocationRecord] = {}
        self.state: CanonicalContextState | None = self.state_store.load() if not create else None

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
        active_threshold = datetime.now(UTC) - timedelta(days=1)
        removed = 0
        for index, path in enumerate(directories):
            modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
            if not (path / "result.yaml").is_file() and modified >= active_threshold:
                continue
            if index < max_runs and modified >= threshold:
                continue
            shutil.rmtree(path)
            removed += 1
        return removed

    def initialize(self, plan: ExecutionPlan) -> None:
        demand = Demand.from_request(plan.request)
        self.write_yaml(
            "request.yaml",
            {
                "text": plan.request.text,
                "intent": plan.request.intent,
                "repo": plan.request.repo,
                "target": plan.request.target,
                "constraints": list(plan.request.constraints),
            },
        )
        self.write_yaml("plan.yaml", plan.to_mapping())
        self.write_yaml("demand.yaml", demand.to_mapping())
        self.write_yaml(f"plans/plan-v{plan.version}.yaml", plan.to_mapping())
        self.state = CanonicalContextState.initial(
            run_id=self.directory.name,
            demand=demand,
            plan=plan,
        )
        self.state_store.save(self.state)

    def write_context(self, pack: ProfileContextPack) -> None:
        path = self.context_directory / f"{pack.step_id}.yaml"
        path.write_text(pack.render(), encoding="utf-8")
        versioned = self.context_directory / f"{pack.step_id}-state-v{pack.state_version}.yaml"
        versioned.write_text(pack.render(), encoding="utf-8")
        evidence = [
            Evidence.from_context_item(item, selected_by=pack.step_id).to_mapping()
            for item in pack.items
        ]
        self.event(
            "context.retrieved",
            step_id=pack.step_id,
            profile=pack.profile,
            context_checksum=pack.checksum,
            evidence=evidence,
            estimated_tokens=pack.estimated_tokens,
            budget_usage=pack.budget_usage,
            cache_hit=pack.cache_hit,
        )

    def write_result(self, result: RunResult) -> None:
        self.write_yaml("result.yaml", result.to_mapping())

    def write_plan(self, plan: ExecutionPlan) -> None:
        self.write_yaml("plan.yaml", plan.to_mapping())
        self.write_yaml(f"plans/plan-v{plan.version}.yaml", plan.to_mapping())
        self.event(
            "plan.replanned",
            plan_id=plan.id,
            plan_version=plan.version,
            parent_plan_id=plan.parent_plan_id,
            reason=plan.replan_reason,
            evidence_refs=list(plan.replan_evidence_refs),
            steps=[step.id for step in plan.steps],
        )

    def write_step_result(self, result: StepResult) -> Path:
        path = self.step_result_directory / f"{result.id}-attempt-{result.attempts}.yaml"
        self.write_yaml(str(path.relative_to(self.directory)), result.to_mapping())
        return path

    def write_invocation(self, invocation: InvocationRecord) -> Path:
        path = self.invocation_directory / (
            f"{invocation.step_id}-attempt-{invocation.attempt}.yaml"
        )
        self.write_yaml(
            str(path.relative_to(self.directory)),
            _redact_mapping(invocation.to_mapping()),
        )
        self.invocations[invocation.id] = invocation
        return path

    def write_receipt(self, receipt: Receipt) -> Path:
        path = self.receipt_directory / f"{receipt.step_id}-attempt-{receipt.attempt}.yaml"
        self.write_yaml(str(path.relative_to(self.directory)), receipt.to_mapping())
        return path

    def write_yaml(self, name: str, data: object) -> None:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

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
            previous_version = self.state.version
            self.state = self.reducer.reduce(self.state, event)
            self.state_store.save(self.state, expected_version=previous_version)


class Runtime:
    def __init__(
        self,
        *,
        workspace: Path,
        config: AgentsOrchConfig,
        registry: LocalRegistry,
        context_builder: ContextBuilder,
    ) -> None:
        self.workspace = workspace.resolve()
        self.config = config
        self.registry = registry
        self.context_builder = context_builder

    def execute(
        self,
        plan: ExecutionPlan,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
        _store: RunStore | None = None,
        _existing_results: dict[str, StepResult] | None = None,
    ) -> RunResult:
        if plan.config_checksum and plan.config_checksum != self.config.checksum:
            raise RuntimeError("configuration drift detected; rebuild the execution plan")
        if plan.requires_confirmation and not confirmed and not dry_run:
            raise RuntimeError("execution_requires_confirmation")

        if _store is None:
            RunStore.prune(
                self.workspace,
                retention_days=self.config.policy.retention_days,
                max_runs=self.config.policy.max_retained_runs,
            )
            run_id = _run_id()
            store = RunStore(self.workspace, run_id)
            store.initialize(plan)
            store.event("run.started", run_id=run_id, plan_id=plan.id, dry_run=dry_run)
            store.event(
                "scope.recorded",
                repository=str(self.workspace),
                revision=_git_revision(self.workspace),
                branch=_git_branch(self.workspace),
            )
        else:
            store = _store
            run_id = store.directory.name
            store.cancel_path.unlink(missing_ok=True)
            store.event("run.resumed", run_id=run_id, plan_id=plan.id, dry_run=dry_run)
        results: dict[str, StepResult] = dict(_existing_results or {})
        pending_steps = [step for step in plan.steps if step.id not in results]
        if (
            self.config.policy.max_parallel_steps > 1
            and pending_steps
            and all(step.sandbox == "read-only" for step in pending_steps)
        ):
            return self._execute_parallel_read_only(
                plan=plan,
                store=store,
                results=results,
                dry_run=dry_run,
            )

        for step in plan.steps:
            if step.id in results and results[step.id].status == "succeeded":
                continue
            pack: ProfileContextPack | None = None
            if store.cancel_path.exists():
                result = StepResult(
                    id=step.id,
                    status="cancelled",
                    agent=step.agent,
                    context_checksum="",
                    summary="Run cancelled before step execution.",
                    error="execution_cancelled",
                )
                results[step.id] = result
                store.event("step.cancelled", step_id=step.id)
                continue
            failed_dependencies = [
                dependency
                for dependency in step.needs
                if dependency not in results or results[dependency].status != "succeeded"
            ]
            if failed_dependencies:
                result = StepResult(
                    id=step.id,
                    status="blocked",
                    agent=step.agent,
                    context_checksum="",
                    summary="Step blocked by failed dependencies.",
                    error=", ".join(failed_dependencies),
                )
                results[step.id] = result
                store.event("step.blocked", step_id=step.id, dependencies=failed_dependencies)
                continue

            store.event("step.preparing", step_id=step.id, agent=step.agent)
            try:
                self.registry.verify(step.agent, step.agent_checksum)
                handoff = _handoff_results(step, results)
                pack = self.context_builder.build(
                    request=plan.request,
                    step=step,
                    plan=plan,
                    previous_results=handoff,
                    state=store.state,
                )
                store.write_context(pack)
                store.event("step.started", step_id=step.id, agent=step.agent)
                if dry_run:
                    invocation = invocation_for(
                        run_id=run_id,
                        plan=plan,
                        step=step,
                        attempt=1,
                        state_version=store.state.version if store.state else 0,
                        context_checksum=pack.checksum,
                    )
                    store.write_invocation(invocation)
                    result = StepResult(
                        id=step.id,
                        status="succeeded",
                        agent=step.agent,
                        context_checksum=pack.checksum,
                        summary="Dry-run: context generated; agent was not executed.",
                        outputs={"estimated_context_tokens": pack.estimated_tokens},
                        invocation_id=invocation.id,
                    )
                else:
                    result = self._execute_step(step, pack, store, plan)
            except (RuntimeError, RegistryError, CoderAdapterError, OSError, ValueError) as exc:
                result = StepResult(
                    id=step.id,
                    status="failed",
                    agent=step.agent,
                    context_checksum=pack.checksum if pack else "",
                    summary="Step execution failed.",
                    error=str(exc),
                )
            results[step.id] = result
            self._finalize_step(plan, step, result, pack, store)

        return self._finish_run(plan, store, results)

    def _finish_run(
        self,
        plan: ExecutionPlan,
        store: RunStore,
        results: dict[str, StepResult],
    ) -> RunResult:
        ordered = tuple(results[step.id] for step in plan.steps)
        if any(item.status == "cancelled" for item in ordered):
            status = "cancelled"
        elif any(item.status == "replan_requested" for item in ordered):
            status = "replan_requested"
        else:
            status = (
                "succeeded" if all(item.status == "succeeded" for item in ordered) else "failed"
            )
        run_result = RunResult(
            run_id=store.directory.name,
            plan_id=plan.id,
            status=status,
            run_directory=store.directory,
            steps=ordered,
        )
        store.write_result(run_result)
        store.event("run.finished", run_id=store.directory.name, status=status)
        return run_result

    def _finalize_step(
        self,
        plan: ExecutionPlan,
        step: PlanStep,
        result: StepResult,
        pack: ProfileContextPack | None,
        store: RunStore,
    ) -> None:
        _record_agent_result_transitions(store, step, result)
        changed_files = result.outputs.get("files_changed", [])
        if isinstance(changed_files, list) and changed_files:
            store.event("files.modified", step_id=step.id, files=changed_files)
        for target in plan.steps:
            if step.id not in target.needs:
                continue
            selected_outputs = (
                {key: result.outputs[key] for key in target.handoff if key in result.outputs}
                if target.handoff
                else dict(result.outputs)
            )
            handoff_record = handoff_for(
                from_step=step.id,
                to_step=target.id,
                outputs=selected_outputs,
                state_version=(store.state.version if store.state else 0) + 1,
            )
            store.event("handoff.created", handoff=handoff_record.to_mapping())
        store.event(
            "step.finished",
            step_id=step.id,
            status=result.status,
            error=result.error,
            usage=result.usage,
        )
        store.write_step_result(result)
        if result.invocation_id and pack is not None:
            state_after = store.state.version if store.state else 0
            invocation = store.invocations.get(result.invocation_id)
            if invocation is None:
                raise RuntimeError(f"missing invocation {result.invocation_id!r}")
            receipt = Receipt(
                id=stable_id(
                    "receipt",
                    {
                        "invocation": result.invocation_id,
                        "result": result.to_mapping(),
                        "state_after": state_after,
                    },
                ),
                invocation_id=result.invocation_id,
                run_id=store.directory.name,
                step_id=step.id,
                attempt=result.attempts,
                status=result.status,
                state_before=invocation.state_version,
                state_after=state_after,
                context_checksum=pack.checksum,
                result_checksum=content_checksum(result.to_mapping()),
                source_revision=pack.run_context.revision,
                usage=result.usage,
                gates=tuple(gate.to_mapping() for gate in result.gates),
            )
            store.write_receipt(receipt)

    def _execute_parallel_read_only(
        self,
        *,
        plan: ExecutionPlan,
        store: RunStore,
        results: dict[str, StepResult],
        dry_run: bool,
    ) -> RunResult:
        pending = {step.id: step for step in plan.steps if step.id not in results}
        while pending:
            blocked = [
                step
                for step in pending.values()
                if all(dependency in results for dependency in step.needs)
                and any(results[dependency].status != "succeeded" for dependency in step.needs)
            ]
            for step in blocked:
                result = StepResult(
                    id=step.id,
                    status="blocked",
                    agent=step.agent,
                    context_checksum="",
                    summary="Step blocked by failed dependencies.",
                    error=", ".join(
                        dependency
                        for dependency in step.needs
                        if results[dependency].status != "succeeded"
                    ),
                )
                results[step.id] = result
                store.event("step.blocked", step_id=step.id, dependencies=list(step.needs))
                pending.pop(step.id)
            ready = [
                step
                for step in pending.values()
                if all(
                    dependency in results and results[dependency].status == "succeeded"
                    for dependency in step.needs
                )
            ][: self.config.policy.max_parallel_steps]
            if not ready:
                if pending:
                    raise RuntimeError("parallel scheduler could not resolve pending dependencies")
                break
            prepared: list[tuple[PlanStep, ProfileContextPack]] = []
            for step in ready:
                store.event("step.preparing", step_id=step.id, agent=step.agent)
                self.registry.verify(step.agent, step.agent_checksum)
                pack = self.context_builder.build(
                    request=plan.request,
                    step=step,
                    plan=plan,
                    previous_results=_handoff_results(step, results),
                    state=store.state,
                )
                store.write_context(pack)
                store.event("step.started", step_id=step.id, agent=step.agent)
                prepared.append((step, pack))
            if dry_run:
                completed: list[tuple[PlanStep, ProfileContextPack, StepResult]] = []
                for step, pack in prepared:
                    invocation = invocation_for(
                        run_id=store.directory.name,
                        plan=plan,
                        step=step,
                        attempt=1,
                        state_version=store.state.version if store.state else 0,
                        context_checksum=pack.checksum,
                    )
                    store.write_invocation(invocation)
                    completed.append(
                        (
                            step,
                            pack,
                            StepResult(
                                id=step.id,
                                status="succeeded",
                                agent=step.agent,
                                context_checksum=pack.checksum,
                                summary="Dry-run: context generated; agent was not executed.",
                                outputs={"estimated_context_tokens": pack.estimated_tokens},
                                invocation_id=invocation.id,
                            ),
                        )
                    )
            else:
                with ThreadPoolExecutor(max_workers=len(prepared)) as executor:
                    futures = [
                        executor.submit(self._execute_step, step, pack, store, plan)
                        for step, pack in prepared
                    ]
                    completed = [
                        (step, pack, future.result())
                        for (step, pack), future in zip(prepared, futures, strict=True)
                    ]
            for step, pack, result in completed:
                results[step.id] = result
                self._finalize_step(plan, step, result, pack, store)
                pending.pop(step.id)
        return self._finish_run(plan, store, results)

    def resume(
        self,
        run_id: str,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
    ) -> RunResult:
        directory = self.workspace / ".agentsorch" / "runs" / run_id
        if not directory.is_dir():
            raise RuntimeError(f"run not found: {run_id}")
        plan_paths = sorted(
            (directory / "plans").glob("plan-v*.yaml"),
            key=lambda path: int(path.stem.rsplit("v", 1)[-1]),
        )
        if not plan_paths:
            legacy = directory / "plan.yaml"
            if not legacy.is_file():
                raise RuntimeError(f"run has no execution plan: {run_id}")
            plan_paths = [legacy]
        raw_plan = yaml.safe_load(plan_paths[-1].read_text(encoding="utf-8"))
        if not isinstance(raw_plan, dict):
            raise RuntimeError("persisted execution plan must be a mapping")
        plan = ExecutionPlan.from_mapping({str(key): value for key, value in raw_plan.items()})
        store = RunStore(self.workspace, run_id, create=False)
        replayed = replay_run(directory)
        if store.state is None or replayed.checksum != store.state.checksum:
            raise RuntimeError("persisted state does not match event replay")
        drift = self.detect_resume_drift(directory, plan)
        if "source_revision" in drift:
            raise RuntimeError("repository revision drift detected; fork or replan before resume")
        if "configuration" in drift:
            raise RuntimeError("configuration drift detected; rebuild the execution plan")
        agent_drift = sorted(key for key in drift if key.startswith("agent:"))
        if agent_drift:
            raise RuntimeError(f"agent definition drift detected: {', '.join(agent_drift)}")
        existing = _load_successful_step_results(directory)
        return self.execute(
            plan,
            confirmed=confirmed,
            dry_run=dry_run,
            _store=store,
            _existing_results=existing,
        )

    def detect_resume_drift(
        self, directory: Path, plan: ExecutionPlan
    ) -> dict[str, dict[str, object]]:
        """Report persisted execution inputs that differ from the current runtime."""

        drift: dict[str, dict[str, object]] = {}
        if plan.config_checksum and plan.config_checksum != self.config.checksum:
            drift["configuration"] = {
                "expected": plan.config_checksum,
                "actual": self.config.checksum,
            }
        state = load_run_state(directory)
        expected_revision = state.scope.get("revision")
        current_revision = _git_revision(self.workspace)
        if expected_revision and current_revision and expected_revision != current_revision:
            drift["source_revision"] = {
                "expected": expected_revision,
                "actual": current_revision,
            }
        for step in plan.steps:
            try:
                self.registry.verify(step.agent, step.agent_checksum)
            except RegistryError as exc:
                drift[f"agent:{step.agent}"] = {
                    "expected": step.agent_checksum,
                    "actual": str(exc),
                }
        return drift

    def _execute_step(
        self,
        step: PlanStep,
        pack: ProfileContextPack,
        store: RunStore,
        plan: ExecutionPlan,
    ) -> StepResult:
        agent = self.registry.agent(step.agent)
        before = _git_changed_files(self.workspace)
        invocation_record: InvocationRecord | None = None
        if step.coder:
            coder = self.config.coders.get(step.coder)
            if coder is None:
                raise RuntimeError(f"unknown coder {step.coder!r}")
            adapter = get_coder_adapter(coder.adapter)
            prompt = _build_prompt(
                instructions=self.registry.source_text(agent),
                pack=pack,
            )
            invocation = adapter.build_invocation(
                coder,
                step,
                prompt=prompt,
                workspace=self.workspace,
                expected_outputs=pack.expected_outputs,
            )
            invocation = replace(invocation, cancel_file=store.cancel_path)
            coder_result = None
            attempts = 0
            for attempt in range(step.retries + 1):
                attempts = attempt + 1
                invocation_record = invocation_for(
                    run_id=store.directory.name,
                    plan=plan,
                    step=step,
                    attempt=attempts,
                    state_version=store.state.version if store.state else 0,
                    context_checksum=pack.checksum,
                    argv=invocation.argv,
                    prompt_checksum=content_checksum(prompt),
                )
                store.write_invocation(invocation_record)
                store.event(
                    "coder.started",
                    step_id=step.id,
                    attempt=attempts,
                    invocation=invocation.preview(),
                )
                coder_result = adapter.run(invocation)
                store.event(
                    "coder.finished",
                    step_id=step.id,
                    attempt=attempts,
                    status=coder_result.status,
                    returncode=coder_result.returncode,
                    usage=coder_result.usage,
                    stderr=_truncate(coder_result.stderr, 2_000),
                )
                if coder_result.status in {"succeeded", "cancelled"}:
                    break
                if attempt < step.retries:
                    time.sleep(self.config.policy.retry_backoff_seconds * (attempt + 1))
            if coder_result is None:
                raise RuntimeError("coder did not produce a result")
            if coder_result.status != "succeeded":
                return StepResult(
                    id=step.id,
                    status=coder_result.status,
                    agent=step.agent,
                    context_checksum=pack.checksum,
                    summary=coder_result.final_message or "Coder CLI failed.",
                    usage=coder_result.usage,
                    error=_truncate(coder_result.stderr, 4_000),
                    attempts=attempts,
                    invocation_id=invocation_record.id if invocation_record else None,
                )
            summary = coder_result.final_message
            usage = coder_result.usage
        else:
            summary = _run_builtin_agent(agent.type, pack)
            usage = {}
            attempts = 1
            invocation_record = invocation_for(
                run_id=store.directory.name,
                plan=plan,
                step=step,
                attempt=1,
                state_version=store.state.version if store.state else 0,
                context_checksum=pack.checksum,
            )
            store.write_invocation(invocation_record)

        after = _git_changed_files(self.workspace)
        changed_files = sorted(after - before)
        if agent.type == "developer" and step.sandbox != "read-only" and not changed_files:
            changed_files = sorted(after)
        violations = _write_path_violations(changed_files, pack.allowed_write_paths)
        gates = tuple(self._run_gate(gate_id) for gate_id in step.gates)
        gate_failed = any(gate.status != "passed" for gate in gates)
        structured = _parse_agent_result(summary)
        normalized_summary = structured.summary or summary
        outputs: dict[str, object] = {
            "files_changed": changed_files,
            "tests_run": [gate.id for gate in gates],
            "gate_results": [gate.to_mapping() for gate in gates],
            "residual_risks": ([f"write path violation: {path}" for path in violations]),
            "summary": _truncate(normalized_summary, 8_000),
            **structured.outputs,
        }
        if structured.evidence:
            outputs["evidence"] = list(structured.evidence)
        if structured.decisions:
            outputs["decisions"] = list(structured.decisions)
        if structured.replan_requested:
            outputs["replan_requested"] = structured.replan_requested
        required_outputs = {
            *agent.produces,
            *pack.expected_outputs,
            *_required_handoff_outputs(step.id, plan),
        }
        missing_outputs = sorted(
            key
            for key in required_outputs
            if key not in outputs
            or (key in _NONEMPTY_OUTPUTS and not outputs[key])
        )
        qa_rejected = agent.type == "qa" and str(
            outputs.get("acceptance_status", "")
        ).lower() != "passed"
        status = (
            "failed"
            if violations or gate_failed or missing_outputs or qa_rejected
            else "succeeded"
        )
        if structured.replan_requested and status == "succeeded":
            status = "replan_requested"
        error_parts = []
        if violations:
            error_parts.append("write paths outside profile constraints: " + ", ".join(violations))
        if gate_failed:
            error_parts.append("one or more required gates failed")
        if missing_outputs:
            error_parts.append("missing required outputs: " + ", ".join(missing_outputs))
        if qa_rejected:
            error_parts.append("QA did not approve the acceptance criteria")
        if invocation_record is None:
            raise RuntimeError("step invocation was not persisted")
        return StepResult(
            id=step.id,
            status=status,
            agent=step.agent,
            context_checksum=pack.checksum,
            summary=normalized_summary,
            outputs=outputs,
            gates=gates,
            usage=usage,
            error="; ".join(error_parts) or None,
            attempts=attempts,
            invocation_id=invocation_record.id,
        )

    def _run_gate(self, gate_id: str) -> GateResult:
        script = self.config.scripts.get(gate_id)
        if script is not None:
            return _execute_gate(self.workspace, script)
        gate = self.config.gates.get(gate_id)
        if gate is None:
            raise RuntimeError(f"unknown gate {gate_id!r}")
        members: list[GateResult] = []
        for script_id in gate.scripts:
            member = self.config.scripts.get(script_id)
            if member is None:
                raise RuntimeError(
                    f"composite gate {gate_id!r} references unknown script {script_id!r}"
                )
            members.append(_execute_gate(self.workspace, member))
        passed = (
            all(member.status == "passed" for member in members)
            if gate.mode == "all"
            else any(member.status == "passed" for member in members)
        )
        return GateResult(
            id=gate.id,
            status="passed" if passed else "failed",
            returncode=0 if passed else 1,
            stdout=json.dumps([member.to_mapping() for member in members]),
        )


def _execute_gate(workspace: Path, script: ScriptDefinition) -> GateResult:
    try:
        completed = subprocess.run(
            list(script.command),
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=script.timeout_seconds,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return GateResult(
            id=script.id,
            status="failed",
            returncode=None,
            stderr=str(exc),
        )
    return GateResult(
        id=script.id,
        status="passed" if completed.returncode == 0 else "failed",
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _build_prompt(*, instructions: str, pack: ProfileContextPack) -> str:
    return "\n".join(
        [
            "You are executing a governed AgentsOrch plan step.",
            "",
            "Agent instructions:",
            instructions.strip(),
            "",
            "Context package:",
            "```yaml",
            pack.render().rstrip(),
            "```",
            "",
            "Use only relevant evidence from the context package. Follow repository rules. ",
            "Do not write outside allowed_write_paths. Finish with a concise report containing ",
            "the expected outputs. When returning machine-readable state changes, use one JSON ",
            "object with summary, outputs, evidence, decisions and optional replan_requested. ",
            "Evidence must include source and content; decisions must include statement and ",
            "evidence_refs when available.",
        ]
    )


def _run_builtin_agent(agent_type: str, pack: ProfileContextPack) -> str:
    if agent_type == "functional":
        criteria = _acceptance_criteria_from_pack(pack)
        sources = sorted(
            {
                item.source
                for item in pack.items
                if item.source and item.source != "agentsorch://request"
            }
        )
        payload = {
            "summary": f"Prepared {len(criteria)} testable acceptance criteria.",
            "outputs": {
                "assumptions": [
                    "Repository evidence is authoritative when it is more specific than the request."
                ],
                "functional_notes": [
                    "Exercise positive, negative, boundary, and malformed-input partitions."
                ],
                "acceptance_criteria": criteria,
            },
            "evidence": [
                {
                    "kind": "requirements",
                    "source": source,
                    "content": "Source used to derive the acceptance matrix.",
                }
                for source in sources
            ],
        }
        return json.dumps(payload, ensure_ascii=False)
    if agent_type == "qa":
        return json.dumps(_deterministic_qa_result(pack), ensure_ascii=False)
    return f"Builtin {agent_type} agent processed {len(pack.items)} context item(s)."


def _acceptance_criteria_from_pack(pack: ProfileContextPack) -> list[dict[str, object]]:
    extracted: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in pack.items:
        if item.source != "agentsorch://request" and not item.source.lower().endswith(
            (".md", ".yaml", ".yml", ".txt")
        ):
            continue
        for match in re.finditer(r"(?m)^\s*(\d+)[.)]\s+(.+?)\s*$", item.content):
            statement = match.group(2).strip()
            normalized = re.sub(r"\s+", " ", statement).lower()
            if normalized and normalized not in seen:
                seen.add(normalized)
                extracted.append((item.source, statement))
    if not extracted:
        extracted.append(("agentsorch://request", pack.request.strip()))
    return [
        {
            "id": f"AC-{index}",
            "statement": statement,
            "source": source,
            "scenarios": _acceptance_scenarios(statement),
        }
        for index, (source, statement) in enumerate(extracted, start=1)
    ]


def _acceptance_scenarios(statement: str) -> list[str]:
    lowered = statement.lower()
    scenarios = ["positive: expected behavior is observable and repeatable"]
    if any(
        marker in lowered
        for marker in ("invalid", "inval", "error", "exception", "empty", "vazio", "entrada")
    ):
        scenarios.append(
            "negative: invalid types, empty values, control characters, oversized values, "
            "and malformed text remain inside the declared error contract"
        )
    if any(
        marker in lowered
        for marker in ("limit", "boundary", "minimum", "maximum", "ttl", "expir", " at least ")
    ):
        scenarios.append("boundary: verify immediately below, at, and above the declared limit")
    if any(marker in lowered for marker in ("security", "token", "secret", "digest", "hash")):
        scenarios.append("adversarial: sensitive values are not leaked or retained in raw form")
    return scenarios


def _deterministic_qa_result(pack: ProfileContextPack) -> dict[str, object]:
    criteria = _nested_values(pack, "acceptance_criteria")
    gate_results = [
        item for item in _nested_values(pack, "gate_results") if isinstance(item, dict)
    ]
    tests_run = [item for item in _nested_values(pack, "tests_run") if str(item).strip()]
    failed_gates = [
        str(item.get("id", "unknown"))
        for item in gate_results
        if str(item.get("status", "")).lower() != "passed"
    ]
    has_verification = bool(gate_results)
    accepted = has_verification and not failed_gates
    notes = [f"Reviewed {len(criteria)} acceptance criterion/criteria."]
    if gate_results:
        notes.append(f"Reviewed {len(gate_results)} independent gate result(s).")
    if tests_run:
        notes.append(f"Implementation reported {len(tests_run)} test execution item(s).")
    if failed_gates:
        notes.append("Failed gates: " + ", ".join(failed_gates))
    if not has_verification:
        notes.append("No independently executed gate result was supplied by the runtime.")
    outputs = {
        "verification_notes": notes,
        "release_risk": "low" if accepted and criteria else "medium" if accepted else "high",
        "acceptance_status": "passed" if accepted else "failed",
    }
    payload: dict[str, object] = {
        "summary": "QA approved the evidence." if accepted else "QA rejected incomplete evidence.",
        "outputs": outputs,
    }
    if not accepted:
        payload["replan_requested"] = {
            "reason": "QA requires passing test or gate evidence before release."
        }
    return payload


def _nested_values(pack: ProfileContextPack, key: str) -> list[object]:
    found: list[object] = []

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for candidate_key, candidate_value in value.items():
                if str(candidate_key) == key:
                    if isinstance(candidate_value, list):
                        found.extend(candidate_value)
                    else:
                        found.append(candidate_value)
                else:
                    visit(candidate_value)
        elif isinstance(value, list):
            for candidate in value:
                visit(candidate)

    for item in pack.items:
        try:
            visit(yaml.safe_load(item.content))
        except yaml.YAMLError:
            continue
    return found


def _required_handoff_outputs(step_id: str, plan: ExecutionPlan) -> set[str]:
    return {
        output
        for target in plan.steps
        if step_id in target.needs
        for output in target.handoff
    }


_NONEMPTY_OUTPUTS = {
    "acceptance_criteria",
    "acceptance_status",
    "functional_notes",
    "release_risk",
    "verification_notes",
}


def _handoff_results(
    step: PlanStep, results: dict[str, StepResult]
) -> dict[str, dict[str, object]]:
    handoff: dict[str, dict[str, object]] = {}
    for dependency in step.needs:
        result = results[dependency]
        if step.handoff:
            selected = {
                key: result.outputs[key] for key in step.handoff if key in result.outputs
            }
        else:
            selected = dict(result.outputs)
        selected["dependency_status"] = result.status
        selected["gate_results"] = [gate.to_mapping() for gate in result.gates]
        handoff[dependency] = selected
    return handoff


def _git_changed_files(workspace: Path) -> set[str]:
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return set()
    files: set[str] = set()
    for line in completed.stdout.splitlines():
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path:
            if path.startswith(".agentsorch/runs/"):
                continue
            files.add(path)
    return files


def _git_revision(workspace: Path) -> str | None:
    return _git_value(workspace, ("git", "rev-parse", "HEAD"))


def _git_branch(workspace: Path) -> str | None:
    return _git_value(workspace, ("git", "branch", "--show-current"))


def _git_value(workspace: Path, argv: tuple[str, ...]) -> str | None:
    try:
        completed = subprocess.run(
            list(argv),
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    value = completed.stdout.strip()
    return value if completed.returncode == 0 and value else None


def _write_path_violations(files: list[str], allowed_patterns: tuple[str, ...]) -> list[str]:
    if not files or not allowed_patterns:
        return []
    return [
        path
        for path in files
        if not any(fnmatch.fnmatch(path, pattern) for pattern in allowed_patterns)
    ]


def _run_id() -> str:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"run_{timestamp}_{uuid.uuid4().hex[:8]}"


def _load_successful_step_results(directory: Path) -> dict[str, StepResult]:
    results: dict[str, StepResult] = {}
    result_path = directory / "result.yaml"
    if result_path.is_file():
        raw = yaml.safe_load(result_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("steps"), list):
            for item in raw["steps"]:
                if not isinstance(item, dict):
                    continue
                result = StepResult.from_mapping({str(key): value for key, value in item.items()})
                if result.status == "succeeded":
                    results[result.id] = result
    return results


def _parse_agent_result(summary: str) -> AgentResult:
    candidates = [summary.strip()]
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", summary, re.DOTALL)
    if fenced:
        candidates.insert(0, fenced.group(1))
    for candidate in candidates:
        try:
            raw = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(raw, dict):
            payload = {str(key): value for key, value in raw.items()}
            if any(
                key in payload for key in ("outputs", "evidence", "decisions", "replan_requested")
            ):
                return AgentResult.from_mapping(payload)
    return AgentResult(status="succeeded", summary=summary)


def _record_agent_result_transitions(store: RunStore, step: PlanStep, result: StepResult) -> None:
    raw_evidence = result.outputs.get("evidence", [])
    produced_evidence_ids: list[str] = []
    if isinstance(raw_evidence, list):
        normalized: list[dict[str, object]] = []
        for index, raw in enumerate(raw_evidence):
            if not isinstance(raw, dict):
                continue
            item = {str(key): value for key, value in raw.items()}
            item.setdefault("id", stable_id("evidence", {"step": step.id, "item": item}))
            item.setdefault("kind", "agent_result")
            item.setdefault("source", f"agentsorch://steps/{step.id}")
            item.setdefault("content", str(item.get("statement", item.get("summary", ""))))
            item.setdefault("selected_by", step.id)
            normalized.append(item)
            produced_evidence_ids.append(str(item["id"]))
        if normalized:
            store.event("evidence.recorded", step_id=step.id, evidence=normalized)
    raw_decisions = result.outputs.get("decisions", [])
    if isinstance(raw_decisions, list):
        known_evidence = {evidence.id for evidence in (store.state.evidence if store.state else ())}
        for index, raw in enumerate(raw_decisions):
            item = (
                {str(key): value for key, value in raw.items()}
                if isinstance(raw, dict)
                else {"statement": str(raw)}
            )
            statement = str(item.get("statement", "")).strip()
            if not statement:
                continue
            requested_refs = tuple(str(value) for value in item.get("evidence_refs", []))
            validated_refs = tuple(ref for ref in requested_refs if ref in known_evidence)
            if not validated_refs and produced_evidence_ids:
                validated_refs = tuple(produced_evidence_ids)
            decision = Decision(
                id=str(
                    item.get("id")
                    or stable_id("decision", {"step": step.id, "index": index, "text": statement})
                ),
                statement=statement,
                made_by=step.id,
                evidence_refs=validated_refs,
                status=str(item.get("status", "accepted")),
            )
            store.event("decision.recorded", step_id=step.id, decision=decision.to_mapping())
    replan = result.outputs.get("replan_requested")
    if isinstance(replan, dict):
        store.event(
            "replan.requested",
            step_id=step.id,
            requested_by=step.agent,
            **{str(key): value for key, value in replan.items()},
        )


_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|secret|password)(\s*[:=]\s*)([^\s,;]+)"),
    re.compile(r"\b(?:sk|ghp|github_pat)_[A-Za-z0-9_-]{12,}\b"),
)


def _redact(value: str) -> str:
    redacted = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 3:
            redacted = pattern.sub(r"\1\2[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def _redact_mapping(data: dict[str, object]) -> dict[str, object]:
    rendered = json.dumps(data, default=str)
    payload = json.loads(_redact(rendered))
    if not isinstance(payload, dict):
        return {}
    return {str(key): value for key, value in payload.items()}


def _truncate(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 14] + "\n...[truncated]"
