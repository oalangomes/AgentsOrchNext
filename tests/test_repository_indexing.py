from __future__ import annotations

import inspect
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.knowledge.repository import indexing as repository_indexing
from agentsorch.knowledge.repository import safe_scan as safe_repository_scan
from agentsorch.knowledge.repository.indexing import (
    ClassificationRule,
    RepositoryIndexConfig,
    RepositoryIndexer,
    SymbolExtractor,
    SymbolSpan,
    TechnicalRoleRule,
)
from agentsorch.knowledge.repository.structure import (
    SourceStructure,
    StructuralSymbolSpan,
    default_structural_symbol_extractors,
)


FIXED_TIME = "2026-08-13T12:00:00+00:00"


def _config(**overrides: object) -> RepositoryIndexConfig:
    values: dict[str, object] = {
        "repository": "acme/widgets",
        "branch": "main",
        "revision": "abc123",
    }
    values.update(overrides)
    return RepositoryIndexConfig(**values)  # type: ignore[arg-type]


def _indexer(
    config: RepositoryIndexConfig | None = None,
    *,
    symbol_extractors: dict[str, SymbolExtractor] | None = None,
) -> RepositoryIndexer:
    return RepositoryIndexer(
        config or _config(),
        symbol_extractors=symbol_extractors,
        clock=lambda: FIXED_TIME,
        timer=lambda: 1.0,
    )


def test_index_is_deterministic_ordered_and_preserves_provenance(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "z.py").write_text(
        "def first():\n    return 1\n\ndef second():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Widgets\n", encoding="utf-8")

    first = _indexer().index(tmp_path)
    second = _indexer().index(tmp_path)

    assert first.documents == second.documents
    assert [item.path for item in first.documents] == ["README.md", "src/z.py", "src/z.py"]
    assert [item.id for item in first.documents] == [item.id for item in second.documents]
    assert [item.checksum for item in first.documents] == [
        item.checksum for item in second.documents
    ]
    for document in first.documents:
        assert document.source_ref.startswith("repository://acme/widgets/")
        assert "abc123" not in document.source_ref
        assert document.chunk_ref.startswith(document.source_ref + "#")
        assert document.provenance.source_ref == document.source_ref
        assert document.provenance.chunk_ref == document.chunk_ref
        assert document.provenance.repository == "acme/widgets"
        assert document.provenance.revision == "abc123"
        assert document.provenance.path == document.path
        assert document.provenance.line_start == document.line_start
        assert document.provenance.line_end == document.line_end
        assert document.line_start <= document.line_end


def test_classifies_code_tests_documentation_and_configuration(tmp_path: Path) -> None:
    for directory in ("src", "tests", "web/__tests__"):
        (tmp_path / directory).mkdir(parents=True)
    (tmp_path / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_app.py").write_text("def test_app(): pass\n", encoding="utf-8")
    (tmp_path / "web" / "__tests__" / "view.spec.ts").write_text(
        "export const ok = true;\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# Read me\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("pytest\n", encoding="utf-8")

    result = _indexer().index(tmp_path)
    by_path = {document.path: document.knowledge_type for document in result.documents}

    assert by_path == {
        "README.md": "documentation",
        "pyproject.toml": "configuration",
        "requirements-dev.txt": "configuration",
        "src/app.py": "code",
        "tests/test_app.py": "tests",
        "web/__tests__/view.spec.ts": "tests",
    }
    assert result.telemetry.documents_by_knowledge_type == {
        "code": 1,
        "configuration": 2,
        "documentation": 1,
        "tests": 2,
    }


def test_classification_rules_are_replaceable(tmp_path: Path) -> None:
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "scenario.py").write_text("scenario = True\n", encoding="utf-8")
    config = _config(
        classification_rules=(ClassificationRule("specs/**", "acceptance_tests"),)
    )

    result = _indexer(config).index(tmp_path)

    assert result.documents[0].knowledge_type == "acceptance_tests"


def test_python_symbols_drive_chunks_and_technical_role(tmp_path: Path) -> None:
    (tmp_path / "service.py").write_text(
        "@decorator\n"
        "class PaymentService:\n"
        "    def run(self):\n"
        "        return True\n"
        "\n"
        "async def dispatch():\n"
        "    return None\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)

    assert [(item.symbols, item.symbol_types) for item in result.documents] == [
        (("PaymentService",), ("class",)),
        (("dispatch",), ("function",)),
    ]
    assert result.documents[0].line_start == 1
    assert result.documents[0].line_end == 4
    assert result.documents[0].technical_role == "service"
    assert result.documents[1].line_start == 6


def test_generic_technical_role_taxonomy_is_deterministic_and_portable(
    tmp_path: Path,
) -> None:
    fixtures = {
        "src/OrderController.java": ("class OrderController {}\n", "controller"),
        "src/DefaultOrderService.java": ("class DefaultOrderService {}\n", "service"),
        "src/OrderRepository.java": ("class OrderRepository {}\n", "repository"),
        "src/InvoiceMapper.java": ("class InvoiceMapper {}\n", "mapper"),
        "src/PaymentClient.java": ("class PaymentClient {}\n", "client"),
        "src/CleanupJob.java": ("class CleanupJob {}\n", "job"),
        "src/CheckoutStrategy.java": ("class CheckoutStrategy {}\n", "strategy"),
        "src/order_controller.py": ("value = True\n", "controller"),
        "src/orderController.ts": ("export const value = true;\n", "controller"),
        "src/OrderController.cs": ("class OrderController {}\n", "controller"),
        "tests/DefaultOrderServiceTest.java": ("class DefaultOrderServiceTest {}\n", "test"),
        "config/application.yml": ("application: true\n", "configuration"),
        "src/LegacyThing.java": ('const text = "service history process";\n', None),
    }
    for relative, (content, _) in fixtures.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    result = _indexer().index(tmp_path)
    roles = {document.path: document.technical_role for document in result.documents}

    assert roles == {relative: expected for relative, (_, expected) in fixtures.items()}
    assert result.telemetry.documents_by_technical_role == {
        "client": 1,
        "configuration": 1,
        "controller": 4,
        "job": 1,
        "mapper": 1,
        "repository": 1,
        "service": 1,
        "strategy": 1,
        "test": 1,
        "unknown": 1,
    }


def test_technical_role_rules_remain_ordered_and_replaceable(tmp_path: Path) -> None:
    (tmp_path / "CustomBoundary.py").write_text("value = True\n", encoding="utf-8")
    config = _config(
        technical_role_rules=(TechnicalRoleRule("Boundary", "adapter"),),
    )

    result = _indexer(config).index(tmp_path)

    assert result.documents[0].technical_role == "adapter"


def test_symbol_and_non_symbol_regions_have_unique_stable_identities(
    tmp_path: Path,
) -> None:
    (tmp_path / "module.py").write_text(
        "VERSION = 1\n"
        "\n"
        "def foo():\n"
        "    return 1\n"
        "\n"
        "SETTING = True\n"
        "\n"
        "def bar():\n"
        "    return 2\n"
        "\n"
        "main()\n",
        encoding="utf-8",
    )

    first = _indexer().index(tmp_path)
    second = _indexer().index(tmp_path)
    discriminators = [
        str(document.metadata["chunk_discriminator"]) for document in first.documents
    ]

    assert discriminators == [
        "lines:region:0:segment:0",
        "symbol:function:foo:occurrence:0:segment:0",
        "lines:region:1:segment:0",
        "symbol:function:bar:occurrence:0:segment:0",
        "lines:region:2:segment:0",
    ]
    assert len({document.chunk_ref for document in first.documents}) == len(first.documents)
    assert len({document.id for document in first.documents}) == len(first.documents)
    assert [document.id for document in second.documents] == [
        document.id for document in first.documents
    ]


def test_colocated_js_bindings_share_one_chunk_and_keep_stable_arrow_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "values.js").write_text(
        "export const alpha = 1, beta = 2;\n"
        "export const getUser = async (id) => repository.findById(id);\n",
        encoding="utf-8",
    )
    indexer = _indexer(symbol_extractors=default_structural_symbol_extractors())

    first = indexer.index(tmp_path)
    second = indexer.index(tmp_path)

    assert [item.symbols for item in first.documents] == [
        ("alpha", "beta"),
        ("getUser",),
    ]
    assert [item.symbol_types for item in first.documents] == [
        ("constant", "constant"),
        ("function",),
    ]
    assert first.documents[0].evidence.symbol is not None
    assert first.documents[0].evidence.symbol.name == "alpha"
    assert first.documents[1].metadata["chunk_discriminator"] == (
        "symbol:function:getUser:occurrence:0:segment:0"
    )
    assert [item.id for item in first.documents] == [item.id for item in second.documents]


def test_large_js_constant_uses_existing_bounded_overlap_without_duplicates(
    tmp_path: Path,
) -> None:
    content = "export const CONFIG = {\n" + "".join(
        f"  key{number}: value{number},\n" for number in range(1, 25)
    ) + "};\n"
    (tmp_path / "config.js").write_text(content, encoding="utf-8")
    indexer = _indexer(
        _config(max_chunk_lines=10, chunk_overlap_lines=2),
        symbol_extractors=default_structural_symbol_extractors(),
    )

    result = indexer.index(tmp_path)

    assert [(item.line_start, item.line_end) for item in result.documents] == [
        (1, 10),
        (9, 18),
        (17, 26),
    ]
    assert all(item.symbols == ("CONFIG",) for item in result.documents)
    assert len({item.id for item in result.documents}) == 3
    assert len({item.chunk_ref for item in result.documents}) == 3
    assert len(
        {str(item.metadata["chunk_discriminator"]) for item in result.documents}
    ) == 3


def test_partially_overlapping_symbol_spans_fail_closed(tmp_path: Path) -> None:
    class UnsafeExtractor:
        def extract(self, content: str) -> tuple[SymbolSpan, ...]:
            assert content
            return (
                SymbolSpan("first", "function", 1, 3),
                SymbolSpan("second", "function", 2, 4),
            )

    (tmp_path / "unsafe.go").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")

    with pytest.raises(ValueError, match="partially overlapping symbol spans"):
        _indexer(symbol_extractors={"go": UnsafeExtractor()}).index(tmp_path)


def test_rich_extractor_overlap_falls_back_to_reproducible_line_chunks(
    tmp_path: Path,
) -> None:
    class UnsafeRichExtractor:
        def extract(self, content: str) -> tuple[SymbolSpan, ...]:
            assert content
            return (
                SymbolSpan("first", "class", 1, 3),
                SymbolSpan("second", "class", 2, 4),
            )

        def extract_structure(
            self,
            content: str,
            *,
            path: str | None = None,
        ) -> SourceStructure:
            assert content and path
            symbols = (
                StructuralSymbolSpan("first", "class", 1, 3),
                StructuralSymbolSpan("second", "class", 2, 4),
            )
            return SourceStructure(
                language="go",
                symbols=symbols,
                chunk_symbols=symbols,
            )

    (tmp_path / "unsafe.go").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    indexer = _indexer(
        _config(max_chunk_lines=2, chunk_overlap_lines=0),
        symbol_extractors={"go": UnsafeRichExtractor()},
    )

    first = indexer.index(tmp_path)
    second = indexer.index(tmp_path)

    assert [(item.line_start, item.line_end) for item in first.documents] == [(1, 2), (3, 4)]
    assert all(item.symbols == () for item in first.documents)
    assert first.documents == second.documents


def test_duplicate_chunk_discriminator_fails_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "module.py").write_text("first = 1\nsecond = 2\n", encoding="utf-8")

    def duplicate_chunks(
        content: str,
        *,
        symbols: tuple[SymbolSpan, ...],
        max_lines: int,
        overlap: int,
    ) -> tuple[repository_indexing._Chunk, ...]:
        assert content and max_lines and not symbols and overlap >= 0
        return (
            repository_indexing._Chunk("duplicate", "first = 1\n", 1, 1, ()),
            repository_indexing._Chunk("duplicate", "second = 2\n", 2, 2, ()),
        )

    monkeypatch.setattr(repository_indexing, "_chunks", duplicate_chunks)

    with pytest.raises(
        ValueError,
        match=r"duplicate chunk_ref.*repository='acme/widgets'.*path='module.py'.*discriminator='duplicate'",
    ):
        _indexer().index(tmp_path)


def test_duplicate_document_id_fails_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    monkeypatch.setattr(repository_indexing, "_stable_id", lambda prefix, value: "duplicate")

    with pytest.raises(
        ValueError,
        match=r"duplicate KnowledgeDocument id.*repository='acme/widgets'.*id='duplicate'",
    ):
        _indexer().index(tmp_path)


def test_unsupported_language_uses_reproducible_line_chunks(tmp_path: Path) -> None:
    content = "".join(f"line {number}\n" for number in range(1, 11))
    (tmp_path / "main.go").write_text(content, encoding="utf-8")
    config = _config(max_chunk_lines=4, chunk_overlap_lines=1)

    first = _indexer(config).index(tmp_path)
    second = _indexer(config).index(tmp_path)

    assert [(item.line_start, item.line_end) for item in first.documents] == [
        (1, 4),
        (4, 7),
        (7, 10),
    ]
    assert all(item.language == "go" for item in first.documents)
    assert all(item.symbols == () for item in first.documents)
    assert first.documents == second.documents


def test_invalid_python_falls_back_without_breaking_indexing(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    result = _indexer().index(tmp_path)

    assert len(result.documents) == 1
    assert result.documents[0].symbols == ()
    assert result.documents[0].metadata["symbol_extractor"] == "PythonSymbolExtractor"


def test_symbol_extractor_is_pluggable(tmp_path: Path) -> None:
    class GoExtractor:
        def extract(self, content: str) -> tuple[SymbolSpan, ...]:
            assert "func Serve" in content
            return (SymbolSpan("Serve", "function", 1, 3),)

    (tmp_path / "server.go").write_text(
        "func Serve() {\n    return\n}\n", encoding="utf-8"
    )

    result = _indexer(symbol_extractors={"go": GoExtractor()}).index(tmp_path)

    assert result.documents[0].symbols == ("Serve",)
    assert result.documents[0].symbol_types == ("function",)
    assert result.documents[0].metadata["symbol_extractor"] == "GoExtractor"


def test_indexer_reuses_safe_scan_exclusions_limits_and_symlink_rejection(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    for directory in ("node_modules", "generated"):
        (root / directory).mkdir()
        (root / directory / "skip.py").write_text("ignored = True\n", encoding="utf-8")
    (root / "visible.py").write_text("value = 1\n", encoding="utf-8")
    (root / "large.py").write_text("x" * 21, encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("secret = True\n", encoding="utf-8")
    (root / "linked.py").symlink_to(outside)

    result = _indexer(_config(max_file_bytes=20)).index(root)

    assert [item.path for item in result.documents] == ["visible.py"]
    assert result.telemetry.skip_reasons == {
        "excluded": 2,
        "max_file_bytes": 1,
        "unsafe_path_or_symlink": 1,
    }
    assert result.telemetry.truncated_files == 1
    assert result.telemetry.scan_truncated is True
    assert result.telemetry.files_discovered == 5
    assert result.telemetry.files_evaluated == 5
    assert result.telemetry.files_read == 1
    assert result.telemetry.files_indexed == 1
    assert result.telemetry.files_skipped == 4
    assert result.telemetry.files_unvisited_due_to_truncation == 0
    assert result.telemetry.scan_traversal_complete is True
    assert result.telemetry.removal_detection_complete is False
    assert result.telemetry.removal_detection_blockers == ("unsafe_path_or_symlink",)


def test_indexer_rejects_discovered_parent_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    indexer = _indexer()
    initial = indexer.index(tmp_path)
    monkeypatch.setattr(
        safe_repository_scan,
        "_repository_paths",
        lambda workspace: ("a.py", "../b.py"),
    )

    result = indexer.index(tmp_path, previous_documents=initial.documents)

    assert [document.path for document in result.documents] == ["a.py"]
    assert not result.changes.removed
    assert result.telemetry.skip_reasons == {"invalid_path": 1}
    assert result.changes.removal_detection_complete is False
    assert result.telemetry.removal_detection_complete is False
    assert result.telemetry.removal_detection_blockers == ("invalid_path",)


def test_incremental_add_update_remove_and_unchanged(tmp_path: Path) -> None:
    source = tmp_path / "service.py"
    source.write_text(
        "def alpha():\n    return 1\n\ndef beta():\n    return 2\n", encoding="utf-8"
    )
    indexer = _indexer()
    initial = indexer.index(tmp_path)
    assert len(initial.changes.added) == 2

    same = indexer.index(tmp_path, previous_documents=initial.documents)
    assert len(same.changes.unchanged) == 2
    assert not same.changes.added
    assert not same.changes.updated
    assert not same.changes.removed

    source.write_text(
        "def alpha():\n    return 1\n\ndef beta():\n    return 3\n", encoding="utf-8"
    )
    changed = indexer.index(tmp_path, previous_documents=same.documents)
    assert len(changed.changes.updated) == 2
    assert not changed.changes.unchanged
    assert all(
        update.previous_document_id == update.document.id for update in changed.changes.updated
    )

    (tmp_path / "new.py").write_text("value = 1\n", encoding="utf-8")
    added = indexer.index(tmp_path, previous_documents=changed.documents)
    assert [item.path for item in added.changes.added] == ["new.py"]
    assert len(added.changes.unchanged) == 2

    source.unlink()
    removed = indexer.index(tmp_path, previous_documents=added.documents)
    assert len(removed.changes.removed) == 2
    assert {item.path for item in removed.changes.removed} == {"service.py"}
    assert [item.path for item in removed.changes.unchanged] == ["new.py"]


def test_incremental_diff_identifies_removed_chunks_from_changed_source(tmp_path: Path) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("".join(f"line {number}\n" for number in range(1, 8)), encoding="utf-8")
    indexer = _indexer(_config(max_chunk_lines=3, chunk_overlap_lines=0))
    initial = indexer.index(tmp_path)
    assert len(initial.documents) == 3

    source.write_text("line 1 changed\nline 2\n", encoding="utf-8")
    changed = indexer.index(tmp_path, previous_documents=initial.documents)

    assert len(changed.changes.updated) == 1
    assert len(changed.changes.removed) == 2
    assert not changed.changes.added
    assert all(item.source_ref == initial.documents[0].source_ref for item in changed.changes.removed)


def test_incomplete_scan_never_treats_unvisited_sources_as_removed(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("c = 3\n", encoding="utf-8")
    initial = _indexer().index(tmp_path)

    limited = _indexer(_config(max_files=1)).index(
        tmp_path, previous_documents=initial.documents
    )

    assert limited.telemetry.scan_truncated is True
    assert limited.telemetry.removal_detection_complete is False
    assert limited.changes.removal_detection_complete is False
    assert not limited.changes.removed
    assert [item.path for item in limited.changes.unchanged] == ["a.py"]
    assert limited.telemetry.files_discovered == 3
    assert limited.telemetry.files_evaluated == 2
    assert limited.telemetry.files_read == 1
    assert limited.telemetry.files_skipped == 1
    assert limited.telemetry.files_unvisited_due_to_truncation == 1
    assert limited.telemetry.scan_traversal_complete is False
    assert limited.telemetry.removal_detection_blockers == ("max_files",)


@pytest.mark.parametrize("failure_reason", ["io_error", "changed_or_oversized"])
def test_transient_read_failure_never_becomes_removal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_reason: str,
) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    indexer = _indexer()
    initial = indexer.index(tmp_path)
    original_read = safe_repository_scan._read_regular_file

    def fail_b(path: Path, *, limit: int) -> bytes | None:
        if path.name != "b.py":
            return original_read(path, limit=limit)
        if failure_reason == "io_error":
            raise OSError("transient read failure")
        return None

    monkeypatch.setattr(safe_repository_scan, "_read_regular_file", fail_b)

    current = indexer.index(tmp_path, previous_documents=initial.documents)

    assert [item.path for item in current.documents] == ["a.py"]
    assert not current.changes.removed
    assert current.changes.removal_detection_complete is False
    assert current.telemetry.removal_detection_complete is False
    assert current.telemetry.removal_detection_blockers == (failure_reason,)
    assert current.telemetry.files_discovered == 2
    assert current.telemetry.files_evaluated == 2
    assert current.telemetry.files_read == 1
    assert current.telemetry.files_skipped == 1
    assert current.telemetry.files_unvisited_due_to_truncation == 0


def test_total_byte_limit_never_removes_unobserved_sources(tmp_path: Path) -> None:
    for name, content in (("a.py", "a = 1\n"), ("b.py", "b = 2\n"), ("c.py", "c = 3\n")):
        (tmp_path / name).write_text(content, encoding="utf-8")
    initial = _indexer().index(tmp_path)

    limited = _indexer(_config(max_total_bytes=len(b"a = 1\n"))).index(
        tmp_path, previous_documents=initial.documents
    )

    assert not limited.changes.removed
    assert limited.changes.removal_detection_complete is False
    assert limited.telemetry.removal_detection_blockers == ("max_total_bytes",)
    assert limited.telemetry.files_discovered == 3
    assert limited.telemetry.files_evaluated == 2
    assert limited.telemetry.files_read == 1
    assert limited.telemetry.files_unvisited_due_to_truncation == 1


def test_intentionally_excluded_source_can_be_removed(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    initial = _indexer().index(tmp_path)

    excluded = _indexer(_config(exclude_patterns=("b.py",))).index(
        tmp_path, previous_documents=initial.documents
    )

    assert excluded.changes.removal_detection_complete is True
    assert [item.path for item in excluded.changes.removed] == ["b.py"]
    assert excluded.telemetry.removal_detection_blockers == ()
    assert excluded.telemetry.files_discovered == 2
    assert excluded.telemetry.files_evaluated == 2
    assert excluded.telemetry.files_read == 1
    assert excluded.telemetry.files_skipped == 1
    assert excluded.telemetry.files_unvisited_due_to_truncation == 0


@pytest.mark.parametrize(
    ("config", "skip_reason"),
    [
        (_config(include_patterns=("a.py",)), "not_included"),
        (_config(max_file_bytes=10), "max_file_bytes"),
    ],
)
def test_intentionally_ineligible_source_can_be_removed(
    tmp_path: Path,
    config: RepositoryIndexConfig,
    skip_reason: str,
) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 'content exceeding limit'\n", encoding="utf-8")
    initial = _indexer().index(tmp_path)

    current = _indexer(config).index(tmp_path, previous_documents=initial.documents)

    assert [item.path for item in current.changes.removed] == ["b.py"]
    assert current.changes.removal_detection_complete is True
    assert current.telemetry.removal_detection_blockers == ()
    assert current.telemetry.skip_reasons == {skip_reason: 1}


def test_unsafe_path_never_becomes_removal(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    source = tmp_path / "b.py"
    source.write_text("b = 2\n", encoding="utf-8")
    indexer = _indexer()
    initial = indexer.index(tmp_path)

    source.unlink()
    outside = tmp_path.parent / f"{tmp_path.name}-outside.py"
    outside.write_text("secret = True\n", encoding="utf-8")
    source.symlink_to(outside)
    current = indexer.index(tmp_path, previous_documents=initial.documents)

    assert [item.path for item in current.documents] == ["a.py"]
    assert not current.changes.removed
    assert current.changes.removal_detection_complete is False
    assert current.telemetry.removal_detection_blockers == ("unsafe_path_or_symlink",)


def test_unknown_skip_reason_never_becomes_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("b = 2\n", encoding="utf-8")
    indexer = _indexer()
    initial = indexer.index(tmp_path)
    original_scan = repository_indexing.scan_repository_text

    def scan_with_unknown_reason(*args: object, **kwargs: object) -> object:
        scan = original_scan(*args, **kwargs)  # type: ignore[arg-type]
        return replace(
            scan,
            sources=tuple(source for source in scan.sources if source.relative != "b.py"),
            skipped={**scan.skipped, "future_reason": 1},
        )

    monkeypatch.setattr(repository_indexing, "scan_repository_text", scan_with_unknown_reason)

    current = indexer.index(tmp_path, previous_documents=initial.documents)

    assert [item.path for item in current.documents] == ["a.py"]
    assert not current.changes.removed
    assert current.changes.removal_detection_complete is False
    assert current.telemetry.removal_detection_blockers == ("future_reason",)


def test_revision_change_preserves_identity_without_semantic_update(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("value = 1\n", encoding="utf-8")
    initial = _indexer(_config(revision="rev-1")).index(tmp_path)

    changed = _indexer(_config(revision="rev-2")).index(
        tmp_path, previous_documents=initial.documents
    )

    before = initial.documents[0]
    after = changed.documents[0]
    assert after.source_ref == before.source_ref
    assert after.chunk_ref == before.chunk_ref
    assert after.id == before.id
    assert after.revision == "rev-2"
    assert after.provenance.revision == "rev-2"
    assert not changed.changes.updated
    assert [item.id for item in changed.changes.unchanged] == [before.id]
    assert not changed.changes.removed


def test_content_change_across_revision_keeps_id_and_updates(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("value = 1\n", encoding="utf-8")
    initial = _indexer(_config(revision="rev-1")).index(tmp_path)

    source.write_text("value = 2\n", encoding="utf-8")
    changed = _indexer(_config(revision="rev-2")).index(
        tmp_path, previous_documents=initial.documents
    )

    before = initial.documents[0]
    update = changed.changes.updated[0]
    assert update.previous_document_id == before.id
    assert update.document.id == before.id
    assert update.document.checksum != before.checksum
    assert not changed.changes.added
    assert not changed.changes.removed


def test_dirty_worktree_content_change_keeps_id_and_updates(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("value = 1\n", encoding="utf-8")
    indexer = _indexer(_config(revision="same-head"))
    initial = indexer.index(tmp_path)

    source.write_text("value = 2\n", encoding="utf-8")
    changed = indexer.index(tmp_path, previous_documents=initial.documents)

    assert len(changed.changes.updated) == 1
    assert changed.changes.updated[0].previous_document_id == initial.documents[0].id
    assert changed.changes.updated[0].document.id == initial.documents[0].id
    assert changed.changes.updated[0].document.checksum != initial.documents[0].checksum


def test_rename_changes_logical_source_identity(tmp_path: Path) -> None:
    original = tmp_path / "a.py"
    original.write_text("value = 1\n", encoding="utf-8")
    indexer = _indexer()
    initial = indexer.index(tmp_path)

    original.rename(tmp_path / "b.py")
    renamed = indexer.index(tmp_path, previous_documents=initial.documents)

    assert [item.path for item in renamed.changes.added] == ["b.py"]
    assert [item.path for item in renamed.changes.removed] == ["a.py"]
    assert renamed.changes.added[0].source_ref != initial.documents[0].source_ref
    assert renamed.changes.added[0].id != initial.documents[0].id


def test_result_and_telemetry_are_backend_neutral_and_serializable(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("value = 1\n", encoding="utf-8")

    result = _indexer().index(tmp_path)
    mapping = result.to_mapping()
    module_source = inspect.getsource(repository_indexing).casefold()

    assert mapping["repository"] == "acme/widgets"
    assert mapping["documents"]
    assert mapping["changes"]
    assert mapping["telemetry"]
    assert not hasattr(result, "lexical_identifier_observations")
    assert result.documents[0].evidence.lexical.exact_identifiers == ("value",)
    assert mapping["documents"][0]["evidence"]["lexical"] == {
        "exact_identifiers": ["value"]
    }
    assert set(result.documents[0].metadata) == {
        "chunk_discriminator",
        "chunk_strategy",
        "source_checksum",
        "source_size_bytes",
        "symbol_extractor",
    }
    assert "lexical_identifiers" not in result.documents[0].metadata
    assert "evidence" not in result.documents[0].metadata
    assert result.telemetry.added == 1
    assert result.telemetry.updated == 0
    assert result.telemetry.removed == 0
    assert result.telemetry.duration_ms == 0
    assert "solr" not in module_source
    assert "contextresolver" not in module_source


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"max_files": 0}, "limits must be positive"),
        ({"max_chunk_lines": 4, "chunk_overlap_lines": 4}, "chunk_overlap_lines"),
        ({"include_patterns": ()}, "include_patterns"),
    ],
)
def test_config_rejects_unsafe_or_invalid_limits(
    overrides: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _config(**overrides)


def test_incremental_scope_rejects_documents_from_another_repository(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("value = 1\n", encoding="utf-8")
    foreign = _indexer(_config(repository="other/project")).index(tmp_path)

    with pytest.raises(ValueError, match="another repository"):
        _indexer().index(tmp_path, previous_documents=foreign.documents)


def test_test_source_derives_dynamic_import_test_target_across_chunks(tmp_path: Path) -> None:
    test_path = tmp_path / "src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js"
    test_path.parent.mkdir(parents=True)
    test_path.write_text(
        "const service = await import(\n"
        "  '../services/medicationUsageHistoryService.js'\n"
        ");\n"
        "\n"
        "describe('history', () => {\n"
        "  it('lists history', async () => {\n"
        "    await service.listMedicationUsages({});\n"
        "  });\n"
        "});\n",
        encoding="utf-8",
    )
    production_path = tmp_path / "src/runtime/pluginLoader.js"
    production_path.parent.mkdir(parents=True, exist_ok=True)
    production_path.write_text(
        "const plugin = await import('./plugin.js');\n"
        "plugin.execute();\n",
        encoding="utf-8",
    )
    indexer = _indexer(symbol_extractors=default_structural_symbol_extractors())

    result = indexer.index(tmp_path)

    test_documents = [
        item for item in result.documents if item.path == test_path.relative_to(tmp_path).as_posix()
    ]
    targets = [
        target
        for document in test_documents
        for target in document.evidence.relations.test_targets
    ]
    assert len(targets) == 1
    assert targets[0].target_source == "../services/medicationUsageHistoryService.js"
    assert targets[0].target_symbol == "listMedicationUsages"
    assert targets[0].binding == "service"
    assert targets[0].resolution == "dynamic_import_binding"
    assert any(document.knowledge_type == "tests" for document in test_documents)

    production_documents = [
        item for item in result.documents if item.path == "src/runtime/pluginLoader.js"
    ]
    assert production_documents
    assert all(
        not document.evidence.relations.test_targets
        for document in production_documents
    )


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(
            "const service = await import('./service.js');\n",
            id="unused-dynamic-import",
        ),
        pytest.param(
            "const service = await import('./service.js');\n"
            "function execute(service) {\n"
            "  service.run();\n"
            "}\n",
            id="function-parameter-shadowing",
        ),
        pytest.param(
            "const service = await import('./service.js');\n"
            "class Runner {\n"
            "  execute(service) {\n"
            "    service.run();\n"
            "  }\n"
            "}\n",
            id="method-parameter-shadowing",
        ),
        pytest.param(
            "const service = await import('./service.js');\n"
            "it('shadowed', async ({ service }) => {\n"
            "  service.run();\n"
            "});\n",
            id="inline-arrow-parameter-shadowing",
        ),
        pytest.param(
            "let service = await import('./service.js');\n"
            "service = fallbackService;\n"
            "function execute() {\n"
            "  service.run();\n"
            "}\n",
            id="binding-reassignment",
        ),
        pytest.param(
            "const service = await import('./first.js');\n"
            "service = await import('./second.js');\n"
            "service.run();\n",
            id="ambiguous-dynamic-import-binding",
        ),
        pytest.param(
            "let service = await import('./service.js');\n"
            "service = await import('./service.js');\n"
            "service.run();\n",
            id="same-source-dynamic-reassignment",
        ),
        pytest.param(
            "import('./service.js');\n"
            "service.run();\n",
            id="unbound-dynamic-import",
        ),
    ],
)
def test_unproven_dynamic_import_binding_does_not_create_test_target(
    tmp_path: Path,
    content: str,
) -> None:
    test_path = tmp_path / "src/example/tests/service.test.js"
    test_path.parent.mkdir(parents=True)
    test_path.write_text(content, encoding="utf-8")
    indexer = _indexer(symbol_extractors=default_structural_symbol_extractors())

    result = indexer.index(tmp_path)

    test_documents = [
        item
        for item in result.documents
        if item.path == "src/example/tests/service.test.js"
    ]
    assert test_documents
    assert all(
        not document.evidence.relations.test_targets
        for document in test_documents
    )
    resolved_calls = [
        call
        for document in test_documents
        for call in document.evidence.relations.calls
        if call.callee == "service.run"
    ]
    assert all(
        call.resolution == "syntax" and call.source is None
        for call in resolved_calls
    )


@pytest.mark.parametrize(
    ("filename", "parameter"),
    [
        pytest.param("service.test.js", "{ service }", id="object-shorthand"),
        pytest.param("service.test.js", "{ value: service }", id="object-alias"),
        pytest.param("service.test.js", "[service]", id="array-destructuring"),
        pytest.param(
            "service.test.ts",
            "{ service }: { service: unknown }",
            id="typescript-object-destructuring",
        ),
    ],
)
def test_complex_parameter_binding_fails_closed_for_dynamic_import_resolution(
    tmp_path: Path,
    filename: str,
    parameter: str,
) -> None:
    test_path = tmp_path / "src/example/tests" / filename
    test_path.parent.mkdir(parents=True)
    test_path.write_text(
        "const service = await import('./service.js');\n"
        f"function execute({parameter}) {{\n"
        "  service.run();\n"
        "}\n",
        encoding="utf-8",
    )
    indexer = _indexer(symbol_extractors=default_structural_symbol_extractors())

    result = indexer.index(tmp_path)

    test_documents = [
        item for item in result.documents if item.path == test_path.relative_to(tmp_path).as_posix()
    ]
    assert test_documents
    resolved_calls = [
        call
        for document in test_documents
        for call in document.evidence.relations.calls
        if call.callee == "service.run"
    ]
    assert resolved_calls
    assert all(
        call.resolution == "syntax" and call.source is None
        for call in resolved_calls
    )
    assert all(
        not document.evidence.relations.test_targets
        for document in test_documents
    )
