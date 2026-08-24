from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse


CURRENT_WORKTREE = "CURRENT_WORKTREE"
LOCAL_REUSED = "LOCAL_REUSED"
TEMP_CLONE = "TEMP_CLONE"
EMPTY_NO_CORPUS = "EMPTY_NO_CORPUS"
MATERIALIZATION_FAILED = "MATERIALIZATION_FAILED"


def run_git(path: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def is_git_workspace(path: Path) -> bool:
    if not path.is_dir():
        return False
    try:
        result = run_git(path, "rev-parse", "--is-inside-work-tree")
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def normalize_remote(value: str, *, fallback: str) -> str:
    rendered = value.strip()
    if rendered.startswith("git@github.com:"):
        rendered = rendered.removeprefix("git@github.com:")
    elif rendered.startswith("ssh://git@github.com/"):
        rendered = rendered.removeprefix("ssh://git@github.com/")
    elif rendered.startswith(("http://", "https://")):
        parsed = urlparse(rendered)
        if parsed.hostname == "github.com":
            rendered = parsed.path.lstrip("/")
    rendered = rendered.removesuffix(".git")
    return rendered or fallback


def remote_identity(path: Path) -> str:
    try:
        result = run_git(path, "remote", "get-url", "origin")
    except (OSError, subprocess.TimeoutExpired):
        return f"local/{path.name}"
    if result.returncode != 0:
        return f"local/{path.name}"
    return normalize_remote(result.stdout, fallback=f"local/{path.name}")


def git_value(path: Path, *args: str) -> str:
    try:
        result = run_git(path, *args)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def local_workspaces(root: Path) -> dict[str, list[Path]]:
    by_identity: dict[str, list[Path]] = {}
    if not root.is_dir():
        return by_identity
    for path in root.iterdir():
        if not is_git_workspace(path):
            continue
        by_identity.setdefault(remote_identity(path), []).append(path)
    return by_identity


def resolve_remote_head(clone_url: str, default_branch: str) -> tuple[str | None, str | None]:
    try:
        result = subprocess.run(
            ["git", "ls-remote", clone_url, f"refs/heads/{default_branch}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"git ls-remote failed: {type(exc).__name__}"
    if result.returncode != 0:
        detail = result.stderr.strip().replace("\n", " ")[:1000]
        return None, f"git ls-remote exited {result.returncode}: {detail}"
    line = next((item for item in result.stdout.splitlines() if item.strip()), "")
    if not line:
        return "", None
    revision = line.split()[0]
    if not re.fullmatch(r"[0-9a-fA-F]{40}", revision):
        return None, "git ls-remote returned an invalid revision"
    return revision.lower(), None


def clean_matching_local(paths: list[Path], revision: str) -> Path | None:
    for path in sorted(paths, key=lambda item: (len(item.parts), str(item))):
        head = git_value(path, "rev-parse", "HEAD")
        status = git_value(path, "status", "--porcelain")
        if head == revision and not status:
            return path
    return None


def safe_directory_name(repository: str) -> str:
    rendered = repository.replace("/", "__")
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", rendered)


def materialize_revision(
    *,
    clone_url: str,
    revision: str,
    destination: Path,
) -> str | None:
    destination.mkdir(parents=True, exist_ok=False)
    commands = (
        ["git", "init", "-q", str(destination)],
        ["git", "-C", str(destination), "remote", "add", "origin", clone_url],
        [
            "git",
            "-C",
            str(destination),
            "fetch",
            "--depth",
            "1",
            "--no-tags",
            "origin",
            revision,
        ],
        ["git", "-C", str(destination), "checkout", "--detach", "FETCH_HEAD"],
    )
    for command in commands:
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            shutil.rmtree(destination, ignore_errors=True)
            return f"{command[1]} failed: {type(exc).__name__}"
        if result.returncode != 0:
            detail = result.stderr.strip().replace("\n", " ")[:1000]
            shutil.rmtree(destination, ignore_errors=True)
            return f"{command[1]} exited {result.returncode}: {detail}"
    observed = git_value(destination, "rev-parse", "HEAD")
    if observed != revision:
        shutil.rmtree(destination, ignore_errors=True)
        return f"materialized revision mismatch: expected {revision}, got {observed}"
    return None


def load_catalog(path: Path) -> list[dict[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("version") != 1:
        raise ValueError("repository corpus catalog version must be 1")
    repositories = payload.get("repositories")
    if not isinstance(repositories, list):
        raise ValueError("repository corpus catalog repositories must be a list")
    expected = int(payload.get("expected_repository_count") or 0)
    if expected and len(repositories) != expected:
        raise ValueError(
            f"repository corpus catalog expected {expected} repositories, got {len(repositories)}"
        )

    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in repositories:
        if not isinstance(raw, dict):
            raise ValueError("repository corpus catalog entry must be an object")
        repository = str(raw.get("repository") or "").strip()
        clone_url = str(raw.get("clone_url") or "").strip()
        default_branch = str(raw.get("default_branch") or "").strip()
        if not repository or not clone_url or not default_branch:
            raise ValueError(
                "repository corpus catalog entries require repository/clone_url/default_branch"
            )
        if repository in seen:
            raise ValueError(f"duplicate repository corpus entry: {repository}")
        seen.add(repository)
        normalized.append(
            {
                "repository": repository,
                "clone_url": clone_url,
                "default_branch": default_branch,
            }
        )
    return normalized


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--repos-root", type=Path, required=True)
    parser.add_argument("--current-worktree", type=Path, required=True)
    parser.add_argument("--runtime-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    catalog = load_catalog(args.catalog.resolve())
    repos_root = args.repos_root.expanduser().resolve()
    current = args.current_worktree.resolve()
    runtime_root = args.runtime_root.resolve()
    out = args.out.resolve()
    runtime_root.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    local = local_workspaces(repos_root)
    current_identity = remote_identity(current)
    if is_git_workspace(current):
        local.setdefault(current_identity, []).append(current)

    records: list[dict[str, object]] = []
    lock_records: list[dict[str, object]] = []

    for entry in catalog:
        repository = entry["repository"]
        clone_url = entry["clone_url"]
        default_branch = entry["default_branch"]
        remote_revision, remote_error = resolve_remote_head(clone_url, default_branch)

        record: dict[str, object] = {
            "repository": repository,
            "clone_url": clone_url,
            "default_branch": default_branch,
            "remote_revision": remote_revision,
            "workspace": None,
            "revision": None,
            "branch": None,
            "materialization_state": MATERIALIZATION_FAILED,
            "error": remote_error,
        }

        if repository == current_identity and is_git_workspace(current):
            revision = git_value(current, "rev-parse", "HEAD")
            branch = git_value(current, "branch", "--show-current")
            record.update(
                {
                    "workspace": str(current),
                    "revision": revision,
                    "branch": branch,
                    "materialization_state": CURRENT_WORKTREE,
                    "error": None,
                }
            )
        elif remote_error is not None:
            pass
        elif remote_revision == "":
            record.update(
                {
                    "materialization_state": EMPTY_NO_CORPUS,
                    "error": None,
                }
            )
        elif remote_revision is not None:
            reusable = clean_matching_local(local.get(repository, []), remote_revision)
            destination = runtime_root / safe_directory_name(repository)
            if reusable is not None:
                destination.symlink_to(reusable.resolve(), target_is_directory=True)
                record.update(
                    {
                        "workspace": str(destination),
                        "revision": remote_revision,
                        "branch": default_branch,
                        "materialization_state": LOCAL_REUSED,
                        "error": None,
                    }
                )
            else:
                error = materialize_revision(
                    clone_url=clone_url,
                    revision=remote_revision,
                    destination=destination,
                )
                if error is None:
                    record.update(
                        {
                            "workspace": str(destination),
                            "revision": remote_revision,
                            "branch": default_branch,
                            "materialization_state": TEMP_CLONE,
                            "error": None,
                        }
                    )
                else:
                    record["error"] = error

        records.append(record)
        lock_records.append(
            {
                "repository": repository,
                "default_branch": default_branch,
                "remote_revision": remote_revision,
                "validated_revision": record["revision"],
                "materialization_state": record["materialization_state"],
            }
        )

    counts = Counter(str(item["materialization_state"]) for item in records)
    payload = {
        "catalog_repository_count": len(catalog),
        "current_worktree_repository": current_identity,
        "states": dict(sorted(counts.items())),
        "repositories": records,
    }
    (out / "repository-materialization.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "repository-corpus-lock.json").write_text(
        json.dumps(
            {
                "version": 1,
                "repository_count": len(lock_records),
                "repositories": lock_records,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
