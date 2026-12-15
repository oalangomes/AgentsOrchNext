"""Knowledge compatibility facade with lazily loaded legacy ingestion exports."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agentsorch.knowledge.ingestion import IngestionResult, KnowledgeError, SolrKnowledgeIndexer

__all__ = ["IngestionResult", "KnowledgeError", "SolrKnowledgeIndexer"]


def __dir__() -> list[str]:
    """Discover public legacy names without importing the ingestion module."""
    return sorted(set(globals()).union(__all__))


def __getattr__(name: str) -> object:
    """Load an explicitly requested legacy ingestion export on demand."""
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from agentsorch.knowledge.ingestion import IngestionResult, KnowledgeError, SolrKnowledgeIndexer

    return {
        "IngestionResult": IngestionResult,
        "KnowledgeError": KnowledgeError,
        "SolrKnowledgeIndexer": SolrKnowledgeIndexer,
    }[name]
