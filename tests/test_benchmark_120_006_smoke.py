from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


ROOT = Path(__file__).resolve().parents[1]
SMOKE_ROOT = ROOT / "benchmarks" / "120" / "006-smoke"


def _module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


exporter = _module("benchmark120_006_exporter", SMOKE_ROOT / "exporter.py")
validator = _module("benchmark120_006_validator", SMOKE_ROOT / "validate_smoke.py")


def _execution() -> dict[str, object]:
    plan = {
        "schema_version": 2,
        "id": "plan-code",
        "context_need_ref": "need-code",
        "strategy": {
            "requested": "deterministic",
            "selected": "deterministic",
            "reason": "test",
        },
        "query": {
            "exact_terms": ["TokenValidator"],
            "semantic_terms": ["authentication token validation"],
            "references": [],
            "hints": ["security"],
            "signals": [],
        },
        "signal_provenance": [],
        "provenance": {
            "source": "deterministic",
            "input_refs": ["need-code"],
            "inference_request_ref": "",
            "inference_result_ref": "",
            "validation_ref": "",
        },
        "input_digest": "sha256:plan-input",
        "signal_groups": [],
    }
    candidate = {
        "id": "candidate-1",
        "provider": "solr-knowledge",
        "source": "src/security/token_validator.py",
        "source_ref": "src/security/token_validator.py",
        "knowledge_type": "code",
        "content": "class TokenValidator: pass",
        "score": 0.91,
        "query_alignment_score": 0.91,
        "revision": "74ce3244956a65baed61f1dae6f498cb2be4f3b7",
        "checksum": "sha256:candidate",
    }
    return {
        "schema_version": 1,
        "benchmark": "006-native-context-resolution-v2",
        "run_id": "benchmark006-native-test",
        "identity": {
            "agentsorch_commit": "abc",
            "corpus_path": "/tmp/neurotrack",
            "corpus_repository": "oalangomes/NeuroTrack_MS",
            "corpus_revision": "74ce3244956a65baed61f1dae6f498cb2be4f3b7",
            "corpus_checksum": "sha256:corpus",
            "context_need_fixture_checksum": "sha256:fixture",
            "temporary_config_checksum": "sha256:config",
        },
        "controls": {
            "projection_version": "3",
            "projection_fingerprint": "sha256:projection",
            "max_candidates_per_provider": 80,
        },
        "passive_observation": {
            "initial_query_planning_inputs": [],
            "initial_query_plans": [plan],
            "follow_up_query_planning_inputs": [],
            "follow_up_outcomes": [],
        },
        "production_audits": {
            "context_query_plans": [],
            "context_resolution": {
                "report": {
                    "providers": [
                        {
                            "provider": "solr-knowledge",
                            "status": "found",
                            "mode": "discovery",
                            "candidates": [candidate],
                            "metadata": {
                                "context_need_ref": "need-code",
                                "candidates_returned": 1,
                                "candidates_admitted": 1,
                                "candidate_budget_remaining": 39,
                            },
                        }
                    ]
                }
            },
        },
        "provider_calls": [
            {
                "ordinal": 0,
                "context_need_ref": "need-code",
                "provider": "solr-knowledge",
                "mode": "discovery",
                "status": "found",
                "requested_max_candidates_best_evidence": 40,
                "candidates_returned": 1,
                "candidates_admitted": 1,
            }
        ],
    }


def _solr_index() -> dict[str, object]:
    return {
        "snapshot": {
            "snapshot_revision": "74ce3244956a65baed61f1dae6f498cb2be4f3b7",
            "snapshot_status": "ready",
        }
    }


def test_exporter_builds_one_real_initial_need_provider_snapshot_without_quality_input() -> None:
    snapshot, receipt = exporter.export_snapshot(
        _execution(),
        {"backend": "solr", "retrieval_mode": "lexical"},
        _solr_index(),
        demand_fingerprint="sha256:demand",
        backend_version="9.9.0",
    )
    assert receipt["acquisition_execution_count"] == 1
    assert receipt["ground_truth_read_by_exporter"] is False
    assert receipt["quality_metrics_computed"] is False
    assert receipt["selected_context_need_ref"] == "need-code"
    assert receipt["selection_scope"] == "initial_query_plan_only"
    assert snapshot["acquisition"] == {
        "backend_id": "solr",
        "backend_version": "9.9.0",
        "retrieval_mode": "lexical",
        "retrieval_config_fingerprint": "sha256:config",
        "projection_id": "projection-v3",
        "projection_version": "3",
        "projection_fingerprint": "sha256:projection",
        "candidate_budget": 80,
        "backend_top_k": 40,
        "embedding_identity": None,
    }
    assert snapshot["candidates"][0]["candidate_id"] == "candidate-1"
    assert snapshot["query"]["exact_terms"] == ["TokenValidator"]


def test_exporter_requires_found_status_for_non_empty_initial_result() -> None:
    execution = _execution()
    provider = execution["production_audits"]["context_resolution"]["report"]["providers"][0]
    provider["status"] = "not_found"
    provider["candidates"] = []
    execution["provider_calls"][0]["status"] = "not_found"
    execution["provider_calls"][0]["candidates_returned"] = 0
    execution["provider_calls"][0]["candidates_admitted"] = 0
    with pytest.raises(exporter.SmokeExportError, match="no eligible non-empty initial Solr"):
        exporter.export_snapshot(
            execution,
            {"backend": "solr", "retrieval_mode": "lexical"},
            _solr_index(),
            demand_fingerprint="sha256:demand",
            backend_version="9.9.0",
        )


def test_exporter_skips_targeted_found_and_selects_discovery_found() -> None:
    execution = _execution()
    discovery = execution["production_audits"]["context_resolution"]["report"]["providers"][0]
    targeted = {
        **discovery,
        "mode": "targeted",
        "candidates": [dict(discovery["candidates"][0], id="targeted-candidate")],
    }
    execution["production_audits"]["context_resolution"]["report"]["providers"] = [
        targeted,
        discovery,
    ]
    targeted_call = {
        **execution["provider_calls"][0],
        "ordinal": 0,
        "mode": "targeted",
    }
    discovery_call = {
        **execution["provider_calls"][0],
        "ordinal": 1,
    }
    execution["provider_calls"] = [targeted_call, discovery_call]

    snapshot, receipt = exporter.export_snapshot(
        execution,
        {"backend": "solr", "retrieval_mode": "lexical"},
        _solr_index(),
        demand_fingerprint="sha256:demand",
        backend_version="9.9.0",
    )
    assert receipt["selected_provider_result_ordinal"] == 1
    assert receipt["selected_mode"] == "discovery"
    assert snapshot["candidates"][0]["candidate_id"] == "candidate-1"


def test_follow_up_plan_cannot_replace_initial_scoring_query() -> None:
    execution = _execution()
    follow_up = {
        **execution["passive_observation"]["initial_query_plans"][0],
        "id": "plan-code-follow-up",
        "query": {
            "exact_terms": ["SHOULD_NOT_BE_USED"],
            "semantic_terms": [],
            "references": [],
            "hints": [],
            "signals": [],
        },
    }
    execution["passive_observation"]["follow_up_outcomes"] = [
        {
            "strategy": "deterministic",
            "reason": "follow-up",
            "fallback_status": "not_used",
            "inference_attempted": False,
            "persisted_plan_ref": "plan-code-follow-up",
            "persisted_plan": follow_up,
        }
    ]
    snapshot, _receipt = exporter.export_snapshot(
        execution,
        {"backend": "solr", "retrieval_mode": "lexical"},
        _solr_index(),
        demand_fingerprint="sha256:demand",
        backend_version="9.9.0",
    )
    assert snapshot["query"]["exact_terms"] == ["TokenValidator"]


def test_exporter_rejects_ground_truth_and_non_lexical_inputs() -> None:
    with_gt = _execution()
    with_gt["ground_truth"] = ["src/security/token_validator.py"]
    with pytest.raises(exporter.SmokeExportError, match="forbidden quality/GT field"):
        exporter.export_snapshot(
            with_gt,
            {"backend": "solr", "retrieval_mode": "lexical"},
            _solr_index(),
            demand_fingerprint="sha256:demand",
            backend_version="9.9.0",
        )
    with pytest.raises(exporter.SmokeExportError, match="requires the frozen Solr lexical arm"):
        exporter.export_snapshot(
            _execution(),
            {"backend": "solr", "retrieval_mode": "hybrid"},
            _solr_index(),
            demand_fingerprint="sha256:demand",
            backend_version="9.9.0",
        )


def test_exporter_rejects_call_observation_drift() -> None:
    execution = _execution()
    execution["provider_calls"][0]["context_need_ref"] = "different-need"
    with pytest.raises(exporter.SmokeExportError, match="provider call observation drifted"):
        exporter.export_snapshot(
            execution,
            {"backend": "solr", "retrieval_mode": "lexical"},
            _solr_index(),
            demand_fingerprint="sha256:demand",
            backend_version="9.9.0",
        )


def test_smoke_validator_requires_single_acquisition_valid_pair_and_replay() -> None:
    receipt = {
        "acquisition_execution_count": 1,
        "ground_truth_read_by_exporter": False,
        "quality_metrics_computed": False,
        "candidate_count": 3,
        "source_run_id": "run-1",
    }
    pair = {
        "status": "VALID",
        "candidate_count": 3,
        "candidate_set_fingerprint": "sha256:candidates",
        "semantic_fingerprint": "sha256:pair",
    }
    r1 = {
        "status": "COMPLETE",
        "scorer_invoked": True,
        "candidate_set_fingerprint": "sha256:candidates",
        "output_fingerprint": "sha256:output",
        "semantic_fingerprint": "sha256:r1",
    }
    result = validator.validate_smoke(receipt, pair, dict(pair), r1, dict(r1))
    assert result["status"] == "PASS"
    assert all(result["gates"].values())

    bad_receipt = dict(receipt)
    bad_receipt["acquisition_execution_count"] = 2
    assert validator.validate_smoke(
        bad_receipt, pair, dict(pair), r1, dict(r1)
    )["status"] == "FAIL"

    drifted = dict(r1)
    drifted["output_fingerprint"] = "sha256:different"
    assert validator.validate_smoke(
        receipt, pair, dict(pair), r1, drifted
    )["status"] == "FAIL"


def test_smoke_sources_do_not_read_native_quality_artifacts() -> None:
    sources = "\n".join(
        (SMOKE_ROOT / name).read_text(encoding="utf-8")
        for name in ("exporter.py", "export_snapshot.py", "validate_smoke.py", "run-smoke.sh")
    )
    assert "ground-truth.json" not in sources
    assert "native/validate.py" not in sources
    assert "run-solr-lexical.sh" not in sources
    assert "Recall@" not in sources
    assert "MRR" not in sources
