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
    search_argument_set,
)


class CodebaseMemoryBackend:
    """Experimental search_graph-only KnowledgeSearchBackend."""

    backend_id = "codebase-memory"
    retrieval_capabilities = RetrievalBackendCapabilities(dense=True)

    def __init__(self) -> None:
        self._client: CodebaseMemoryMcpClient | None = None
        self._binary: str | None = None
        self._project: str | None = None
        self._searches: list[dict[str, object]] = []

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None

    def telemetry(self) -> dict[str, object]:
        return {
            "backend": self.backend_id,
            "project": self._project,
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
        client = self._ensure_client(binary, project)

        arguments = search_argument_set(
            intent,
            scope=scope,
            project=project,
            raw_limit=raw_limit,
        )
        payloads: list[dict[str, object]] = []
        try:
            for item in arguments:
                payloads.append(client.call_tool("search_graph", item))
        except (CodebaseMemoryError, OSError, subprocess.SubprocessError) as exc:
            raise KnowledgeSearchError(
                f"Codebase Memory MCP search_graph failed: {exc}",
                category="unavailable",
                metadata={"backend": self.backend_id, "project": project},
            ) from exc

        results, stats = normalize_search_payload(
            {"calls": payloads},
            intent=intent,
            scope=scope,
            raw_limit=raw_limit,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        search_record = {
            "mode": scope.mode,
            "project": project,
            "queries": arguments,
            **stats,
            "duration_ms": duration_ms,
        }
        self._searches.append(search_record)
        return KnowledgeSearchResponse(
            backend=self.backend_id,
            status="success",
            results=results,
            metadata={
                "search_graph_only": True,
                "system_level_representation": "codebase-memory-knowledge-graph",
                "raw_candidate_budget": raw_limit,
                "candidate_budget_after_file_normalization": scope.max_results,
                "requirements_received": [item.to_mapping() for item in requirements],
                **stats,
            },
            duration_ms=duration_ms,
        )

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
