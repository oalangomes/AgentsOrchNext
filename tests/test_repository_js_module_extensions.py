from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.indexing import (
    DEFAULT_INCLUDE_PATTERNS,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _indexer(config: RepositoryIndexConfig | None = None) -> RepositoryIndexer:
    return RepositoryIndexer(
        config
        or RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-22T23:30:00+00:00",
        timer=lambda: 1.0,
    )


def test_default_selection_includes_js_and_ts_module_variants() -> None:
    assert {"*.mjs", "*.cjs", "*.mts", "*.cts"} <= set(DEFAULT_INCLUDE_PATTERNS)


def test_mjs_uses_existing_javascript_structure_and_lexical_pipeline(tmp_path: Path) -> None:
    target = tmp_path / "tooling/scripts/validate-workspace.mjs"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import { cwd } from 'node:process';\n"
        "import { validateWorkspace } from './workspace-policy.mjs';\n\n"
        "const violations = await validateWorkspace(cwd());\n\n"
        "if (violations.length > 0) {\n"
        "  console.error(`- ${violations.length}`);\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    relative = target.relative_to(tmp_path).as_posix()
    documents = [item for item in result.documents if item.path == relative]

    assert documents
    assert {item.language for item in documents} == {"javascript"}
    assert {item.knowledge_type for item in documents} == {"code"}
    assert any(
        item.evidence.symbol and item.evidence.symbol.name == "violations"
        for item in documents
    )
    assert all(
        item.metadata["symbol_extractor"] == "JavaScriptTypeScriptStructuralExtractor"
        for item in documents
    )
    assert any(item.evidence.lexical.exact_identifiers for item in documents)


def test_cjs_is_indexed_as_javascript_without_inventing_commonjs_exports(
    tmp_path: Path,
) -> None:
    target = tmp_path / "stryker.config.cjs"
    target.write_text(
        "module.exports = {\n"
        "  // Muta apenas código de produção. Evite mutar testes.\n"
        "  reporters: ['html', 'clear-text'],\n"
        "  coverageAnalysis: 'off'\n"
        "};\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    documents = [item for item in result.documents if item.path == "stryker.config.cjs"]

    assert documents
    assert {item.language for item in documents} == {"javascript"}
    assert all(item.evidence.structure.exports == () for item in documents)
    assert all(item.evidence.symbol is None for item in documents)

    identifiers = {
        identifier
        for document in result.documents
        for identifier in document.evidence.lexical.exact_identifiers
    }
    assert {"module", "exports", "reporters", "coverageAnalysis"} <= identifiers
    assert identifiers.isdisjoint({"Muta", "apenas", "código", "produção", "Evite", "testes"})


def test_mts_and_cts_use_existing_typescript_structure_and_lexical_pipeline(
    tmp_path: Path,
) -> None:
    expected_symbols = {
        "module.mts": "esmValue",
        "module.cts": "commonValue",
    }
    for filename, symbol in expected_symbols.items():
        (tmp_path / filename).write_text(
            f"export const {symbol}: string = 'ok';\n",
            encoding="utf-8",
        )

    result = _indexer().index(tmp_path)

    for filename, symbol in expected_symbols.items():
        documents = [item for item in result.documents if item.path == filename]
        assert documents
        assert {item.language for item in documents} == {"typescript"}
        assert any(
            item.evidence.symbol is not None and item.evidence.symbol.name == symbol
            for item in documents
        )
        assert all(
            item.metadata["symbol_extractor"] == "JavaScriptTypeScriptStructuralExtractor"
            for item in documents
        )
        identifiers = {
            identifier
            for item in documents
            for identifier in item.evidence.lexical.exact_identifiers
        }
        assert symbol in identifiers


def test_default_module_extension_expansion_changes_fingerprint_through_config() -> None:
    current = _indexer()
    legacy_patterns = tuple(
        pattern
        for pattern in DEFAULT_INCLUDE_PATTERNS
        if pattern not in {"*.mjs", "*.cjs", "*.mts", "*.cts"}
    )
    legacy = _indexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
            include_patterns=legacy_patterns,
        )
    )

    assert indexing_contract_fingerprint(current) != indexing_contract_fingerprint(legacy)
