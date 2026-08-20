"""Provider-independent semantic and graph retrieval intentions."""

from __future__ import annotations

from collections import deque
from typing import Protocol, cast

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
        edge_types: dict[tuple[str, str], str] | None = None,
        max_depth: int = 3,
        max_items: int = 100,
    ) -> None:
        self.provider_id = provider_id
        self.nodes = nodes
        self.edges = edges
        self.edge_types = edge_types or {}
        self.max_depth = max_depth
        self.max_items = max_items

    @classmethod
    def from_config(cls, provider_id: str, config: dict[str, object]) -> InMemoryGraphProvider:
        max_depth = _positive_config_int(config, "max_depth", 3)
        max_items = _positive_config_int(config, "max_items", 100)
        raw_nodes = config.get("nodes", {})
        if not isinstance(raw_nodes, dict):
            raise ValueError("local-graph nodes must be a mapping")
        nodes: dict[str, ContextItem] = {}
        for raw_id, raw_node in raw_nodes.items():
            node_id = str(raw_id)
            if isinstance(raw_node, str):
                nodes[node_id] = ContextItem(
                    id=node_id,
                    knowledge_type="relationships",
                    source=f"graph://{provider_id}/{node_id}",
                    content=raw_node,
                )
                continue
            if not isinstance(raw_node, dict):
                raise ValueError(f"local-graph node {node_id!r} must be a mapping or string")
            node = cast(dict[object, object], raw_node)
            metadata = node.get("metadata", {})
            if not isinstance(metadata, dict):
                raise ValueError(f"local-graph node {node_id!r} metadata must be a mapping")
            nodes[node_id] = ContextItem(
                id=node_id,
                knowledge_type=str(node.get("knowledge_type", "relationships")),
                source=str(node.get("source", f"graph://{provider_id}/{node_id}")),
                content=str(node.get("content", node_id)),
                revision=str(node["revision"]) if node.get("revision") is not None else None,
                metadata={str(key): value for key, value in metadata.items()},
            )

        raw_edges = config.get("edges", [])
        if not isinstance(raw_edges, list):
            raise ValueError("local-graph edges must be a list")
        adjacency: dict[str, list[str]] = {}
        edge_types: dict[tuple[str, str], str] = {}
        for index, raw_edge in enumerate(raw_edges):
            if not isinstance(raw_edge, dict):
                raise ValueError(f"local-graph edge {index} must be a mapping")
            source = str(raw_edge.get("source", "")).strip()
            target = str(raw_edge.get("target", "")).strip()
            if not source or not target:
                raise ValueError(f"local-graph edge {index} requires source and target")
            relationship = str(raw_edge.get("type", "dependency"))
            adjacency.setdefault(source, []).append(target)
            edge_types[(source, target)] = relationship
            for node_id in (source, target):
                nodes.setdefault(
                    node_id,
                    ContextItem(
                        id=node_id,
                        knowledge_type="relationships",
                        source=f"graph://{provider_id}/{node_id}",
                        content=node_id,
                    ),
                )
        return cls(
            provider_id,
            nodes=nodes,
            edges={key: tuple(values) for key, values in adjacency.items()},
            edge_types=edge_types,
            max_depth=max_depth,
            max_items=max_items,
        )

    def graph_query(
        self, intent: GraphQueryIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]:
        del scope
        if intent.depth < 1 or intent.limit < 1:
            raise ValueError("graph query depth and limit must be positive")
        if intent.direction not in {"outgoing", "dependencies", "incoming", "dependents", "both"}:
            raise ValueError(f"unsupported graph query direction {intent.direction!r}")
        depth_limit = min(intent.depth, self.max_depth)
        item_limit = min(intent.limit, self.max_items)
        allowed_relationships = set(intent.relationship_types)
        reverse: dict[str, list[str]] = {}
        for source, targets in self.edges.items():
            for target in targets:
                reverse.setdefault(target, []).append(source)
        queue: deque[tuple[str, int]] = deque([(intent.subject, 0)])
        visited = {intent.subject}
        selected: list[ContextItem] = []
        while queue:
            current, depth = queue.popleft()
            if depth >= depth_limit:
                continue
            outgoing = [(current, item, item) for item in self.edges.get(current, ())]
            incoming = [(item, current, item) for item in reverse.get(current, [])]
            candidates = (
                incoming
                if intent.direction in {"incoming", "dependents"}
                else outgoing
                if intent.direction in {"outgoing", "dependencies"}
                else [*outgoing, *incoming]
            )
            for source, target, neighbor in candidates:
                relationship = self.edge_types.get((source, target), "dependency")
                if allowed_relationships and relationship not in allowed_relationships:
                    continue
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                queue.append((neighbor, depth + 1))
                item = self.nodes.get(neighbor)
                if item is not None and _matches_filters(item, intent.filters):
                    selected.append(item)
                    if len(selected) >= item_limit:
                        return tuple(selected)
        return tuple(selected)

    def search(
        self,
        *,
        query: str,
        profile: object,
        scope: dict[str, object],
        limit: int,
    ) -> tuple[ContextItem, ...]:
        subject = str(scope.get("target") or query).strip()
        profile_depth = int(getattr(profile, "max_depth", self.max_depth))
        retrieval_filters = getattr(profile, "retrieval_filters", {})
        filters = retrieval_filters if isinstance(retrieval_filters, dict) else {}
        return self.graph_query(
            GraphQueryIntent(
                relationship="related",
                subject=subject,
                direction="both",
                depth=min(profile_depth, self.max_depth),
                limit=min(limit, self.max_items),
                filters=filters,
            ),
            scope=scope,
        )


def _matches_filters(item: ContextItem, filters: dict[str, object]) -> bool:
    for key, expected in filters.items():
        actual = item.metadata.get(key)
        allowed = expected if isinstance(expected, list | tuple) else [expected]
        if actual not in allowed:
            return False
    return True


def _positive_config_int(config: dict[str, object], key: str, default: int) -> int:
    try:
        value = int(str(config.get(key, default)))
    except ValueError as exc:
        raise ValueError(f"local-graph {key} must be an integer") from exc
    if value < 1:
        raise ValueError(f"local-graph {key} must be positive")
    return value
