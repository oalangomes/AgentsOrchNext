from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml

from benchmarks.sap_commerce_retrieval.ground_truth import (
    annotation_fingerprint,
    compile_evaluator_annotations,
)


ROOT = Path(__file__).resolve().parents[1]
DEVELOPMENT_GT = (
    ROOT
    / "benchmarks"
    / "sap_commerce_retrieval"
    / "ground_truth"
    / "development.yaml"
)


def _development_spec() -> dict[str, object]:
    payload = yaml.safe_load(DEVELOPMENT_GT.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_development_gt_has_frozen_24_scenario_family_shape() -> None:
    spec = _development_spec()
    scenarios = spec["scenarios"]
    assert isinstance(scenarios, list)

    ids = [str(item["id"]) for item in scenarios]
    families = Counter(str(item["family"]) for item in scenarios)

    assert len(ids) == 24
    assert len(set(ids)) == 24
    assert families == {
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
    assert spec["corpus"] == {
        "repository": "oalangomes/sapcomm",
        "revision": "e16c79ad3179a7286b014d8dde8fe53a134caffa",
    }


def test_development_gt_compiles_to_arm_neutral_evaluator_annotations() -> None:
    annotations = compile_evaluator_annotations(_development_spec())

    assert len(annotations["scenarios"]) == 24
    assert annotations["annotation_fingerprint"] == annotation_fingerprint(
        annotations
    )

    for scenario in annotations["scenarios"].values():
        satisfying = scenario["satisfying_sources"]
        facts = scenario["requirement_facts"]
        assert satisfying
        assert set(satisfying).issubset(facts)
        assert all(facts[requirement_id]["required"] for requirement_id in satisfying)


def test_development_gt_never_requires_sap_representation_as_primary_truth() -> None:
    spec = _development_spec()

    forbidden = {
        "semantic_kind",
        "semantic_namespace",
        "sap_semantic_kind",
        "representation_kind",
        "backend_field",
    }
    for scenario in spec["scenarios"]:
        for requirement in scenario["requirements"]:
            assert forbidden.isdisjoint(requirement)
            assert requirement["fact"]["description"]
            assert requirement["acceptable_sources"]
