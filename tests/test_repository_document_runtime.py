from __future__ import annotations

import io
from pathlib import Path

import openpyxl

from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime


def _write_workbook(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Mapping"
    worksheet["A1"] = "field"
    worksheet["A2"] = "installationAddress"
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    path.write_bytes(buffer.getvalue())


def test_runtime_keeps_document_sources_disabled_without_explicit_policy(
    tmp_path: Path,
) -> None:
    _write_workbook(tmp_path / "docs" / "mapping.xlsx")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-a",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, DocumentRepositoryIndexer)
    assert runtime.document_policy.enabled is False
    assert runtime.indexer.document_extractors == {}
    assert all(item.source_type != "repository_document" for item in result.documents)


def test_runtime_enables_selected_document_formats_from_separate_policy(
    tmp_path: Path,
) -> None:
    _write_workbook(tmp_path / "docs" / "mapping.xlsx")
    policy = tmp_path / ".agentsorch" / "document-indexing.yaml"
    policy.parent.mkdir(parents=True, exist_ok=True)
    policy.write_text(
        """version: 1
enabled: true
formats:
  - xlsx
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-a",
    )
    result = runtime.indexer.index(tmp_path)

    assert runtime.document_policy.enabled is True
    assert tuple(runtime.indexer.document_extractors) == (".xlsx",)
    assert any(item.source_type == "repository_document" for item in result.documents)
    mapping = runtime.to_mapping()
    assert mapping["indexing"]["document_extractors"] == [".xlsx"]  # type: ignore[index]
    assert mapping["document_policy"]["enabled"] is True  # type: ignore[index]
