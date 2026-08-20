"""Knowledge ingestion exposed through the former module's public facade."""

from agentsorch.knowledge.ingestion import IngestionResult, KnowledgeError, SolrKnowledgeIndexer

__all__ = ["IngestionResult", "KnowledgeError", "SolrKnowledgeIndexer"]
