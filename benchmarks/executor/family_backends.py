"""Backend capability registration for the governed Benchmark 006 family."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import core


_FAMILY = frozenset(core.BENCHMARK_006_SPECS)


def _register_drivers() -> None:
    core.DRIVERS.update(
        {
            "006-opensearch": core.DriverSpec(
                driver_id="006-opensearch",
                supported_benchmark_specs=frozenset({"006"}),
                scripts_by_mode={
                    "lexical": "benchmarks/006/native/run-opensearch-lexical.sh",
                    "dense": "benchmarks/006/native/run-opensearch-dense.sh",
                    "hybrid": "benchmarks/006/native/run-opensearch-hybrid.sh",
                },
                candidate_budget=80,
                requires_solr=False,
                requires_qdrant=False,
                ollama_modes=frozenset({"dense", "hybrid"}),
                ollama_model="embeddinggemma",
            ),
            "006-family-opensearch": core.DriverSpec(
                driver_id="006-family-opensearch",
                supported_benchmark_specs=_FAMILY,
                scripts_by_mode={
                    "lexical": "benchmarks/006/family/run-opensearch-lexical.sh",
                    "dense": "benchmarks/006/family/run-opensearch-dense.sh",
                    "hybrid": "benchmarks/006/family/run-opensearch-hybrid.sh",
                },
                candidate_budget=80,
                requires_solr=False,
                requires_qdrant=False,
                ollama_modes=frozenset({"dense", "hybrid"}),
                ollama_model="embeddinggemma",
                passes_benchmark_spec=True,
            ),
            "006-family-qdrant": core.DriverSpec(
                driver_id="006-family-qdrant",
                supported_benchmark_specs=_FAMILY,
                scripts_by_mode={
                    "dense": "benchmarks/006/family/run-qdrant-dense.sh",
                    "hybrid": "benchmarks/006/family/run-qdrant-hybrid.sh",
                },
                candidate_budget=80,
                requires_solr=False,
                requires_qdrant=True,
                ollama_modes=frozenset({"dense", "hybrid"}),
                ollama_model="embeddinggemma",
                passes_benchmark_spec=True,
            ),
        }
    )


_ORIGINAL_BUILD_PLAN = core.build_plan


def _build_plan_with_backend_requirements(
    payload: Mapping[str, Any], repository_sha: str
) -> dict[str, Any]:
    plan = _ORIGINAL_BUILD_PLAN(payload, repository_sha)
    requirements = plan.get("requirements")
    if not isinstance(requirements, dict):
        raise core.BenchmarkManifestError("benchmark plan requirements must be an object")
    requirements["opensearch"] = plan.get("driver") in {
        "006-opensearch",
        "006-family-opensearch",
    }
    return plan


_register_drivers()
core.build_plan = _build_plan_with_backend_requirements
