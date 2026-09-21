"""SAP Commerce benchmark registration for the governed executor."""

from __future__ import annotations

from . import core


def _register_driver() -> None:
    core.DRIVERS["sap-commerce-retrieval-v1"] = core.DriverSpec(
        driver_id="sap-commerce-retrieval-v1",
        supported_benchmark_specs=frozenset(core.SAP_COMMERCE_SPECS),
        scripts_by_mode={
            "hybrid": "benchmarks/sap_commerce_retrieval/run-solr-hybrid.sh",
        },
        candidate_budget=80,
        requires_solr=True,
        requires_qdrant=False,
        ollama_modes=frozenset({"hybrid"}),
        ollama_model="embeddinggemma",
        passes_benchmark_spec=True,
        solr_instances=2,
        allow_github_corpus_checkout=True,
    )


_register_driver()
