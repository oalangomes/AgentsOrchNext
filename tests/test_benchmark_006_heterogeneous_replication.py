from __future__ import annotations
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
