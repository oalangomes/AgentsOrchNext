from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from agentsorch.knowledge.backends.solr_projection import SolrProjectionCompiler
from agentsorch.knowledge.repository.documentation import (
    DocumentationEvidence,
    DocumentationParameterEvidence,
    DocumentationThrowsEvidence,
)
from agentsorch.knowledge.repository.evidence import (
    BehaviorEvidence,
    KnowledgeEvidence,
    LexicalEvidence,
    RelationEvidence,
    SectionEvidence,
    StructureEvidence,
)
from agentsorch.knowledge.repository.framework import RouteEvidence
from agentsorch.knowledge.repository.imports import ImportEvidence
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, KnowledgeProvenance
from agentsorch.knowledge.repository.manifest import (
    ManifestDependencyEvidence,
    ManifestEvidence,
)


_P2_SCHEMA_TYPES = {
    "symbol_tokens": "identifier_ci",
    "path_segments": "identifier_ci",
    "route_methods": "identifier_ci",
    "route_paths": "identifier_ci",
    "route_mechanisms": "identifier_ci",
    "import_targets": "identifier_ci",
    "dependency_targets": "identifier_ci",
    "documentation_text": "text_general",
    "structural_tokens": "identifier_ci",
}


def _document(
    *,
    evidence: KnowledgeEvidence,
    path: str = "src/billing/invoice_service.ts",
    technical_role: str | None = "service",
) -> KnowledgeDocument:
    source_ref = f"repo://example/repo/{path}"
    chunk_ref = f"{source_ref}#symbol:InvoiceService:0:segment:0"
    return KnowledgeDocument(
        id="kdoc-p2-neutral",
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=chunk_ref,
        repository="example/repo",
        branch="main",
        revision="rev-a",
        path=path,
        filename=path.rsplit("/", 1)[-1],
        language="typescript",
        knowledge_type="code",
        technical_role=technical_role,
        symbols=("InvoiceService", "build_invoice"),
        symbol_types=("class", "function"),
        content=(
            "// NarrativeOnlyComment\n"
            "export function build_invoice(account_id) { return Ledger.load(account_id); }\n"
        ),
        line_start=1,
        line_end=2,
        checksum="chunk-checksum",
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=chunk_ref,
            repository="example/repo",
            revision="rev-a",
            path=path,
            line_start=1,
            line_end=2,
            source_checksum="source-checksum",
        ),
        metadata={"chunk_strategy": "symbol"},
        indexed_at="2026-08-25T12:00:00+00:00",
        evidence=evidence,
    )


def _canonical_evidence() -> KnowledgeEvidence:
    return KnowledgeEvidence(
        lexical=LexicalEvidence(
            exact_identifiers=(
                "export",
                "function",
                "build_invoice",
                "account_id",
                "return",
                "Ledger",
                "load",
            )
        ),
        structure=StructureEvidence(
            imports=(
                ImportEvidence(
                    name="Ledger",
                    source="./ledger/client",
                    kind="named",
                    line=1,
                ),
            ),
        ),
        section=SectionEvidence(strategy="symbol", kind="function", name="build_invoice"),
        behavior=BehaviorEvidence(
            routes=(
                RouteEvidence(
                    source_symbol="build_invoice",
                    http_method="POST",
                    path="/invoices/{account_id}",
                    framework=None,
                    mechanism="decorator",
                    line=2,
                    resolution="syntax",
                ),
            ),
            config_keys=("invoice.timeout",),
        ),
        manifest=ManifestEvidence(
            ecosystem="node",
            module_type="module",
            package_manager="npm",
            dependencies=(
                ManifestDependencyEvidence(
                    name="ledger-client",
                    requirement="^1.0.0",
                    scope="runtime",
                ),
            ),
            managed_dependencies=(
                ManifestDependencyEvidence(
                    group="org.example",
                    name="tax-api",
                    requirement="2.0.0",
                    scope="runtime",
                    managed=True,
                ),
            ),
        ),
        documentation=(
            DocumentationEvidence(
                kind="jsdoc",
                source_symbol="build_invoice",
                line_start=1,
                line_end=1,
                summary="NarrativeOnlyTerm creates a billing document",
                parameters=(
                    DocumentationParameterEvidence(
                        name="account_id",
                        description="Canonical account reference",
                    ),
                ),
                returns="Created billing document",
                throws=(
                    DocumentationThrowsEvidence(
                        name="BillingError",
                        description="When creation fails",
                    ),
                ),
                deprecated=True,
            ),
        ),
        relations=RelationEvidence(dependencies=("p3-relation-not-projected",)),
    )


def test_p2_generic_channels_are_deterministic_and_canonical_only() -> None:
    document = _document(evidence=_canonical_evidence())
    compiler = SolrProjectionCompiler()

    first = compiler.compile(document)
    second = compiler.compile(document)
    projected = first.to_solr()

    assert first == second
    assert projected["content_identifiers_exact"] == [
        "export",
        "function",
        "build_invoice",
        "account_id",
        "return",
        "ledger",
        "load",
    ]
    assert projected["symbol_tokens"] == [
        "class:invoiceservice",
        "function:build_invoice",
    ]
    assert projected["path_segments"] == ["src", "billing", "invoice_service.ts"]
    assert projected["technical_role"] == "service"
    assert projected["route_methods"] == ["post"]
    assert projected["route_paths"] == ["/invoices/{account_id}"]
    assert projected["route_mechanisms"] == ["decorator"]
    assert projected["import_targets"] == ["./ledger/client"]
    assert projected["dependency_targets"] == [
        "ledger-client",
        "org.example:tax-api",
    ]
    assert projected["documentation_text"] == [
        "NarrativeOnlyTerm creates a billing document",
        "account_id",
        "Canonical account reference",
        "Created billing document",
        "BillingError",
        "When creation fails",
        "deprecated",
    ]
    assert set(projected["structural_tokens"]) == {
        "source_type:repository",
        "knowledge_type:code",
        "language:typescript",
        "symbol_kind:class",
        "symbol_kind:function",
        "section_strategy:symbol",
        "section_kind:function",
        "config_key:invoice.timeout",
        "manifest_ecosystem:node",
        "manifest_module_type:module",
        "manifest_package_manager:npm",
        "documentation_kind:jsdoc",
    }
    assert {
        "relation_types",
        "relation_targets",
        "relation_tokens",
        "relation_edges",
    }.isdisjoint(projected)

    canonical_payload = json.loads(str(projected["canonical_payload"]))
    assert canonical_payload == document.to_mapping()
    assert canonical_payload["metadata"] == {"chunk_strategy": "symbol"}


def test_documentation_and_comments_never_enter_exact_identifier_channel() -> None:
    projected = SolrProjectionCompiler().compile(
        _document(evidence=_canonical_evidence())
    ).to_solr()

    exact_identifiers = set(projected["content_identifiers_exact"])
    documentation = " ".join(projected["documentation_text"])

    assert "narrativeonlyterm" not in exact_identifiers
    assert "narrativeonlycomment" not in exact_identifiers
    assert "NarrativeOnlyTerm" in documentation


def test_projection_does_not_infer_technical_role_from_path() -> None:
    document = _document(
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=("build_invoice",))
        ),
        path="src/services/InvoiceService.ts",
        technical_role=None,
    )

    projected = SolrProjectionCompiler().compile(document).to_solr()

    assert projected["technical_role"] is None
    assert projected["path_segments"] == ["src", "services", "invoiceservice.ts"]
    assert not any(
        str(token).startswith("technical_role:")
        for token in projected["structural_tokens"]
    )


def test_missing_canonical_evidence_keeps_p2_channels_empty() -> None:
    projected = SolrProjectionCompiler().compile(
        _document(evidence=KnowledgeEvidence())
    ).to_solr()

    assert projected["content_identifiers_exact"] == []
    assert projected["route_methods"] == []
    assert projected["route_paths"] == []
    assert projected["route_mechanisms"] == []
    assert projected["import_targets"] == []
    assert projected["dependency_targets"] == []
    assert projected["documentation_text"] == []


def test_p2_schema_exposes_generic_channels_as_indexed_stored_fields() -> None:
    schema_path = (
        Path(__file__).parents[1] / "infra" / "solr" / "configset" / "conf" / "schema.xml"
    )
    schema = ET.parse(schema_path).getroot()
    fields = {
        str(field.attrib["name"]): field.attrib
        for field in schema.findall("field")
    }

    for name, field_type in _P2_SCHEMA_TYPES.items():
        assert fields[name]["type"] == field_type
        assert fields[name]["indexed"] == "true"
        assert fields[name]["stored"] == "true"
        assert fields[name]["multiValued"] == "true"
