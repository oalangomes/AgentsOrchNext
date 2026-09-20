from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from agentsorch.knowledge.backends.solr_projection import SolrProjectionCompiler
from agentsorch.knowledge.repository.calls import CallEvidence
from agentsorch.knowledge.repository.evidence import (
    KnowledgeEvidence,
    RelationEvidence,
    StructureEvidence,
    TestedByEvidence,
    TestTargetEvidence,
)
from agentsorch.knowledge.repository.imports import ImportEvidence
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    KnowledgeProvenance,
)
from agentsorch.knowledge.repository.manifest import (
    ManifestDependencyEvidence,
    ManifestEvidence,
)
from agentsorch.knowledge.repository.references import ReferenceEvidence


_RELATION_SCHEMA_TYPES = {
    "relation_types": "identifier_ci",
    "relation_targets": "identifier_ci",
    "relation_tokens": "identifier_ci",
}


def _document(
    evidence: KnowledgeEvidence,
    *,
    language: str | None = "typescript",
) -> KnowledgeDocument:
    path = "src/neutral/component.ts"
    source_ref = f"repo://example/repo/{path}"
    chunk_ref = f"{source_ref}#symbol:NeutralComponent:0:segment:0"
    return KnowledgeDocument(
        id="kdoc-p3-neutral",
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=chunk_ref,
        repository="example/repo",
        branch="main",
        revision="rev-a",
        path=path,
        filename="component.ts",
        language=language,
        knowledge_type="code",
        technical_role=None,
        symbols=("NeutralComponent",),
        symbol_types=("class",),
        content="export class NeutralComponent {}",
        line_start=1,
        line_end=1,
        checksum="chunk-checksum",
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=chunk_ref,
            repository="example/repo",
            revision="rev-a",
            path=path,
            line_start=1,
            line_end=1,
            source_checksum="source-checksum",
        ),
        metadata={"chunk_strategy": "symbol"},
        indexed_at="2026-08-25T12:00:00+00:00",
        evidence=evidence,
    )


def _relation_evidence() -> KnowledgeEvidence:
    return KnowledgeEvidence(
        structure=StructureEvidence(
            imports=(
                ImportEvidence(
                    name="SharedTarget",
                    source="SharedTarget",
                    kind="named",
                    line=1,
                ),
                ImportEvidence(
                    name="NeutralPackage",
                    source="./neutral/package",
                    kind="namespace",
                    line=1,
                ),
            )
        ),
        relations=RelationEvidence(
            dependencies=("SharedTarget",),
            references=(
                ReferenceEvidence(
                    source_symbol="NeutralComponent",
                    name="SharedTarget",
                    target="SharedTarget",
                    source="SharedTarget",
                    kind="identifier",
                    line=1,
                    resolution="import_binding",
                ),
            ),
            calls=(
                CallEvidence(
                    source_symbol="NeutralComponent",
                    callee="SharedTarget",
                    target="SharedTarget",
                    source="SharedTarget",
                    kind="direct_call",
                    line=1,
                    resolution="import_binding",
                ),
            ),
        ),
        manifest=ManifestEvidence(
            ecosystem="neutral",
            dependencies=(
                ManifestDependencyEvidence(
                    group="org.example",
                    name="shared-target",
                    requirement="1.0",
                    scope="runtime",
                ),
            ),
        ),
    )


def test_p3_relations_are_deterministic_paired_and_canonical_only() -> None:
    document = _document(_relation_evidence())
    compiler = SolrProjectionCompiler()

    first = compiler.compile(document)
    second = compiler.compile(document)
    projected = first.to_solr()

    assert first == second
    assert projected["relation_types"] == [
        "calls",
        "references",
        "imports",
        "depends_on",
    ]
    assert projected["relation_targets"] == [
        "sharedtarget",
        "./neutral/package",
        "org.example:shared-target",
    ]
    assert projected["relation_tokens"] == [
        "calls:sharedtarget",
        "references:sharedtarget",
        "imports:sharedtarget",
        "imports:./neutral/package",
        "depends_on:sharedtarget",
        "depends_on:org.example:shared-target",
    ]

    shared_target_edges = {
        token
        for token in projected["relation_tokens"]
        if str(token).endswith(":sharedtarget")
    }
    assert shared_target_edges == {
        "calls:sharedtarget",
        "references:sharedtarget",
        "imports:sharedtarget",
        "depends_on:sharedtarget",
    }

    canonical_payload = json.loads(str(projected["canonical_payload"]))
    assert canonical_payload == document.to_mapping()
    assert canonical_payload["metadata"] == {"chunk_strategy": "symbol"}
    assert set(_RELATION_SCHEMA_TYPES).isdisjoint(canonical_payload["metadata"])


@pytest.mark.parametrize("language", ["python", "typescript", "java", None])
def test_import_relations_do_not_depend_on_language_or_framework(
    language: str | None,
) -> None:
    evidence = KnowledgeEvidence(
        structure=StructureEvidence(
            imports=(
                ImportEvidence(
                    name="NeutralPackage",
                    source="pkg/neutral",
                    kind="canonical",
                    line=1,
                ),
            )
        )
    )

    projected = SolrProjectionCompiler().compile(
        _document(evidence, language=language)
    ).to_solr()

    assert projected["relation_types"] == ["imports"]
    assert projected["relation_targets"] == ["pkg/neutral"]
    assert projected["relation_tokens"] == ["imports:pkg/neutral"]


def test_canonical_test_target_projects_through_neutral_relation_fields() -> None:
    evidence = KnowledgeEvidence(
        relations=RelationEvidence(
            test_targets=(
                TestTargetEvidence(
                    target_source="../services/historyService.js",
                    binding="service",
                    source_symbol="tests/history.test.js",
                    target_symbol="listHistory",
                    import_line=4,
                    call_line=18,
                    resolution="dynamic_import_binding",
                ),
            )
        )
    )

    projected = SolrProjectionCompiler().compile(_document(evidence)).to_solr()

    assert projected["relation_types"] == ["tests"]
    assert projected["relation_targets"] == ["../services/historyservice.js"]
    assert projected["relation_tokens"] == [
        "tests:../services/historyservice.js"
    ]


def test_derived_tested_by_projects_as_navigation_relation() -> None:
    evidence = KnowledgeEvidence(
        relations=RelationEvidence(
            tested_by=(
                TestedByEvidence(
                    test_source="../tests/history.test.js",
                    derived_from="repository://example/repo/tests/history.test.js",
                    binding="service",
                    target_symbol="listHistory",
                    import_line=4,
                    call_line=18,
                ),
            )
        )
    )

    projected = SolrProjectionCompiler().compile(_document(evidence)).to_solr()

    assert projected["relation_types"] == ["tested_by"]
    assert projected["relation_targets"] == ["../tests/history.test.js"]
    assert projected["relation_tokens"] == [
        "tested_by:../tests/history.test.js"
    ]


def test_missing_relation_evidence_keeps_p3_channels_empty() -> None:
    projected = SolrProjectionCompiler().compile(
        _document(KnowledgeEvidence())
    ).to_solr()

    assert projected["relation_types"] == []
    assert projected["relation_targets"] == []
    assert projected["relation_tokens"] == []


def test_p3_schema_exposes_searchable_stored_relation_fields() -> None:
    schema_path = (
        Path(__file__).parents[1] / "infra" / "solr" / "configset" / "conf" / "schema.xml"
    )
    schema = ET.parse(schema_path).getroot()
    fields = {
        str(field.attrib["name"]): field.attrib
        for field in schema.findall("field")
    }

    for name, field_type in _RELATION_SCHEMA_TYPES.items():
        assert fields[name]["type"] == field_type
        assert fields[name]["indexed"] == "true"
        assert fields[name]["stored"] == "true"
        assert fields[name]["multiValued"] == "true"

