"""Provider for repository-owned structured knowledge artifacts."""

from __future__ import annotations

import json

from agentsorch.context.resolution import (
    CapabilitySource,
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    EvidenceCandidate,
    EvidenceRelationship,
)
from agentsorch.contracts import stable_id
from agentsorch.knowledge.repository.knowledge import (
    ArtifactValidationStatus,
    FreshnessStatus,
    KnowledgeArtifact,
    RepositoryKnowledgeManifest,
    aggregate_artifact_validation,
    evaluate_artifact_freshness,
    safe_repository_path,
    validate_artifact_contracts,
)


class RepositoryKnowledgeProvider:
    adapter_id = "repository-knowledge"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        manifest = request.knowledge_manifest
        if manifest is None or manifest.empty:
            return ContextProviderResult(
                provider=definition.id,
                status="skipped",
                metadata={"reason": "manifest_not_configured", "artifacts_consulted": []},
            )
        candidates: list[EvidenceCandidate] = []
        consulted: list[dict[str, object]] = []
        requested = set(request.required_knowledge_types or request.knowledge_types)
        for artifact in sorted(manifest.artifacts, key=lambda item: item.id):
            if requested and not requested.intersection(artifact.knowledge_types):
                continue
            freshness = evaluate_artifact_freshness(manifest, artifact, request.workspace)
            validations = validate_artifact_contracts(artifact, request.workspace)
            validation_status = aggregate_artifact_validation(validations)
            record = freshness.to_mapping()
            record["validation"] = [item.to_mapping() for item in validations]
            record["validation_status"] = validation_status
            exclusion_reason = _artifact_exclusion_reason(
                freshness.status,
                validation_status,
            )
            record["evidence_eligibility"] = (
                "eligible" if exclusion_reason is None else "blocked"
            )
            if exclusion_reason is not None:
                record["evidence_exclusion_reason"] = exclusion_reason
            consulted.append(record)
            if exclusion_reason is not None:
                continue
            path = safe_repository_path(request.workspace, artifact.path)
            try:
                payload = _read_artifact(path, artifact.format)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                record["status"] = "invalid"
                record["reasons"] = ["structured_artifact_unreadable"]
                continue
            candidates.extend(
                _artifact_candidates(
                    manifest,
                    artifact,
                    payload,
                    request,
                    definition.id,
                    freshness.status,
                    validation_status,
                )
            )
        status = "success" if candidates else "not_found"
        return ContextProviderResult(
            provider=definition.id,
            status=status,
            candidates=tuple(candidates[: request.max_candidates]),
            metadata={
                "structured": True,
                "manifest_sources": list(manifest.loaded_from),
                "artifacts_consulted": consulted,
                "generator_commands_executed": 0,
                "validator_commands_executed": 0,
            },
        )


def _artifact_candidates(
    manifest: RepositoryKnowledgeManifest,
    artifact: KnowledgeArtifact,
    payload: object,
    request: ContextResolutionRequest,
    provider_id: str,
    freshness: FreshnessStatus,
    validation: ArtifactValidationStatus,
) -> list[EvidenceCandidate]:
    entries, edges = _entries_and_edges(payload)
    candidates: list[EvidenceCandidate] = []
    query_terms = request.query.terms
    for ordinal, entry in enumerate(entries):
        rendered = _compact_render(entry)
        matched = tuple(term for term in query_terms if term.casefold() in rendered.casefold())
        if query_terms and not matched:
            continue
        entry_id = _entry_identity(entry, ordinal)
        relationships = [
            _edge_relationship(edge, provider_id)
            for edge in edges
            if _edge_source(edge) == entry_id
        ]
        relationships.extend(
            EvidenceRelationship(
                type="derived_from",
                target=f"knowledge-source://{source_id}",
                confidence=1.0,
                provider=provider_id,
            )
            for source_id in artifact.derived_from
        )
        knowledge_type = _entry_knowledge_type(entry, artifact)
        source_ref = f"knowledge://{artifact.id}/{entry_id}"
        original_classification = _entry_classification(entry, artifact)
        capabilities, capability_sources = _entry_capabilities(
            entry,
            knowledge_type=knowledge_type,
        )
        query_alignment_score = min(1.0, 0.55 + 0.08 * len(matched))
        candidates.append(
            EvidenceCandidate(
                id=stable_id(
                    "knowledge",
                    {"artifact": artifact.id, "entry": entry_id, "content": rendered},
                ),
                provider=provider_id,
                source=artifact.path,
                source_ref=source_ref,
                source_type=artifact.type,
                knowledge_type=knowledge_type,
                content=rendered,
                score=query_alignment_score,
                query_alignment_score=query_alignment_score,
                capabilities=capabilities,
                capability_sources=capability_sources,
                query_terms=matched,
                selection_reasons=("structured_artifact",),
                trust_level=_artifact_trust_level(freshness, validation),
                authority_hints=(),
                relationships=tuple(relationships),
                metadata={
                    "artifact_id": artifact.id,
                    "artifact_format": artifact.format,
                    "artifact_freshness": freshness,
                    "artifact_validation": validation,
                    "structured": True,
                    "entry_id": entry_id,
                    "original_classification": original_classification,
                    "derived_from": list(artifact.derived_from),
                    "source_provenance": [
                        {"source_id": source_id, "relationship": "derived_from"}
                        for source_id in artifact.derived_from
                    ],
                    "capabilities": list(artifact.knowledge_types),
                    "chunk_ordinal": ordinal,
                },
            )
        )
    return candidates


def _artifact_exclusion_reason(
    freshness: FreshnessStatus,
    validation: ArtifactValidationStatus,
) -> str | None:
    if freshness in {"missing", "stale", "invalid"}:
        return f"artifact_freshness_{freshness}"
    if validation in {"invalid", "missing"}:
        return f"artifact_validation_{validation}"
    return None


def _artifact_trust_level(
    freshness: FreshnessStatus,
    validation: ArtifactValidationStatus,
) -> str:
    return "trusted" if freshness == "fresh" and validation == "valid" else "reviewed"


def _read_artifact(path: object, artifact_format: str) -> object:
    from pathlib import Path

    resolved = path if isinstance(path, Path) else Path(str(path))
    text = resolved.read_text(encoding="utf-8")
    normalized_format = artifact_format.casefold()
    if normalized_format == "json":
        return json.loads(text)
    if normalized_format == "jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return text


def _entries_and_edges(payload: object) -> tuple[list[object], list[dict[str, object]]]:
    if isinstance(payload, str):
        return [payload], []
    if isinstance(payload, list):
        return list(payload), []
    if not isinstance(payload, dict):
        return [payload], []
    edges_value = payload.get("edges", [])
    edges = [
        {str(key): value for key, value in item.items()}
        for item in edges_value
        if isinstance(item, dict)
    ] if isinstance(edges_value, list) else []
    for key in ("nodes", "items", "entries", "modules", "files"):
        value = payload.get(key)
        if isinstance(value, list):
            return list(value), edges
    return [{str(key): value for key, value in payload.items() if key != "edges"}], edges


def _entry_identity(entry: object, ordinal: int) -> str:
    if isinstance(entry, dict):
        for key in ("id", "path", "name", "module", "source"):
            value = entry.get(key)
            if value not in (None, ""):
                return str(value)
    return f"entry-{ordinal}"


def _entry_capabilities(
    entry: object,
    *,
    knowledge_type: str,
) -> tuple[tuple[str, ...], dict[str, CapabilitySource]]:
    declared: tuple[str, ...] = ()
    if isinstance(entry, dict):
        raw_capabilities = entry.get("capabilities", [])
        if isinstance(raw_capabilities, (list, tuple)):
            declared = tuple(
                sorted({str(item).strip() for item in raw_capabilities if str(item).strip()})
            )
    sources: dict[str, CapabilitySource] = {
        capability: "provider_declared" for capability in declared
    }
    implementation_signals = ("exports", "symbols", "functions", "classes")
    if knowledge_type == "code" and isinstance(entry, dict) and any(
        entry.get(signal) for signal in implementation_signals
    ):
        sources.setdefault("implementation", "provider_classification")
    capabilities = tuple(sorted(sources))
    return capabilities, sources


def _entry_knowledge_type(entry: object, artifact: KnowledgeArtifact) -> str:
    if isinstance(entry, dict):
        for key in ("knowledge_type", "capability"):
            value = entry.get(key)
            if value:
                return str(value)
    return artifact.knowledge_types[0]


def _entry_classification(entry: object, artifact: KnowledgeArtifact) -> str | None:
    if isinstance(entry, dict):
        for key in ("classification", "category", "kind", "type"):
            value = entry.get(key)
            if value:
                return str(value)
    return artifact.classification


def _edge_source(edge: dict[str, object]) -> str:
    return str(edge.get("from", edge.get("source", "")))


def _edge_relationship(edge: dict[str, object], provider_id: str) -> EvidenceRelationship:
    return EvidenceRelationship(
        type=str(edge.get("type", edge.get("relationship", "depends_on"))),
        target=str(edge.get("to", edge.get("target", ""))),
        confidence=float(str(edge.get("confidence", 1.0))),
        provider=provider_id,
    )


def _compact_render(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
