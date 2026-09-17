"""Backend-neutral contracts for repository knowledge-pack activation."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.semantic_indexing import KnowledgeDocumentEnricher


class RepositoryKnowledgePack(Protocol):
    """Workspace-selected bundle of repository semantic indexing capabilities."""

    pack_id: str
    version: str

    def matches(self, workspace: Path) -> bool:
        """Return whether explicit workspace evidence activates this pack."""
        ...

    def configure(self, config: RepositoryIndexConfig) -> RepositoryIndexConfig:
        """Return bounded indexing configuration required by this pack."""
        ...

    def semantic_enrichers(self) -> tuple[KnowledgeDocumentEnricher, ...]:
        """Return ordered semantic enrichers contributed by this pack."""
        ...


def select_repository_knowledge_packs(
    workspace: Path,
    packs: Iterable[RepositoryKnowledgePack],
) -> tuple[RepositoryKnowledgePack, ...]:
    """Select active packs deterministically without domain-specific branching."""

    active: list[RepositoryKnowledgePack] = []
    identities: set[str] = set()
    for pack in packs:
        identity = pack.pack_id.strip()
        version = pack.version.strip()
        if not identity or not version:
            raise ValueError("repository knowledge packs require non-empty id and version")
        if identity in identities:
            raise ValueError(f"duplicate repository knowledge pack id: {identity!r}")
        identities.add(identity)
        if pack.matches(workspace):
            active.append(pack)
    return tuple(active)


def configure_repository_knowledge_packs(
    config: RepositoryIndexConfig,
    packs: Iterable[RepositoryKnowledgePack],
) -> RepositoryIndexConfig:
    """Apply active pack configuration in deterministic registration order."""

    resolved = config
    for pack in packs:
        resolved = pack.configure(resolved)
    return resolved


def semantic_enrichers_from_packs(
    packs: Iterable[RepositoryKnowledgePack],
) -> tuple[KnowledgeDocumentEnricher, ...]:
    """Flatten active pack enrichers while preserving pack registration order."""

    return tuple(enricher for pack in packs for enricher in pack.semantic_enrichers())
