from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode
from urllib.request import urlopen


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
    )
)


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solr", required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    snapshots: dict[str, Any] = {}
    summaries: dict[str, Any] = {}
    objective_findings: list[dict[str, Any]] = []
    coverage_observations: list[dict[str, Any]] = []
    candidates: dict[
        tuple[str, str],
        list[tuple[tuple[int, int, str, int], dict[str, Any]]],
    ] = defaultdict(list)

    for item in inventory["repositories"]:
        repository = str(item["repository"])
        collection = str(item["collection"])

        snapshot = load_snapshot(args.solr, collection, repository)
        snapshots[repository] = {
            "collection": collection,
            "snapshot": snapshot,
        }

        language_counts: Counter[str] = Counter()
        knowledge_counts: Counter[str] = Counter()
        role_counts: Counter[str] = Counter()
        symbol_type_counts: Counter[str] = Counter()
        metadata_key_counts: Counter[str] = Counter()
        indexed_path_extensions: Counter[str] = Counter()
        unique_paths: set[str] = set()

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
                unique_paths.add(path)
                suffix = Path(path).suffix.lower() or f"<{Path(path).name}>"
                indexed_path_extensions[suffix] += 1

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

            if str(doc.get("projection_version")) != "2":
                violations["unexpected_projection_version"] += 1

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
            "documents": document_count,
            "unique_paths": len(unique_paths),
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
            "indexed_path_extensions": dict(indexed_path_extensions.most_common()),
            "violations": dict(violations),
        }

    samples = [sample for key in sorted(candidates) for _, sample in candidates[key]]

    quality = {
        "objective_findings": objective_findings,
        "coverage_observations": coverage_observations,
        "finding_count": len(objective_findings),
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

    total_docs = sum(int(value["documents"]) for value in summaries.values())
    total_repos = len(summaries)
    total_objective_violations = sum(
        sum(int(count) for count in value["violations"].values())
        for value in summaries.values()
    )

    lines = [
        "# Repository Knowledge Part 10 — Local corpus validation",
        "",
        f"- repositories inspected: {total_repos}",
        f"- knowledge documents inspected: {total_docs}",
        f"- representative samples persisted: {len(samples)}",
        f"- objective violation occurrences: {total_objective_violations}",
        "",
        "## Repository summary",
        "",
        "| Repository | Collection | Docs | Paths | Symbols | Imports | Refs | Calls | Routes |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for repository, value in sorted(summaries.items()):
        lines.append(
            "| "
            + " | ".join(
                (
                    repository,
                    str(value["collection"]),
                    str(value["documents"]),
                    str(value["unique_paths"]),
                    str(value["symbols"]),
                    str(value["imports"]),
                    str(value["references"]),
                    str(value["calls"]),
                    str(value["routes"]),
                )
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## Important interpretation rule",
            "",
            "A source extension with no indexed path is recorded as a coverage observation,",
            "not automatically as a defect in Part 10.1/10.2.",
            "",
            "No language support was added by this validation.",
            "",
        ]
    )

    (out / "validation-report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
