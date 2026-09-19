from __future__ import annotations

from pathlib import Path

from benchmarks.sap_commerce_s7.calibrate import (
    OracleObservation,
    classify_conformance,
    oracle_observations,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource


def _source(content: str) -> SafeSource:
    payload = content.encode("utf-8")
    return SafeSource(
        path=Path("/tmp/solr.impex"),
        relative="hybris/bin/custom/demo/resources/solr.impex",
        content=content,
        size_bytes=len(payload),
        checksum="sha256:test",
    )


def test_s7_oracle_resolves_safe_macros_and_header_defaults_independently() -> None:
    source = _source(
        """$indexType = DemoIndex
$hIndexType = solrIndexedType(identifier)[unique=true, default=DemoIndex]
$indexLanguages = en,pt

INSERT_UPDATE SolrIndexedType; identifier[unique=true]; type(code); defaultFieldValueProvider
; $indexType; Product; modelAttributesValueResolver

INSERT_UPDATE SolrIndexedProperty; $hIndexType; name[unique=true]; fieldValueProvider
; ; name; productNameResolver

INSERT_UPDATE SolrFacetSearchConfig; name[unique=true]; solrIndexedTypes(identifier); languages(isocode)
; DemoFacetSearch; $indexType; $indexLanguages
"""
    )

    observed = oracle_observations(source)

    assert observed == (
        OracleObservation(
            source=source.relative,
            line=6,
            kind="indexed-type",
            symbol="DemoIndex",
            item_type="Product",
            provider="modelAttributesValueResolver",
        ),
        OracleObservation(
            source=source.relative,
            line=9,
            kind="indexed-property",
            symbol="name",
            owner="DemoIndex",
            provider="productNameResolver",
        ),
        OracleObservation(
            source=source.relative,
            line=12,
            kind="facet-search-config",
            symbol="DemoFacetSearch",
            indexed_types=("DemoIndex",),
        ),
    )


def test_s7_oracle_does_not_promote_dynamic_or_partial_update_values() -> None:
    source = _source(
        """$dynamicType = ${runtime.index.type}
$dynamicProvider = @bean.lookup()

INSERT_UPDATE SolrIndexedProperty; solrIndexedType(identifier); name[unique=true]; fieldValueProvider
; $dynamicType; safeName; $dynamicProvider

UPDATE SolrIndexedProperty; solrIndexedType(identifier); name[unique=true]; displayName[lang=en]
; DemoIndex; safeName; Human label
"""
    )

    observed = oracle_observations(source)

    assert observed == (
        OracleObservation(
            source=source.relative,
            line=5,
            kind="indexed-property",
            symbol="safeName",
        ),
    )


def test_s7_conformance_counts_missing_and_unexpected_without_exposing_identities() -> None:
    expected = (
        OracleObservation(
            source="private/path/solr.impex",
            line=10,
            kind="indexed-type",
            symbol="SecretIndexName",
            item_type="Product",
        ),
        OracleObservation(
            source="private/path/solr.impex",
            line=20,
            kind="indexed-property",
            symbol="privateField",
            owner="SecretIndexName",
        ),
    )
    emitted = (
        expected[0],
        OracleObservation(
            source="another/private/path.impex",
            line=30,
            kind="facet-search-config",
            symbol="UnexpectedPrivateName",
        ),
    )

    payload = classify_conformance(expected=expected, emitted=emitted)

    assert payload["summary"] == {
        "expected_units": 2,
        "emitted_units": 2,
        "missing_units": 1,
        "unexpected_units": 1,
        "mismatches": 2,
    }
    rendered = repr(payload)
    assert "SecretIndexName" not in rendered
    assert "privateField" not in rendered
    assert "UnexpectedPrivateName" not in rendered
    assert "private/path" not in rendered
