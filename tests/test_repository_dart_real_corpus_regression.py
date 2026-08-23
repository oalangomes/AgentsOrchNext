from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.dart import DartStructuralExtractor
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def test_dart_constructor_calls_in_top_level_collection_are_not_declarations(
    tmp_path: Path,
) -> None:
    source = """class AiQuickActionDefinition {
  const AiQuickActionDefinition({required this.id});
  final String id;
}

const aiQuickActions = <AiQuickActionDefinition>[
  AiQuickActionDefinition(
    id: 'summary',
  ),
  AiQuickActionDefinition(
    id: 'tasks',
  ),
];

void helper() {}
"""
    (tmp_path / "ai_v2_state.dart").write_text(source, encoding="utf-8")

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/flutter",
            branch="main",
            revision="dart-real-corpus-regression",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    result = indexer.index(tmp_path)

    symbols = [
        item.evidence.symbol.name
        for item in result.documents
        if item.evidence.symbol is not None
    ]
    assert symbols == ["AiQuickActionDefinition", "helper"]

    structure = DartStructuralExtractor().extract_structure(
        source,
        path="lib/src/screens/ai_v2_state.dart",
    )
    assert [item.name for item in structure.chunk_symbols] == [
        "AiQuickActionDefinition",
        "helper",
    ]
    assert not any(
        item.symbol_type == "function" and item.name == "AiQuickActionDefinition"
        for item in structure.symbols
    )
