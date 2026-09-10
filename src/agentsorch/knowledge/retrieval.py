"""Backend-neutral retrieval capability configuration and validation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal


RetrievalMode = Literal["lexical", "dense", "hybrid"]
FusionStrategy = Literal["rrf"]


class RetrievalConfigurationError(ValueError):
    """Stable configuration error raised before backend execution."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "schema_mismatch",
        metadata: dict[str, object] | None = None,
    ) -> None:
        """Initialize RetrievalConfigurationError with its explicit dependencies."""
        super().__init__(message)
        self.category = category
        self.metadata = dict(metadata or {})


@dataclass(frozen=True)
class EmbeddingConfig:
    """Backend-neutral embedding provider and model identity."""

    provider: str = "ollama"
    model: str = "embeddinggemma"

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> EmbeddingConfig:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        provider = str(data.get("provider", cls.provider)).strip()
        model = str(data.get("model", cls.model)).strip()
        if not provider:
            raise RetrievalConfigurationError("retrieval.dense.embedding.provider must not be empty")
        if not model:
            raise RetrievalConfigurationError("retrieval.dense.embedding.model must not be empty")
        return cls(provider=provider, model=model)

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {"provider": self.provider, "model": self.model}


@dataclass(frozen=True)
class DenseRetrievalConfig:
    """Configuration for opt-in dense retrieval."""

    enabled: bool = False
    embedding: EmbeddingConfig = EmbeddingConfig()

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> DenseRetrievalConfig:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        enabled = _bool_value(data.get("enabled", False), "retrieval.dense.enabled")
        embedding = _mapping_value(
            data.get("embedding"),
            "retrieval.dense.embedding",
            allow_none=True,
        )
        return cls(
            enabled=enabled,
            embedding=EmbeddingConfig.from_mapping(embedding),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "enabled": self.enabled,
            "embedding": self.embedding.to_mapping(),
        }


@dataclass(frozen=True)
class HybridRetrievalConfig:
    """Configuration for opt-in hybrid retrieval and fusion."""

    enabled: bool = False
    strategy: FusionStrategy = "rrf"

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> HybridRetrievalConfig:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        enabled = _bool_value(data.get("enabled", False), "retrieval.hybrid.enabled")
        strategy = str(data.get("strategy", "rrf")).strip().casefold()
        if strategy != "rrf":
            raise RetrievalConfigurationError(
                "retrieval.hybrid.strategy currently supports only 'rrf'",
                metadata={"strategy": strategy},
            )
        return cls(enabled=enabled, strategy="rrf")

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {"enabled": self.enabled, "strategy": self.strategy}


@dataclass(frozen=True)
class RetrievalToggleConfig:
    """Boolean configuration for retrieval capabilities that remain opt-in."""

    enabled: bool = False

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, object] | None,
        *,
        path: str,
    ) -> RetrievalToggleConfig:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        return cls(enabled=_bool_value(data.get("enabled", False), f"{path}.enabled"))

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {"enabled": self.enabled}


@dataclass(frozen=True)
class RetrievalConfig:
    """Product-level retrieval intent, independent from any engine."""

    dense: DenseRetrievalConfig = DenseRetrievalConfig()
    hybrid: HybridRetrievalConfig = HybridRetrievalConfig()
    reranking: RetrievalToggleConfig = RetrievalToggleConfig()
    ltr: RetrievalToggleConfig = RetrievalToggleConfig()

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> RetrievalConfig:
        """Build the value from a mapping while validating its public contract."""
        data = dict(value or {})
        allowed = {"dense", "hybrid", "reranking", "ltr"}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise RetrievalConfigurationError(
                "retrieval contains unsupported fields",
                metadata={"fields": unknown},
            )

        dense = DenseRetrievalConfig.from_mapping(
            _mapping_value(data.get("dense"), "retrieval.dense", allow_none=True)
        )
        hybrid = HybridRetrievalConfig.from_mapping(
            _mapping_value(data.get("hybrid"), "retrieval.hybrid", allow_none=True)
        )
        reranking = RetrievalToggleConfig.from_mapping(
            _mapping_value(data.get("reranking"), "retrieval.reranking", allow_none=True),
            path="retrieval.reranking",
        )
        ltr = RetrievalToggleConfig.from_mapping(
            _mapping_value(data.get("ltr"), "retrieval.ltr", allow_none=True),
            path="retrieval.ltr",
        )
        config = cls(dense=dense, hybrid=hybrid, reranking=reranking, ltr=ltr)
        config.validate_semantics()
        return config

    @property
    def mode(self) -> RetrievalMode:
        """Return the effective retrieval mode selected by configuration."""
        if self.hybrid.enabled:
            return "hybrid"
        if self.dense.enabled:
            return "dense"
        return "lexical"

    def validate_semantics(self) -> None:
        """Validate cross-capability retrieval configuration semantics."""
        if self.hybrid.enabled and not self.dense.enabled:
            raise RetrievalConfigurationError(
                "retrieval.hybrid.enabled requires retrieval.dense.enabled",
                metadata={"capability": "hybrid"},
            )

    def to_mapping(self) -> dict[str, object]:
        """Return a stable mapping representation of this value."""
        return {
            "dense": self.dense.to_mapping(),
            "hybrid": self.hybrid.to_mapping(),
            "reranking": self.reranking.to_mapping(),
            "ltr": self.ltr.to_mapping(),
            "mode": self.mode,
        }


@dataclass(frozen=True)
class RetrievalBackendCapabilities:
    """Capabilities explicitly advertised by a candidate-acquisition backend.

    ``reranking`` remains serialized for compatibility with the initial #115
    schema, but it is not an acquisition capability gate. Backend-neutral
    reranking is post-acquisition and is owned by #120.
    """

    lexical: bool = False
    dense: bool = False
    hybrid: bool = False
    reranking: bool = False
    ltr: bool = False

    def to_mapping(self) -> dict[str, bool]:
        """Return a stable mapping representation of this value."""
        return {
            "lexical": self.lexical,
            "dense": self.dense,
            "hybrid": self.hybrid,
            "reranking": self.reranking,
            "ltr": self.ltr,
        }


def validate_backend_retrieval(
    config: RetrievalConfig,
    *,
    backend_id: str,
    capabilities: RetrievalBackendCapabilities,
) -> None:
    """Fail closed when requested acquisition intent is unsupported by the backend."""

    config.validate_semantics()

    if config.reranking.enabled:
        # Reranking is deliberately post-acquisition and therefore cannot be
        # authorized by a KnowledgeSearchBackend capability bit. #115 defines
        # the neutral opt-in only; #120 owns the post-acquisition implementation.
        # Until that stage exists, fail explicitly rather than silently treating
        # enabled reranking as baseline ordering.
        raise RetrievalConfigurationError(
            "retrieval.reranking is a post-acquisition capability not implemented by #115",
            category="unsupported_capability",
            metadata={
                "capability": "reranking",
                "owner": "post_acquisition",
            },
        )

    required: list[str] = []
    if config.mode == "lexical":
        required.append("lexical")
    elif config.mode == "dense":
        required.append("dense")
    else:
        # Report the explicitly requested fusion capability first. The backend
        # must also expose both source channels, but "hybrid" is the clearest
        # fail-closed reason for an unsupported hybrid request.
        required.extend(("hybrid", "dense", "lexical"))

    # Reranking is deliberately absent from backend validation. It is a
    # post-acquisition ordering capability over an already bounded candidate
    # set, so Solr/OpenSearch/Qdrant do not own or advertise its availability.
    # The #120 reranking boundary will replace the temporary fail-closed guard
    # above with validation of the configured reranker/scorer.
    if config.ltr.enabled:
        required.append("ltr")

    available = capabilities.to_mapping()
    for capability in required:
        if not available[capability]:
            raise RetrievalConfigurationError(
                f"backend {backend_id!r} does not support retrieval capability {capability!r}",
                category="unsupported_capability",
                metadata={"backend": backend_id, "capability": capability},
            )


def _mapping_value(
    value: object,
    path: str,
    *,
    allow_none: bool,
) -> Mapping[str, object] | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, Mapping):
        raise RetrievalConfigurationError(f"{path} must be an object")
    return {str(key): item for key, item in value.items()}


def _bool_value(value: object, path: str) -> bool:
    if isinstance(value, bool):
        return value
    raise RetrievalConfigurationError(f"{path} must be boolean")
