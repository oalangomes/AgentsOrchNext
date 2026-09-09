from __future__ import annotations
import argparse,json
from pathlib import Path

def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def arm(name: str, artifact: Path):
    validation=load(artifact/"validation.json")
    retrieval=load(artifact/"retrieval-arm.json")
    metrics=validation["metrics"]
    gt=[]
    for row in metrics.get("ground_truth",[]):
        pre=row.get("best_pre_cutoff") or {}
        gt.append({
            "source": row.get("source"),
            "initial_recovered": row.get("initial_recovered"),
            "final_recovered": row.get("final_recovered"),
            "best_pre_cutoff_rank": pre.get("pre_cutoff_rank"),
            "best_pre_cutoff_channel": pre.get("channel"),
            "best_fused_rank": pre.get("fused_rank"),
            "best_lexical_rank": pre.get("lexical_rank"),
            "best_dense_rank": pre.get("dense_rank"),
            "best_pre_cutoff_mode": pre.get("mode"),
            "best_pre_cutoff_need": pre.get("need"),
            "best_pre_cutoff_call_index": pre.get("call_index"),
        })
    return {
        "arm":name,
        "classification":validation.get("classification"),
        "retrieval":retrieval,
        "initial_gt":metrics.get("native_initial"),
        "final_gt":metrics.get("native_final"),
        "false_coverage_total":metrics.get("false_coverage_total"),
        "requirements":metrics.get("requirements"),
        "ground_truth":gt,
        "artifact":str(artifact),
    }

def main():
    p=argparse.ArgumentParser()
    p.add_argument("benchmark_dir",type=Path)
    p.add_argument("lexical",type=Path)
    p.add_argument("dense",type=Path)
    p.add_argument("hybrid",type=Path)
    a=p.parse_args()
    meta=load(a.benchmark_dir/"benchmark.json")
    freeze=load(a.benchmark_dir/"freeze.json") if (a.benchmark_dir/"freeze.json").exists() else None
    payload={"schema_version":1,"benchmark_id":meta["benchmark_id"],"reference_benchmark":"006","freeze":freeze,"arms":[arm("lexical",a.lexical),arm("dense",a.dense),arm("hybrid",a.hybrid)]}
    out=a.benchmark_dir/"comparison.json"
    out.write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(out)
if __name__=="__main__": main()
