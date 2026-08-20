"""Small governed builtin executors for repository delivery operations."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol, cast

import yaml

ExecutorStatus = Literal["planned", "succeeded", "failed", "blocked"]

_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)(token[=:]\s*)[^\s]+"),
    re.compile(r"\b(?:ghp|github_pat)_[A-Za-z0-9_]+\b"),
)
_SUCCESS_CHECKS = {"SUCCESS", "SKIPPED", "NEUTRAL"}
_ALLOWED_OPERATION_BINARIES = {
    "build": {
        "python",
        "python3",
        "npm",
        "pnpm",
        "yarn",
        "flutter",
        "go",
        "gradle",
        "gradlew",
        "mvn",
        "mvnw",
        "make",
    },
    "test": {
        "python",
        "python3",
        "pytest",
        "npm",
        "pnpm",
        "yarn",
        "flutter",
        "go",
        "gradle",
        "gradlew",
        "mvn",
        "mvnw",
        "make",
    },
}


@dataclass(frozen=True)
class ExecutorDefinition:
    id: str
    description: str
    mutates_workspace: bool = False
    requires_network: bool = False
    required_inputs: tuple[str, ...] = ()
    optional_inputs: tuple[str, ...] = ()

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str = ""
    stderr: str = ""

    def to_mapping(self) -> dict[str, object]:
        return {
            "argv": [_redact(item) for item in self.argv],
            "returncode": self.returncode,
            "stdout": _truncate(_redact(self.stdout)),
            "stderr": _truncate(_redact(self.stderr)),
        }


@dataclass(frozen=True)
class ExecutorResult:
    execution_id: str
    executor_id: str
    status: ExecutorStatus
    summary: str
    outputs: dict[str, object] = field(default_factory=dict)
    commands: tuple[CommandResult, ...] = ()
    planned_commands: tuple[tuple[str, ...], ...] = ()
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    receipt_path: str | None = None

    def to_mapping(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "execution_id": self.execution_id,
            "executor_id": self.executor_id,
            "status": self.status,
            "summary": _redact(self.summary),
            "outputs": _redact_value(self.outputs),
            "commands": [item.to_mapping() for item in self.commands],
            "planned_commands": [
                [_redact(argument) for argument in item] for item in self.planned_commands
            ],
            "errors": [_redact(item) for item in self.errors],
            "warnings": [_redact(item) for item in self.warnings],
        }
        if self.receipt_path:
            payload["receipt_path"] = self.receipt_path
        return payload


class CommandRunner(Protocol):
    def run(self, argv: tuple[str, ...], *, timeout_seconds: int) -> CommandResult: ...


class SubprocessCommandRunner:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def run(self, argv: tuple[str, ...], *, timeout_seconds: int) -> CommandResult:
        if not argv or not argv[0].strip():
            raise ValueError("executor command must include a binary")
        try:
            completed = subprocess.run(
                list(argv),
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            return CommandResult(argv=argv, returncode=127, stderr=str(exc))
        except subprocess.TimeoutExpired as exc:
            return CommandResult(
                argv=argv,
                returncode=124,
                stdout=str(exc.stdout or ""),
                stderr=f"command timed out after {timeout_seconds}s",
            )
        return CommandResult(
            argv=argv,
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


BUILTIN_EXECUTORS: dict[str, ExecutorDefinition] = {
    item.id: item
    for item in (
        ExecutorDefinition(
            id="sync-with-main",
            description="Fetch and merge the configured main branch into the working branch.",
            mutates_workspace=True,
            requires_network=True,
            optional_inputs=("branch", "main_branch", "remote"),
        ),
        ExecutorDefinition(
            id="resolve-conflicts",
            description="List conflicts or resolve them with an explicit ours/theirs strategy.",
            mutates_workspace=True,
            optional_inputs=("strategy",),
        ),
        ExecutorDefinition(
            id="ci-check",
            description="Inspect the latest GitHub Actions runs for a branch.",
            requires_network=True,
            optional_inputs=("branch", "required_workflows", "limit"),
        ),
        ExecutorDefinition(
            id="generate-pr-message",
            description="Generate a deterministic pull request body.",
            optional_inputs=("summary", "issue_number", "tests", "risks", "template_path"),
        ),
        ExecutorDefinition(
            id="finalize-and-pr",
            description="Optionally push the branch and create a pull request with GitHub CLI.",
            mutates_workspace=True,
            requires_network=True,
            required_inputs=("title",),
            optional_inputs=("base", "body", "summary", "issue_number", "push"),
        ),
        ExecutorDefinition(
            id="discussion-resolver",
            description="Resolve explicitly selected GitHub pull request review thread IDs.",
            mutates_workspace=True,
            requires_network=True,
            required_inputs=("thread_ids",),
        ),
        ExecutorDefinition(
            id="merge-pr",
            description="Validate and merge a pull request through GitHub CLI.",
            mutates_workspace=True,
            requires_network=True,
            required_inputs=("pr_number",),
            optional_inputs=(
                "method",
                "delete_branch",
                "allow_without_approval",
                "required_checks",
            ),
        ),
        ExecutorDefinition(
            id="build",
            description="Run the repository build command and report generated artifacts.",
            mutates_workspace=True,
            optional_inputs=("command", "timeout_seconds"),
        ),
        ExecutorDefinition(
            id="test",
            description="Run the repository test command and return its normalized result.",
            optional_inputs=("command", "timeout_seconds"),
        ),
    )
}


class ExecutorRuntime:
    """Invoke builtin executors with confirmation, network policy, and receipts."""

    def __init__(
        self,
        workspace: Path,
        *,
        allow_network: bool = False,
        runner: CommandRunner | None = None,
        persist_receipts: bool = True,
    ) -> None:
        self.workspace = workspace.resolve()
        self.allow_network = allow_network
        self.runner = runner or SubprocessCommandRunner(self.workspace)
        self.persist_receipts = persist_receipts

    def invoke(
        self,
        executor_id: str,
        inputs: dict[str, object] | None = None,
        *,
        dry_run: bool = False,
        confirmed: bool = False,
    ) -> ExecutorResult:
        definition = BUILTIN_EXECUTORS.get(executor_id)
        if definition is None:
            raise ValueError(f"unknown executor {executor_id!r}")
        payload = dict(inputs or {})
        missing = [key for key in definition.required_inputs if not payload.get(key)]
        execution_id = f"executor-{uuid.uuid4().hex[:16]}"
        if missing:
            return self._persist(
                ExecutorResult(
                    execution_id,
                    executor_id,
                    "failed",
                    "Executor input validation failed.",
                    errors=("missing required inputs: " + ", ".join(missing),),
                )
            )
        if definition.requires_network and not self.allow_network and not dry_run:
            return self._persist(
                ExecutorResult(
                    execution_id,
                    executor_id,
                    "blocked",
                    "Executor blocked because network access is disabled by policy.",
                    errors=("policies.allow_network=false",),
                )
            )
        if definition.mutates_workspace and not confirmed and not dry_run:
            return self._persist(
                ExecutorResult(
                    execution_id,
                    executor_id,
                    "blocked",
                    "Executor requires explicit confirmation.",
                    errors=("execution_requires_confirmation",),
                )
            )

        handlers: dict[
            str,
            Callable[[str, dict[str, object], bool], ExecutorResult],
        ] = {
            "sync-with-main": self._sync_with_main,
            "resolve-conflicts": self._resolve_conflicts,
            "ci-check": self._ci_check,
            "generate-pr-message": self._generate_pr_message,
            "finalize-and-pr": self._finalize_and_pr,
            "discussion-resolver": self._discussion_resolver,
            "merge-pr": self._merge_pr,
            "build": self._build,
            "test": self._test,
        }
        return self._persist(handlers[executor_id](execution_id, payload, dry_run))

    def _persist(self, result: ExecutorResult) -> ExecutorResult:
        if not self.persist_receipts:
            return result
        directory = self.workspace / ".agentsorch" / "executor-runs"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{result.execution_id}.yaml"
        payload = {
            **result.to_mapping(),
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        payload.pop("receipt_path", None)
        path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        return replace(result, receipt_path=str(path))

    def _run(self, argv: tuple[str, ...], timeout: int = 300) -> CommandResult:
        return self.runner.run(argv, timeout_seconds=timeout)

    def _run_sequence(
        self, commands: tuple[tuple[str, ...], ...], *, timeout: int = 300
    ) -> tuple[CommandResult, ...]:
        results: list[CommandResult] = []
        for command in commands:
            result = self._run(command, timeout)
            results.append(result)
            if result.returncode != 0:
                break
        return tuple(results)

    def _sync_with_main(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        remote = _safe_ref(inputs.get("remote"), "origin")
        main_branch = _safe_ref(inputs.get("main_branch"), "main")
        target_branch = _safe_ref(inputs.get("branch"), "")
        commands: list[tuple[str, ...]] = []
        if target_branch:
            commands.append(("git", "checkout", target_branch))
        commands.extend(
            [
                ("git", "fetch", remote, main_branch),
                ("git", "merge", "--no-edit", f"{remote}/{main_branch}"),
            ]
        )
        planned = tuple(commands)
        if dry_run:
            return _planned(execution_id, "sync-with-main", planned)
        status = self._run(("git", "status", "--porcelain"), 30)
        if status.returncode != 0:
            return _command_failure(execution_id, "sync-with-main", (status,))
        if status.stdout.strip():
            return ExecutorResult(
                execution_id,
                "sync-with-main",
                "blocked",
                "Sync blocked because the working tree has local changes.",
                commands=(status,),
                errors=("working_tree_not_clean",),
            )
        results = (status, *self._run_sequence(planned, timeout=120))
        if results[-1].returncode != 0:
            return _command_failure(execution_id, "sync-with-main", results)
        revision = self._run(("git", "rev-parse", "HEAD"), 30)
        results = (*results, revision)
        return ExecutorResult(
            execution_id,
            "sync-with-main",
            "succeeded",
            f"Working branch synchronized with {remote}/{main_branch}.",
            outputs={"commit_hash": revision.stdout.strip(), "main_ref": f"{remote}/{main_branch}"},
            commands=results,
        )

    def _resolve_conflicts(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        listed = self._run(("git", "diff", "--name-only", "--diff-filter=U"), 30)
        if listed.returncode != 0:
            return _command_failure(execution_id, "resolve-conflicts", (listed,))
        files = tuple(line.strip() for line in listed.stdout.splitlines() if line.strip())
        if not files:
            return ExecutorResult(
                execution_id,
                "resolve-conflicts",
                "succeeded",
                "No unresolved Git conflicts found.",
                outputs={"resolved_files": [], "unresolved_files": []},
                commands=(listed,),
            )
        strategy = str(inputs.get("strategy") or "manual").strip().lower()
        if strategy not in {"manual", "ours", "theirs"}:
            return ExecutorResult(
                execution_id,
                "resolve-conflicts",
                "failed",
                "Conflict strategy is invalid.",
                outputs={"unresolved_files": list(files)},
                commands=(listed,),
                errors=("strategy must be manual, ours, or theirs",),
            )
        if strategy == "manual":
            return ExecutorResult(
                execution_id,
                "resolve-conflicts",
                "blocked",
                "Conflicts require a manual choice or an explicit ours/theirs strategy.",
                outputs={"unresolved_files": list(files)},
                commands=(listed,),
            )
        planned = tuple(
            command
            for path in files
            for command in (
                ("git", "checkout", f"--{strategy}", "--", path),
                ("git", "add", "--", path),
            )
        )
        if dry_run:
            return _planned(
                execution_id,
                "resolve-conflicts",
                planned,
                outputs={"conflicted_files": list(files), "strategy": strategy},
            )
        results = (listed, *self._run_sequence(planned, timeout=60))
        if results[-1].returncode != 0:
            return _command_failure(execution_id, "resolve-conflicts", results)
        return ExecutorResult(
            execution_id,
            "resolve-conflicts",
            "succeeded",
            f"Resolved {len(files)} conflict(s) with strategy {strategy}.",
            outputs={"resolved_files": list(files), "strategy": strategy},
            commands=results,
            warnings=(
                "The executor staged resolved files but did not commit or continue a merge/rebase.",
            ),
        )

    def _ci_check(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        branch = _safe_ref(inputs.get("branch"), "")
        limit = _positive_int(inputs.get("limit"), 20)
        if not branch:
            current = self._run(("git", "branch", "--show-current"), 30)
            if current.returncode != 0 or not current.stdout.strip():
                return _command_failure(execution_id, "ci-check", (current,))
            branch = _safe_ref(current.stdout.strip(), "")
        command = (
            "gh",
            "run",
            "list",
            "--branch",
            branch,
            "--limit",
            str(limit),
            "--json",
            "databaseId,name,status,conclusion,url,workflowName",
        )
        if dry_run:
            return _planned(execution_id, "ci-check", (command,), outputs={"branch": branch})
        result = self._run(command, 120)
        if result.returncode != 0:
            return _command_failure(execution_id, "ci-check", (result,))
        try:
            raw_runs = json.loads(result.stdout or "[]")
        except json.JSONDecodeError as exc:
            return ExecutorResult(
                execution_id,
                "ci-check",
                "failed",
                "GitHub CLI returned invalid JSON.",
                commands=(result,),
                errors=(str(exc),),
            )
        if not isinstance(raw_runs, list) or not raw_runs:
            return ExecutorResult(
                execution_id,
                "ci-check",
                "failed",
                f"No workflow runs found for branch {branch}.",
                commands=(result,),
                errors=("ci_runs_not_found",),
            )
        runs = [item for item in raw_runs if isinstance(item, dict)]
        latest: dict[str, dict[str, object]] = {}
        for item in runs:
            name = str(item.get("workflowName") or item.get("name") or item.get("databaseId"))
            latest.setdefault(name, cast(dict[str, object], item))
        required = _string_list(inputs.get("required_workflows"))
        missing = sorted(set(required) - set(latest))
        selected = (
            [latest[name] for name in required if name in latest]
            if required
            else list(latest.values())
        )
        pending = [item for item in selected if str(item.get("status", "")).lower() != "completed"]
        failed = [
            item
            for item in selected
            if str(item.get("status", "")).lower() == "completed"
            and str(item.get("conclusion", "")).upper() not in _SUCCESS_CHECKS
        ]
        status: ExecutorStatus = (
            "succeeded" if not missing and not pending and not failed else "failed"
        )
        return ExecutorResult(
            execution_id,
            "ci-check",
            status,
            "Required CI runs passed."
            if status == "succeeded"
            else "CI requirements are not satisfied.",
            outputs={
                "branch": branch,
                "runs": selected,
                "missing_workflows": missing,
                "pending_count": len(pending),
                "failed_count": len(failed),
            },
            commands=(result,),
            errors=tuple(
                item
                for item in (
                    f"missing workflows: {', '.join(missing)}" if missing else "",
                    f"pending workflows: {len(pending)}" if pending else "",
                    f"failed workflows: {len(failed)}" if failed else "",
                )
                if item
            ),
        )

    def _generate_pr_message(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        body = _pr_body(self.workspace, inputs)
        status: ExecutorStatus = "planned" if dry_run else "succeeded"
        return ExecutorResult(
            execution_id,
            "generate-pr-message",
            status,
            "Pull request message planned." if dry_run else "Pull request message generated.",
            outputs={"body": body},
        )

    def _finalize_and_pr(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        title = str(inputs["title"]).strip()
        base = _safe_ref(inputs.get("base"), "main")
        body = str(inputs.get("body") or _pr_body(self.workspace, inputs))
        branch_result = self._run(("git", "branch", "--show-current"), 30)
        if branch_result.returncode != 0 or not branch_result.stdout.strip():
            return _command_failure(execution_id, "finalize-and-pr", (branch_result,))
        branch = _safe_ref(branch_result.stdout.strip(), "")
        commands: list[tuple[str, ...]] = []
        if _bool(inputs.get("push"), True):
            commands.append(("git", "push", "-u", "origin", branch))
        commands.append(("gh", "pr", "create", "--title", title, "--base", base, "--body", body))
        planned = tuple(commands)
        if dry_run:
            return _planned(
                execution_id,
                "finalize-and-pr",
                planned,
                outputs={"branch": branch, "base": base, "body": body},
            )
        results = (branch_result, *self._run_sequence(planned, timeout=180))
        if results[-1].returncode != 0:
            return _command_failure(execution_id, "finalize-and-pr", results)
        return ExecutorResult(
            execution_id,
            "finalize-and-pr",
            "succeeded",
            "Pull request created.",
            outputs={"branch": branch, "base": base, "pr_url": results[-1].stdout.strip()},
            commands=results,
        )

    def _discussion_resolver(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        thread_ids = _string_list(inputs.get("thread_ids"))
        if not thread_ids:
            return ExecutorResult(
                execution_id,
                "discussion-resolver",
                "failed",
                "No review thread IDs were supplied.",
                errors=("thread_ids must be a non-empty list",),
            )
        mutation = (
            "mutation($threadId:ID!){resolveReviewThread(input:{threadId:$threadId})"
            "{thread{isResolved}}}"
        )
        commands = tuple(
            ("gh", "api", "graphql", "-f", f"query={mutation}", "-F", f"threadId={thread_id}")
            for thread_id in thread_ids
        )
        if dry_run:
            return _planned(
                execution_id,
                "discussion-resolver",
                commands,
                outputs={"thread_ids": thread_ids},
            )
        results = self._run_sequence(commands, timeout=120)
        if not results or results[-1].returncode != 0:
            return _command_failure(execution_id, "discussion-resolver", results)
        return ExecutorResult(
            execution_id,
            "discussion-resolver",
            "succeeded",
            f"Resolved {len(results)} review thread(s).",
            outputs={"resolved_thread_ids": thread_ids[: len(results)]},
            commands=results,
        )

    def _merge_pr(
        self, execution_id: str, inputs: dict[str, object], dry_run: bool
    ) -> ExecutorResult:
        pr_number = _positive_int(inputs.get("pr_number"), 0)
        if pr_number <= 0:
            return ExecutorResult(
                execution_id,
                "merge-pr",
                "failed",
                "Pull request number is invalid.",
                errors=("pr_number must be a positive integer",),
            )
        method = str(inputs.get("method") or "squash").strip().lower()
        if method not in {"merge", "squash", "rebase"}:
            return ExecutorResult(
                execution_id,
                "merge-pr",
                "failed",
                "Merge method is invalid.",
                errors=("method must be merge, squash, or rebase",),
            )
        view = (
            "gh",
            "pr",
            "view",
            str(pr_number),
            "--json",
            "state,mergeable,reviewDecision,statusCheckRollup,headRefName,url",
        )
        merge = ["gh", "pr", "merge", str(pr_number), f"--{method}"]
        if _bool(inputs.get("delete_branch"), False):
            merge.append("--delete-branch")
        merge_command = tuple(merge)
        if dry_run:
            return _planned(execution_id, "merge-pr", (view, merge_command))
        inspected = self._run(view, 120)
        if inspected.returncode != 0:
            return _command_failure(execution_id, "merge-pr", (inspected,))
        try:
            pr = json.loads(inspected.stdout)
        except json.JSONDecodeError as exc:
            return ExecutorResult(
                execution_id,
                "merge-pr",
                "failed",
                "GitHub CLI returned invalid pull request JSON.",
                commands=(inspected,),
                errors=(str(exc),),
            )
        if not isinstance(pr, dict):
            return ExecutorResult(
                execution_id,
                "merge-pr",
                "failed",
                "GitHub CLI returned an invalid pull request payload.",
                commands=(inspected,),
            )
        blockers = _merge_blockers(
            pr,
            allow_without_approval=_bool(inputs.get("allow_without_approval"), False),
            required_checks=_string_list(inputs.get("required_checks")),
        )
        if blockers:
            return ExecutorResult(
                execution_id,
                "merge-pr",
                "blocked",
                "Pull request is not ready to merge.",
                outputs={"pull_request": pr},
                commands=(inspected,),
                errors=tuple(blockers),
            )
        merged = self._run(merge_command, 180)
        if merged.returncode != 0:
            return _command_failure(execution_id, "merge-pr", (inspected, merged))
        return ExecutorResult(
            execution_id,
            "merge-pr",
            "succeeded",
            f"Pull request #{pr_number} merged with method {method}.",
            outputs={"pr_number": pr_number, "method": method, "url": pr.get("url")},
            commands=(inspected, merged),
        )

    def _build(self, execution_id: str, inputs: dict[str, object], dry_run: bool) -> ExecutorResult:
        command = _command_from_input(inputs.get("command")) or _detect_command(
            self.workspace, "build"
        )
        _validate_operation_command(command, "build")
        timeout = _positive_int(inputs.get("timeout_seconds"), 900)
        if dry_run:
            return _planned(execution_id, "build", (command,))
        result = self._run(command, timeout)
        if result.returncode != 0:
            return _command_failure(execution_id, "build", (result,))
        artifacts = sorted(
            str(path.relative_to(self.workspace))
            for root in (self.workspace / "dist", self.workspace / "build")
            if root.exists()
            for path in root.rglob("*")
            if path.is_file()
        )
        return ExecutorResult(
            execution_id,
            "build",
            "succeeded",
            "Build completed successfully.",
            outputs={"artifacts": artifacts},
            commands=(result,),
        )

    def _test(self, execution_id: str, inputs: dict[str, object], dry_run: bool) -> ExecutorResult:
        command = _command_from_input(inputs.get("command")) or _detect_command(
            self.workspace, "test"
        )
        _validate_operation_command(command, "test")
        timeout = _positive_int(inputs.get("timeout_seconds"), 900)
        if dry_run:
            return _planned(execution_id, "test", (command,))
        result = self._run(command, timeout)
        if result.returncode != 0:
            return _command_failure(execution_id, "test", (result,))
        return ExecutorResult(
            execution_id,
            "test",
            "succeeded",
            "Tests completed successfully.",
            outputs={"output": _truncate(_redact(result.stdout))},
            commands=(result,),
        )


def _planned(
    execution_id: str,
    executor_id: str,
    commands: tuple[tuple[str, ...], ...],
    *,
    outputs: dict[str, object] | None = None,
) -> ExecutorResult:
    return ExecutorResult(
        execution_id,
        executor_id,
        "planned",
        "Executor planned in dry-run; no side effect was performed.",
        outputs=outputs or {},
        planned_commands=commands,
    )


def _command_failure(
    execution_id: str, executor_id: str, commands: tuple[CommandResult, ...]
) -> ExecutorResult:
    last = commands[-1] if commands else None
    error = _truncate(_redact((last.stderr or last.stdout) if last else "executor command failed"))
    return ExecutorResult(
        execution_id,
        executor_id,
        "failed",
        "Executor command failed.",
        commands=commands,
        errors=(error,),
    )


def _safe_ref(value: object, default: str) -> str:
    resolved = str(value or default).strip()
    if resolved and not _SAFE_REF.fullmatch(resolved):
        raise ValueError(f"invalid Git ref {resolved!r}")
    if resolved.startswith("-") or ".." in resolved or resolved.endswith("/"):
        raise ValueError(f"invalid Git ref {resolved!r}")
    return resolved


def _positive_int(value: object, default: int) -> int:
    try:
        resolved = int(str(value)) if value is not None else default
    except ValueError as exc:
        raise ValueError(f"expected integer, received {value!r}") from exc
    if resolved < 0:
        raise ValueError("integer must be non-negative")
    return resolved


def _bool(value: object, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"expected boolean, received {value!r}")


def _string_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("expected a string or list of strings")


def _command_from_input(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        command = tuple(shlex.split(value))
    elif isinstance(value, (list, tuple)):
        command = tuple(str(item) for item in value)
    else:
        raise ValueError("command must be a string or list")
    if not command or not command[0].strip():
        raise ValueError("command must include a binary")
    return command


def _detect_command(workspace: Path, operation: Literal["build", "test"]) -> tuple[str, ...]:
    if (workspace / "pyproject.toml").is_file() or (workspace / "requirements.txt").is_file():
        return (
            (sys.executable, "-m", "build")
            if operation == "build"
            else (sys.executable, "-m", "pytest", "-q")
        )
    if (workspace / "package.json").is_file():
        manager = (
            "pnpm"
            if (workspace / "pnpm-lock.yaml").is_file()
            else "yarn"
            if (workspace / "yarn.lock").is_file()
            else "npm"
        )
        return (manager, "run", "build") if operation == "build" else (manager, "test")
    if (workspace / "pubspec.yaml").is_file():
        return ("flutter", "build") if operation == "build" else ("flutter", "test")
    if (workspace / "go.mod").is_file():
        return ("go", "build", "./...") if operation == "build" else ("go", "test", "./...")
    if (workspace / "gradlew").is_file():
        return ("./gradlew", "build") if operation == "build" else ("./gradlew", "test")
    if (workspace / "pom.xml").is_file():
        return ("mvn", "package", "-DskipTests") if operation == "build" else ("mvn", "test")
    raise ValueError(f"could not detect a {operation} command for the workspace")


def _validate_operation_command(
    command: tuple[str, ...], operation: Literal["build", "test"]
) -> None:
    binary = Path(command[0]).name
    normalized = re.sub(r"\d+(?:\.\d+)*$", "", binary)
    if normalized not in _ALLOWED_OPERATION_BINARIES[operation]:
        raise ValueError(f"binary {binary!r} is not allowed for executor {operation!r}")
    args = command[1:]
    if normalized == "python":
        expected_module = "build" if operation == "build" else "pytest"
        if len(args) < 2 or args[:2] != ("-m", expected_module):
            raise ValueError(
                f"python command for executor {operation!r} must use -m {expected_module}"
            )
    elif normalized == "pytest" and operation != "test":
        raise ValueError("pytest is only allowed for executor 'test'")
    elif normalized in {"npm", "pnpm", "yarn"}:
        expected = "build" if operation == "build" else "test"
        if expected not in args[:2]:
            raise ValueError(f"{binary} command must target {expected!r}")
    elif normalized in {"go", "flutter", "gradle", "gradlew"}:
        if not args or args[0] != operation:
            raise ValueError(f"{binary} command must target {operation!r}")
    elif normalized in {"mvn", "mvnw"}:
        allowed_targets = {"package", "verify"} if operation == "build" else {"test"}
        if not args or args[0] not in allowed_targets:
            raise ValueError(f"{binary} command must target one of {sorted(allowed_targets)}")
    elif normalized == "make" and (not args or args[0] != operation):
        raise ValueError(f"make command must target {operation!r}")


def _pr_body(workspace: Path, inputs: dict[str, object]) -> str:
    template_path = Path(str(inputs.get("template_path") or ".github/pull_request_template.md"))
    if not template_path.is_absolute():
        template_path = (workspace / template_path).resolve()
    else:
        template_path = template_path.resolve()
    try:
        template_path.relative_to(workspace.resolve())
    except ValueError as exc:
        raise ValueError("template_path must remain inside the workspace") from exc
    summary = str(inputs.get("summary") or "Automated delivery prepared by AgentsOrch.").strip()
    tests = _string_list(inputs.get("tests"))
    risks = _string_list(inputs.get("risks"))
    issue = str(inputs.get("issue_number") or "").strip()
    sections = ["## Summary", "", summary, "", "## Validation", ""]
    sections.extend(f"- {item}" for item in tests)
    if not tests:
        sections.append("- Not reported")
    sections.extend(["", "## Risks", ""])
    sections.extend(f"- {item}" for item in risks)
    if not risks:
        sections.append("- No known residual risks reported")
    if issue:
        sections.extend(["", f"Closes #{issue}"])
    generated = "\n".join(sections).strip() + "\n"
    if template_path.is_file():
        template = template_path.read_text(encoding="utf-8").strip()
        return template + "\n\n" + generated if template else generated
    return generated


def _merge_blockers(
    pr: dict[str, object],
    *,
    allow_without_approval: bool,
    required_checks: list[str],
) -> list[str]:
    blockers: list[str] = []
    if str(pr.get("state", "")).upper() != "OPEN":
        blockers.append("pull request is not open")
    if str(pr.get("mergeable", "")).upper() != "MERGEABLE":
        blockers.append("pull request is not mergeable")
    review = str(pr.get("reviewDecision") or "").upper()
    if review == "CHANGES_REQUESTED":
        blockers.append("review changes were requested")
    if review in {"", "REVIEW_REQUIRED"} and not allow_without_approval:
        blockers.append("pull request has no required approval")
    checks = pr.get("statusCheckRollup", [])
    if isinstance(checks, list):
        failed: list[str] = []
        observed: set[str] = set()
        for item in checks:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("context") or "unknown")
            observed.add(name)
            status = str(item.get("status") or "").upper()
            conclusion = str(item.get("conclusion") or item.get("state") or "").upper()
            if (status and status != "COMPLETED") or (
                conclusion and conclusion not in _SUCCESS_CHECKS
            ):
                failed.append(name)
        if failed:
            blockers.append("required checks not successful: " + ", ".join(failed))
        missing = sorted(set(required_checks) - observed)
        if missing:
            blockers.append("required checks missing: " + ", ".join(missing))
    return blockers


def _redact(value: str) -> str:
    redacted = value
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(
            lambda match: (match.group(1) if match.lastindex else "") + "[REDACTED]", redacted
        )
    return redacted


def _redact_value(value: object) -> object:
    if isinstance(value, str):
        return _redact(value)
    if isinstance(value, dict):
        return {str(key): _redact_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(item) for item in value]
    return value


def _truncate(value: str, limit: int = 12_000) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 15] + "\n...[truncated]"
