from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import (
    JavaScriptTypeScriptStructuralExtractor,
)


def _typescript_indexer() -> RepositoryIndexer:
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/typescript",
            branch="main",
            revision="rev-real-world",
        ),
        symbol_extractors={
            "typescript": JavaScriptTypeScriptStructuralExtractor("typescript")
        },
        clock=lambda: "2026-08-21T00:00:00+00:00",
        timer=lambda: 1.0,
    )


def test_react_multiline_interface_does_not_overlap_following_exported_const(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src/components/neuro-button.tsx"
    source.parent.mkdir(parents=True)
    source.write_text(
        """import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';

const neuroButtonVariants = cva('base', {
  variants: {
    size: { sm: 'small', lg: 'large' },
  },
});

export interface NeuroButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof neuroButtonVariants> {}

export const NeuroButton = React.forwardRef<HTMLButtonElement, NeuroButtonProps>(
  ({ className, ...props }, ref) => (
    <button ref={ref} className={className} {...props} />
  )
);

NeuroButton.displayName = 'NeuroButton';
""",
        encoding="utf-8",
    )

    structure = JavaScriptTypeScriptStructuralExtractor("typescript").extract_structure(
        source.read_text(encoding="utf-8"),
        path="src/components/neuro-button.tsx",
    )

    spans = {
        item.name: (item.line_start, item.line_end)
        for item in structure.chunk_symbols
    }
    assert spans["NeuroButtonProps"] == (10, 12)
    assert spans["NeuroButton"] == (14, 18)
    assert spans["NeuroButtonProps"][1] < spans["NeuroButton"][0]

    result = _typescript_indexer().index(tmp_path)
    documents = [
        item for item in result.documents if item.path == "src/components/neuro-button.tsx"
    ]

    assert documents
    assert any("NeuroButtonProps" in item.symbols for item in documents)
    assert any("NeuroButton" in item.symbols for item in documents)


def test_nested_callback_parameter_does_not_extend_function_into_next_declaration(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src/lib/utils/source-references.tsx"
    source.parent.mkdir(parents=True)
    source.write_text(
        """export type ReferenceType = 'source' | 'note' | 'source_insight'

export function convertSourceReferences(
  text: string,
  onReferenceClick: (type: ReferenceType, id: string) => void
): React.ReactNode {
  onReferenceClick('source', text)
  return text
}

export function convertReferencesToMarkdownLinks(text: string): string {
  const refPattern = /(source_insight|note|source):([a-zA-Z0-9_]+)/g
  return text.replace(refPattern, 'reference')
}
""",
        encoding="utf-8",
    )

    structure = JavaScriptTypeScriptStructuralExtractor("typescript").extract_structure(
        source.read_text(encoding="utf-8"),
        path="src/lib/utils/source-references.tsx",
    )

    spans = {
        item.name: (item.line_start, item.line_end)
        for item in structure.chunk_symbols
    }
    assert spans["convertSourceReferences"] == (3, 9)
    assert spans["convertReferencesToMarkdownLinks"] == (11, 14)
    assert spans["convertSourceReferences"][1] < spans[
        "convertReferencesToMarkdownLinks"
    ][0]

    result = _typescript_indexer().index(tmp_path)
    documents = [
        item
        for item in result.documents
        if item.path == "src/lib/utils/source-references.tsx"
    ]
    assert any("convertSourceReferences" in item.symbols for item in documents)
    assert any(
        "convertReferencesToMarkdownLinks" in item.symbols for item in documents
    )


def test_malformed_multiline_type_header_fails_closed_before_next_declaration() -> None:
    content = """interface Broken
export const safeValue = { enabled: true };
"""

    structure = JavaScriptTypeScriptStructuralExtractor("typescript").extract_structure(
        content,
        path="src/broken.ts",
    )

    assert "Broken" not in {item.name for item in structure.chunk_symbols}
    assert "safeValue" in {item.name for item in structure.chunk_symbols}
