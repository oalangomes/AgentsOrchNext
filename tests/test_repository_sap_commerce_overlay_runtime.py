from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS,
    SapCommerceRepositoryIndexer,
    sap_commerce_overlay_evidence_from_document,
    sap_commerce_spring_evidence_from_document,
    sap_commerce_type_system_evidence_from_document,
)


def _sap_workspace(tmp_path: Path) -> Path:
    config_dir = tmp_path / "hybris" / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "cloudextensions.xml").write_text(
        "<hybrisconfig><extensions><extension name=\"customcore\" /></extensions></hybrisconfig>",
        encoding="utf-8",
    )
    customize = config_dir / "customize"
    customize.mkdir()
    return customize


def test_default_sap_runtime_indexes_zul_overlay_as_configuration(tmp_path: Path) -> None:
    customize = _sap_workspace(tmp_path)
    source = (
        customize
        / "modules"
        / "base-commerce"
        / "promotionsbackoffice"
        / "resources"
        / "cockpitng"
        / "view.zul"
    )
    source.parent.mkdir(parents=True)
    source.write_text("<zk><label value=\"Promotion\"/></zk>", encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-overlay-zul",
    )
    documents = [
        item
        for item in runtime.indexer.index(tmp_path).documents
        if item.path == source.relative_to(tmp_path).as_posix()
    ]

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    assert "*.zul" in runtime.indexer.config.include_patterns
    assert documents
    assert {item.knowledge_type for item in documents} == {"configuration"}
    for document in documents:
        overlay = sap_commerce_overlay_evidence_from_document(document)
        assert overlay is not None
        assert overlay.target_kind == "module-tree"
        assert overlay.module_group == "base-commerce"
        assert overlay.module_extension == "promotionsbackoffice"
        assert overlay.target_bin_path.endswith("resources/cockpitng/view.zul")


def test_items_and_spring_semantics_keep_overlay_evidence_together(tmp_path: Path) -> None:
    customize = _sap_workspace(tmp_path)
    items = (
        customize
        / "modules"
        / "telco-pack"
        / "tuadatamodel"
        / "resources"
        / "tuadatamodel-items.xml"
    )
    items.parent.mkdir(parents=True)
    items.write_text(
        """<items><itemtypes>
  <itemtype code="CustomAgreement" extends="Item"/>
</itemtypes></items>""",
        encoding="utf-8",
    )
    spring = (
        customize
        / "custom"
        / "acme"
        / "acmecore"
        / "resources"
        / "acmecore"
        / "acmecore-spring.xml"
    )
    spring.parent.mkdir(parents=True)
    spring.write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="overlayService" class="com.acme.OverlayService"/>
</beans>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-overlay-semantic",
    )
    result = runtime.indexer.index(tmp_path)

    item_document = next(item for item in result.documents if item.symbols == ("CustomAgreement",))
    assert sap_commerce_type_system_evidence_from_document(item_document) is not None
    item_overlay = sap_commerce_overlay_evidence_from_document(item_document)
    assert item_overlay is not None
    assert item_overlay.module_group == "telco-pack"
    assert item_overlay.module_extension == "tuadatamodel"

    spring_document = next(item for item in result.documents if item.symbols == ("overlayService",))
    assert sap_commerce_spring_evidence_from_document(spring_document) is not None
    spring_overlay = sap_commerce_overlay_evidence_from_document(spring_document)
    assert spring_overlay is not None
    assert spring_overlay.target_tree == "custom"
    assert spring_overlay.module_extension is None


def test_binary_and_sensitive_customize_sources_are_excluded_even_with_broad_include(
    tmp_path: Path,
) -> None:
    customize = _sap_workspace(tmp_path)
    jar = customize / "modules" / "platform" / "example" / "lib" / "custom.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"PK synthetic jar bytes SECRET_JAR_PAYLOAD")
    key = customize / "modules" / "platform" / "example" / "security" / "secret.jks"
    key.parent.mkdir(parents=True)
    key.write_bytes(b"SECRET_KEYSTORE_PAYLOAD")
    safe = customize / "modules" / "platform" / "example" / "resources" / "safe.properties"
    safe.parent.mkdir(parents=True)
    safe.write_text("visible.setting=true", encoding="utf-8")

    indexer = SapCommerceRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/commerce",
            revision="rev-overlay-binary",
            include_patterns=("*",),
        )
    )
    result = indexer.index(tmp_path)
    indexed_paths = {item.path for item in result.documents}
    rendered = "\n".join(item.content for item in result.documents)

    assert safe.relative_to(tmp_path).as_posix() in indexed_paths
    assert jar.relative_to(tmp_path).as_posix() not in indexed_paths
    assert key.relative_to(tmp_path).as_posix() not in indexed_paths
    assert "SECRET_JAR_PAYLOAD" not in rendered
    assert "SECRET_KEYSTORE_PAYLOAD" not in rendered
    assert set(SAP_COMMERCE_UNSUPPORTED_BINARY_EXCLUDE_PATTERNS).issubset(
        set(indexer.config.exclude_patterns)
    )
