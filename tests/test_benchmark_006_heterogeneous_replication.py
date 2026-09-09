from __future__ import annotations
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def test_heterogeneous_replication_definitions_are_frozen_and_gt_is_not_in_runtime_text():
    expected={
        "006A":("oalangomes/NeuroTrack_Web","53a129faab4feff42d1e4fe239ccbeb3f206b4c0"),
        "006B":("oalangomes/neurotrack-app","25700b6a9a866f404678e70669deba60e338e0a2"),
        "006C":("oalangomes/agentsorch","63c9288bff7409c31ad19fda63e49f00894d4b4e"),
    }
    for benchmark_id,(repository,revision) in expected.items():
        root=ROOT/"benchmarks"/benchmark_id
        meta=json.loads((root/"benchmark.json").read_text(encoding="utf-8"))
        truth=json.loads((root/"ground-truth.json").read_text(encoding="utf-8"))
        needs=json.loads((root/"context-needs.json").read_text(encoding="utf-8"))
        runtime_text=(root/"demand.txt").read_text(encoding="utf-8")+"\n"+json.dumps(needs,ensure_ascii=False)
        assert meta["repository"]==repository
        assert meta["revision"]==revision
        assert meta["arms"]==["lexical","dense","hybrid"]
        assert meta["candidate_budget"]==80
        assert meta["rrf_k"]==60
        assert len(needs["needs"])==2
        assert {n["provenance"]["benchmark_role"] for n in needs["needs"]}=={"implementation","tests"}
        for source in truth["ground_truth_sources"]:
            assert source not in runtime_text

def test_original_006_native_defaults_remain_present():
    harness=(ROOT/"benchmarks/006/native/harness.py").read_text(encoding="utf-8")
    runner=(ROOT/"benchmarks/006/native/run.sh").read_text(encoding="utf-8")
    assert "74ce3244956a65baed61f1dae6f498cb2be4f3b7" in harness
    assert "f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4" in harness
    assert "BENCHMARK_EXPECTED_REVISION" in harness
    assert "BENCHMARK_ROOT_OVERRIDE" in runner


def test_replication_validator_understands_hybrid_fused_ranks() -> None:
    validator = (ROOT / "benchmarks/006/native/validate.py").read_text(encoding="utf-8")
    assert 'item.get("fused_rank")' in validator
    assert '"lexical+dense"' in validator


def test_replication_comparison_preserves_fusion_provenance() -> None:
    comparison = (ROOT / "benchmarks/tools/replication-compare.py").read_text(encoding="utf-8")
    assert '"best_fused_rank"' in comparison
    assert '"best_lexical_rank"' in comparison
    assert '"best_dense_rank"' in comparison


def test_replication_comparison_preserves_call_origin_for_best_rank() -> None:
    comparison = (ROOT / "benchmarks/tools/replication-compare.py").read_text(encoding="utf-8")
    assert '"best_pre_cutoff_mode"' in comparison
    assert '"best_pre_cutoff_need"' in comparison
    assert '"best_pre_cutoff_call_index"' in comparison


def test_replication_channel_audit_defines_logical_call_fingerprint() -> None:
    audit = (ROOT / "benchmarks/tools/replication-channel-audit.py").read_text(encoding="utf-8")
    assert '"search_intent"' in audit
    assert '"search_scope"' in audit
    assert 'scope.pop("workspace", None)' in audit
    assert 'scope.pop("retrieval", None)' in audit
    assert '"execution-diverged"' in audit
    assert '"backend-inconsistent"' in audit


def _load_channel_audit_module():
    path = ROOT / "benchmarks/tools/replication-channel-audit.py"
    spec = importlib.util.spec_from_file_location("replication_channel_audit", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _audit_execution(*, arm: str, intent: str, lexical_rank: int) -> dict[str, object]:
    scope = {
        "workspace": f"/tmp/{arm}",
        "revision": "rev-a",
        "repository": "owner/repo",
        "knowledge_types": ["code"],
        "max_results": 80,
        "mode": "discovery",
        "repository_paths": [],
        "result_namespace": "solr-knowledge",
        "retrieval": {
            "dense": {"enabled": arm == "hybrid"},
            "hybrid": {"enabled": arm == "hybrid", "strategy": "rrf"},
        },
    }
    order = (
        [{
            "source": "src/target.py",
            "lexical_rank": lexical_rank,
            "fused_rank": lexical_rank,
            "dense_rank": None,
            "returned": True,
        }]
        if arm == "hybrid"
        else [{
            "source": "src/target.py",
            "pre_cutoff_rank": lexical_rank,
            "returned": True,
        }]
    )
    return {
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [{
                        "provider": "solr-knowledge",
                        "mode": "discovery",
                        "status": "found",
                        "metadata": {
                            "context_need_ref": "need-implementation",
                            "search_backend": "solr",
                            "search_intent": {
                                "exact_terms": [],
                                "semantic_terms": [intent],
                                "hints": [],
                                "signals": [],
                            },
                            "search_scope": scope,
                            "search_requirements": [{
                                "id": "need-implementation",
                                "knowledge_type": "code",
                                "capabilities": ["implementation"],
                                "required": True,
                                "minimum_relevant": 1,
                                "target": 2,
                                "priority": 100,
                            }],
                            "candidate_order_before_cutoff": order,
                        },
                        "candidates": [],
                    }]
                }
            }
        }
    }


def test_channel_audit_treats_same_logical_call_as_equivalent() -> None:
    module = _load_channel_audit_module()
    payload = module.audit(
        _audit_execution(arm="lexical", intent="context resolver", lexical_rank=2),
        _audit_execution(arm="hybrid", intent="context resolver", lexical_rank=2),
        ("src/target.py",),
    )
    assert payload["classification"] == "equivalent"
    assert payload["summary"]["equivalent_pairs"] == 1
    assert payload["summary"]["ground_truth_support_equivalent"] == 1


def test_channel_audit_marks_different_query_as_execution_divergence() -> None:
    module = _load_channel_audit_module()
    payload = module.audit(
        _audit_execution(arm="lexical", intent="context resolver", lexical_rank=2),
        _audit_execution(arm="hybrid", intent="git branch cache", lexical_rank=2),
        ("src/target.py",),
    )
    assert payload["classification"] == "execution-diverged"
    assert payload["summary"]["backend_inconsistent_pairs"] == 0
    assert payload["summary"]["hybrid_only_calls"] == 1
    assert payload["summary"]["lexical_only_calls"] == 1
    assert payload["summary"]["ground_truth_support_execution_diverged"] == 1


def test_channel_audit_flags_same_call_with_different_lexical_order() -> None:
    module = _load_channel_audit_module()
    payload = module.audit(
        _audit_execution(arm="lexical", intent="context resolver", lexical_rank=2),
        _audit_execution(arm="hybrid", intent="context resolver", lexical_rank=5),
        ("src/target.py",),
    )
    assert payload["classification"] == "backend-inconsistent"
    assert payload["summary"]["backend_inconsistent_pairs"] == 1
    assert payload["summary"]["ground_truth_support_backend_inconsistent"] == 1


def test_channel_audit_collapses_multiple_chunks_to_best_source_ranks() -> None:
    module = _load_channel_audit_module()
    execution = _audit_execution(
        arm="hybrid",
        intent="context resolver",
        lexical_rank=5,
    )
    providers = execution["production_audits"]["context_resolution"]["report"]["providers"]
    order = providers[0]["metadata"]["candidate_order_before_cutoff"]
    order.extend([
        {
            "source": "src/target.py",
            "lexical_rank": 2,
            "fused_rank": 3,
            "dense_rank": 4,
            "returned": True,
        },
        {
            "source": "src/target.py",
            "lexical_rank": 7,
            "fused_rank": 1,
            "dense_rank": 2,
            "returned": True,
        },
    ])
    calls = module._calls(execution, arm="hybrid")
    assert module._rank_map(calls[0])["src/target.py"] == 2
    source = module._source_rows(calls[0])["src/target.py"]
    assert source["lexical_rank"] == 2
    assert source["fused_rank"] == 1
    assert source["dense_rank"] == 2
    assert source["candidate_count_for_source"] == 3


def _load_dense_hybrid_audit_module():
    path = ROOT / "benchmarks/tools/replication-dense-hybrid-audit.py"
    spec = importlib.util.spec_from_file_location("replication_dense_hybrid_audit", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dense_hybrid_execution(
    *,
    arm: str,
    intent: str,
    dense_rank: int,
    fused_rank: int | None = None,
    lexical_rank: int | None = None,
) -> dict[str, object]:
    scope = {
        "workspace": f"/tmp/{arm}",
        "revision": "rev-a",
        "repository": "owner/repo",
        "knowledge_types": ["code"],
        "max_results": 80,
        "mode": "discovery",
        "repository_paths": [],
        "result_namespace": "solr-knowledge",
        "retrieval": {
            "dense": {"enabled": True},
            "hybrid": {"enabled": arm == "hybrid", "strategy": "rrf"},
        },
    }
    if arm == "dense":
        order = [{
            "id": "candidate-a",
            "source": "src/target.py",
            "pre_cutoff_rank": dense_rank,
            "dense_rank": dense_rank,
            "returned": True,
        }]
    else:
        order = [{
            "id": "candidate-a",
            "source": "src/target.py",
            "dense_rank": dense_rank,
            "lexical_rank": lexical_rank,
            "fused_rank": fused_rank if fused_rank is not None else dense_rank,
            "returned": True,
        }]
    return {
        "production_audits": {
            "context_resolution": {
                "report": {
                    "providers": [{
                        "provider": "solr-knowledge",
                        "mode": "discovery",
                        "status": "found",
                        "metadata": {
                            "context_need_ref": "need-implementation",
                            "search_backend": "solr",
                            "search_intent": {
                                "exact_terms": [],
                                "semantic_terms": [intent],
                                "hints": [],
                                "signals": [],
                            },
                            "search_scope": scope,
                            "search_requirements": [{
                                "id": "need-implementation",
                                "knowledge_type": "code",
                                "capabilities": ["implementation"],
                                "required": True,
                                "minimum_relevant": 1,
                                "target": 2,
                                "priority": 100,
                            }],
                            "candidate_order_before_cutoff": order,
                        },
                        "candidates": [],
                    }]
                }
            }
        }
    }


def test_dense_hybrid_audit_isolates_fusion_promotion_on_equivalent_call() -> None:
    module = _load_dense_hybrid_audit_module()
    payload = module.audit(
        _dense_hybrid_execution(
            arm="dense",
            intent="context resolver",
            dense_rank=4,
        ),
        _dense_hybrid_execution(
            arm="hybrid",
            intent="context resolver",
            dense_rank=4,
            lexical_rank=2,
            fused_rank=2,
        ),
        ("src/target.py",),
    )
    assert payload["classification"] == "equivalent"
    assert payload["summary"]["equivalent_pairs"] == 1
    assert payload["summary"]["backend_inconsistent_pairs"] == 0
    assert payload["summary"]["fusion_promotions_comparable"] == 1
    effect = payload["ground_truth_effects"][0]
    assert effect["dense_only_rank"] == 4
    assert effect["hybrid_dense_rank"] == 4
    assert effect["hybrid_fused_rank"] == 2
    assert effect["fusion_delta"] == -2


def test_dense_hybrid_audit_marks_different_query_as_trajectory_diverged() -> None:
    module = _load_dense_hybrid_audit_module()
    payload = module.audit(
        _dense_hybrid_execution(
            arm="dense",
            intent="context resolver",
            dense_rank=4,
        ),
        _dense_hybrid_execution(
            arm="hybrid",
            intent="git branch cache",
            dense_rank=4,
            lexical_rank=2,
            fused_rank=2,
        ),
        ("src/target.py",),
    )
    assert payload["classification"] == "trajectory-diverged"
    assert payload["summary"]["hybrid_only_calls"] == 1
    assert payload["summary"]["dense_only_calls"] == 1
    assert payload["summary"]["backend_inconsistent_pairs"] == 0


def test_dense_hybrid_audit_flags_dense_subchannel_inconsistency() -> None:
    module = _load_dense_hybrid_audit_module()
    payload = module.audit(
        _dense_hybrid_execution(
            arm="dense",
            intent="context resolver",
            dense_rank=4,
        ),
        _dense_hybrid_execution(
            arm="hybrid",
            intent="context resolver",
            dense_rank=7,
            lexical_rank=2,
            fused_rank=2,
        ),
        ("src/target.py",),
    )
    assert payload["classification"] == "backend-inconsistent"
    assert payload["summary"]["backend_inconsistent_pairs"] == 1
