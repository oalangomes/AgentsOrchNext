from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from agentsorch.cli import main
from agentsorch.executors import (
    BUILTIN_EXECUTORS,
    CommandResult,
    ExecutorRuntime,
)


class QueueRunner:
    def __init__(self, responses: list[tuple[int, str, str]]) -> None:
        self.responses = list(responses)
        self.commands: list[tuple[str, ...]] = []

    def run(self, argv: tuple[str, ...], *, timeout_seconds: int) -> CommandResult:
        del timeout_seconds
        self.commands.append(argv)
        returncode, stdout, stderr = self.responses.pop(0)
        return CommandResult(argv=argv, returncode=returncode, stdout=stdout, stderr=stderr)


def test_builtin_executor_inventory_is_the_requested_initial_slice() -> None:
    assert set(BUILTIN_EXECUTORS) == {
        "sync-with-main",
        "resolve-conflicts",
        "ci-check",
        "generate-pr-message",
        "finalize-and-pr",
        "discussion-resolver",
        "merge-pr",
        "build",
        "test",
    }


def test_mutating_executor_requires_confirmation_and_writes_receipt(tmp_path: Path) -> None:
    runner = QueueRunner([])
    result = ExecutorRuntime(tmp_path, runner=runner).invoke(
        "resolve-conflicts", {"strategy": "ours"}
    )

    assert result.status == "blocked"
    assert result.errors == ("execution_requires_confirmation",)
    assert runner.commands == []
    assert result.receipt_path is not None
    assert Path(result.receipt_path).is_file()


def test_sync_with_main_dry_run_does_not_require_network_or_confirmation(tmp_path: Path) -> None:
    runner = QueueRunner([])
    result = ExecutorRuntime(tmp_path, runner=runner).invoke(
        "sync-with-main",
        {"branch": "feature/payments", "main_branch": "main", "remote": "origin"},
        dry_run=True,
    )

    assert result.status == "planned"
    assert result.planned_commands == (
        ("git", "checkout", "feature/payments"),
        ("git", "fetch", "origin", "main"),
        ("git", "merge", "--no-edit", "origin/main"),
    )
    assert runner.commands == []


def test_sync_with_main_executes_guarded_sequence(tmp_path: Path) -> None:
    runner = QueueRunner(
        [
            (0, "", ""),
            (0, "", ""),
            (0, "", ""),
            (0, "abc123\n", ""),
        ]
    )
    result = ExecutorRuntime(tmp_path, allow_network=True, runner=runner).invoke(
        "sync-with-main",
        {"main_branch": "main"},
        confirmed=True,
    )

    assert result.status == "succeeded"
    assert result.outputs["commit_hash"] == "abc123"
    assert runner.commands == [
        ("git", "status", "--porcelain"),
        ("git", "fetch", "origin", "main"),
        ("git", "merge", "--no-edit", "origin/main"),
        ("git", "rev-parse", "HEAD"),
    ]


def test_conflict_executor_reports_manual_block_and_resolves_explicit_strategy(
    tmp_path: Path,
) -> None:
    manual_runner = QueueRunner([(0, "src/a.py\n", "")])
    manual = ExecutorRuntime(tmp_path, runner=manual_runner).invoke(
        "resolve-conflicts", {}, confirmed=True
    )
    assert manual.status == "blocked"
    assert manual.outputs["unresolved_files"] == ["src/a.py"]

    resolve_runner = QueueRunner([(0, "src/a.py\n", ""), (0, "", ""), (0, "", "")])
    resolved = ExecutorRuntime(tmp_path, runner=resolve_runner).invoke(
        "resolve-conflicts", {"strategy": "theirs"}, confirmed=True
    )
    assert resolved.status == "succeeded"
    assert resolved.outputs["resolved_files"] == ["src/a.py"]
    assert resolve_runner.commands[-2:] == [
        ("git", "checkout", "--theirs", "--", "src/a.py"),
        ("git", "add", "--", "src/a.py"),
    ]


def test_ci_check_normalizes_required_workflows(tmp_path: Path) -> None:
    runs = [
        {
            "databaseId": 1,
            "workflowName": "tests",
            "status": "completed",
            "conclusion": "success",
            "url": "https://example.test/run/1",
        }
    ]
    runner = QueueRunner([(0, json.dumps(runs), "")])
    result = ExecutorRuntime(tmp_path, allow_network=True, runner=runner).invoke(
        "ci-check",
        {"branch": "feature/payments", "required_workflows": ["tests"]},
    )

    assert result.status == "succeeded"
    assert result.outputs["failed_count"] == 0
    assert result.outputs["missing_workflows"] == []


def test_pr_message_and_finalize_share_deterministic_body(tmp_path: Path) -> None:
    generated = ExecutorRuntime(tmp_path).invoke(
        "generate-pr-message",
        {
            "summary": "Implement payment validation.",
            "issue_number": 42,
            "tests": ["pytest -q"],
        },
    )
    assert generated.status == "succeeded"
    body = str(generated.outputs["body"])
    assert "Implement payment validation." in body
    assert "Closes #42" in body

    runner = QueueRunner(
        [
            (0, "feature/payments\n", ""),
            (0, "", ""),
            (0, "https://example.test/pr/42\n", ""),
        ]
    )
    finalized = ExecutorRuntime(tmp_path, allow_network=True, runner=runner).invoke(
        "finalize-and-pr",
        {"title": "feat: validate payments", "body": body},
        confirmed=True,
    )
    assert finalized.status == "succeeded"
    assert finalized.outputs["pr_url"] == "https://example.test/pr/42"
    assert runner.commands[1] == ("git", "push", "-u", "origin", "feature/payments")


def test_discussion_resolver_and_merge_pr_use_explicit_github_operations(
    tmp_path: Path,
) -> None:
    discussion_runner = QueueRunner([(0, '{"data":{}}', ""), (0, '{"data":{}}', "")])
    discussions = ExecutorRuntime(tmp_path, allow_network=True, runner=discussion_runner).invoke(
        "discussion-resolver",
        {"thread_ids": ["thread-1", "thread-2"]},
        confirmed=True,
    )
    assert discussions.status == "succeeded"
    assert discussions.outputs["resolved_thread_ids"] == ["thread-1", "thread-2"]

    pr = {
        "state": "OPEN",
        "mergeable": "MERGEABLE",
        "reviewDecision": "APPROVED",
        "statusCheckRollup": [{"name": "tests", "conclusion": "SUCCESS"}],
        "url": "https://example.test/pr/7",
    }
    merge_runner = QueueRunner([(0, json.dumps(pr), ""), (0, "merged\n", "")])
    merged = ExecutorRuntime(tmp_path, allow_network=True, runner=merge_runner).invoke(
        "merge-pr",
        {"pr_number": 7, "method": "squash", "delete_branch": True},
        confirmed=True,
    )
    assert merged.status == "succeeded"
    assert merge_runner.commands[-1] == (
        "gh",
        "pr",
        "merge",
        "7",
        "--squash",
        "--delete-branch",
    )


def test_build_and_test_use_detected_python_commands(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    build_runner = QueueRunner([(0, "built\n", "")])
    built = ExecutorRuntime(tmp_path, runner=build_runner).invoke("build", confirmed=True)
    assert built.status == "succeeded"
    assert build_runner.commands[0][-2:] == ("-m", "build")

    test_runner = QueueRunner([(0, "3 passed\n", "")])
    tested = ExecutorRuntime(tmp_path, runner=test_runner).invoke("test")
    assert tested.status == "succeeded"
    assert test_runner.commands[0][-3:] == ("-m", "pytest", "-q")
    assert tested.outputs["output"] == "3 passed\n"


def test_build_rejects_unrelated_binary_and_pr_template_cannot_escape_workspace(
    tmp_path: Path,
) -> None:
    runtime = ExecutorRuntime(tmp_path)
    try:
        runtime.invoke("build", {"command": ["rm", "-rf", "dist"]}, confirmed=True)
    except ValueError as exc:
        assert "not allowed" in str(exc)
    else:
        raise AssertionError("unsafe build binary should be rejected")

    try:
        runtime.invoke("test", {"command": ["python3", "-c", "print('unsafe')"]})
    except ValueError as exc:
        assert "must use -m pytest" in str(exc)
    else:
        raise AssertionError("python -c should not be accepted as a test command")

    try:
        runtime.invoke("generate-pr-message", {"template_path": "../outside.md"})
    except ValueError as exc:
        assert "inside the workspace" in str(exc)
    else:
        raise AssertionError("template outside workspace should be rejected")


def test_merge_blocks_pending_or_missing_required_checks(tmp_path: Path) -> None:
    pr = {
        "state": "OPEN",
        "mergeable": "MERGEABLE",
        "reviewDecision": "APPROVED",
        "statusCheckRollup": [{"name": "tests", "status": "IN_PROGRESS", "conclusion": ""}],
    }
    runner = QueueRunner([(0, json.dumps(pr), "")])
    result = ExecutorRuntime(tmp_path, allow_network=True, runner=runner).invoke(
        "merge-pr",
        {"pr_number": 7, "required_checks": ["tests", "security"]},
        confirmed=True,
    )

    assert result.status == "blocked"
    assert "required checks not successful: tests" in result.errors
    assert "required checks missing: security" in result.errors
    assert len(runner.commands) == 1


def test_cli_lists_and_runs_executor_dry_run(tmp_path: Path) -> None:
    runner = CliRunner()
    listed = runner.invoke(main, ["-C", str(tmp_path), "executors", "list"])
    planned = runner.invoke(
        main,
        [
            "-C",
            str(tmp_path),
            "executors",
            "run",
            "sync-with-main",
            "--input",
            '{"branch":"feature/payments"}',
            "--dry-run",
        ],
    )

    assert listed.exit_code == 0, listed.output
    assert "discussion-resolver" in listed.output
    assert planned.exit_code == 0, planned.output
    assert "status: planned" in planned.output
    assert "git" in planned.output


def test_executor_mapping_redacts_tokens_from_commands_and_outputs(tmp_path: Path) -> None:
    result = ExecutorRuntime(tmp_path).invoke(
        "generate-pr-message",
        {"summary": "token=super-secret"},
    )

    rendered = json.dumps(result.to_mapping())
    assert "super-secret" not in rendered
    assert "[REDACTED]" in rendered
