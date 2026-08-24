from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_indexing import (
    sap_commerce_spring_evidence_from_document,
)


def test_named_spring_collection_promotes_explicit_references(tmp_path: Path) -> None:
    source = (
        tmp_path
        / "hybris"
        / "bin"
        / "custom"
        / "acme"
        / "core"
        / "resources"
        / "core-spring.xml"
    )
    source.parent.mkdir(parents=True)
    source.write_text(
        """<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:util="http://www.springframework.org/schema/util">
  <util:map id="strategies">
    <entry key="first" value-ref="strategyOne"/>
    <entry key="second" value-ref="strategyTwo"/>
  </util:map>
</beans>""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-spring-collection",
    )
    document = next(
        item
        for item in runtime.indexer.index(tmp_path).documents
        if item.symbols == ("strategies",)
    )

    typed = sap_commerce_spring_evidence_from_document(document)
    assert typed is not None
    assert typed.collection_wiring is not None
    assert typed.collection_wiring.collection_kind == "map"
    assert typed.collection_wiring.references == ("strategyOne", "strategyTwo")
    assert document.evidence.relations.dependencies == ("strategyOne", "strategyTwo")
    assert document.metadata["chunk_strategy"] == "sap-commerce-spring"
