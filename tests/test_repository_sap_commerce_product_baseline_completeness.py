from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository import sap_commerce_product_indexing as product_indexing
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SapCommerceProductBaselineRepositoryIndexer,
    sap_commerce_product_baseline_config,
)


def test_product_baseline_rejects_truncated_canonical_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    platform = tmp_path / "hybris" / "bin" / "platform" / "resources"
    platform.mkdir(parents=True)
    (platform / "a.properties").write_text("a=1\n", encoding="utf-8")
    (platform / "b.properties").write_text("b=1\n", encoding="utf-8")

    monkeypatch.setattr(product_indexing, "_PRODUCT_MAX_FILES", 1)
    config = sap_commerce_product_baseline_config(
        repository="sap-commerce/2211.5",
        revision="2211.5@sha256:test",
    )
    indexer = SapCommerceProductBaselineRepositoryIndexer(
        config,
        product_version="2211.5",
        source_checksum="sha256:" + "a" * 64,
    )

    with pytest.raises(ValueError, match="product baseline scan is incomplete"):
        indexer.index(tmp_path)
