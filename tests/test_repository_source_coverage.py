from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.indexing import (
    DEFAULT_EXCLUDE_PATTERNS,
    DEFAULT_INCLUDE_PATTERNS,
    RepositoryIndexConfig,
    RepositoryIndexer,
    SymbolSpan,
)
from agentsorch.knowledge.repository.safe_scan import scan_repository_text
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _config(**overrides: object) -> RepositoryIndexConfig:
    values: dict[str, object] = {
        "repository": "acme/coverage",
        "branch": "main",
        "revision": "coverage123",
    }
    values.update(overrides)
    return RepositoryIndexConfig(**values)  # type: ignore[arg-type]


def test_safe_scan_reports_source_kind_visibility_without_treating_excludes_as_blind_spots(
    tmp_path: Path,
) -> None:
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "main.py").write_text("def run():\n    return True\n", encoding="utf-8")
    (tmp_path / "worker.go").write_text("package main\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Coverage\n", encoding="utf-8")
    (tmp_path / "page.html").write_text("void main() {}\n", encoding="utf-8")
    (tmp_path / "node_modules" / "vendor.js").write_text("vendor();\n", encoding="utf-8")

    scan = scan_repository_text(
        tmp_path,
        include_patterns=DEFAULT_INCLUDE_PATTERNS,
        exclude_patterns=DEFAULT_EXCLUDE_PATTERNS,
        max_files=100,
        max_file_bytes=100_000,
        max_total_bytes=1_000_000,
    )

    assert scan.coverage.discovered_by_source_kind == {
        ".html": 1,
        ".go": 1,
        ".js": 1,
        ".md": 1,
        ".py": 1,
    }
    assert scan.coverage.read_by_source_kind == {
        ".go": 1,
        ".html": 1,
        ".md": 1,
        ".py": 1,
    }
    assert scan.coverage.skipped_by_reason_and_source_kind.get("not_included", {}) == {}
    assert scan.coverage.skipped_by_reason_and_source_kind["excluded"] == {".js": 1}


def test_index_telemetry_separates_structural_capability_from_textual_only_code(
    tmp_path: Path,
) -> None:
    (tmp_path / "main.py").write_text("def run():\n    return True\n", encoding="utf-8")
    (tmp_path / "worker.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Coverage\n", encoding="utf-8")
    (tmp_path / "page.html").write_text("void main() {}\n", encoding="utf-8")

    result = RepositoryIndexer(_config()).index(tmp_path)
    coverage = result.telemetry.source_coverage

    assert coverage.files_read == 4
    assert coverage.files_indexed == 4
    assert coverage.implementation_files_read == 3
    assert coverage.implementation_files_indexed == 3
    assert coverage.implementation_files_structural_capability == 1
    assert coverage.implementation_files_textual_only == 2
    assert coverage.knowledge_files_read == 1
    assert coverage.not_included_by_source_kind == {}
    assert coverage.by_language["python"].structural_capability_files == 1
    assert coverage.by_language["go"].textual_only_implementation_files == 1
    assert coverage.by_language["html"].textual_only_implementation_files == 1
    assert coverage.by_language["markdown"].implementation_files == 0


def test_typescript_module_variants_are_eligible_structural_sources(tmp_path: Path) -> None:
    (tmp_path / "module.mts").write_text(
        "export const esmValue: string = 'ok';\n",
        encoding="utf-8",
    )
    (tmp_path / "module.cts").write_text(
        "export const commonValue: string = 'ok';\n",
        encoding="utf-8",
    )

    result = RepositoryIndexer(
        _config(),
        symbol_extractors=default_structural_symbol_extractors(),
    ).index(tmp_path)
    coverage = result.telemetry.source_coverage

    assert coverage.discovered_by_source_kind == {".cts": 1, ".mts": 1}
    assert coverage.eligible_by_source_kind == {".cts": 1, ".mts": 1}
    assert coverage.read_by_source_kind == {".cts": 1, ".mts": 1}
    assert coverage.not_included_by_source_kind == {}
    assert coverage.files_without_documents_by_source_kind == {}
    assert coverage.by_language["typescript"].structural_capability_files == 2
    assert coverage.by_language["typescript"].files_indexed == 2


def test_custom_extractor_upgrades_language_from_textual_only_to_structural_capability(
    tmp_path: Path,
) -> None:
    class GoExtractor:
        def extract(self, content: str) -> tuple[SymbolSpan, ...]:
            assert content
            return (SymbolSpan("main", "function", 1, 2),)

    (tmp_path / "worker.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")

    result = RepositoryIndexer(_config(), symbol_extractors={"go": GoExtractor()}).index(tmp_path)
    coverage = result.telemetry.source_coverage

    assert coverage.implementation_files_structural_capability == 1
    assert coverage.implementation_files_textual_only == 0
    assert coverage.implementation_files_with_symbol_chunks == 1
    assert coverage.by_language["go"].structural_capability_files == 1


def test_selected_empty_source_is_reported_as_read_but_without_documents(tmp_path: Path) -> None:
    (tmp_path / "empty.py").write_text("", encoding="utf-8")

    result = RepositoryIndexer(_config()).index(tmp_path)
    coverage = result.telemetry.source_coverage

    assert coverage.files_read == 1
    assert coverage.files_indexed == 0
    assert coverage.files_without_documents == 1
    assert coverage.files_without_documents_by_source_kind == {".py": 1}


def test_source_coverage_is_exposed_in_result_mapping_without_version_assumption(
    tmp_path: Path,
) -> None:
    (tmp_path / "worker.go").write_text("package main\n", encoding="utf-8")

    result = RepositoryIndexer(_config()).index(tmp_path)
    payload = result.to_mapping()
    telemetry = payload["telemetry"]
    assert isinstance(telemetry, dict)
    source_coverage = telemetry["source_coverage"]
    assert isinstance(source_coverage, dict)
    assert source_coverage["implementation_files_textual_only"] == 1
