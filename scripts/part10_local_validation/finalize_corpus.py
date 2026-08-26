from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, cast


CURRENT_RUN_VALIDATED = "CURRENT_RUN_VALIDATED"
CURRENT_RUN_INVALID_SNAPSHOT = "CURRENT_RUN_INVALID_SNAPSHOT"
REBUILD_FAILED_STALE_SNAPSHOT = "REBUILD_FAILED_STALE_SNAPSHOT"
REBUILD_FAILED_NO_SNAPSHOT = "REBUILD_FAILED_NO_SNAPSHOT"
EXPECTED_SAFETY_REJECTION = "EXPECTED_SAFETY_REJECTION"
EMPTY_NO_CORPUS = "EMPTY_NO_CORPUS"
MATERIALIZATION_FAILED = "MATERIALIZATION_FAILED"

MATERIALIZED_STATES = {"CURRENT_WORKTREE", "LOCAL_REUSED", "TEMP_CLONE"}


def collection_for(repository: str) -> str:
    return (
        "agentsorch-neurotrack"
        if "neurotrack" in repository.casefold()
        else "agentsorch-knowledge"
    )


def corpus_role_for(repository: str) -> str:
    return (
        "documentation-corpus"
        if "docsneurotrackapp" in repository.casefold()
        else "mixed-source"
    )


def empty_distribution() -> dict[str, int | float]:
    return {
        "source_paths": 0,
        "documents": 0,
        "average_documents_per_source_path": 0.0,
        "p95_documents_per_source_path": 0,
        "max_documents_per_source_path": 0,
    }


def empty_summary(repository: str, state: str, materialization_state: str) -> dict[str, Any]:
    return {
        "collection": collection_for(repository),
        "corpus_role": corpus_role_for(repository),
        "materialization_state": materialization_state,
        "validation_state": state,
        "rebuild_exit_code": None,
        "documents": 0,
        "stale_snapshot_documents": 0,
        "stale_snapshot_fingerprint": None,
        "unique_paths": 0,
        "documents_per_source_path": empty_distribution(),
        "documents_per_source_path_by_knowledge_type": {},
        "languages": {},
        "knowledge_types": {},
        "technical_roles": {},
        "symbol_types": {},
        "symbol_documents": 0,
        "symbols": 0,
        "imports": 0,
        "exports": 0,
        "references": 0,
        "calls": 0,
        "routes": 0,
        "events_produced": 0,
        "events_consumed": 0,
        "metadata_keys": {},
        "source_extensions": {},
        "indexed_path_extensions": {},
        "violations": {},
    }


def safe_log_name(repository: str) -> str:
    return repository.replace("/", "_").replace(":", "_").replace("@", "_").replace(" ", "_")


def safety_rejection(log_path: Path) -> dict[str, Any] | None:
    if not log_path.is_file():
        return None
    text = log_path.read_text(encoding="utf-8", errors="replace")
    if "unsafe_snapshot" not in text or "metadata=" not in text:
        return None
    _, _, raw_metadata = text.partition("metadata=")
    raw_metadata = raw_metadata.strip().splitlines()[0]
    try:
        metadata = json.loads(raw_metadata)
    except json.JSONDecodeError:
        return None
    if not isinstance(metadata, dict):
        return None
    blockers = metadata.get("blockers")
    if not isinstance(blockers, list) or not blockers:
        return None
    if metadata.get("removal_detection_complete") is not False:
        return None
    traversal = metadata.get("scan_traversal_complete")
    if traversal not in {None, False}:
        return None
    return {
        "blockers": [str(item) for item in blockers],
        "removal_detection_complete": False,
        "scan_traversal_complete": traversal,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--materialization", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    materialization = json.loads(args.materialization.read_text(encoding="utf-8"))
    out = args.out.resolve()

    summaries = cast(
        dict[str, dict[str, Any]],
        json.loads((out / "corpus-summary.json").read_text(encoding="utf-8")),
    )
    quality = cast(
        dict[str, Any],
        json.loads((out / "quality-findings.json").read_text(encoding="utf-8")),
    )
    snapshots = cast(
        dict[str, dict[str, Any]],
        json.loads((out / "snapshots.json").read_text(encoding="utf-8")),
    )

    materialized_by_repo = {
        str(item["repository"]): cast(dict[str, Any], item)
        for item in materialization["repositories"]
    }
    catalog_repositories = [
        str(item["repository"])
        for item in catalog["repositories"]
    ]

    expected_safety: list[dict[str, Any]] = []
    materialization_failures: list[dict[str, Any]] = []
    empty_repositories: list[dict[str, Any]] = []

    for repository in catalog_repositories:
        materialized = materialized_by_repo[repository]
        materialization_state = str(materialized["materialization_state"])
        summary = summaries.get(repository)

        if summary is None:
            if materialization_state == EMPTY_NO_CORPUS:
                summary = empty_summary(repository, EMPTY_NO_CORPUS, materialization_state)
                empty_repositories.append(
                    {
                        "repository": repository,
                        "default_branch": materialized.get("default_branch"),
                    }
                )
            else:
                summary = empty_summary(repository, MATERIALIZATION_FAILED, materialization_state)
                materialization_failures.append(
                    {
                        "repository": repository,
                        "default_branch": materialized.get("default_branch"),
                        "error": materialized.get("error"),
                    }
                )
            summaries[repository] = summary
            snapshots.setdefault(
                repository,
                {
                    "collection": collection_for(repository),
                    "corpus_role": corpus_role_for(repository),
                    "validation_state": summary["validation_state"],
                    "rebuild_exit_code": None,
                    "snapshot": None,
                },
            )
            continue

        summary["materialization_state"] = materialization_state
        state = str(summary.get("validation_state") or "")
        if state not in {REBUILD_FAILED_STALE_SNAPSHOT, REBUILD_FAILED_NO_SNAPSHOT}:
            continue

        log_path = out / "logs" / "rebuild" / f"{safe_log_name(repository)}.json"
        safety = safety_rejection(log_path)
        if safety is None:
            continue

        summary["validation_state"] = EXPECTED_SAFETY_REJECTION
        snapshots[repository]["validation_state"] = EXPECTED_SAFETY_REJECTION
        expected_safety.append(
            {
                "repository": repository,
                "collection": summary["collection"],
                "validation_state": EXPECTED_SAFETY_REJECTION,
                "log": str(log_path.relative_to(out)),
                **safety,
            }
        )

    expected_safety_repositories = {str(item["repository"]) for item in expected_safety}
    rebuild_failures = [
        item
        for item in cast(list[dict[str, Any]], quality.get("rebuild_failures") or [])
        if str(item.get("repository")) not in expected_safety_repositories
    ]

    coverage_observations = cast(
        list[dict[str, Any]], quality.get("coverage_observations") or []
    )
    for observation in coverage_observations:
        repository = str(observation.get("repository") or "")
        if repository in expected_safety_repositories:
            observation["validation_state"] = EXPECTED_SAFETY_REJECTION
            observation["observation"] = "coverage_not_evaluated_expected_safety_rejection"

    for failure in materialization_failures:
        coverage_observations.append(
            {
                "repository": failure["repository"],
                "observation": "coverage_not_evaluated_materialization_failed",
                "validation_state": MATERIALIZATION_FAILED,
            }
        )

    validated = {
        repository: value
        for repository, value in summaries.items()
        if value["validation_state"] == CURRENT_RUN_VALIDATED
    }
    invalid_snapshots = [
        repository
        for repository, value in summaries.items()
        if value["validation_state"] == CURRENT_RUN_INVALID_SNAPSHOT
    ]
    objective_findings = cast(list[dict[str, Any]], quality.get("objective_findings") or [])
    materialized_count = sum(
        1
        for item in materialization["repositories"]
        if str(item["materialization_state"]) in MATERIALIZED_STATES
    )

    quality.update(
        {
            "rebuild_failures": rebuild_failures,
            "coverage_observations": coverage_observations,
            "expected_safety_rejections": expected_safety,
            "materialization_failures": materialization_failures,
            "empty_repositories": empty_repositories,
            "repository_catalog_count": len(catalog_repositories),
            "materialized_repository_count": materialized_count,
            "empty_repository_count": len(empty_repositories),
            "materialization_failure_count": len(materialization_failures),
            "expected_safety_rejection_count": len(expected_safety),
            "rebuild_failure_count": len(rebuild_failures),
            "unexpected_rebuild_failure_count": len(rebuild_failures),
            "current_validated_repository_count": len(validated),
            "current_invalid_snapshot_count": len(invalid_snapshots),
            "final_gate_ready": (
                not objective_findings
                and not rebuild_failures
                and not materialization_failures
                and not invalid_snapshots
            ),
        }
    )

    total_docs = sum(int(value["documents"]) for value in validated.values())
    stale_docs = sum(
        int(value.get("stale_snapshot_documents") or 0)
        for value in summaries.values()
        if value["validation_state"] != CURRENT_RUN_VALIDATED
    )
    total_objective_violations = sum(
        sum(int(count) for count in value["violations"].values())
        for value in validated.values()
    )
    totals_by_collection: Counter[str] = Counter()
    for value in validated.values():
        totals_by_collection[str(value["collection"])] += int(value["documents"])

    lines = [
        "# Repository Knowledge Part 10 — Full corpus validation",
        "",
        f"- repositories in GitHub corpus catalog: {len(catalog_repositories)}",
        f"- repositories materialized for end-to-end validation: {materialized_count}",
        f"- current-run validated repositories: {len(validated)}",
        f"- expected safety rejections: {len(expected_safety)}",
        f"- empty/no-corpus repositories: {len(empty_repositories)}",
        f"- materialization failures: {len(materialization_failures)}",
        f"- unexpected rebuild failures: {len(rebuild_failures)}",
        f"- current-run invalid snapshots: {len(invalid_snapshots)}",
        f"- current-run validated knowledge documents: {total_docs}",
        f"- stale snapshot documents excluded from current totals: {stale_docs}",
        f"- representative samples from current-run corpus: {quality.get('sample_count', 0)}",
        f"- objective violation occurrences in current-run corpus: {total_objective_violations}",
        f"- final gate ready: {str(bool(quality['final_gate_ready'])).lower()}",
        f"- current documents by collection: {dict(totals_by_collection)}",
        "",
        "## Repository summary",
        "",
        "| Repository | Materialization | Corpus role | Validation state | Docs | Stale excluded | Paths | Docs/path avg | Knowledge types |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]

    for repository in sorted(summaries, key=str.casefold):
        value = summaries[repository]
        distribution = cast(dict[str, Any], value["documents_per_source_path"])
        lines.append(
            "| "
            + " | ".join(
                (
                    repository,
                    str(value.get("materialization_state") or "unknown"),
                    str(value["corpus_role"]),
                    str(value["validation_state"]),
                    str(value["documents"]),
                    str(value.get("stale_snapshot_documents") or 0),
                    str(value["unique_paths"]),
                    str(distribution["average_documents_per_source_path"]),
                    json.dumps(value["knowledge_types"], ensure_ascii=False),
                )
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "The GitHub corpus catalog is the authority for repository cardinality. Each run",
            "resolves the configured default branch to an exact remote SHA and stores that",
            "resolution in `repository-corpus-lock.json`. Clean local clones are reused only",
            "when their HEAD matches the resolved SHA; otherwise an isolated temporary checkout",
            "is materialized under `/tmp`. AgentsOrchNext itself intentionally uses the current",
            "worktree revision under test.",
            "",
            "`CURRENT_RUN_VALIDATED` requires a successful forced rebuild plus a matching ready",
            "snapshot. `EXPECTED_SAFETY_REJECTION` is a passing safety observation only when the",
            "rebuild reports typed `unsafe_snapshot` metadata with incomplete removal detection.",
            "`EMPTY_NO_CORPUS` means the remote default branch has no commit and is not a rebuild",
            "failure. Materialization and unexpected rebuild failures remain blocking.",
            "",
            "Only current-run validated repositories contribute documents and representative",
            "samples. Stale snapshots are never counted as evidence for the current branch.",
            "",
        ]
    )

    (out / "corpus-summary.json").write_text(
        json.dumps(summaries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "quality-findings.json").write_text(
        json.dumps(quality, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "snapshots.json").write_text(
        json.dumps(snapshots, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "validation-report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
