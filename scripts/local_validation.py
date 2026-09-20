"""Impact-aware local validation for the repository development loop.

The local coder loop is intentionally cheaper than CI. It provides fast,
deterministic feedback from the current diff while GitHub Actions remains the
authoritative full-suite/coverage/integration gate for pull requests.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import ci_test_shards

ROOT = Path(__file__).resolve().parents[1]

CORE_CONTRACT_TESTS = (
    "tests/test_lifecycle_canonical.py",
    "tests/test_lifecycle_slice0.py",
    "tests/test_architecture_contracts.py",
    "tests/test_completed_adrs.py",
)

RECOVERY_SOURCE_FILES = {
    "governance_recovery.py",
    "recovery.py",
}

LIGHTWEIGHT_ROOT_FILES = {
    "AGENTS.md",
    "CODEX_RULES.md",
    "LICENSE",
    "LICENSE.md",
}


def _run_capture(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        check=check,
        capture_output=True,
        text=True,
    )


def _git_lines(args: list[str], *, check: bool = True) -> list[str]:
    result = _run_capture(["git", *args], check=check)
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _resolve_base(base: str) -> str:
    candidates = (base, "origin/main", "main")
    for candidate in dict.fromkeys(candidates):
        result = _run_capture(
            ["git", "rev-parse", "--verify", "--quiet", candidate],
            check=False,
        )
        if result.returncode == 0:
            return candidate
    raise SystemExit(
        f"Unable to resolve validation base {base!r}; fetch origin/main or pass --base."
    )


def _discover_changed_files(base: str) -> tuple[str, ...]:
    resolved_base = _resolve_base(base)
    changed: set[str] = set()
    changed.update(
        _git_lines(
            [
                "diff",
                "--name-only",
                "--diff-filter=ACMRD",
                f"{resolved_base}...HEAD",
            ]
        )
    )
    changed.update(_git_lines(["diff", "--name-only", "--diff-filter=ACMRD"]))
    changed.update(_git_lines(["diff", "--cached", "--name-only", "--diff-filter=ACMRD"]))
    changed.update(_git_lines(["ls-files", "--others", "--exclude-standard"]))
    return tuple(sorted(changed))


def _is_lightweight(path: str) -> bool:
    if path.startswith("docs/"):
        return True
    if path.endswith(".md"):
        return True
    if path in LIGHTWEIGHT_ROOT_FILES:
        return True
    if path.startswith(".serena/"):
        return True
    if path.startswith(".github/ISSUE_TEMPLATE/"):
        return True
    if path == ".github/PULL_REQUEST_TEMPLATE.md":
        return True
    return False


def _changed_python_files(paths: tuple[str, ...], *, assume_exists: bool) -> tuple[str, ...]:
    selected = []
    for path in paths:
        if not path.endswith(".py"):
            continue
        if assume_exists or (ROOT / path).is_file():
            selected.append(path)
    return tuple(selected)


def _changed_test_files(paths: tuple[str, ...], *, assume_exists: bool) -> tuple[str, ...]:
    selected = []
    for path in paths:
        if not path.startswith("tests/") or not path.endswith(".py"):
            continue
        if assume_exists or (ROOT / path).is_file():
            selected.append(path)
    return tuple(selected)


def _production_python_changed(paths: tuple[str, ...]) -> bool:
    return any(path.startswith("src/agentsorch/") and path.endswith(".py") for path in paths)


def _source_shards(paths: tuple[str, ...]) -> tuple[str, ...]:
    shards: set[str] = set()
    for path in paths:
        if not path.startswith("src/agentsorch/") or not path.endswith(".py"):
            continue

        relative = path.removeprefix("src/agentsorch/")
        name = Path(path).name

        if relative.startswith("lifecycle/"):
            if name in RECOVERY_SOURCE_FILES:
                shards.add("lifecycle-recovery")
            elif name == "implementation_validation.py":
                shards.add("lifecycle-golden-implementation")
            elif name == "assessment_evidence.py":
                shards.add("lifecycle-golden-qa-core")
            elif name == "unit_input_compatibility.py":
                shards.add("lifecycle-golden-qa-upstream")
            else:
                shards.add("lifecycle-core")
            continue

        if relative.startswith("context/") or relative == "context_resolution.py":
            shards.add("context-retrieval")
            continue

        if relative.startswith("knowledge/repository/"):
            shards.add("repository")
            continue

        if (
            relative.startswith("knowledge/backends/")
            or relative
            in {
                "knowledge/search.py",
                "knowledge/retrieval.py",
                "knowledge/embedding.py",
                "knowledge/fusion.py",
                "knowledge/qdrant_sparse.py",
                "solr_cli.py",
                "opensearch_cli.py",
                "qdrant_cli.py",
            }
        ):
            shards.add("knowledge-backends")
            continue

        shards.add("core-runtime")
    return tuple(shard for shard in ci_test_shards.SHARDS if shard in shards)


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _pytest_action(
    selectors: tuple[str, ...],
    shards: tuple[str, ...],
    *,
    workers: str | None,
    coverage: bool = False,
    profile: bool = False,
) -> dict[str, Any]:
    return {
        "type": "pytest",
        "selectors": list(selectors),
        "shards": list(shards),
        "workers": workers,
        "coverage": coverage,
        "profile": profile,
    }


def _command(*argv: str) -> dict[str, Any]:
    return {"type": "command", "argv": list(argv)}


def build_plan(
    mode: str,
    changed_files: tuple[str, ...],
    *,
    workers: str,
    assume_exists: bool = False,
) -> dict[str, Any]:
    lightweight_only = bool(changed_files) and all(
        _is_lightweight(path) for path in changed_files
    )
    python_files = _changed_python_files(changed_files, assume_exists=assume_exists)
    changed_tests = _changed_test_files(changed_files, assume_exists=assume_exists)
    production_changed = _production_python_changed(changed_files)
    shards = _source_shards(changed_files)

    actions: list[dict[str, Any]] = [
        _command("git", "diff", "--check"),
        _command(sys.executable, "scripts/verify_repository_guidance.py"),
    ]

    if mode == "profile":
        actions.append(
            _pytest_action(
                (),
                (),
                workers=None,
                profile=True,
            )
        )
    elif mode == "full":
        actions.extend(
            [
                _command("ruff", "check", "src", "tests"),
                _command("mypy", "src/agentsorch"),
                _pytest_action((), (), workers=workers, coverage=True),
                _command(sys.executable, "-m", "build"),
            ]
        )
    elif not lightweight_only:
        if python_files:
            actions.append(_command("ruff", "check", *python_files))

        selectors: list[str] = list(changed_tests)
        if production_changed:
            selectors.extend(CORE_CONTRACT_TESTS)

        if (
            "scripts/local_validation.py" in changed_files
            or "scripts/ci_test_shards.py" in changed_files
        ):
            selectors.append("tests/test_local_validation_harness.py")

        if mode == "pre-push":
            actions.append(_command("ruff", "check", "src", "tests"))
            if production_changed:
                actions.append(_command("mypy", "src/agentsorch"))
            if changed_tests or "scripts/ci_test_shards.py" in changed_files:
                actions.append(_command(sys.executable, "scripts/ci_test_shards.py", "--check"))
            actions.append(
                _pytest_action(
                    tuple(_dedupe(selectors)),
                    shards,
                    workers=workers,
                )
            )
            if production_changed or "pyproject.toml" in changed_files:
                actions.append(_command(sys.executable, "-m", "build"))
        else:
            actions.append(
                _pytest_action(
                    tuple(_dedupe(selectors)),
                    (),
                    workers=None,
                )
            )

    return {
        "mode": mode,
        "changed_files": list(changed_files),
        "lightweight_only": lightweight_only,
        "affected_shards": list(shards),
        "actions": actions,
        "full_validation_authority": "GitHub Actions",
    }


def _expand_pytest_selectors(action: dict[str, Any]) -> list[str]:
    selectors = list(action["selectors"])
    shards = action["shards"]
    if shards:
        items = ci_test_shards._collect_test_items()
        partition = ci_test_shards._partition(items)
        for shard in shards:
            selectors.extend(partition[shard])
    return _dedupe(selectors)


def _action_label(action: dict[str, Any]) -> str:
    if action["type"] == "pytest":
        if action["profile"]:
            return "pytest-profile"
        if action["coverage"]:
            return "pytest-full-coverage"
        shards = action["shards"]
        if shards:
            return "pytest[" + ",".join(shards) + "]"
        return "pytest-focused"

    argv = action["argv"]
    if argv[:3] == ["git", "diff", "--check"]:
        return "git-diff-check"
    if "verify_repository_guidance.py" in argv:
        return "repository-guidance"
    if argv and argv[0] == "ruff":
        return "ruff"
    if argv and argv[0] == "mypy":
        return "mypy"
    if argv[-2:] == ["-m", "build"]:
        return "build"
    return Path(argv[0]).name if argv else "command"


def _print_timing_summary(
    timings: list[tuple[str, float, str]],
    total_seconds: float,
    *,
    mode: str,
) -> None:
    print("\nLocal validation timing summary")
    print(f"  mode: {mode}")
    if not timings:
        print("  no actions executed")
    else:
        width = max(len(label) for label, _, _ in timings)
        for label, seconds, status in timings:
            print(f"  {label:<{width}}  {seconds:8.2f}s  {status}")
    print(f"  {'TOTAL':<{max((len(label) for label, _, _ in timings), default=5)}}  {total_seconds:8.2f}s")


def _run_action(action: dict[str, Any]) -> None:
    if action["type"] == "command":
        argv = action["argv"]
        print(f"+ {shlex.join(argv)}", flush=True)
        subprocess.run(argv, cwd=ROOT, check=True)
        return

    selectors = _expand_pytest_selectors(action)
    argv = [sys.executable, "-m", "pytest"]

    if action["coverage"]:
        argv.extend(
            [
                "--cov=agentsorch",
                "--cov-branch",
                "--cov-report=term-missing",
                "-q",
                "--durations=10",
                "--durations-min=1.0",
            ]
        )
    elif action["profile"]:
        argv.extend(["-q", "--durations=50", "--durations-min=0.5"])
    else:
        argv.extend(["-q", "--durations=10", "--durations-min=1.0"])

    workers = action["workers"]
    if workers and importlib.util.find_spec("xdist") is not None:
        argv.extend(["-n", workers, "--dist=worksteal"])
    elif workers:
        print(
            "pytest-xdist is not installed; running serial. "
            "Reinstall development extras with: python -m pip install -e '.[dev]'"
        )
    argv.extend(selectors)

    if not selectors and not action["coverage"] and not action["profile"]:
        print("No pytest selectors required for this local validation level.")
        return

    print(f"+ {shlex.join(argv)}", flush=True)
    subprocess.run(argv, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run impact-aware local validation without replacing full CI."
    )
    parser.add_argument("mode", choices=("fast", "pre-push", "full", "profile"))
    parser.add_argument("--base", default="origin/main")
    parser.add_argument(
        "--workers",
        default="2",
        help="pytest-xdist workers for pre-push/full (default: 2; use auto if desired)",
    )
    parser.add_argument(
        "--changed-file",
        action="append",
        default=[],
        help="Override git change discovery; repeat for deterministic planning/tests.",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Print the deterministic validation plan as JSON without executing it.",
    )
    args = parser.parse_args()

    if args.changed_file and not args.plan:
        parser.error("--changed-file is test/planning-only and requires --plan")

    changed_files = (
        tuple(sorted(set(args.changed_file)))
        if args.changed_file
        else _discover_changed_files(args.base)
    )
    plan = build_plan(
        args.mode,
        changed_files,
        workers=args.workers,
        assume_exists=args.plan and bool(args.changed_file),
    )

    if args.plan:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    print(
        f"Local validation mode={args.mode} changed_files={len(changed_files)} "
        f"shards={','.join(plan['affected_shards']) or '-'}"
    )

    timings: list[tuple[str, float, str]] = []
    total_started = time.perf_counter()
    for action in plan["actions"]:
        label = _action_label(action)
        started = time.perf_counter()
        try:
            _run_action(action)
        except subprocess.CalledProcessError as exc:
            timings.append((label, time.perf_counter() - started, "FAIL"))
            _print_timing_summary(
                timings,
                time.perf_counter() - total_started,
                mode=args.mode,
            )
            return exc.returncode or 1
        timings.append((label, time.perf_counter() - started, "PASS"))

    _print_timing_summary(
        timings,
        time.perf_counter() - total_started,
        mode=args.mode,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
