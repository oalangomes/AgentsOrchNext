from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "benchmarks" / "119"


def test_issue119_scenarios_pin_four_heterogeneous_corpora() -> None:
    payload = json.loads((EXPERIMENT / "scenarios.json").read_text(encoding="utf-8"))
    assert payload["issue"] == 119
    assert payload["reference_backend"] == "solr"
    assert payload["retrieval_mode"] == "hybrid"
    assert payload["candidate_budget"] == 80
    assert payload["solr_batch_size"] == 32
    assert payload["embedding_timeout_seconds"] == 120
    assert payload["rrf_k"] == 60
    assert payload["strategies"] == ["rrf", "normalized-score"]
    assert set(payload["scenarios"]) == {"006", "006A", "006B", "006C"}
    for scenario in payload["scenarios"].values():
        assert (ROOT / scenario["demand"]).is_file()
        assert (ROOT / scenario["context_needs"]).is_file()
        assert (ROOT / scenario["ground_truth"]).is_file()


def test_issue119_reuses_existing_replication_freeze_and_run_guards() -> None:
    source = (EXPERIMENT / "experiment.py").read_text(encoding="utf-8")
    assert "replication-freeze.sh" in source
    assert "replication-run.sh" in source
    assert '"hybrid"' in source
    assert 'env["BENCHMARK_SKIP_TERMINAL_VALIDATION"] = "1"' in source


def test_issue119_orders_capture_replays_comparison_then_gt_validation() -> None:
    source = (EXPERIMENT / "experiment.py").read_text(encoding="utf-8")
    capture = source.index("fusion-capture.py")
    rrf_strategy = source.index('"rrf"', capture)
    normalized_strategy = source.index('"normalized-score"', rrf_strategy + 1)
    compare = source.index("fusion-compare.py", normalized_strategy)
    validation = source.index("native/validate.py", compare)

    assert capture < rrf_strategy < normalized_strategy < compare < validation


def test_issue119_does_not_write_source_benchmark_freezes() -> None:
    source = (EXPERIMENT / "experiment.py").read_text(encoding="utf-8")
    assert 'EXPERIMENT_ROOT / "freezes"' in source
    assert "benchmarks/006A/freeze.json" not in source
    assert "benchmarks/006B/freeze.json" not in source
    assert "benchmarks/006C/freeze.json" not in source


def test_native_terminal_validation_deferral_is_opt_in() -> None:
    source = (ROOT / "benchmarks/006/native/run.sh").read_text(encoding="utf-8")
    assert "BENCHMARK_SKIP_TERMINAL_VALIDATION" in source
    assert '${BENCHMARK_SKIP_TERMINAL_VALIDATION:-0}' in source



def test_issue119_freezes_operational_batch_and_pythonpath() -> None:
    source = (EXPERIMENT / "experiment.py").read_text(encoding="utf-8")

    assert "SOLR_BATCH_SIZE = 32" in source
    assert "EMBEDDING_TIMEOUT_SECONDS = 120" in source
    assert 'env["BENCHMARK_SOLR_BATCH_SIZE"] = str(SOLR_BATCH_SIZE)' in source
    assert 'env["SOLR_BATCH_SIZE"] = str(SOLR_BATCH_SIZE)' in source
    assert (
        'env["OLLAMA_EMBEDDING_TIMEOUT_SECONDS"] = '
        'str(EMBEDDING_TIMEOUT_SECONDS)'
    ) in source
    assert 'str(ROOT / "src")' in source
    assert 'str(ROOT / "benchmarks/006/native")' in source


def test_replication_batch_override_is_opt_in_and_freeze_guarded() -> None:
    harness = (ROOT / "benchmarks/006/native/harness.py").read_text(encoding="utf-8")
    freeze = (ROOT / "benchmarks/tools/replication-freeze.sh").read_text(
        encoding="utf-8"
    )
    run = (ROOT / "benchmarks/tools/replication-run.sh").read_text(
        encoding="utf-8"
    )

    assert "backend_batch_size: int | None = None" in harness
    assert "BENCHMARK_SOLR_BATCH_SIZE" in freeze
    assert '"solr_batch_size"' in freeze
    assert "Solr operational batch drift" in run
    assert "Ollama embedding timeout drift" in run
