from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, cast

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.safe_scan import scan_repository_text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    inventory = cast(
        dict[str, Any],
        json.loads(args.inventory.read_text(encoding="utf-8")),
    )
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    repositories: dict[str, dict[str, object]] = {}

    for raw_item in cast(list[dict[str, Any]], inventory.get("repositories") or []):
        repository = str(raw_item["repository"])
        workspace = Path(str(raw_item["workspace"])).resolve(strict=True)
        branch = str(raw_item.get("branch") or "") or None
        revision = str(raw_item.get("revision") or "") or None

        runtime = prepare_repository_index_runtime(
            workspace,
            repository=repository,
            branch=branch,
            revision=revision,
        )
        config = runtime.indexer.config
        scan = scan_repository_text(
            workspace,
            include_patterns=config.include_patterns,
            exclude_patterns=config.exclude_patterns,
            max_files=config.max_files,
            max_file_bytes=config.max_file_bytes,
            max_total_bytes=config.max_total_bytes,
        )

        repositories[repository] = {
            "workspace": str(workspace),
            "branch": branch,
            "revision": revision,
            "files_discovered": scan.discovered_files,
            "files_evaluated": scan.evaluated_files,
            "files_eligible": scan.eligible_files,
            "files_read": len(scan.sources),
            "files_unvisited": scan.unvisited_files,
            "bytes_read": scan.bytes_read,
            "skipped": dict(sorted(scan.skipped.items())),
            "truncated": scan.truncated,
            "truncation_reasons": list(scan.truncation_reasons),
            "coverage": scan.coverage.to_mapping(),
        }

    payload = {
        "repository_count": len(repositories),
        "repositories": repositories,
    }
    (out / "source-scan-coverage.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
