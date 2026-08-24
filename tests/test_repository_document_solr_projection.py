from __future__ import annotations

import io
from pathlib import Path

import openpyxl

from agentsorch.knowledge.backends.solr import SolrDocumentMapper
from agentsorch.knowledge.repository.document_indexing import DocumentRepositoryIndexer
from agentsorch.knowledge.repository.document_policy import RepositoryDocumentIndexPolicy
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig


def test_document_locator_round_trips_through_existing_solr_projection(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Offer Structure"
    worksheet["A1"] = "field"
    worksheet["A2"] = "userRoles"
    payload = io.BytesIO()
    workbook.save(payload)
    workbook.close()
    source = tmp_path / "docs" / "mapping.xlsx"
    source.parent.mkdir(parents=True)
    source.write_bytes(payload.getvalue())

    indexer = DocumentRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-a",
        ),
        document_policy=RepositoryDocumentIndexPolicy(
            enabled=True,
            formats=("xlsx",),
        ),
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.source_type == "repository_document"
    )
    mapper = SolrDocumentMapper()

    record = mapper.to_solr(document)
    restored = mapper.from_solr(record)

    assert record["projection_version"] == mapper.projection_version
    assert restored == document
    assert restored.metadata["document_locator"] == document.metadata["document_locator"]
    assert restored.evidence.section == document.evidence.section
