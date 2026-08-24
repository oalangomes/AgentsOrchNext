from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, cast


CURRENT_RUN_VALIDATED = "CURRENT_RUN_VALIDATED"
_ATTENTION_SKIP_REASONS = {
    "changed_or_oversized",
    "invalid_path",
    "io_error",
    "max_files",
    "max_total_bytes",
    "unsafe_path_or_symlink",
}
_SPECIAL_BASENAME_SOURCE_KINDS = {"Dockerfile", "Makefile"}


def _counts(value: object) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): int(count)
        for key, count in value.items()
        if isinstance(count, int) and not isinstance(count, bool) and count > 0
    }


def _normalize_indexed_source_kinds(
    indexed_path_extensions: dict[str, int],
) -> dict[str, int]:
    """Align persisted-path buckets with ``safe_scan.source_kind`` semantics.

    ``capture_solr`` historically represented extensionless indexed paths with
    their basename wrapped in angle brackets (for example ``<Dockerfile>`` and
    ``<.gitignore>``).  Safe-scan coverage uses the literal basename for dotfiles,
    Dockerfile and Makefile, and ``<no-extension>`` for every other extensionless
    path.  Normalize only the diagnostic representation; persisted knowledge is
    unchanged.
    """

    normalized: dict[str, int] = {}
    for raw_kind, count in indexed_path_extensions.items():
        kind = raw_kind
        if raw_kind.startswith("<") and raw_kind.endswith(">"):
            basename = raw_kind[1:-1]
            if basename.startswith(".") or basename in _SPECIAL_BASENAME_SOURCE_KINDS:
                kind = basename
            else:
                kind = "<no-extension>"
        normalized[kind] = normalized.get(kind, 0) + count
    return normalized


def _read_without_indexed_paths(
    read_by_source_kind: dict[str, int],
    indexed_by_source_kind: dict[str, int],
) -> dict[str, int]:
    return {
        kind: read_count - indexed_by_source_kind.get(kind, 0)
        for kind, read_count in read_by_source_kind.items()
        if read_count - indexed_by_source_kind.get(kind, 0) > 0
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-scan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    out = args.out.resolve()
    source_scan = cast(
        dict[str, Any],
        json.loads(args.source_scan.read_text(encoding="utf-8")),
    )
    summaries = cast(
        dict[str, dict[str, Any]],
        json.loads((out / "corpus-summary.json").read_text(encoding="utf-8")),
    )
    quality = cast(
        dict[str, Any],
        json.loads((out / "quality-findings.json").read_text(encoding="utf-8")),
    )

    observations: list[dict[str, Any]] = []
    repositories = cast(
        dict[str, dict[str, Any]],
        source_scan.get("repositories") or {},
    )

    for repository in sorted(repositories, key=str.casefold):
        scan = repositories[repository]
        coverage = cast(dict[str, Any], scan.get("coverage") or {})
        skipped_by_reason = cast(
            dict[str, Any],
            coverage.get("skipped_by_reason_and_source_kind") or {},
        )
        summary = summaries.get(repository, {})
        validation_state = str(summary.get("validation_state") or "unknown")

        not_included = _counts(skipped_by_reason.get("not_included"))
        if not_included:
            observations.append(
                {
                    "repository": repository,
                    "observation": "source_kinds_not_included",
                    "validation_state": validation_state,
                    "source_kinds": not_included,
                }
            )

        if validation_state == CURRENT_RUN_VALIDATED:
            read_by_source_kind = _counts(coverage.get("read_by_source_kind"))
            indexed_path_extensions = _counts(summary.get("indexed_path_extensions"))
            indexed_by_source_kind = _normalize_indexed_source_kinds(
                indexed_path_extensions
            )
            read_without_indexed = _read_without_indexed_paths(
                read_by_source_kind,
                indexed_by_source_kind,
            )
            if read_without_indexed:
                observations.append(
                    {
                        "repository": repository,
                        "observation": "read_sources_without_indexed_paths",
                        "validation_state": validation_state,
                        "source_kinds": read_without_indexed,
                    }
                )

        unvisited = _counts(coverage.get("unvisited_by_source_kind"))
        if unvisited:
            observations.append(
                {
                    "repository": repository,
                    "observation": "source_kinds_unvisited",
                    "validation_state": validation_state,
                    "source_kinds": unvisited,
                    "truncation_reasons": list(scan.get("truncation_reasons") or []),
                }
            )

        skipped = _counts(scan.get("skipped"))
        attention_skips = {
            reason: count
            for reason, count in skipped.items()
            if reason in _ATTENTION_SKIP_REASONS
        }
        if attention_skips:
            observations.append(
                {
                    "repository": repository,
                    "observation": "incomplete_or_unsafe_source_observation",
                    "validation_state": validation_state,
                    "skip_reasons": attention_skips,
                    "scan_truncated": bool(scan.get("truncated")),
                }
            )

    for failure in cast(list[dict[str, Any]], quality.get("materialization_failures") or []):
        observations.append(
            {
                "repository": str(failure.get("repository") or ""),
                "observation": "coverage_not_evaluated_materialization_failed",
                "validation_state": "MATERIALIZATION_FAILED",
            }
        )

    observations.sort(
        key=lambda item: (
            str(item.get("repository") or "").casefold(),
            str(item.get("observation") or ""),
        )
    )

    quality["coverage_observations"] = observations
    quality["coverage_observation_count"] = len(observations)
    quality["source_scan_repository_count"] = len(repositories)
    quality["coverage_diagnostics"] = {
        "mode": "safe_scan_plus_persisted_paths",
        "source_scan_repository_count": len(repositories),
        "excluded_sources_are_not_reported_as_capability_gaps": True,
        "not_included_sources_are_reported_separately": True,
        "read_sources_without_indexed_paths_are_reported_separately": True,
        "persisted_path_kinds_normalized_to_safe_scan_source_kind": True,
        "unvisited_or_unsafe_sources_are_reported_separately": True,
    }

    (out / "quality-findings.json").write_text(
        json.dumps(quality, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
