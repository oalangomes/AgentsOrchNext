"""SAP Commerce knowledge pack for activation and extension-topology evidence."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from agentsorch.knowledge.repository.indexing import KnowledgeDocument, RepositoryIndexConfig
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    extract_sap_commerce_evidence,
    sap_commerce_declared_dependencies,
)
from agentsorch.knowledge.repository.sap_commerce_detection import is_sap_commerce_workspace
from agentsorch.knowledge.repository.semantic import (
    SemanticEvidenceEnvelope,
    SemanticRelationEvidence,
    decode_semantic_evidence,
    encode_semantic_evidence,
)
from agentsorch.knowledge.repository.semantic_indexing import KnowledgeDocumentEnricher


SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS = (
    "local.properties",
    "*.jks",
    "*.p12",
    "*.pfx",
    "*.pem",
    "*.key",
    "*.keystore",
)
SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS = (
    "*.jar",
    "*.war",
    "*.ear",
    "*.class",
    "*.zip",
)


class SapCommerceTopologyCodec:
    """Typed versioned codec for direct SAP Commerce project topology evidence."""

    namespace = "sap.commerce"
    kind = "extension-topology"
    version = "1"

    def to_payload(self, value: SapCommerceEvidence) -> Mapping[str, object]:
        """Serialize typed topology without leaking it into operational metadata."""

        return value.to_mapping()

    def from_payload(self, value: Mapping[str, object]) -> SapCommerceEvidence:
        """Hydrate only the exact canonical topology payload supported by version 1."""

        expected = {"project_manifest", "extension_set", "extension"}
        unsupported = set(value) - expected
        if unsupported:
            raise ValueError(
                f"unsupported SAP Commerce topology fields for version 1: {sorted(unsupported)}"
            )
        hydrated = SapCommerceEvidence.from_mapping(value)
        if hydrated.to_mapping() != dict(value):
            raise ValueError("SAP Commerce topology payload is not canonical for version 1")
        return hydrated


class SapCommerceTopologyEnricher:
    """Project direct SAP Commerce topology into canonical semantic evidence."""

    indexing_contract_id = "sap.commerce.extension-topology"
    indexing_contract_version = "1"

    def __init__(self) -> None:
        self.codec = SapCommerceTopologyCodec()

    def enrich(
        self,
        source: SafeSource,
        document: KnowledgeDocument,
    ) -> KnowledgeDocument:
        """Attach direct topology evidence and generic relations for one source."""

        observed = extract_sap_commerce_evidence(source.relative, source.content)
        if observed is None:
            return document

        envelope = encode_semantic_evidence(self.codec, observed)
        semantic = _append_semantic(document.evidence.semantic, envelope)
        dependencies = tuple(
            dict.fromkeys(
                (
                    *document.evidence.relations.dependencies,
                    *sap_commerce_declared_dependencies(observed),
                )
            )
        )
        semantic_relations = _topology_relations(observed)
        relations = replace(
            document.evidence.relations,
            dependencies=dependencies,
            semantic=_append_relations(
                document.evidence.relations.semantic,
                semantic_relations,
            ),
        )
        evidence = replace(
            document.evidence,
            semantic=semantic,
            relations=relations,
        )
        return replace(document, evidence=evidence)


class SapCommerceKnowledgePack:
    """Fail-closed SAP Commerce activation, safety policy and topology semantics."""

    pack_id = "sap.commerce"
    version = "1"

    def matches(self, workspace: Path) -> bool:
        """Activate only from explicit SAP Commerce workspace evidence."""

        return is_sap_commerce_workspace(workspace)

    def configure(self, config: RepositoryIndexConfig) -> RepositoryIndexConfig:
        """Add mandatory sensitive/binary exclusions without overriding local policy."""

        safe_excludes = tuple(
            dict.fromkeys(
                (
                    *config.exclude_patterns,
                    *SAP_COMMERCE_SENSITIVE_EXCLUDE_PATTERNS,
                    *SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
                )
            )
        )
        return replace(config, exclude_patterns=safe_excludes)

    def semantic_enrichers(self) -> tuple[KnowledgeDocumentEnricher, ...]:
        """Return the bounded S1 topology capability contributed by this pack."""

        return (SapCommerceTopologyEnricher(),)


def sap_commerce_topology_evidence_from_document(
    document: KnowledgeDocument,
) -> SapCommerceEvidence | None:
    """Hydrate typed topology from canonical semantic evidence, never metadata."""

    codec = SapCommerceTopologyCodec()
    matches = tuple(
        item
        for item in document.evidence.semantic
        if (item.namespace, item.kind, item.version)
        == (codec.namespace, codec.kind, codec.version)
    )
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("document contains duplicate SAP Commerce topology evidence")
    return decode_semantic_evidence(codec, matches[0])


def _append_semantic(
    existing: tuple[SemanticEvidenceEnvelope, ...],
    value: SemanticEvidenceEnvelope,
) -> tuple[SemanticEvidenceEnvelope, ...]:
    schema = (value.namespace, value.kind, value.version)
    kept = tuple(
        item
        for item in existing
        if (item.namespace, item.kind, item.version) != schema
    )
    return (*kept, value)


def _append_relations(
    existing: tuple[SemanticRelationEvidence, ...],
    values: tuple[SemanticRelationEvidence, ...],
) -> tuple[SemanticRelationEvidence, ...]:
    combined = (*existing, *values)
    return tuple(dict.fromkeys(combined))


def _topology_relations(
    evidence: SapCommerceEvidence,
) -> tuple[SemanticRelationEvidence, ...]:
    extension_set = evidence.extension_set
    if extension_set is None:
        return ()
    return tuple(
        SemanticRelationEvidence(
            kind="includes",
            target=extension,
            resolution="observed",
            evidence_basis="source",
        )
        for extension in extension_set.extensions
        if extension
    )
