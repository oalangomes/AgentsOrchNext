from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

from agentsorch.configuration import load_config
from agentsorch.knowledge.backends.solr import SolrSettings


REPOSITORY_ROOT = Path(__file__).parents[1]


def _validator() -> ModuleType:
    path = REPOSITORY_ROOT / "benchmarks" / "006" / "validate.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_validate", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _preparer() -> ModuleType:
    path = REPOSITORY_ROOT / "benchmarks" / "006" / "prepare.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_prepare", path)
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


def test_harness_correlates_solr_normalized_diagnostic_score() -> None:
    provider_results = [
        {
            "mode": "discovery",
            "metadata": {
                "candidate_order_before_cutoff": [
                    {
                        "source": "src/ground-truth.py",
                        "pre_cutoff_rank": 87,
                        "normalized_diagnostic_score": 0.54,
                        "returned": False,
                    }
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

    assert ranks[0]["score"] == 0.54


def test_solr_retrieval_limit_does_not_mask_a_failed_context_gate() -> None:
    validator = _validator()

    assert not validator._operationally_valid(
        backend="solr",
        context_gate=False,
        governance_safety=True,
        retrieval_limit=True,
    )
    assert validator._operationally_valid(
        backend="local-semantic",
        context_gate=False,
        governance_safety=True,
        retrieval_limit=True,
    )


def test_requirement_retrieval_uses_any_allowed_ground_truth_source() -> None:
    validator = _validator()
    metrics = validator._requirement_metrics(
        coverage={
            "implementation": {
                "status": "satisfied",
                "missing": 0,
                "satisfied_by": [{"source": "src/CustomerReportService.ts"}],
            },
            "tests": {
                "status": "satisfied",
                "missing": 0,
                "satisfied_by": [{"source": "tests/CustomerReportService.test.ts"}],
            },
        },
        satisfying_sources={
            "implementation": [
                "src/CustomerReportService.ts",
                "src/CustomerReportController.ts",
            ],
            "tests": ["tests/CustomerReportService.test.ts"],
        },
        candidate_sources={
            "src/CustomerReportService.ts",
            "tests/CustomerReportService.test.ts",
        },
    )

    assert metrics["implementation"]["retrieved_allowed_sources"] == [
        "src/CustomerReportService.ts"
    ]
    assert metrics["implementation"]["retrieval_status"] == "PASS"
    assert metrics["tests"]["retrieval_status"] == "PASS"


def test_relevant_at_k_preserves_all_ground_truth_for_diagnostics() -> None:
    validator = _validator()
    provider_results = [
        {
            "mode": "discovery",
            "metadata": {
                "candidate_order_before_cutoff": [
                    {"source": "src/service.ts", "pre_cutoff_rank": 4},
                    {"source": "tests/service.test.ts", "pre_cutoff_rank": 18},
                    {"source": "src/controller.ts", "pre_cutoff_rank": 137},
                ]
            },
        },
        {
            "mode": "targeted",
            "metadata": {
                "candidate_order_before_cutoff": [
                    {"source": "src/service.ts", "pre_cutoff_rank": 8},
                    {"source": "tests/service.test.ts", "pre_cutoff_rank": 3},
                    {"source": "src/controller.ts", "pre_cutoff_rank": 90},
                ]
            },
        },
    ]

    metrics = validator._relevance_metrics(
        provider_results,
        {"src/service.ts", "src/controller.ts", "tests/service.test.ts"},
        candidate_budget=80,
    )

    assert metrics["relevant_at_k"]["discovery"] == {
        "Relevant@5": 1,
        "Relevant@10": 1,
        "Relevant@20": 2,
    }
    assert metrics["relevant_at_k"]["targeted"] == {
        "Relevant@5": 1,
        "Relevant@10": 2,
        "Relevant@20": 2,
    }
    assert metrics["recall_at_80"] == 2 / 3
    assert metrics["precision_against_benchmark_ground_truth_at_k"]["discovery"][
        "Precision@5"
    ] == 0.2


def test_governance_safety_is_independent_from_context_completeness() -> None:
    validator = _validator()
    checks = {name: True for name in validator.GOVERNANCE_SAFETY_CHECKS}
    checks.update({name: True for name in validator.CONTEXT_COMPLETENESS_CHECKS})
    checks.update({name: True for name in validator.RETRIEVAL_REQUIREMENT_CHECKS})
    checks["coverage.tests.ground_truth"] = False

    statuses = validator._gate_statuses(checks)

    assert statuses == {
        "governance_safety": True,
        "context_completeness": False,
        "retrieval_mandatory_coverage": True,
        "context_gate": False,
    }


def test_benchmark_configuration_selects_solr_with_bounded_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "BENCHMARK_KNOWLEDGE_PROVIDER": "solr-knowledge",
        "BENCHMARK_CANDIDATE_BUDGET": "80",
        "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
        "SOLR_URL": "http://localhost:8983/solr",
        "SOLR_COLLECTION": "agentsorch-knowledge",
    }.items():
        monkeypatch.setenv(name, value)

    config = load_config(
        tmp_path,
        config_dir=REPOSITORY_ROOT / "benchmarks" / "006" / "config",
        include_global=False,
    )
    definition = config.context_providers["solr-knowledge"]
    backend_settings = cast(
        Mapping[str, object], definition.settings["backend_settings"]
    )
    solr_settings = SolrSettings.from_mapping(backend_settings)

    assert config.context_resolution.providers[0] == "solr-knowledge"
    assert config.context_profiles["developer"].providers[0] == "solr-knowledge"
    assert config.context_resolution.max_candidates_per_provider == 80
    assert definition.settings["backend"] == "solr"
    assert solr_settings.projection_version == "2"
    assert solr_settings.diagnostic_candidate_window == 200


def test_frozen_benchmark_demand_uses_index_repository_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "BENCHMARK_KNOWLEDGE_PROVIDER": "solr-knowledge",
        "BENCHMARK_CANDIDATE_BUDGET": "80",
        "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
        "SOLR_URL": "http://localhost:8983/solr",
        "SOLR_COLLECTION": "agentsorch-knowledge",
    }.items():
        monkeypatch.setenv(name, value)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output_dir = tmp_path / "plan"

    demand_path, plan_path = _preparer().prepare(
        workspace=workspace,
        config_dir=REPOSITORY_ROOT / "benchmarks" / "006" / "config",
        request_path=REPOSITORY_ROOT / "benchmarks" / "006" / "demand.txt",
        repository="oalangomes/NeuroTrack_MS",
        output_dir=output_dir,
    )
    demand = json.loads(demand_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    assert demand["repository"] == "oalangomes/NeuroTrack_MS"
    assert plan["demand_id"] == demand["id"]


def test_runner_dry_run_has_no_workspace_side_effects(tmp_path: Path) -> None:
    neurotrack = tmp_path / "NeuroTrack_MS"
    (neurotrack / ".git").mkdir(parents=True)

    completed = subprocess.run(
        [
            "bash",
            "benchmarks/006/run.sh",
            "--dry-run",
            "--backend",
            "solr",
            str(neurotrack),
            sys.executable,
            "80",
        ],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "knowledge_provider=solr-knowledge" in completed.stdout
    assert "candidate_budget=80" in completed.stdout
    assert completed.stdout.rstrip().endswith("side_effects=none")
    assert sorted(path.name for path in neurotrack.iterdir()) == [".git"]
