from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse


_VALIDATION_OUTPUT_PREFIX = "docs/validation/repository-knowledge-part10-local-corpus/"


def run_git(path: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def is_git_workspace(path: Path) -> bool:
    if not path.is_dir():
        return False
    try:
        return run_git(path, "rev-parse", "--is-inside-work-tree") == "true"
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def remote_identity(path: Path) -> str:
    try:
        remote = run_git(path, "remote", "get-url", "origin")
    except subprocess.CalledProcessError:
        return f"local/{path.name}"

    value = remote.strip()
    if value.startswith("git@github.com:"):
        value = value.removeprefix("git@github.com:")
    elif value.startswith("ssh://git@github.com/"):
        value = value.removeprefix("ssh://git@github.com/")
    elif value.startswith(("http://", "https://")):
        parsed = urlparse(value)
        if parsed.hostname == "github.com":
            value = parsed.path.lstrip("/")

    value = value.removesuffix(".git")

    return value or f"local/{path.name}"


def working_files(path: Path) -> list[str]:
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "ls-files",
            "-co",
            "--exclude-standard",
            "-z",
        ],
        check=True,
        capture_output=True,
    )
    return [
        item.decode("utf-8", errors="replace")
        for item in completed.stdout.split(b"\0")
        if item
    ]


def validation_files(files: list[str], *, current_workspace: bool) -> list[str]:
    if not current_workspace:
        return files
    return [item for item in files if not item.startswith(_VALIDATION_OUTPUT_PREFIX)]


def extension_counts(files: list[str]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for raw in files:
        file_path = Path(raw)
        suffix = file_path.suffix.lower()
        key = suffix if suffix else f"<{file_path.name}>"
        counts[key] += 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def candidate_score(
    path: Path,
    current: Path,
    identity: str,
) -> tuple[int, int, int, int, int, str]:
    rendered = str(path).casefold()
    basename = path.name.casefold()
    repo_name = identity.rsplit("/", 1)[-1].casefold()
    return (
        0 if path.resolve() == current.resolve() else 1,
        1 if "benchmark" in rendered else 0,
        1 if ".worktrees" in rendered or "worktree" in rendered else 0,
        0 if basename == repo_name else 1,
        str(path).count("/"),
        str(path),
    )


def purpose_for(identity: str, path: Path) -> tuple[str, str]:
    marker = f"{identity} {path.name}".casefold()
    if "neurotrack" in marker:
        return "neurotrack", "agentsorch-neurotrack"
    return "local-code", "agentsorch-knowledge"


def corpus_role_for(identity: str, path: Path) -> str:
    marker = f"{identity} {path.name}".casefold()
    if "docsneurotrackapp" in marker:
        return "documentation-corpus"
    return "mixed-source"


def yaml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repos-root", type=Path, required=True)
    parser.add_argument("--current-worktree", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()

    root = args.repos_root.resolve()
    current = args.current_worktree.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    candidates = [path for path in root.iterdir() if is_git_workspace(path)]
    if is_git_workspace(current) and current not in candidates:
        candidates.append(current)

    by_identity: dict[str, list[Path]] = {}
    for path in candidates:
        identity = remote_identity(path)
        by_identity.setdefault(identity, []).append(path)

    selected: list[dict[str, object]] = []
    duplicates: list[dict[str, object]] = []

    for identity in sorted(by_identity, key=str.casefold):
        paths = sorted(
            by_identity[identity],
            key=lambda item: candidate_score(item, current, identity),
        )
        chosen = paths[0]
        purpose, collection = purpose_for(identity, chosen)
        corpus_role = corpus_role_for(identity, chosen)

        try:
            branch = run_git(chosen, "branch", "--show-current")
        except subprocess.CalledProcessError:
            branch = ""

        try:
            revision = run_git(chosen, "rev-parse", "HEAD")
        except subprocess.CalledProcessError:
            revision = ""

        try:
            status = run_git(chosen, "status", "--porcelain")
        except subprocess.CalledProcessError:
            status = "<unavailable>"

        current_workspace = chosen.resolve() == current.resolve()
        files = validation_files(
            working_files(chosen),
            current_workspace=current_workspace,
        )

        selected.append(
            {
                "name": chosen.name,
                "repository": identity,
                "workspace": str(chosen),
                "branch": branch,
                "revision": revision,
                "dirty": bool(status),
                "purpose": purpose,
                "collection": collection,
                "corpus_role": corpus_role,
                "validation_output_excluded_from_inventory": current_workspace,
                "working_file_count": len(files),
                "extensions": extension_counts(files),
            }
        )

        for skipped in paths[1:]:
            duplicates.append(
                {
                    "repository": identity,
                    "selected": str(chosen),
                    "skipped": str(skipped),
                    "reason": "duplicate_canonical_repository_identity",
                }
            )

    inventory = {
        "repos_root": str(root),
        "current_worktree": str(current),
        "repository_count": len(selected),
        "repositories": selected,
        "duplicate_workspaces_skipped": duplicates,
    }

    (out / "repository-inventory.json").write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    extension_inventory = {
        str(item["repository"]): item["extensions"] for item in selected
    }
    (out / "source-extension-inventory.json").write_text(
        json.dumps(extension_inventory, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    manifest_lines = [
        "version: 1",
        "max_concurrency: 4",
        "",
        "purposes:",
        "  local-code:",
        "    projection:",
        "      backend: solr",
        "      collection: agentsorch-knowledge",
        "",
        "  neurotrack:",
        "    projection:",
        "      backend: solr",
        "      collection: agentsorch-neurotrack",
        "",
        "repositories:",
    ]

    rebuild_lines = ["repository\tcollection\tworkspace"]

    for item in selected:
        manifest_lines.extend(
            [
                f"  - name: {yaml_string(str(item['name']))}",
                f"    purpose: {item['purpose']}",
                "    source:",
                "      provider: local-workspace",
                f"      path: {yaml_string(str(item['workspace']))}",
            ]
        )
        rebuild_lines.append(
            "\t".join(
                (
                    str(item["repository"]),
                    str(item["collection"]),
                    str(item["workspace"]),
                )
            )
        )

    manifest_text = "\n".join(manifest_lines) + "\n"
    args.manifest.write_text(manifest_text, encoding="utf-8")
    (out / "manifest.runtime.yaml").write_text(manifest_text, encoding="utf-8")
    (out / "rebuild-plan.tsv").write_text(
        "\n".join(rebuild_lines) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
