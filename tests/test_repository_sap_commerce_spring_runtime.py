from __future__ import annotations

import json
from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    SapCommerceRepositoryIndexer,
    sap_commerce_spring_evidence_from_document,
)


_SPRING_XML = """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:int="http://www.springframework.org/schema/integration">
  <bean id="daoBean" class="com.acme.Dao"/>
  <bean id="serviceBean" class="com.acme.Service" parent="baseService" depends-on="depA">
    <property name="dao" ref="daoBean"/>
    <property name="password" value="SUPER_SECRET_LITERAL"/>
    <constructor-arg ref="constructorDep"/>
  </bean>
  <alias name="serviceBean" alias="serviceAlias"/>
  <int:service-activator id="activation" ref="serviceBean" method="run"/>
</beans>
"""


def _spring_source(tmp_path: Path) -> Path:
    return (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "core"
        / "resources"
        / "core-spring.xml"
    )


def test_runtime_replaces_generic_spring_chunks_with_semantic_wiring(tmp_path: Path) -> None:
    source = _spring_source(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_text(_SPRING_XML, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-spring",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, SapCommerceRepositoryIndexer)
    documents = [
        item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()
    ]
    assert len(documents) == 4
    assert {item.metadata["chunk_strategy"] for item in documents} == {"sap-commerce-spring"}
    assert {item.symbol_types[0] for item in documents} == {
        "sap-spring-alias",
        "sap-spring-bean",
        "sap-spring-namespace-wiring",
    }
    assert all(item.technical_role == "configuration" for item in documents)
    assert all("SUPER_SECRET_LITERAL" not in item.content for item in documents)
    assert all(
        "SUPER_SECRET_LITERAL" not in json.dumps(item.metadata, sort_keys=True)
        for item in documents
    )


def test_spring_runtime_promotes_only_explicit_bean_references(tmp_path: Path) -> None:
    source = _spring_source(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_text(_SPRING_XML, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-spring",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [
        item for item in result.documents if item.path == source.relative_to(tmp_path).as_posix()
    ]

    service = next(item for item in documents if item.symbols == ("serviceBean",))
    typed = sap_commerce_spring_evidence_from_document(service)
    assert typed is not None
    assert typed.bean is not None
    assert typed.bean.class_name == "com.acme.Service"
    assert service.evidence.relations.dependencies == (
        "baseService",
        "depA",
        "daoBean",
        "constructorDep",
    )
    assert service.provenance.source_checksum == service.metadata["source_checksum"]
    assert service.provenance.path == service.path

    activation = next(item for item in documents if item.symbols == ("activation",))
    activation_typed = sap_commerce_spring_evidence_from_document(activation)
    assert activation_typed is not None
    assert activation_typed.namespace_wiring is not None
    assert activation.evidence.relations.dependencies == ("serviceBean",)


def test_duplicate_anonymous_beans_keep_distinct_occurrence_ids(tmp_path: Path) -> None:
    source = _spring_source(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean class="com.acme.Anonymous"/>
  <bean class="com.acme.Anonymous"/>
</beans>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-anonymous",
    )
    documents = [
        item
        for item in runtime.indexer.index(tmp_path).documents
        if item.path == source.relative_to(tmp_path).as_posix()
    ]

    assert len(documents) == 2
    assert len({item.id for item in documents}) == 2
    assert len({item.chunk_ref for item in documents}) == 2
    assert any("occurrence:0" in item.chunk_ref for item in documents)
    assert any("occurrence:1" in item.chunk_ref for item in documents)


def test_unsafe_spring_xml_falls_back_without_false_spring_semantics(tmp_path: Path) -> None:
    source = _spring_source(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_text(
        '<!DOCTYPE beans SYSTEM "http://example.invalid/beans.dtd"><beans/>',
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-unsafe-spring",
    )
    documents = [
        item
        for item in runtime.indexer.index(tmp_path).documents
        if item.path == source.relative_to(tmp_path).as_posix()
    ]

    assert documents
    assert all(item.metadata["chunk_strategy"] != "sap-commerce-spring" for item in documents)
    assert all(sap_commerce_spring_evidence_from_document(item) is None for item in documents)
