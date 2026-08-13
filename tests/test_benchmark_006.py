from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import cast


def _validator() -> ModuleType:
    path = Path(__file__).parents[1] / "benchmarks" / "006" / "validate.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_validate", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_harness_correlates_external_ground_truth_with_generic_candidate_order() -> None:
    provider_results = [
        {
            "mode": "discovery",
            "metadata": {
                "candidate_order_before_cutoff": [
                    {
                        "source": "src/noise.py",
                        "pre_cutoff_rank": 1,
                        "score": 0.9,
                        "returned": True,
                    },
                    {
                        "source": "src/ground-truth.py",
                        "pre_cutoff_rank": 87,
                        "score": 0.54,
                        "returned": False,
                    },
                ]
            },
        }
    ]

    ranks = cast(
        list[dict[str, object]],
        _validator()._ground_truth_ranks(
            provider_results, {"src/ground-truth.py"}
        ),
    )

    assert ranks == [
        {
            "mode": "discovery",
            "source": "src/ground-truth.py",
            "pre_cutoff_rank": 87,
            "score": 0.54,
            "returned": False,
        }
    ]
