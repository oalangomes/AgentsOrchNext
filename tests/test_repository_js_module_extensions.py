from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.indexing import (
    DEFAULT_INCLUDE_PATTERNS,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors
from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION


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


def test_default_selection_includes_mjs_and_cjs() -> None:
    assert "*.mjs" in DEFAULT_INCLUDE_PATTERNS
    assert "*.cjs" in DEFAULT_INCLUDE_PATTERNS


def test_mjs_uses_existing_javascript_structure_and_lexical_pipeline(tmp_path: Path) -> None:
    target = tmp_path / "tooling/scripts/validate-workspace.mjs"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import { cwd } from 'node:process';\n"
        "import { validateWorkspace } from './workspace-policy.mjs';\n\n"
        "const violations = await validateWorkspace(cwd());\n\n"
        "if (violations.length > 0) {\n"
        "  console.error('workspace invalid');\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    documents = [item for item in result.documents if item.path == target.relative_to(tmp_path).as_posix()]

    assert documents
    assert {item.language for item in documents} == {"javascript"}
    assert {item.knowledge_type for item in documents} == {"code"}
    assert any(item.evidence.symbol and item.evidence.symbol.name == "violations" for item in documents)
    assert all(
        item.metadata["symbol_extractor"] == "JavaScriptTypeScriptStructuralExtractor"
        for item in documents
    )
    assert result.lexical_identifier_observations


def test_cjs_uses_existing_javascript_pipeline_without_inventing_commonjs_exports(
    tmp_path: Path,
) -> None:
    target = tmp_path / "stryker.config.cjs"
    target.write_text(
        "// production mutation configuration\n"
        "const config = { reporters: ['html', 'clear-text'] };\n"
        "module.exports = config;\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    documents = [item for item in result.documents if item.path == "stryker.config.cjs"]

    assert documents
    assert {item.language for item in documents} == {"javascript"}
    assert any(item.evidence.symbol and item.evidence.symbol.name == "config" for item in documents)
    assert all(item.evidence.structure.exports == () for item in documents)
    assert all("production" not in values for values in result.lexical_identifier_observations.values())
    assert all("mutation" not in values for values in result.lexical_identifier_observations.values())


def test_default_extension_expansion_changes_fingerprint_through_config_not_contract_version() -> None:
    current = _indexer()
    legacy_patterns = tuple(
        pattern for pattern in DEFAULT_INCLUDE_PATTERNS if pattern not in {"*.mjs", "*.cjs"}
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
    assert SOLR_PROJECTION_VERSION == "2"
