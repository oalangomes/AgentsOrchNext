"""Execute the first paired SAP Commerce G0/G1 development smoke."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

from agentsorch.configuration import load_config

from benchmarks.executor.core import BENCHMARK_SPECS, build_plan, load_manifest
from benchmarks.sap_commerce_retrieval.contracts import (
    CANDIDATE_BUDGET,
    GENERIC_ARM,
    INDEX_MAX_FILE_BYTES,
    INDEX_MAX_FILES,
    INDEX_MAX_TOTAL_BYTES,
    SAP_ARM,
    compare_arm_controls,
    controls_from_mapping,
)
from benchmarks.sap_commerce_retrieval.evaluate import build_sap_context_evaluation
from benchmarks.sap_commerce_retrieval.ground_truth import compile_evaluator_annotations
from benchmarks.sap_commerce_retrieval.harness import (
    execute_context,
    index_arm,
    load_json,
    scenario_from_ground_truth,
    verify_frozen_source,
    write_arm_config,
)


ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = Path(__file__).resolve().parent
GROUND_TRUTH_PATH = PACKAGE_ROOT / "development-ground-truth.json"
PROTOCOL_PATH = PACKAGE_ROOT / "protocol.json"
CONFIG_TEMPLATE = PACKAGE_ROOT / "config" / "config.yaml"


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SAP Commerce paired Solr development smoke")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--candidate-budget", type=int, required=True)
    parser.add_argument("--benchmark-spec", required=True)
    return parser.parse_args()


def _json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _worktree(repository: Path, revision: str, target: Path) -> None:
    subprocess.run(
        ("git", "-C", str(repository), "worktree", "add", "--detach", str(target), revision),
        check=True,
        capture_output=True,
        text=True,
    )


def _remove_worktree(repository: Path, target: Path) -> None:
    subprocess.run(
        ("git", "-C", str(repository), "worktree", "remove", "--force", str(target)),
        check=False,
        capture_output=True,
        text=True,
    )


def _paired_metric_summary(generic: dict, sap: dict) -> dict[str, object]:
    generic_macro = generic["aggregate"]["macro"]
    sap_macro = sap["aggregate"]["macro"]
    metrics = (
        "required_evidence_coverage",
        "useful_context_yield",
        "irrelevant_context_ratio",
        "duplicate_context_ratio",
        "false_coverage_rate",
        "unresolved_need_rate",
    )
    paired: dict[str, object] = {}
    for metric in metrics:
        left = generic_macro.get(metric)
        right = sap_macro.get(metric)
        paired[metric] = {
            "g0": left,
            "g1": right,
            "delta_g1_minus_g0": (
                right - left
                if isinstance(left, (int, float)) and isinstance(right, (int, float))
                else None
            ),
        }
    paired["mrr"] = {
        "g0": generic["acquisition"]["mrr"],
        "g1": sap["acquisition"]["mrr"],
        "delta_g1_minus_g0": sap["acquisition"]["mrr"] - generic["acquisition"]["mrr"],
    }
    return paired


def main() -> int:
    args = _args()
    if args.candidate_budget != CANDIDATE_BUDGET:
        raise ValueError(f"SAP benchmark candidate budget is frozen at {CANDIDATE_BUDGET}")
    spec = BENCHMARK_SPECS.get(args.benchmark_spec)
    if spec is None or args.benchmark_spec != "sap-commerce-development":
        raise ValueError("driver requires the frozen sap-commerce-development spec")

    protocol = load_json(PROTOCOL_PATH)
    ground_truth = load_json(GROUND_TRUTH_PATH)
    corpus = ground_truth.get("corpus")
    if not isinstance(corpus, dict):
        raise ValueError("development Ground Truth lacks corpus identity")
    scenario_id = str(protocol["scenario_id"])
    context_budget = int(protocol["context_budget"])
    raw_indexing = protocol.get("indexing")
    if not isinstance(raw_indexing, dict):
        raise ValueError("SAP benchmark protocol lacks frozen indexing controls")
    index_max_files = int(raw_indexing.get("max_files", 0))
    index_max_file_bytes = int(raw_indexing.get("max_file_bytes", 0))
    index_max_total_bytes = int(raw_indexing.get("max_total_bytes", 0))
    if (
        index_max_files,
        index_max_file_bytes,
        index_max_total_bytes,
    ) != (
        INDEX_MAX_FILES,
        INDEX_MAX_FILE_BYTES,
        INDEX_MAX_TOTAL_BYTES,
    ):
        raise ValueError("SAP benchmark indexing controls drift from frozen v1 contract")
    scenario = scenario_from_ground_truth(ground_truth, scenario_id)
    compile_evaluator_annotations(ground_truth)

    if str(corpus["revision"]) != spec.corpus_revision:
        raise ValueError("executor spec and development GT revision differ")
    if str(corpus["source_corpus_checksum"]).removeprefix("sha256:") != spec.corpus_checksum:
        raise ValueError("executor spec and development GT checksum differ")

    solr = {
        GENERIC_ARM: (
            os.environ.get("SOLR_URL_G0", ""),
            os.environ.get("SOLR_COLLECTION_G0", ""),
        ),
        SAP_ARM: (
            os.environ.get("SOLR_URL_G1", ""),
            os.environ.get("SOLR_COLLECTION_G1", ""),
        ),
    }
    if any(not url or not collection for url, collection in solr.values()):
        raise ValueError("paired SAP driver requires isolated G0/G1 Solr endpoints/collections")
    if solr[GENERIC_ARM][1] == solr[SAP_ARM][1]:
        raise ValueError("G0 and G1 must not share a Solr collection")

    run_id = os.environ.get("GITHUB_RUN_ID") or uuid.uuid4().hex[:12]
    output = PACKAGE_ROOT / ".artifacts" / f"development-smoke-{run_id}"
    output.mkdir(parents=True, exist_ok=False)
    source_execution: dict[str, object] = {}
    manifest_path = os.environ.get("MANIFEST_PATH", "").strip()
    repository_sha = os.environ.get("BENCHMARK_SHA", "").strip()
    if manifest_path and repository_sha:
        resolved_manifest = Path(manifest_path)
        if not resolved_manifest.is_absolute():
            resolved_manifest = ROOT / resolved_manifest
        governed_payload = load_manifest(resolved_manifest.resolve())
        governed_plan = build_plan(governed_payload, repository_sha)
        source_execution = {
            "repository_sha": governed_plan["repository_sha"],
            "manifest_fingerprint": governed_plan["manifest_fingerprint"],
            "execution_identity": governed_plan["execution_identity"],
            "manifest_path": str(Path(manifest_path)),
        }

    with tempfile.TemporaryDirectory(prefix="agentsorch-sap-benchmark-") as temporary:
        executions: dict[str, dict] = {}
        evaluations: dict[str, dict] = {}
        worktrees: list[Path] = []
        try:
            for arm in (GENERIC_ARM, SAP_ARM):
                workspace = Path(temporary) / "corpus" / arm
                _worktree(args.corpus.resolve(), spec.corpus_revision, workspace)
                worktrees.append(workspace)
                verify_frozen_source(
                    workspace,
                    revision=spec.corpus_revision,
                    git_root_tree=str(corpus["git_root_tree"]),
                    source_checksum=str(corpus["source_corpus_checksum"]),
                )
                url, collection = solr[arm]
                config_dir = Path(temporary) / "config" / arm
                write_arm_config(
                    CONFIG_TEMPLATE,
                    config_dir,
                    solr_url=url,
                    collection=collection,
                    context_budget=context_budget,
                    candidate_budget=args.candidate_budget,
                )
                config = load_config(
                    workspace,
                    config_dir=config_dir,
                    include_global=False,
                )
                indexing, controls = index_arm(
                    workspace=workspace,
                    repository_id=spec.corpus_repository,
                    revision=spec.corpus_revision,
                    arm=arm,
                    solr_url=url,
                    collection=collection,
                    config=config,
                    context_budget=context_budget,
                    source_checksum=str(corpus["source_corpus_checksum"]),
                    index_max_files=index_max_files,
                    index_max_file_bytes=index_max_file_bytes,
                    index_max_total_bytes=index_max_total_bytes,
                )
                execution = execute_context(
                    workspace=workspace,
                    agentsorch_root=ROOT,
                    repository_id=spec.corpus_repository,
                    revision=spec.corpus_revision,
                    scenario=scenario,
                    arm=arm,
                    config=config,
                    controls=controls,
                )
                evaluation = build_sap_context_evaluation(
                    execution=execution,
                    ground_truth=ground_truth,
                    scenario_id=scenario_id,
                    source_execution=source_execution,
                )
                arm_dir = output / arm
                _json(arm_dir / "indexing.json", indexing)
                _json(arm_dir / "execution.json", execution)
                _json(arm_dir / "evaluation.json", evaluation)
                executions[arm] = execution
                evaluations[arm] = evaluation
        finally:
            for workspace in reversed(worktrees):
                _remove_worktree(args.corpus.resolve(), workspace)

    generic_controls = controls_from_mapping(executions[GENERIC_ARM]["arm_controls"])
    sap_controls = controls_from_mapping(executions[SAP_ARM]["arm_controls"])
    comparability = compare_arm_controls(generic_controls, sap_controls)
    comparison = {
        "schema_version": 1,
        "benchmark_id": "sap-commerce-retrieval-v1",
        "phase": "development-smoke",
        "scenario_id": scenario_id,
        "comparability": comparability,
        "paired_metrics": _paired_metric_summary(
            evaluations[GENERIC_ARM],
            evaluations[SAP_ARM],
        ),
        "note": "Development smoke proves execution/evaluation wiring; it is not a promotion decision.",
    }
    validation = {
        "schema_version": 1,
        "status": comparability["status"],
        "scenario_id": scenario_id,
        "arms": [GENERIC_ARM, SAP_ARM],
        "context_budget": context_budget,
        "candidate_budget": args.candidate_budget,
        "indexing": {
            "max_files": index_max_files,
            "max_file_bytes": index_max_file_bytes,
            "max_total_bytes": index_max_total_bytes,
        },
    }
    _json(output / "protocol.json", protocol)
    _json(output / "comparison.json", comparison)
    _json(output / "validation.json", validation)
    print(output.resolve())
    return 0 if comparability["status"] == "comparable" else 2


if __name__ == "__main__":
    raise SystemExit(main())
