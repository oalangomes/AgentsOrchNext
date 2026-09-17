from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode
from urllib.request import urlopen

from agentsorch.knowledge.backends import solr_projection


PAGE_SIZE = 300

ALLOWED_METADATA_KEYS = {
    "chunk_discriminator",
    "chunk_strategy",
    "source_checksum",
    "source_size_bytes",
    "symbol_extractor",
}

FIELDS = ",".join(  # noqa: FLY002 - mirrors the explicit Solr review field list
    (
        "id",
        "record_kind",
        "source_type",
        "source_ref",
        "chunk_ref",
        "repository",
        "branch",
        "document_revision",
        "path",
        "filename",
        "language",
        "knowledge_type",
        "technical_role",
        "symbols",
        "symbol_types",
        "content",
        "line_start",
        "line_end",
        "checksum",
        "source_checksum",
        "identifiers_exact",
        "content_identifiers_exact",
        "canonical_payload",
        "projection_version",
        "projection_fingerprint",
    )
)

CURRENT_RUN_VALIDATED = "CURRENT_RUN_VALIDATED"
CURRENT_RUN_INVALID_SNAPSHOT = "CURRENT_RUN_INVALID_SNAPSHOT"
REBUILD_FAILED_STALE_SNAPSHOT = "REBUILD_FAILED_STALE_SNAPSHOT"
REBUILD_FAILED_NO_SNAPSHOT = "REBUILD_FAILED_NO_SNAPSHOT"


def request_json(
    base: str,
    collection: str,
    params: list[tuple[str, str]],
) -> dict[str, Any]:
    query = urlencode(params)
    url = f"{base.rstrip('/')}/{collection}/select?{query}"
    with urlopen(url, timeout=60) as response:
        return cast(
            dict[str, Any],
            json.loads(response.read().decode("utf-8")),
        )


def term_filter(field: str, value: str) -> str:
    return f"{{!term f={field}}}{value}"


def load_snapshot(
    base: str,
    collection: str,
    repository: str,
) -> dict[str, Any] | None:
    payload = request_json(
        base,
        collection,
        [
            ("q", "*:*"),
            ("fq", "record_kind:snapshot"),
            ("fq", term_filter("repository", repository)),
            ("rows", "2"),
            ("fl", "*"),
            ("wt", "json"),
        ],
    )
    docs = payload.get("response", {}).get("docs", [])
    return docs[0] if len(docs) == 1 else None


def iter_documents(
    base: str,
    collection: str,
    repository: str,
) -> Iterator[dict[str, Any]]:
    start = 0
    while True:
        payload = request_json(
            base,
            collection,
            [
                ("q", "*:*"),
                ("fq", "record_kind:knowledge"),
                ("fq", term_filter("repository", repository)),
                ("rows", str(PAGE_SIZE)),
                ("start", str(start)),
                ("sort", "id asc"),
                ("fl", FIELDS),
                ("wt", "json"),
            ],
        )
        response = payload.get("response", {})
        docs = cast(list[dict[str, Any]], response.get("docs", []))
        yield from docs
        start += len(docs)
        if not docs or start >= int(response.get("numFound", 0)):
            break


def load_rebuild_results(path: Path) -> dict[str, int]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        return {
            str(row["repository"]): int(row["exit_code"])
            for row in reader
            if row.get("repository") and row.get("exit_code") is not None
        }


def list_value(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def evidence_score(evidence: dict[str, Any]) -> int:
    structure = evidence.get("structure") or {}
    behavior = evidence.get("behavior") or {}
    relations = evidence.get("relations") or {}
    return sum(
        len(list_value(value))
        for value in (
            structure.get("imports"),
            structure.get("exports"),
            behavior.get("methods"),
            behavior.get("routes"),
            behavior.get("events_produced"),
            behavior.get("events_consumed"),
            relations.get("dependencies"),
            relations.get("references"),
            relations.get("calls"),
        )
    ) + (1 if evidence.get("symbol") else 0)


def bounded_sample(doc: dict[str, Any], canonical: dict[str, Any]) -> dict[str, Any]:
    content = str(doc.get("content") or "")
    max_content = 12_000
    evidence = canonical.get("evidence") or {}
    metadata = canonical.get("metadata") or {}
    return {
        "id": doc.get("id"),
        "repository": doc.get("repository"),
        "branch": doc.get("branch"),
        "revision": doc.get("document_revision"),
        "path": doc.get("path"),
        "language": doc.get("language"),
        "knowledge_type": doc.get("knowledge_type"),
        "technical_role": doc.get("technical_role"),
        "symbols": list_value(doc.get("symbols")),
        "symbol_types": list_value(doc.get("symbol_types")),
        "line_start": doc.get("line_start"),
        "line_end": doc.get("line_end"),
        "projection_version": doc.get("projection_version"),
        "projection_fingerprint": doc.get("projection_fingerprint"),
        "checksum": doc.get("checksum"),
        "source_checksum": doc.get("source_checksum"),
        "identifiers_exact": list_value(doc.get("identifiers_exact"))[:500],
        "content_identifiers_exact": list_value(
            doc.get("content_identifiers_exact")
        )[:500],
        "content_length": len(content),
        "content_truncated": len(content) > max_content,
        "content": content[:max_content],
        "canonical_content_equals_content": canonical.get("content") == content,
        "canonical_metadata": metadata,
        "canonical_evidence": evidence,
        "canonical_payload_sha256": hashlib.sha256(
            str(doc.get("canonical_payload") or "").encode("utf-8")
        ).hexdigest(),
        "evidence_score": evidence_score(evidence),
    }


def add_best_candidate(
    candidates: dict[
        tuple[str, str],
        list[tuple[tuple[int, int, str, int], dict[str, Any]]],
    ],
    key: tuple[str, str],
    doc: dict[str, Any],
    canonical: dict[str, Any],
) -> None:
    sample = bounded_sample(doc, canonical)
    rank = (
        -int(sample["evidence_score"]),
        int(sample["content_length"]),
        str(sample["path"]),
        int(sample["line_start"] or 0),
    )
    bucket = candidates[key]
    bucket.append((rank, sample))
    bucket.sort(key=lambda item: item[0])
    del bucket[2:]


def snapshot_fingerprint(snapshot: dict[str, Any] | None) -> str | None:
    if snapshot is None:
        return None
    raw = snapshot.get("canonical_payload")
    if not isinstance(raw, str):
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    value = payload.get("indexing_fingerprint") if isinstance(payload, dict) else None
    return str(value) if value is not None else None


def projection_mismatches(record: dict[str, Any]) -> list[str]:
    version = solr_projection.SOLR_PROJECTION_VERSION
    expected = {
        "projection_version": version,
        "projection_fingerprint": solr_projection.projection_contract_fingerprint(version),
    }
    return [name for name, value in expected.items() if record.get(name) != value]


def validation_state(
    *,
    rebuild_exit_code: int,
    snapshot: dict[str, Any] | None,
    expected_revision: str,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if rebuild_exit_code != 0:
        return (
            REBUILD_FAILED_STALE_SNAPSHOT
            if snapshot is not None
            else REBUILD_FAILED_NO_SNAPSHOT,
            reasons,
        )

    if snapshot is None:
        reasons.append("successful_rebuild_without_snapshot")
    else:
        if str(snapshot.get("snapshot_status") or "") != "ready":
            reasons.append("snapshot_not_ready")
        reasons.extend(
            f"snapshot_{name}_mismatch" for name in projection_mismatches(snapshot)
        )
        if expected_revision and str(snapshot.get("snapshot_revision") or "") != expected_revision:
            reasons.append("snapshot_revision_mismatch")

    return (
        CURRENT_RUN_INVALID_SNAPSHOT if reasons else CURRENT_RUN_VALIDATED,
        reasons,
    )


def path_distribution(counts: Counter[str]) -> dict[str, int | float]:
    values = sorted(counts.values())
    if not values:
        return {
            "source_paths": 0,
            "documents": 0,
            "average_documents_per_source_path": 0.0,
            "p95_documents_per_source_path": 0,
            "max_documents_per_source_path": 0,
        }
    p95_index = max(0, math.ceil(len(values) * 0.95) - 1)
    return {
        "source_paths": len(values),
        "documents": sum(values),
        "average_documents_per_source_path": round(sum(values) / len(values), 2),
        "p95_documents_per_source_path": values[p95_index],
        "max_documents_per_source_path": values[-1],
    }


def empty_summary(
    *,
    item: dict[str, Any],
    state: str,
    rebuild_exit_code: int,
    snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "collection": str(item["collection"]),
        "corpus_role": str(item.get("corpus_role") or "mixed-source"),
        "validation_state": state,
        "rebuild_exit_code": rebuild_exit_code,
        "documents": 0,
        "stale_snapshot_documents": int((snapshot or {}).get("document_count") or 0),
        "stale_snapshot_fingerprint": snapshot_fingerprint(snapshot),
        "unique_paths": 0,
        "documents_per_source_path": path_distribution(Counter()),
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
        "source_extensions": {
            str(key): int(value)
            for key, value in dict(item.get("extensions") or {}).items()
        },
        "indexed_path_extensions": {},
        "violations": {},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solr", required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--rebuild-results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    rebuild_results = load_rebuild_results(args.rebuild_results)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    snapshots: dict[str, Any] = {}
    summaries: dict[str, Any] = {}
    objective_findings: list[dict[str, Any]] = []
    rebuild_failures: list[dict[str, Any]] = []
    coverage_observations: list[dict[str, Any]] = []
    candidates: dict[
        tuple[str, str],
        list[tuple[tuple[int, int, str, int], dict[str, Any]]],
    ] = defaultdict(list)

    for raw_item in inventory["repositories"]:
        item = cast(dict[str, Any], raw_item)
        repository = str(item["repository"])
        collection = str(item["collection"])
        expected_revision = str(item.get("revision") or "")
        rebuild_exit_code = rebuild_results.get(repository, 999)

        snapshot = load_snapshot(args.solr, collection, repository)
        state, state_reasons = validation_state(
            rebuild_exit_code=rebuild_exit_code,
            snapshot=snapshot,
            expected_revision=expected_revision,
        )
        snapshots[repository] = {
            "collection": collection,
            "corpus_role": str(item.get("corpus_role") or "mixed-source"),
            "validation_state": state,
            "rebuild_exit_code": rebuild_exit_code,
            "snapshot": snapshot,
        }

        if state != CURRENT_RUN_VALIDATED:
            summaries[repository] = empty_summary(
                item=item,
                state=state,
                rebuild_exit_code=rebuild_exit_code,
                snapshot=snapshot,
            )
            if rebuild_exit_code != 0:
                rebuild_failures.append(
                    {
                        "repository": repository,
                        "collection": collection,
                        "exit_code": rebuild_exit_code,
                        "validation_state": state,
                        "stale_snapshot_documents": int(
                            (snapshot or {}).get("document_count") or 0
                        ),
                        "stale_snapshot_fingerprint": snapshot_fingerprint(snapshot),
                        "log": f"logs/rebuild/{repository.replace('/', '_')}.json",
                    }
                )
            if state_reasons:
                objective_findings.append(
                    {
                        "repository": repository,
                        "finding": "current_run_snapshot_invalid",
                        "reasons": state_reasons,
                    }
                )
            coverage_observations.append(
                {
                    "repository": repository,
                    "observation": "coverage_not_evaluated_rebuild_not_validated",
                    "validation_state": state,
                }
            )
            continue

        language_counts: Counter[str] = Counter()
        knowledge_counts: Counter[str] = Counter()
        role_counts: Counter[str] = Counter()
        symbol_type_counts: Counter[str] = Counter()
        metadata_key_counts: Counter[str] = Counter()
        path_document_counts: Counter[str] = Counter()
        path_counts_by_knowledge_type: dict[str, Counter[str]] = defaultdict(Counter)
        indexed_paths_by_extension: dict[str, set[str]] = defaultdict(set)

        document_count = 0
        symbol_document_count = 0
        symbol_count = 0
        import_count = 0
        export_count = 0
        reference_count = 0
        call_count = 0
        route_count = 0
        produced_event_count = 0
        consumed_event_count = 0

        violations: Counter[str] = Counter()

        for doc in iter_documents(args.solr, collection, repository):
            document_count += 1
            language = str(doc.get("language") or "<none>")
            knowledge_type = str(doc.get("knowledge_type") or "<none>")
            role = str(doc.get("technical_role") or "<none>")
            language_counts[language] += 1
            knowledge_counts[knowledge_type] += 1
            role_counts[role] += 1

            path = str(doc.get("path") or "")
            if path:
                path_document_counts[path] += 1
                path_counts_by_knowledge_type[knowledge_type][path] += 1
                suffix = Path(path).suffix.lower() or f"<{Path(path).name}>"
                indexed_paths_by_extension[suffix].add(path)

            symbols = list_value(doc.get("symbols"))
            symbol_types = list_value(doc.get("symbol_types"))
            if symbols:
                symbol_document_count += 1
                symbol_count += len(symbols)
            symbol_type_counts.update(str(value) for value in symbol_types)

            raw_payload = doc.get("canonical_payload")
            try:
                canonical = json.loads(str(raw_payload))
            except (TypeError, json.JSONDecodeError):
                canonical = {}
                violations["invalid_canonical_payload"] += 1

            metadata = canonical.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            metadata_key_counts.update(metadata.keys())

            unexpected_metadata = sorted(set(metadata) - ALLOWED_METADATA_KEYS)
            if unexpected_metadata:
                violations["unexpected_metadata_keys"] += 1
                objective_findings.append(
                    {
                        "repository": repository,
                        "document_id": doc.get("id"),
                        "path": path,
                        "finding": "unexpected_metadata_keys",
                        "keys": unexpected_metadata,
                    }
                )

            if "evidence" in metadata:
                violations["metadata_evidence_shadow"] += 1

            if "lexical_identifiers" in metadata:
                violations["lexical_identifiers_in_metadata"] += 1

            evidence = canonical.get("evidence")
            if not isinstance(evidence, dict):
                evidence = {}
                violations["missing_top_level_evidence"] += 1

            structure = evidence.get("structure") or {}
            behavior = evidence.get("behavior") or {}
            relations = evidence.get("relations") or {}

            import_count += len(list_value(structure.get("imports")))
            export_count += len(list_value(structure.get("exports")))
            reference_count += len(list_value(relations.get("references")))
            call_count += len(list_value(relations.get("calls")))
            route_count += len(list_value(behavior.get("routes")))
            produced_event_count += len(list_value(behavior.get("events_produced")))
            consumed_event_count += len(list_value(behavior.get("events_consumed")))

            content = str(doc.get("content") or "")
            if canonical and canonical.get("content") != content:
                violations["canonical_content_mismatch"] += 1

            checksum = str(doc.get("checksum") or "")
            source_checksum = str(doc.get("source_checksum") or "")
            if len(checksum) != 71 or not checksum.startswith("sha256:"):
                violations["invalid_checksum_shape"] += 1
            if len(source_checksum) != 71 or not source_checksum.startswith("sha256:"):
                violations["invalid_source_checksum_shape"] += 1

            mismatches = projection_mismatches(doc)
            for name in mismatches:
                violations[f"unexpected_{name}"] += 1
            if mismatches:
                objective_findings.append(
                    {
                        "repository": repository,
                        "document_id": doc.get("id"),
                        "path": path,
                        "finding": "incompatible_knowledge_projection",
                        "fields": mismatches,
                    }
                )

            add_best_candidate(
                candidates,
                (repository, language),
                doc,
                canonical,
            )

        source_extensions = {
            str(key): int(value)
            for key, value in dict(item.get("extensions") or {}).items()
        }
        indexed_path_extensions = {
            extension: len(paths)
            for extension, paths in sorted(indexed_paths_by_extension.items())
        }

        missing_extensions = sorted(
            extension
            for extension, count in source_extensions.items()
            if count > 0
            and extension not in indexed_path_extensions
            and not extension.startswith("<")
        )

        if missing_extensions:
            coverage_observations.append(
                {
                    "repository": repository,
                    "observation": "source_extensions_without_indexed_paths",
                    "extensions": missing_extensions,
                }
            )

        summaries[repository] = {
            "collection": collection,
            "corpus_role": str(item.get("corpus_role") or "mixed-source"),
            "validation_state": state,
            "rebuild_exit_code": rebuild_exit_code,
            "documents": document_count,
            "stale_snapshot_documents": 0,
            "stale_snapshot_fingerprint": None,
            "unique_paths": len(path_document_counts),
            "documents_per_source_path": path_distribution(path_document_counts),
            "documents_per_source_path_by_knowledge_type": {
                knowledge_type: path_distribution(counts)
                for knowledge_type, counts in sorted(
                    path_counts_by_knowledge_type.items()
                )
            },
            "languages": dict(language_counts.most_common()),
            "knowledge_types": dict(knowledge_counts.most_common()),
            "technical_roles": dict(role_counts.most_common()),
            "symbol_types": dict(symbol_type_counts.most_common()),
            "symbol_documents": symbol_document_count,
            "symbols": symbol_count,
            "imports": import_count,
            "exports": export_count,
            "references": reference_count,
            "calls": call_count,
            "routes": route_count,
            "events_produced": produced_event_count,
            "events_consumed": consumed_event_count,
            "metadata_keys": dict(metadata_key_counts.most_common()),
            "source_extensions": source_extensions,
            "indexed_path_extensions": indexed_path_extensions,
            "violations": dict(violations),
        }

    samples = [sample for key in sorted(candidates) for _, sample in candidates[key]]

    quality = {
        "objective_findings": objective_findings,
        "rebuild_failures": rebuild_failures,
        "coverage_observations": coverage_observations,
        "finding_count": len(objective_findings),
        "rebuild_failure_count": len(rebuild_failures),
        "current_validated_repository_count": sum(
            1
            for value in summaries.values()
            if value["validation_state"] == CURRENT_RUN_VALIDATED
        ),
        "sample_count": len(samples),
    }

    (out / "snapshots.json").write_text(
        json.dumps(snapshots, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "corpus-summary.json").write_text(
        json.dumps(summaries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "quality-findings.json").write_text(
        json.dumps(quality, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out / "representative-samples.json").write_text(
        json.dumps(samples, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    validated = {
        repository: value
        for repository, value in summaries.items()
        if value["validation_state"] == CURRENT_RUN_VALIDATED
    }
    total_docs = sum(int(value["documents"]) for value in validated.values())
    stale_docs = sum(
        int(value["stale_snapshot_documents"])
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
        "# Repository Knowledge Part 10 — Local corpus validation",
        "",
        f"- repositories selected: {len(summaries)}",
        f"- current-run validated repositories: {len(validated)}",
        f"- rebuild failures: {len(rebuild_failures)}",
        f"- current-run validated knowledge documents: {total_docs}",
        f"- stale snapshot documents excluded from current totals: {stale_docs}",
        f"- representative samples from current-run corpus: {len(samples)}",
        f"- objective violation occurrences in current-run corpus: {total_objective_violations}",
        f"- current documents by collection: {dict(totals_by_collection)}",
        "",
        "## Repository summary",
        "",
        "| Repository | Corpus role | Validation state | Docs | Stale excluded | Paths | Docs/path avg | Knowledge types |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]

    for repository, value in sorted(summaries.items()):
        distribution = cast(dict[str, Any], value["documents_per_source_path"])
        lines.append(
            "| "
            + " | ".join(
                (
                    repository,
                    str(value["corpus_role"]),
                    str(value["validation_state"]),
                    str(value["documents"]),
                    str(value["stale_snapshot_documents"]),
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
            "Only repositories whose forced rebuild succeeded and whose resulting snapshot",
            "is `ready`, revision-matched and compatible with the runtime projection version",
            "and fingerprint contribute documents or samples",
            "to the current-run validation totals. Persisted snapshots left behind after a",
            "failed rebuild are reported as stale historical state and are never counted as",
            "evidence for the current branch.",
            "",
            "`documentation-corpus` marks a repository whose primary source is documentation.",
            "Its Markdown cardinality is measured independently from code quality; Markdown is",
            "not globally excluded because engineering documentation remains repository knowledge.",
            "",
            "A source extension with no indexed path is recorded as a coverage observation,",
            "not automatically as a defect in Part 10.1/10.2. No language support was added by",
            "this validation.",
            "",
        ]
    )

    (out / "validation-report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
