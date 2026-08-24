from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrDocumentMapper
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_overlay_evidence_from_document,
)


def test_sap_customize_overlay_round_trips_through_existing_solr_projection(
    tmp_path: Path,
) -> None:
    source = (
        tmp_path
        / "hybris"
        / "config"
        / "customize"
        / "modules"
        / "platform"
        / "samlsinglesignon"
        / "resources"
        / "overlay.properties"
    )
    source.parent.mkdir(parents=True)
    source.write_text("safe.setting=true", encoding="utf-8")
    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            branch="main",
            revision="rev-overlay",
        )
    )
    document = next(
        item
        for item in indexer.index(tmp_path).documents
        if item.path == source.relative_to(tmp_path).as_posix()
    )
    mapper = SolrDocumentMapper()

    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert (
        sap_commerce_overlay_evidence_from_document(restored)
        == sap_commerce_overlay_evidence_from_document(document)
    )
