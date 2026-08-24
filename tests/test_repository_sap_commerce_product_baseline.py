from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrDocumentMapper
from agentsorch.knowledge.repository.materialized_runtime import (
    prepare_materialized_repository_index_runtime,
)
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SapCommerceProductBaselineRepositoryIndexer,
    extract_sap_commerce_product_baseline_evidence,
    product_baseline_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SAP_COMMERCE_PRODUCT_PROVIDER_ID,
    SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
    SapCommerceProductBaselineSourceError,
    SapCommerceProductBaselineSourceProvider,
    sap_commerce_product_source_checksum,
)
from agentsorch.knowledge.repository.sources import RepositorySourceRequest


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _product_distribution(root: Path) -> None:
    _write(
        root / "hybris" / "bin" / "platform" / "resources" / "platform.properties",
        "platform.setting=true\n",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "modules"
        / "commerce-services"
        / "commerceservices"
        / "resources"
        / "commerceservices-items.xml",
        """<items><itemtypes>
  <itemtype code="Product"/>
  <itemtype code="VariantProduct" extends="Product"/>
</itemtypes></items>""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "modules"
        / "commerce-services"
        / "commerceservices"
        / "resources"
        / "commerceservices-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="productService" class="de.hybris.platform.commerceservices.ProductService"/>
</beans>""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "modules"
        / "commerce-services"
        / "commerceservices"
        / "src"
        / "de"
        / "hybris"
        / "platform"
        / "commerceservices"
        / "ProductService.java",
        """package de.hybris.platform.commerceservices;

public class ProductService {}
""",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "ext-commerce"
        / "basecommerce"
        / "resources"
        / "basecommerce.properties",
        "basecommerce.setting=true\n",
    )
    _write(
        root
        / "hybris"
        / "bin"
        / "custom"
        / "customer"
        / "customcore"
        / "resources"
        / "customcore-items.xml",
        "<items><itemtypes><itemtype code=\"MustNotEnterBaseline\"/></itemtypes></items>",
    )


def test_product_provider_materializes_non_git_product_revision_and_checksum(tmp_path: Path) -> None:
    _product_distribution(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()

    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as materialized:
        assert materialized.workspace == tmp_path.resolve()
        assert materialized.repository == "sap-commerce/2211.5"
        assert materialized.branch is None
        assert materialized.revision == "2211.5"
        assert materialized.provider == SAP_COMMERCE_PRODUCT_PROVIDER_ID
        assert materialized.source_ref == "sap-commerce://2211.5"
        assert materialized.revision_scheme == SAP_COMMERCE_PRODUCT_REVISION_SCHEME
        assert materialized.source_checksum is not None
        assert materialized.source_checksum.startswith("sha256:")


def test_product_checksum_ignores_custom_but_changes_with_product_source(tmp_path: Path) -> None:
    _product_distribution(tmp_path)
    baseline = sap_commerce_product_source_checksum(tmp_path)

    _write(
        tmp_path / "hybris" / "bin" / "custom" / "customer" / "customcore" / "Extra.java",
        "public class Extra {}\n",
    )
    assert sap_commerce_product_source_checksum(tmp_path) == baseline

    platform = tmp_path / "hybris" / "bin" / "platform" / "resources" / "platform.properties"
    platform.write_text("platform.setting=false\n", encoding="utf-8")
    assert sap_commerce_product_source_checksum(tmp_path) != baseline


def test_product_provider_rejects_unproven_product_identity(tmp_path: Path) -> None:
    _product_distribution(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()

    with pytest.raises(SapCommerceProductBaselineSourceError, match="requires revision"):
        with provider.materialize(RepositorySourceRequest(source=tmp_path)):
            pass
    with pytest.raises(SapCommerceProductBaselineSourceError, match="do not have Git branches"):
        with provider.materialize(
            RepositorySourceRequest(source=tmp_path, revision="2211.5", branch="main")
        ):
            pass

    empty = tmp_path / "not-product"
    empty.mkdir()
    with pytest.raises(SapCommerceProductBaselineSourceError, match="hybris/bin/platform"):
        with provider.materialize(
            RepositorySourceRequest(source=empty, revision="2211.5")
        ):
            pass


def test_product_path_classification_never_infers_extension_pack_membership() -> None:
    checksum = "sha256:" + "a" * 64

    platform = extract_sap_commerce_product_baseline_evidence(
        "hybris/bin/platform/resources/platform.properties",
        product_version="2211.5",
        source_checksum=checksum,
    )
    module = extract_sap_commerce_product_baseline_evidence(
        "hybris/bin/modules/commerce-services/commerceservices/resources/x.xml",
        product_version="2211.5",
        source_checksum=checksum,
    )
    other = extract_sap_commerce_product_baseline_evidence(
        "hybris/bin/ext-commerce/basecommerce/resources/x.xml",
        product_version="2211.5",
        source_checksum=checksum,
    )

    assert platform is not None
    assert platform.distribution_kind == "platform"
    assert platform.product_tree == "platform"
    assert platform.extension == "platform"

    assert module is not None
    assert module.distribution_kind == "bundled-module"
    assert module.module_group == "commerce-services"
    assert module.extension == "commerceservices"

    assert other is not None
    assert other.distribution_kind == "product-extension-tree"
    assert other.product_tree == "ext-commerce"
    assert other.extension == "basecommerce"
    assert not hasattr(other, "extension_pack")

    assert (
        extract_sap_commerce_product_baseline_evidence(
            "hybris/bin/custom/customer/customcore/resources/x.xml",
            product_version="2211.5",
            source_checksum=checksum,
        )
        is None
    )


def test_materialized_product_runtime_indexes_only_mirrored_product_corpus(tmp_path: Path) -> None:
    _product_distribution(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()

    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as materialized:
        runtime = prepare_materialized_repository_index_runtime(materialized)
        result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SapCommerceProductBaselineRepositoryIndexer)
    assert runtime.repository == "sap-commerce/2211.5"
    assert runtime.branch is None
    assert runtime.revision is not None
    assert runtime.revision.startswith("2211.5@sha256:")
    assert result.revision == runtime.revision
    assert result.documents
    assert all(not item.path.startswith("hybris/bin/custom/") for item in result.documents)
    assert all(item.source_origin == "mirrored" for item in result.documents)
    assert all(item.corpus_purpose == "mixed" for item in result.documents)

    variant = next(item for item in result.documents if item.symbols == ("VariantProduct",))
    variant_baseline = product_baseline_evidence_from_document(variant)
    assert variant_baseline is not None
    assert variant_baseline.product_version == "2211.5"
    assert variant_baseline.distribution_kind == "bundled-module"
    assert variant_baseline.module_group == "commerce-services"
    assert variant_baseline.extension == "commerceservices"

    spring = next(item for item in result.documents if item.symbols == ("productService",))
    spring_baseline = product_baseline_evidence_from_document(spring)
    assert spring_baseline is not None
    assert spring_baseline.extension == "commerceservices"


def test_product_baseline_metadata_round_trips_through_solr_v2(tmp_path: Path) -> None:
    _product_distribution(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()
    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as materialized:
        runtime = prepare_materialized_repository_index_runtime(materialized)
        document = next(
            item
            for item in runtime.indexer.index(tmp_path).documents
            if item.symbols == ("VariantProduct",)
        )

    mapper = SolrDocumentMapper()
    restored = mapper.from_solr(mapper.to_solr(document))

    assert mapper.projection_version == SOLR_PROJECTION_VERSION
    assert restored == document
    assert product_baseline_evidence_from_document(restored) == product_baseline_evidence_from_document(
        document
    )
