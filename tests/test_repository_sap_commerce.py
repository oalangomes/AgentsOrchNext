from __future__ import annotations

import json
from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce import (
    SapCommerceEvidence,
    extract_sap_commerce_evidence,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    sap_commerce_topology_evidence_from_document,
)


def test_extract_sap_commerce_project_manifest() -> None:
    content = json.dumps(
        {
            "commerceSuiteVersion": "2211.5",
            "solrVersion": "8.11",
            "extensionPacks": [
                {"name": "hybris-b2ctelco-suite", "version": "2302.0"},
            ],
            "useConfig": {
                "extensions": {"location": "hybris/config/cloudextensions.xml"},
                "properties": [
                    {"location": "hybris/config/project.properties"},
                    {
                        "location": "hybris/config/stage.properties",
                        "persona": "staging",
                    },
                ],
            },
            "storefrontAddons": [
                {
                    "addon": "b2ctelcoaddon",
                    "storefront": "examplestorefront",
                    "template": "yacceleratorstorefront",
                }
            ],
            "aspects": [
                {
                    "name": "api",
                    "webapps": [
                        {"name": "examplewebservices", "contextPath": "/api"},
                    ],
                }
            ],
        }
    )

    observed = extract_sap_commerce_evidence("manifest.json", content)

    assert observed is not None
    assert observed.project_manifest is not None
    manifest = observed.project_manifest
    assert manifest.commerce_suite_version == "2211.5"
    assert manifest.solr_version == "8.11"
    assert [(item.name, item.version) for item in manifest.extension_packs] == [
        ("hybris-b2ctelco-suite", "2302.0")
    ]
    assert manifest.extension_config_location == "hybris/config/cloudextensions.xml"
    assert [(item.location, item.persona) for item in manifest.property_sources] == [
        ("hybris/config/project.properties", None),
        ("hybris/config/stage.properties", "staging"),
    ]
    assert manifest.storefront_addons[0].addon == "b2ctelcoaddon"
    assert manifest.storefront_addons[0].storefront == "examplestorefront"
    assert manifest.aspects[0].name == "api"
    assert manifest.aspects[0].webapps[0].context_path == "/api"


def test_non_sap_asset_manifest_is_not_promoted() -> None:
    content = json.dumps({"files": {"main.js": "main.123.js"}})

    assert extract_sap_commerce_evidence("web/manifest.json", content) is None


def test_local_and_cloud_extension_sets_remain_distinct_and_preserve_declarations() -> None:
    local = """<hybrisconfig>
  <extensions>
    <path dir="${HYBRIS_BIN_DIR}" autoload="false" />
    <extension name="acceleratorcms" />
    <extension name="customcore" />
    <extension name="customcore" />
  </extensions>
</hybrisconfig>"""
    cloud = """<hybrisconfig>
  <extensions>
    <path dir="${HYBRIS_BIN_DIR}" autoload="false" />
    <extension name="acceleratorcms" />
    <extension name="cloudmediaconversion" />
  </extensions>
</hybrisconfig>"""

    local_observed = extract_sap_commerce_evidence("hybris/config/localextensions.xml", local)
    cloud_observed = extract_sap_commerce_evidence("hybris/config/cloudextensions.xml", cloud)

    assert local_observed is not None
    assert local_observed.extension_set is not None
    assert local_observed.extension_set.profile == "local"
    assert local_observed.extension_set.extensions == (
        "acceleratorcms",
        "customcore",
        "customcore",
    )
    assert local_observed.extension_set.paths[0].directory == "${HYBRIS_BIN_DIR}"
    assert local_observed.extension_set.paths[0].autoload is False

    assert cloud_observed is not None
    assert cloud_observed.extension_set is not None
    assert cloud_observed.extension_set.profile == "cloud"
    assert cloud_observed.extension_set.extensions == (
        "acceleratorcms",
        "cloudmediaconversion",
    )


def test_sap_commerce_xml_with_doctype_fails_closed() -> None:
    content = """<!DOCTYPE hybrisconfig SYSTEM "extensions.dtd">
<hybrisconfig><extensions><extension name="customcore" /></extensions></hybrisconfig>"""

    assert extract_sap_commerce_evidence("hybris/config/localextensions.xml", content) is None


def test_extensioninfo_preserves_custom_identity_modules_and_unresolved_dependencies() -> None:
    content = """<extensioninfo>
  <extension name="customcore">
    <requires-extension name="commerceservices" />
    <requires-extension name="customservices" />
    <coremodule generated="true" manager="com.acme.core.Manager" packageroot="com.acme.core" />
    <webmodule jspcompile="false" webroot="/customcore" />
    <meta key="modulegen-name" value="commercewebservices" />
  </extension>
</extensioninfo>"""

    observed = extract_sap_commerce_evidence(
        "hybris/bin/custom/acme/customcore/extensioninfo.xml",
        content,
    )

    assert observed is not None
    assert observed.extension is not None
    extension = observed.extension
    assert extension.name == "customcore"
    assert extension.distribution_kind == "custom"
    assert extension.requires_extensions == ("commerceservices", "customservices")
    assert extension.modules[0].kind == "core"
    assert extension.modules[0].generated is True
    assert extension.modules[0].package_root == "com.acme.core"
    assert extension.modules[1].kind == "web"
    assert extension.modules[1].jsp_compile is False
    assert extension.metadata[0].key == "modulegen-name"
    assert extension.metadata[0].value == "commercewebservices"


def test_extensioninfo_does_not_guess_non_custom_distribution_origin() -> None:
    content = """<extensioninfo>
  <extension name="commercefacades">
    <requires-extension name="commerceservices" />
  </extension>
</extensioninfo>"""

    observed = extract_sap_commerce_evidence(
        "external/baseline/commercefacades/extensioninfo.xml",
        content,
    )

    assert observed is not None
    assert observed.extension is not None
    assert observed.extension.distribution_kind == "unknown"
    assert observed.extension.requires_extensions == ("commerceservices",)


def test_sap_commerce_mapping_round_trip_is_lossless() -> None:
    content = """<hybrisconfig>
  <extensions>
    <extension name="customcore" />
    <extension name="commerceservices" />
  </extensions>
</hybrisconfig>"""
    observed = extract_sap_commerce_evidence("hybris/config/cloudextensions.xml", content)

    assert observed is not None
    restored = SapCommerceEvidence.from_mapping(observed.to_mapping())

    assert restored == observed


def test_sap_commerce_indexer_enriches_canonical_document_without_resolving_origin(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "customcore" / "extensioninfo.xml"
    source.parent.mkdir(parents=True)
    source.write_text(
        """<extensioninfo>
  <extension name="customcore">
    <requires-extension name="commerceservices" />
    <requires-extension name="customservices" />
  </extension>
</extensioninfo>""",
        encoding="utf-8",
    )
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-a",
    )

    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("extensioninfo.xml")]

    assert documents
    for document in documents:
        observed = sap_commerce_topology_evidence_from_document(document)
        assert observed is not None
        assert observed.extension is not None
        assert observed.extension.name == "customcore"
        assert observed.extension.distribution_kind == "custom"
        assert document.evidence.relations.dependencies == (
            "commerceservices",
            "customservices",
        )
        assert "dependency_origin" not in document.metadata


def test_invalid_extensioninfo_remains_plain_repository_knowledge(tmp_path: Path) -> None:
    source = tmp_path / "hybris" / "bin" / "custom" / "acme" / "customcore" / "extensioninfo.xml"
    source.parent.mkdir(parents=True)
    source.write_text("<extensioninfo>", encoding="utf-8")
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch=None,
        revision="rev-a",
    )

    result = runtime.indexer.index(tmp_path)
    document = next(item for item in result.documents if item.path.endswith("extensioninfo.xml"))

    assert sap_commerce_topology_evidence_from_document(document) is None
    assert document.evidence.relations.dependencies == ()
