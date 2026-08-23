from __future__ import annotations

from dataclasses import dataclass

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION
from agentsorch.knowledge.repository.documentation import (
    DocumentationEvidence,
    DocumentationParameterEvidence,
    DocumentationThrowsEvidence,
    extract_documentation_evidence,
)
from agentsorch.knowledge.repository.evidence import (
    KnowledgeEvidence,
    build_knowledge_evidence,
    extract_source_structure,
)
from agentsorch.knowledge.repository.index_contract import INDEXING_CONTRACT_VERSION
from agentsorch.knowledge.repository.structure import (
    JavaScriptTypeScriptStructuralExtractor,
    JavaStructuralExtractor,
)


@dataclass(frozen=True)
class _Symbol:
    name: str
    line_start: int
    line_end: int
    qualified_name: str | None = None


def test_jsdoc_extracts_typed_observable_tags_without_raw_text_duplication() -> None:
    source = """/**
 * Convert source references.
 * @param {string} text - Text containing references
 * @param onReferenceClick Callback invoked for references
 * @returns React nodes
 * @throws ReferenceError invalid reference
 * @deprecated
 */
export function convertSourceReferences() {}
"""

    evidence = extract_documentation_evidence(
        "typescript",
        source,
        (_Symbol("convertSourceReferences", 9, 9, "utils.convertSourceReferences"),),
    )

    assert evidence == (
        DocumentationEvidence(
            kind="jsdoc",
            source_symbol="utils.convertSourceReferences",
            line_start=1,
            line_end=8,
            summary="Convert source references.",
            parameters=(
                DocumentationParameterEvidence(
                    name="text",
                    description="Text containing references",
                ),
                DocumentationParameterEvidence(
                    name="onReferenceClick",
                    description="Callback invoked for references",
                ),
            ),
            returns="React nodes",
            throws=(
                DocumentationThrowsEvidence(
                    name="ReferenceError",
                    description="invalid reference",
                ),
            ),
            deprecated=True,
        ),
    )
    mapping = evidence[0].to_mapping()
    assert "raw" not in mapping
    assert "content" not in mapping
    assert "text" not in mapping


def test_documentation_association_is_fail_closed() -> None:
    separated = """/** documented but separated */

export function foo() {}
"""
    ordinary = """/* ordinary comment */
export function foo() {}
"""
    line_comment = """// ordinary comment
export function foo() {}
"""

    assert extract_documentation_evidence(
        "typescript",
        separated,
        (_Symbol("foo", 3, 3),),
    ) == ()
    assert extract_documentation_evidence(
        "typescript",
        ordinary,
        (_Symbol("foo", 2, 2),),
    ) == ()
    assert extract_documentation_evidence(
        "typescript",
        line_comment,
        (_Symbol("foo", 2, 2),),
    ) == ()


def test_colocated_symbols_have_one_documentation_owner_in_source_order() -> None:
    source = """/** Shared declaration documentation. */
export const zeta = 1, alpha = 2;
"""
    symbols = (
        _Symbol("zeta", 2, 2, "module.zeta"),
        _Symbol("alpha", 2, 2, "module.alpha"),
    )

    evidence = extract_documentation_evidence("typescript", source, symbols)

    assert len(evidence) == 1
    assert evidence[0].source_symbol == "module.zeta"


def test_javadoc_with_annotation_is_attached_to_java_method_evidence() -> None:
    source = """package com.example;

public class LancamentoController {
    /**
     * Retorna a listagem de lançamentos de um funcionário.
     * @param funcionarioId identificador do funcionário
     * @return ResponseEntity<Response<LancamentoDto>>
     */
    @Override
    public String listarPorFuncionarioId(Long funcionarioId) {
        return "ok";
    }
}
"""
    extractor = JavaStructuralExtractor()
    structure = extract_source_structure(
        extractor,
        source,
        path="src/main/java/com/example/LancamentoController.java",
    )
    assert structure is not None
    primary = next(item for item in structure.chunk_symbols if item.name == "LancamentoController")

    evidence = build_knowledge_evidence(
        structure,
        primary_symbol=primary,
        discriminator="symbol:LancamentoController:occurrence:1:segment:1",
        strategy="source-symbol",
        chunk_content=source,
        chunk_line_start=1,
    )

    documentation = next(
        item
        for item in evidence.documentation
        if item.source_symbol.endswith("LancamentoController.listarPorFuncionarioId")
    )
    assert documentation.kind == "javadoc"
    assert documentation.summary == "Retorna a listagem de lançamentos de um funcionário."
    assert tuple(item.name for item in documentation.parameters) == ("funcionarioId",)
    assert documentation.returns == "ResponseEntity<Response<LancamentoDto>>"


def test_realistic_ts_jsdoc_is_attached_only_to_its_function() -> None:
    source = """/**
 * Convert source references in text to clickable React elements
 *
 * @param text - Text containing references
 * @param onReferenceClick - Callback when reference is clicked (type, id)
 * @returns React nodes with clickable reference buttons
 */
export function convertSourceReferences(
  text: string,
  onReferenceClick: (type: string, id: string) => void
): unknown {
  return null
}

/** Neighbor documentation. */
export function convertReferencesToMarkdownLinks(text: string): string {
  return text
}
"""
    extractor = JavaScriptTypeScriptStructuralExtractor("typescript")
    structure = extract_source_structure(
        extractor,
        source,
        path="frontend/src/lib/utils/source-references.tsx",
    )
    assert structure is not None
    primary = next(
        item
        for item in structure.chunk_symbols
        if item.name == "convertSourceReferences"
    )

    evidence = build_knowledge_evidence(
        structure,
        primary_symbol=primary,
        discriminator="symbol:convertSourceReferences:occurrence:1:segment:1",
        strategy="source-symbol",
        chunk_content=source,
        chunk_line_start=1,
    )

    assert len(evidence.documentation) == 1
    documentation = evidence.documentation[0]
    assert documentation.kind == "jsdoc"
    assert documentation.source_symbol.endswith("convertSourceReferences")
    assert documentation.summary == "Convert source references in text to clickable React elements"
    assert tuple(item.name for item in documentation.parameters) == (
        "text",
        "onReferenceClick",
    )
    assert documentation.returns == "React nodes with clickable reference buttons"


def test_documentation_mapping_is_backward_compatible() -> None:
    evidence = KnowledgeEvidence(
        documentation=(
            DocumentationEvidence(
                kind="jsdoc",
                source_symbol="module.foo",
                line_start=1,
                line_end=3,
                summary="Document foo.",
            ),
        )
    )

    assert KnowledgeEvidence.from_mapping(evidence.to_mapping()) == evidence
    assert KnowledgeEvidence.from_mapping({}).documentation == ()


def test_documentation_evidence_remains_canonical_without_projection_bump() -> None:
    assert int(INDEXING_CONTRACT_VERSION) >= 10
    assert SOLR_PROJECTION_VERSION == "2"
