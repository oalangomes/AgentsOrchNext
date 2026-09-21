from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_pack import (
    sap_commerce_type_system_evidence_from_document,
)


def _exact_relations(document):
    return tuple(
        relation
        for relation in document.evidence.relations.semantic
        if relation.resolution == "exact-unique"
    )


def _write_java(root: Path, relative: str, package: str, name: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"package {package};\npublic class {name} {{}}\n",
        encoding="utf-8",
    )


def test_runtime_resolves_exact_relations_from_canonical_sap_evidence(
    tmp_path: Path,
) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    (resources / "catalog-items.xml").write_text(
        """<items>
  <itemtypes>
    <itemtype code="BaseType"/>
    <itemtype code="ChildType" extends="BaseType"/>
  </itemtypes>
</items>
""",
        encoding="utf-8",
    )
    (resources / "catalog-spring.xml").write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="targetService" class="com.acme.TargetService"/>
  <bean id="consumerService" class="com.acme.ConsumerService">
    <property name="target" ref="targetService"/>
  </bean>
</beans>
""",
        encoding="utf-8",
    )
    _write_java(
        tmp_path,
        "hybris/bin/custom/catalog/src/com/acme/TargetService.java",
        "com.acme",
        "TargetService",
    )
    _write_java(
        tmp_path,
        "hybris/bin/custom/catalog/src/com/acme/ConsumerService.java",
        "com.acme",
        "ConsumerService",
    )
    (resources / "catalog.impex").write_text(
        """INSERT_UPDATE BaseType[processor=com.acme.TargetService]; code[unique=true]
; MUST_NOT_BECOME_KNOWLEDGE
""",
        encoding="utf-8",
    )

    base_extension = tmp_path / "hybris" / "bin" / "custom" / "base" / "extensioninfo.xml"
    base_extension.parent.mkdir(parents=True)
    base_extension.write_text(
        '<extensioninfo><extension name="custombase"/></extensioninfo>',
        encoding="utf-8",
    )
    orders_extension = tmp_path / "hybris" / "bin" / "custom" / "orders" / "extensioninfo.xml"
    orders_extension.parent.mkdir(parents=True)
    orders_extension.write_text(
        """<extensioninfo><extension name="orders">
  <requires-extension name="custombase"/>
</extension></extensioninfo>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-resolution",
    )
    result = runtime.indexer.index(tmp_path)

    assert [item.indexing_contract_id for item in runtime.indexer.corpus_resolvers] == [
        "sap.commerce.exact-cross-source"
    ]

    items_documents = [
        item for item in result.documents if item.path.endswith("catalog-items.xml")
    ]
    assert any(
        relation.kind == "extends"
        and relation.target == "BaseType"
        and relation.target_document_id
        for document in items_documents
        for relation in _exact_relations(document)
    )

    spring_documents = [
        item for item in result.documents if item.path.endswith("catalog-spring.xml")
    ]
    spring_relations = tuple(
        relation
        for document in spring_documents
        for relation in _exact_relations(document)
    )
    assert any(
        relation.kind == "implemented_by"
        and relation.target == "com.acme.TargetService"
        and relation.target_path.endswith("TargetService.java")
        for relation in spring_relations
    )
    assert any(
        relation.kind == "references"
        and relation.target == "targetService"
        and relation.target_source_ref
        for relation in spring_relations
    )

    impex_document = next(
        item for item in result.documents if item.path.endswith("catalog.impex")
    )
    assert "MUST_NOT_BECOME_KNOWLEDGE" not in impex_document.content
    impex_relations = _exact_relations(impex_document)
    assert any(
        relation.kind == "targets_type" and relation.target == "BaseType"
        for relation in impex_relations
    )
    assert any(
        relation.kind == "uses_processor"
        and relation.target == "com.acme.TargetService"
        and relation.target_path.endswith("TargetService.java")
        for relation in impex_relations
    )

    orders_document = next(
        item for item in result.documents if item.path.endswith("orders/extensioninfo.xml")
    )
    assert any(
        relation.kind == "depends_on"
        and relation.target == "custombase"
        and relation.target_path.endswith("base/extensioninfo.xml")
        for relation in _exact_relations(orders_document)
    )


def test_ambiguous_exact_targets_remain_unresolved(tmp_path: Path) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    (resources / "catalog-spring.xml").write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="service" class="com.acme.DuplicateService"/>
</beans>
""",
        encoding="utf-8",
    )
    _write_java(
        tmp_path,
        "hybris/bin/custom/catalog/src/a/DuplicateService.java",
        "com.acme",
        "DuplicateService",
    )
    _write_java(
        tmp_path,
        "hybris/bin/custom/catalog/src/b/DuplicateService.java",
        "com.acme",
        "DuplicateService",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-ambiguous",
    )
    result = runtime.indexer.index(tmp_path)
    spring_documents = [
        item for item in result.documents if item.path.endswith("catalog-spring.xml")
    ]

    assert any(
        relation.kind == "implemented_by"
        and relation.target == "com.acme.DuplicateService"
        and relation.resolution == "observed"
        for document in spring_documents
        for relation in document.evidence.relations.semantic
    )
    assert not any(
        relation.kind == "implemented_by"
        and relation.target == "com.acme.DuplicateService"
        and relation.resolution == "exact-unique"
        for document in spring_documents
        for relation in document.evidence.relations.semantic
    )


def test_absent_exact_target_remains_unresolved(tmp_path: Path) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    (resources / "catalog-items.xml").write_text(
        """<items>
  <itemtypes>
    <itemtype code="ChildType" extends="MissingType"/>
  </itemtypes>
</items>
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-absent",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("catalog-items.xml")]

    assert any(
        relation.kind == "extends"
        and relation.target == "MissingType"
        and relation.resolution == "observed"
        for document in documents
        for relation in document.evidence.relations.semantic
    )
    assert not any(
        relation.kind == "extends"
        and relation.target == "MissingType"
        for document in documents
        for relation in _exact_relations(document)
    )


def test_chunk_overlap_does_not_create_false_ambiguity(tmp_path: Path) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    lines = ["<items>", "  <itemtypes>"]
    lines.extend(f'    <itemtype code="Filler{index}"/>' for index in range(5))
    lines.append('    <itemtype code="SharedBase"/>')
    lines.extend(f'    <itemtype code="Later{index}"/>' for index in range(6))
    lines.append('    <itemtype code="ChildType" extends="SharedBase"/>')
    lines.extend(("  </itemtypes>", "</items>"))
    (resources / "overlap-items.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
chunking:
  max_lines: 8
  overlap_lines: 2
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-overlap-resolution",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("overlap-items.xml")]

    shared_declarations = 0
    for document in documents:
        units = sap_commerce_type_system_evidence_from_document(document)
        if units is None:
            continue
        shared_declarations += sum(
            unit.evidence.symbol_name == "SharedBase" for unit in units
        )
    assert shared_declarations > 1

    exact = tuple(
        relation
        for document in documents
        for relation in _exact_relations(document)
        if relation.kind == "extends" and relation.target == "SharedBase"
    )
    assert exact
    assert all(relation.target_document_id for relation in exact)
    assert all(relation.target_source_ref for relation in exact)
    assert all(relation.target_path.endswith("overlap-items.xml") for relation in exact)


def test_spring_alias_resolution_is_order_independent_and_fail_closed(
    tmp_path: Path,
) -> None:
    resources = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    resources.mkdir(parents=True)
    (resources / "catalog-spring.xml").write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="targetA" class="com.acme.TargetA"/>
  <bean id="targetB" class="com.acme.TargetB"/>
  <alias name="targetA" alias="middle"/>
  <alias name="middle" alias="downstream"/>
  <alias name="targetB" alias="middle"/>
  <bean id="consumer" class="com.acme.Consumer">
    <property name="dependency" ref="downstream"/>
  </bean>
</beans>
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-alias-order",
    )
    result = runtime.indexer.index(tmp_path)
    spring_documents = [
        item for item in result.documents if item.path.endswith("catalog-spring.xml")
    ]

    assert any(
        relation.kind == "references"
        and relation.target == "downstream"
        and relation.resolution == "observed"
        for document in spring_documents
        for relation in document.evidence.relations.semantic
    )
    assert not any(
        relation.kind == "references"
        and relation.target == "downstream"
        for document in spring_documents
        for relation in _exact_relations(document)
    )
