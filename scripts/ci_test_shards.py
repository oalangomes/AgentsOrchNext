"""Deterministically partition the pytest suite for parallel CI execution.

The helper derives its input from pytest's own collection output so CI cannot
silently omit a newly collected test file. Every collected file is assigned to
exactly one semantic shard, with unmatched tests falling back to core-runtime.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SHARDS = (
    "lifecycle-core",
    "lifecycle-recovery",
    "lifecycle-golden-implementation",
    "lifecycle-golden-qa",
    "lifecycle-golden-scoped-mutable",
    "context-retrieval",
    "repository",
    "knowledge-backends",
    "core-runtime",
)

LIFECYCLE_GOLDEN_SHARDS = {
    "test_implementation_validation_acceptance.py": "lifecycle-golden-implementation",
    "test_quality_assessment_acceptance.py": "lifecycle-golden-qa",
    "test_scoped_mutable_execution.py": "lifecycle-golden-scoped-mutable",
}

LIFECYCLE_RECOVERY_FILES = {
    "test_execution_attempt_lease_fencing.py",
    "test_governed_post_execution_recovery.py",
    "test_resumable_governance_boundaries.py",
    "test_resumable_post_execution_governance.py",
    "test_resumable_selective_correction_governance.py",
    "test_unit_set_and_transition_recovery.py",
}

LIFECYCLE_CORE_FILES = {
    "test_governed_state.py",
    "test_technical_discovery_scoped_design.py",
}

LIFECYCLE_RECOVERY_TOKENS = (
    "recovery",
    "replay",
    "resumable",
    "fencing",
)

CONTEXT_PREFIXES = (
    "test_context",
    "test_issue03_",
    "test_projection_",
    "test_query_",
    "test_retrieval_",
)

KNOWLEDGE_PREFIXES = (
    "test_local_semantic",
    "test_opensearch",
    "test_qdrant_",
    "test_solr",
)

KNOWLEDGE_FILES = {
    "test_benchmark_006.py",
    "test_corpus_validation_harness.py",
    "test_evidence_coverage_p1.py",
    "test_knowledge_search.py",
    "test_structural_evidence_contracts.py",
}


def _collect_test_files() -> tuple[Path, ...]:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)

    collected: set[Path] = set()
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if "::" not in line:
            continue
        candidate = line.split("::", 1)[0]
        if candidate.endswith(".py"):
            collected.add(Path(candidate))

    if not collected:
        raise SystemExit("pytest collection returned no test files")
    return tuple(sorted(collected, key=lambda path: path.as_posix()))


def _classify(path: Path) -> str:
    name = path.name
    if name in LIFECYCLE_GOLDEN_SHARDS:
        return LIFECYCLE_GOLDEN_SHARDS[name]
    if name in LIFECYCLE_RECOVERY_FILES:
        return "lifecycle-recovery"
    if name.startswith("test_lifecycle_"):
        if any(token in name for token in LIFECYCLE_RECOVERY_TOKENS):
            return "lifecycle-recovery"
        return "lifecycle-core"
    if name in LIFECYCLE_CORE_FILES:
        return "lifecycle-core"
    if name.startswith(CONTEXT_PREFIXES):
        return "context-retrieval"
    if name.startswith("test_repository_"):
        return "repository"
    if name.startswith(KNOWLEDGE_PREFIXES) or name in KNOWLEDGE_FILES:
        return "knowledge-backends"
    return "core-runtime"


def _partition(files: tuple[Path, ...]) -> dict[str, tuple[Path, ...]]:
    partition: dict[str, list[Path]] = {shard: [] for shard in SHARDS}
    for path in files:
        partition[_classify(path)].append(path)
    return {shard: tuple(paths) for shard, paths in partition.items()}


def _check(partition: dict[str, tuple[Path, ...]], files: tuple[Path, ...]) -> None:
    assigned = [path for shard in SHARDS for path in partition[shard]]
    if len(assigned) != len(files) or set(assigned) != set(files):
        raise SystemExit("test shard partition is not an exact cover of pytest collection")

    empty = [shard for shard in SHARDS if not partition[shard]]
    if empty:
        raise SystemExit(f"test shard partition contains empty shards: {', '.join(empty)}")

    for filename, expected_shard in LIFECYCLE_GOLDEN_SHARDS.items():
        golden_names = {path.name for path in partition[expected_shard]}
        if filename not in golden_names:
            raise SystemExit(
                f"{expected_shard} is missing required acceptance harness: {filename}"
            )
        if len(partition[expected_shard]) != 1:
            raise SystemExit(
                f"{expected_shard} must contain exactly one Golden Harness file"
            )

    print(f"Collected {len(files)} test files; exact shard cover verified.")
    for shard in SHARDS:
        print(f"  {shard}: {len(partition[shard])} files")


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--shard", choices=SHARDS)
    args = parser.parse_args()

    files = _collect_test_files()
    partition = _partition(files)

    if args.check:
        _check(partition, files)
        return 0

    assert args.shard is not None
    for path in partition[args.shard]:
        print(path.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
