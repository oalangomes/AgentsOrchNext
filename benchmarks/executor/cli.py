"""Command-line entry point for governed benchmark validation and execution."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from .core import BenchmarkManifestError, build_plan, execute_manifest, load_manifest


def _repository_sha(value: str | None) -> str:
    sha = value or os.environ.get("GITHUB_SHA", "")
    if not sha:
        raise BenchmarkManifestError("repository SHA is required")
    return sha


def main() -> int:
    parser = argparse.ArgumentParser(description="Governed benchmark executor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--manifest", type=Path, required=True)
    validate.add_argument("--repository-sha")

    run = subparsers.add_parser("run")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--repository-sha")
    run.add_argument("--evidence-dir", type=Path, required=True)
    run.add_argument("--python", default=sys.executable)

    args = parser.parse_args()
    try:
        payload = load_manifest(args.manifest.resolve())
        repository_sha = _repository_sha(args.repository_sha)
        if args.command == "validate":
            output = build_plan(payload, repository_sha)
            print(json.dumps(output, indent=2, sort_keys=True))
            return 0

        evidence = execute_manifest(
            payload,
            repository_sha=repository_sha,
            evidence_root=args.evidence_dir.resolve(),
            python_executable=args.python,
        )
        print(json.dumps(evidence, indent=2, sort_keys=True))
        return 0 if evidence["status"] == "success" else 1
    except BenchmarkManifestError as exc:
        print(f"benchmark executor error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
