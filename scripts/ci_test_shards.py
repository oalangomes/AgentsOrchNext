"""Deterministically partition the pytest suite for parallel CI execution.

The helper derives its input from pytest's own collection output so CI cannot
silently omit a newly collected test. Most shards execute whole test files; the
QA Golden Harness is intentionally partitioned by collected node id so its full
end-to-end contract can run in parallel without weakening coverage.
"""

from __future__ import annotations

import argparse
from collections import Counter
import subprocess
import sys
from pathlib import Path

SHARDS = (
    "lifecycle-core",
    "lifecycle-recovery",
    "lifecycle-golden-implementation",
    "lifecycle-golden-qa-core",
    "lifecycle-golden-qa-routing",
    "lifecycle-golden-qa-upstream",
    "lifecycle-golden-qa-recovery",
    "lifecycle-golden-scoped-mutable",
    "context-retrieval",
    "repository",
    "knowledge-backends",
    "core-runtime",
)

LIFECYCLE_GOLDEN_FILE_SHARDS = {
    "test_implementation_validation_acceptance.py": "lifecycle-golden-implementation",
    "test_scoped_mutable_execution.py": "lifecycle-golden-scoped-mutable",
}

QA_GOLDEN_FILE = Path("tests/test_quality_assessment_acceptance.py")
QA_GOLDEN_TEST_GROUPS = {
    "lifecycle-golden-qa-core": {
        "test_assessment_approval_requires_composite_and_releases_only_delivery",
        "test_current_join_and_historical_qa_admission_have_zero_executor_calls",
        "test_assessment_validations_preserve_states_limitations_and_same_stage_executions",
        "test_schema_correction_stays_in_same_qa_and_third_correction_never_executes",
        "test_broken_required_traceability_prevents_qa_ready_even_with_pass_recommendation",
        "test_affected_scope_contract_is_generic_lossless_and_previous_versions_stay_readable",
    },
    "lifecycle-golden-qa-routing": {
        "test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort",
        "test_invalid_affected_scopes_never_route_or_approve",
        "test_free_text_gap_cannot_create_governed_routing",
        "test_upstream_gap_uses_outcome_gate_and_unscoped_stage_preserving_units",
    },
    "lifecycle-golden-qa-upstream": {
        "test_upstream_revision_preserves_equivalent_unit_and_replaces_changed_unit",
        "test_upstream_changed_behavior_invalidates_units_that_consumed_it",
    },
    "lifecycle-golden-qa-recovery": {
        "test_each_backward_transition_counts_two_uses_across_runs_and_blocks_third",
        "test_replay_reconstructs_assessment_and_history_with_zero_effects",
        "test_assessment_recovery_finishes_governance_without_repeating_execution",
        "test_partial_multi_unit_release_recovers_missing_scope_without_duplicates",
        "test_recovery_uses_accepted_validation_evidence_when_runner_is_now_unavailable",
    },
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


def _collect_test_items() -> tuple[str, ...]:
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

    collected: set[str] = set()
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if "::" not in line:
            continue
        candidate = line.split("::", 1)[0]
        if candidate.endswith(".py"):
            collected.add(line)

    if not collected:
        raise SystemExit("pytest collection returned no test items")
    return tuple(sorted(collected))


def _test_file(node_id: str) -> Path:
    return Path(node_id.split("::", 1)[0])


def _test_name(node_id: str) -> str:
    item = node_id.split("::", 1)[1]
    return item.split("[", 1)[0]


def _classify_qa_item(node_id: str) -> str:
    name = _test_name(node_id)
    matches = [shard for shard, tests in QA_GOLDEN_TEST_GROUPS.items() if name in tests]
    if len(matches) != 1:
        raise SystemExit(f"QA Golden test must map to exactly one shard: {node_id}")
    return matches[0]


def _classify_file(path: Path) -> str:
    name = path.name
    if name in LIFECYCLE_GOLDEN_FILE_SHARDS:
        return LIFECYCLE_GOLDEN_FILE_SHARDS[name]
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


def _partition(items: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    partition: dict[str, list[str]] = {shard: [] for shard in SHARDS}
    files: dict[Path, list[str]] = {}
    for node_id in items:
        files.setdefault(_test_file(node_id), []).append(node_id)

    for path in sorted(files, key=lambda value: value.as_posix()):
        if path == QA_GOLDEN_FILE:
            for node_id in files[path]:
                partition[_classify_qa_item(node_id)].append(node_id)
            continue
        partition[_classify_file(path)].append(path.as_posix())

    return {shard: tuple(selectors) for shard, selectors in partition.items()}


def _expand_selectors(selectors: tuple[str, ...], items: tuple[str, ...]) -> list[str]:
    item_set = set(items)
    expanded: list[str] = []
    for selector in selectors:
        if "::" in selector:
            if selector not in item_set:
                raise SystemExit(f"shard selector is not a collected pytest item: {selector}")
            expanded.append(selector)
            continue
        prefix = selector + "::"
        matches = [item for item in items if item.startswith(prefix)]
        if not matches:
            raise SystemExit(f"shard file selector has no collected pytest items: {selector}")
        expanded.extend(matches)
    return expanded


def _check(partition: dict[str, tuple[str, ...]], items: tuple[str, ...]) -> None:
    assigned: list[str] = []
    for shard in SHARDS:
        assigned.extend(_expand_selectors(partition[shard], items))

    counts = Counter(assigned)
    duplicates = sorted(item for item, count in counts.items() if count != 1)
    missing = sorted(set(items) - set(assigned))
    unexpected = sorted(set(assigned) - set(items))
    if duplicates or missing or unexpected or len(assigned) != len(items):
        details = []
        if duplicates:
            details.append(f"duplicates={duplicates[:5]}")
        if missing:
            details.append(f"missing={missing[:5]}")
        if unexpected:
            details.append(f"unexpected={unexpected[:5]}")
        raise SystemExit(
            "test shard partition is not an exact cover of pytest collection: "
            + "; ".join(details)
        )

    empty = [shard for shard in SHARDS if not partition[shard]]
    if empty:
        raise SystemExit(f"test shard partition contains empty shards: {', '.join(empty)}")

    for filename, expected_shard in LIFECYCLE_GOLDEN_FILE_SHARDS.items():
        if partition[expected_shard] != (f"tests/{filename}",):
            raise SystemExit(
                f"{expected_shard} must contain exactly the Golden Harness file tests/{filename}"
            )

    qa_items = tuple(item for item in items if _test_file(item) == QA_GOLDEN_FILE)
    actual_qa_names = {_test_name(item) for item in qa_items}
    declared_qa_names = set().union(*QA_GOLDEN_TEST_GROUPS.values())
    if actual_qa_names != declared_qa_names:
        missing_names = sorted(actual_qa_names - declared_qa_names)
        stale_names = sorted(declared_qa_names - actual_qa_names)
        raise SystemExit(
            "QA Golden shard declarations do not match collected test functions: "
            f"unclassified={missing_names}; stale={stale_names}"
        )

    print(f"Collected {len(items)} pytest items; exact shard cover verified.")
    for shard in SHARDS:
        expanded = _expand_selectors(partition[shard], items)
        print(
            f"  {shard}: {len(partition[shard])} selectors, "
            f"{len(expanded)} pytest items"
        )
    print(f"  QA Golden exact cover: {len(qa_items)} pytest items")


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--shard", choices=SHARDS)
    args = parser.parse_args()

    items = _collect_test_items()
    partition = _partition(items)

    if args.check:
        _check(partition, items)
        return 0

    assert args.shard is not None
    for selector in partition[args.shard]:
        print(selector)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
