from __future__ import annotations

from copy import deepcopy

import pytest

from benchmarks.sap_commerce_retrieval.contracts import (
    GENERIC_ARM,
    SAP_ARM,
    SapBenchmarkContractError,
    compare_arm_controls,
    controls_from_mapping,
    source_tree_checksum,
)
from benchmarks.sap_commerce_retrieval.ground_truth import (
    annotation_fingerprint,
    compile_evaluator_annotations,
)


def _controls(arm: str) -> dict[str, object]:
    return {
        "arm": arm,
        "corpus_repository": "oalangomes/sapcomm",
        "corpus_revision": "e16c79ad3179a7286b014d8dde8fe53a134caffa",
        "source_corpus_checksum": "a" * 64,
        "canonical_corpus_checksum": (
            ("1" if arm == GENERIC_ARM else "2") * 64
        ),
        "backend": "solr",
        "retrieval_mode": "hybrid",
        "lexical_enabled": True,
        "dense_enabled": True,
        "hybrid_enabled": True,
        "fusion_strategy": "rrf",
        "rrf_k": 60,
        "candidate_budget": 80,
        "index_max_files": 65_000,
        "index_max_file_bytes": 1_000_000,
        "index_max_total_bytes": 512_000_000,
        "embedding_provider": "ollama",
        "embedding_model": "embeddinggemma",
        "embedding_request_batch_size": 32,
        "embedding_timeout_seconds": 120,
        "embedding_serializer": "projection-v3",
        "projection_version": "3",
        "projection_fingerprint": "sha256:" + "b" * 64,
        "runtime_config_fingerprint": "sha256:" + "c" * 64,
        "context_budget": 4096,
        "reranking_enabled": False,
        "inference_enabled": False,
        "executor_enabled": False,
        "active_knowledge_packs": (
            []
            if arm == GENERIC_ARM
            else [{"id": "sap.commerce", "version": "8"}]
        ),
        "indexing_fingerprint": (
            "sha256:" + ("d" if arm == GENERIC_ARM else "e") * 64
        ),
    }


def test_source_tree_checksum_is_deterministic_and_indexing_independent() -> None:
    assert source_tree_checksum("11ce9725d9434766847264023576a1c028c2c197") == (
        "sha256:bcb4196e42873f0e9de20c6d126ee792795957749bb9ee863835d0f4324ea301"
    )
    with pytest.raises(SapBenchmarkContractError):
        source_tree_checksum("not-a-git-tree")


def test_g0_g1_pair_is_comparable_only_for_declared_treatment_difference() -> None:
    generic = controls_from_mapping(_controls(GENERIC_ARM))
    sap = controls_from_mapping(_controls(SAP_ARM))

    verdict = compare_arm_controls(generic, sap)

    assert verdict["status"] == "comparable"
    assert verdict["reasons"] == []
    assert verdict["allowed_arm_differences"] == [
        "arm",
        "active_knowledge_packs",
        "indexing_fingerprint",
        "canonical_corpus_checksum",
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("backend", "opensearch"),
        ("rrf_k", 61),
        ("candidate_budget", 81),
        ("index_max_files", 64_999),
        ("index_max_total_bytes", 511_999_999),
        ("embedding_model", "other-model"),
        ("embedding_request_batch_size", 31),
        ("embedding_timeout_seconds", 30),
        ("projection_fingerprint", "sha256:" + "f" * 64),
        ("context_budget", 8192),
    ],
)
def test_comparison_rejects_control_drift(field: str, value: object) -> None:
    generic = controls_from_mapping(_controls(GENERIC_ARM))
    changed = _controls(SAP_ARM)
    changed[field] = value
    if field in {
        "rrf_k",
        "candidate_budget",
        "index_max_files",
        "index_max_total_bytes",
        "embedding_request_batch_size",
        "embedding_timeout_seconds",
    }:
        with pytest.raises(SapBenchmarkContractError):
            controls_from_mapping(changed)
        return

    sap = controls_from_mapping(changed)
    verdict = compare_arm_controls(generic, sap)

    assert verdict["status"] == "not_comparable"
    assert f"control drift: {field}" in verdict["reasons"]


def test_arm_contract_proves_explicit_pack_off_and_on() -> None:
    generic = controls_from_mapping(_controls(GENERIC_ARM))
    sap = controls_from_mapping(_controls(SAP_ARM))

    assert generic.active_knowledge_packs == ()
    assert sap.active_knowledge_packs == (("sap.commerce", "8"),)

    invalid_generic = _controls(GENERIC_ARM)
    invalid_generic["active_knowledge_packs"] = [
        {"id": "sap.commerce", "version": "8"}
    ]
    with pytest.raises(SapBenchmarkContractError):
        controls_from_mapping(invalid_generic)


def test_pair_requires_distinct_real_indexing_contracts() -> None:
    generic_raw = _controls(GENERIC_ARM)
    sap_raw = _controls(SAP_ARM)
    sap_raw["indexing_fingerprint"] = generic_raw["indexing_fingerprint"]

    verdict = compare_arm_controls(
        controls_from_mapping(generic_raw),
        controls_from_mapping(sap_raw),
    )

    assert verdict["status"] == "not_comparable"
    assert (
        "treatment did not change the indexing contract fingerprint"
        in verdict["reasons"]
    )


def _ground_truth() -> dict[str, object]:
    return {
        "schema_version": 1,
        "benchmark_id": "sap-commerce-retrieval-v1",
        "scenarios": [
            {
                "id": "solr-product-name",
                "family": "sap-solr",
                "demand": (
                    "Explain how the product name enters the SAP Commerce "
                    "facet-search index."
                ),
                "requirements": [
                    {
                        "id": "indexed-property-membership",
                        "required": True,
                        "source_family": "impex",
                        "fact": {
                            "description": (
                                "The indexed property is proven to belong to "
                                "the relevant indexed type."
                            )
                        },
                        "acceptable_sources": [
                            "custom/resources/search.impex",
                            "custom/resources/search-alt.impex",
                        ],
                        "anchors": ["Product", "name"],
                    },
                    {
                        "id": "provider-registration",
                        "required": False,
                        "source_family": "spring",
                        "fact": {
                            "description": (
                                "The field-value provider registration is "
                                "available as supporting evidence."
                            )
                        },
                        "acceptable_sources": [
                            "custom/resources/search-spring.xml"
                        ],
                        "anchors": ["productNameValueProvider"],
                    },
                ],
            }
        ],
    }


def test_ground_truth_compiles_arm_neutral_fact_level_selectors() -> None:
    annotations = compile_evaluator_annotations(_ground_truth())

    scenario = annotations["scenarios"]["solr-product-name"]  # type: ignore[index]
    requirements = scenario["evidence_requirements"]  # type: ignore[index]

    assert annotations["evidence_identity"] == "candidate-level-source-plus-anchors"
    assert requirements[0] == {
        "requirement_id": "indexed-property-membership",
        "required": True,
        "fact": {
            "description": (
                "The indexed property is proven to belong to the relevant indexed type."
            )
        },
        "source_family": "impex",
        "alternatives": [
            {
                "source": "custom/resources/search.impex",
                "anchors": ["Product", "name"],
                "anchor_semantics": "all-of-case-sensitive",
            },
            {
                "source": "custom/resources/search-alt.impex",
                "anchors": ["Product", "name"],
                "anchor_semantics": "all-of-case-sensitive",
            },
        ],
    }
    assert requirements[1]["required"] is False
    assert requirements[1]["alternatives"][0]["anchors"] == [  # type: ignore[index]
        "productNameValueProvider"
    ]
    assert "satisfying_sources" not in scenario
    assert annotations["annotation_fingerprint"] == annotation_fingerprint(annotations)


def test_primary_ground_truth_rejects_representation_coupled_fields() -> None:
    spec = deepcopy(_ground_truth())
    requirement = spec["scenarios"][0]["requirements"][0]  # type: ignore[index]
    requirement["semantic_kind"] = "sap.commerce/solr-facet-search"  # type: ignore[index]

    with pytest.raises(SapBenchmarkContractError):
        compile_evaluator_annotations(spec)


def test_primary_ground_truth_requires_fact_anchors() -> None:
    spec = deepcopy(_ground_truth())
    requirement = spec["scenarios"][0]["requirements"][0]  # type: ignore[index]
    requirement.pop("anchors")  # type: ignore[union-attr]

    with pytest.raises(SapBenchmarkContractError):
        compile_evaluator_annotations(spec)
