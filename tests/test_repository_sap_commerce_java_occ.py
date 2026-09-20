from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_java import (
    SAP_COMMERCE_OCC_CONTROLLER_ROLE,
    SapCommerceJavaRoleEvidence,
    SapCommerceJavaRoleUnit,
)
from agentsorch.knowledge.repository.sap_commerce_java_pack import (
    SapCommerceJavaRoleCodec,
    sap_commerce_java_role_evidence_from_document,
)


def _write_java(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _runtime_documents(tmp_path: Path):
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-s6",
    )
    return runtime, runtime.indexer.index(tmp_path).documents


def test_java_role_codec_round_trips_and_rejects_noncanonical_payloads() -> None:
    codec = SapCommerceJavaRoleCodec()
    unit = SapCommerceJavaRoleUnit(
        evidence=SapCommerceJavaRoleEvidence(
            symbol="com.acme.occ.OrdersController",
            role=SAP_COMMERCE_OCC_CONTROLLER_ROLE,
            signals=("api-version", "site-channel-restriction"),
            api_version="v2",
        ),
        line_start=7,
        line_end=24,
    )

    payload = codec.to_payload((unit,))

    assert codec.from_payload(payload) == (unit,)

    invalid = {
        "units": [
            {
                "evidence": {
                    "symbol": "com.acme.occ.OrdersController",
                    "role": "occ-controller",
                    "signals": ["site-channel-restriction", "api-version"],
                    "api_version": "v2",
                },
                "line_start": 7,
                "line_end": 24,
            }
        ]
    }
    with pytest.raises(ValueError, match="signals are not canonical"):
        codec.from_payload(invalid)

    invalid_unit = SapCommerceJavaRoleUnit(
        evidence=SapCommerceJavaRoleEvidence(
            symbol="com.acme.occ.OrdersController",
            role=SAP_COMMERCE_OCC_CONTROLLER_ROLE,
            signals=("site-channel-restriction", "api-version"),
            api_version="v2",
        ),
        line_start=7,
        line_end=24,
    )
    with pytest.raises(ValueError, match="signals are not canonical"):
        codec.to_payload((invalid_unit,))


def test_sap_runtime_reuses_generic_java_roles_and_adds_only_occ_specialization(
    tmp_path: Path,
) -> None:
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    _write_java(
        java_root,
        "com/acme/services/DefaultOrderService.java",
        """package com.acme.services;
public class DefaultOrderService {}
""",
    )
    _write_java(
        java_root,
        "com/acme/facades/DefaultOrderFacade.java",
        """package com.acme.facades;
public class DefaultOrderFacade {}
""",
    )
    _write_java(
        java_root,
        "com/acme/occ/OrdersController.java",
        """package com.acme.occ;

import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;
import de.hybris.platform.commercewebservicescommons.annotation.SiteChannelRestriction;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/{baseSiteId}/orders")
@ApiVersion("v2")
public class OrdersController {
    @GetMapping("/{code}")
    @SiteChannelRestriction(allowedSiteChannelsProperty = "api.compatibility.b2c.channels")
    public String getOrder(String baseSiteId, String code) {
        return code;
    }
}
""",
    )

    runtime, documents = _runtime_documents(tmp_path)
    by_name = {
        document.evidence.symbol.name: document
        for document in documents
        if document.evidence.symbol is not None
    }

    assert [item.indexing_contract_id for item in runtime.indexer.semantic_enrichers] == [
        "sap.commerce.extension-topology",
        "sap.commerce.type-system",
        "sap.commerce.java-role",
        "sap.commerce.java-extension-point",
        "sap.commerce.spring-wiring",
        "sap.commerce.impex-header",
        "sap.commerce.solr-facet-search",
    ]
    assert by_name["DefaultOrderService"].technical_role == "service"
    assert by_name["DefaultOrderFacade"].technical_role == "facade"

    controller = by_name["OrdersController"]
    assert controller.technical_role == "controller"
    assert [
        (route.http_method, route.path, route.framework)
        for route in controller.evidence.behavior.routes
    ] == [("GET", "/{baseSiteId}/orders/{code}", "spring-mvc")]

    units = sap_commerce_java_role_evidence_from_document(controller)
    assert units is not None
    assert len(units) == 1
    observed = units[0].evidence
    assert observed.symbol == "com.acme.occ.OrdersController"
    assert observed.role == "occ-controller"
    assert observed.signals == ("api-version", "site-channel-restriction")
    assert observed.api_version == "v2"

    assert sap_commerce_java_role_evidence_from_document(
        by_name["DefaultOrderService"]
    ) is None
    assert sap_commerce_java_role_evidence_from_document(
        by_name["DefaultOrderFacade"]
    ) is None

    projection = ProjectionV3Compiler().compile(controller).to_mapping()
    assert projection["technical_role"] == "controller"
    assert projection["route_methods"] == ["get"]
    assert projection["route_paths"] == ["/{basesiteid}/orders/{code}"]
    assert "semantic_kind:sap.commerce:java-role" in projection["structural_tokens"]
    assert not any(key.startswith("sap_") for key in projection)


def test_generic_spring_controller_without_exact_sap_occ_signal_is_not_promoted(
    tmp_path: Path,
) -> None:
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    _write_java(
        java_root,
        "com/acme/web/PlainController.java",
        """package com.acme.web;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/plain")
public class PlainController {
    @GetMapping("/status")
    public String status() {
        return "ok";
    }
}
""",
    )
    _write_java(
        java_root,
        "com/acme/web/FakeController.java",
        """package com.acme.web;

import com.acme.ApiVersion;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ApiVersion("v2")
public class FakeController {
    @GetMapping("/fake")
    public String fake() {
        return "fake";
    }
}
""",
    )

    _, documents = _runtime_documents(tmp_path)
    controllers = [
        document
        for document in documents
        if document.evidence.symbol is not None
        and document.evidence.symbol.name in {"PlainController", "FakeController"}
    ]

    assert len(controllers) == 2
    assert all(document.technical_role == "controller" for document in controllers)
    assert all(
        sap_commerce_java_role_evidence_from_document(document) is None
        for document in controllers
    )


def test_exact_api_version_on_controller_named_class_without_spring_controller_basis_is_not_occ(
    tmp_path: Path,
) -> None:
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    _write_java(
        java_root,
        "com/acme/web/DetachedController.java",
        """package com.acme.web;

import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;

@ApiVersion("v2")
public class DetachedController {
    public String value() {
        return "detached";
    }
}
""",
    )

    _, documents = _runtime_documents(tmp_path)
    document = next(
        item
        for item in documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "DetachedController"
    )

    assert document.technical_role == "controller"
    assert not document.evidence.behavior.routes
    assert sap_commerce_java_role_evidence_from_document(document) is None


def test_occ_role_is_emitted_once_for_segmented_java_class(tmp_path: Path) -> None:
    policy = tmp_path / ".agentsorch"
    policy.mkdir()
    (policy / "indexing.yaml").write_text(
        """version: 1
chunking:
  max_lines: 8
  overlap_lines: 2
""",
        encoding="utf-8",
    )
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    methods = "\n".join(
        f"""    @GetMapping("/m{index}")
    public String method{index}() {{ return "{index}"; }}"""
        for index in range(12)
    )
    _write_java(
        java_root,
        "com/acme/occ/SegmentedController.java",
        f"""package com.acme.occ;

import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ApiVersion("v2")
public class SegmentedController {{
{methods}
}}
""",
    )

    _, documents = _runtime_documents(tmp_path)
    class_documents = [
        document
        for document in documents
        if document.evidence.symbol is not None
        and document.evidence.symbol.name == "SegmentedController"
    ]

    assert len(class_documents) > 1
    role_documents = [
        document
        for document in class_documents
        if sap_commerce_java_role_evidence_from_document(document) is not None
    ]
    assert len(role_documents) == 1
    assert (
        role_documents[0].line_start
        <= role_documents[0].evidence.symbol.line_start
        <= role_documents[0].line_end
    )


def test_request_mapping_override_is_exact_occ_signal(tmp_path: Path) -> None:
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    _write_java(
        java_root,
        "com/acme/occ/OverrideController.java",
        """package com.acme.occ;

import de.hybris.platform.commerceservices.request.mapping.annotation.RequestMappingOverride;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class OverrideController {
    @GetMapping("/products/{code}")
    @RequestMappingOverride
    public String getProduct(String code) {
        return code;
    }
}
""",
    )

    _, documents = _runtime_documents(tmp_path)
    document = next(
        item
        for item in documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "OverrideController"
    )

    units = sap_commerce_java_role_evidence_from_document(document)
    assert units is not None
    assert units[0].evidence.role == "occ-controller"
    assert units[0].evidence.signals == ("request-mapping-override",)
    assert units[0].evidence.api_version is None


def test_dynamic_api_version_preserves_occ_signal_without_inventing_version(
    tmp_path: Path,
) -> None:
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    _write_java(
        java_root,
        "com/acme/occ/DynamicVersionController.java",
        """package com.acme.occ;

import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ApiVersion(ApiConstants.VERSION)
public class DynamicVersionController {
    public String value() {
        return "dynamic";
    }
}
""",
    )

    _, documents = _runtime_documents(tmp_path)
    document = next(
        item
        for item in documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "DynamicVersionController"
    )

    units = sap_commerce_java_role_evidence_from_document(document)
    assert units is not None
    assert units[0].evidence.signals == ("api-version",)
    assert units[0].evidence.api_version is None
