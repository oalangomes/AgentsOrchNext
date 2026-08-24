from __future__ import annotations

from agentsorch.knowledge.repository.sap_commerce_overlay import (
    SapCommerceOverlayEvidence,
    extract_sap_commerce_overlay_evidence,
)


def test_customize_module_path_maps_losslessly_to_hybris_bin_target() -> None:
    evidence = extract_sap_commerce_overlay_evidence(
        "hybris/config/customize/modules/platform/samlsinglesignon/web/webroot/WEB-INF/security/spring-security-config.xml"
    )

    assert evidence is not None
    assert evidence.target_bin_path == (
        "modules/platform/samlsinglesignon/web/webroot/WEB-INF/security/"
        "spring-security-config.xml"
    )
    assert evidence.target_tree == "modules"
    assert evidence.target_kind == "module-tree"
    assert evidence.module_group == "platform"
    assert evidence.module_extension == "samlsinglesignon"
    assert evidence.operation == "copy-to-bin"


def test_customize_custom_tree_preserves_path_without_guessing_extension_origin() -> None:
    evidence = extract_sap_commerce_overlay_evidence(
        "hybris/config/customize/custom/acme/acmecore/resources/acmecore/acmecore-spring.xml"
    )

    assert evidence is not None
    assert evidence.target_tree == "custom"
    assert evidence.target_kind == "custom-tree"
    assert evidence.target_segments[:3] == ("custom", "acme", "acmecore")
    assert evidence.module_group is None
    assert evidence.module_extension is None


def test_non_authoritative_customize_like_path_is_not_promoted() -> None:
    assert (
        extract_sap_commerce_overlay_evidence(
            "hybris/bin/custom/acme/_CUSTOMIZE_/modules/platform/something.xml"
        )
        is None
    )
    assert extract_sap_commerce_overlay_evidence("config/customize/modules/platform/a.xml") is None


def test_overlay_mapping_round_trip_is_lossless() -> None:
    evidence = extract_sap_commerce_overlay_evidence(
        "hybris/config/customize/modules/base-commerce/promotionsbackoffice/resources/view.zul"
    )

    assert evidence is not None
    assert SapCommerceOverlayEvidence.from_mapping(evidence.to_mapping()) == evidence
