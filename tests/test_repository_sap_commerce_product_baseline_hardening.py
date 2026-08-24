from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository.git_source import GitRepositorySourceProvider
from agentsorch.knowledge.repository.materialized_runtime import (
    prepare_materialized_repository_index_runtime,
)
from agentsorch.knowledge.repository.sap_commerce_linking import links_from_document
from agentsorch.knowledge.repository.sap_commerce_product_indexing import (
    SapCommerceProductBaselineRepositoryIndexer,
    product_baseline_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_product_source import (
    SapCommerceProductBaselineSourceError,
    SapCommerceProductBaselineSourceProvider,
    sap_commerce_product_source_checksum,
)
from agentsorch.knowledge.repository.sources import RepositorySourceRequest


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _baseline(root: Path) -> None:
    module = (
        root
        / "hybris"
        / "bin"
        / "modules"
        / "commerce-services"
        / "commerceservices"
    )
    _write(
        root / "hybris" / "bin" / "platform" / "resources" / "platform.properties",
        "platform.setting=true\n",
    )
    _write(
        module / "resources" / "commerceservices-items.xml",
        """<items><itemtypes>
  <itemtype code="Product"/>
  <itemtype code="VariantProduct" extends="Product"/>
</itemtypes></items>""",
    )
    _write(
        module / "resources" / "commerceservices-spring.xml",
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="productService" class="de.hybris.platform.commerceservices.ProductService"/>
  <bean id="solrProvider" class="de.hybris.platform.commerceservices.SolrProvider"/>
</beans>""",
    )
    _write(
        module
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
        module
        / "src"
        / "de"
        / "hybris"
        / "platform"
        / "commerceservices"
        / "SolrProvider.java",
        """package de.hybris.platform.commerceservices;

public class SolrProvider {}
""",
    )
    _write(
        module / "resources" / "solr.impex",
        """INSERT_UPDATE SolrIndexedProperty;name[unique=true];fieldValueProvider
;code;solrProvider
""",
    )


def test_product_provider_rejects_symlinked_eligible_source(tmp_path: Path) -> None:
    _baseline(tmp_path)
    target = tmp_path / "real.java"
    target.write_text("public class Real {}\n", encoding="utf-8")
    link = tmp_path / "hybris" / "bin" / "platform" / "resources" / "Linked.java"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable in test environment: {exc}")

    with pytest.raises(SapCommerceProductBaselineSourceError, match="symlinked source file"):
        with SapCommerceProductBaselineSourceProvider().materialize(
            RepositorySourceRequest(source=tmp_path, revision="2211.5")
        ):
            pass


def test_product_checksum_covers_generic_source_kinds_admitted_by_baseline(
    tmp_path: Path,
) -> None:
    _baseline(tmp_path)
    script = tmp_path / "hybris" / "bin" / "platform" / "resources" / "startup.sh"
    makefile = tmp_path / "hybris" / "bin" / "platform" / "Makefile"
    _write(script, "echo first\n")
    _write(makefile, "all:\n\t@echo first\n")
    baseline = sap_commerce_product_source_checksum(tmp_path)

    script.write_text("echo second\n", encoding="utf-8")
    script_changed = sap_commerce_product_source_checksum(tmp_path)
    assert script_changed != baseline

    makefile.write_text("all:\n\t@echo second\n", encoding="utf-8")
    assert sap_commerce_product_source_checksum(tmp_path) != script_changed


def test_product_checksum_change_changes_snapshot_revision_and_canonical_diff(
    tmp_path: Path,
) -> None:
    _baseline(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()

    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as first_materialized:
        first_runtime = prepare_materialized_repository_index_runtime(first_materialized)
        first = first_runtime.indexer.index(tmp_path)

    platform = (
        tmp_path / "hybris" / "bin" / "platform" / "resources" / "platform.properties"
    )
    platform.write_text("platform.setting=false\n", encoding="utf-8")

    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as second_materialized:
        second_runtime = prepare_materialized_repository_index_runtime(second_materialized)
        second = second_runtime.indexer.index(
            tmp_path,
            previous_documents=first.documents,
        )

    assert first_runtime.revision != second_runtime.revision
    assert first_runtime.revision is not None
    assert second_runtime.revision is not None
    assert first_runtime.revision.startswith("2211.5@sha256:")
    assert second_runtime.revision.startswith("2211.5@sha256:")
    assert second.changes.updated or second.changes.added or second.changes.removed

    first_variant = next(
        item for item in first.documents if item.symbols == ("VariantProduct",)
    )
    second_variant = next(
        item for item in second.documents if item.symbols == ("VariantProduct",)
    )
    first_evidence = product_baseline_evidence_from_document(first_variant)
    second_evidence = product_baseline_evidence_from_document(second_variant)
    assert first_evidence is not None
    assert second_evidence is not None
    assert first_evidence.product_version == second_evidence.product_version == "2211.5"
    assert first_evidence.source_checksum != second_evidence.source_checksum


def test_product_baseline_reuses_items_spring_java_and_impex_linking(tmp_path: Path) -> None:
    _baseline(tmp_path)
    provider = SapCommerceProductBaselineSourceProvider()
    with provider.materialize(
        RepositorySourceRequest(source=tmp_path, revision="2211.5")
    ) as materialized:
        runtime = prepare_materialized_repository_index_runtime(materialized)
        result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SapCommerceProductBaselineRepositoryIndexer)

    variant = next(item for item in result.documents if item.symbols == ("VariantProduct",))
    assert any(
        link.kind == "sap-type-reference" and link.target_symbol == "Product"
        for link in links_from_document(variant)
    )

    product_service = next(
        item for item in result.documents if item.symbols == ("productService",)
    )
    assert any(
        link.kind == "spring-bean-class"
        and link.target_symbol == "de.hybris.platform.commerceservices.ProductService"
        for link in links_from_document(product_service)
    )

    solr_header = next(
        item
        for item in result.documents
        if item.symbols == ("INSERT_UPDATE:SolrIndexedProperty",)
    )
    assert any(
        link.kind == "impex-spring-bean-reference" and link.target_symbol == "solrProvider"
        for link in links_from_document(solr_header)
    )


def test_git_provider_materialization_declares_git_revision_scheme(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GitRepositorySourceProvider(cache_root=tmp_path / "cache")
    monkeypatch.setattr(provider, "_ensure_mirror", lambda *args, **kwargs: None)
    monkeypatch.setattr(provider, "_fetch_mirror", lambda *args, **kwargs: None)
    monkeypatch.setattr(provider, "_default_branch", lambda mirror: "main")
    monkeypatch.setattr(provider, "_resolve_revision", lambda mirror, revision: "a" * 40)
    monkeypatch.setattr(provider, "_git_best_effort", lambda args: None)

    def fake_git(args: tuple[str, ...], **kwargs: object) -> str:
        if "worktree" in args and "add" in args:
            Path(args[-2]).mkdir(parents=True)
        return ""

    monkeypatch.setattr(provider, "_git", fake_git)

    with provider.materialize(
        RepositorySourceRequest(source="https://example.invalid/acme/repo.git")
    ) as materialized:
        assert materialized.revision == "a" * 40
        assert materialized.revision_scheme == "git"
        assert materialized.source_checksum is None
