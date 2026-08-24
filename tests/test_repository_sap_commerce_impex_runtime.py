from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_impex_evidence_from_document,
)


_IMPEX = """$hProvider=fieldValueProvider
INSERT_UPDATE SolrIndexedProperty; indexedType(identifier)[unique=true]; name[unique=true]; $hProvider; password[default=SECRET_DEFAULT]
; claroType ; code ; providerBean ; SECRET_DATA_ROW
INSERT_UPDATE SolrIndexedProperty; indexedType(identifier)[unique=true]; name[unique=true]
; anotherType ; code2
"""


def _write_sap_workspace(tmp_path: Path) -> Path:
    config_dir = tmp_path / "hybris" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "cloudextensions.xml").write_text(
        "<hybrisconfig><extensions><extension name=\"customcore\" /></extensions></hybrisconfig>",
        encoding="utf-8",
    )
    source = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "customcore"
        / "resources"
        / "solr.impex"
    )
    source.parent.mkdir(parents=True)
    source.write_text(_IMPEX, encoding="utf-8")
    return source


def test_runtime_indexes_impex_as_header_semantic_units_without_data_rows(tmp_path: Path) -> None:
    source = _write_sap_workspace(tmp_path)

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()]

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    assert "*.impex" in runtime.indexer.config.include_patterns
    assert len(documents) == 2
    assert {item.metadata["chunk_strategy"] for item in documents} == {"sap-commerce-impex"}
    assert all(item.language == "impex" for item in documents)
    assert all(item.technical_role == "configuration" for item in documents)
    assert all(item.symbols[0] == "INSERT_UPDATE:SolrIndexedProperty" for item in documents)
    assert all("SECRET_DATA_ROW" not in item.content for item in documents)
    assert all("SECRET_DEFAULT" not in item.content for item in documents)

    first = sap_commerce_impex_evidence_from_document(documents[0])
    assert first is not None
    assert first.item_type == "SolrIndexedProperty"
    assert first.referenced_macros == ("hProvider",)
    assert "fieldValueProvider" in first.column_names


def test_duplicate_impex_headers_keep_distinct_occurrence_identities(tmp_path: Path) -> None:
    source = _write_sap_workspace(tmp_path)

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex-duplicates",
    )
    documents = [
        item
        for item in runtime.indexer.index(tmp_path).documents
        if item.path == source.relative_to(tmp_path).as_posix()
    ]

    assert len({item.id for item in documents}) == 2
    assert len({item.chunk_ref for item in documents}) == 2
    assert any("occurrence:0" in item.chunk_ref for item in documents)
    assert any("occurrence:1" in item.chunk_ref for item in documents)
    for document in documents:
        assert document.provenance.source_checksum == document.metadata["source_checksum"]
        assert document.line_start == document.line_end
