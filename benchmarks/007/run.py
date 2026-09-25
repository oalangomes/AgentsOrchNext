from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCHMARK006_NATIVE = HERE.parent / "006" / "native"
if str(BENCHMARK006_NATIVE) not in sys.path:
    sys.path.insert(0, str(BENCHMARK006_NATIVE))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import harness as benchmark006_harness  # noqa: E402
from codebase_memory_backend import register_benchmark_backend  # noqa: E402
from codebase_memory_mcp_client import CodebaseMemoryMcpClient  # noqa: E402


BENCHMARK_ID = "007-codebase-memory-external-code-intelligence-v1"


def _project_from_payload(payload: object) -> str | None:
    if isinstance(payload, dict):
        project = payload.get("project")
        if isinstance(project, str) and project.strip():
            return project.strip()
        for value in payload.values():
            found = _project_from_payload(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _project_from_payload(value)
            if found:
                return found
    return None


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark 007 Codebase Memory MCP system-level runner"
    )
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--agentsorch-root", type=Path, required=True)
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--demand", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--control-snapshot", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--candidate-budget", type=int, required=True)
    parser.add_argument("--cbm-binary", required=True)
    parser.add_argument(
        "--arm",
        choices=(
            "semantic",
            "semantic_tokens",
            "semantic_rrf",
            "bm25",
            "trace",
            "query_graph",
            "search_code",
            "enrich",
        ),
        default="semantic",
    )
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    index_client = CodebaseMemoryMcpClient(args.cbm_binary)
    indexed_started = time.monotonic()
    try:
        cbm_version = index_client.version()
        index_payload = index_client.index_repository(workspace)
        project = _project_from_payload(index_payload)
        if not project:
            raise RuntimeError(
                "Codebase Memory index_repository did not expose a project identity"
            )
        index_duration_ms = int((time.monotonic() - indexed_started) * 1000)
        index_tool_calls = [
            item.to_mapping() for item in index_client.observations
        ]
        index_stderr_tail = list(index_client.stderr_tail)
    finally:
        index_client.close()

    os.environ["BENCHMARK_CODEBASE_MEMORY_PROJECT"] = project
    os.environ["CODEBASE_MEMORY_BINARY"] = args.cbm_binary
    os.environ["BENCHMARK_CODEBASE_MEMORY_ARM"] = args.arm

    backend = register_benchmark_backend()
    backend_telemetry: dict[str, object] = {}
    try:
        execution_path = benchmark006_harness.run_native_context(
            workspace=workspace,
            agentsorch_root=args.agentsorch_root.resolve(),
            config_dir=args.config_dir.resolve(),
            demand_path=args.demand.resolve(),
            fixture_path=args.fixture.resolve(),
            repository_id=args.repository,
            solr_index_path=args.control_snapshot.resolve(),
            output_dir=output_dir,
            candidate_budget=args.candidate_budget,
        )
        backend_telemetry = backend.telemetry()
    finally:
        if not backend_telemetry:
            backend_telemetry = backend.telemetry()
        backend.close()

    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    if not isinstance(execution, dict):
        raise RuntimeError("Benchmark 006 harness emitted an invalid execution artifact")
    execution["benchmark"] = BENCHMARK_ID
    identity = execution.setdefault("identity", {})
    if isinstance(identity, dict):
        identity["treatment_backend"] = "codebase-memory"
        identity["codebase_memory_version"] = cbm_version
        identity["codebase_memory_project"] = project
        identity["codebase_memory_arm"] = args.arm
    controls = execution.setdefault("controls", {})
    if isinstance(controls, dict):
        controls["comparison_scope"] = "system-level"
        controls["candidate_acquisition"] = {
            "semantic": "codebase-memory.search_graph.semantic_query",
            "semantic_tokens": "codebase-memory.search_graph.semantic_query.atomic_tokens",
            "semantic_rrf": "codebase-memory.search_graph.semantic_query.per-token+rrf",
            "bm25": "codebase-memory.search_graph.bm25",
            "trace": "codebase-memory.search_graph.bm25+trace_path",
            "query_graph": "codebase-memory.search_graph.bm25+query_graph",
            "search_code": "codebase-memory.search_code",
            "enrich": "codebase-memory.search_graph.bm25+get_code_snippet+get_file_outline",
        }[args.arm]
        controls["codebase_memory_representation"] = (
            "tree-sitter-plus-hybrid-lsp-persistent-knowledge-graph"
        )
        controls["projection_v3_role"] = (
            "frozen Benchmark 006 harness control only; Codebase Memory does not consume "
            "AgentsOrch Projection v3"
        )
        controls["ground_truth_available_to_runtime"] = False
    _write_json(execution_path, execution)

    telemetry = {
        "schema_version": 1,
        "benchmark": BENCHMARK_ID,
        "codebase_memory": {
            "binary": args.cbm_binary,
            "version": cbm_version,
            "project": project,
            "cache_dir": os.environ.get("CBM_CACHE_DIR"),
            "allowed_root": os.environ.get("CBM_ALLOWED_ROOT"),
            "index_duration_ms": index_duration_ms,
            "index_result": index_payload,
            "index_tool_calls": index_tool_calls,
            "index_stderr_tail": index_stderr_tail,
        },
        "runtime_backend": backend_telemetry,
    }
    _write_json(output_dir / "cbm-telemetry.json", telemetry)
    _write_json(
        output_dir / "retrieval-arm.json",
        {
            "schema_version": 1,
            "benchmark": BENCHMARK_ID,
            "backend": "codebase-memory",
            "retrieval_mode": args.arm,
            "comparison_scope": "system-level",
            "candidate_budget_after_file_normalization": args.candidate_budget,
            "representation": (
                "Codebase Memory Tree-sitter/Hybrid-LSP knowledge graph; "
                "not AgentsOrch Projection v3"
            ),
            "graph_expansion": args.arm in {"trace", "query_graph"},
            "native_enrichment": args.arm == "enrich",
            "allowed_tools": (
                ["index_repository", "search_graph", "trace_path"]
                if args.arm == "trace"
                else (
                    ["index_repository", "search_graph", "query_graph"]
                    if args.arm == "query_graph"
                    else (
                        ["index_repository", "search_code"]
                        if args.arm == "search_code"
                        else (
                            [
                                "index_repository",
                                "search_graph",
                                "get_code_snippet",
                                "get_file_outline",
                            ]
                            if args.arm == "enrich"
                            else ["index_repository", "search_graph"]
                        )
                    )
                )
            ),
            "codebase_memory_version": cbm_version,
        },
    )
    print(
        json.dumps(
            {
                "execution_artifact": str(execution_path),
                "telemetry_artifact": str(output_dir / "cbm-telemetry.json"),
                "project": project,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
