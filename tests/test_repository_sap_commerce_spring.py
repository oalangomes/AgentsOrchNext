from __future__ import annotations

import json

from agentsorch.knowledge.repository.sap_commerce_spring import (
    SapCommerceSpringEvidence,
    extract_sap_commerce_spring_units,
    render_sap_commerce_spring_unit,
)


_SPRING_XML = """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:context="http://www.springframework.org/schema/context"
       xmlns:int="http://www.springframework.org/schema/integration">
  <import resource="classpath:/acme/shared-spring.xml"/>
  <context:component-scan base-package="com.acme.core, com.acme.facades"/>
  <bean id="targetBean" class="com.acme.Target"/>
  <bean id="serviceBean" class="com.acme.Service" parent="baseService" depends-on="depA, depB">
    <property name="dao" ref="daoBean"/>
    <property name="delegates">
      <list>
        <ref bean="delegateA"/>
        <ref bean="delegateB"/>
      </list>
    </property>
    <property name="password" value="SUPER_SECRET_LITERAL"/>
    <constructor-arg ref="constructorDep"/>
  </bean>
  <alias name="serviceBean" alias="serviceAlias"/>
  <int:service-activator id="activation" ref="serviceBean" input-channel="requests" method="run"/>
</beans>
"""


def test_spring_xml_extracts_structural_wiring_without_literal_values() -> None:
    units = extract_sap_commerce_spring_units(_SPRING_XML)

    assert units is not None
    assert {item.evidence.kind for item in units} == {
        "alias",
        "bean",
        "component-scan",
        "import",
        "namespace-wiring",
    }
    service = next(
        item.evidence for item in units if item.evidence.symbol_name == "serviceBean"
    )
    assert service.bean is not None
    assert service.bean.class_name == "com.acme.Service"
    assert service.bean.parent == "baseService"
    assert service.bean.depends_on == ("depA", "depB")
    assert service.bean.referenced_beans == (
        "baseService",
        "depA",
        "depB",
        "daoBean",
        "delegateA",
        "delegateB",
        "constructorDep",
    )
    rendered = render_sap_commerce_spring_unit(service)
    assert "property_ref dao: daoBean" in rendered
    assert "SUPER_SECRET_LITERAL" not in rendered
    assert "SUPER_SECRET_LITERAL" not in json.dumps(service.to_mapping(), sort_keys=True)


def test_spring_alias_import_component_scan_and_namespace_refs_are_typed() -> None:
    units = extract_sap_commerce_spring_units(_SPRING_XML)

    assert units is not None
    alias = next(item.evidence for item in units if item.evidence.kind == "alias")
    assert alias.alias is not None
    assert alias.alias.name == "serviceBean"
    assert alias.alias.alias == "serviceAlias"
    assert alias.referenced_beans == ("serviceBean",)

    imported = next(item.evidence for item in units if item.evidence.kind == "import")
    assert imported.imported_resource is not None
    assert imported.imported_resource.resource == "classpath:/acme/shared-spring.xml"

    component_scan = next(
        item.evidence for item in units if item.evidence.kind == "component-scan"
    )
    assert component_scan.component_scan is not None
    assert component_scan.component_scan.base_packages == (
        "com.acme.core",
        "com.acme.facades",
    )

    namespace = next(
        item.evidence for item in units if item.evidence.kind == "namespace-wiring"
    )
    assert namespace.namespace_wiring is not None
    assert namespace.namespace_wiring.element == "service-activator"
    assert namespace.namespace_wiring.name == "activation"
    assert namespace.referenced_beans == ("serviceBean",)


def test_spring_evidence_round_trip_is_lossless() -> None:
    units = extract_sap_commerce_spring_units(_SPRING_XML)

    assert units is not None
    for unit in units:
        assert SapCommerceSpringEvidence.from_mapping(unit.evidence.to_mapping()) == unit.evidence
        assert 1 <= unit.line_start <= unit.line_end


def test_spring_xml_rejects_doctype_and_invalid_xml() -> None:
    assert (
        extract_sap_commerce_spring_units(
            '<!DOCTYPE beans SYSTEM "http://example.invalid/beans.dtd">'
            '<beans xmlns="http://www.springframework.org/schema/beans"/>'
        )
        is None
    )
    assert (
        extract_sap_commerce_spring_units(
            '<beans xmlns="http://www.springframework.org/schema/beans"><bean></beans>'
        )
        is None
    )


def test_non_spring_xml_with_spring_filename_signature_does_not_promote() -> None:
    assert extract_sap_commerce_spring_units(
        '<theme><bean id="notSpring" class="com.acme.NotSpring"/></theme>'
    ) == ()


def test_anonymous_spring_beans_keep_explicit_class_identity() -> None:
    units = extract_sap_commerce_spring_units(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean class="com.acme.Anonymous"/>
  <bean class="com.acme.Anonymous"/>
</beans>"""
    )

    assert units is not None
    beans = [item.evidence for item in units if item.evidence.kind == "bean"]
    assert [item.symbol_name for item in beans] == [
        "anonymous:com.acme.Anonymous",
        "anonymous:com.acme.Anonymous",
    ]
    assert all(item.bean is not None and item.bean.identity_kind == "anonymous" for item in beans)


def test_bean_id_and_name_aliases_are_preserved_together() -> None:
    units = extract_sap_commerce_spring_units(
        """<beans xmlns="http://www.springframework.org/schema/beans">
  <bean id="primaryBean" name="aliasOne,aliasTwo" class="com.acme.Named"/>
</beans>"""
    )

    assert units is not None and len(units) == 1
    bean = units[0].evidence.bean
    assert bean is not None
    assert bean.name == "primaryBean"
    assert bean.aliases == ("aliasOne", "aliasTwo")


def test_named_top_level_collections_preserve_refs_at_container_scope() -> None:
    units = extract_sap_commerce_spring_units(
        """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:util="http://www.springframework.org/schema/util">
  <util:map id="strategies">
    <entry key="one" value-ref="strategyOne"/>
    <entry key="two" value-ref="strategyTwo"/>
  </util:map>
  <util:list id="handlers">
    <ref bean="handlerOne"/>
  </util:list>
</beans>"""
    )

    assert units is not None
    by_name = {item.evidence.symbol_name: item.evidence for item in units}
    strategies = by_name["strategies"]
    assert strategies.collection_wiring is not None
    assert strategies.collection_wiring.collection_kind == "map"
    assert strategies.referenced_beans == ("strategyOne", "strategyTwo")
    handlers = by_name["handlers"]
    assert handlers.collection_wiring is not None
    assert handlers.collection_wiring.collection_kind == "list"
    assert handlers.referenced_beans == ("handlerOne",)


def test_unnamed_top_level_collection_does_not_manufacture_identity() -> None:
    units = extract_sap_commerce_spring_units(
        """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:util="http://www.springframework.org/schema/util">
  <util:map>
    <entry key="one" value-ref="strategyOne"/>
  </util:map>
</beans>"""
    )

    assert units == ()
