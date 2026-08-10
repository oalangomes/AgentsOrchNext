"""Provider-independent semantic and graph retrieval intentions."""

from __future__ import annotations

from collections import deque
from typing import Protocol

from agentsorch.context import ContextItem
from agentsorch.contracts import GraphQueryIntent, SemanticSearchIntent


class SemanticRetrievalProvider(Protocol):
    provider_id: str

    def semantic_search(
        self, intent: SemanticSearchIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]: ...


class GraphRetrievalProvider(Protocol):
    provider_id: str

    def graph_query(
        self, intent: GraphQueryIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]: ...


class InMemoryGraphProvider:
    """Small deterministic graph provider useful for local indexes and tests."""

    def __init__(
        self,
        provider_id: str,
        *,
        nodes: dict[str, ContextItem],
        edges: dict[str, tuple[str, ...]],
    ) -> None:
        self.provider_id = provider_id
        self.nodes = nodes
        self.edges = edges

    def graph_query(
        self, intent: GraphQueryIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]:
        del scope
        if intent.depth < 1:
            raise ValueError("graph query depth must be positive")
        reverse: dict[str, list[str]] = {}
        for source, targets in self.edges.items():
            for target in targets:
                reverse.setdefault(target, []).append(source)
        queue: deque[tuple[str, int]] = deque([(intent.subject, 0)])
        visited = {intent.subject}
        selected: list[ContextItem] = []
        while queue:
            current, depth = queue.popleft()
            if depth >= intent.depth:
                continue
            neighbors = (
                reverse.get(current, [])
                if intent.direction in {"incoming", "dependents"}
                else self.edges.get(current, ())
            )
            for neighbor in neighbors:
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                queue.append((neighbor, depth + 1))
                item = self.nodes.get(neighbor)
                if item is not None and _matches_filters(item, intent.filters):
                    selected.append(item)
        return tuple(selected)


def _matches_filters(item: ContextItem, filters: dict[str, object]) -> bool:
    for key, expected in filters.items():
        actual = item.metadata.get(key)
        allowed = expected if isinstance(expected, list | tuple) else [expected]
        if actual not in allowed:
            return False
    return True
