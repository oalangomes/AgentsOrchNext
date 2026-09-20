from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_spring_pack import (
    sap_commerce_spring_evidence_from_document,
)
from agentsorch.knowledge.repository.semantic_indexing import SemanticDocumentRepositoryIndexer


def test_spring_wiring_flows_through_canonical_evidence_and_projection(
    tmp_path: Path,
) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    spring = resources / "catalog-spring.xml"
    spring.write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:context="http://www.springframework.org/schema/context">
  <import resource="classpath:/shared-spring.xml"/>
  <context:component-scan base-package="com.acme.catalog"/>
  <bean id="catalogService" class="com.acme.CatalogService" parent="baseService"
        depends-on="cacheService">
    <property name="dao" ref="catalogDao"/>
    <property name="secret" value="MUST_NOT_ENTER_SEMANTIC_EVIDENCE"/>
    <constructor-arg ref="validator"/>
  </bean>
  <alias name="catalogService" alias="commerceCatalogService"/>
</beans>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-spring",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SemanticDocumentRepositoryIndexer)
    assert [item.indexing_contract_id for item in runtime.indexer.source_interpreters] == [
        "sap.commerce.impex-source"
    ]
    assert [item.indexing_contract_id for item in runtime.indexer.semantic_enrichers] == [
        "sap.commerce.extension-topology",
        "sap.commerce.type-system",
        "sap.commerce.java-role",
        "sap.commerce.java-extension-point",
        "sap.commerce.spring-wiring",
        "sap.commerce.impex-header",
        "sap.commerce.solr-facet-search",
    ]
    assert [item.indexing_contract_id for item in runtime.indexer.corpus_resolvers] == [
        "sap.commerce.exact-cross-source"
    ]

    documents = [item for item in result.documents if item.path.endswith("catalog-spring.xml")]
    assert documents
    semantic_documents = [
        (document, sap_commerce_spring_evidence_from_document(document))
        for document in documents
    ]
    semantic_documents = [
        (document, units)
        for document, units in semantic_documents
        if units is not None
    ]
    assert semantic_documents

    all_units = [unit for _, units in semantic_documents for unit in units]
    assert {unit.evidence.kind for unit in all_units} == {
        "alias",
        "bean",
        "component-scan",
        "import",
    }
    bean_unit = next(unit for unit in all_units if unit.evidence.kind == "bean")
    assert bean_unit.evidence.bean is not None
    assert bean_unit.evidence.bean.name == "catalogService"
    assert bean_unit.evidence.bean.class_name == "com.acme.CatalogService"
    assert bean_unit.evidence.bean.parent == "baseService"
    assert bean_unit.evidence.bean.depends_on == ("cacheService",)
    assert "MUST_NOT_ENTER_SEMANTIC_EVIDENCE" not in str(bean_unit.evidence.to_mapping())

    bean_document = next(
        document
        for document, units in semantic_documents
        if any(unit.evidence.kind == "bean" for unit in units)
    )
    projection = ProjectionV3Compiler().compile(bean_document).to_mapping()
    assert "implemented_by" in projection["relation_types"]
    assert "parent_bean" in projection["relation_types"]
    assert "depends_on" in projection["relation_types"]
    assert "references" in projection["relation_types"]
    assert "com.acme.catalogservice" in projection["relation_targets"]
    assert "baseservice" in projection["relation_targets"]
    assert "cacheservice" in projection["relation_targets"]
    assert "catalogdao" in projection["relation_targets"]
    assert "validator" in projection["relation_targets"]
    assert "implemented_by:com.acme.catalogservice" in projection["relation_tokens"]


def test_spring_evidence_is_scoped_to_each_canonical_chunk(tmp_path: Path) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    beans = "\n".join(
        f'  <bean id="bean{index}" class="com.acme.Bean{index}"/>'
        for index in range(18)
    )
    (resources / "bulk-spring.xml").write_text(
        '<beans xmlns="http://www.springframework.org/schema/beans">\n'
        + beans
        + "\n</beans>\n",
        encoding="utf-8",
    )
    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
chunking:
  max_lines: 7
  overlap_lines: 2
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-spring-chunked",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("bulk-spring.xml")]
    assert len(documents) > 1

    observed: set[str] = set()
    for document in documents:
        units = sap_commerce_spring_evidence_from_document(document)
        if units is None:
            continue
        assert all(document.line_start <= unit.line_start <= document.line_end for unit in units)
        assert len(units) < 18
        observed.update(unit.evidence.symbol_name for unit in units)

    assert observed == {f"bean{index}" for index in range(18)}
