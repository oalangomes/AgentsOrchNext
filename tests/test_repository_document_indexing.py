from __future__ import annotations

import io
from pathlib import Path

import openpyxl

from agentsorch.knowledge.repository.document_incremental import (
    DocumentAwareGitSolrSynchronizer,
)
from agentsorch.knowledge.repository.document_indexing import (
    DocumentRepositoryIndexer,
    DocumentRepositoryIndexTelemetry,
)
from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.incremental import GitDeltaPlan
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig


def _write_xlsx(path: Path, *, value: str = "userRoles") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Offer Structure"
    worksheet["A1"] = "field"
    worksheet["B1"] = "type"
    worksheet["A2"] = value
    worksheet["B2"] = "string"
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    path.write_bytes(buffer.getvalue())


def _indexer(**policy_overrides: object) -> DocumentRepositoryIndexer:
    values: dict[str, object] = {"enabled": True}
    values.update(policy_overrides)
    return DocumentRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-a",
        ),
        document_policy=RepositoryDocumentIndexPolicy(**values),  # type: ignore[arg-type]
    )


def test_xlsx_becomes_canonical_document_knowledge_with_source_locator(tmp_path: Path) -> None:
    workbook = tmp_path / "business" / "offer-structure.xlsx"
    _write_xlsx(workbook)

    result = _indexer().index(tmp_path)

    documents = [item for item in result.documents if item.path == "business/offer-structure.xlsx"]
    assert len(documents) == 1
    document = documents[0]
    assert document.source_type == "repository_document"
    assert document.language is None
    assert document.knowledge_type == "documentation"
    assert document.evidence.section is not None
    assert document.evidence.section.kind == "xlsx-worksheet-range"
    assert document.evidence.section.name == "'Offer Structure'!A1:B2"
    assert document.metadata["document_locator"] == {
        "format": "xlsx",
        "sheet": "Offer Structure",
        "range": "A1:B2",
        "row_start": 1,
        "row_end": 2,
        "cell_count": 4,
    }
    assert document.metadata["line_coordinate_system"] == "normalized_document_text"
    assert document.provenance.source_checksum.startswith("sha256:")
    assert "A2=userRoles" in document.content

    assert isinstance(result.telemetry, DocumentRepositoryIndexTelemetry)
    source_telemetry = result.telemetry.document_sources
    assert source_telemetry.files_read == 1
    assert source_telemetry.files_extracted == 1
    assert source_telemetry.documents_by_format == {"xlsx": 1}
    assert source_telemetry.complete is True
    assert result.changes.removal_detection_complete is True


def test_document_removal_is_observed_when_scan_and_extraction_are_complete(
    tmp_path: Path,
) -> None:
    workbook = tmp_path / "docs" / "mapping.xlsx"
    _write_xlsx(workbook)
    indexer = _indexer()
    first = indexer.index(tmp_path)
    document_ids = {
        item.id for item in first.documents if item.source_type == "repository_document"
    }

    workbook.unlink()
    second = indexer.index(tmp_path, previous_documents=first.documents)

    assert second.changes.removal_detection_complete is True
    assert {item.id for item in second.changes.removed} == document_ids


def test_invalid_document_blocks_removal_instead_of_deleting_previous_evidence(
    tmp_path: Path,
) -> None:
    workbook = tmp_path / "docs" / "mapping.xlsx"
    _write_xlsx(workbook)
    indexer = _indexer()
    first = indexer.index(tmp_path)

    workbook.write_bytes(b"not-an-xlsx")
    second = indexer.index(tmp_path, previous_documents=first.documents)

    assert second.changes.removal_detection_complete is False
    assert second.changes.removed == ()
    assert "document:invalid_document" in second.telemetry.removal_detection_blockers
    assert second.telemetry.document_sources.extraction_failures == {
        "invalid_document": 1
    }


def test_document_above_max_file_bytes_is_intentionally_excluded_from_current_corpus(
    tmp_path: Path,
) -> None:
    workbook = tmp_path / "docs" / "mapping.xlsx"
    _write_xlsx(workbook)
    max_file_bytes = workbook.stat().st_size + 64
    indexer = _indexer(max_file_bytes=max_file_bytes)
    first = indexer.index(tmp_path)
    previous_ids = {
        item.id for item in first.documents if item.source_type == "repository_document"
    }
    assert previous_ids

    with workbook.open("ab") as stream:
        stream.write(b"x" * 128)
    assert workbook.stat().st_size > max_file_bytes

    second = indexer.index(tmp_path, previous_documents=first.documents)

    assert second.changes.removal_detection_complete is True
    assert {item.id for item in second.changes.removed} == previous_ids
    assert second.telemetry.document_sources.complete is True
    assert second.telemetry.document_sources.skipped["max_file_bytes"] == 1
    assert second.telemetry.document_sources.truncated is True
    assert "max_file_bytes" in second.telemetry.document_sources.truncation_reasons
    assert "document:max_file_bytes" not in second.telemetry.removal_detection_blockers


def test_generated_document_directories_remain_excluded(tmp_path: Path) -> None:
    source = tmp_path / "docs" / "mapping.xlsx"
    generated = tmp_path / "build" / "mapping.xlsx"
    _write_xlsx(source)
    _write_xlsx(generated, value="generatedField")

    result = _indexer().index(tmp_path)

    assert {
        item.path
        for item in result.documents
        if item.source_type == "repository_document"
    } == {"docs/mapping.xlsx"}


def test_document_policy_can_disable_binary_document_ingestion(tmp_path: Path) -> None:
    _write_xlsx(tmp_path / "docs" / "mapping.xlsx")
    indexer = _indexer(enabled=False, include_patterns=(), formats=())

    result = indexer.index(tmp_path)

    assert all(item.source_type != "repository_document" for item in result.documents)
    assert result.telemetry.document_sources.files_eligible == 0
    assert result.telemetry.document_sources.complete is True


def test_document_changes_force_full_scan_before_targeted_delta(tmp_path: Path) -> None:
    indexer = _indexer()
    synchronizer = object.__new__(DocumentAwareGitSolrSynchronizer)
    synchronizer.indexer = indexer
    plan = GitDeltaPlan(
        mode="git-delta",
        base_revision="rev-a",
        current_revision="rev-b",
        changed_paths=("docs/mapping.xlsx",),
    )

    assert synchronizer._index_delta(tmp_path, (), plan) is None
    assert indexer.requires_full_scan_for_paths(("src/service.py",)) is False
