"""Benchmark-local Codebase Memory acquisition backend for Benchmark 007."""

from __future__ import annotations

import subprocess
import time

from agentsorch.knowledge.retrieval import RetrievalBackendCapabilities
from agentsorch.knowledge.search import (
    KnowledgeSearchError,
    KnowledgeSearchResponse,
    SearchIntent,
    SearchRequirement,
    SearchScope,
    register_knowledge_search_backend,
)

from codebase_memory_mcp_client import CodebaseMemoryError, CodebaseMemoryMcpClient
from codebase_memory_normalize import (
    normalize_search_payload,
    qualified_names_from_trace_payload,
    seed_qualified_names,
    query_graph_arguments,
    search_payload_from_query_graph,
    search_argument_set,
    search_code_arguments,
    trace_resolution_arguments,
    trace_seed_arguments,
)


class CodebaseMemoryBackend:
    """Experimental search_graph-only KnowledgeSearchBackend."""

    backend_id = "codebase-memory"
    retrieval_capabilities = RetrievalBackendCapabilities(dense=True)

    def __init__(self) -> None:
        self._client: CodebaseMemoryMcpClient | None = None
        self._binary: str | None = None
        self._project: str | None = None
        self._arm = "semantic"
        self._searches: list[dict[str, object]] = []

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None

    def telemetry(self) -> dict[str, object]:
        return {
            "backend": self.backend_id,
            "project": self._project,
            "arm": self._arm,
            "tool_calls": (
                [item.to_mapping() for item in self._client.observations]
                if self._client is not None
                else []
            ),
            "searches": list(self._searches),
        }

    def search(
        self,
        intent: SearchIntent,
        scope: SearchScope,
        requirements: tuple[SearchRequirement, ...],
    ) -> KnowledgeSearchResponse:
        started = time.monotonic()
        settings = scope.settings
        binary = _required_string(settings, "binary")
        project = _required_string(settings, "project")
        multiplier = _positive_int(settings.get("raw_limit_multiplier", 4))
        raw_limit = max(scope.max_results, scope.max_results * multiplier)
        arm = str(settings.get("arm", "semantic")).strip() or "semantic"
        if arm not in {"semantic", "bm25", "trace", "query_graph", "search_code"}:
            raise KnowledgeSearchError(
                f"unsupported Codebase Memory benchmark arm: {arm!r}",
                category="schema_mismatch",
                metadata={"backend": self.backend_id, "arm": arm},
            )
        self._arm = arm
        client = self._ensure_client(binary, project)

        trace_details: dict[str, object] = {}
        try:
            if arm == "trace" and scope.mode != "repository_source":
                payloads, arguments, trace_details = self._trace_payloads(
                    client=client,
                    intent=intent,
                    project=project,
                    raw_limit=raw_limit,
                    settings=settings,
                )
            elif arm == "query_graph" and scope.mode != "repository_source":
                payloads, arguments, trace_details = self._query_graph_payloads(
                    client=client,
                    intent=intent,
                    project=project,
                    raw_limit=raw_limit,
                    settings=settings,
                )
            elif arm == "search_code" and scope.mode != "repository_source":
                arguments = [
                    search_code_arguments(
                        intent,
                        project=project,
                        result_limit=min(raw_limit, 500),
                    )
                ]
                payloads = [
                    client.call_tool("search_code", arguments[0])
                ]
                trace_details = {
                    "search_code_pattern": arguments[0]["pattern"],
                    "search_code_result_limit": arguments[0]["result_limit"],
                }
            else:
                arguments = search_argument_set(
                    intent,
                    scope=scope,
                    project=project,
                    raw_limit=raw_limit,
                    arm="bm25" if arm in {"query_graph", "search_code"} else arm,
                )
                payloads = [
                    client.call_tool("search_graph", item) for item in arguments
                ]
        except (CodebaseMemoryError, OSError, subprocess.SubprocessError) as exc:
            raise KnowledgeSearchError(
                f"Codebase Memory MCP acquisition failed: {exc}",
                category="unavailable",
                metadata={"backend": self.backend_id, "project": project, "arm": arm},
            ) from exc

        results, stats = normalize_search_payload(
            {"calls": payloads},
            intent=intent,
            scope=scope,
            raw_limit=raw_limit,
            alignment_policy=(
                "native_score" if arm == "semantic" else "intent_token_overlap"
            ),
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        search_record = {
            "mode": scope.mode,
            "arm": arm,
            "project": project,
            "queries": arguments,
            **trace_details,
            **stats,
            "duration_ms": duration_ms,
        }
        self._searches.append(search_record)
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="success",
            results=results,
            metadata={
                "search_graph_only": arm not in {"trace", "query_graph", "search_code"},
                "retrieval_arm": arm,
                "graph_expansion": arm in {"trace", "query_graph"},
                "system_level_representation": "codebase-memory-knowledge-graph",
                "raw_candidate_budget": raw_limit,
                "candidate_budget_after_file_normalization": scope.max_results,
                "requirements_received": [item.to_mapping() for item in requirements],
                **stats,
            },
            duration_ms=duration_ms,
        )

    def _trace_payloads(
        self,
        *,
        client: CodebaseMemoryMcpClient,
        intent: SearchIntent,
        project: str,
        raw_limit: int,
        settings: dict[str, object],
    ) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
        seed_limit = min(
            raw_limit,
            _positive_int(settings.get("trace_seed_search_limit", 80)),
        )
        seed_count = _positive_int(settings.get("trace_seed_count", 4))
        trace_depth = _positive_int(settings.get("trace_depth", 2))
        trace_limit = min(
            raw_limit,
            _positive_int(settings.get("trace_limit", 80)),
        )

        seed_args = trace_seed_arguments(
            intent,
            project=project,
            limit=seed_limit,
        )
        seed_payload = client.call_tool("search_graph", seed_args)
        seed_qns = seed_qualified_names(
            seed_payload,
            intent=intent,
            limit=seed_count,
        )

        trace_payloads: list[dict[str, object]] = []
        trace_calls: list[dict[str, object]] = []
        trace_errors: list[dict[str, str]] = []
        traced_qns: list[str] = []
        seen_qns: set[str] = set()

        for seed_qn in seed_qns:
            trace_args = {
                "project": project,
                "function_name": seed_qn,
                "direction": "both",
                "depth": trace_depth,
                "limit": trace_limit,
                "max_output_tokens": 20000,
                "include_tests": True,
                "format": "json",
            }
            trace_calls.append(trace_args)
            try:
                payload = client.call_tool("trace_path", trace_args)
            except CodebaseMemoryError as exc:
                trace_errors.append({"seed": seed_qn, "error": str(exc)})
                continue
            trace_payloads.append(payload)
            for qn in qualified_names_from_trace_payload(payload):
                folded = qn.casefold()
                if folded in seen_qns:
                    continue
                seen_qns.add(folded)
                traced_qns.append(qn)

        resolve_qns: list[str] = []
        resolve_seen: set[str] = set()
        for qn in [*seed_qns, *traced_qns]:
            folded = qn.casefold()
            if folded in resolve_seen:
                continue
            resolve_seen.add(folded)
            resolve_qns.append(qn)

        resolution_args = trace_resolution_arguments(
            tuple(resolve_qns),
            project=project,
            limit=min(raw_limit, 80),
        )
        result_payloads: list[dict[str, object]] = []
        arguments: list[dict[str, object]] = [seed_args, *trace_calls]
        if resolution_args is not None:
            result_payloads.append(client.call_tool("search_graph", resolution_args))
            arguments.append(resolution_args)
        # Structural expansion is the treatment. Keep the BM25 seed page only as
        # a fallback after resolved graph candidates so the raw budget cannot
        # silently turn this arm back into BM25.
        result_payloads.append(seed_payload)

        return result_payloads, arguments, {
            "trace_seed_qns": list(seed_qns),
            "trace_seed_count": len(seed_qns),
            "trace_path_calls": len(trace_calls),
            "trace_path_successes": len(trace_payloads),
            "trace_path_errors": trace_errors,
            "trace_qualified_names": len(traced_qns),
            "trace_resolved_qualified_names": len(resolve_qns),
            "trace_depth": trace_depth,
            "trace_include_tests": True,
        }

    def _query_graph_payloads(
        self,
        *,
        client: CodebaseMemoryMcpClient,
        intent: SearchIntent,
        project: str,
        raw_limit: int,
        settings: dict[str, object],
    ) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
        seed_limit = min(
            raw_limit,
            _positive_int(settings.get("query_graph_seed_search_limit", 80)),
        )
        seed_count = _positive_int(settings.get("query_graph_seed_count", 4))
        graph_rows = min(
            raw_limit,
            _positive_int(settings.get("query_graph_max_rows", 80)),
        )
        graph_depth = min(
            2,
            _positive_int(settings.get("query_graph_depth", 2)),
        )

        seed_args = trace_seed_arguments(
            intent,
            project=project,
            limit=seed_limit,
        )
        seed_payload = client.call_tool("search_graph", seed_args)
        seed_qns = seed_qualified_names(
            seed_payload,
            intent=intent,
            limit=seed_count,
        )
        graph_args = query_graph_arguments(
            seed_qns,
            project=project,
            max_rows=graph_rows,
            depth=graph_depth,
        )
        graph_payloads = [
            client.call_tool("query_graph", item) for item in graph_args
        ]
        normalized_graph = search_payload_from_query_graph(graph_payloads)
        # Multi-hop graph results are the treatment; BM25 is seed/fallback only.
        return [normalized_graph, seed_payload], [seed_args, *graph_args], {
            "query_graph_seed_qns": list(seed_qns),
            "query_graph_seed_count": len(seed_qns),
            "query_graph_calls": len(graph_args),
            "query_graph_depth": graph_depth,
            "query_graph_max_rows": graph_rows,
        }

    def _ensure_client(
        self,
        binary: str,
        project: str,
    ) -> CodebaseMemoryMcpClient:
        if self._client is None or self._binary != binary:
            self.close()
            self._client = CodebaseMemoryMcpClient(binary)
            self._client.start()
            self._binary = binary
        self._project = project
        return self._client


def _required_string(settings: dict[str, object], key: str) -> str:
    value = settings.get(key)
    if not isinstance(value, str) or not value.strip():
        raise KnowledgeSearchError(
            f"Codebase Memory backend setting {key!r} is required",
            category="schema_mismatch",
            metadata={"backend": CodebaseMemoryBackend.backend_id, "setting": key},
        )
    return value.strip()


def _positive_int(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("expected positive integer")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("expected positive integer") from exc
    if parsed <= 0:
        raise ValueError("expected positive integer")
    return parsed


BENCHMARK_BACKEND = CodebaseMemoryBackend()


def register_benchmark_backend() -> CodebaseMemoryBackend:
    register_knowledge_search_backend(BENCHMARK_BACKEND, replace=True)
    return BENCHMARK_BACKEND
