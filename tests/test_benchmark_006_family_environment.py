"""Regression tests for governed Benchmark 006-family environment propagation."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "benchmarks" / "006" / "family"


def _runner_module():
    path = FAMILY / "run.py"
    spec = importlib.util.spec_from_file_location("benchmark_006_family_run_env", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_governed_environment_is_visible_to_in_process_config_expansion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = _runner_module()
    monkeypatch.setenv("BENCHMARK_CANDIDATE_BUDGET", "outside")
    monkeypatch.delenv("SOLR_URL", raising=False)

    env = dict(os.environ)
    env.update(
        {
            "BENCHMARK_CANDIDATE_BUDGET": "80",
            "BENCHMARK_KNOWLEDGE_PROVIDER": "solr-knowledge",
            "BENCHMARK_DIAGNOSTIC_WINDOW": "200",
            "SOLR_URL": "http://localhost:18983",
            "SOLR_COLLECTION": "agentsorch-governed-benchmark",
        }
    )

    with runner._temporary_environment(env):
        assert os.path.expandvars("${BENCHMARK_CANDIDATE_BUDGET}") == "80"
        assert os.path.expandvars("${BENCHMARK_KNOWLEDGE_PROVIDER}") == "solr-knowledge"
        assert os.path.expandvars("${BENCHMARK_DIAGNOSTIC_WINDOW}") == "200"
        assert os.path.expandvars("${SOLR_URL}") == "http://localhost:18983"
        assert os.path.expandvars("${SOLR_COLLECTION}") == "agentsorch-governed-benchmark"

    assert os.environ["BENCHMARK_CANDIDATE_BUDGET"] == "outside"
    assert "SOLR_URL" not in os.environ


def test_governed_environment_is_restored_after_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = _runner_module()
    monkeypatch.setenv("BENCHMARK_CANDIDATE_BUDGET", "outside")
    env = dict(os.environ)
    env["BENCHMARK_CANDIDATE_BUDGET"] = "80"

    with pytest.raises(RuntimeError, match="boom"):
        with runner._temporary_environment(env):
            assert os.environ["BENCHMARK_CANDIDATE_BUDGET"] == "80"
            raise RuntimeError("boom")

    assert os.environ["BENCHMARK_CANDIDATE_BUDGET"] == "outside"


def test_family_runners_scope_environment_around_native_config_loading() -> None:
    solr_runner = (FAMILY / "run.py").read_text(encoding="utf-8")
    backend_runner = (FAMILY / "run-backend.py").read_text(encoding="utf-8")

    assert (
        "with _temporary_environment(env):\n"
        "            config = native_harness.load_native_config(worktree, config_dir)"
        in solr_runner
    )
    assert (
        "with family_run._temporary_environment(env):\n"
        "            config = native_harness.load_native_config(worktree, config_dir)"
        in backend_runner
    )
