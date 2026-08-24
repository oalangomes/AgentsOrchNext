from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.orchestration import (
    load_repository_orchestration_manifest,
    orchestrate_repository_indexes,
)
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SapCommerceProductBaselineRepositoryIndexer,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SAP_COMMERCE_PRODUCT_PROVIDER_ID,
    SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_orchestration_prepares_builtin_sap_product_baseline_with_source_provenance(
    tmp_path: Path,
) -> None:
    product = tmp_path / "sap-2211"
    _write(
        product / "hybris" / "bin" / "platform" / "resources" / "platform.properties",
        "platform.setting=true\n",
    )
    manifest_path = tmp_path / "repositories.yaml"
    manifest_path.write_text(
        f"""version: 1
purposes:
  sap-product:
    projection:
      backend: solr
      collection: agentsorch-sap-product
repositories:
  - name: sap-commerce-2211
    purpose: sap-product
    revision: 2211.5
    source:
      provider: {SAP_COMMERCE_PRODUCT_PROVIDER_ID}
      path: {product}
""",
        encoding="utf-8",
    )
    manifest = load_repository_orchestration_manifest(manifest_path)

    def runner(item: object) -> object:
        indexer = item.runtime.indexer  # type: ignore[attr-defined]
        assert isinstance(indexer, SapCommerceProductBaselineRepositoryIndexer)
        result = indexer.index(item.materialized.workspace)  # type: ignore[attr-defined]
        return {
            "documents": len(result.documents),
            "revision": result.revision,
        }

    payload = orchestrate_repository_indexes(manifest, runner=runner)  # type: ignore[arg-type]

    assert payload["status"] == "succeeded"
    repositories = payload["repositories"]
    assert isinstance(repositories, list)
    assert len(repositories) == 1
    prepared = repositories[0]
    assert prepared["status"] == "succeeded"
    assert prepared["source"]["provider"] == SAP_COMMERCE_PRODUCT_PROVIDER_ID
    assert prepared["source"]["source_ref"] == "sap-commerce://2211.5"
    assert prepared["source"]["revision_scheme"] == SAP_COMMERCE_PRODUCT_REVISION_SCHEME
    checksum = prepared["source"]["source_checksum"]
    assert isinstance(checksum, str)
    assert checksum.startswith("sha256:")
    assert prepared["repository"]["id"] == "sap-commerce/2211.5"
    assert prepared["repository"]["branch"] is None
    runtime_revision = prepared["repository"]["revision"]
    assert isinstance(runtime_revision, str)
    assert runtime_revision.startswith("2211.5@sha256:")
    assert prepared["result"]["documents"] >= 1
    assert prepared["result"]["revision"] == runtime_revision
