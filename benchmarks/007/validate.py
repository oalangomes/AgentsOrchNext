from __future__ import annotations

import argparse
import importlib.util
import json
from collections.abc import Mapping
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCHMARK006_VALIDATE = HERE.parent / "006" / "native" / "validate.py"


def _load_benchmark006_validate():
    spec = importlib.util.spec_from_file_location(
        "benchmark006_native_validate",
        BENCHMARK006_VALIDATE,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"unable to load Benchmark 006 validator: {BENCHMARK006_VALIDATE}"
        )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


benchmark006_validate = _load_benchmark006_validate()


BENCHMARK_ID = "007-codebase-memory-external-code-intelligence-v1"


def _load(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return {str(key): value for key, value in payload.items()}


def validate(
    execution_path: Path,
    truth_path: Path,
    telemetry_path: Path,
) -> tuple[bool, dict[str, object]]:
    base_valid, result = benchmark006_validate.validate(execution_path, truth_path)
    execution = _load(execution_path)
    telemetry = _load(telemetry_path)

    controls = execution.get("controls")
    controls = controls if isinstance(controls, Mapping) else {}
    identity = execution.get("identity")
    identity = identity if isinstance(identity, Mapping) else {}
    runtime_backend = telemetry.get("runtime_backend")
    runtime_backend = runtime_backend if isinstance(runtime_backend, Mapping) else {}
    searches = runtime_backend.get("searches")
    searches = searches if isinstance(searches, list) else []
    tool_calls = runtime_backend.get("tool_calls")
    tool_calls = tool_calls if isinstance(tool_calls, list) else []

    cbm = telemetry.get("codebase_memory")
    cbm = cbm if isinstance(cbm, Mapping) else {}
    index_tool_calls = cbm.get("index_tool_calls")
    index_tool_calls = index_tool_calls if isinstance(index_tool_calls, list) else []
    arm = str(runtime_backend.get("arm", identity.get("codebase_memory_arm", "semantic")))
    runtime_tool_names = [
        str(item.get("tool"))
        for item in tool_calls
        if isinstance(item, Mapping)
    ]
    if arm == "trace":
        runtime_tools_match_arm = (
            bool(runtime_tool_names)
            and all(name in {"search_graph", "trace_path"} for name in runtime_tool_names)
            and "trace_path" in runtime_tool_names
        )
    elif arm == "query_graph":
        runtime_tools_match_arm = (
            bool(runtime_tool_names)
            and all(name in {"search_graph", "query_graph"} for name in runtime_tool_names)
            and "query_graph" in runtime_tool_names
        )
    elif arm == "search_code":
        runtime_tools_match_arm = bool(runtime_tool_names) and all(
            name == "search_code" for name in runtime_tool_names
        )
    elif arm == "enrich":
        runtime_tools_match_arm = (
            bool(runtime_tool_names)
            and all(
                name in {"search_graph", "get_code_snippet", "get_file_outline"}
                for name in runtime_tool_names
            )
            and "get_code_snippet" in runtime_tool_names
            and "get_file_outline" in runtime_tool_names
        )
    else:
        runtime_tools_match_arm = bool(runtime_tool_names) and all(
            name == "search_graph" for name in runtime_tool_names
        )

    extra_validity = {
        "benchmark_identity_007": execution.get("benchmark") == BENCHMARK_ID,
        "system_level_comparison_declared": controls.get("comparison_scope")
        == "system-level",
        "ground_truth_hidden_from_runtime": controls.get(
            "ground_truth_available_to_runtime"
        )
        is False,
        "cbm_representation_not_mislabeled_projection_v3": (
            "does not consume AgentsOrch Projection v3"
            in str(controls.get("projection_v3_role", ""))
        ),
        "treatment_backend_is_codebase_memory": identity.get("treatment_backend")
        == "codebase-memory",
        "index_uses_only_index_repository": bool(index_tool_calls)
        and all(
            isinstance(item, Mapping) and item.get("tool") == "index_repository"
            for item in index_tool_calls
        ),
        "runtime_arm_identity_consistent": arm
        == str(identity.get("codebase_memory_arm", arm)),
        "runtime_tools_match_arm": runtime_tools_match_arm,
        "candidate_budget_after_normalization_respected": bool(searches)
        and all(
            isinstance(item, Mapping)
            and int(str(item.get("candidates_returned", 0))) <= 80
            for item in searches
        ),
        "isolated_cache_recorded": bool(cbm.get("cache_dir")),
        "allowed_root_recorded": bool(cbm.get("allowed_root")),
    }
    valid = base_valid and all(extra_validity.values())

    validity = result.get("validity")
    if isinstance(validity, dict):
        validity.update(extra_validity)
    result["benchmark"] = BENCHMARK_ID
    result["classification"] = (
        "valid" if valid else "E / invalid controlled measurement"
    )
    verdict = result.get("verdict")
    if isinstance(verdict, dict):
        verdict["controlled_arm_a_b_measurement"] = "not-applicable-system-level"
        verdict["system_level_cbm_measurement"] = "valid" if valid else "invalid"
        if not valid:
            verdict["reason"] = "Benchmark 007 system-level invariant failure"

    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        metrics["codebase_memory"] = {
            "version": cbm.get("version"),
            "project": cbm.get("project"),
            "arm": arm,
            "index_duration_ms": cbm.get("index_duration_ms"),
            "index_tool_calls": len(index_tool_calls),
            "runtime_tool_calls": len(tool_calls),
            "searches": searches,
        }
    result["methodology"] = {
        "comparison_scope": "system-level",
        "shared_controls": (
            "Benchmark 006 frozen corpus, demand, ContextNeed fixture, candidate budget, "
            "Resolver/QueryPlan/follow-up/runtime harness"
        ),
        "representation_difference": (
            "Codebase Memory owns Tree-sitter/Hybrid-LSP graph indexing and does not consume "
            "AgentsOrch Projection v3; do not interpret this arm as a pure "
            "retrieval-engine ablation."
        ),
        "ground_truth_available_to_runtime": False,
        "retrieval_arm": arm,
    }
    return valid, result


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Benchmark 007 execution")
    parser.add_argument("execution", type=Path)
    parser.add_argument("ground_truth", type=Path)
    parser.add_argument("telemetry", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    valid, result = validate(
        args.execution.resolve(),
        args.ground_truth.resolve(),
        args.telemetry.resolve(),
    )
    rendered = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
