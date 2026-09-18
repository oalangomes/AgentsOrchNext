from __future__ import annotations

from pathlib import Path

from benchmarks.sap_commerce_s5.calibrate import (
    _build_indexer,
    _indexed_source_bytes,
    classify_resolution,
)


def _write_items(path: Path, declarations: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"<items><itemtypes>{declarations}</itemtypes></items>\n",
        encoding="utf-8",
    )


def _run(tmp_path: Path, scope: str):
    indexer = _build_indexer(
        scope=scope,
        repository="example/sap",
        revision="rev-calibration",
        max_files=1_000,
        max_file_bytes=1_000_000,
        max_total_bytes=32_000_000,
    )
    return indexer.index(tmp_path)


def test_calibration_classifies_exact_ambiguous_and_absent_from_canonical_declarations(
    tmp_path: Path,
) -> None:
    custom = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    _write_items(
        custom / "catalog-items.xml",
        """
<itemtype code="UniqueBase"/>
<itemtype code="ChildExact" extends="UniqueBase"/>
<itemtype code="DuplicateBase"/>
<itemtype code="ChildAmbiguous" extends="DuplicateBase"/>
<itemtype code="ChildMissing" extends="MissingBase"/>
""",
    )
    _write_items(
        custom / "duplicate-items.xml",
        '<itemtype code="DuplicateBase"/>',
    )

    result = _run(tmp_path, "custom-only")
    classified = classify_resolution(result.documents)
    type_summary = classified["families"]["type-system"]["summary"]

    assert type_summary == {
        "observations": 3,
        "exact": 1,
        "ambiguous": 1,
        "absent": 1,
        "resolver_mismatches": 0,
        "resolver_false_positives": 0,
        "resolver_false_negatives": 0,
    }


def test_calibration_keeps_scope_as_the_only_authority_variable(tmp_path: Path) -> None:
    custom = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    modules = tmp_path / "hybris" / "bin" / "modules" / "platform" / "base" / "resources"
    _write_items(
        custom / "catalog-items.xml",
        '<itemtype code="CustomChild" extends="ModuleBase"/>',
    )
    _write_items(
        modules / "base-items.xml",
        '<itemtype code="ModuleBase"/>',
    )

    custom_result = _run(tmp_path, "custom-only")
    full_result = _run(tmp_path, "full-checkout")

    custom_summary = classify_resolution(custom_result.documents)["summary"]
    full_summary = classify_resolution(full_result.documents)["summary"]

    assert custom_summary["absent"] == 1
    assert custom_summary["exact"] == 0
    assert custom_summary["resolver_mismatches"] == 0
    assert full_summary["exact"] == 1
    assert full_summary["absent"] == 0
    assert full_summary["resolver_mismatches"] == 0
    assert custom_summary["resolver_false_positives"] == 0
    assert custom_summary["resolver_false_negatives"] == 0
    assert full_summary["resolver_false_positives"] == 0
    assert full_summary["resolver_false_negatives"] == 0


def test_indexed_source_bytes_are_counted_once_per_source(tmp_path: Path) -> None:
    custom = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources"
    _write_items(
        custom / "catalog-items.xml",
        "\n".join(
            f'<itemtype code="Type{index}"/>' for index in range(50)
        ),
    )

    result = _run(tmp_path, "custom-only")
    source_sizes = {
        document.source_ref: document.metadata["source_size_bytes"]
        for document in result.documents
        if isinstance(document.metadata.get("source_size_bytes"), int)
    }

    assert source_sizes
    expected = sum(source_sizes.values())
    assert _indexed_source_bytes(result.documents) == expected
    assert _indexed_source_bytes((*result.documents, *result.documents)) == expected


def test_calibration_spring_alias_oracle_propagates_all_candidates_to_fixed_point(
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

    result = _run(tmp_path, "custom-only")
    classified = classify_resolution(result.documents)
    references = classified["families"]["spring-bean"]["kinds"]["references"]

    assert references["observations"] == 1
    assert references["exact"] == 0
    assert references["ambiguous"] == 1
    assert references["absent"] == 0
    assert references["resolver_mismatches"] == 0
    assert references["resolver_false_positives"] == 0
    assert references["resolver_false_negatives"] == 0
