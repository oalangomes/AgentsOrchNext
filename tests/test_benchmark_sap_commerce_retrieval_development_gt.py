from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from benchmarks.sap_commerce_retrieval.contracts import source_tree_checksum
from benchmarks.sap_commerce_retrieval.ground_truth import (
    annotation_fingerprint,
    compile_evaluator_annotations,
)


ROOT = Path(__file__).resolve().parents[1]
GT_PATH = (
    ROOT
    / "benchmarks"
    / "sap_commerce_retrieval"
    / "development-ground-truth.json"
)


def _spec() -> dict[str, object]:
    value = json.loads(GT_PATH.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_development_ground_truth_freezes_corpus_and_24_scenarios() -> None:
    spec = _spec()
    corpus = spec["corpus"]

    assert spec["schema_version"] == 1
    assert spec["benchmark_id"] == "sap-commerce-retrieval-v1"
    assert spec["phase"] == "development"
    assert spec["scenario_count"] == 24
    assert corpus == {
        "repository": "oalangomes/sapcomm",
        "revision": "e16c79ad3179a7286b014d8dde8fe53a134caffa",
        "git_root_tree": "11ce9725d9434766847264023576a1c028c2c197",
        "source_corpus_checksum": (
            "sha256:bcb4196e42873f0e9de20c6d126ee792"
            "795957749bb9ee863835d0f4324ea301"
        ),
        "availability": "github",
    }
    assert source_tree_checksum(corpus["git_root_tree"]) == corpus[
        "source_corpus_checksum"
    ]


def test_development_ground_truth_has_frozen_family_distribution() -> None:
    spec = _spec()
    scenarios = spec["scenarios"]
    distribution = Counter(item["family"] for item in scenarios)

    assert distribution == {
        "type-system": 3,
        "spring": 3,
        "impex": 2,
        "occ-api": 3,
        "populator-converter": 3,
        "interceptor": 2,
        "events": 2,
        "sap-solr": 3,
        "cross-source": 3,
    }


def test_development_impex_scenarios_freeze_active_header_sources() -> None:
    spec = _spec()
    scenarios = {item["id"]: item for item in spec["scenarios"]}

    assert "impex-payment-delivery-modes" not in scenarios
    assert scenarios["impex-user-customer-bootstrap"]["requirements"][0][
        "acceptable_sources"
    ] == [
        "hybris/bin/custom/claro/clarocore/resources/clarocore/import/common/user-groups.impex",
        "core-customize/hybris/bin/custom/claro/clarocore/resources/clarocore/import/common/user-groups.impex",
    ]
    assert scenarios["impex-servicelayer-jobs"]["requirements"][0][
        "acceptable_sources"
    ] == [
        "hybris/bin/custom/claro/clarocore/resources/clarocore/import/common/essential-data.impex",
        "core-customize/hybris/bin/custom/claro/clarocore/resources/clarocore/import/common/essential-data.impex",
    ]


def test_development_ground_truth_compiles_without_arm_specific_primary_gt() -> None:
    spec = _spec()

    annotations = compile_evaluator_annotations(spec)

    assert len(annotations["scenarios"]) == 24
    assert annotations["annotation_fingerprint"] == annotation_fingerprint(
        annotations
    )

    for scenario in spec["scenarios"]:
        families = {
            requirement["source_family"]
            for requirement in scenario["requirements"]
            if requirement["required"]
        }
        if scenario["family"] == "cross-source":
            assert len(families) >= 2

        for requirement in scenario["requirements"]:
            assert "semantic_kind" not in requirement
            assert "semantic_namespace" not in requirement
            assert "sap_semantic_kind" not in requirement
            assert requirement["acceptable_sources"]
            assert requirement["anchors"]
            assert len(requirement["anchors"]) == len(set(requirement["anchors"]))
            for source in requirement["acceptable_sources"]:
                assert source.startswith(
                    (
                        "hybris/bin/custom/claro/",
                        "core-customize/hybris/bin/custom/claro/",
                    )
                )


def test_development_scenarios_are_real_engineering_questions_not_find_symbol_prompts() -> None:
    spec = _spec()

    for scenario in spec["scenarios"]:
        demand = scenario["demand"].strip().lower()
        assert demand
        assert not demand.startswith("find ")
        assert not demand.startswith("locate ")
        assert not demand.startswith("where is class ")


def test_cross_source_solr_scenario_freezes_shared_provider_anchor() -> None:
    spec = _spec()
    scenarios = {item["id"]: item for item in spec["scenarios"]}
    scenario = scenarios["cross-product-search-index"]
    requirements = {item["id"]: item for item in scenario["requirements"]}

    assert requirements["product-index"]["anchors"] == [
        "ClaroProduct",
        "claroProductIsDeviceResolver",
    ]
    assert requirements["provider-wiring"]["anchors"] == [
        "claroProductIsDeviceResolver"
    ]
