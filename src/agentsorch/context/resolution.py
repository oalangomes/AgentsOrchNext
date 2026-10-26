"""Deterministic context resolution before context projection."""

from __future__ import annotations

import json
import posixpath
import re
import subprocess
import time
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol, cast
from collections.abc import Callable, Iterable, Mapping
from urllib.parse import unquote

from agentsorch.contracts import (
    CanonicalContextState,
    Demand,
    Evidence,
    content_checksum,
    stable_id,
)
from agentsorch.context.ranking import (
    CandidateEvaluation,
    evaluate_candidate,
    evaluation_ordering_key,
)
from agentsorch.models import (
    ContextProfileDefinition,
    EvidenceProofExpectation,
    EvidenceRequirement,
    PlanStep,
)
from agentsorch.context.query.planning import (
    QueryInput,
    QueryPlanningPolicy,
    QueryPlanningReport,
    QuerySignal,
    plan_query_terms,
)
from agentsorch.context.query.translation import (
    QueryTranslationUnavailableError,
    QueryTranslator,
    create_query_translator,
)
from agentsorch.knowledge.repository.knowledge import (
    RepositoryKnowledgeManifest,
    load_repository_knowledge,
)

class ContextResolutionError(ValueError):
    """Base error for context resolution failures."""


class ContextProviderError(ContextResolutionError):
    """Error raised by a context provider."""
    def __init__(
        self,
        message: str,
        *,
        category: str = "failed",
        metadata: dict[str, object] | None = None,
    ) -> None:
        """Initialize the instance."""
        super().__init__(message)
        self.category = category
        self.metadata = dict(metadata or {})


ResolutionMode = Literal["reference", "repository_source", "discovery", "targeted"]
CapabilitySource = Literal[
    "provider_declared",
    "provider_classification",
    "legacy_metadata",
    "inferred_compatibility",
]
# Physical source equality cannot collapse candidate semantics used by Need matching.
_CandidateCompositionKey = tuple[str, int | None, int | None, str, str]


@dataclass(frozen=True)
class ContextReference:
    """Structured, provider-routable reference detected in a demand or evidence."""

    provider: str
    source_type: str
    source_ref: str
    raw: str
    repository: str | None = None
    identifier: str | None = None
    confidence: float = 1.0

    @classmethod
    def from_mapping(cls, data: object) -> ContextReference:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextReference must be an object")
        return cls(
            provider=str(data.get("provider", "")),
            source_type=str(data.get("source_type", "")),
            source_ref=str(data.get("source_ref", "")),
            raw=str(data.get("raw", "")),
            repository=(
                str(data["repository"])
                if data.get("repository") is not None
                else None
            ),
            identifier=(
                str(data["identifier"])
                if data.get("identifier") is not None
                else None
            ),
            confidence=float(str(data.get("confidence", 1.0))),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            key: value for key, value in asdict(self).items() if value not in (None, "", (), {}, [])
        }


@dataclass(frozen=True)
class RepositorySourceReference:
    """Exact repository-local source navigation intent.

    This contract identifies a canonical path inside one repository snapshot. It
    is intentionally distinct from external/issue-style ``ContextReference``
    values and grants neither relevance nor requirement satisfaction.
    """

    repository: str
    source_ref: str
    raw: str
    origin_source_ref: str
    revision: str | None = None

    def __post_init__(self) -> None:
        if not self.repository.strip():
            raise ValueError("RepositorySourceReference repository must not be empty")
        if not _is_canonical_repository_path(self.source_ref):
            raise ValueError("RepositorySourceReference source_ref must be a canonical path")
        if not self.raw.strip() or not self.origin_source_ref.strip():
            raise ValueError("RepositorySourceReference raw/origin_source_ref must not be empty")

    @classmethod
    def from_mapping(cls, data: object) -> RepositorySourceReference:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("RepositorySourceReference must be an object")
        return cls(
            repository=str(data.get("repository", "")),
            source_ref=str(data.get("source_ref", "")),
            raw=str(data.get("raw", "")),
            origin_source_ref=str(data.get("origin_source_ref", "")),
            revision=(
                str(data["revision"]) if data.get("revision") is not None else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            key: value
            for key, value in asdict(self).items()
            if value not in (None, "", (), {}, [])
        }


@dataclass(frozen=True)
class EvidenceRelationship:
    """Typed edge emitted by a provider, without granting it ranking authority."""

    type: str
    target: str
    confidence: float = 1.0
    provider: str | None = None
    discovered_from: str | None = None

    @classmethod
    def from_mapping(cls, data: object) -> EvidenceRelationship:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("EvidenceRelationship must be an object")
        return cls(
            type=str(data.get("type", "")),
            target=str(data.get("target", "")),
            confidence=float(str(data.get("confidence", 1.0))),
            provider=(
                str(data["provider"]) if data.get("provider") is not None else None
            ),
            discovered_from=(
                str(data["discovered_from"])
                if data.get("discovered_from") is not None
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            key: value for key, value in asdict(self).items() if value not in (None, "", (), {}, [])
        }


EvidenceObservationCategory = Literal[
    "identifier",
    "path",
    "technical_role",
    "route",
    "reference",
    "dependency",
]
EvidenceObservationSubtype = Literal[
    "symbol",
    "lexical_identifier",
    "content_identifier",
    "filename_identifier",
    "file",
    "filename",
    "segment",
    "technical_role",
    "method",
    "path",
    "mechanism",
    "import",
    "direct_reference",
    "relation_target",
    "dependency_target",
]
_OBSERVATION_SUBTYPES: dict[str, frozenset[str]] = {
    "identifier": frozenset(
        {"symbol", "lexical_identifier", "content_identifier", "filename_identifier"}
    ),
    "path": frozenset({"file", "filename", "segment"}),
    "technical_role": frozenset({"technical_role"}),
    "route": frozenset({"method", "path", "mechanism"}),
    "reference": frozenset({"import", "direct_reference", "relation_target"}),
    "dependency": frozenset({"dependency_target"}),
}


@dataclass(frozen=True)
class EvidenceObservation:
    """Provider-neutral source fact; it grants neither authority nor satisfaction."""

    category: EvidenceObservationCategory
    subtype: EvidenceObservationSubtype
    value: str
    source_ref: str
    slice_ref: str | None = None
    revision: str | None = None
    checksum: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    provenance: str = "provider_normalized"
    attributes: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.category not in _OBSERVATION_SUBTYPES:
            raise ValueError("EvidenceObservation category is invalid")
        if self.subtype not in _OBSERVATION_SUBTYPES[self.category]:
            raise ValueError("EvidenceObservation subtype is incompatible with category")
        if not self.value.strip() or not self.source_ref.strip():
            raise ValueError("EvidenceObservation value/source_ref must not be empty")
        if not self.provenance.strip():
            raise ValueError("EvidenceObservation provenance must not be empty")
        if self.line_start is not None and self.line_start < 1:
            raise ValueError("EvidenceObservation line_start must be positive")
        if self.line_end is not None and self.line_end < 1:
            raise ValueError("EvidenceObservation line_end must be positive")
        if (
            self.line_start is not None
            and self.line_end is not None
            and self.line_end < self.line_start
        ):
            raise ValueError("EvidenceObservation line range is invalid")
        if len(self.attributes) > 16 or any(
            not str(key).strip() or len(str(key)) > 64
            for key in self.attributes
        ):
            raise ValueError("EvidenceObservation attributes must be bounded and named")
        if any(
            not isinstance(value, (str, int, float, bool, type(None)))
            or isinstance(value, str)
            and len(value) > 256
            for value in self.attributes.values()
        ):
            raise ValueError("EvidenceObservation attributes must contain bounded scalars")

    @classmethod
    def from_mapping(cls, data: object) -> EvidenceObservation:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("EvidenceObservation must be an object")
        raw_attributes = data.get("attributes", {})
        if not isinstance(raw_attributes, Mapping):
            raise ValueError("EvidenceObservation attributes must be an object")
        return cls(
            category=str(data.get("category", "")),  # type: ignore[arg-type]
            subtype=str(data.get("subtype", "")),  # type: ignore[arg-type]
            value=str(data.get("value", "")),
            source_ref=str(data.get("source_ref", "")),
            slice_ref=(
                str(data["slice_ref"]) if data.get("slice_ref") is not None else None
            ),
            revision=(
                str(data["revision"]) if data.get("revision") is not None else None
            ),
            checksum=(
                str(data["checksum"]) if data.get("checksum") is not None else None
            ),
            line_start=(
                int(str(data["line_start"]))
                if data.get("line_start") is not None
                else None
            ),
            line_end=(
                int(str(data["line_end"]))
                if data.get("line_end") is not None
                else None
            ),
            provenance=str(data.get("provenance", "provider_normalized")),
            attributes={str(key): value for key, value in raw_attributes.items()},
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        return {
            key: value
            for key, value in data.items()
            if value not in (None, "", (), {}, [])
        }


@dataclass(frozen=True)
class QueryMatchEvidence:
    """Explain how one query signal matched without granting evidence authority."""

    signal: QuerySignal
    match_type: str
    channels: tuple[str, ...]
    matched_values: tuple[str, ...]
    source_ref: str
    strength: float | None = None
    normalized_contribution: float | None = None
    provenance: str = "provider_normalized"
    derivation: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.match_type.strip() or not self.source_ref.strip():
            raise ValueError("QueryMatchEvidence match_type/source_ref must not be empty")
        if not self.channels or any(not item.strip() for item in self.channels):
            raise ValueError("QueryMatchEvidence requires named neutral channels")
        if not self.matched_values or any(
            not item.strip() for item in self.matched_values
        ):
            raise ValueError("QueryMatchEvidence requires matched structural values")
        for field_name, value in (
            ("strength", self.strength),
            ("normalized_contribution", self.normalized_contribution),
        ):
            if value is not None and not 0.0 <= value <= 1.0:
                raise ValueError(f"QueryMatchEvidence {field_name} must be between 0 and 1")
        if not self.provenance.strip():
            raise ValueError("QueryMatchEvidence provenance must not be empty")
        if (
            len(self.channels) > 32
            or len(self.matched_values) > 64
            or len(self.derivation) > 32
            or any(
                len(item) > 256
                for item in (*self.channels, *self.matched_values, *self.derivation)
            )
        ):
            raise ValueError("QueryMatchEvidence audit details must be bounded")

    @classmethod
    def from_mapping(cls, data: object) -> QueryMatchEvidence:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("QueryMatchEvidence must be an object")
        return cls(
            signal=QuerySignal.from_mapping(data.get("signal")),
            match_type=str(data.get("match_type", "")),
            channels=_need_string_tuple(data.get("channels", [])),
            matched_values=_need_string_tuple(data.get("matched_values", [])),
            source_ref=str(data.get("source_ref", "")),
            strength=(
                float(str(data["strength"]))
                if data.get("strength") is not None
                else None
            ),
            normalized_contribution=(
                float(str(data["normalized_contribution"]))
                if data.get("normalized_contribution") is not None
                else None
            ),
            provenance=str(data.get("provenance", "provider_normalized")),
            derivation=_need_string_tuple(data.get("derivation", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "signal": self.signal.to_mapping(),
            "match_type": self.match_type,
            "channels": list(self.channels),
            "matched_values": list(self.matched_values),
            "source_ref": self.source_ref,
            "strength": self.strength,
            "normalized_contribution": self.normalized_contribution,
            "provenance": self.provenance,
            "derivation": list(self.derivation),
        }


@dataclass(frozen=True)
class ContextQuery:
    """Weighted query intent; exact identifiers never become an untyped token bag."""

    exact_terms: tuple[str, ...] = ()
    semantic_terms: tuple[str, ...] = ()
    references: tuple[ContextReference, ...] = ()
    hints: tuple[str, ...] = ()
    signals: tuple[QuerySignal, ...] = ()
    planning: QueryPlanningReport | None = None

    @property
    def terms(self) -> tuple[str, ...]:
        """Return the query terms in stable order."""
        return tuple(_unique([*self.exact_terms, *self.semantic_terms]))

    @classmethod
    def from_mapping(cls, data: object) -> ContextQuery:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextQuery must be an object")
        raw_references = data.get("references", [])
        raw_signals = data.get("signals", [])
        if not isinstance(raw_references, list) or not isinstance(raw_signals, list):
            raise ValueError("ContextQuery references and signals must be lists")
        return cls(
            exact_terms=_need_string_tuple(data.get("exact_terms", [])),
            semantic_terms=_need_string_tuple(data.get("semantic_terms", [])),
            references=tuple(
                ContextReference.from_mapping(item) for item in raw_references
            ),
            hints=_need_string_tuple(data.get("hints", [])),
            signals=tuple(QuerySignal.from_mapping(item) for item in raw_signals),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "exact_terms": list(self.exact_terms),
            "semantic_terms": list(self.semantic_terms),
            "references": [item.to_mapping() for item in self.references],
            "hints": list(self.hints),
            "signals": [item.to_mapping() for item in self.signals],
        }


def _need_string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("ContextNeed planning refs must be a list")
    return tuple(str(item) for item in value)


def _need_mapping_list(value: object) -> tuple[dict[str, object], ...]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, dict) for item in value
    ):
        raise ValueError("Context planning mappings must be a list of objects")
    return tuple({str(key): item for key, item in mapping.items()} for mapping in value)


QueryPlanningStrategy = Literal["deterministic", "internal_inference", "hybrid"]
InferenceFallbackCause = Literal[
    "inference_disabled",
    "inference_unavailable",
    "inference_attempt_budget_exhausted",
    "incompatible_adapter",
    "timed_out",
    "cancelled",
    "execution_failed",
    "bounded_output_invalid",
    "declaration_invalid",
    "parse_invalid",
    "schema_invalid",
    "policy_invalid",
    "provenance_invalid",
]
_INFERENCE_FALLBACK_CAUSES = frozenset(
    {
        "inference_disabled",
        "inference_unavailable",
        "inference_attempt_budget_exhausted",
        "incompatible_adapter",
        "timed_out",
        "cancelled",
        "execution_failed",
        "bounded_output_invalid",
        "declaration_invalid",
        "parse_invalid",
        "schema_invalid",
        "policy_invalid",
        "provenance_invalid",
    }
)
ContextQueryPlanSource = Literal[
    "deterministic",
    "internal_inference",
    "deterministic_fallback",
]


@dataclass(frozen=True)
class QueryPlanningStrategySelection:
    """Explicit caller strategy choice; it does not select an executor/model."""

    requested: QueryPlanningStrategy
    selected: QueryPlanningStrategy
    reason: str
    deterministic_fallback_allowed: bool = False
    inference_fallback_on: tuple[InferenceFallbackCause, ...] = ()
    fallback_cause: InferenceFallbackCause | None = None

    def __post_init__(self) -> None:
        allowed = {"deterministic", "internal_inference", "hybrid"}
        if self.requested not in allowed or self.selected not in allowed:
            raise ValueError("query planning strategy is invalid")
        if not self.reason.strip():
            raise ValueError("query planning strategy reason must not be empty")
        if len(self.inference_fallback_on) != len(set(self.inference_fallback_on)):
            raise ValueError("inference fallback causes must be unique")
        if not set(self.inference_fallback_on).issubset(_INFERENCE_FALLBACK_CAUSES):
            raise ValueError("inference fallback cause is invalid")
        if self.inference_fallback_on and not self.deterministic_fallback_allowed:
            raise ValueError("reason-specific fallback policy requires fallback enabled")
        if self.fallback_cause is not None:
            if self.fallback_cause not in _INFERENCE_FALLBACK_CAUSES:
                raise ValueError("query planning fallback cause is invalid")
            if self.selected != "deterministic":
                raise ValueError("fallback cause requires deterministic selection")
            if self.fallback_cause not in self.inference_fallback_on:
                raise ValueError("fallback cause must be allowed by inference policy")

    def allows_inference_fallback(self, cause: str) -> bool:
        """Return the caller-owned decision for one normalized cause."""

        return cause in self.inference_fallback_on

    @classmethod
    def from_mapping(cls, data: object) -> QueryPlanningStrategySelection:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("query planning strategy selection must be an object")
        return cls(
            requested=str(data.get("requested", "")),  # type: ignore[arg-type]
            selected=str(data.get("selected", "")),  # type: ignore[arg-type]
            reason=str(data.get("reason", "")),
            deterministic_fallback_allowed=bool(
                data.get("deterministic_fallback_allowed", False)
            ),
            inference_fallback_on=_need_string_tuple(
                data.get("inference_fallback_on", [])
            ),  # type: ignore[arg-type]
            fallback_cause=(
                str(data["fallback_cause"])  # type: ignore[arg-type]
                if data.get("fallback_cause") is not None
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        data["inference_fallback_on"] = list(self.inference_fallback_on)
        return data


@dataclass(frozen=True)
class ContextQueryPlanProvenance:
    """Typed acceptance lineage without granting evidence authority."""

    source: ContextQueryPlanSource
    input_refs: tuple[str, ...]
    inference_request_ref: str = ""
    inference_result_ref: str = ""
    validation_ref: str = ""

    def __post_init__(self) -> None:
        if self.source not in {
            "deterministic",
            "internal_inference",
            "deterministic_fallback",
        }:
            raise ValueError("ContextQueryPlan provenance source is invalid")
        if not self.input_refs or any(not item.strip() for item in self.input_refs):
            raise ValueError("ContextQueryPlan provenance requires input refs")
        if len(self.input_refs) != len(set(self.input_refs)):
            raise ValueError("ContextQueryPlan provenance input refs must be unique")
        inference_refs = (
            self.inference_request_ref,
            self.inference_result_ref,
            self.validation_ref,
        )
        if self.source == "internal_inference" and any(
            not item.strip() for item in inference_refs
        ):
            raise ValueError("inference ContextQueryPlan requires inference provenance")
        if self.source == "deterministic" and any(inference_refs):
            raise ValueError("deterministic ContextQueryPlan cannot claim inference provenance")

    @classmethod
    def from_mapping(cls, data: object) -> ContextQueryPlanProvenance:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextQueryPlan provenance must be an object")
        return cls(
            source=str(data.get("source", "")),  # type: ignore[arg-type]
            input_refs=_need_string_tuple(data.get("input_refs", [])),
            inference_request_ref=str(data.get("inference_request_ref", "")),
            inference_result_ref=str(data.get("inference_result_ref", "")),
            validation_ref=str(data.get("validation_ref", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "source": self.source,
            "input_refs": list(self.input_refs),
            "inference_request_ref": self.inference_request_ref,
            "inference_result_ref": self.inference_result_ref,
            "validation_ref": self.validation_ref,
        }


QuerySignalKnowledgeKind = Literal[
    "requested_identifier",
    "explicit_reference",
    "governed_artifact",
    "observed_repository",
    "planner_inferred_alias",
    "context_need_semantic",
]
QuerySignalGrounding = Literal["grounded", "ungrounded"]


@dataclass(frozen=True)
class ContextQuerySignalProvenance:
    """Typed epistemic provenance sidecar for one accepted QuerySignal."""

    signal_index: int
    knowledge_kind: QuerySignalKnowledgeKind
    grounding: QuerySignalGrounding
    source_ref: str
    grounding_evidence_ref: str | None = None
    pass_index: int | None = None

    def __post_init__(self) -> None:
        if self.signal_index < 0:
            raise ValueError("ContextQuery signal_index must not be negative")
        if self.knowledge_kind not in {
            "requested_identifier",
            "explicit_reference",
            "governed_artifact",
            "observed_repository",
            "planner_inferred_alias",
            "context_need_semantic",
        }:
            raise ValueError("ContextQuery signal knowledge_kind is invalid")
        if self.grounding not in {"grounded", "ungrounded"}:
            raise ValueError("ContextQuery signal grounding is invalid")
        if not self.source_ref.strip():
            raise ValueError("ContextQuery signal source_ref must not be empty")
        if self.pass_index is not None and self.pass_index < 0:
            raise ValueError("ContextQuery signal pass_index must not be negative")
        if self.grounding == "grounded" and (
            self.grounding_evidence_ref is None
            or not self.grounding_evidence_ref.strip()
        ):
            raise ValueError("grounded signal requires grounding evidence")
        if self.grounding == "ungrounded" and self.grounding_evidence_ref is not None:
            raise ValueError("ungrounded signal cannot claim grounding evidence")
        if self.knowledge_kind in {"governed_artifact", "observed_repository"} and self.grounding != "grounded":
            raise ValueError("governed or observed signals must be grounded")
        if self.knowledge_kind == "context_need_semantic" and self.grounding != "ungrounded":
            raise ValueError("ContextNeed semantic signal must remain ungrounded")
        if self.knowledge_kind == "observed_repository" and self.pass_index is None:
            raise ValueError("observed repository signal requires pass_index")

    @classmethod
    def from_mapping(cls, data: object) -> ContextQuerySignalProvenance:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextQuery signal provenance must be an object")
        raw_pass_index = data.get("pass_index")
        return cls(
            signal_index=int(str(data.get("signal_index", -1))),
            knowledge_kind=str(data.get("knowledge_kind", "")),  # type: ignore[arg-type]
            grounding=str(data.get("grounding", "")),  # type: ignore[arg-type]
            source_ref=str(data.get("source_ref", "")),
            grounding_evidence_ref=(
                str(data["grounding_evidence_ref"])
                if data.get("grounding_evidence_ref") is not None
                else None
            ),
            pass_index=(
                int(str(raw_pass_index)) if raw_pass_index is not None else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "signal_index": self.signal_index,
            "knowledge_kind": self.knowledge_kind,
            "grounding": self.grounding,
            "source_ref": self.source_ref,
            "grounding_evidence_ref": self.grounding_evidence_ref,
            "pass_index": self.pass_index,
        }


QuerySignalGroupOperator = Literal["all", "any"]


@dataclass(frozen=True)
class QuerySignalGroup:
    """Explicitly combine related signals; plan-level groups are alternatives."""

    id: str
    operator: QuerySignalGroupOperator
    signal_indexes: tuple[int, ...]
    source_refs: tuple[str, ...]
    pass_index: int | None = None
    derived_from: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id.strip() or self.operator not in {"all", "any"}:
            raise ValueError("QuerySignalGroup identity/operator is invalid")
        if not self.signal_indexes or any(item < 0 for item in self.signal_indexes):
            raise ValueError("QuerySignalGroup requires non-negative signal indexes")
        if len(self.signal_indexes) != len(set(self.signal_indexes)):
            raise ValueError("QuerySignalGroup signal indexes must be unique")
        if not self.source_refs or any(not item.strip() for item in self.source_refs):
            raise ValueError("QuerySignalGroup requires source refs")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("QuerySignalGroup source refs must be unique")
        if self.pass_index is not None and self.pass_index < 0:
            raise ValueError("QuerySignalGroup pass_index must not be negative")

    @classmethod
    def from_mapping(cls, data: object) -> QuerySignalGroup:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, Mapping):
            raise ValueError("QuerySignalGroup must be an object")
        raw_indexes = data.get("signal_indexes", [])
        if not isinstance(raw_indexes, (list, tuple)):
            raise ValueError("QuerySignalGroup signal_indexes must be a list")
        return cls(
            id=str(data.get("id", "")),
            operator=str(data.get("operator", "")),  # type: ignore[arg-type]
            signal_indexes=tuple(int(str(item)) for item in raw_indexes),
            source_refs=_need_string_tuple(data.get("source_refs", [])),
            pass_index=(
                int(str(data["pass_index"]))
                if data.get("pass_index") is not None
                else None
            ),
            derived_from=_need_string_tuple(data.get("derived_from", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "id": self.id,
            "operator": self.operator,
            "signal_indexes": list(self.signal_indexes),
            "source_refs": list(self.source_refs),
            "pass_index": self.pass_index,
            "derived_from": list(self.derived_from),
        }


@dataclass(frozen=True)
class ContextQueryPlan:
    """Accepted provider-independent plan for one lifecycle-owned ContextNeed."""

    id: str
    context_need_ref: str
    strategy: QueryPlanningStrategySelection
    query: ContextQuery
    signal_provenance: tuple[ContextQuerySignalProvenance, ...]
    provenance: ContextQueryPlanProvenance
    input_digest: str
    signal_groups: tuple[QuerySignalGroup, ...] = ()
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2, 3}:
            raise ValueError("unsupported ContextQueryPlan schema_version")
        if any(
            not item.strip()
            for item in (self.id, self.context_need_ref, self.input_digest)
        ):
            raise ValueError("ContextQueryPlan identity fields must not be empty")
        if self.query.planning is not None:
            raise ValueError(
                "ContextQueryPlan cannot silently persist a transient planning report"
            )
        expected_indices = tuple(range(len(self.query.signals)))
        actual_indices = tuple(item.signal_index for item in self.signal_provenance)
        if actual_indices != expected_indices:
            raise ValueError(
                "ContextQueryPlan requires ordered provenance for every QuerySignal"
            )
        if self.schema_version == 1 and self.signal_groups:
            raise ValueError("ContextQueryPlan v1 cannot claim signal grouping semantics")
        if self.schema_version >= 2:
            grouped_indices = tuple(
                index for group in self.signal_groups for index in group.signal_indexes
            )
            if self.query.signals and not self.signal_groups:
                raise ValueError("ContextQueryPlan v2 requires explicit signal groups")
            if tuple(sorted(grouped_indices)) != expected_indices:
                raise ValueError(
                    "ContextQueryPlan v2 groups must partition every QuerySignal exactly once"
                )
        for signal, signal_provenance in zip(
            self.query.signals, self.signal_provenance, strict=True
        ):
            if (
                signal_provenance.knowledge_kind == "context_need_semantic"
                and self.schema_version < 3
            ):
                raise ValueError(
                    "ContextNeed semantic provenance requires ContextQueryPlan v3"
                )
            if (
                signal_provenance.knowledge_kind == "context_need_semantic"
                and (
                    signal.type != "semantic"
                    or signal.origin != "context_need_subject"
                    or signal_provenance.grounding != "ungrounded"
                    or signal_provenance.grounding_evidence_ref is not None
                )
            ):
                raise ValueError(
                    "ContextNeed semantic provenance must be a subject signal "
                    "and remain ungrounded"
                )
            if (
                signal_provenance.knowledge_kind == "requested_identifier"
                and signal.type != "exact"
            ):
                raise ValueError("requested identifier must remain an exact signal")
            if (
                signal_provenance.knowledge_kind == "explicit_reference"
                and signal.type != "reference"
            ):
                raise ValueError("explicit reference must remain a reference signal")
            if (
                signal_provenance.knowledge_kind == "observed_repository"
                and signal.type != "exact"
            ):
                raise ValueError("observed repository identifier must remain exact")
            if (
                signal_provenance.knowledge_kind == "planner_inferred_alias"
                and signal_provenance.grounding == "ungrounded"
                and signal.type != "semantic"
            ):
                raise ValueError(
                    "ungrounded planner-inferred alias must remain semantic"
                )
            if (
                signal_provenance.knowledge_kind == "planner_inferred_alias"
                and signal_provenance.grounding == "grounded"
                and signal.type not in {"exact", "semantic"}
            ):
                raise ValueError(
                    "grounded planner-inferred alias must be exact or semantic"
                )
        if self.schema_version >= 3:
            for group in self.signal_groups:
                kinds = {
                    self.signal_provenance[index].knowledge_kind
                    for index in group.signal_indexes
                }
                if "context_need_semantic" in kinds and kinds != {
                    "context_need_semantic"
                }:
                    raise ValueError(
                        "ContextNeed semantic signals must remain in isolated groups"
                    )

    @classmethod
    def from_mapping(cls, data: object) -> ContextQueryPlan:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextQueryPlan must be an object")
        if "schema_version" not in data or int(str(data["schema_version"])) not in {1, 2, 3}:
            raise ValueError("unsupported ContextQueryPlan schema_version")
        schema_version = int(str(data["schema_version"]))
        return cls(
            id=str(data.get("id", "")),
            context_need_ref=str(data.get("context_need_ref", "")),
            strategy=QueryPlanningStrategySelection.from_mapping(data.get("strategy")),
            query=ContextQuery.from_mapping(data.get("query")),
            signal_provenance=tuple(
                ContextQuerySignalProvenance.from_mapping(item)
                for item in _need_mapping_list(data.get("signal_provenance", []))
            ),
            provenance=ContextQueryPlanProvenance.from_mapping(
                data.get("provenance")
            ),
            input_digest=str(data.get("input_digest", "")),
            signal_groups=tuple(
                QuerySignalGroup.from_mapping(item)
                for item in _need_mapping_list(data.get("signal_groups", []))
            ),
            schema_version=schema_version,
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "context_need_ref": self.context_need_ref,
            "strategy": self.strategy.to_mapping(),
            "query": self.query.to_mapping(),
            "signal_provenance": [
                item.to_mapping() for item in self.signal_provenance
            ],
            "provenance": self.provenance.to_mapping(),
            "input_digest": self.input_digest,
            **(
                {
                    "signal_groups": [
                        item.to_mapping() for item in self.signal_groups
                    ]
                }
                if self.schema_version >= 2
                else {}
            ),
        }


@dataclass(frozen=True)
class ContextNeedScope:
    """Governed semantic scope; never provider/backend query syntax."""

    scope_ref: str = ""
    repository_refs: tuple[str, ...] = ()
    path_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.scope_ref.strip() and not self.repository_refs and not self.path_refs:
            raise ValueError("ContextNeed scope requires a governed scope coordinate")
        values = (*self.repository_refs, *self.path_refs)
        if any(not item.strip() for item in values):
            raise ValueError("ContextNeed planning scope refs must not be empty")
        if len(values) != len(set(values)):
            raise ValueError("ContextNeed planning scope refs must be unique")

    @classmethod
    def from_mapping(cls, data: object) -> ContextNeedScope:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextNeed planning scope must be an object")
        return cls(
            scope_ref=str(data.get("scope_ref", "")),
            repository_refs=_need_string_tuple(data.get("repository_refs", [])),
            path_refs=_need_string_tuple(data.get("path_refs", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "scope_ref": self.scope_ref,
            "repository_refs": list(self.repository_refs),
            "path_refs": list(self.path_refs),
        }


@dataclass(frozen=True)
class ContextNeedSatisfactionRequirements:
    """Explicit semantic completion criteria supplied by ContextNeed ownership."""

    minimum_relevant: int
    target: int
    priority: int
    min_alignment_score: float
    required_capabilities: tuple[str, ...] = ()
    proof_expectation: EvidenceProofExpectation | None = None

    def __post_init__(self) -> None:
        if self.minimum_relevant < 0:
            raise ValueError("ContextNeed minimum_relevant must not be negative")
        if self.target < self.minimum_relevant:
            raise ValueError("ContextNeed target cannot be below minimum_relevant")
        if not 0.0 <= self.min_alignment_score <= 1.0:
            raise ValueError("ContextNeed min_alignment_score must be between zero and one")
        if any(not item.strip() for item in self.required_capabilities):
            raise ValueError("ContextNeed required capabilities must not be empty")
        if len(self.required_capabilities) != len(set(self.required_capabilities)):
            raise ValueError("ContextNeed required capabilities must be unique")

    @classmethod
    def from_mapping(cls, data: object) -> ContextNeedSatisfactionRequirements:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextNeed satisfaction requirements must be an object")
        return cls(
            minimum_relevant=int(str(data.get("minimum_relevant", -1))),
            target=int(str(data.get("target", -1))),
            priority=int(str(data.get("priority", 0))),
            min_alignment_score=float(str(data.get("min_alignment_score", -1.0))),
            required_capabilities=_need_string_tuple(
                data.get("required_capabilities", [])
            ),
            proof_expectation=(
                EvidenceProofExpectation.from_mapping(data["proof_expectation"])
                if "proof_expectation" in data
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        mapping: dict[str, object] = {
            "minimum_relevant": self.minimum_relevant,
            "target": self.target,
            "priority": self.priority,
            "min_alignment_score": self.min_alignment_score,
            "required_capabilities": list(self.required_capabilities),
        }
        if self.proof_expectation is not None:
            mapping["proof_expectation"] = self.proof_expectation.to_mapping()
        return mapping

    def evidence_requirement(
        self, *, requirement_id: str, knowledge_type: str, required: bool
    ) -> EvidenceRequirement:
        """Build the effective evidence requirement."""
        return EvidenceRequirement(
            id=requirement_id,
            knowledge_type=knowledge_type,
            required=required,
            minimum_relevant=self.minimum_relevant,
            target=self.target,
            priority=self.priority,
            capabilities=self.required_capabilities,
            min_alignment_score=self.min_alignment_score,
            proof_expectation=self.proof_expectation,
        )


@dataclass(frozen=True)
class ContextNeedSemantics:
    """Stable semantics already derived by lifecycle/context ownership."""

    subject: str
    scope: ContextNeedScope
    satisfaction: ContextNeedSatisfactionRequirements
    question: str = ""
    objective: str = ""

    def __post_init__(self) -> None:
        if not self.subject.strip():
            raise ValueError("ContextNeed subject must not be empty")
        if not self.question.strip() and not self.objective.strip():
            raise ValueError("ContextNeed semantics require question or objective")

    @classmethod
    def from_mapping(cls, data: object) -> ContextNeedSemantics:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("ContextNeed semantics must be an object")
        return cls(
            subject=str(data.get("subject", "")),
            question=str(data.get("question", "")),
            objective=str(data.get("objective", "")),
            scope=ContextNeedScope.from_mapping(data.get("scope")),
            satisfaction=ContextNeedSatisfactionRequirements.from_mapping(
                data.get("satisfaction")
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "subject": self.subject,
            "question": self.question,
            "objective": self.objective,
            "scope": self.scope.to_mapping(),
            "satisfaction": self.satisfaction.to_mapping(),
        }


QueryPlanningObservedKind = Literal[
    "governed_artifact",
    "observed_repository",
]


@dataclass(frozen=True)
class QueryPlanningObservedSignal:
    """Grounded input observed outside the stable ContextNeed snapshot."""

    value: str
    kind: QueryPlanningObservedKind
    source_ref: str
    pass_index: int

    def __post_init__(self) -> None:
        if not self.value.strip() or not self.source_ref.strip():
            raise ValueError("observed planning signal value/source_ref must not be empty")
        if self.kind not in {"governed_artifact", "observed_repository"}:
            raise ValueError("observed planning signal kind is invalid")
        if self.pass_index < 0:
            raise ValueError("observed planning signal pass_index must not be negative")

    @classmethod
    def from_mapping(cls, data: object) -> QueryPlanningObservedSignal:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("observed planning signal must be an object")
        return cls(
            value=str(data.get("value", "")),
            kind=str(data.get("kind", "")),  # type: ignore[arg-type]
            source_ref=str(data.get("source_ref", "")),
            pass_index=int(str(data.get("pass_index", -1))),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return asdict(self)


@dataclass(frozen=True)
class QueryPlanningInput:
    """Provider-independent, pass-specific input assembled around one Need."""

    context_need_ref: str
    need_semantics: ContextNeedSemantics
    allowed_governed_context_refs: tuple[str, ...] = ()
    requested_identifiers: tuple[str, ...] = ()
    explicit_references: tuple[str, ...] = ()
    observed_signals: tuple[QueryPlanningObservedSignal, ...] = ()
    prior_pass_evidence_refs: tuple[str, ...] = ()
    pass_index: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported QueryPlanningInput schema_version")
        if not self.context_need_ref.strip():
            raise ValueError("QueryPlanningInput context_need_ref must not be empty")
        for field_name, values in (
            ("allowed_governed_context_refs", self.allowed_governed_context_refs),
            ("requested_identifiers", self.requested_identifiers),
            ("explicit_references", self.explicit_references),
            ("prior_pass_evidence_refs", self.prior_pass_evidence_refs),
        ):
            if any(not item.strip() for item in values):
                raise ValueError(f"QueryPlanningInput {field_name} must not contain empty values")
            if len(values) != len(set(values)):
                raise ValueError(f"QueryPlanningInput {field_name} must be unique")
        if self.pass_index < 0:
            raise ValueError("QueryPlanningInput pass_index must not be negative")
        if self.prior_pass_evidence_refs and self.pass_index == 0:
            raise ValueError("prior-pass evidence requires a follow-up pass")
        if any(item.pass_index >= self.pass_index for item in self.observed_signals):
            raise ValueError("observed planning signals must precede the current pass")

    @classmethod
    def from_mapping(cls, data: object) -> QueryPlanningInput:
        """Create an instance from a serialized mapping."""
        if not isinstance(data, dict):
            raise ValueError("QueryPlanningInput must be an object")
        if "schema_version" not in data or int(str(data["schema_version"])) != 1:
            raise ValueError("unsupported QueryPlanningInput schema_version")
        return cls(
            context_need_ref=str(data.get("context_need_ref", "")),
            need_semantics=ContextNeedSemantics.from_mapping(
                data.get("need_semantics")
            ),
            allowed_governed_context_refs=_need_string_tuple(
                data.get("allowed_governed_context_refs", [])
            ),
            requested_identifiers=_need_string_tuple(
                data.get("requested_identifiers", [])
            ),
            explicit_references=_need_string_tuple(
                data.get("explicit_references", [])
            ),
            observed_signals=tuple(
                QueryPlanningObservedSignal.from_mapping(item)
                for item in _need_mapping_list(data.get("observed_signals", []))
            ),
            prior_pass_evidence_refs=_need_string_tuple(
                data.get("prior_pass_evidence_refs", [])
            ),
            pass_index=int(str(data.get("pass_index", -1))),
            schema_version=int(str(data.get("schema_version", 1))),
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "schema_version": self.schema_version,
            "context_need_ref": self.context_need_ref,
            "need_semantics": self.need_semantics.to_mapping(),
            "allowed_governed_context_refs": list(
                self.allowed_governed_context_refs
            ),
            "requested_identifiers": list(self.requested_identifiers),
            "explicit_references": list(self.explicit_references),
            "observed_signals": [
                item.to_mapping() for item in self.observed_signals
            ],
            "prior_pass_evidence_refs": list(self.prior_pass_evidence_refs),
            "pass_index": self.pass_index,
        }


@dataclass(frozen=True)
class ContextResolutionRequirement:
    """Neutral knowledge requirement with stable governed-work provenance."""

    id: str
    knowledge_type: str
    required: bool
    stage_instance_ref: str = ""
    scope_ref: str = ""
    derivation: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)
    need_semantics: ContextNeedSemantics | None = None
    resolution_requirement: EvidenceRequirement | None = None


@dataclass(frozen=True)
class ContextRequirementDefaults:
    """Explicit resolution-policy ownership for semantic ContextNeed defaults."""

    minimum_relevant: int = 1
    target: int = 1
    required_priority: int = 100
    optional_priority: int = 0
    min_alignment_score: float = 0.45

    def evidence_requirement(
        self, requirement: ContextResolutionRequirement
    ) -> EvidenceRequirement:
        """Build the effective evidence requirement."""
        if requirement.resolution_requirement is not None:
            return requirement.resolution_requirement
        return EvidenceRequirement(
            id=requirement.id,
            knowledge_type=requirement.knowledge_type,
            required=requirement.required,
            minimum_relevant=self.minimum_relevant,
            target=self.target,
            priority=(
                self.required_priority if requirement.required else self.optional_priority
            ),
            min_alignment_score=self.min_alignment_score,
        )


@dataclass(frozen=True)
class ContextProviderDefinition:
    """Describe one configured context provider."""
    id: str
    adapter: str
    enabled: bool = True
    requires_network: bool = False
    capabilities: tuple[str, ...] = ()
    settings: dict[str, object] = field(default_factory=dict)

    def supports(self, mode: ResolutionMode) -> bool:
        """Return whether the provider supports the resolution mode."""
        declared_modes = {
            item
            for item in self.capabilities
            if item in {"reference", "repository_source", "discovery"}
        }
        if mode == "targeted":
            mode = "discovery"
        return mode in declared_modes if declared_modes else mode == "discovery"

    @classmethod
    def from_mapping(cls, provider_id: str, data: dict[str, object]) -> ContextProviderDefinition:
        """Create an instance from a serialized mapping."""
        adapter = data.get("adapter")
        if not isinstance(adapter, str) or not adapter.strip():
            raise ValueError(f"context provider {provider_id!r} requires adapter")
        raw_capabilities = data.get("capabilities", [])
        if not isinstance(raw_capabilities, list):
            raise ValueError(f"context provider {provider_id!r} capabilities must be a list")
        settings = data.get("settings", {})
        if not isinstance(settings, dict):
            raise ValueError(f"context provider {provider_id!r} settings must be an object")
        return cls(
            id=provider_id,
            adapter=adapter.strip(),
            enabled=bool(data.get("enabled", True)),
            requires_network=bool(data.get("requires_network", False)),
            capabilities=tuple(str(item) for item in raw_capabilities),
            settings={str(key): value for key, value in settings.items()},
        )


@dataclass(frozen=True)
class CrossRepositoryPolicy:
    """Explicit cross-repository access policy; empty allowlists never mean global."""

    enabled: bool = False
    allowed_repositories: tuple[str, ...] = ()
    allowed_owners: tuple[str, ...] = ()
    allow_any_repository: bool = False

    @classmethod
    def from_mapping(cls, data: object) -> CrossRepositoryPolicy:
        """Create an instance from a serialized mapping."""
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("context_resolution.cross_repository must be an object")
        repositories = data.get("allowed_repositories", [])
        owners = data.get("allowed_owners", [])
        if not isinstance(repositories, list) or not isinstance(owners, list):
            raise ValueError("cross_repository allowlists must be lists")
        return cls(
            enabled=bool(data.get("enabled", False)),
            allowed_repositories=tuple(
                _normalize_repository(str(item)) for item in repositories if str(item).strip()
            ),
            allowed_owners=tuple(str(item).strip().casefold() for item in owners if str(item).strip()),
            allow_any_repository=bool(data.get("allow_any_repository", False)),
        )


@dataclass(frozen=True)
class ContextResolutionPolicy:
    """Define bounded context resolution policy."""
    enabled: bool
    allow_network: bool
    providers: tuple[str, ...]
    max_query_terms: int
    max_candidates_per_provider: int
    max_candidates: int
    max_evidence: int
    max_evidence_per_source: int
    fallback_on: tuple[str, ...]
    source_policies: tuple[dict[str, object], ...]
    knowledge_type_weights: dict[str, float]
    source_type_penalties: dict[str, float]
    authority_hint_weights: dict[str, float]
    relationship_max_depth: int
    relationship_max_nodes: int
    relationship_min_confidence: float
    allowed_relationship_types: tuple[str, ...]
    min_discovery_relevance: float
    max_targeted_passes: int
    cross_repository: CrossRepositoryPolicy
    requirement_defaults: ContextRequirementDefaults = field(
        default_factory=ContextRequirementDefaults
    )

    @classmethod
    def from_mapping(cls, data: dict[str, object]) -> ContextResolutionPolicy:
        """Create an instance from a serialized mapping."""
        raw_providers = data.get("providers", [])
        if not isinstance(raw_providers, list):
            raise ValueError("context_resolution.providers must be a list")
        raw_fallback = data.get("fallback_on", [])
        if not isinstance(raw_fallback, list):
            raise ValueError("context_resolution.fallback_on must be a list")
        raw_source_policies = data.get("source_policies", [])
        if not isinstance(raw_source_policies, list):
            raise ValueError("context_resolution.source_policies must be a list")
        source_policies: list[dict[str, object]] = []
        for item in raw_source_policies:
            if not isinstance(item, dict):
                raise ValueError("context_resolution.source_policies entries must be objects")
            source_policies.append({str(key): value for key, value in item.items()})
        raw_weights = data.get("knowledge_type_weights", {})
        if not isinstance(raw_weights, dict):
            raise ValueError("context_resolution.knowledge_type_weights must be an object")
        raw_source_penalties = data.get("source_type_penalties", {})
        if not isinstance(raw_source_penalties, dict):
            raise ValueError("context_resolution.source_type_penalties must be an object")
        legacy_source_weights = data.get("source_type_weights", {})
        if not isinstance(legacy_source_weights, dict):
            raise ValueError("context_resolution.source_type_weights must be an object")
        raw_authority_weights = data.get("authority_hint_weights", {})
        if not isinstance(raw_authority_weights, dict):
            raise ValueError("context_resolution.authority_hint_weights must be an object")
        raw_relationship_types = data.get(
            "allowed_relationship_types", ["depends_on", "implements", "related_to"]
        )
        if not isinstance(raw_relationship_types, list):
            raise ValueError("context_resolution.allowed_relationship_types must be a list")
        source_type_penalties = {
            str(key): -parsed
            for key, value in legacy_source_weights.items()
            if (parsed := _float_value(value)) < 0
        }
        for key, value in raw_source_penalties.items():
            parsed = _float_value(value)
            if parsed < 0:
                raise ValueError("context_resolution.source_type_penalties values must be positive")
            source_type_penalties[str(key)] = parsed
        return cls(
            enabled=bool(data.get("enabled", True)),
            allow_network=bool(data.get("allow_network", False)),
            providers=tuple(str(item) for item in raw_providers if str(item).strip()),
            max_query_terms=_positive_int(data, "max_query_terms", 16),
            max_candidates_per_provider=_positive_int(data, "max_candidates_per_provider", 80),
            max_candidates=_positive_int(data, "max_candidates", 100),
            max_evidence=_positive_int(data, "max_evidence", 24),
            max_evidence_per_source=_positive_int(data, "max_evidence_per_source", 3),
            fallback_on=tuple(str(item) for item in raw_fallback if str(item).strip()),
            source_policies=tuple(source_policies),
            knowledge_type_weights={
                str(key): _float_value(value) for key, value in raw_weights.items()
            },
            source_type_penalties=source_type_penalties,
            authority_hint_weights={
                str(key): _float_value(value) for key, value in raw_authority_weights.items()
            },
            relationship_max_depth=_non_negative_int(data, "relationship_max_depth", 2),
            relationship_max_nodes=_positive_int(data, "relationship_max_nodes", 20),
            relationship_min_confidence=_bounded_float(
                data.get("relationship_min_confidence", 0.75),
                "relationship_min_confidence",
            ),
            allowed_relationship_types=tuple(
                str(item) for item in raw_relationship_types if str(item).strip()
            ),
            min_discovery_relevance=_bounded_float(
                data.get("min_discovery_relevance", 0.10),
                "min_discovery_relevance",
            ),
            max_targeted_passes=_non_negative_int(data, "max_targeted_passes", 1),
            cross_repository=CrossRepositoryPolicy.from_mapping(data.get("cross_repository")),
        )


@dataclass(frozen=True)
class ContextResolutionRequest:
    """Describe one context resolution request."""
    demand: Demand
    workspace: Path
    revision: str | None
    query: ContextQuery
    knowledge_types: tuple[str, ...]
    max_candidates: int
    mode: ResolutionMode = "discovery"
    references: tuple[ContextReference, ...] = ()
    repository_sources: tuple[RepositorySourceReference, ...] = ()
    resolution_depth: int = 0
    required_knowledge_types: tuple[str, ...] = ()
    evidence_requirements: tuple[EvidenceRequirement, ...] = ()
    knowledge_manifest: RepositoryKnowledgeManifest | None = None
    step: PlanStep | None = None
    state: CanonicalContextState | None = None

    @property
    def query_terms(self) -> tuple[str, ...]:
        """Return the request query terms."""
        return self.query.terms


class _PersistedContextQueryPlanProof(Protocol):
    """Neutral read-only shape; durability keeps ownership of the canonical wrapper."""

    @property
    def plan_ref(self) -> str: ...

    @property
    def plan_digest(self) -> str: ...

    @property
    def plan(self) -> ContextQueryPlan: ...

    @property
    def eligible_for_downstream(self) -> bool: ...


class _ContextQueryPlanAuditReader(Protocol):
    """Read-only durability boundary used to verify committed plan facts."""

    def read_context_query_plan_audit(
        self,
        *,
        run_id: str,
        plan_ref: str,
    ) -> dict[str, object]: ...

    def read_inference_execution_audit(
        self,
        *,
        run_id: str,
        execution_id: str,
    ) -> dict[str, object]: ...


@dataclass(frozen=True)
class ContextFollowUpPolicy:
    """Explicit request-scoped P6 bounds; disabled preserves bootstrap behavior."""

    enabled: bool = False
    strategy: QueryPlanningStrategySelection = field(
        default_factory=lambda: QueryPlanningStrategySelection(
            requested="deterministic",
            selected="deterministic",
            reason="explicit deterministic follow-up",
        )
    )
    max_observed_signals_per_pass: int = 4
    max_planning_signals: int = 16
    max_inference_attempts: int = 1

    def __post_init__(self) -> None:
        for field_name, value in (
            ("max_observed_signals_per_pass", self.max_observed_signals_per_pass),
            ("max_planning_signals", self.max_planning_signals),
            ("max_inference_attempts", self.max_inference_attempts),
        ):
            if not 1 <= value <= 64:
                raise ValueError(f"{field_name} must be between 1 and 64")


@dataclass(frozen=True)
class ContextFollowUpPlanningOutcome:
    """One bounded strategy decision; only a durable plan can be downstream eligible."""

    persisted_plan: _PersistedContextQueryPlanProof | None
    strategy: QueryPlanningStrategy
    fallback_status: str = "not_used"
    reason: str = ""
    inference_attempted: bool = False

    def __post_init__(self) -> None:
        if self.fallback_status not in {
            "not_used",
            "deterministic",
            "deterministic_pre_execution",
        }:
            raise ValueError("follow-up fallback status is invalid")
        if not self.reason.strip():
            raise ValueError("follow-up planning outcome reason is required")


class ContextFollowUpPlanner(Protocol):
    """Provider-independent strategy and P4 durability boundary used by P6."""

    def plan_follow_up(
        self,
        *,
        planning_input: QueryPlanningInput,
        prior_plan: ContextQueryPlan,
        selection: QueryPlanningStrategySelection,
        max_new_signals: int,
        inference_allowed: bool,
    ) -> ContextFollowUpPlanningOutcome:
        """Build a bounded follow-up query plan."""
        ...


@dataclass(frozen=True)
class ReusableEvidenceNeedAssociation:
    """Governed sidecar linking neutral reusable evidence to one ContextNeed."""

    candidate_id: str
    context_need_ref: str
    grounding_evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.candidate_id.strip() or not self.context_need_ref.strip():
            raise ValueError("reusable evidence association identity is required")
        if any(not item.strip() for item in self.grounding_evidence_refs):
            raise ValueError("grounding evidence refs must be non-empty")
        if len(set(self.grounding_evidence_refs)) != len(self.grounding_evidence_refs):
            raise ValueError("grounding evidence refs must be unique")


@dataclass(frozen=True)
class ContextResolutionInput:
    """Lifecycle-neutral resolver input; no planning or runtime object is required."""

    demand: Demand
    request_ref: str
    workspace: Path
    revision: str | None
    provider_ids: tuple[str, ...]
    knowledge_types: tuple[str, ...]
    requirements: tuple[ContextResolutionRequirement, ...] = ()
    lifecycle_instance_ref: str = ""
    stage_instance_ref: str = ""
    stage_ref: str = ""
    scope_ref: str = ""
    scope_query_inputs: tuple[str, ...] = ()
    relevant_files: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    query_plans: tuple[ContextQueryPlan, ...] = ()
    query_planning_inputs: tuple[QueryPlanningInput, ...] = ()
    persisted_query_plans: tuple[_PersistedContextQueryPlanProof, ...] = ()
    query_plan_audit_store: _ContextQueryPlanAuditReader | None = None
    query_plan_run_id: str = ""
    reusable_evidence: tuple[EvidenceCandidate, ...] = ()
    reusable_evidence_associations: tuple[ReusableEvidenceNeedAssociation, ...] = ()
    follow_up_policy: ContextFollowUpPolicy = field(default_factory=ContextFollowUpPolicy)
    follow_up_planner: ContextFollowUpPlanner | None = None
    max_input_tokens: int = 24_000
    provenance: dict[str, object] = field(default_factory=dict)


class BootstrapContextResolutionAdapter:
    """Compatibility adapter from the original bootstrap resolver contracts."""

    @staticmethod
    def to_input(
        *,
        demand: Demand,
        step: PlanStep,
        state: CanonicalContextState,
        profile: ContextProfileDefinition,
        workspace: Path,
        revision: str | None,
    ) -> ContextResolutionInput:
        """Convert bootstrap inputs to the resolver input contract."""
        return ContextResolutionInput(
            demand=demand,
            request_ref=step.id,
            workspace=workspace,
            revision=revision,
            provider_ids=profile.providers,
            knowledge_types=profile.knowledge_types,
            requirements=tuple(
                ContextResolutionRequirement(
                    id=requirement.id,
                    knowledge_type=requirement.knowledge_type,
                    required=requirement.required,
                    resolution_requirement=requirement,
                    provenance={"compatibility_origin": "bootstrap-context-profile"},
                )
                for requirement in profile.evidence_requirements
            ),
            relevant_files=state.relevant_files,
            symbols=state.symbols,
            max_input_tokens=min(step.max_context_tokens, profile.max_input_tokens),
            provenance={
                "compatibility_origin": "bootstrap",
                "plan_ref": state.plan_id,
                "state_version": state.version,
                "state_checksum": state.checksum,
            },
        )


@dataclass(frozen=True)
class _ProviderCompatibility:
    """Bootstrap-only fields retained for documented legacy providers."""

    step: PlanStep | None = None
    state: CanonicalContextState | None = None


@dataclass(frozen=True)
class _RelationshipOpportunityOrigin:
    """One causal origin contributing to a canonical navigation opportunity."""

    candidate: EvidenceCandidate
    relationship: EvidenceRelationship
    depth: int
    canonical_target: str
    unresolved_reference: Mapping[str, object]
    mode: ResolutionMode
    target_repository: str | None
    references: tuple[ContextReference, ...] = ()
    repository_sources: tuple[RepositorySourceReference, ...] = ()


@dataclass(frozen=True)
class _RelationshipOpportunity:
    """One deterministically scheduled canonical structural target."""

    identity: tuple[str, ...]
    mode: ResolutionMode
    target_repository: str | None
    references: tuple[ContextReference, ...]
    repository_sources: tuple[RepositorySourceReference, ...]
    origins: tuple[_RelationshipOpportunityOrigin, ...]
    priority: tuple[int, float, str, str, str]


@dataclass
class _ResolutionBudget:
    """One request-global budget shared by every Need and retrieval phase."""

    provider_ids: tuple[str, ...]
    max_candidates_per_provider: int
    max_candidates: int
    max_evidence: int
    max_targeted_passes: int
    relationship_max_nodes: int
    initial_need_count: int = 1
    request_wide_targeted_rounds: bool = False
    provider_calls_used: int = 0
    retrieval_calls_used: int = 0
    relationship_calls_used: int = 0
    candidates_returned: int = 0
    candidates_admitted: int = 0
    reusable_candidates_returned: int = 0
    reusable_candidates_admitted: int = 0
    relationship_nodes_used: int = 0
    provider_candidate_counts: dict[str, int] = field(default_factory=dict)
    provider_retrieval_calls: dict[str, int] = field(default_factory=dict)
    exhausted_reasons: set[str] = field(default_factory=set)

    @property
    def retrieval_call_limit(self) -> int:
        per_provider = (
            self.initial_need_count * (2 + self.max_targeted_passes)
            if self.request_wide_targeted_rounds
            else (2 * self.initial_need_count) + self.max_targeted_passes
        )
        return len(self.provider_ids) * per_provider

    @property
    def relationship_call_limit(self) -> int:
        return self.relationship_max_nodes

    @property
    def provider_call_limit(self) -> int:
        return self.retrieval_call_limit + self.relationship_call_limit

    @property
    def request_candidates_remaining(self) -> int:
        return max(0, self.max_candidates - self.candidates_admitted)

    def provider_candidates_remaining(self, provider_id: str) -> int:
        return max(
            0,
            self.max_candidates_per_provider
            - self.provider_candidate_counts.get(provider_id, 0),
        )

    def remaining_candidates(self, provider_id: str) -> int:
        return min(
            self.provider_candidates_remaining(provider_id),
            self.request_candidates_remaining,
        )

    def candidate_exhaustion_reason(self, provider_id: str) -> str | None:
        if self.request_candidates_remaining == 0:
            return "request_candidate_budget_exhausted"
        if self.provider_candidates_remaining(provider_id) == 0:
            return "provider_candidate_budget_exhausted"
        return None

    def allow_provider_call(self, provider_id: str, *, relationship: bool = False) -> bool:
        if self.remaining_candidates(provider_id) <= 0:
            reason = self.candidate_exhaustion_reason(provider_id)
            if reason is not None:
                self.exhausted_reasons.add(reason)
            return False
        if relationship:
            if self.relationship_calls_used >= self.relationship_call_limit:
                self.exhausted_reasons.add("relationship_provider_call_budget")
                return False
        else:
            per_provider_limit = (
                self.initial_need_count * (2 + self.max_targeted_passes)
                if self.request_wide_targeted_rounds
                else (2 * self.initial_need_count) + self.max_targeted_passes
            )
            if self.retrieval_calls_used >= self.retrieval_call_limit:
                self.exhausted_reasons.add("provider_call_budget")
                return False
            if self.provider_retrieval_calls.get(provider_id, 0) >= per_provider_limit:
                self.exhausted_reasons.add("provider_call_budget")
                return False
        return True

    def record_provider_call(self, provider_id: str, *, relationship: bool = False) -> None:
        self.provider_calls_used += 1
        if relationship:
            self.relationship_calls_used += 1
        else:
            self.retrieval_calls_used += 1
            self.provider_retrieval_calls[provider_id] = (
                self.provider_retrieval_calls.get(provider_id, 0) + 1
            )

    def admit_result(
        self,
        result: ContextProviderResult,
        *,
        opportunity_limit: int | None = None,
    ) -> ContextProviderResult:
        returned = len(result.candidates)
        remaining = self.remaining_candidates(result.provider)
        allowed = remaining
        if opportunity_limit is not None:
            allowed = min(allowed, max(0, opportunity_limit))
        admitted = result.candidates[:allowed]
        self.candidates_returned += returned
        self.candidates_admitted += len(admitted)
        self.provider_candidate_counts[result.provider] = (
            self.provider_candidate_counts.get(result.provider, 0) + len(admitted)
        )
        if opportunity_limit is not None and returned > opportunity_limit:
            self.exhausted_reasons.add("allocation_opportunity_exhausted")
        if self.candidates_admitted >= self.max_candidates:
            self.exhausted_reasons.add("request_candidate_budget_exhausted")
        if (
            self.provider_candidate_counts[result.provider]
            >= self.max_candidates_per_provider
        ):
            self.exhausted_reasons.add("provider_candidate_budget_exhausted")
        return replace(
            result,
            candidates=admitted,
            metadata={
                **result.metadata,
                "candidates_returned": returned,
                "candidates_admitted": len(admitted),
                "candidate_budget_remaining": self.remaining_candidates(result.provider),
            },
        )

    def admit_reusable(
        self, candidates: tuple[EvidenceCandidate, ...]
    ) -> tuple[EvidenceCandidate, ...]:
        """Apply only request-global admission to governed, non-retrieval evidence."""

        returned = len(candidates)
        remaining = max(0, self.max_candidates - self.candidates_admitted)
        admitted = candidates[:remaining]
        self.candidates_returned += returned
        self.candidates_admitted += len(admitted)
        self.reusable_candidates_returned += returned
        self.reusable_candidates_admitted += len(admitted)
        if len(admitted) < returned or self.candidates_admitted >= self.max_candidates:
            self.exhausted_reasons.add("request_candidate_budget_exhausted")
        return admitted

    def to_mapping(self, *, selected_count: int) -> dict[str, object]:
        return {
            "provider_call_limit": self.provider_call_limit,
            "provider_calls_used": self.provider_calls_used,
            "retrieval_call_limit": self.retrieval_call_limit,
            "retrieval_calls_used": self.retrieval_calls_used,
            "relationship_call_limit": self.relationship_call_limit,
            "relationship_calls_used": self.relationship_calls_used,
            "candidate_limit": self.max_candidates,
            "request_candidate_limit": self.max_candidates,
            "request_candidates_used": self.candidates_admitted,
            "request_candidates_remaining": self.request_candidates_remaining,
            "candidates_returned": self.candidates_returned,
            "candidates_admitted": self.candidates_admitted,
            "reusable_candidates_returned": self.reusable_candidates_returned,
            "reusable_candidates_admitted": self.reusable_candidates_admitted,
            "candidate_output_limit": self.max_evidence,
            "candidate_output_used": selected_count,
            "relationship_node_limit": self.relationship_max_nodes,
            "relationship_nodes_used": self.relationship_nodes_used,
            "candidate_budget_exhausted": any(
                reason
                in {
                    "request_candidate_budget_exhausted",
                    "provider_candidate_budget_exhausted",
                }
                for reason in self.exhausted_reasons
            ),
            "request_candidate_budget_exhausted": (
                "request_candidate_budget_exhausted" in self.exhausted_reasons
            ),
            "provider_candidate_budget_exhausted": (
                "provider_candidate_budget_exhausted" in self.exhausted_reasons
            ),
            "allocation_opportunity_exhausted": (
                "allocation_opportunity_exhausted" in self.exhausted_reasons
            ),
            "provider_budget_exhausted": "provider_call_budget" in self.exhausted_reasons,
            "exhausted_reasons": sorted(self.exhausted_reasons),
            "candidates_by_provider": dict(sorted(self.provider_candidate_counts.items())),
            "provider_candidate_budgets": [
                {
                    "provider": provider_id,
                    "limit": self.max_candidates_per_provider,
                    "used": self.provider_candidate_counts.get(provider_id, 0),
                    "remaining": self.provider_candidates_remaining(provider_id),
                }
                for provider_id in sorted(self.provider_ids)
            ],
            "retrieval_calls_by_provider": dict(
                sorted(self.provider_retrieval_calls.items())
            ),
        }


@dataclass
class _ResolutionBudgetLease:
    """Soft authorization for one retrieval opportunity, never hard accounting."""

    need_id: str
    phase: str
    provider_id: str
    allowed_max_candidates: int
    derivation_basis: dict[str, object]
    allowed_max_calls: int | None = None
    actual_returned: int = 0
    actual_admitted: int = 0
    actual_calls: int = 0
    modes: list[str] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return max(0, self.allowed_max_candidates - self.actual_admitted)

    @property
    def remaining_calls(self) -> int | None:
        if self.allowed_max_calls is None:
            return None
        return max(0, self.allowed_max_calls - self.actual_calls)

    def record_call(self) -> None:
        self.actual_calls += 1

    def record(self, result: ContextProviderResult) -> None:
        returned = result.metadata.get("candidates_returned")
        self.actual_returned += (
            returned if isinstance(returned, int) else len(result.candidates)
        )
        self.actual_admitted += len(result.candidates)
        if result.mode is not None:
            self.modes.append(result.mode)

    def to_mapping(self) -> dict[str, object]:
        return {
            "need": self.need_id,
            "phase": self.phase,
            "provider": self.provider_id,
            "allowed_max_candidates": self.allowed_max_candidates,
            "actual_returned": self.actual_returned,
            "actual_admitted": self.actual_admitted,
            "unused_released": self.remaining,
            "allowed_max_calls": self.allowed_max_calls,
            "actual_calls": self.actual_calls,
            "unused_calls_released": self.remaining_calls,
            "modes": list(self.modes),
            "derivation_basis": self.derivation_basis,
        }


_FutureCandidatePhase = tuple[str, tuple[EvidenceRequirement, ...]]


@dataclass
class _NeedBudgetAllocator:
    """Deterministic soft scheduling beside the request-global hard ledger."""

    budget: _ResolutionBudget
    max_targeted_passes: int
    follow_up_enabled: bool = False
    opportunities: list[dict[str, object]] = field(default_factory=list)
    initial_request_used: int = 0
    initial_provider_used: dict[str, int] = field(default_factory=dict)
    initial_request_hard_remaining: int | None = None
    initial_provider_hard_remaining: dict[str, int] = field(default_factory=dict)

    def _initial_stage_limit(self, hard_limit: int) -> int:
        if not self.follow_up_enabled or self.max_targeted_passes == 0:
            return hard_limit
        stages = self.max_targeted_passes + 1
        return max(1, (hard_limit + stages - 1) // stages)

    @property
    def initial_request_limit(self) -> int:
        return self._initial_stage_limit(self.budget.max_candidates)

    @property
    def initial_request_remaining(self) -> int:
        return max(0, self.initial_request_limit - self.initial_request_used)

    def initial_provider_limit(self, provider_id: str) -> int:
        del provider_id
        return self._initial_stage_limit(self.budget.max_candidates_per_provider)

    def initial_provider_remaining(self, provider_id: str) -> int:
        return max(
            0,
            self.initial_provider_limit(provider_id)
            - self.initial_provider_used.get(provider_id, 0),
        )

    @staticmethod
    def requirement_weight(requirement: EvidenceRequirement) -> int:
        return max(1, requirement.minimum_relevant, requirement.target)

    @staticmethod
    def _weighted_share(
        *,
        remaining: int,
        requirement: EvidenceRequirement,
        waiting: tuple[EvidenceRequirement, ...],
    ) -> int:
        if remaining <= 0:
            return 0
        current_weight = _NeedBudgetAllocator.requirement_weight(requirement)
        waiting_weight = sum(
            _NeedBudgetAllocator.requirement_weight(item) for item in waiting
        )
        denominator = waiting_weight
        if denominator <= 0:
            return remaining
        return min(remaining, max(1, (remaining * current_weight) // denominator))

    def _initial_attempted(
        self,
        requirement: EvidenceRequirement,
        *,
        provider_id: str | None = None,
    ) -> bool:
        return any(
            item["need"] == requirement.id
            and str(item["phase"]).startswith("initial_")
            and (provider_id is None or item["provider"] == provider_id)
            and bool(item["modes"])
            for item in self.opportunities
        )

    @staticmethod
    def _protect_waiting_minimum(
        *,
        allowed: int,
        remaining: int,
        requirement: EvidenceRequirement,
        waiting: tuple[EvidenceRequirement, ...],
        current_already_attempted: bool,
    ) -> int:
        waiting_ids = {item.id for item in waiting}
        other_waiting = len(waiting_ids - {requirement.id})
        if remaining >= len(waiting_ids):
            return min(allowed, max(0, remaining - other_waiting))
        if current_already_attempted and other_waiting:
            return 0
        return allowed

    @classmethod
    def _phase_aware_share(
        cls,
        *,
        remaining: int,
        requirement: EvidenceRequirement,
        waiting: tuple[EvidenceRequirement, ...],
        future_phases: tuple[_FutureCandidatePhase, ...],
    ) -> tuple[int, int]:
        """Share residual across current Needs and later candidate phases."""

        if remaining <= 0:
            return 0, 0
        current_waiting = waiting or (requirement,)
        current_weight = sum(cls.requirement_weight(item) for item in current_waiting)
        future_weight = sum(
            cls.requirement_weight(item)
            for _, phase_requirements in future_phases
            for item in phase_requirements
        )
        total_weight = current_weight + future_weight
        allowed = min(
            remaining,
            max(
                1,
                (remaining * cls.requirement_weight(requirement))
                // max(1, total_weight),
            ),
        )

        current_ids = {item.id for item in current_waiting}
        other_current = len(current_ids - {requirement.id})
        future_units = sum(
            len({item.id for item in phase_requirements})
            for _, phase_requirements in future_phases
        )
        if remaining >= len(current_ids) + future_units:
            allowed = min(allowed, max(0, remaining - other_current - future_units))

        if future_weight == 0:
            return allowed, 0
        weighted_future = max(
            future_units,
            (remaining * future_weight + total_weight - 1) // total_weight,
        )
        protected_future = min(
            weighted_future,
            max(0, remaining - allowed - other_current),
        )
        return allowed, protected_future

    @staticmethod
    def _future_phase_mapping(
        phases: tuple[_FutureCandidatePhase, ...],
    ) -> list[dict[str, object]]:
        return [
            {
                "phase": phase,
                "needs": [item.id for item in requirements],
            }
            for phase, requirements in phases
        ]

    def initial_opportunity(
        self,
        *,
        requirement: EvidenceRequirement,
        provider_id: str,
        phase: str,
        provider_waiting: tuple[EvidenceRequirement, ...],
        request_waiting: tuple[EvidenceRequirement, ...],
    ) -> _ResolutionBudgetLease:
        provider_allowed = self._weighted_share(
            remaining=min(
                self.budget.provider_candidates_remaining(provider_id),
                self.initial_provider_remaining(provider_id),
            ),
            requirement=requirement,
            waiting=provider_waiting,
        )
        request_allowed = self._weighted_share(
            remaining=min(
                self.budget.request_candidates_remaining,
                self.initial_request_remaining,
            ),
            requirement=requirement,
            waiting=request_waiting,
        )
        provider_allowed = self._protect_waiting_minimum(
            allowed=provider_allowed,
            remaining=min(
                self.budget.provider_candidates_remaining(provider_id),
                self.initial_provider_remaining(provider_id),
            ),
            requirement=requirement,
            waiting=provider_waiting,
            current_already_attempted=self._initial_attempted(
                requirement, provider_id=provider_id
            ),
        )
        request_allowed = self._protect_waiting_minimum(
            allowed=request_allowed,
            remaining=min(
                self.budget.request_candidates_remaining,
                self.initial_request_remaining,
            ),
            requirement=requirement,
            waiting=request_waiting,
            current_already_attempted=self._initial_attempted(requirement),
        )
        allowed = min(provider_allowed, request_allowed)
        return _ResolutionBudgetLease(
            need_id=requirement.id,
            phase=phase,
            provider_id=provider_id,
            allowed_max_candidates=allowed,
            derivation_basis={
                "required": requirement.required,
                "priority": requirement.priority,
                "minimum_relevant": requirement.minimum_relevant,
                "target": requirement.target,
                "requirement_weight": self.requirement_weight(requirement),
                "provider_waiting": [item.id for item in provider_waiting],
                "request_waiting": [item.id for item in request_waiting],
                "follow_up_units_protected": 0,
                "progressive_stage_enabled": self.follow_up_enabled,
                "initial_request_stage_limit": self.initial_request_limit,
                "initial_request_stage_remaining_before": (
                    self.initial_request_remaining
                ),
                "initial_provider_stage_limit": self.initial_provider_limit(
                    provider_id
                ),
                "initial_provider_stage_remaining_before": (
                    self.initial_provider_remaining(provider_id)
                ),
                "provider_remaining_before": self.budget.provider_candidates_remaining(
                    provider_id
                ),
                "request_remaining_before": self.budget.request_candidates_remaining,
            },
        )

    def follow_up_opportunity(
        self,
        *,
        requirement: EvidenceRequirement,
        provider_id: str,
        provider_waiting: tuple[EvidenceRequirement, ...] = (),
        request_waiting: tuple[EvidenceRequirement, ...] = (),
        round_index: int | None = None,
        provider_future_phases: tuple[_FutureCandidatePhase, ...] = (),
        request_future_phases: tuple[_FutureCandidatePhase, ...] = (),
    ) -> _ResolutionBudgetLease:
        hard_remaining = self.budget.remaining_candidates(provider_id)
        if self.follow_up_enabled and round_index is not None:
            provider_allowed, provider_protected = self._phase_aware_share(
                remaining=hard_remaining,
                requirement=requirement,
                waiting=provider_waiting or (requirement,),
                future_phases=provider_future_phases,
            )
            request_allowed, request_protected = self._phase_aware_share(
                remaining=self.budget.request_candidates_remaining,
                requirement=requirement,
                waiting=request_waiting or (requirement,),
                future_phases=request_future_phases,
            )
            allowed = min(provider_allowed, request_allowed)
        else:
            allowed = hard_remaining
            provider_protected = 0
            request_protected = 0
        future_phase_names = list(
            dict.fromkeys(
                phase
                for phase, _ in (*request_future_phases, *provider_future_phases)
            )
        )
        return _ResolutionBudgetLease(
            need_id=requirement.id,
            phase="follow_up",
            provider_id=provider_id,
            allowed_max_candidates=allowed,
            derivation_basis={
                "required": requirement.required,
                "priority": requirement.priority,
                "remaining_targeted_passes": self.max_targeted_passes,
                "refinement_round": round_index,
                "provider_waiting": [item.id for item in provider_waiting],
                "request_waiting": [item.id for item in request_waiting],
                "future_candidate_consuming_phases": future_phase_names,
                "future_provider_phase_workload": self._future_phase_mapping(
                    provider_future_phases
                ),
                "future_request_phase_workload": self._future_phase_mapping(
                    request_future_phases
                ),
                "protected_provider_residual": provider_protected,
                "protected_request_residual": request_protected,
                "effective_phase_allowance": allowed,
                "provider_remaining_before": self.budget.provider_candidates_remaining(
                    provider_id
                ),
                "request_remaining_before": self.budget.request_candidates_remaining,
                "residual_redistribution": True,
            },
        )

    def relationship_opportunity(
        self,
        *,
        requirement: EvidenceRequirement,
        provider_id: str,
        provider_waiting: tuple[EvidenceRequirement, ...],
        request_waiting: tuple[EvidenceRequirement, ...],
        provider_future_phases: tuple[_FutureCandidatePhase, ...] = (),
        request_future_phases: tuple[_FutureCandidatePhase, ...] = (),
    ) -> _ResolutionBudgetLease:
        """Soft-share residual capacity for bounded Need-causal navigation."""

        provider_remaining = self.budget.provider_candidates_remaining(provider_id)
        request_remaining = self.budget.request_candidates_remaining
        relationship_calls_remaining = max(
            0,
            self.budget.relationship_call_limit - self.budget.relationship_calls_used,
        )
        waiting_provider = provider_waiting or (requirement,)
        waiting_request = request_waiting or (requirement,)
        provider_allowed, provider_protected = self._phase_aware_share(
            remaining=provider_remaining,
            requirement=requirement,
            waiting=waiting_provider,
            future_phases=provider_future_phases,
        )
        request_allowed, request_protected = self._phase_aware_share(
            remaining=request_remaining,
            requirement=requirement,
            waiting=waiting_request,
            future_phases=request_future_phases,
        )
        call_allowed = self._weighted_share(
            remaining=relationship_calls_remaining,
            requirement=requirement,
            waiting=waiting_request,
        )
        call_allowed = self._protect_waiting_minimum(
            allowed=call_allowed,
            remaining=relationship_calls_remaining,
            requirement=requirement,
            waiting=waiting_request,
            current_already_attempted=False,
        )
        allowed = min(provider_allowed, request_allowed)
        future_phase_names = list(
            dict.fromkeys(
                phase
                for phase, _ in (*request_future_phases, *provider_future_phases)
            )
        )
        return _ResolutionBudgetLease(
            need_id=requirement.id,
            phase="relationship_navigation",
            provider_id=provider_id,
            allowed_max_candidates=allowed,
            allowed_max_calls=call_allowed,
            derivation_basis={
                "required": requirement.required,
                "priority": requirement.priority,
                "minimum_relevant": requirement.minimum_relevant,
                "target": requirement.target,
                "requirement_weight": self.requirement_weight(requirement),
                "provider_waiting": [item.id for item in waiting_provider],
                "request_waiting": [item.id for item in waiting_request],
                "future_candidate_consuming_phases": future_phase_names,
                "future_provider_phase_workload": self._future_phase_mapping(
                    provider_future_phases
                ),
                "future_request_phase_workload": self._future_phase_mapping(
                    request_future_phases
                ),
                "protected_provider_residual": provider_protected,
                "protected_request_residual": request_protected,
                "effective_phase_allowance": allowed,
                "provider_remaining_before": provider_remaining,
                "request_remaining_before": request_remaining,
                "relationship_calls_remaining_before": relationship_calls_remaining,
                "structural_navigation_precedes_broader_refinement": True,
                "hard_budget_reset": False,
            },
        )

    @staticmethod
    def structural_opportunity_share(*, remaining: int, waiting: int) -> int:
        """Protect waiting canonical targets using only currently available capacity."""

        if remaining <= 0 or waiting <= 0:
            return 0
        return max(1, remaining // waiting)

    def reclaim_opportunity(
        self,
        *,
        requirement: EvidenceRequirement,
        provider_id: str,
        provider_waiting: tuple[EvidenceRequirement, ...],
        request_waiting: tuple[EvidenceRequirement, ...],
    ) -> _ResolutionBudgetLease:
        """Soft-share residual hard capacity for one bounded discovery continuation."""

        provider_remaining = self.budget.provider_candidates_remaining(provider_id)
        request_remaining = self.budget.request_candidates_remaining
        provider_allowed = self._weighted_share(
            remaining=provider_remaining,
            requirement=requirement,
            waiting=provider_waiting or (requirement,),
        )
        request_allowed = self._weighted_share(
            remaining=request_remaining,
            requirement=requirement,
            waiting=request_waiting or (requirement,),
        )
        provider_allowed = self._protect_waiting_minimum(
            allowed=provider_allowed,
            remaining=provider_remaining,
            requirement=requirement,
            waiting=provider_waiting or (requirement,),
            current_already_attempted=False,
        )
        request_allowed = self._protect_waiting_minimum(
            allowed=request_allowed,
            remaining=request_remaining,
            requirement=requirement,
            waiting=request_waiting or (requirement,),
            current_already_attempted=False,
        )
        return _ResolutionBudgetLease(
            need_id=requirement.id,
            phase="reclaim_discovery",
            provider_id=provider_id,
            allowed_max_candidates=min(provider_allowed, request_allowed),
            derivation_basis={
                "required": requirement.required,
                "priority": requirement.priority,
                "minimum_relevant": requirement.minimum_relevant,
                "target": requirement.target,
                "requirement_weight": self.requirement_weight(requirement),
                "provider_waiting": [item.id for item in provider_waiting],
                "request_waiting": [item.id for item in request_waiting],
                "provider_remaining_before": provider_remaining,
                "request_remaining_before": request_remaining,
                "residual_reclaim": True,
                "hard_budget_reset": False,
            },
        )

    def release(self, lease: _ResolutionBudgetLease) -> None:
        if lease.phase.startswith("initial_"):
            self.initial_request_used += lease.actual_admitted
            self.initial_provider_used[lease.provider_id] = (
                self.initial_provider_used.get(lease.provider_id, 0)
                + lease.actual_admitted
            )
            self.initial_request_hard_remaining = (
                self.budget.request_candidates_remaining
            )
            self.initial_provider_hard_remaining[lease.provider_id] = (
                self.budget.provider_candidates_remaining(lease.provider_id)
            )
        self.opportunities.append(
            {
                **lease.to_mapping(),
                "hard_budget_after": {
                    "request_used": self.budget.candidates_admitted,
                    "request_remaining": self.budget.request_candidates_remaining,
                    "provider_used": self.budget.provider_candidate_counts.get(
                        lease.provider_id, 0
                    ),
                    "provider_remaining": self.budget.provider_candidates_remaining(
                        lease.provider_id
                    ),
                },
            }
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "policy": "deterministic_progressive_weighted_soft_share_v3",
            "progressive_stage_enabled": self.follow_up_enabled,
            "configured_refinement_rounds": self.max_targeted_passes,
            "initial_request_stage": {
                "limit": self.initial_request_limit,
                "used": self.initial_request_used,
                "unused_released": self.initial_request_remaining,
                "hard_remaining_after_initial": (
                    self.initial_request_hard_remaining
                    if self.initial_request_hard_remaining is not None
                    else self.budget.request_candidates_remaining
                ),
            },
            "initial_provider_stages": [
                {
                    "provider": provider_id,
                    "limit": self.initial_provider_limit(provider_id),
                    "used": self.initial_provider_used.get(provider_id, 0),
                    "unused_released": self.initial_provider_remaining(provider_id),
                    "hard_remaining_after_initial": (
                        self.initial_provider_hard_remaining.get(
                            provider_id,
                            self.budget.provider_candidates_remaining(provider_id),
                        )
                    ),
                }
                for provider_id in sorted(self.budget.provider_ids)
            ],
            "opportunities": self.opportunities,
        }


@dataclass
class _FollowUpBudget:
    """P6 rounds and work allocations shared cumulatively by one request."""

    max_passes: int
    max_observed_signals_per_pass: int
    max_planning_signals: int
    max_inference_attempts: int
    passes_used: int = 0
    observed_signals_used: int = 0
    planning_signals_used: int = 0
    inference_attempts_used: int = 0
    need_attempts_used: int = 0
    round_need_attempts: dict[int, list[str]] = field(default_factory=dict)
    round_observed_signals: dict[int, int] = field(default_factory=dict)

    @property
    def remaining_passes(self) -> int:
        return max(0, self.max_passes - self.passes_used)

    @property
    def remaining_planning_signals(self) -> int:
        return max(0, self.max_planning_signals - self.planning_signals_used)

    @property
    def inference_allowed(self) -> bool:
        return self.inference_attempts_used < self.max_inference_attempts

    def remaining_observations(self, round_index: int) -> int:
        return max(
            0,
            self.max_observed_signals_per_pass
            - self.round_observed_signals.get(round_index, 0),
        )

    def record_observations(self, *, round_index: int, count: int) -> None:
        if count < 0 or count > self.remaining_observations(round_index):
            raise ValueError("observed signal count exceeds the refinement round bound")
        self.round_observed_signals[round_index] = (
            self.round_observed_signals.get(round_index, 0) + count
        )
        self.observed_signals_used += count

    def record_need_attempt(self, *, round_index: int, need_id: str) -> None:
        if not 1 <= round_index <= self.max_passes:
            raise ValueError("refinement round exceeds the configured bound")
        attempted = self.round_need_attempts.setdefault(round_index, [])
        if need_id in attempted:
            raise ValueError("a Need may be attempted only once per refinement round")
        attempted.append(need_id)
        self.need_attempts_used += 1
        self.passes_used = max(self.passes_used, round_index)

    def to_mapping(self) -> dict[str, object]:
        return {
            "pass_limit": self.max_passes,
            "passes_used": self.passes_used,
            "rounds_used": self.passes_used,
            "need_attempts_used": self.need_attempts_used,
            "round_need_attempts": {
                str(index): list(need_ids)
                for index, need_ids in sorted(self.round_need_attempts.items())
            },
            "observed_signal_limit_per_pass": self.max_observed_signals_per_pass,
            "observed_signals_used": self.observed_signals_used,
            "round_observed_signals": {
                str(index): count
                for index, count in sorted(self.round_observed_signals.items())
            },
            "planning_signal_limit": self.max_planning_signals,
            "planning_signals_used": self.planning_signals_used,
            "inference_attempt_limit": self.max_inference_attempts,
            "inference_attempts_used": self.inference_attempts_used,
        }


def _provider_request(
    *,
    resolution_input: ContextResolutionInput,
    query: ContextQuery,
    max_candidates: int,
    mode: ResolutionMode,
    references: tuple[ContextReference, ...] = (),
    repository_sources: tuple[RepositorySourceReference, ...] = (),
    resolution_depth: int = 0,
    required_knowledge_types: tuple[str, ...] = (),
    evidence_requirements: tuple[EvidenceRequirement, ...] = (),
    knowledge_manifest: RepositoryKnowledgeManifest | None = None,
    compatibility: _ProviderCompatibility,
) -> ContextResolutionRequest:
    return ContextResolutionRequest(
        demand=resolution_input.demand,
        workspace=resolution_input.workspace,
        revision=resolution_input.revision,
        query=query,
        knowledge_types=resolution_input.knowledge_types,
        max_candidates=max_candidates,
        mode=mode,
        references=references,
        repository_sources=repository_sources,
        resolution_depth=resolution_depth,
        required_knowledge_types=required_knowledge_types,
        evidence_requirements=evidence_requirements,
        knowledge_manifest=knowledge_manifest,
        step=compatibility.step,
        state=compatibility.state,
    )


@dataclass(frozen=True)
class EvidenceCandidate:
    """Represent one evidence candidate."""
    id: str
    provider: str
    source: str
    knowledge_type: str
    content: str
    score: float
    query_alignment_score: float | None = None
    capabilities: tuple[str, ...] = ()
    capability_sources: dict[str, CapabilitySource] = field(default_factory=dict)
    query_terms: tuple[str, ...] = ()
    selection_reasons: tuple[str, ...] = ()
    line_start: int | None = None
    line_end: int | None = None
    revision: str | None = None
    checksum: str | None = None
    trust_level: str = "reviewed"
    source_type: str = "repository_file"
    source_ref: str | None = None
    authority_hints: tuple[str, ...] = ()
    observations: tuple[EvidenceObservation, ...] = ()
    relationships: tuple[EvidenceRelationship, ...] = ()
    query_matches: tuple[QueryMatchEvidence, ...] = ()
    resolved_via_relationships: tuple[EvidenceRelationship, ...] = ()
    exact_reference: bool = False
    relationship_depth: int = 0
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.query_alignment_score is not None and not 0.0 <= self.query_alignment_score <= 1.0:
            raise ValueError("query_alignment_score must be between 0 and 1")
        capability_set = set(self.capabilities)
        if set(self.capability_sources) != capability_set:
            raise ValueError("capability_sources must define exactly one source per capability")
        allowed_sources = {
            "provider_declared",
            "provider_classification",
            "legacy_metadata",
            "inferred_compatibility",
        }
        if not set(self.capability_sources.values()).issubset(allowed_sources):
            raise ValueError("capability_sources contains an unsupported provenance")
        canonical_source = self.source_ref or self.source
        if any(item.source_ref != canonical_source for item in self.observations):
            raise ValueError(
                "EvidenceCandidate observations must use its canonical source_ref"
            )
        if any(item.source_ref != canonical_source for item in self.query_matches):
            raise ValueError(
                "EvidenceCandidate query matches must use its canonical source_ref"
            )

    @classmethod
    def from_mapping(cls, data: object) -> EvidenceCandidate:
        """Reconstruct the universal evidence contract without losing provenance."""

        if not isinstance(data, Mapping):
            raise ValueError("EvidenceCandidate must be an object")
        raw_capability_sources = data.get("capability_sources", {})
        if not isinstance(raw_capability_sources, Mapping):
            raise ValueError("EvidenceCandidate capability_sources must be an object")
        raw_metadata = data.get("metadata", {})
        if not isinstance(raw_metadata, Mapping):
            raise ValueError("EvidenceCandidate metadata must be an object")
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            source=str(data.get("source", "")),
            knowledge_type=str(data.get("knowledge_type", "")),
            content=str(data.get("content", "")),
            score=float(str(data.get("score", 0.0))),
            query_alignment_score=(
                float(str(data["query_alignment_score"]))
                if data.get("query_alignment_score") is not None
                else None
            ),
            capabilities=_need_string_tuple(data.get("capabilities", [])),
            capability_sources={
                str(key): cast(CapabilitySource, str(value))
                for key, value in raw_capability_sources.items()
            },
            query_terms=_need_string_tuple(data.get("query_terms", [])),
            selection_reasons=_need_string_tuple(data.get("selection_reasons", [])),
            line_start=(
                int(str(data["line_start"]))
                if data.get("line_start") is not None
                else None
            ),
            line_end=(
                int(str(data["line_end"]))
                if data.get("line_end") is not None
                else None
            ),
            revision=(str(data["revision"]) if data.get("revision") is not None else None),
            checksum=(str(data["checksum"]) if data.get("checksum") is not None else None),
            trust_level=str(data.get("trust_level", "reviewed")),
            source_type=str(data.get("source_type", "repository_file")),
            source_ref=(
                str(data["source_ref"]) if data.get("source_ref") is not None else None
            ),
            authority_hints=_need_string_tuple(data.get("authority_hints", [])),
            observations=tuple(
                EvidenceObservation.from_mapping(item)
                for item in _need_mapping_list(data.get("observations", []))
            ),
            relationships=tuple(
                EvidenceRelationship.from_mapping(item)
                for item in _need_mapping_list(data.get("relationships", []))
            ),
            query_matches=tuple(
                QueryMatchEvidence.from_mapping(item)
                for item in _need_mapping_list(data.get("query_matches", []))
            ),
            resolved_via_relationships=tuple(
                EvidenceRelationship.from_mapping(item)
                for item in _need_mapping_list(
                    data.get("resolved_via_relationships", [])
                )
            ),
            exact_reference=bool(data.get("exact_reference", False)),
            relationship_depth=int(str(data.get("relationship_depth", 0))),
            metadata={str(key): value for key, value in raw_metadata.items()},
        )

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        data["capabilities"] = list(self.capabilities)
        data["observations"] = [item.to_mapping() for item in self.observations]
        data["relationships"] = [item.to_mapping() for item in self.relationships]
        data["query_matches"] = [item.to_mapping() for item in self.query_matches]
        data["resolved_via_relationships"] = [
            item.to_mapping() for item in self.resolved_via_relationships
        ]
        return {key: value for key, value in data.items() if value not in (None, (), {}, [])}

    @property
    def identity(self) -> str:
        """Return the stable candidate identity."""
        slice_ref = self.metadata.get("slice_ref")
        return str(slice_ref) if slice_ref else self.source_ref or self.source

    @property
    def source_identity(self) -> str:
        """Canonical document identity shared by all slices/chunks."""

        return self.source_ref or self.source


_OBSERVED_REPOSITORY_IDENTIFIER = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_.:/#-]{1,127}$"
)


def _candidate_source_contains_identifier(
    candidate: EvidenceCandidate,
    identifier: str,
) -> bool:
    """Require the normalized identifier to occur in bounded source evidence.

    Canonical repository projections may case-fold identifiers while source
    excerpts preserve original spelling. Exact refinement proof therefore uses
    case-insensitive lexical equality with the same identifier boundaries; it
    does not fall back to substring matching.
    """

    return bool(
        re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(identifier)}(?![A-Za-z0-9_])",
            candidate.content,
            flags=re.IGNORECASE,
        )
    )


def _identifier_has_explicit_shape(value: str) -> bool:
    """Whether lexical form carries at least two meaningful identifier parts.

    Separator presence alone is not structural specificity: names such as
    _id or __testables are source-proven symbols but weak exact pivots.
    Camel/Pascal/snake identifiers qualify only when their spelling exposes two
    meaningful components; case-folded providers can still qualify through the
    Need-anchor extension path in _refinement_identifier_is_specific.
    """

    if not value.isidentifier():
        return False
    normalized = re.sub(r"[_./:-]+", " ", value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", normalized)
    parts = tuple(
        part
        for part in normalized.split()
        if len(part) >= 3
    )
    return len(parts) >= 2


def _refinement_identifier_parts(value: str) -> tuple[str, ...]:
    normalized = re.sub(r"[_./:-]+", " ", value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", normalized)
    return tuple(
        part.casefold()
        for part in normalized.split()
        if len(part) >= 3
    )


def _refinement_anchor_terms(
    planning_input: QueryPlanningInput,
    prior_plan: ContextQueryPlan,
) -> set[str]:
    """Derive narrow Need anchors without promoting broad objective prose.

    Prefer identifier-derived planner signals because they preserve the causal
    identity of a compound lifecycle subject even when provider projections
    case-fold source identifiers. Fall back to the lifecycle-owned subject only
    when the plan contains no such derived anchors.
    """

    anchors = {
        signal.value.casefold()
        for signal in prior_plan.query.signals
        if (
            signal.source == "identifier_derived"
            or signal.origin == "identifier_derived"
        )
        and signal.type in {"exact", "semantic"}
        and len(signal.value.strip()) >= 3
    }
    if anchors:
        return anchors
    return {
        part
        for part in _refinement_identifier_parts(
            planning_input.need_semantics.subject
        )
        if len(part) >= 3
    }


def _refinement_existing_signal_kinds(
    prior_plan: ContextQueryPlan,
) -> dict[str, set[str]]:
    existing: dict[str, set[str]] = {}
    provenance_by_index = {
        item.signal_index: item
        for item in prior_plan.signal_provenance
    }
    for index, signal in enumerate(prior_plan.query.signals):
        provenance = provenance_by_index.get(index)
        existing.setdefault(signal.value.casefold(), set()).add(
            provenance.knowledge_kind if provenance is not None else "unknown"
        )
    return existing


def _refinement_identifier_is_specific(
    value: str,
    *,
    anchors: set[str],
) -> bool:
    """Require a novel compound identity that remains causally tied to the Need.

    Canonical projections may case-fold source identifiers, so camel-case shape
    alone is not required. A pivot must extend at least one lifecycle-owned
    anchor with additional identifier information; echoing the anchor itself is
    never enough for independent exact grounding.
    """

    normalized = value.strip().casefold()
    if not normalized.isidentifier():
        return False
    if _identifier_has_explicit_shape(value.strip()):
        return True
    matched_anchors = {
        anchor
        for anchor in anchors
        if anchor != normalized
        and len(anchor) >= 3
        and anchor in normalized
    }
    if not matched_anchors:
        return False
    residual = normalized
    for anchor in sorted(matched_anchors, key=len, reverse=True):
        residual = residual.replace(anchor, "", 1)
    return len(residual.strip("_")) >= 3


def _refinement_observation_priority(
    observation: EvidenceObservation,
    *,
    candidate: EvidenceCandidate,
    anchors: set[str],
) -> tuple[int, int, int, float, float, int, str, str, str]:
    subtype_priority = {
        "symbol": 0,
        "lexical_identifier": 1,
        "content_identifier": 2,
    }
    normalized = observation.value.casefold()
    matched_anchors = {
        anchor
        for anchor in anchors
        if anchor == normalized or anchor in normalized
    }
    source_affinity = sum(
        anchor in candidate.source.casefold()
        for anchor in anchors
    )
    normalized_alignment = (
        candidate.query_alignment_score
        if candidate.query_alignment_score is not None
        else 0.0
    )
    return (
        -len(matched_anchors),
        -source_affinity,
        subtype_priority.get(observation.subtype, 99),
        -normalized_alignment,
        -candidate.score,
        -len(normalized),
        normalized,
        candidate.source_identity,
        candidate.id,
    )


def _refinement_observation_eligible(
    observation: EvidenceObservation,
    *,
    anchors: set[str],
    requested_identifiers: set[str],
) -> bool:
    if observation.category != "identifier":
        return False
    if observation.subtype not in {
        "symbol",
        "lexical_identifier",
        "content_identifier",
    }:
        return False
    normalized = observation.value.strip().casefold()
    if normalized in requested_identifiers:
        return True
    return _refinement_identifier_is_specific(
        observation.value,
        anchors=anchors,
    )


def _follow_up_planning_input(
    *,
    prior_input: QueryPlanningInput,
    prior_plan: ContextQueryPlan,
    candidates: tuple[EvidenceCandidate, ...],
    causal_need_refs: dict[_CandidateCompositionKey, set[str]],
    need_id: str,
    evidence_pass_index: int,
    limit: int,
) -> tuple[QueryPlanningInput | None, tuple[str, ...]]:
    """Admit only typed source-native identifiers from actual causal evidence."""

    already_observed = {
        item.value.casefold() for item in prior_input.observed_signals
    }
    admitted: list[QueryPlanningObservedSignal] = []
    evidence_refs: list[str] = []
    anchors = _refinement_anchor_terms(prior_input, prior_plan)
    requested_identifier_keys = {
        item.casefold() for item in prior_input.requested_identifiers
    }
    existing_signal_kinds = _refinement_existing_signal_kinds(prior_plan)
    ranked_observations: list[tuple[EvidenceCandidate, EvidenceObservation]] = []
    for candidate in candidates:
        key = _candidate_composition_key(candidate)
        if need_id not in causal_need_refs.get(key, set()):
            continue
        source_ref = candidate.source_identity
        ranked_observations.extend(
            (candidate, observation)
            for observation in candidate.observations
            if observation.source_ref == source_ref
            and _refinement_observation_eligible(
                observation,
                anchors=anchors,
                requested_identifiers=requested_identifier_keys,
            )
        )
    ranked_observations.sort(
        key=lambda item: _refinement_observation_priority(
            item[1],
            candidate=item[0],
            anchors=anchors,
        )
    )
    for candidate, observation in ranked_observations:
        source_ref = candidate.source_identity
        value = observation.value.strip()
        existing_kinds = existing_signal_kinds.get(value.casefold(), set())
        existing_can_gain_grounding = bool(
            existing_kinds.intersection(
                {"requested_identifier", "explicit_reference"}
            )
        )
        if (
            not _OBSERVED_REPOSITORY_IDENTIFIER.fullmatch(value)
            or not _candidate_source_contains_identifier(candidate, value)
            or (
                existing_kinds
                and not existing_can_gain_grounding
            )
            or value.casefold() in already_observed
            or any(item.value.casefold() == value.casefold() for item in admitted)
        ):
            continue
        admitted.append(
            QueryPlanningObservedSignal(
                value=value,
                kind="observed_repository",
                source_ref=source_ref,
                pass_index=evidence_pass_index,
            )
        )
        evidence_refs.append(source_ref)
        if len(admitted) >= limit:
            break
    if not admitted:
        return None, ()
    merged_observed = (*prior_input.observed_signals, *admitted)
    merged_refs = tuple(
        dict.fromkeys((*prior_input.prior_pass_evidence_refs, *evidence_refs))
    )
    return (
        replace(
            prior_input,
            observed_signals=merged_observed,
            prior_pass_evidence_refs=merged_refs,
            pass_index=prior_input.pass_index + 1,
        ),
        tuple(dict.fromkeys(evidence_refs)),
    )


def _new_query_signal_count(
    prior_plan: ContextQueryPlan,
    follow_up_plan: ContextQueryPlan,
) -> int:
    prior = {
        (item.value.casefold(), item.type) for item in prior_plan.query.signals
    }
    return sum(
        (item.value.casefold(), item.type) not in prior
        for item in follow_up_plan.query.signals
    )


@dataclass(frozen=True)
class ContextProviderResult:
    """Represent one context provider result."""
    provider: str
    status: str
    candidates: tuple[EvidenceCandidate, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    duration_ms: int = 0
    error: str | None = None
    mode: ResolutionMode | None = None

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "provider": self.provider,
            "status": self.status,
            "candidates": [item.to_mapping() for item in self.candidates],
            "metadata": self.metadata,
            "duration_ms": self.duration_ms,
            **({"mode": self.mode} if self.mode else {}),
            **({"error": self.error} if self.error else {}),
        }


@dataclass(frozen=True)
class QueryIntentSupport:
    """Bounded evidence that a candidate supports protected structural intent."""

    applicable: bool
    sufficient: bool
    exact_structural_match: bool
    protected_signals_total: int
    protected_signals_matched: int
    coverage_ratio: float
    structural_anchors_total: int = 0
    structural_anchors_matched: int = 0
    matched_signals: tuple[str, ...] = ()
    missing_signals: tuple[str, ...] = ()
    matched_structural_anchors: tuple[str, ...] = ()
    missing_structural_anchors: tuple[str, ...] = ()
    reason: str = "not_applicable"

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        data["matched_signals"] = list(self.matched_signals)
        data["missing_signals"] = list(self.missing_signals)
        data["matched_structural_anchors"] = list(self.matched_structural_anchors)
        data["missing_structural_anchors"] = list(self.missing_structural_anchors)
        return data


@dataclass(frozen=True)
class RequirementSatisfaction:
    """One explainable candidate × requirement decision used by every coverage phase."""

    satisfied: bool
    candidate_id: str
    source: str
    source_ref: str
    knowledge_type: str
    query_alignment_score: float | None
    alignment_score: float | None
    alignment_source: str | None
    relevance_eligible: bool = True
    grounded: bool = True
    grounding_sources: tuple[str, ...] = ()
    grounding_reason: str = "legacy_evaluation"
    authority_eligible: bool = True
    trust_eligible: bool = True
    evidence_compatible: bool = True
    capability_compatible: bool = True
    matched_capabilities: tuple[str, ...] = ()
    matched_capability_sources: dict[str, CapabilitySource] = field(default_factory=dict)
    supporting_evidence_refs: tuple[str, ...] = ()
    match_basis: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    rejection_reason: str | None = None
    query_support: QueryIntentSupport | None = None
    proof_status: Literal["not_evaluated", "proven", "not_proven"] = "not_evaluated"
    matched_proof_expectation_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Canonicalize typed evidence dependencies for deterministic persistence."""

        refs = tuple(
            sorted(
                {
                    ref.strip()
                    for ref in self.supporting_evidence_refs
                    if ref.strip() and ref.strip() != self.candidate_id
                }
            )
        )
        object.__setattr__(self, "supporting_evidence_refs", refs)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        data["matched_capabilities"] = list(self.matched_capabilities)
        data["supporting_evidence_refs"] = list(self.supporting_evidence_refs)
        data["grounding_sources"] = list(self.grounding_sources)
        data["match_basis"] = list(self.match_basis)
        data["reasons"] = list(self.reasons)
        data["matched_proof_expectation_ids"] = list(self.matched_proof_expectation_ids)
        if self.proof_status == "not_evaluated":
            # Preserve the recorded v2/v3 decision mapping exactly.
            data.pop("proof_status", None)
        if self.query_support is not None:
            data["query_support"] = self.query_support.to_mapping()
        return {
            key: value
            for key, value in data.items()
            if value not in (None, (), {}, [])
        }


RequirementSatisfactionMatrix = dict[tuple[str, str], RequirementSatisfaction]


@dataclass(frozen=True)
class EvidenceCoverage:
    """Represent coverage for one evidence requirement."""
    requirement_id: str
    knowledge_type: str
    required: bool
    minimum_relevant: int
    target: int
    priority: int
    found: int
    selected: int
    missing: int
    providers_attempted: tuple[str, ...] = ()
    artifacts_consulted: tuple[str, ...] = ()
    targeted_retrieval: bool = False
    status: str = "satisfied"
    reason: str | None = None
    satisfied_by: tuple[RequirementSatisfaction, ...] = ()
    rejected_by_reason: dict[str, int] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = asdict(self)
        data["satisfied_by"] = [item.to_mapping() for item in self.satisfied_by]
        return {
            key: value
            for key, value in data.items()
            if value not in (None, (), {}, [])
        }


@dataclass(frozen=True)
class CoverageReport:
    """Summarize evidence coverage across requirements."""
    requirements: tuple[EvidenceCoverage, ...] = ()
    targeted_passes: tuple[dict[str, object], ...] = ()

    @property
    def gaps(self) -> tuple[EvidenceCoverage, ...]:
        """Return requirements with remaining evidence gaps."""
        return tuple(item for item in self.requirements if item.missing > 0)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return {
            "requirements": [item.to_mapping() for item in self.requirements],
            "gaps": [item.requirement_id for item in self.gaps],
            "targeted_passes": list(self.targeted_passes),
            "satisfied": not any(item.required and item.missing for item in self.requirements),
        }


@dataclass(frozen=True)
class ContextResolutionReport:
    """Summarize one context resolution run."""
    step_id: str
    queries: tuple[str, ...]
    provider_results: tuple[ContextProviderResult, ...]
    selected: tuple[EvidenceCandidate, ...]
    discarded: tuple[dict[str, object], ...]
    generated_at: str
    metrics: dict[str, int]
    request: dict[str, object] = field(default_factory=dict)
    query: ContextQuery = field(default_factory=ContextQuery)
    relationships_followed: tuple[dict[str, object], ...] = ()
    relationships_not_followed: tuple[dict[str, object], ...] = ()
    telemetry: dict[str, object] = field(default_factory=dict)
    conflicts: tuple[dict[str, object], ...] = ()
    candidates: tuple[EvidenceCandidate, ...] = ()
    evaluations: tuple[CandidateEvaluation, ...] = ()
    unresolved_references: tuple[dict[str, object], ...] = ()
    coverage: CoverageReport = field(default_factory=CoverageReport)
    need_resolution: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        data = {
            "schema_version": 2,
            "step_id": self.step_id,
            "request": self.request,
            "query": self.query.to_mapping(),
            "query_plan": self.query.planning.to_mapping() if self.query.planning else {},
            "references_detected": [item.to_mapping() for item in self.query.references],
            "queries": list(self.queries),
            "providers": [item.to_mapping() for item in self.provider_results],
            "candidates": [item.to_mapping() for item in self.candidates],
            "evaluations": [item.to_mapping() for item in self.evaluations],
            "unresolved_references": list(self.unresolved_references),
            "coverage": self.coverage.to_mapping(),
            "selected": [item.to_mapping() for item in self.selected],
            "discarded": list(self.discarded),
            "relationships_followed": list(self.relationships_followed),
            "relationships_not_followed": list(self.relationships_not_followed),
            "metrics": self.metrics,
            "telemetry": self.telemetry,
            "conflicts": list(self.conflicts),
            "generated_at": self.generated_at,
        }
        if self.need_resolution:
            data["need_resolution"] = self.need_resolution
        return data

    def state_event_data(self) -> dict[str, object]:
        """Return canonical state-event data for the resolution."""
        evaluations = {item.candidate_id: item for item in self.evaluations}
        satisfied_requirements: dict[str, list[str]] = {}
        for coverage in self.coverage.requirements:
            for satisfaction in coverage.satisfied_by:
                satisfied_requirements.setdefault(satisfaction.candidate_id, []).append(
                    coverage.requirement_id
                )
        evidence = [
            _candidate_to_evidence(
                item,
                evaluations.get(item.id),
                satisfied_requirements=tuple(
                    sorted(set(satisfied_requirements.get(item.id, ())))
                ),
            ).to_mapping()
            for item in self.selected
        ]
        relevant_files = _unique(
            item.source
            for item in self.selected
            if item.source_type in {"repository_file", "code", "test", "configuration"}
        )
        symbols = _unique(
            observation.value
            for item in self.selected
            for observation in item.observations
            if observation.category == "identifier"
            and observation.subtype == "symbol"
        )
        business_rules = _unique(
            _source_ref(item)
            for item in self.selected
            if _evaluated_knowledge_type(item, evaluations.get(item.id)) == "business_rules"
        )
        relevant_tests = _unique(
            item.source for item in self.selected if item.knowledge_type == "tests"
        )
        relationships = [
            relation.to_mapping() for item in self.selected for relation in item.relationships
        ]
        relationships.extend(self.conflicts)
        relationships.extend(
            {
                "type": "unresolved_reference",
                "target": item.get("source_ref"),
                "provider": item.get("provider"),
                "reason": item.get("reason"),
            }
            for item in self.unresolved_references
        )
        return {
            "step_id": self.step_id,
            "evidence": evidence,
            "relevant_files": relevant_files,
            "symbols": symbols,
            "business_rules": business_rules,
            "relevant_tests": relevant_tests,
            "relationships": relationships,
            "resolution": {
                "queries": list(self.queries),
                "providers": [
                    {
                        "provider": item.provider,
                        "mode": item.mode,
                        "status": item.status,
                        "candidate_count": len(item.candidates),
                        "duration_ms": item.duration_ms,
                    }
                    for item in self.provider_results
                ],
                "selected_count": len(self.selected),
                "discarded_count": len(self.discarded),
                "references_detected": len(self.query.references),
                "unresolved_references": len(self.unresolved_references),
                "relationships_followed": len(self.relationships_followed),
                "conflicts": len(self.conflicts),
                "coverage": self.coverage.to_mapping(),
            },
        }


@dataclass(frozen=True)
class ContextQualityMetrics:
    """Offline quality metrics computed only when benchmark ground truth exists."""

    precision: float
    recall: float
    escape_rate: float
    selected_total: int
    relevant_total: int
    selected_relevant: int
    executor_escaped: int

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping representation."""
        return asdict(self)


def evaluate_context_quality(
    report: ContextResolutionReport,
    *,
    relevant_sources: Iterable[str],
    executor_discovered_sources: Iterable[str] = (),
) -> ContextQualityMetrics:
    """Evaluate a report without pretending the runtime knows benchmark truth."""

    selected = {item.source_identity for item in report.selected}
    relevant = {str(item) for item in relevant_sources}
    executor = {str(item) for item in executor_discovered_sources}
    selected_relevant = selected & relevant
    executor_relevant = executor & relevant
    escaped = executor_relevant - selected
    used_relevant = selected_relevant | executor_relevant
    precision = len(selected_relevant) / len(selected) if selected else 1.0
    recall = len(selected_relevant) / len(relevant) if relevant else 1.0
    escape_rate = len(escaped) / len(used_relevant) if used_relevant else 0.0
    return ContextQualityMetrics(
        precision=precision,
        recall=recall,
        escape_rate=escape_rate,
        selected_total=len(selected),
        relevant_total=len(relevant),
        selected_relevant=len(selected_relevant),
        executor_escaped=len(escaped),
    )


class ContextProvider(Protocol):
    """Protocol implemented by context provider adapters."""
    adapter_id: str

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        """Resolve context for the request."""
        ...


_PROVIDER_ADAPTERS: dict[str, ContextProvider] = {}


def register_context_provider_adapter(adapter: ContextProvider, *, replace: bool = False) -> None:
    """Register a context provider adapter."""
    if not replace and adapter.adapter_id in _PROVIDER_ADAPTERS:
        raise ValueError(f"context provider adapter {adapter.adapter_id!r} already registered")
    _PROVIDER_ADAPTERS[adapter.adapter_id] = adapter


def get_context_provider_adapter(adapter_id: str) -> ContextProvider:
    """Return a registered context provider adapter."""
    _ensure_builtin_adapters()
    try:
        return _PROVIDER_ADAPTERS[adapter_id]
    except KeyError as exc:
        raise ContextResolutionError(f"unknown context provider adapter {adapter_id!r}") from exc


class ContextResolver:
    """Resolve governed context from configured providers."""
    def __init__(
        self,
        *,
        providers: dict[str, ContextProviderDefinition],
        policy: ContextResolutionPolicy,
        knowledge_manifest: RepositoryKnowledgeManifest | None = None,
        query_planning: QueryPlanningPolicy | None = None,
        query_translator: QueryTranslator | None = None,
    ) -> None:
        """Initialize the instance."""
        self.providers = providers
        self.policy = policy
        self.knowledge_manifest = knowledge_manifest
        self.query_planning = query_planning or QueryPlanningPolicy()
        self.query_translator = query_translator
        if self.query_planning.translation.enabled and self.query_translator is None:
            try:
                self.query_translator = create_query_translator(
                    self.query_planning.translation.provider
                )
            except QueryTranslationUnavailableError:
                self.query_translator = None

    def resolve(
        self,
        *,
        demand: Demand,
        step: PlanStep,
        state: CanonicalContextState,
        profile: ContextProfileDefinition,
        workspace: Path,
        revision: str | None,
    ) -> ContextResolutionReport:
        """Compatibility entry point for the original bootstrap contracts."""

        return self._resolve_input(
            BootstrapContextResolutionAdapter.to_input(
                demand=demand,
                step=step,
                state=state,
                profile=profile,
                workspace=workspace,
                revision=revision,
            ),
            compatibility=_ProviderCompatibility(step=step, state=state),
        )

    def resolve_input(
        self, resolution_input: ContextResolutionInput
    ) -> ContextResolutionReport:
        """Resolve governed evidence from a lifecycle-neutral input contract."""

        return self._resolve_input(
            resolution_input,
            compatibility=_ProviderCompatibility(),
        )

    def _resolve_input(
        self,
        resolution_input: ContextResolutionInput,
        *,
        compatibility: _ProviderCompatibility,
    ) -> ContextResolutionReport:
        if (
            resolution_input.query_plans
            or resolution_input.query_planning_inputs
            or resolution_input.persisted_query_plans
            or resolution_input.reusable_evidence
        ):
            return self._resolve_need_input(
                resolution_input,
                compatibility=compatibility,
            )
        return self._resolve_legacy_input(
            resolution_input,
            compatibility=compatibility,
        )

    def _resolve_legacy_input(
        self,
        resolution_input: ContextResolutionInput,
        *,
        compatibility: _ProviderCompatibility,
    ) -> ContextResolutionReport:
        started = time.monotonic()
        demand = resolution_input.demand
        workspace = resolution_input.workspace
        revision = resolution_input.revision
        evidence_requirements = tuple(
            self.evidence_requirement(requirement)
            for requirement in resolution_input.requirements
        )
        repository_hint = _repository_hint(demand.repository, workspace)
        knowledge_manifest = self.knowledge_manifest or load_repository_knowledge(workspace)
        query = _build_context_query_from_inputs(
            demand=demand,
            scope_query_inputs=resolution_input.scope_query_inputs,
            symbols=resolution_input.symbols,
            relevant_files=resolution_input.relevant_files,
            repository=repository_hint,
            limit=self.policy.max_query_terms,
            repository_identity_terms=knowledge_manifest.identity_terms,
            domain_terms=knowledge_manifest.vocabulary.domains,
            aliases=knowledge_manifest.vocabulary.aliases,
            query_planning=self.query_planning,
            query_translator=self.query_translator,
        )
        provider_ids = tuple(
            dict.fromkeys(resolution_input.provider_ids or self.policy.providers)
        )
        if not self.policy.enabled:
            provider_ids = ()
        provider_results: list[ContextProviderResult] = []
        candidates: list[EvidenceCandidate] = []
        reference_failures: dict[str, dict[str, object]] = {}
        for provider_id in provider_ids:
            definition = self.providers.get(provider_id)
            if definition is None:
                raise ContextResolutionError(f"unknown configured context provider {provider_id!r}")
            compatible_references = tuple(
                item for item in query.references if _provider_accepts_reference(definition, item)
            )
            if not definition.enabled:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        metadata={"reason": "disabled"},
                    )
                )
                _record_reference_failures(reference_failures, compatible_references, "disabled")
                continue

            authorized_references: list[ContextReference] = []
            blocked_references: list[ContextReference] = []
            for reference in compatible_references:
                if _repository_allowed(
                    reference.repository,
                    current_repository=repository_hint,
                    policy=self.policy.cross_repository,
                ):
                    authorized_references.append(reference)
                else:
                    blocked_references.append(reference)
            if blocked_references:
                provider_results.append(
                    _blocked_provider_result(
                        definition,
                        mode="reference",
                        reason="cross_repository_not_allowed",
                        references=tuple(blocked_references),
                    )
                )
                _record_reference_failures(
                    reference_failures,
                    blocked_references,
                    "cross_repository_not_allowed",
                )

            if definition.requires_network and not self.policy.allow_network:
                if authorized_references:
                    provider_results.append(
                        _blocked_provider_result(
                            definition,
                            mode="reference",
                            reason="network_not_allowed",
                            references=tuple(authorized_references),
                        )
                    )
                    _record_reference_failures(
                        reference_failures,
                        authorized_references,
                        "network_not_allowed",
                    )
                if definition.supports("discovery"):
                    provider_results.append(
                        _blocked_provider_result(
                            definition,
                            mode="discovery",
                            reason="network_not_allowed",
                        )
                    )
                continue

            adapter = get_context_provider_adapter(definition.adapter)
            direct_reference_resolved = False
            if authorized_references and definition.supports("reference"):
                result = self._invoke_provider(
                    adapter=adapter,
                    definition=definition,
                    request=_provider_request(
                        resolution_input=resolution_input,
                        query=query,
                        max_candidates=self.policy.max_candidates_per_provider,
                        mode="reference",
                        references=tuple(authorized_references),
                        evidence_requirements=evidence_requirements,
                        knowledge_manifest=knowledge_manifest,
                        compatibility=compatibility,
                    ),
                )
                provider_results.append(result)
                candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])
                _record_provider_reference_outcome(
                    reference_failures,
                    tuple(authorized_references),
                    result,
                )
                resolved_by_provider = {item.source_identity for item in result.candidates}
                direct_reference_resolved = not blocked_references and all(
                    item.source_ref in resolved_by_provider for item in authorized_references
                )
            elif authorized_references:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        mode="reference",
                        metadata={"reason": "reference_capability_not_declared"},
                    )
                )
                _record_reference_failures(
                    reference_failures,
                    authorized_references,
                    "reference_capability_not_declared",
                )

            skip_discovery_reason: str | None = None
            if compatible_references:
                if direct_reference_resolved:
                    skip_discovery_reason = "direct_reference_resolved"
                elif not _setting_bool(
                    definition.settings.get("discovery_on_reference_failure", False)
                ):
                    skip_discovery_reason = "direct_reference_unresolved"

            if definition.supports("discovery") and skip_discovery_reason:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        mode="discovery",
                        metadata={
                            "reason": skip_discovery_reason,
                            "references_requested": [
                                item.source_ref for item in compatible_references
                            ],
                            "external_call_performed": False,
                        },
                    )
                )
            elif definition.supports("discovery"):
                discovery_repository = _provider_repository(definition, repository_hint)
                if not _repository_allowed(
                    discovery_repository,
                    current_repository=repository_hint,
                    policy=self.policy.cross_repository,
                ):
                    provider_results.append(
                        _blocked_provider_result(
                            definition,
                            mode="discovery",
                            reason="cross_repository_not_allowed",
                        )
                    )
                else:
                    result = self._invoke_provider(
                        adapter=adapter,
                        definition=definition,
                        request=_provider_request(
                            resolution_input=resolution_input,
                            query=query,
                            max_candidates=self.policy.max_candidates_per_provider,
                            mode="discovery",
                            evidence_requirements=evidence_requirements,
                            knowledge_manifest=knowledge_manifest,
                            compatibility=compatibility,
                        ),
                    )
                    provider_results.append(result)
                    candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])
            else:
                provider_results.append(
                    ContextProviderResult(
                        provider=provider_id,
                        status="skipped",
                        mode="discovery",
                        metadata={"reason": "discovery_capability_not_declared"},
                    )
                )

        preliminary_normalized, _ = self._compose(candidates)
        preliminary_ranked, preliminary_evaluations = self._evaluate_and_rank(
            preliminary_normalized
        )
        preliminary_satisfactions = _build_satisfaction_matrix(
            preliminary_ranked,
            preliminary_evaluations,
            evidence_requirements,
            query=query,
        )
        preliminary_selected, _, _ = self._select(
            preliminary_ranked,
            preliminary_evaluations,
            requirements=evidence_requirements,
            satisfactions=preliminary_satisfactions,
        )
        preliminary_coverage = self._build_coverage(
            requirements=evidence_requirements,
            candidates=preliminary_ranked,
            evaluations=preliminary_evaluations,
            selected=preliminary_selected,
            provider_results=tuple(provider_results),
            satisfactions=preliminary_satisfactions,
        )
        targeted_results: list[ContextProviderResult] = []
        targeted_passes: tuple[dict[str, object], ...] = ()
        if preliminary_coverage.gaps and self.policy.max_targeted_passes:
            targeted_results, targeted_passes = self._targeted_retrieve(
                gaps=preliminary_coverage.gaps,
                query=query,
                resolution_input=resolution_input,
                evidence_requirements=evidence_requirements,
                provider_ids=provider_ids,
                knowledge_manifest=knowledge_manifest,
                initial_candidates=tuple(candidates),
                initial_provider_results=tuple(provider_results),
                compatibility=compatibility,
            )
            provider_results.extend(targeted_results)
            for result in targeted_results:
                candidates.extend(result.candidates[: self.policy.max_candidates_per_provider])

        expanded, expansion_results, followed, not_followed = self._expand_relationships(
            initial=tuple(candidates),
            query=query,
            resolution_input=resolution_input,
            evidence_requirements=evidence_requirements,
            provider_ids=provider_ids,
            repository_hint=repository_hint,
            knowledge_manifest=knowledge_manifest,
            compatibility=compatibility,
        )
        provider_results.extend(expansion_results)
        candidates.extend(expanded)
        normalized, composition_discarded = self._compose(candidates)
        conflicts = _detect_conflicts(normalized)
        ranked, evaluations = self._evaluate_and_rank(normalized)
        satisfactions = _build_satisfaction_matrix(
            ranked,
            evaluations,
            evidence_requirements,
            query=query,
        )
        selected, selection_discarded, evaluations = self._select(
            ranked,
            evaluations,
            requirements=evidence_requirements,
            satisfactions=satisfactions,
        )
        coverage = self._build_coverage(
            requirements=evidence_requirements,
            candidates=ranked,
            evaluations=evaluations,
            selected=selected,
            provider_results=tuple(provider_results),
            targeted_passes=targeted_passes,
            satisfactions=satisfactions,
        )
        discarded = (*composition_discarded, *selection_discarded)
        resolved_references = {
            item.source_identity
            for item in candidates
            if item.exact_reference and item.relationship_depth == 0
        }
        unresolved_references = _unresolved_references(
            query.references,
            resolved=resolved_references,
            failures=reference_failures,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        return ContextResolutionReport(
            step_id=resolution_input.request_ref,
            queries=query.terms,
            provider_results=tuple(provider_results),
            selected=selected,
            discarded=tuple(discarded),
            generated_at=_utc_now(),
            metrics={
                "provider_count": len(provider_results),
                "provider_executed_count": sum(
                    item.status not in {"skipped", "blocked"} for item in provider_results
                ),
                "provider_skipped_count": sum(
                    item.status == "skipped" for item in provider_results
                ),
                "provider_blocked_count": sum(
                    item.status == "blocked" for item in provider_results
                ),
                "candidate_count": len(candidates),
                "normalized_candidate_count": len(normalized),
                "selected_count": len(selected),
                "discarded_count": len(discarded),
                "reference_count": len(query.references),
                "direct_reference_count": len(query.references),
                "resolved_reference_count": len(query.references) - len(unresolved_references),
                "unresolved_reference_count": len(unresolved_references),
                "relationship_expansion_count": len(followed),
                "relationship_not_followed_count": len(not_followed),
                "resolution_depth_reached": max(
                    (int(str(item.get("depth", 0))) for item in followed),
                    default=0,
                ),
                "conflict_count": len(conflicts),
                "selected_content_chars": sum(len(item.content) for item in selected),
                "duration_ms": duration_ms,
            },
            request={
                "demand_id": demand.id,
                "goal": demand.goal,
                "repository": demand.repository,
                "repository_hint": repository_hint,
                "step_id": resolution_input.request_ref,
                "revision": revision,
            },
            query=query,
            relationships_followed=followed,
            relationships_not_followed=not_followed,
            telemetry={
                "query_signals": [item.to_mapping() for item in query.signals],
                "query_translation": (
                    query.planning.translation.to_mapping() if query.planning else {}
                ),
                "candidate_count_by_provider": _count_by(candidates, lambda item: item.provider),
                "selected_count_by_provider": _count_by(selected, lambda item: item.provider),
                "provider_latency_ms": {
                    f"{item.provider}:{item.mode or 'none'}:{index}": item.duration_ms
                    for index, item in enumerate(provider_results)
                },
                "knowledge_search_calls": [
                    {
                        "provider": item.provider,
                        "mode": item.mode,
                        "backend": item.metadata.get("search_backend"),
                        "status": item.metadata.get("backend_status", item.status),
                        "candidate_count": item.metadata.get(
                            "backend_candidates", len(item.candidates)
                        ),
                        "output_truncated": item.metadata.get("output_truncated", False),
                        "duration_ms": item.metadata.get(
                            "backend_duration_ms", item.duration_ms
                        ),
                    }
                    for item in provider_results
                    if item.metadata.get("search_backend")
                ],
                "context_tokens_by_source_type": _sum_by(
                    selected,
                    key=lambda item: item.source_type,
                    value=lambda item: max(1, len(item.content) // 4),
                ),
            },
            conflicts=conflicts,
            candidates=normalized,
            evaluations=evaluations,
            unresolved_references=unresolved_references,
            coverage=coverage,
        )

    def _resolve_need_input(
        self,
        resolution_input: ContextResolutionInput,
        *,
        compatibility: _ProviderCompatibility,
    ) -> ContextResolutionReport:
        """Resolve pre-derived Needs incrementally without consulting whole-Demand text."""

        started = time.monotonic()
        requirements = tuple(
            self.evidence_requirement(item) for item in resolution_input.requirements
        )
        if not requirements:
            raise ContextResolutionError(
                "Need-driven context resolution requires at least one "
                "ContextResolutionRequirement"
            )
        requirement_by_id = {item.id: item for item in requirements}
        input_requirement_by_id = {
            item.id: item for item in resolution_input.requirements
        }
        if len(requirement_by_id) != len(requirements):
            raise ContextResolutionError("ContextResolutionRequirement ids must be unique")
        planning_input_by_need = {
            item.context_need_ref: item
            for item in resolution_input.query_planning_inputs
        }
        if len(planning_input_by_need) != len(
            resolution_input.query_planning_inputs
        ):
            raise ContextResolutionError(
                "QueryPlanningInput context_need_ref values must be unique"
            )
        unknown_planning_needs = sorted(
            set(planning_input_by_need) - set(requirement_by_id)
        )
        if unknown_planning_needs:
            raise ContextResolutionError(
                "QueryPlanningInput references unknown requirements: "
                + ", ".join(unknown_planning_needs)
            )
        for need_id, planning_input in planning_input_by_need.items():
            owned_semantics = input_requirement_by_id[need_id].need_semantics
            if owned_semantics is not None and (
                planning_input.need_semantics != owned_semantics
            ):
                raise ContextResolutionError(
                    "QueryPlanningInput cannot replace lifecycle-owned Need semantics"
                )
        diagnostic_plan_by_need = {
            item.context_need_ref: item for item in resolution_input.query_plans
        }
        if len(diagnostic_plan_by_need) != len(resolution_input.query_plans):
            raise ContextResolutionError("ContextQueryPlan context_need_ref values must be unique")
        persisted_plan_by_need: dict[str, _PersistedContextQueryPlanProof] = {}
        durability_failures: dict[str, str] = {}
        if resolution_input.persisted_query_plans:
            from agentsorch.context.query.durability import (
                PersistedContextQueryPlan,
                replay_context_query_plan,
            )

            for persisted in resolution_input.persisted_query_plans:
                if not isinstance(persisted, PersistedContextQueryPlan):
                    raise ContextResolutionError(
                        "persisted_query_plans must contain PersistedContextQueryPlan"
                    )
                if (
                    not persisted.eligible_for_downstream
                    or content_checksum(persisted.plan.to_mapping())
                    != persisted.plan_digest
                ):
                    raise ContextResolutionError(
                        "PersistedContextQueryPlan downstream proof is invalid"
                    )
                need_id = persisted.plan.context_need_ref
                if need_id in persisted_plan_by_need or need_id in durability_failures:
                    raise ContextResolutionError(
                        "PersistedContextQueryPlan context_need_ref values must be unique"
                    )
                raw_plan = diagnostic_plan_by_need.get(need_id)
                if raw_plan is not None and raw_plan != persisted.plan:
                    raise ContextResolutionError(
                        "raw and persisted ContextQueryPlan values must match"
                    )
                diagnostic_plan_by_need[need_id] = persisted.plan
                if (
                    resolution_input.query_plan_audit_store is None
                    or not resolution_input.query_plan_run_id.strip()
                ):
                    durability_failures[need_id] = "durability_verifier_unavailable"
                    continue
                try:
                    replayed = replay_context_query_plan(
                        audit_store=resolution_input.query_plan_audit_store,
                        run_id=resolution_input.query_plan_run_id,
                        plan_ref=persisted.plan_ref,
                    )
                except (KeyError, OSError, TypeError, ValueError) as exc:
                    durability_failures[need_id] = type(exc).__name__
                    continue
                if replayed != persisted:
                    durability_failures[need_id] = "committed_record_mismatch"
                    continue
                persisted_plan_by_need[need_id] = persisted
        unknown_plan_needs = sorted(set(diagnostic_plan_by_need) - set(requirement_by_id))
        if unknown_plan_needs:
            raise ContextResolutionError(
                "ContextQueryPlan references unknown requirements: "
                + ", ".join(unknown_plan_needs)
            )

        provider_ids = tuple(
            _unique(resolution_input.provider_ids or self.policy.providers)
        )
        if not self.policy.enabled:
            provider_ids = ()
        for provider_id in provider_ids:
            if provider_id not in self.providers:
                raise ContextResolutionError(
                    f"unknown configured context provider {provider_id!r}"
                )
        budget = _ResolutionBudget(
            provider_ids=provider_ids,
            max_candidates_per_provider=self.policy.max_candidates_per_provider,
            max_candidates=self.policy.max_candidates,
            max_evidence=self.policy.max_evidence,
            max_targeted_passes=self.policy.max_targeted_passes,
            relationship_max_nodes=self.policy.relationship_max_nodes,
            initial_need_count=len(requirements),
            request_wide_targeted_rounds=resolution_input.follow_up_policy.enabled,
        )
        allocator = _NeedBudgetAllocator(
            budget=budget,
            max_targeted_passes=self.policy.max_targeted_passes,
            follow_up_enabled=resolution_input.follow_up_policy.enabled,
        )
        follow_up_policy = resolution_input.follow_up_policy
        follow_up_budget = _FollowUpBudget(
            max_passes=self.policy.max_targeted_passes,
            max_observed_signals_per_pass=(
                follow_up_policy.max_observed_signals_per_pass
            ),
            max_planning_signals=min(
                follow_up_policy.max_planning_signals,
                self.policy.max_query_terms,
            ),
            max_inference_attempts=follow_up_policy.max_inference_attempts,
        )
        configured_repository = resolution_input.demand.repository
        repository_hint = (
            configured_repository.removesuffix(".git")
            if configured_repository
            and configured_repository != "current"
            and "/" in configured_repository
            else None
        )
        knowledge_manifest = self.knowledge_manifest

        def retrieval_context() -> tuple[str | None, RepositoryKnowledgeManifest]:
            nonlocal repository_hint, knowledge_manifest
            if repository_hint is None:
                repository_hint = _repository_hint(
                    resolution_input.demand.repository,
                    resolution_input.workspace,
                )
            if knowledge_manifest is None:
                knowledge_manifest = load_repository_knowledge(
                    resolution_input.workspace
                )
            return repository_hint, knowledge_manifest

        plan_by_need = {
            need_id: persisted.plan
            for need_id, persisted in persisted_plan_by_need.items()
        }
        # Keep the durable initial plan so staged-capacity reclaim can continue
        # broad discovery without accidentally replaying a targeted P6 query.
        initial_plan_by_need = dict(plan_by_need)
        query = _merge_need_queries(tuple(plan_by_need.values()))
        provider_results: list[ContextProviderResult] = []
        candidates: list[EvidenceCandidate] = []
        candidate_retrieval_need_refs: dict[_CandidateCompositionKey, set[str]] = {}
        candidate_causal_need_refs: dict[_CandidateCompositionKey, set[str]] = {}
        candidate_grounding_refs: dict[
            _CandidateCompositionKey, dict[str, tuple[str, ...]]
        ] = {}
        reference_failures: dict[str, dict[str, dict[str, object]]] = {
            item.id: {} for item in requirements
        }
        targeted_audit: list[dict[str, object]] = []
        skipped_need_reasons: dict[str, str] = {}
        scheduling_audit: list[dict[str, object]] = []
        initial_opportunity_completed: set[str] = set()
        relationship_opportunity_completed: set[str] = set()
        relationship_navigation_completed = False
        relationship_followed_audit: list[dict[str, object]] = []
        relationship_not_followed_audit: list[dict[str, object]] = []
        relationship_attempted_by_need: dict[str, set[tuple[str, ...]]] = {
            item.id: set() for item in requirements
        }

        reusable = budget.admit_reusable(resolution_input.reusable_evidence)
        candidates.extend(reusable)
        all_reusable_by_id = {
            item.id: item for item in resolution_input.reusable_evidence
        }
        if len(all_reusable_by_id) != len(resolution_input.reusable_evidence):
            raise ContextResolutionError("reusable EvidenceCandidate ids must be unique")
        reusable_by_id = {item.id: item for item in reusable}
        association_pairs: set[tuple[str, str]] = set()
        for association in resolution_input.reusable_evidence_associations:
            if association.context_need_ref not in requirement_by_id:
                raise ContextResolutionError(
                    "reusable evidence association references unknown requirement "
                    f"{association.context_need_ref!r}"
                )
            if association.candidate_id not in all_reusable_by_id:
                raise ContextResolutionError(
                    "reusable evidence association references unknown candidate "
                    f"{association.candidate_id!r}"
                )
            pair = (association.candidate_id, association.context_need_ref)
            if pair in association_pairs:
                raise ContextResolutionError("reusable evidence associations must be unique")
            association_pairs.add(pair)
            candidate = reusable_by_id.get(association.candidate_id)
            if candidate is None:
                continue
            key = _candidate_composition_key(candidate)
            candidate_causal_need_refs.setdefault(key, set()).add(
                association.context_need_ref
            )
            if association.grounding_evidence_refs:
                candidate_grounding_refs.setdefault(key, {})[
                    association.context_need_ref
                ] = association.grounding_evidence_refs

        def snapshot() -> tuple[
            tuple[EvidenceCandidate, ...],
            tuple[CandidateEvaluation, ...],
            RequirementSatisfactionMatrix,
            tuple[EvidenceCandidate, ...],
            CoverageReport,
            tuple[dict[str, object], ...],
        ]:
            normalized, composition_discarded = self._compose(candidates)
            ranked, evaluations = self._evaluate_and_rank(normalized)
            satisfactions = _build_satisfaction_matrix(
                ranked,
                evaluations,
                requirements,
                query_plans=plan_by_need,
                candidate_retrieval_need_refs=candidate_retrieval_need_refs,
                candidate_causal_need_refs=candidate_causal_need_refs,
                candidate_grounding_refs=candidate_grounding_refs,
                native_need_evaluation=True,
            )
            selected, selection_discarded, evaluations = self._select(
                ranked,
                evaluations,
                requirements=requirements,
                satisfactions=satisfactions,
            )
            coverage = self._build_coverage(
                requirements=requirements,
                candidates=ranked,
                evaluations=evaluations,
                selected=selected,
                provider_results=tuple(provider_results),
                satisfactions=satisfactions,
                targeted_passes=tuple(targeted_audit),
            )
            return (
                ranked,
                evaluations,
                satisfactions,
                selected,
                coverage,
                (*composition_discarded, *selection_discarded),
            )

        (
            ranked,
            evaluations,
            satisfactions,
            selected,
            coverage,
            discarded,
        ) = snapshot()
        satisfied_before = [
            item.requirement_id for item in coverage.requirements if item.missing == 0
        ]
        sent_to_retrieval: list[str] = []
        ordered_gaps = tuple(
            sorted(
                (requirement_by_id[item.requirement_id] for item in coverage.gaps),
                key=lambda item: (-item.priority, item.id),
            )
        )
        required_gaps = tuple(item for item in ordered_gaps if item.required)
        optional_gaps = tuple(item for item in ordered_gaps if not item.required)
        if follow_up_policy.enabled:
            scheduled_phases = (
                *(("initial_required", item.id) for item in required_gaps),
                *(("initial_optional", item.id) for item in optional_gaps),
                *(
                    (f"follow_up_round_{round_index}", item.id)
                    for round_index in range(
                        1, self.policy.max_targeted_passes + 1
                    )
                    for item in (*required_gaps, *optional_gaps)
                ),
            )
        else:
            scheduled_phases = (
                *(("initial_required", item.id) for item in required_gaps),
                *(("follow_up", item.id) for item in required_gaps),
                *(("initial_optional", item.id) for item in optional_gaps),
                *(("follow_up", item.id) for item in optional_gaps),
            )

        def eligible_for_initial(
            candidate_requirement: EvidenceRequirement,
            provider_id: str,
        ) -> bool:
            definition = self.providers[provider_id]
            if not definition.enabled:
                return False
            if definition.requires_network and not self.policy.allow_network:
                return False
            if not _provider_supports_requirement(definition, candidate_requirement):
                return False
            candidate_plan = plan_by_need.get(candidate_requirement.id)
            return definition.supports("discovery") or bool(
                candidate_plan
                and any(
                    _provider_accepts_reference(definition, reference)
                    for reference in candidate_plan.query.references
                )
            )

        def waiting_initial_requirements(
            current: EvidenceRequirement,
            *,
            provider_id: str | None = None,
        ) -> tuple[EvidenceRequirement, ...]:
            pool = required_gaps if current.required else optional_gaps
            waiting = tuple(
                item
                for item in pool
                if item.id not in initial_opportunity_completed
                and item.id in plan_by_need
                and _coverage_has_gap(coverage, item.id)
                and (
                    eligible_for_initial(item, provider_id)
                    if provider_id is not None
                    else any(
                        eligible_for_initial(item, candidate_provider_id)
                        for candidate_provider_id in provider_ids
                    )
                )
            )
            if current not in waiting:
                return (current, *waiting)
            return waiting

        def eligible_for_follow_up(
            candidate_requirement: EvidenceRequirement,
            provider_id: str,
        ) -> bool:
            definition = self.providers[provider_id]
            return (
                definition.enabled
                and definition.supports("targeted")
                and _provider_supports_requirement(
                    definition, candidate_requirement
                )
                and (
                    not definition.requires_network
                    or self.policy.allow_network
                )
            )

        def waiting_follow_up_requirements(
            current: EvidenceRequirement,
            *,
            round_index: int,
            provider_id: str | None = None,
        ) -> tuple[EvidenceRequirement, ...]:
            attempted = set(
                follow_up_budget.round_need_attempts.get(round_index, [])
            ) - {current.id}
            waiting = tuple(
                item
                for item in (*required_gaps, *optional_gaps)
                if item.id not in attempted
                and item.id in plan_by_need
                and _coverage_has_gap(coverage, item.id)
                and (
                    eligible_for_follow_up(item, provider_id)
                    if provider_id is not None
                    else any(
                        eligible_for_follow_up(item, candidate_provider_id)
                        for candidate_provider_id in provider_ids
                    )
                )
            )
            if current not in waiting:
                return (current, *waiting)
            return waiting

        def future_candidate_phases(
            *,
            after_round: int,
            provider_id: str | None = None,
        ) -> tuple[_FutureCandidatePhase, ...]:
            if (
                not follow_up_policy.enabled
                or resolution_input.follow_up_planner is None
                or follow_up_budget.remaining_planning_signals == 0
            ):
                return ()
            phases: list[_FutureCandidatePhase] = []
            for future_round in range(
                after_round + 1,
                self.policy.max_targeted_passes + 1,
            ):
                if follow_up_budget.remaining_observations(future_round) == 0:
                    continue
                attempted = set(
                    follow_up_budget.round_need_attempts.get(future_round, [])
                )
                eligible = tuple(
                    item
                    for item in (*required_gaps, *optional_gaps)
                    if item.id not in attempted
                    and item.id in plan_by_need
                    and item.id in planning_input_by_need
                    and item.id in persisted_plan_by_need
                    and _coverage_has_gap(coverage, item.id)
                    and (
                        eligible_for_follow_up(item, provider_id)
                        if provider_id is not None
                        else any(
                            eligible_for_follow_up(item, candidate_provider_id)
                            for candidate_provider_id in provider_ids
                        )
                    )
                )
                if eligible:
                    phases.append((f"targeted_round_{future_round}", eligible))
            return tuple(phases)

        def retrieval_exhaustion_reason(
            provider_id: str,
            lease: _ResolutionBudgetLease,
        ) -> str:
            candidate_reason = budget.candidate_exhaustion_reason(provider_id)
            if candidate_reason is not None:
                return candidate_reason
            if lease.allowed_max_candidates == 0:
                return "allocation_opportunity_exhausted"
            return "provider_call_budget_exhausted"

        for resolution_phase, requirement_id in scheduled_phases:
            if not _coverage_has_gap(coverage, requirement_id):
                continue
            requirement = requirement_by_id[requirement_id]
            plan = plan_by_need.get(requirement.id)
            if plan is None:
                if requirement.id in durability_failures:
                    skipped_need_reasons[requirement.id] = (
                        "query_plan_durability_unverified"
                    )
                elif requirement.id in diagnostic_plan_by_need:
                    skipped_need_reasons[requirement.id] = "query_plan_not_persisted"
                else:
                    skipped_need_reasons[requirement.id] = "query_plan_unavailable"
                if resolution_phase.startswith("initial_"):
                    initial_opportunity_completed.add(requirement.id)
                continue
            repository_hint, active_manifest = retrieval_context()
            if resolution_phase.startswith("initial_"):
                sent_to_retrieval.append(requirement.id)
            need_query = plan.query
            need_failures = reference_failures[requirement.id]

            initial_provider_ids = (
                provider_ids if resolution_phase.startswith("initial_") else ()
            )
            for provider_id in initial_provider_ids:
                if not _coverage_has_gap(coverage, requirement.id):
                    break
                definition = self.providers[provider_id]
                compatible_references = tuple(
                    item
                    for item in need_query.references
                    if _provider_accepts_reference(definition, item)
                )
                if not definition.enabled:
                    provider_results.append(
                        _need_provider_result(
                            provider_id,
                            requirement.id,
                            status="skipped",
                            reason="disabled",
                        )
                    )
                    _record_reference_failures(
                        need_failures, compatible_references, "disabled"
                    )
                    continue

                authorized_references: list[ContextReference] = []
                blocked_references: list[ContextReference] = []
                for reference in compatible_references:
                    if _repository_allowed(
                        reference.repository,
                        current_repository=repository_hint,
                        policy=self.policy.cross_repository,
                    ):
                        authorized_references.append(reference)
                    else:
                        blocked_references.append(reference)
                if blocked_references:
                    blocked = _blocked_provider_result(
                        definition,
                        mode="reference",
                        reason="cross_repository_not_allowed",
                        references=tuple(blocked_references),
                    )
                    provider_results.append(
                        _with_need_metadata(blocked, requirement.id)
                    )
                    _record_reference_failures(
                        need_failures,
                        blocked_references,
                        "cross_repository_not_allowed",
                    )

                if definition.requires_network and not self.policy.allow_network:
                    if authorized_references:
                        blocked = _blocked_provider_result(
                            definition,
                            mode="reference",
                            reason="network_not_allowed",
                            references=tuple(authorized_references),
                        )
                        provider_results.append(
                            _with_need_metadata(blocked, requirement.id)
                        )
                        _record_reference_failures(
                            need_failures,
                            authorized_references,
                            "network_not_allowed",
                        )
                    if definition.supports("discovery"):
                        provider_results.append(
                            _need_provider_result(
                                provider_id,
                                requirement.id,
                                status="blocked",
                                reason="network_not_allowed",
                                mode="discovery",
                            )
                        )
                    continue

                adapter = get_context_provider_adapter(definition.adapter)
                direct_reference_resolved = False
                if authorized_references and definition.supports("reference"):
                    lease = allocator.initial_opportunity(
                        requirement=requirement,
                        provider_id=provider_id,
                        phase=resolution_phase,
                        provider_waiting=waiting_initial_requirements(
                            requirement, provider_id=provider_id
                        ),
                        request_waiting=waiting_initial_requirements(requirement),
                    )
                    result = self._invoke_need_provider(
                        adapter=adapter,
                        definition=definition,
                        request=_provider_request(
                            resolution_input=resolution_input,
                            query=need_query,
                            max_candidates=lease.remaining,
                            mode="reference",
                            references=tuple(authorized_references),
                            evidence_requirements=(requirement,),
                            knowledge_manifest=active_manifest,
                            compatibility=compatibility,
                        ),
                        need_id=requirement.id,
                        budget=budget,
                        lease=lease,
                    )
                    allocator.release(lease)
                    if result is None:
                        exhaustion_reason = retrieval_exhaustion_reason(
                            provider_id, lease
                        )
                        provider_results.append(
                            _need_provider_result(
                                provider_id,
                                requirement.id,
                                status="skipped",
                                reason=exhaustion_reason,
                                mode="reference",
                            )
                        )
                        _record_reference_failures(
                            need_failures,
                            authorized_references,
                            exhaustion_reason,
                        )
                    else:
                        provider_results.append(result)
                        candidates.extend(result.candidates)
                        _associate_candidates(
                            candidate_retrieval_need_refs,
                            result.candidates,
                            requirement.id,
                        )
                        _associate_candidates(
                            candidate_causal_need_refs,
                            result.candidates,
                            requirement.id,
                        )
                        _record_provider_reference_outcome(
                            need_failures,
                            tuple(authorized_references),
                            result,
                        )
                        resolved_by_provider = {
                            item.source_identity for item in result.candidates
                        }
                        direct_reference_resolved = not blocked_references and all(
                            item.source_ref in resolved_by_provider
                            for item in authorized_references
                        )
                        (
                            ranked,
                            evaluations,
                            satisfactions,
                            selected,
                            coverage,
                            discarded,
                        ) = snapshot()
                elif authorized_references:
                    provider_results.append(
                        _need_provider_result(
                            provider_id,
                            requirement.id,
                            status="skipped",
                            reason="reference_capability_not_declared",
                            mode="reference",
                        )
                    )
                    _record_reference_failures(
                        need_failures,
                        authorized_references,
                        "reference_capability_not_declared",
                    )

                skip_discovery_reason: str | None = None
                if compatible_references:
                    if direct_reference_resolved:
                        skip_discovery_reason = "direct_reference_resolved"
                    elif not _setting_bool(
                        definition.settings.get(
                            "discovery_on_reference_failure", False
                        )
                    ):
                        skip_discovery_reason = "direct_reference_unresolved"
                if not _provider_supports_requirement(definition, requirement):
                    skip_discovery_reason = skip_discovery_reason or "provider_not_capable"

                if skip_discovery_reason:
                    provider_results.append(
                        _need_provider_result(
                            provider_id,
                            requirement.id,
                            status="skipped",
                            reason=skip_discovery_reason,
                            mode="discovery",
                        )
                    )
                    continue
                discovery_repository = _provider_repository(definition, repository_hint)
                if not _repository_allowed(
                    discovery_repository,
                    current_repository=repository_hint,
                    policy=self.policy.cross_repository,
                ):
                    provider_results.append(
                        _with_need_metadata(
                            _blocked_provider_result(
                                definition,
                                mode="discovery",
                                reason="cross_repository_not_allowed",
                            ),
                            requirement.id,
                        )
                    )
                    continue
                lease = allocator.initial_opportunity(
                    requirement=requirement,
                    provider_id=provider_id,
                    phase=resolution_phase,
                    provider_waiting=waiting_initial_requirements(
                        requirement, provider_id=provider_id
                    ),
                    request_waiting=waiting_initial_requirements(requirement),
                )
                result = self._invoke_need_provider(
                    adapter=adapter,
                    definition=definition,
                    request=_provider_request(
                        resolution_input=resolution_input,
                        query=need_query,
                        max_candidates=lease.remaining,
                        mode="discovery",
                        required_knowledge_types=(requirement.knowledge_type,),
                        evidence_requirements=(requirement,),
                        knowledge_manifest=active_manifest,
                        compatibility=compatibility,
                    ),
                    need_id=requirement.id,
                    budget=budget,
                    lease=lease,
                )
                allocator.release(lease)
                if result is None:
                    exhaustion_reason = retrieval_exhaustion_reason(provider_id, lease)
                    provider_results.append(
                        _need_provider_result(
                            provider_id,
                            requirement.id,
                            status="skipped",
                            reason=exhaustion_reason,
                            mode="discovery",
                        )
                    )
                    skipped_need_reasons[requirement.id] = exhaustion_reason
                    continue
                provider_results.append(result)
                candidates.extend(result.candidates)
                _associate_candidates(
                    candidate_retrieval_need_refs, result.candidates, requirement.id
                )
                _associate_candidates(
                    candidate_causal_need_refs, result.candidates, requirement.id
                )
                (
                    ranked,
                    evaluations,
                    satisfactions,
                    selected,
                    coverage,
                    discarded,
                ) = snapshot()

            if resolution_phase.startswith("initial_"):
                initial_opportunity_completed.add(requirement.id)
                scheduling_audit.append(
                    {
                        "phase": resolution_phase,
                        "need": requirement.id,
                        "required_waiting_before": [
                            item.id
                            for item in required_gaps
                            if item.id not in initial_opportunity_completed
                            or item.id == requirement.id
                        ],
                        "initial_opportunity_completed": sorted(
                            initial_opportunity_completed
                        ),
                        "status": "completed",
                    }
                )
                continue

            if (
                not relationship_navigation_completed
                and follow_up_policy.enabled
                and coverage.gaps
                and candidates
            ):
                relationship_navigation_completed = True
                navigation_requirements = tuple(
                    sorted(
                        (
                            requirement_by_id[item.requirement_id]
                            for item in coverage.gaps
                            if item.requirement_id in plan_by_need
                        ),
                        key=lambda item: (-item.priority, item.id),
                    )
                )
                for navigation_requirement in navigation_requirements:
                    if not _coverage_has_gap(
                        coverage, navigation_requirement.id
                    ):
                        relationship_opportunity_completed.add(
                            navigation_requirement.id
                        )
                        continue
                    navigation_plan = plan_by_need[navigation_requirement.id]
                    roots = tuple(
                        item
                        for item in candidates
                        if navigation_requirement.id
                        in candidate_causal_need_refs.get(
                            _candidate_composition_key(item), set()
                        )
                    )
                    if not roots:
                        relationship_opportunity_completed.add(
                            navigation_requirement.id
                        )
                        continue
                    current_navigation_waiting = tuple(
                        item
                        for item in navigation_requirements
                        if item.id not in relationship_opportunity_completed
                        and _coverage_has_gap(coverage, item.id)
                    )
                    for navigation_provider_id in provider_ids:
                        definition = self.providers[navigation_provider_id]
                        if (
                            not definition.enabled
                            or not (
                                definition.supports("repository_source")
                                or definition.supports("reference")
                            )
                            or (
                                definition.requires_network
                                and not self.policy.allow_network
                            )
                        ):
                            continue
                        lease = allocator.relationship_opportunity(
                            requirement=navigation_requirement,
                            provider_id=navigation_provider_id,
                            provider_waiting=current_navigation_waiting,
                            request_waiting=current_navigation_waiting,
                            provider_future_phases=future_candidate_phases(
                                after_round=0,
                                provider_id=navigation_provider_id,
                            ),
                            request_future_phases=future_candidate_phases(
                                after_round=0,
                            ),
                        )
                        if (
                            lease.remaining == 0
                            or lease.remaining_calls == 0
                        ):
                            allocator.release(lease)
                            continue

                        def snapshot_after_relationship_opportunity(
                            newly_expanded: tuple[EvidenceCandidate, ...],
                            opportunity_result: ContextProviderResult,
                            need_id: str = navigation_requirement.id,
                        ) -> bool:
                            nonlocal ranked, evaluations, satisfactions
                            nonlocal selected, coverage, discarded
                            provider_results.append(opportunity_result)
                            candidates.extend(newly_expanded)
                            (
                                ranked,
                                evaluations,
                                satisfactions,
                                selected,
                                coverage,
                                discarded,
                            ) = snapshot()
                            return not _coverage_has_gap(
                                coverage, need_id
                            )

                        (
                            expanded,
                            _expansion_results,
                            early_followed,
                            early_not_followed,
                        ) = self._expand_relationships(
                            initial=roots,
                            query=navigation_plan.query,
                            resolution_input=resolution_input,
                            evidence_requirements=(navigation_requirement,),
                            provider_ids=(navigation_provider_id,),
                            repository_hint=repository_hint,
                            knowledge_manifest=active_manifest,
                            compatibility=compatibility,
                            budget=budget,
                            candidate_causal_need_refs=candidate_causal_need_refs,
                            lease=lease,
                            on_opportunity=snapshot_after_relationship_opportunity,
                            attempted_opportunities=relationship_attempted_by_need[
                                navigation_requirement.id
                            ],
                        )
                        allocator.release(lease)
                        # The bounded callback commits each result/candidate batch
                        # before its incremental coverage snapshot. The returned
                        # collections remain the audit summary and must not be
                        # appended a second time here.
                        relationship_followed_audit.extend(early_followed)
                        relationship_not_followed_audit.extend(
                            early_not_followed
                        )
                        scheduling_audit.append(
                            {
                                "phase": "relationship_navigation",
                                "need": navigation_requirement.id,
                                "provider": navigation_provider_id,
                                "candidate_count": len(expanded),
                                "provider_calls": lease.actual_calls,
                                "hard_request_remaining": (
                                    budget.request_candidates_remaining
                                ),
                                "hard_provider_remaining": (
                                    budget.provider_candidates_remaining(
                                        navigation_provider_id
                                    )
                                ),
                                "status": "completed",
                            }
                        )
                        if expanded:
                            break
                    relationship_opportunity_completed.add(
                        navigation_requirement.id
                    )

            if _coverage_has_gap(coverage, requirement.id):
                scheduling_audit.append(
                    {
                        "phase": "follow_up",
                        "round": (
                            int(resolution_phase.rsplit("_", 1)[1])
                            if resolution_phase.startswith("follow_up_round_")
                            else None
                        ),
                        "need": requirement.id,
                        "required": requirement.required,
                        "unresolved_missing": _coverage_missing(
                            coverage, requirement.id
                        ),
                        "all_required_initial_completed": all(
                            item.id in initial_opportunity_completed
                            for item in required_gaps
                        ),
                    }
                )
                ordered_targeted = sorted(
                    provider_ids,
                    key=lambda item: (
                        "structured" not in self.providers[item].capabilities,
                        item,
                    ),
                )
                if follow_up_policy.enabled:
                    refinement_round = int(resolution_phase.rsplit("_", 1)[1])
                    follow_up_budget.record_need_attempt(
                        round_index=refinement_round,
                        need_id=requirement.id,
                    )
                    current_planning_input = planning_input_by_need.get(requirement.id)
                    planner = resolution_input.follow_up_planner
                    if current_planning_input is None:
                        skipped_need_reasons[requirement.id] = (
                            "planning_input_unavailable"
                        )
                    elif planner is None:
                        skipped_need_reasons[requirement.id] = "planner_unavailable"
                    else:
                        current_persisted = persisted_plan_by_need[requirement.id]
                        while _coverage_has_gap(coverage, requirement.id):
                            if follow_up_budget.remaining_planning_signals == 0:
                                skipped_need_reasons[requirement.id] = (
                                    "planning_signal_budget_exhausted"
                                )
                                break
                            if (
                                follow_up_budget.remaining_observations(
                                    refinement_round
                                )
                                == 0
                            ):
                                skipped_need_reasons[requirement.id] = (
                                    "observed_signal_budget_exhausted"
                                )
                                break
                            remaining_observations = (
                                follow_up_budget.remaining_observations(
                                    refinement_round
                                )
                            )
                            waiting_observation_needs = (
                                waiting_follow_up_requirements(
                                    requirement,
                                    round_index=refinement_round,
                                )
                            )
                            observation_share = max(
                                1,
                                remaining_observations
                                // max(1, len(waiting_observation_needs)),
                            )
                            observed_limit = min(
                                remaining_observations,
                                observation_share,
                                follow_up_budget.remaining_planning_signals,
                            )
                            next_input, observed_refs = _follow_up_planning_input(
                                prior_input=current_planning_input,
                                prior_plan=plan,
                                candidates=tuple(candidates),
                                causal_need_refs=candidate_causal_need_refs,
                                need_id=requirement.id,
                                evidence_pass_index=current_planning_input.pass_index,
                                limit=observed_limit,
                            )
                            if next_input is None:
                                skipped_need_reasons[requirement.id] = (
                                    "no_new_grounded_observations"
                                )
                                break
                            newly_observed = len(next_input.observed_signals) - len(
                                current_planning_input.observed_signals
                            )
                            follow_up_budget.record_observations(
                                round_index=refinement_round,
                                count=newly_observed,
                            )
                            pass_index = next_input.pass_index
                            try:
                                planning_outcome = planner.plan_follow_up(
                                    planning_input=next_input,
                                    prior_plan=plan,
                                    selection=follow_up_policy.strategy,
                                    max_new_signals=(
                                        follow_up_budget.remaining_planning_signals
                                    ),
                                    inference_allowed=follow_up_budget.inference_allowed,
                                )
                            except (OSError, TypeError, ValueError) as exc:
                                skipped_need_reasons[requirement.id] = (
                                    "plan_persistence_failed"
                                    if isinstance(exc, OSError)
                                    else "planning_failed"
                                )
                                targeted_audit.append(
                                    {
                                        "pass": pass_index,
                                        "need": requirement.id,
                                        "input_plan_ref": current_persisted.plan_ref,
                                        "observed_evidence_refs": list(observed_refs),
                                        "strategy": follow_up_policy.strategy.selected,
                                        "fallback_status": "not_used",
                                        "provider": None,
                                        "gap_before": _coverage_missing(
                                            coverage, requirement.id
                                        ),
                                        "gap_after": _coverage_missing(
                                            coverage, requirement.id
                                        ),
                                        "stop_reason": skipped_need_reasons[
                                            requirement.id
                                        ],
                                    }
                                )
                                break
                            if planning_outcome.inference_attempted:
                                follow_up_budget.inference_attempts_used += 1
                            if planning_outcome.persisted_plan is None:
                                reason = planning_outcome.reason
                                skipped_need_reasons[requirement.id] = reason
                                targeted_audit.append(
                                    {
                                        "pass": pass_index,
                                        "need": requirement.id,
                                        "input_plan_ref": current_persisted.plan_ref,
                                        "observed_evidence_refs": list(observed_refs),
                                        "accepted_follow_up_plan_ref": None,
                                        "strategy": planning_outcome.strategy,
                                        "fallback_status": planning_outcome.fallback_status,
                                        "provider": None,
                                        "gap_before": _coverage_missing(
                                            coverage, requirement.id
                                        ),
                                        "gap_after": _coverage_missing(
                                            coverage, requirement.id
                                        ),
                                        "stop_reason": reason,
                                    }
                                )
                                break
                            from agentsorch.context.query.durability import (
                                replay_context_query_plan,
                            )

                            audit_reader = resolution_input.query_plan_audit_store
                            if audit_reader is None:
                                skipped_need_reasons[requirement.id] = (
                                    "plan_persistence_failed"
                                )
                                break
                            try:
                                replayed_follow_up = replay_context_query_plan(
                                    audit_store=audit_reader,
                                    run_id=resolution_input.query_plan_run_id,
                                    plan_ref=planning_outcome.persisted_plan.plan_ref,
                                )
                            except (KeyError, OSError, TypeError, ValueError):
                                skipped_need_reasons[requirement.id] = (
                                    "plan_persistence_failed"
                                )
                                break
                            if replayed_follow_up != planning_outcome.persisted_plan:
                                skipped_need_reasons[requirement.id] = (
                                    "plan_persistence_failed"
                                )
                                break
                            follow_up_plan = replayed_follow_up.plan
                            new_signal_count = _new_query_signal_count(
                                plan, follow_up_plan
                            )
                            if (
                                new_signal_count == 0
                                or new_signal_count
                                > follow_up_budget.remaining_planning_signals
                            ):
                                skipped_need_reasons[requirement.id] = (
                                    "no_useful_planning_signal"
                                    if new_signal_count == 0
                                    else "planning_signal_budget_exhausted"
                                )
                                break
                            follow_up_budget.planning_signals_used += new_signal_count
                            input_plan_ref = current_persisted.plan_ref
                            current_persisted = replayed_follow_up
                            current_planning_input = next_input
                            planning_input_by_need[requirement.id] = next_input
                            persisted_plan_by_need[requirement.id] = replayed_follow_up
                            diagnostic_plan_by_need[requirement.id] = follow_up_plan
                            plan_by_need[requirement.id] = follow_up_plan
                            query = _merge_need_queries(
                                tuple(plan_by_need.values())
                            )
                            plan = follow_up_plan
                            need_query = follow_up_plan.query
                            gap_before_reevaluation = _coverage_missing(
                                coverage, requirement.id
                            )
                            (
                                ranked,
                                evaluations,
                                satisfactions,
                                selected,
                                coverage,
                                discarded,
                            ) = snapshot()
                            gap_after_reevaluation = _coverage_missing(
                                coverage, requirement.id
                            )
                            if gap_after_reevaluation == 0:
                                targeted_audit.append(
                                    {
                                        "pass": pass_index,
                                        "need": requirement.id,
                                        "input_plan_ref": input_plan_ref,
                                        "observed_evidence_refs": list(observed_refs),
                                        "accepted_follow_up_plan_ref": (
                                            replayed_follow_up.plan_ref
                                        ),
                                        "strategy": planning_outcome.strategy,
                                        "fallback_status": (
                                            planning_outcome.fallback_status
                                        ),
                                        "provider": None,
                                        "gap_before": gap_before_reevaluation,
                                        "gap_after": gap_after_reevaluation,
                                        "existing_evidence_reevaluated": True,
                                        "satisfied_before_reevaluation": False,
                                        "satisfied_after_reevaluation": True,
                                        "provider_retrieval_required": False,
                                        "targeted_call_count": 0,
                                        "budget_consumption": {
                                            "provider_calls_used": budget.provider_calls_used,
                                            "candidates_admitted": budget.candidates_admitted,
                                            "planning_signals_used": (
                                                follow_up_budget.planning_signals_used
                                            ),
                                            "inference_attempts_used": (
                                                follow_up_budget.inference_attempts_used
                                            ),
                                        },
                                        "stop_reason": (
                                            "satisfied_after_existing_evidence_reevaluation"
                                        ),
                                        "compatibility_path": False,
                                    }
                                )
                                continue
                            calls_this_pass = 0
                            for provider_id in ordered_targeted:
                                if not _coverage_has_gap(coverage, requirement.id):
                                    break
                                definition = self.providers[provider_id]
                                if (
                                    not definition.enabled
                                    or not definition.supports("targeted")
                                    or not _provider_supports_requirement(
                                        definition, requirement
                                    )
                                    or (
                                        definition.requires_network
                                        and not self.policy.allow_network
                                    )
                                ):
                                    continue
                                before = _coverage_missing(coverage, requirement.id)
                                lease = allocator.follow_up_opportunity(
                                    requirement=requirement,
                                    provider_id=provider_id,
                                    provider_waiting=waiting_follow_up_requirements(
                                        requirement,
                                        round_index=refinement_round,
                                        provider_id=provider_id,
                                    ),
                                    request_waiting=waiting_follow_up_requirements(
                                        requirement,
                                        round_index=refinement_round,
                                    ),
                                    round_index=refinement_round,
                                    provider_future_phases=future_candidate_phases(
                                        after_round=refinement_round,
                                        provider_id=provider_id,
                                    ),
                                    request_future_phases=future_candidate_phases(
                                        after_round=refinement_round,
                                    ),
                                )
                                result = self._invoke_need_provider(
                                    adapter=get_context_provider_adapter(
                                        definition.adapter
                                    ),
                                    definition=definition,
                                    request=_provider_request(
                                        resolution_input=resolution_input,
                                        query=need_query,
                                        max_candidates=lease.remaining,
                                        mode="targeted",
                                        required_knowledge_types=(
                                            requirement.knowledge_type,
                                        ),
                                        evidence_requirements=(requirement,),
                                        knowledge_manifest=active_manifest,
                                        compatibility=compatibility,
                                    ),
                                    need_id=requirement.id,
                                    budget=budget,
                                    lease=lease,
                                )
                                allocator.release(lease)
                                if result is None:
                                    skipped_need_reasons[requirement.id] = (
                                        retrieval_exhaustion_reason(provider_id, lease)
                                    )
                                    break
                                calls_this_pass += 1
                                provider_results.append(result)
                                candidates.extend(result.candidates)
                                _associate_candidates(
                                    candidate_retrieval_need_refs,
                                    result.candidates,
                                    requirement.id,
                                )
                                _associate_candidates(
                                    candidate_causal_need_refs,
                                    result.candidates,
                                    requirement.id,
                                )
                                (
                                    ranked,
                                    evaluations,
                                    satisfactions,
                                    selected,
                                    coverage,
                                    discarded,
                                ) = snapshot()
                                gap_after = _coverage_missing(
                                    coverage, requirement.id
                                )
                                targeted_audit.append(
                                    {
                                        "pass": pass_index,
                                        "need": requirement.id,
                                        "input_plan_ref": input_plan_ref,
                                        "observed_evidence_refs": list(observed_refs),
                                        "accepted_follow_up_plan_ref": (
                                            replayed_follow_up.plan_ref
                                        ),
                                        "strategy": planning_outcome.strategy,
                                        "fallback_status": (
                                            planning_outcome.fallback_status
                                        ),
                                        "provider": provider_id,
                                        "status": result.status,
                                        "candidate_count": len(result.candidates),
                                        "gap_before": before,
                                        "gap_after": gap_after,
                                        "existing_evidence_reevaluated": True,
                                        "satisfied_before_reevaluation": False,
                                        "satisfied_after_reevaluation": False,
                                        "provider_retrieval_required": True,
                                        "targeted_call_count": calls_this_pass,
                                        "budget_consumption": {
                                            "provider_calls_used": (
                                                budget.provider_calls_used
                                            ),
                                            "candidates_admitted": (
                                                budget.candidates_admitted
                                            ),
                                            "planning_signals_used": (
                                                follow_up_budget.planning_signals_used
                                            ),
                                            "inference_attempts_used": (
                                                follow_up_budget.inference_attempts_used
                                            ),
                                        },
                                        "stop_reason": (
                                            "satisfied" if gap_after == 0 else "continue"
                                        ),
                                        "compatibility_path": False,
                                    }
                                )
                            if calls_this_pass == 0:
                                skipped_need_reasons.setdefault(
                                    requirement.id,
                                    "provider_call_budget_exhausted",
                                )
                                break
                            break
                else:
                    if follow_up_budget.remaining_passes == 0:
                        skipped_need_reasons[requirement.id] = (
                            "targeted_pass_budget_exhausted"
                        )
                        budget.exhausted_reasons.add(
                            "targeted_pass_budget_exhausted"
                        )
                    for pass_index in range(1, follow_up_budget.remaining_passes + 1):
                        follow_up_budget.passes_used += 1
                        for provider_id in ordered_targeted:
                            if not _coverage_has_gap(coverage, requirement.id):
                                break
                            definition = self.providers[provider_id]
                            if (
                                not definition.enabled
                                or not _provider_supports_requirement(
                                    definition, requirement
                                )
                                or (
                                    definition.requires_network
                                    and not self.policy.allow_network
                                )
                            ):
                                continue
                            lease = allocator.follow_up_opportunity(
                                requirement=requirement,
                                provider_id=provider_id,
                            )
                            result = self._invoke_need_provider(
                                adapter=get_context_provider_adapter(
                                    definition.adapter
                                ),
                                definition=definition,
                                request=_provider_request(
                                    resolution_input=resolution_input,
                                    query=need_query,
                                    max_candidates=lease.remaining,
                                    mode="targeted",
                                    required_knowledge_types=(
                                        requirement.knowledge_type,
                                    ),
                                    evidence_requirements=(requirement,),
                                    knowledge_manifest=active_manifest,
                                    compatibility=compatibility,
                                ),
                                need_id=requirement.id,
                                budget=budget,
                                lease=lease,
                            )
                            allocator.release(lease)
                            if result is None:
                                skipped_need_reasons[requirement.id] = (
                                    retrieval_exhaustion_reason(provider_id, lease)
                                )
                                break
                            provider_results.append(result)
                            candidates.extend(result.candidates)
                            _associate_candidates(
                                candidate_retrieval_need_refs,
                                result.candidates,
                                requirement.id,
                            )
                            _associate_candidates(
                                candidate_causal_need_refs,
                                result.candidates,
                                requirement.id,
                            )
                            before = _coverage_missing(coverage, requirement.id)
                            (
                                ranked,
                                evaluations,
                                satisfactions,
                                selected,
                                coverage,
                                discarded,
                            ) = snapshot()
                            targeted_audit.append(
                                {
                                    "pass": pass_index,
                                    "provider": provider_id,
                                    "requirements": [requirement.id],
                                    "status": result.status,
                                    "candidate_count": len(result.candidates),
                                    "gap_before": {requirement.id: before},
                                    "gap_after": {
                                        requirement.id: _coverage_missing(
                                            coverage, requirement.id
                                        )
                                    },
                                    "compatibility_path": True,
                                }
                            )
                        if not _coverage_has_gap(coverage, requirement.id):
                            break

        # Progressive initial staging protects bounded refinement opportunity.
        # If refinement cannot consume that residual (for example because no
        # source-proven observation or useful follow-up plan exists), reclaim the
        # still-unused hard capacity with one bounded continuation of the
        # ORIGINAL discovery plan. This is not a reset: _ResolutionBudget remains
        # the sole cumulative request/provider ledger.
        if (
            follow_up_policy.enabled
            and coverage.gaps
            and budget.request_candidates_remaining > 0
        ):
            reclaim_requirements = tuple(
                sorted(
                    (
                        requirement_by_id[item.requirement_id]
                        for item in coverage.gaps
                        if item.requirement_id in initial_plan_by_need
                    ),
                    key=lambda item: (-item.priority, item.id),
                )
            )
            for requirement in reclaim_requirements:
                if not _coverage_has_gap(coverage, requirement.id):
                    continue
                initial_plan = initial_plan_by_need[requirement.id]
                repository_hint, active_manifest = retrieval_context()
                current_reclaim_waiting = tuple(
                    item
                    for item in reclaim_requirements
                    if _coverage_has_gap(coverage, item.id)
                )
                for provider_id in provider_ids:
                    if not _coverage_has_gap(coverage, requirement.id):
                        break
                    definition = self.providers[provider_id]
                    if (
                        not definition.enabled
                        or not definition.supports("discovery")
                        or not _provider_supports_requirement(definition, requirement)
                        or (
                            definition.requires_network
                            and not self.policy.allow_network
                        )
                    ):
                        continue
                    discovery_repository = _provider_repository(
                        definition, repository_hint
                    )
                    if not _repository_allowed(
                        discovery_repository,
                        current_repository=repository_hint,
                        policy=self.policy.cross_repository,
                    ):
                        continue
                    provider_waiting = tuple(
                        item
                        for item in current_reclaim_waiting
                        if _provider_supports_requirement(definition, item)
                    )
                    lease = allocator.reclaim_opportunity(
                        requirement=requirement,
                        provider_id=provider_id,
                        provider_waiting=provider_waiting,
                        request_waiting=current_reclaim_waiting,
                    )
                    if lease.remaining == 0:
                        allocator.release(lease)
                        continue
                    result = self._invoke_need_provider(
                        adapter=get_context_provider_adapter(definition.adapter),
                        definition=definition,
                        request=_provider_request(
                            resolution_input=resolution_input,
                            query=initial_plan.query,
                            max_candidates=lease.remaining,
                            mode="discovery",
                            required_knowledge_types=(requirement.knowledge_type,),
                            evidence_requirements=(requirement,),
                            knowledge_manifest=active_manifest,
                            compatibility=compatibility,
                        ),
                        need_id=requirement.id,
                        budget=budget,
                        lease=lease,
                    )
                    allocator.release(lease)
                    if result is None:
                        continue
                    provider_results.append(result)
                    candidates.extend(result.candidates)
                    _associate_candidates(
                        candidate_retrieval_need_refs,
                        result.candidates,
                        requirement.id,
                    )
                    _associate_candidates(
                        candidate_causal_need_refs,
                        result.candidates,
                        requirement.id,
                    )
                    (
                        ranked,
                        evaluations,
                        satisfactions,
                        selected,
                        coverage,
                        discarded,
                    ) = snapshot()
                    scheduling_audit.append(
                        {
                            "phase": "reclaim_discovery",
                            "need": requirement.id,
                            "provider": provider_id,
                            "candidate_count": len(result.candidates),
                            "hard_request_remaining": (
                                budget.request_candidates_remaining
                            ),
                            "hard_provider_remaining": (
                                budget.provider_candidates_remaining(provider_id)
                            ),
                            "status": "completed",
                        }
                    )

        if coverage.gaps and candidates:
            repository_hint, active_manifest = retrieval_context()
            (
                expanded,
                expansion_results,
                final_followed,
                final_not_followed,
            ) = self._expand_relationships(
                initial=tuple(candidates),
                query=query,
                resolution_input=resolution_input,
                evidence_requirements=requirements,
                provider_ids=provider_ids,
                repository_hint=repository_hint,
                knowledge_manifest=active_manifest,
                compatibility=compatibility,
                budget=budget,
                candidate_causal_need_refs=candidate_causal_need_refs,
                attempted_opportunities=set().union(
                    *relationship_attempted_by_need.values()
                ),
            )
            provider_results.extend(expansion_results)
            candidates.extend(expanded)
            relationship_followed_audit.extend(final_followed)
            relationship_not_followed_audit.extend(final_not_followed)
            (
                ranked,
                evaluations,
                satisfactions,
                selected,
                coverage,
                discarded,
            ) = snapshot()
        followed = tuple(relationship_followed_audit)
        not_followed = tuple(relationship_not_followed_audit)

        if follow_up_policy.enabled and follow_up_budget.passes_used >= follow_up_budget.max_passes:
            for unresolved in coverage.gaps:
                if unresolved.requirement_id in {
                    need_id
                    for need_ids in follow_up_budget.round_need_attempts.values()
                    for need_id in need_ids
                }:
                    skipped_need_reasons.setdefault(
                        unresolved.requirement_id,
                        "targeted_pass_budget_exhausted",
                    )
                    budget.exhausted_reasons.add(
                        "targeted_pass_budget_exhausted"
                    )

        all_references = tuple(
            (requirement_id, reference)
            for requirement_id, plan in plan_by_need.items()
            for reference in plan.query.references
        )
        resolved_references = {
            item.source_identity
            for item in candidates
            if item.exact_reference and item.relationship_depth == 0
        }
        unresolved_references = tuple(
            {
                **item,
                "context_need_ref": requirement_id,
            }
            for requirement_id, reference in all_references
            for item in _unresolved_references(
                (reference,),
                resolved=resolved_references,
                failures=reference_failures[requirement_id],
            )
        )
        conflicts = _detect_conflicts(ranked)
        unresolved_required = [
            item.requirement_id
            for item in coverage.requirements
            if item.required and item.missing
        ]
        unresolved_optional = [
            item.requirement_id
            for item in coverage.requirements
            if not item.required and item.missing
        ]
        for need_id, stop_reason in skipped_need_reasons.items():
            for record in reversed(targeted_audit):
                if (
                    record.get("need") == need_id
                    and not record.get("compatibility_path", False)
                    and record.get("stop_reason") == "continue"
                ):
                    record["stop_reason"] = stop_reason
                    break
        matrix = [
            {
                "requirement_id": requirement.id,
                **satisfactions[(candidate.id, requirement.id)].to_mapping(),
            }
            for requirement in sorted(requirements, key=lambda item: (-item.priority, item.id))
            for candidate in ranked
        ]
        candidate_need_associations = [
            {
                "candidate_id": candidate.id,
                "context_need_ref": need_id,
                "grounding_evidence_refs": list(
                    candidate_grounding_refs.get(
                        _candidate_composition_key(candidate), {}
                    ).get(need_id, ())
                ),
            }
            for candidate in ranked
            for need_id in sorted(
                candidate_causal_need_refs.get(
                    _candidate_composition_key(candidate), set()
                )
            )
        ]
        durable_query_plan_refs_used = sorted(
            {
                persisted.plan_ref for persisted in persisted_plan_by_need.values()
            }
            | {
                str(record[key])
                for record in targeted_audit
                for key in ("input_plan_ref", "accepted_follow_up_plan_ref")
                if record.get(key)
            }
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        need_resolution: dict[str, object] = {
            "lifecycle_refs": {
                "lifecycle_instance_ref": resolution_input.lifecycle_instance_ref,
                "stage_instance_ref": resolution_input.stage_instance_ref,
                "stage_ref": resolution_input.stage_ref,
                "scope_ref": resolution_input.scope_ref,
            },
            "needs_considered": [
                {
                    "id": item.id,
                    "knowledge_type": item.knowledge_type,
                    "required": item.required,
                    "query_plan_ref": (
                        diagnostic_plan_by_need[item.id].id
                        if item.id in diagnostic_plan_by_need
                        else None
                    ),
                }
                for item in sorted(requirements, key=lambda value: (-value.priority, value.id))
            ],
            "query_plans": [
                item.to_mapping()
                for item in sorted(
                    diagnostic_plan_by_need.values(),
                    key=lambda value: value.context_need_ref,
                )
            ],
            "persisted_query_plan_refs": [
                persisted_plan_by_need[need_id].plan_ref
                for need_id in sorted(persisted_plan_by_need)
            ],
            "durable_query_plan_refs_used": durable_query_plan_refs_used,
            "reused_evidence": [item.id for item in reusable],
            "satisfied_before_retrieval": satisfied_before,
            "sent_to_retrieval": sent_to_retrieval,
            "candidate_need_evaluations": matrix,
            "candidate_need_associations": candidate_need_associations,
            "budget": budget.to_mapping(selected_count=len(selected)),
            "allocator": allocator.to_mapping(),
            "scheduling": {
                "required_initial_order": [item.id for item in required_gaps],
                "optional_initial_order": [item.id for item in optional_gaps],
                "initial_opportunity_completed": sorted(
                    initial_opportunity_completed
                ),
                "unresolved_entering_follow_up": [
                    item["need"]
                    for item in scheduling_audit
                    if item["phase"] == "follow_up"
                ],
                "decisions": scheduling_audit,
            },
            "unresolved_required": unresolved_required,
            "unresolved_optional": unresolved_optional,
            "skipped_need_reasons": dict(sorted(skipped_need_reasons.items())),
            "targeted_compatibility_used": any(
                bool(item.get("compatibility_path")) for item in targeted_audit
            ),
            "follow_up": {
                "enabled": follow_up_policy.enabled,
                "strategy": follow_up_policy.strategy.to_mapping(),
                "budget": follow_up_budget.to_mapping(),
                "stop_reasons": dict(sorted(skipped_need_reasons.items())),
                "passes": [
                    item
                    for item in targeted_audit
                    if not item.get("compatibility_path", False)
                ],
            },
        }
        return ContextResolutionReport(
            step_id=resolution_input.request_ref,
            queries=query.terms,
            provider_results=tuple(provider_results),
            selected=selected,
            discarded=tuple(discarded),
            generated_at=_utc_now(),
            metrics={
                "provider_count": len(provider_results),
                "provider_executed_count": budget.provider_calls_used,
                "provider_skipped_count": sum(
                    item.status == "skipped" for item in provider_results
                ),
                "provider_blocked_count": sum(
                    item.status == "blocked" for item in provider_results
                ),
                "candidate_count": budget.candidates_admitted,
                "normalized_candidate_count": len(ranked),
                "selected_count": len(selected),
                "discarded_count": len(discarded),
                "reference_count": len(all_references),
                "direct_reference_count": len(all_references),
                "resolved_reference_count": len(all_references)
                - len(unresolved_references),
                "unresolved_reference_count": len(unresolved_references),
                "relationship_expansion_count": len(followed),
                "relationship_not_followed_count": len(not_followed),
                "resolution_depth_reached": max(
                    (int(str(item.get("depth", 0))) for item in followed),
                    default=0,
                ),
                "conflict_count": len(conflicts),
                "selected_content_chars": sum(len(item.content) for item in selected),
                "duration_ms": duration_ms,
            },
            request={
                "demand_id": resolution_input.demand.id,
                "repository": resolution_input.demand.repository,
                "repository_hint": repository_hint,
                "step_id": resolution_input.request_ref,
                "revision": resolution_input.revision,
                "resolution_mode": "need_driven",
            },
            query=query,
            relationships_followed=followed,
            relationships_not_followed=not_followed,
            telemetry={
                "candidate_count_by_provider": _count_by(
                    ranked, lambda item: item.provider
                ),
                "selected_count_by_provider": _count_by(
                    selected, lambda item: item.provider
                ),
                "context_tokens_by_source_type": _sum_by(
                    selected,
                    key=lambda item: item.source_type,
                    value=lambda item: max(1, len(item.content) // 4),
                ),
            },
            conflicts=conflicts,
            candidates=ranked,
            evaluations=evaluations,
            unresolved_references=unresolved_references,
            coverage=coverage,
            need_resolution=need_resolution,
        )

    def _invoke_need_provider(
        self,
        *,
        adapter: ContextProvider,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
        need_id: str,
        budget: _ResolutionBudget,
        lease: _ResolutionBudgetLease,
    ) -> ContextProviderResult | None:
        if lease.remaining <= 0:
            budget.exhausted_reasons.add("allocation_opportunity_exhausted")
            return None
        if not budget.allow_provider_call(definition.id):
            return None
        budget.record_provider_call(definition.id)
        result = self._invoke_provider(
            adapter=adapter,
            definition=definition,
            request=replace(
                request,
                max_candidates=min(request.max_candidates, lease.remaining),
            ),
        )
        admitted = budget.admit_result(
            _with_need_metadata(result, need_id),
            opportunity_limit=lease.remaining,
        )
        lease.record(admitted)
        return admitted

    def evaluate_existing_evidence(
        self,
        *,
        candidates: tuple[EvidenceCandidate, ...],
        requirements: tuple[EvidenceRequirement, ...],
    ) -> RequirementSatisfactionMatrix:
        """Apply the resolver's ranking/satisfaction semantics without retrieval.

        Governed state, SourceArtifacts and HumanInput are already available
        evidence.  Reusing them must not cause a provider effect, but must use
        the same evaluator as provider-resolved candidates.
        """

        normalized, _ = self._compose(list(candidates))
        ranked, evaluations = self._evaluate_and_rank(normalized)
        return _build_satisfaction_matrix(ranked, evaluations, requirements)

    def evaluate_need_evidence(
        self,
        *,
        candidates: tuple[EvidenceCandidate, ...],
        requirements: tuple[ContextResolutionRequirement, ...],
        query_plans: tuple[ContextQueryPlan, ...],
        associations: tuple[ReusableEvidenceNeedAssociation, ...],
    ) -> RequirementSatisfactionMatrix:
        """Re-evaluate retained evidence with the native candidate × Need rules only."""

        evidence_requirements = tuple(
            self.evidence_requirement(item) for item in requirements
        )
        requirement_ids = {item.id for item in evidence_requirements}
        plan_by_need = {item.context_need_ref: item for item in query_plans}
        if len(plan_by_need) != len(query_plans):
            raise ContextResolutionError(
                "ContextQueryPlan context_need_ref values must be unique"
            )
        if set(plan_by_need) - requirement_ids:
            raise ContextResolutionError(
                "ContextQueryPlan references an unknown post-projection requirement"
            )
        candidates_by_id = {item.id: item for item in candidates}
        if len(candidates_by_id) != len(candidates):
            raise ContextResolutionError("retained EvidenceCandidate ids must be unique")
        causal_need_refs: dict[_CandidateCompositionKey, set[str]] = {}
        grounding_refs: dict[
            _CandidateCompositionKey, dict[str, tuple[str, ...]]
        ] = {}
        pairs: set[tuple[str, str]] = set()
        for association in associations:
            pair = (association.candidate_id, association.context_need_ref)
            if pair in pairs:
                raise ContextResolutionError(
                    "post-projection evidence associations must be unique"
                )
            pairs.add(pair)
            if association.context_need_ref not in requirement_ids:
                raise ContextResolutionError(
                    "post-projection evidence association references an unknown requirement"
                )
            candidate = candidates_by_id.get(association.candidate_id)
            if candidate is None:
                raise ContextResolutionError(
                    "post-projection evidence association references an unknown candidate"
                )
            key = _candidate_composition_key(candidate)
            causal_need_refs.setdefault(key, set()).add(
                association.context_need_ref
            )
            if association.grounding_evidence_refs:
                grounding_refs.setdefault(key, {})[
                    association.context_need_ref
                ] = association.grounding_evidence_refs
        normalized, _ = self._compose(list(candidates))
        ranked, evaluations = self._evaluate_and_rank(normalized)
        return _build_satisfaction_matrix(
            ranked,
            evaluations,
            evidence_requirements,
            query_plans=plan_by_need,
            candidate_causal_need_refs=causal_need_refs,
            candidate_grounding_refs=grounding_refs,
            native_need_evaluation=True,
        )

    def evidence_requirement(
        self, requirement: ContextResolutionRequirement
    ) -> EvidenceRequirement:
        """Resolve semantic need defaults under the configured policy owner."""

        return self.policy.requirement_defaults.evidence_requirement(requirement)

    def _targeted_retrieve(
        self,
        *,
        gaps: tuple[EvidenceCoverage, ...],
        query: ContextQuery,
        resolution_input: ContextResolutionInput,
        evidence_requirements: tuple[EvidenceRequirement, ...],
        provider_ids: tuple[str, ...],
        knowledge_manifest: RepositoryKnowledgeManifest,
        initial_candidates: tuple[EvidenceCandidate, ...],
        initial_provider_results: tuple[ContextProviderResult, ...],
        compatibility: _ProviderCompatibility,
    ) -> tuple[list[ContextProviderResult], tuple[dict[str, object], ...]]:
        results: list[ContextProviderResult] = []
        audit: list[dict[str, object]] = []
        remaining = {item.requirement_id: item.missing for item in gaps}
        requirements = {item.id: item for item in evidence_requirements}
        accumulated_candidates = list(initial_candidates)
        accumulated_results = list(initial_provider_results)
        ordered_providers = sorted(
            provider_ids,
            key=lambda provider_id: (
                "structured" not in self.providers[provider_id].capabilities,
                provider_id,
            ),
        )
        for pass_index in range(1, self.policy.max_targeted_passes + 1):
            pass_attempts = 0
            for provider_id in ordered_providers:
                definition = self.providers[provider_id]
                provider_requirements = tuple(
                    requirements[requirement_id]
                    for requirement_id, missing in remaining.items()
                    if missing > 0
                    and _provider_supports_requirement(definition, requirements[requirement_id])
                )
                if not provider_requirements or not definition.enabled:
                    continue
                gap_before = dict(remaining)
                if definition.requires_network and not self.policy.allow_network:
                    result = _blocked_provider_result(
                        definition,
                        mode="targeted",
                        reason="network_not_allowed",
                    )
                else:
                    focused_query = query
                    result = self._invoke_provider(
                        adapter=get_context_provider_adapter(definition.adapter),
                        definition=definition,
                        request=_provider_request(
                            resolution_input=resolution_input,
                            query=focused_query,
                            max_candidates=self.policy.max_candidates_per_provider,
                            mode="targeted",
                            required_knowledge_types=tuple(
                                item.knowledge_type for item in provider_requirements
                            ),
                            evidence_requirements=provider_requirements,
                            knowledge_manifest=knowledge_manifest,
                            compatibility=compatibility,
                        ),
                    )
                results.append(result)
                accumulated_results.append(result)
                accumulated_candidates.extend(
                    result.candidates[: self.policy.max_candidates_per_provider]
                )
                pass_attempts += 1
                normalized, _ = self._compose(accumulated_candidates)
                ranked, evaluations = self._evaluate_and_rank(normalized)
                satisfactions = _build_satisfaction_matrix(
                    ranked,
                    evaluations,
                    evidence_requirements,
                    query=query,
                )
                selected, _, _ = self._select(
                    ranked,
                    evaluations,
                    requirements=evidence_requirements,
                    satisfactions=satisfactions,
                )
                current_coverage = self._build_coverage(
                    requirements=evidence_requirements,
                    candidates=ranked,
                    evaluations=evaluations,
                    selected=selected,
                    provider_results=tuple(accumulated_results),
                    satisfactions=satisfactions,
                )
                remaining = {
                    item.requirement_id: item.missing
                    for item in current_coverage.requirements
                    if item.missing > 0
                }
                result_candidate_ids = {item.id for item in result.candidates}
                provider_requirement_ids = {item.id for item in provider_requirements}
                result_decisions = [
                    decision
                    for (candidate_id, requirement_id), decision in satisfactions.items()
                    if candidate_id in result_candidate_ids
                    and requirement_id in provider_requirement_ids
                ]
                audit.append(
                    {
                        "pass": pass_index,
                        "provider": provider_id,
                        "requirements": [item.id for item in provider_requirements],
                        "status": result.status,
                        "candidate_count": len(result.candidates),
                        "gap_before": gap_before,
                        "candidates_satisfying": sum(
                            item.satisfied for item in result_decisions
                        ),
                        "rejected_by_reason": _count_rejections(result_decisions),
                        "gap_after": dict(remaining),
                        "structured_first": "structured" in definition.capabilities,
                    }
                )
                if not any(remaining.values()):
                    break
            if not any(remaining.values()) or pass_attempts == 0:
                break
        return results, tuple(audit)

    def _build_coverage(
        self,
        *,
        requirements: tuple[EvidenceRequirement, ...],
        candidates: tuple[EvidenceCandidate, ...],
        evaluations: tuple[CandidateEvaluation, ...],
        selected: tuple[EvidenceCandidate, ...],
        provider_results: tuple[ContextProviderResult, ...],
        satisfactions: RequirementSatisfactionMatrix,
        targeted_passes: tuple[dict[str, object], ...] = (),
    ) -> CoverageReport:
        del evaluations
        rows: list[EvidenceCoverage] = []
        for requirement in sorted(requirements, key=lambda item: (-item.priority, item.id)):
            decisions = tuple(
                satisfactions[(item.id, requirement.id)] for item in candidates
            )
            selected_decisions = tuple(
                satisfactions[(item.id, requirement.id)]
                for item in selected
                if satisfactions[(item.id, requirement.id)].satisfied
            )
            found = sum(item.satisfied for item in decisions)
            selected_count = len(selected_decisions)
            providers_attempted = tuple(
                _unique(
                    result.provider
                    for result in provider_results
                    if _provider_supports_requirement(
                        self.providers[result.provider], requirement
                    )
                    and result.metadata.get("context_need_ref", requirement.id)
                    == requirement.id
                )
            )
            artifacts = tuple(
                _unique(
                    str(record.get("artifact_id"))
                    for result in provider_results
                    for record in _mapping_values(result.metadata.get("artifacts_consulted", []))
                    if record.get("artifact_id")
                )
            )
            missing = max(0, requirement.minimum_relevant - selected_count)
            reason = _coverage_failure_reason(
                requirement=requirement,
                found=found,
                selected=selected_count,
                provider_results=provider_results,
                providers_attempted=providers_attempted,
            ) if missing else None
            rows.append(
                EvidenceCoverage(
                    requirement_id=requirement.id,
                    knowledge_type=requirement.knowledge_type,
                    required=requirement.required,
                    minimum_relevant=requirement.minimum_relevant,
                    target=requirement.target,
                    priority=requirement.priority,
                    found=found,
                    selected=selected_count,
                    missing=missing,
                    providers_attempted=providers_attempted,
                    artifacts_consulted=artifacts,
                    targeted_retrieval=any(
                        requirement.id in _string_values(item.get("requirements", []))
                        for item in targeted_passes
                    ),
                    status=("gap" if missing and requirement.required else "optional_gap" if missing else "satisfied"),
                    reason=reason,
                    satisfied_by=selected_decisions,
                    rejected_by_reason=_count_rejections(decisions),
                )
            )
        return CoverageReport(requirements=tuple(rows), targeted_passes=targeted_passes)

    def _invoke_provider(
        self,
        *,
        adapter: ContextProvider,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        provider_started = time.monotonic()
        try:
            result = adapter.resolve(definition, request)
        except ContextProviderError as exc:
            duration_ms = int((time.monotonic() - provider_started) * 1000)
            failed = ContextProviderResult(
                provider=definition.id,
                status=exc.category,
                duration_ms=duration_ms,
                error=str(exc),
                mode=request.mode,
                metadata={
                    **exc.metadata,
                    "failure_isolated": (
                        request.mode in {"reference", "repository_source"}
                        or exc.category in self.policy.fallback_on
                    ),
                    "category": exc.category,
                },
            )
            if (
                request.mode not in {"reference", "repository_source"}
                and exc.category not in self.policy.fallback_on
            ):
                raise
            return failed
        duration_ms = int((time.monotonic() - provider_started) * 1000)
        return replace(
            result,
            provider=definition.id,
            mode=request.mode,
            duration_ms=max(result.duration_ms, duration_ms),
        )

    def _collect_relationship_opportunities(
        self,
        *,
        frontier: tuple[tuple[EvidenceCandidate, int], ...],
        query: ContextQuery,
        resolution_input: ContextResolutionInput,
        repository_hint: str | None,
        visited: set[str],
        visited_repository_paths: set[tuple[str, str]],
        attempted: set[tuple[str, ...]],
    ) -> tuple[
        tuple[_RelationshipOpportunity, ...],
        tuple[dict[str, object], ...],
    ]:
        grouped: dict[tuple[str, ...], list[_RelationshipOpportunityOrigin]] = {}
        not_followed: list[dict[str, object]] = []
        ordered_frontier = sorted(
            frontier,
            key=lambda item: (
                item[1],
                -(item[0].query_alignment_score or 0.0),
                -item[0].score,
                item[0].source_identity,
                item[0].id,
            ),
        )
        for candidate, depth in ordered_frontier:
            for relationship in candidate.relationships:
                audit: dict[str, object] = {
                    "from": candidate.source_identity,
                    "type": relationship.type,
                    "target": relationship.target,
                    "confidence": relationship.confidence,
                    "depth": depth + 1,
                }
                if depth >= self.policy.relationship_max_depth:
                    not_followed.append(
                        {**audit, "action": "discarded", "reason": "max_depth"}
                    )
                    continue
                if relationship.type not in self.policy.allowed_relationship_types:
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": "relationship_type_not_allowed",
                        }
                    )
                    continue
                if relationship.confidence < self.policy.relationship_min_confidence:
                    not_followed.append(
                        {**audit, "action": "discarded", "reason": "low_confidence"}
                    )
                    continue

                references = detect_references(
                    relationship.target, repository=repository_hint
                )
                repository_sources: tuple[RepositorySourceReference, ...] = ()
                navigation_mode: ResolutionMode = "reference"
                identity: tuple[str, ...]
                if references:
                    reference = references[0]
                    canonical_target = reference.source_ref
                    unresolved_reference = reference.to_mapping()
                    target_repository = reference.repository
                    identity = (
                        navigation_mode,
                        reference.provider,
                        _normalize_repository(reference.repository)
                        if reference.repository
                        else "",
                        canonical_target.casefold(),
                    )
                    if reference.source_ref in visited:
                        not_followed.append(
                            {
                                **audit,
                                "action": "discarded",
                                "reason": "already_resolved_or_cycle",
                            }
                        )
                        continue
                else:
                    repository_source, failure_reason = (
                        _resolve_repository_relationship_target(
                            candidate,
                            relationship.target,
                            current_repository=repository_hint,
                            current_revision=resolution_input.revision,
                        )
                    )
                    if repository_source is None:
                        not_followed.append(
                            {
                                **audit,
                                "action": "discarded",
                                "reason": failure_reason,
                            }
                        )
                        continue
                    repository_sources = (repository_source,)
                    navigation_mode = "repository_source"
                    canonical_target = repository_source.source_ref
                    unresolved_reference = repository_source.to_mapping()
                    target_repository = repository_source.repository
                    repository_visit_key = (
                        repository_source.repository.casefold(),
                        repository_source.source_ref.casefold(),
                    )
                    audit.update(
                        {
                            "raw_target": relationship.target,
                            "canonical_target": canonical_target,
                            "target_resolution": "canonical_repository_target",
                            "repository": repository_source.repository,
                            "revision": repository_source.revision,
                        }
                    )
                    if repository_visit_key in visited_repository_paths:
                        not_followed.append(
                            {
                                **audit,
                                "action": "discarded",
                                "reason": "already_resolved_or_cycle",
                            }
                        )
                        continue
                    identity = (
                        navigation_mode,
                        _normalize_repository(repository_source.repository),
                        canonical_target.casefold(),
                        repository_source.revision or "",
                    )
                if identity in attempted:
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": "already_resolved_or_cycle",
                        }
                    )
                    continue
                if not _repository_allowed(
                    target_repository,
                    current_repository=repository_hint,
                    policy=self.policy.cross_repository,
                ):
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": "cross_repository_not_allowed",
                            "unresolved_reference": unresolved_reference,
                        }
                    )
                    continue
                grouped.setdefault(identity, []).append(
                    _RelationshipOpportunityOrigin(
                        candidate=candidate,
                        relationship=relationship,
                        depth=depth,
                        canonical_target=canonical_target,
                        unresolved_reference=unresolved_reference,
                        mode=navigation_mode,
                        target_repository=target_repository,
                        references=references[:1],
                        repository_sources=repository_sources,
                    )
                )

        opportunities: list[_RelationshipOpportunity] = []
        for identity, raw_origins in grouped.items():
            origins = tuple(
                sorted(
                    raw_origins,
                    key=lambda item: (
                        _relationship_navigation_priority(
                            replace(
                                item.relationship,
                                target=item.canonical_target,
                            ),
                            query,
                        ),
                        item.candidate.source_identity,
                        item.candidate.id,
                        item.relationship.target.casefold(),
                    ),
                )
            )
            representative = origins[0]
            priority = (
                *_relationship_navigation_priority(
                    replace(
                        representative.relationship,
                        target=representative.canonical_target,
                    ),
                    query,
                ),
                representative.candidate.source_identity,
            )
            opportunities.append(
                _RelationshipOpportunity(
                    identity=identity,
                    mode=representative.mode,
                    target_repository=representative.target_repository,
                    references=representative.references,
                    repository_sources=representative.repository_sources,
                    origins=origins,
                    priority=priority,
                )
            )
        return (
            tuple(sorted(opportunities, key=lambda item: (item.priority, item.identity))),
            tuple(not_followed),
        )

    def _expand_relationships(
        self,
        *,
        initial: tuple[EvidenceCandidate, ...],
        query: ContextQuery,
        resolution_input: ContextResolutionInput,
        evidence_requirements: tuple[EvidenceRequirement, ...],
        provider_ids: tuple[str, ...],
        repository_hint: str | None,
        knowledge_manifest: RepositoryKnowledgeManifest,
        compatibility: _ProviderCompatibility,
        budget: _ResolutionBudget | None = None,
        candidate_causal_need_refs: (
            dict[_CandidateCompositionKey, set[str]] | None
        ) = None,
        lease: _ResolutionBudgetLease | None = None,
        on_opportunity: Callable[
            [tuple[EvidenceCandidate, ...], ContextProviderResult], bool
        ]
        | None = None,
        attempted_opportunities: set[tuple[str, ...]] | None = None,
    ) -> tuple[
        list[EvidenceCandidate],
        list[ContextProviderResult],
        tuple[dict[str, object], ...],
        tuple[dict[str, object], ...],
    ]:
        if self.policy.relationship_max_depth == 0:
            return [], [], (), ()
        initial_candidates = tuple(_aggregate_document_candidates(initial).values())
        queue: deque[tuple[EvidenceCandidate, int]] = deque(
            (item, 0) for item in initial_candidates
        )
        visited = {item.source_identity for item in initial}
        visited_repository_paths = {
            (repository.casefold(), path.casefold())
            for item in initial
            if (
                coordinates := _candidate_repository_coordinates(
                    item, current_repository=repository_hint
                )
            )
            for repository, path in (coordinates,)
        }
        attempted = (
            attempted_opportunities
            if attempted_opportunities is not None
            else set()
        )
        expanded: list[EvidenceCandidate] = []
        expanded_sources = 0
        results: list[ContextProviderResult] = []
        followed: list[dict[str, object]] = []
        not_followed: list[dict[str, object]] = []
        while queue:
            current_depth = queue[0][1]
            frontier: list[tuple[EvidenceCandidate, int]] = []
            while queue and queue[0][1] == current_depth:
                frontier.append(queue.popleft())
            opportunities, collection_not_followed = (
                self._collect_relationship_opportunities(
                    frontier=tuple(frontier),
                    query=query,
                    resolution_input=resolution_input,
                    repository_hint=repository_hint,
                    visited=visited,
                    visited_repository_paths=visited_repository_paths,
                    attempted=attempted,
                )
            )
            not_followed.extend(collection_not_followed)
            for opportunity_index, opportunity in enumerate(opportunities):
                primary = opportunity.origins[0]
                audit: dict[str, object] = {
                    "from": primary.candidate.source_identity,
                    "type": primary.relationship.type,
                    "target": primary.relationship.target,
                    "confidence": primary.relationship.confidence,
                    "depth": primary.depth + 1,
                    "canonical_target": primary.canonical_target,
                    "canonical_opportunity": list(opportunity.identity),
                    "origins": [
                        {
                            "from": origin.candidate.source_identity,
                            "type": origin.relationship.type,
                            "raw_target": origin.relationship.target,
                            "canonical_target": origin.canonical_target,
                            "confidence": origin.relationship.confidence,
                            "depth": origin.depth + 1,
                        }
                        for origin in opportunity.origins
                    ],
                    "duplicate_opportunities_collapsed": len(opportunity.origins) - 1,
                }
                if opportunity.repository_sources:
                    repository_source = opportunity.repository_sources[0]
                    audit.update(
                        {
                            "raw_target": primary.relationship.target,
                            "target_resolution": "canonical_repository_target",
                            "repository": repository_source.repository,
                            "revision": repository_source.revision,
                        }
                    )
                nodes_used = (
                    budget.relationship_nodes_used
                    if budget is not None
                    else expanded_sources
                )
                if nodes_used >= self.policy.relationship_max_nodes:
                    not_followed.append(
                        {**audit, "action": "discarded", "reason": "max_nodes"}
                    )
                    continue
                if lease is not None and lease.remaining_calls == 0:
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": "relationship_allocation_call_exhausted",
                        }
                    )
                    continue

                resolved_provider: (
                    tuple[ContextProviderDefinition, ContextProvider] | None
                ) = None
                network_blocked = False
                for provider_id in provider_ids:
                    definition = self.providers.get(provider_id)
                    if (
                        definition is None
                        or not definition.enabled
                        or not definition.supports(opportunity.mode)
                        or (
                            opportunity.mode == "reference"
                            and not _provider_accepts_reference(
                                definition, opportunity.references[0]
                            )
                        )
                    ):
                        continue
                    if definition.requires_network and not self.policy.allow_network:
                        network_blocked = True
                        break
                    resolved_provider = (
                        definition,
                        get_context_provider_adapter(definition.adapter),
                    )
                    break
                if resolved_provider is None:
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": (
                                "network_not_allowed"
                                if network_blocked
                                else (
                                    "no_capable_authorized_provider"
                                    if opportunity.mode == "repository_source"
                                    else "no_authorized_provider"
                                )
                            ),
                            "unresolved_reference": dict(
                                primary.unresolved_reference
                            ),
                        }
                    )
                    continue
                definition, adapter = resolved_provider
                if budget is not None and not budget.allow_provider_call(
                    definition.id, relationship=True
                ):
                    exhaustion_reason = (
                        budget.candidate_exhaustion_reason(definition.id)
                        or "relationship_provider_call_budget_exhausted"
                    )
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": exhaustion_reason,
                        }
                    )
                    continue

                hard_remaining = (
                    budget.remaining_candidates(definition.id)
                    if budget is not None
                    else self.policy.max_candidates_per_provider
                )
                available = min(hard_remaining, lease.remaining) if lease else hard_remaining
                waiting = len(opportunities) - opportunity_index
                opportunity_limit = _NeedBudgetAllocator.structural_opportunity_share(
                    remaining=available,
                    waiting=waiting,
                )
                if opportunity_limit == 0:
                    not_followed.append(
                        {
                            **audit,
                            "action": "discarded",
                            "reason": "relationship_allocation_candidate_exhausted",
                        }
                    )
                    continue

                attempted.add(opportunity.identity)
                if budget is not None:
                    budget.record_provider_call(definition.id, relationship=True)
                if lease is not None:
                    lease.record_call()
                result = self._invoke_provider(
                    adapter=adapter,
                    definition=definition,
                    request=_provider_request(
                        resolution_input=resolution_input,
                        query=query,
                        max_candidates=opportunity_limit,
                        mode=opportunity.mode,
                        references=opportunity.references,
                        repository_sources=opportunity.repository_sources,
                        resolution_depth=primary.depth + 1,
                        evidence_requirements=evidence_requirements,
                        knowledge_manifest=knowledge_manifest,
                        compatibility=compatibility,
                    ),
                )
                if opportunity.repository_sources:
                    exact_candidates, ambiguous_count = (
                        _filter_repository_source_candidates(
                            result.candidates,
                            opportunity.repository_sources[0],
                        )
                    )
                    if len(exact_candidates) != len(result.candidates):
                        result = replace(
                            result,
                            candidates=exact_candidates,
                            metadata={
                                **result.metadata,
                                "repository_source_mismatch_count": (
                                    len(result.candidates) - len(exact_candidates)
                                ),
                                "repository_source_ambiguous_count": ambiguous_count,
                            },
                        )
                if budget is not None:
                    result = budget.admit_result(
                        result,
                        opportunity_limit=opportunity_limit,
                    )
                if lease is not None:
                    lease.record(result)
                results.append(result)

                opportunity_expanded: list[EvidenceCandidate] = []
                resolved_sources: list[str] = []
                if result.candidates:
                    inbound_relationships = tuple(
                        replace(
                            origin.relationship,
                            discovered_from=origin.candidate.source_identity,
                        )
                        for origin in opportunity.origins
                    )
                    originating_need_refs = (
                        {
                            need_id
                            for origin in opportunity.origins
                            for need_id in candidate_causal_need_refs.get(
                                _candidate_composition_key(origin.candidate), set()
                            )
                        }
                        if candidate_causal_need_refs is not None
                        else set()
                    )
                    grouped_candidates = _group_candidates_by_source(result.candidates)
                    for source_identity, source_candidates in grouped_candidates.items():
                        nodes_used = (
                            budget.relationship_nodes_used
                            if budget is not None
                            else expanded_sources
                        )
                        if nodes_used >= self.policy.relationship_max_nodes:
                            break
                        if source_identity in visited:
                            continue
                        enriched_candidates = [
                            replace(
                                item,
                                exact_reference=False,
                                relationship_depth=primary.depth + 1,
                                resolved_via_relationships=_dedupe_relationships(
                                    (
                                        *item.resolved_via_relationships,
                                        *inbound_relationships,
                                    )
                                ),
                                selection_reasons=tuple(
                                    _unique(
                                        [
                                            *item.selection_reasons,
                                            *(
                                                f"relationship:{origin.relationship.type}"
                                                for origin in opportunity.origins
                                            ),
                                            *(
                                                "relationship_from:"
                                                f"{origin.candidate.source_identity}"
                                                for origin in opportunity.origins
                                            ),
                                        ]
                                    )
                                ),
                            )
                            for item in source_candidates
                        ]
                        if candidate_causal_need_refs is not None:
                            for need_id in sorted(originating_need_refs):
                                _associate_candidates(
                                    candidate_causal_need_refs,
                                    enriched_candidates,
                                    need_id,
                                )
                        visited.add(source_identity)
                        expanded.extend(enriched_candidates)
                        opportunity_expanded.extend(enriched_candidates)
                        representative = _aggregate_document_candidates(
                            tuple(enriched_candidates)
                        )[source_identity]
                        queue.append((representative, primary.depth + 1))
                        expanded_sources += 1
                        if budget is not None:
                            budget.relationship_nodes_used += 1
                        resolved_sources.append(source_identity)

                if opportunity.references:
                    visited.add(opportunity.references[0].source_ref)
                else:
                    repository_source = opportunity.repository_sources[0]
                    visited_repository_paths.add(
                        (
                            repository_source.repository.casefold(),
                            repository_source.source_ref.casefold(),
                        )
                    )

                admitted = len(result.candidates)
                opportunity_audit = {
                    **audit,
                    "provider": definition.id,
                    "soft_capacity_granted": opportunity_limit,
                    "candidates_returned": result.metadata.get(
                        "candidates_returned", admitted
                    ),
                    "candidates_admitted": admitted,
                    "unused_capacity_released": max(0, opportunity_limit - admitted),
                    "hard_provider_remaining": (
                        budget.provider_candidates_remaining(definition.id)
                        if budget is not None
                        else None
                    ),
                    "hard_request_remaining": (
                        budget.request_candidates_remaining
                        if budget is not None
                        else None
                    ),
                }
                if not result.candidates:
                    not_followed.append(
                        {
                            **opportunity_audit,
                            "action": "discarded",
                            "reason": (
                                result.status
                                if result.status not in {"success", "found"}
                                else (
                                    "ambiguous_repository_source"
                                    if result.metadata.get(
                                        "repository_source_ambiguous_count", 0
                                    )
                                    else (
                                        "provider_returned_no_evidence"
                                        if opportunity.repository_sources
                                        else "not_found"
                                    )
                                )
                            ),
                            "unresolved_reference": dict(
                                primary.unresolved_reference
                            ),
                        }
                    )
                else:
                    followed.append(
                        {
                            **opportunity_audit,
                            "action": "followed",
                            "resolved": resolved_sources,
                        }
                    )

                if on_opportunity is not None and on_opportunity(
                    tuple(opportunity_expanded), result
                ):
                    for waiting_opportunity in opportunities[opportunity_index + 1 :]:
                        waiting_origin = waiting_opportunity.origins[0]
                        not_followed.append(
                            {
                                "from": waiting_origin.candidate.source_identity,
                                "type": waiting_origin.relationship.type,
                                "target": waiting_origin.relationship.target,
                                "canonical_target": waiting_origin.canonical_target,
                                "confidence": waiting_origin.relationship.confidence,
                                "depth": waiting_origin.depth + 1,
                                "action": "discarded",
                                "reason": "need_satisfied_after_relationship_opportunity",
                            }
                        )
                    return expanded, results, tuple(followed), tuple(not_followed)
        return expanded, results, tuple(followed), tuple(not_followed)

    def _compose(
        self, candidates: list[EvidenceCandidate]
    ) -> tuple[tuple[EvidenceCandidate, ...], tuple[dict[str, object], ...]]:
        merged: dict[_CandidateCompositionKey, EvidenceCandidate] = {}
        discarded: list[dict[str, object]] = []
        for candidate in candidates:
            checksum = candidate.checksum or content_checksum(candidate.content)
            key = _candidate_composition_key(candidate)
            existing = merged.get(key)
            if existing is None:
                merged[key] = replace(candidate, checksum=checksum)
                continue
            discarded.append({"candidate": candidate.to_mapping(), "reason": "deduplicated"})
            capabilities, capability_sources = _merge_candidate_capabilities(
                existing,
                candidate,
            )
            merged[key] = replace(
                existing,
                score=max(existing.score, candidate.score),
                query_alignment_score=_max_optional_float(
                    existing.query_alignment_score,
                    candidate.query_alignment_score,
                ),
                capabilities=capabilities,
                capability_sources=capability_sources,
                query_terms=tuple(_unique([*existing.query_terms, *candidate.query_terms])),
                selection_reasons=tuple(
                    _unique([*existing.selection_reasons, *candidate.selection_reasons])
                ),
                relationships=_dedupe_relationships(
                    (*existing.relationships, *candidate.relationships)
                ),
                resolved_via_relationships=_dedupe_relationships(
                    (
                        *existing.resolved_via_relationships,
                        *candidate.resolved_via_relationships,
                    )
                ),
                metadata=_merge_metadata(existing.metadata, candidate.metadata),
            )
        return tuple(merged.values()), tuple(discarded)

    def _evaluate_and_rank(
        self, candidates: tuple[EvidenceCandidate, ...]
    ) -> tuple[tuple[EvidenceCandidate, ...], tuple[CandidateEvaluation, ...]]:
        pairs = [(item, evaluate_candidate(item, self.policy)) for item in candidates]
        pairs.sort(key=lambda pair: evaluation_ordering_key(*pair))
        evaluations: list[CandidateEvaluation] = []
        rank = 0
        for _, evaluation in pairs:
            if evaluation.relevance_eligible:
                rank += 1
                evaluations.append(replace(evaluation, rank=rank))
            else:
                evaluations.append(evaluation)
        return tuple(item for item, _ in pairs), tuple(evaluations)

    def _select(
        self,
        candidates: tuple[EvidenceCandidate, ...],
        evaluations: tuple[CandidateEvaluation, ...],
        *,
        satisfactions: RequirementSatisfactionMatrix,
        requirements: tuple[EvidenceRequirement, ...] = (),
    ) -> tuple[
        tuple[EvidenceCandidate, ...],
        tuple[dict[str, object], ...],
        tuple[CandidateEvaluation, ...],
    ]:
        selected: list[EvidenceCandidate] = []
        discarded: list[dict[str, object]] = []
        per_source: dict[str, int] = {}
        considered_ids: set[str] = set()
        evaluation_by_id = {item.candidate_id: item for item in evaluations}
        candidate_by_id = {item.id: item for item in candidates}
        dependency_index: dict[str, set[str]] = {}
        for satisfaction in satisfactions.values():
            if satisfaction.satisfied and satisfaction.supporting_evidence_refs:
                dependency_index.setdefault(satisfaction.candidate_id, set()).update(
                    satisfaction.supporting_evidence_refs
                )

        def dependency_closure(candidate_id: str) -> tuple[str, ...]:
            closure: list[str] = []
            visited: set[str] = set()

            def visit(item_id: str) -> None:
                if item_id in visited:
                    return
                visited.add(item_id)
                closure.append(item_id)
                for dependency_id in sorted(dependency_index.get(item_id, ())):
                    visit(dependency_id)

            visit(candidate_id)
            return tuple(closure)
        ordered_candidates: list[EvidenceCandidate] = []
        for requirement in sorted(requirements, key=lambda item: (-item.priority, item.id)):
            matches = [
                item
                for item in candidates
                if satisfactions[(item.id, requirement.id)].satisfied
            ]
            ordered_candidates.extend(matches[: requirement.minimum_relevant])
        ordered_candidates.extend(candidates)
        seen_candidates: set[str] = set()
        selected_ids: set[str] = set()
        for item in ordered_candidates:
            if item.id in seen_candidates:
                continue
            seen_candidates.add(item.id)
            evaluation = evaluation_by_id[item.id]
            if evaluation.excluded:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "evaluation": evaluation.to_mapping(),
                        "reason": "source_policy_excluded",
                    }
                )
                continue
            if not evaluation.relevance_eligible:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "evaluation": evaluation.to_mapping(),
                        "reason": "below_min_discovery_relevance",
                    }
                )
                continue
            # Preserve the historical candidate limit: an eligible encounter
            # consumes its opportunity before any later admission limit.
            if item.id not in considered_ids:
                if len(considered_ids) >= self.policy.max_candidates:
                    discarded.append(
                        {
                            "candidate": item.to_mapping(),
                            "evaluation": evaluation.to_mapping(),
                            "reason": "max_candidates",
                        }
                    )
                    continue
                considered_ids.add(item.id)
            closure_ids = dependency_closure(item.id)
            missing_ids = tuple(
                candidate_id
                for candidate_id in closure_ids
                if candidate_id not in candidate_by_id
            )
            new_candidates = tuple(
                candidate_by_id[candidate_id]
                for candidate_id in closure_ids
                if candidate_id in candidate_by_id
                and candidate_id not in selected_ids
            )
            invalid_dependencies = tuple(
                candidate.id
                for candidate in new_candidates
                if candidate.id != item.id
                and (
                    evaluation_by_id[candidate.id].excluded
                    or not evaluation_by_id[candidate.id].relevance_eligible
                )
            )
            new_considered = {
                candidate.id
                for candidate in new_candidates
                if not evaluation_by_id[candidate.id].excluded
                and evaluation_by_id[candidate.id].relevance_eligible
            }
            if missing_ids or invalid_dependencies:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "evaluation": evaluation.to_mapping(),
                        "reason": "satisfaction_dependency_closure_unavailable",
                        "missing_dependency_refs": list(missing_ids),
                        "ineligible_dependency_refs": list(invalid_dependencies),
                    }
                )
                continue
            if len(considered_ids | new_considered) > self.policy.max_candidates:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "evaluation": evaluation.to_mapping(),
                        "reason": (
                            "satisfaction_dependency_closure_unavailable"
                            if len(closure_ids) > 1
                            else "max_candidates"
                        ),
                        "limit": "max_candidates",
                    }
                )
                continue
            considered_ids.update(new_considered)
            if len(selected) + len(new_candidates) > self.policy.max_evidence:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "reason": (
                            "satisfaction_dependency_closure_unavailable"
                            if len(closure_ids) > 1
                            else "max_evidence"
                        ),
                        "limit": "max_evidence",
                    }
                )
                continue
            prospective_per_source = dict(per_source)
            source_limit_exceeded = False
            for candidate in new_candidates:
                used = prospective_per_source.get(candidate.source_identity, 0) + 1
                prospective_per_source[candidate.source_identity] = used
                if used > self.policy.max_evidence_per_source:
                    source_limit_exceeded = True
            if source_limit_exceeded:
                discarded.append(
                    {
                        "candidate": item.to_mapping(),
                        "reason": (
                            "satisfaction_dependency_closure_unavailable"
                            if len(closure_ids) > 1
                            else "max_evidence_per_source"
                        ),
                        "limit": "max_evidence_per_source",
                    }
                )
                continue
            selected.extend(new_candidates)
            selected_ids.update(candidate.id for candidate in new_candidates)
            per_source = prospective_per_source
        return tuple(selected), tuple(discarded), evaluations


def build_context_query(
    *,
    demand: Demand,
    state: CanonicalContextState,
    repository: str | None = None,
    limit: int = 16,
    repository_identity_terms: tuple[str, ...] = (),
    domain_terms: tuple[str, ...] = (),
    aliases: dict[str, tuple[str, ...]] | None = None,
    query_planning: QueryPlanningPolicy | None = None,
    query_translator: QueryTranslator | None = None,
) -> ContextQuery:
    """Build a deterministic governed query ranked by retrieval value."""

    return _build_context_query_from_inputs(
        demand=demand,
        symbols=state.symbols,
        relevant_files=state.relevant_files,
        repository=repository,
        limit=limit,
        repository_identity_terms=repository_identity_terms,
        domain_terms=domain_terms,
        aliases=aliases,
        query_planning=query_planning,
        query_translator=query_translator,
    )


def _build_context_query_from_inputs(
    *,
    demand: Demand,
    scope_query_inputs: tuple[str, ...] = (),
    symbols: tuple[str, ...] = (),
    relevant_files: tuple[str, ...] = (),
    repository: str | None = None,
    limit: int = 16,
    repository_identity_terms: tuple[str, ...] = (),
    domain_terms: tuple[str, ...] = (),
    aliases: dict[str, tuple[str, ...]] | None = None,
    query_planning: QueryPlanningPolicy | None = None,
    query_translator: QueryTranslator | None = None,
) -> ContextQuery:
    """Build the same governed query without requiring bootstrap state."""

    values = [
        QueryInput(demand.goal, "demand_goal"),
        QueryInput(demand.intent or "", "demand_intent"),
        QueryInput(demand.target or "", "demand_target"),
        *(QueryInput(item, "demand_constraint") for item in demand.constraints),
        *(QueryInput(item, "scope_query_context") for item in scope_query_inputs),
        *(QueryInput(item, "state_symbol") for item in symbols),
        *(QueryInput(item, "state_relevant_file") for item in relevant_files),
    ]
    combined = "\n".join(item.text for item in values if item.text.strip())
    references = detect_references(combined, repository=repository)
    hints = tuple(_unique(
        item
        for item in (demand.intent, demand.target, repository)
        if item not in (None, "", "current")
    ))
    repository_terms = tuple(
        _unique([*repository_identity_terms, *(repository.split("/") if repository else ())])
    )
    planned = plan_query_terms(
        values,
        limit=limit,
        repository_identity_terms=repository_terms,
        domain_terms=domain_terms,
        aliases=aliases,
        hints=hints,
        direct_references=(item.source_ref for item in references),
        identifier_budget=(query_planning or QueryPlanningPolicy()).identifier_budget,
        translation=(query_planning or QueryPlanningPolicy()).translation,
        translator=query_translator,
    )
    return ContextQuery(
        exact_terms=planned.exact_terms,
        semantic_terms=planned.semantic_terms,
        references=references,
        hints=planned.hints,
        signals=planned.signals,
        planning=planned.report,
    )


def build_query_terms(
    *, demand: Demand, state: CanonicalContextState, limit: int = 16
) -> tuple[str, ...]:
    """Compatibility wrapper for callers that only consume flattened terms."""

    repository = demand.repository if demand.repository != "current" else None
    return build_context_query(
        demand=demand,
        state=state,
        repository=repository,
        limit=limit,
    ).terms


def detect_references(text: str, *, repository: str | None = None) -> tuple[ContextReference, ...]:
    """Detect supported direct references without binding the resolver to source APIs."""

    located: list[tuple[int, int, ContextReference]] = []
    occupied: list[tuple[int, int]] = []

    def add(start: int, end: int, reference: ContextReference) -> None:
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            return
        occupied.append((start, end))
        located.append((start, end, reference))

    for match in _GITHUB_ISSUE_CANONICAL_RE.finditer(text):
        repo = match.group("repository")
        number = match.group("number")
        add(match.start(), match.end(), _github_reference(match.group(0), repo, number))
    for match in _GITHUB_ISSUE_URL_RE.finditer(text):
        repo = match.group("repository")
        number = match.group("number")
        add(match.start(), match.end(), _github_reference(match.group(0), repo, number))
    for match in _GITHUB_ISSUE_QUALIFIED_RE.finditer(text):
        repo = match.group("repository")
        number = match.group("number")
        add(match.start(), match.end(), _github_reference(match.group(0), repo, number))
    if repository:
        for match in _GITHUB_ISSUE_SHORT_RE.finditer(text):
            add(
                match.start(),
                match.end(),
                _github_reference(match.group(0), repository, match.group("number")),
            )
    for match in _ADR_REFERENCE_RE.finditer(text):
        number = match.group("number")
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="local-code",
                source_type="decision",
                source_ref=f"ADR-{int(number):03d}",
                raw=match.group(0),
                identifier=str(int(number)),
            ),
        )
    for match in _CONFLUENCE_REFERENCE_RE.finditer(text):
        number = match.group("number")
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="confluence",
                source_type="document",
                source_ref=f"CONFLUENCE:{number}",
                raw=match.group(0),
                identifier=number,
            ),
        )
    for match in _JIRA_REFERENCE_RE.finditer(text):
        raw = match.group(0)
        add(
            match.start(),
            match.end(),
            ContextReference(
                provider="jira",
                source_type="issue",
                source_ref=raw.upper(),
                raw=raw,
                identifier=raw.upper(),
            ),
        )
    deduplicated: dict[tuple[str, str], ContextReference] = {}
    for _, _, item in sorted(located, key=lambda entry: entry[0]):
        deduplicated.setdefault((item.provider, item.source_ref), item)
    return tuple(deduplicated.values())


def _github_reference(raw: str, repository: str, number: str) -> ContextReference:
    normalized_repository = repository.removesuffix(".git")
    normalized_number = str(int(number))
    return ContextReference(
        provider="github-issues",
        source_type="issue",
        source_ref=f"github://{normalized_repository}/issues/{normalized_number}",
        raw=raw,
        repository=normalized_repository,
        identifier=normalized_number,
    )


def _repository_hint(configured: str, workspace: Path) -> str | None:
    if configured and configured != "current" and "/" in configured:
        return configured.removesuffix(".git")
    try:
        completed = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    match = _GITHUB_REMOTE_RE.search(completed.stdout.strip())
    return match.group("repository").removesuffix(".git") if match else None


def _is_canonical_repository_path(value: str) -> bool:
    stripped = value.strip()
    if (
        not stripped
        or stripped == "."
        or "\x00" in stripped
        or "\\" in stripped
        or stripped.startswith(("/", "../"))
        or re.match(r"^[A-Za-z]:", stripped)
        or "://" in stripped
    ):
        return False
    return posixpath.normpath(stripped) == stripped


def _repository_coordinates_from_source_ref(
    source_ref: str,
    *,
    current_repository: str | None,
) -> tuple[str, str] | None:
    value = unquote(source_ref.strip())
    for scheme in ("repository://", "repo://"):
        if not value.startswith(scheme):
            continue
        remainder = value.removeprefix(scheme).lstrip("/")
        if current_repository:
            prefix = current_repository.strip().removesuffix(".git").strip("/") + "/"
            if remainder.casefold().startswith(prefix.casefold()):
                path = remainder[len(prefix) :]
                if _is_canonical_repository_path(path):
                    return current_repository, path
                return None
        parts = remainder.split("/")
        if len(parts) < 3:
            return None
        repository = "/".join(parts[:2])
        path = "/".join(parts[2:])
        return (repository, path) if _is_canonical_repository_path(path) else None
    if current_repository and _is_canonical_repository_path(value):
        return current_repository, value
    return None


def _candidate_repository_coordinates(
    candidate: EvidenceCandidate,
    *,
    current_repository: str | None,
) -> tuple[str, str] | None:
    canonical = candidate.source_ref or candidate.source
    return _repository_coordinates_from_source_ref(
        canonical,
        current_repository=current_repository,
    )


def _resolve_repository_relationship_target(
    candidate: EvidenceCandidate,
    raw_target: str,
    *,
    current_repository: str | None,
    current_revision: str | None,
) -> tuple[RepositorySourceReference | None, str]:
    target = raw_target.strip().replace("\\", "/")
    if not target:
        return None, "invalid_relative_target"
    if (
        target.startswith("/")
        or re.match(r"^[A-Za-z]:", target)
        or "\x00" in target
    ):
        return None, "invalid_relative_target"
    if not target.startswith(("./", "../")):
        return None, "target_not_resolvable"
    coordinates = _candidate_repository_coordinates(
        candidate,
        current_repository=current_repository,
    )
    if coordinates is None:
        return None, "invalid_relative_target"
    repository, origin_path = coordinates
    if (
        candidate.revision is not None
        and current_revision is not None
        and candidate.revision != current_revision
    ):
        return None, "origin_revision_mismatch"
    canonical_target = posixpath.normpath(
        posixpath.join(posixpath.dirname(origin_path), target)
    )
    if canonical_target == ".." or canonical_target.startswith("../"):
        return None, "target_escapes_repository"
    if not _is_canonical_repository_path(canonical_target):
        return None, "invalid_relative_target"
    return (
        RepositorySourceReference(
            repository=repository,
            source_ref=canonical_target,
            raw=raw_target,
            origin_source_ref=candidate.source_identity,
            revision=candidate.revision or current_revision,
        ),
        "canonical_repository_target",
    )


def _candidate_matches_repository_source(
    candidate: EvidenceCandidate,
    reference: RepositorySourceReference,
) -> bool:
    coordinates = _candidate_repository_coordinates(
        candidate,
        current_repository=reference.repository,
    )
    if coordinates is None:
        return False
    repository, source_ref = coordinates
    if (
        _normalize_repository(repository)
        != _normalize_repository(reference.repository)
        or source_ref.casefold() != reference.source_ref.casefold()
    ):
        return False
    return (
        reference.revision is None
        or candidate.revision is not None
        and candidate.revision == reference.revision
    )


def _filter_repository_source_candidates(
    candidates: tuple[EvidenceCandidate, ...],
    reference: RepositorySourceReference,
) -> tuple[tuple[EvidenceCandidate, ...], int]:
    matches = tuple(
        item for item in candidates if _candidate_matches_repository_source(item, reference)
    )
    exact_case = tuple(
        item
        for item in matches
        if (
            coordinates := _candidate_repository_coordinates(
                item,
                current_repository=reference.repository,
            )
        )
        is not None
        and coordinates[1] == reference.source_ref
    )
    if exact_case:
        return exact_case, 0
    distinct_paths = {
        coordinates[1]
        for item in matches
        if (
            coordinates := _candidate_repository_coordinates(
                item,
                current_repository=reference.repository,
            )
        )
    }
    if len(distinct_paths) > 1:
        return (), len(matches)
    return matches, 0


def _provider_accepts_reference(
    definition: ContextProviderDefinition, reference: ContextReference
) -> bool:
    return reference.provider in {"unbound", definition.id, definition.adapter}


def _merge_need_queries(plans: tuple[ContextQueryPlan, ...]) -> ContextQuery:
    """Build a compatibility/audit union; candidate decisions still use each Need plan."""

    ordered = sorted(plans, key=lambda item: item.context_need_ref)
    return ContextQuery(
        exact_terms=tuple(
            _unique(value for item in ordered for value in item.query.exact_terms)
        ),
        semantic_terms=tuple(
            _unique(value for item in ordered for value in item.query.semantic_terms)
        ),
        references=tuple(
            {
                (reference.provider, reference.source_ref): reference
                for item in ordered
                for reference in item.query.references
            }.values()
        ),
        hints=tuple(_unique(value for item in ordered for value in item.query.hints)),
        signals=tuple(
            {
                (signal.type, signal.value.casefold()): signal
                for item in ordered
                for signal in item.query.signals
            }.values()
        ),
    )


def _with_need_metadata(
    result: ContextProviderResult, need_id: str
) -> ContextProviderResult:
    return replace(
        result,
        metadata={**result.metadata, "context_need_ref": need_id},
    )


def _need_provider_result(
    provider_id: str,
    need_id: str,
    *,
    status: str,
    reason: str,
    mode: ResolutionMode | None = None,
) -> ContextProviderResult:
    return ContextProviderResult(
        provider=provider_id,
        status=status,
        mode=mode,
        metadata={
            "reason": reason,
            "context_need_ref": need_id,
            "external_call_performed": False,
        },
    )


def _associate_candidates(
    associations: dict[_CandidateCompositionKey, set[str]],
    candidates: Iterable[EvidenceCandidate],
    need_id: str,
) -> None:
    for candidate in candidates:
        associations.setdefault(_candidate_composition_key(candidate), set()).add(need_id)


def _candidate_composition_key(
    candidate: EvidenceCandidate,
) -> _CandidateCompositionKey:
    return (
        candidate.identity,
        candidate.line_start,
        candidate.line_end,
        candidate.checksum or content_checksum(candidate.content),
        candidate.knowledge_type,
    )


def _coverage_missing(coverage: CoverageReport, requirement_id: str) -> int:
    return next(
        item.missing
        for item in coverage.requirements
        if item.requirement_id == requirement_id
    )


def _coverage_has_gap(coverage: CoverageReport, requirement_id: str) -> bool:
    return _coverage_missing(coverage, requirement_id) > 0


def _normalize_repository(repository: str) -> str:
    return repository.strip().removesuffix(".git").casefold()


def _repository_allowed(
    repository: str | None,
    *,
    current_repository: str | None,
    policy: CrossRepositoryPolicy,
) -> bool:
    if repository is None:
        return True
    target = _normalize_repository(repository)
    current = _normalize_repository(current_repository) if current_repository else None
    if current is not None and target == current:
        return True
    if not policy.enabled:
        return False
    if policy.allow_any_repository:
        return True
    if target in set(policy.allowed_repositories):
        return True
    owner = target.partition("/")[0]
    return owner in set(policy.allowed_owners)


def _provider_repository(
    definition: ContextProviderDefinition, current_repository: str | None
) -> str | None:
    configured = str(definition.settings.get("repository", "current")).strip()
    if not configured or configured == "current":
        return current_repository
    return configured.removesuffix(".git") if "/" in configured else current_repository


def _blocked_provider_result(
    definition: ContextProviderDefinition,
    *,
    mode: ResolutionMode,
    reason: str,
    references: tuple[ContextReference, ...] = (),
) -> ContextProviderResult:
    return ContextProviderResult(
        provider=definition.id,
        status="blocked",
        mode=mode,
        metadata={
            "reason": reason,
            "category": reason,
            "references_requested": [item.source_ref for item in references],
            "external_call_performed": False,
        },
    )


def _record_reference_failures(
    failures: dict[str, dict[str, object]],
    references: Iterable[ContextReference],
    reason: str,
) -> None:
    for reference in references:
        failures[reference.source_ref] = {
            "provider": reference.provider,
            "reason": reason,
        }


def _record_provider_reference_outcome(
    failures: dict[str, dict[str, object]],
    references: tuple[ContextReference, ...],
    result: ContextProviderResult,
) -> None:
    resolved = {item.source_identity for item in result.candidates}
    provider_failures = result.metadata.get("reference_failures", [])
    failure_by_ref: dict[str, str] = {}
    for item in _mapping_values(provider_failures):
        source_ref = str(item.get("source_ref", ""))
        category = str(item.get("category", result.status))
        if source_ref:
            failure_by_ref[source_ref] = category
    for reference in references:
        if reference.source_ref in resolved:
            failures.pop(reference.source_ref, None)
            continue
        reason = failure_by_ref.get(reference.source_ref)
        if reason is None:
            reason = result.status if result.status != "success" else "not_found"
        failures[reference.source_ref] = {"provider": result.provider, "reason": reason}


def _unresolved_references(
    references: tuple[ContextReference, ...],
    *,
    resolved: set[str],
    failures: dict[str, dict[str, object]],
) -> tuple[dict[str, object], ...]:
    unresolved: list[dict[str, object]] = []
    for reference in references:
        if reference.source_ref in resolved:
            continue
        failure = failures.get(
            reference.source_ref,
            {"provider": reference.provider, "reason": "no_enabled_provider"},
        )
        unresolved.append(
            {
                "source_ref": reference.source_ref,
                "raw": reference.raw,
                "provider": failure.get("provider", reference.provider),
                "reason": failure.get("reason", "unresolved"),
            }
        )
    return tuple(unresolved)


def _group_candidates_by_source(
    candidates: Iterable[EvidenceCandidate],
) -> dict[str, list[EvidenceCandidate]]:
    grouped: dict[str, list[EvidenceCandidate]] = {}
    for item in candidates:
        grouped.setdefault(item.source_identity, []).append(item)
    return grouped


def _aggregate_document_candidates(
    candidates: Iterable[EvidenceCandidate],
) -> dict[str, EvidenceCandidate]:
    aggregated: dict[str, EvidenceCandidate] = {}
    for source_identity, items in _group_candidates_by_source(candidates).items():
        first = items[0]
        relationships: list[EvidenceRelationship] = []
        for item in items:
            relationships.extend(item.relationships)
        deduplicated: dict[tuple[str, str], EvidenceRelationship] = {}
        for relationship in relationships:
            key = (relationship.type, relationship.target)
            existing = deduplicated.get(key)
            if existing is None or relationship.confidence > existing.confidence:
                deduplicated[key] = relationship
        aggregated[source_identity] = replace(first, relationships=tuple(deduplicated.values()))
    return aggregated


def _dedupe_relationships(
    relationships: Iterable[EvidenceRelationship],
) -> tuple[EvidenceRelationship, ...]:
    deduplicated: dict[tuple[str, str, str | None], EvidenceRelationship] = {}
    for relationship in relationships:
        key = (
            relationship.type,
            relationship.target,
            relationship.discovered_from,
        )
        existing = deduplicated.get(key)
        if existing is None or relationship.confidence > existing.confidence:
            deduplicated[key] = relationship
    return tuple(
        deduplicated[key]
        for key in sorted(
            deduplicated,
            key=lambda item: (item[0], item[1], item[2] or ""),
        )
    )


def _merge_candidate_capabilities(
    left: EvidenceCandidate,
    right: EvidenceCandidate,
) -> tuple[tuple[str, ...], dict[str, CapabilitySource]]:
    precedence = {
        "provider_declared": 0,
        "provider_classification": 1,
        "legacy_metadata": 2,
        "inferred_compatibility": 3,
    }
    capabilities = tuple(sorted({*left.capabilities, *right.capabilities}))
    sources: dict[str, CapabilitySource] = {}
    for capability in capabilities:
        candidates = [
            source
            for source in (
                left.capability_sources.get(capability),
                right.capability_sources.get(capability),
            )
            if source is not None
        ]
        sources[capability] = min(candidates, key=lambda item: precedence[item])
    return capabilities, sources


def _max_optional_float(left: float | None, right: float | None) -> float | None:
    if left is None:
        return right
    if right is None:
        return left
    return max(left, right)


def _split_identifier(value: str) -> list[str]:
    normalized = re.sub(r"[_./-]+", " ", value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", normalized)
    return [piece for piece in normalized.split() if piece]


def _looks_like_identifier(value: str) -> bool:
    return any(char in value for char in "_./-") or bool(re.search(r"[a-z][A-Z]", value))


def _candidate_to_evidence(
    candidate: EvidenceCandidate,
    evaluation: CandidateEvaluation | None = None,
    *,
    satisfied_requirements: tuple[str, ...] = (),
) -> Evidence:
    capabilities, capability_sources = _effective_candidate_capabilities(candidate)
    metadata = {
        **candidate.metadata,
        "provider": candidate.provider,
        "score": candidate.score,
        "query_alignment_score": candidate.query_alignment_score,
        "capabilities": list(capabilities),
        "capability_sources": capability_sources,
        "source_type": candidate.source_type,
        "source_ref": candidate.source_ref or candidate.source,
        "authority_hints": list(candidate.authority_hints),
        "relationships": [item.to_mapping() for item in candidate.relationships],
        "resolved_via_relationships": [
            item.to_mapping() for item in candidate.resolved_via_relationships
        ],
        "exact_reference": candidate.exact_reference,
        "relationship_depth": candidate.relationship_depth,
        "query_terms": list(candidate.query_terms),
        "selection_reasons": list(candidate.selection_reasons),
        "source_candidate_id": candidate.id,
        "satisfied_requirements": list(satisfied_requirements),
    }
    if evaluation is not None:
        metadata["evaluation"] = evaluation.to_mapping()
    if candidate.line_start is not None:
        metadata["line_start"] = candidate.line_start
    if candidate.line_end is not None:
        metadata["line_end"] = candidate.line_end
    return Evidence(
        id=stable_id("evidence", candidate.to_mapping()),
        kind=_evaluated_knowledge_type(candidate, evaluation),
        source=candidate.source,
        content=candidate.content,
        revision=candidate.revision,
        checksum=candidate.checksum or content_checksum(candidate.content),
        trust_level=_evaluated_trust_level(candidate, evaluation),
        title=_source_ref(candidate),
        selected_by="context-resolver",
        metadata=metadata,
    )


def _evaluated_knowledge_type(
    candidate: EvidenceCandidate, evaluation: CandidateEvaluation | None
) -> str:
    return evaluation.knowledge_type if evaluation is not None else candidate.knowledge_type


def _evaluated_trust_level(
    candidate: EvidenceCandidate, evaluation: CandidateEvaluation | None
) -> str:
    if evaluation is None:
        return candidate.trust_level
    return {3: "trusted", 2: "reviewed", 0: "untrusted"}.get(
        evaluation.trust,
        candidate.trust_level,
    )


def _build_satisfaction_matrix(
    candidates: tuple[EvidenceCandidate, ...],
    evaluations: tuple[CandidateEvaluation, ...],
    requirements: tuple[EvidenceRequirement, ...],
    *,
    query: ContextQuery | None = None,
    query_plans: dict[str, ContextQueryPlan] | None = None,
    candidate_retrieval_need_refs: (
        dict[_CandidateCompositionKey, set[str]] | None
    ) = None,
    candidate_causal_need_refs: (
        dict[_CandidateCompositionKey, set[str]] | None
    ) = None,
    candidate_grounding_refs: (
        dict[
            _CandidateCompositionKey,
            dict[str, tuple[str, ...]],
        ]
        | None
    ) = None,
    native_need_evaluation: bool = False,
) -> RequirementSatisfactionMatrix:
    evaluation_by_id = {item.candidate_id: item for item in evaluations}
    return {
        (candidate.id, requirement.id): evaluate_requirement_satisfaction(
            candidate,
            evaluation_by_id[candidate.id],
            requirement,
            query=(
                query_plans[requirement.id].query
                if query_plans and requirement.id in query_plans
                else query
            ),
            query_plan=(
                query_plans.get(requirement.id) if query_plans else None
            ),
            retrieved_for_need=(
                requirement.id
                in candidate_retrieval_need_refs.get(
                    _candidate_composition_key(candidate), set()
                )
                if candidate_retrieval_need_refs is not None
                else None
            ),
            causally_associated=(
                requirement.id
                in candidate_causal_need_refs.get(
                    _candidate_composition_key(candidate), set()
                )
                if candidate_causal_need_refs is not None
                else None
            ),
            associated_with_other_needs=(
                bool(
                    candidate_causal_need_refs.get(
                        _candidate_composition_key(candidate), set()
                    )
                )
                and requirement.id
                not in candidate_causal_need_refs.get(
                    _candidate_composition_key(candidate), set()
                )
                if candidate_causal_need_refs is not None
                else False
            ),
            governed_grounding_refs=(
                candidate_grounding_refs.get(
                    _candidate_composition_key(candidate), {}
                ).get(requirement.id, ())
                if candidate_grounding_refs is not None
                else ()
            ),
            corroborating_candidates=candidates,
            native_need_evaluation=native_need_evaluation,
        )
        for candidate in candidates
        for requirement in requirements
    }


def _count_rejections(
    decisions: Iterable[RequirementSatisfaction],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for decision in decisions:
        if decision.rejection_reason is None:
            continue
        counts[decision.rejection_reason] = counts.get(decision.rejection_reason, 0) + 1
    return counts


def _evaluate_governed_proof_expectation(
    candidate: EvidenceCandidate,
    expectation: EvidenceProofExpectation,
) -> tuple[bool, tuple[str, ...]]:
    """Check governed proof against typed source evidence, never planner matches."""

    # A source identity synthesized from a path or query term is not canonical
    # source evidence; both proof variants require an explicit source_ref.
    if not candidate.source_ref:
        return False, ()
    if expectation.kind == "governed_reference":
        matches = candidate.source_identity == expectation.value
        return matches, (candidate.source_identity,) if matches else ()
    if expectation.kind == "observed_identifier":
        matches = any(
            observation.category == "identifier"
            and observation.subtype in {
                "symbol", "lexical_identifier", "content_identifier"
            }
            and observation.value == expectation.value
            and observation.source_ref == candidate.source_identity
            for observation in candidate.observations
        )
        return matches, (candidate.source_identity,) if matches else ()
    raise ValueError("unsupported governed proof expectation kind")


def evaluate_requirement_satisfaction(
    candidate: EvidenceCandidate,
    evaluation: CandidateEvaluation,
    requirement: EvidenceRequirement,
    *,
    query: ContextQuery | None = None,
    query_plan: ContextQueryPlan | None = None,
    retrieved_for_need: bool | None = None,
    causally_associated: bool | None = None,
    associated_with_other_needs: bool = False,
    governed_grounding_refs: tuple[str, ...] = (),
    corroborating_candidates: tuple[EvidenceCandidate, ...] = (),
    native_need_evaluation: bool = False,
) -> RequirementSatisfaction:
    """Evaluate one information need without conflating type, alignment and role."""

    knowledge_type = evaluation.knowledge_type
    (
        capabilities,
        capability_sources,
        capability_corroboration,
    ) = _effective_requirement_capabilities(
        candidate,
        corroborating_candidates=corroborating_candidates,
    )
    matched_capabilities = tuple(sorted(set(requirement.capabilities).intersection(capabilities)))
    matched_sources = {
        capability: capability_sources[capability] for capability in matched_capabilities
    }
    relationship_corroboration = _corroborated_direct_requirement_relationships(
        candidate,
        requirement,
        corroborating_candidates=corroborating_candidates,
    )
    proof = requirement.proof_expectation
    proof_matched, proof_witness_refs = (
        _evaluate_governed_proof_expectation(candidate, proof)
        if proof is not None
        else (False, ())
    )
    alignment_score: float | None
    alignment_source: str | None
    if proof is not None:
        # Proof is owned by the governed Need. QueryPlan, rank, score and
        # retrieve_for_need cannot influence this decision.
        alignment_score, alignment_source = (
            1.0 if proof_matched else 0.0,
            "governed_need_proof",
        )
    else:
        alignment_score, alignment_source = _effective_requirement_alignment(
            candidate,
            requirement,
            query_plan=query_plan,
            retrieved_for_need=retrieved_for_need,
            causally_associated=causally_associated,
            governed_grounding_refs=governed_grounding_refs,
            native_need_evaluation=native_need_evaluation,
        )
    strongest_relationship: tuple[EvidenceRelationship, str, str] | None = None
    if relationship_corroboration and proof is None:
        strongest_relationship = max(
            relationship_corroboration,
            key=lambda item: (
                item[0].confidence,
                item[0].type,
                item[0].target,
                item[2],
            ),
        )
        alignment_score = min(1.0, max(0.0, strongest_relationship[0].confidence))
        alignment_source = f"corroborated_relationship:{strongest_relationship[0].type}"
    query_support = _evaluate_query_intent_support(candidate, query)
    need_relevance_eligible = evaluation.relevance_eligible
    if proof is not None:
        # Acquisition provenance is deliberately not a proof requirement.
        need_relevance_eligible = evaluation.relevance_eligible
    elif native_need_evaluation and query_plan is None:
        need_relevance_eligible = need_relevance_eligible and bool(causally_associated)
    elif query_plan is not None:
        need_relevance_eligible = need_relevance_eligible and (
            bool(retrieved_for_need)
            or bool(causally_associated)
            or not associated_with_other_needs
            and _query_overlap_score(candidate, query_plan.query) >= requirement.min_alignment_score
            or _candidate_has_compatible_relationship(candidate, requirement)
            or _candidate_resolves_plan_reference(candidate, query_plan)
        )
    if proof is not None:
        grounded = proof_matched
        grounding_sources = proof_witness_refs
        grounding_reason = (
            "governed_need_proof" if proof_matched else "governed_need_proof_missing"
        )
    else:
        grounded, grounding_sources, grounding_reason = _evaluate_need_grounding(
            candidate,
            requirement,
            query_plan=query_plan,
            causally_associated=causally_associated,
            governed_grounding_refs=governed_grounding_refs,
            native_need_evaluation=native_need_evaluation,
        )
    if relationship_corroboration and proof is None:
        grounded = True
        grounding_sources = tuple(
            sorted({source_ref for _, source_ref, _ in relationship_corroboration})
        )
        grounding_reason = "corroborated_canonical_relationship"
    authority_eligible = not evaluation.excluded
    # Trust remains an auditable ordering dimension. Existing policy has no
    # universal minimum-trust threshold, so low trust alone is not exclusion.
    trust_eligible = True
    evidence_compatible = knowledge_type == requirement.knowledge_type
    capability_compatible = not requirement.capabilities or bool(matched_capabilities)
    reasons: list[str] = []
    rejection_reason: str | None = None
    if evaluation.excluded:
        rejection_reason = "excluded"
        reasons.append("candidate_excluded_by_policy")
    elif not need_relevance_eligible:
        rejection_reason = "ineligible"
        reasons.append("candidate_not_relevant_to_requirement")
    elif proof is not None and not proof_matched:
        rejection_reason = "proof_not_satisfied"
        reasons.append("governed_proof_expectation_not_met")
    elif not grounded:
        rejection_reason = "insufficient_grounding"
        reasons.append(f"grounding:{grounding_reason}")
    elif not authority_eligible:
        rejection_reason = "authority_ineligible"
        reasons.append("candidate_authority_ineligible")
    elif not trust_eligible:
        rejection_reason = "trust_ineligible"
        reasons.append("candidate_trust_ineligible")
    elif not evidence_compatible:
        rejection_reason = "knowledge_type_mismatch"
        reasons.append(
            f"knowledge_type:{knowledge_type}!={requirement.knowledge_type}"
        )
    elif alignment_score is None or alignment_score < requirement.min_alignment_score:
        rejection_reason = "insufficient_alignment"
        reasons.append(
            f"alignment_below_requirement:{alignment_score!r}<{requirement.min_alignment_score}"
        )
    elif not capability_compatible:
        rejection_reason = "capability_not_proven"
        reasons.append("required_candidate_capability_not_proven")
    elif (
        proof is None
        and _requires_structural_query_support(candidate, requirement)
        and query_support.applicable
        and not query_support.sufficient
        and grounding_reason
        not in {
            "explicit_reference_resolution",
            "grounded_query_signal_observed",
            "compatible_relationship",
            "corroborated_canonical_relationship",
            "requested_identifier_observed",
            "governed_reusable_evidence",
        }
    ):
        rejection_reason = "insufficient_query_support"
        reasons.append(f"query_support:{query_support.reason}")
    else:
        reasons.extend(
            [
                f"knowledge_type:{knowledge_type}",
                f"alignment:{alignment_source}",
            ]
        )
        reasons.extend(f"capability:{item}" for item in matched_capabilities)
    match_basis = (
        ("knowledge_type", "alignment", "capability")
        if requirement.capabilities
        else ("knowledge_type", "alignment")
    )
    if query_support.applicable and _requires_structural_query_support(candidate, requirement):
        match_basis = (*match_basis, "query_support")
    reasons.extend(
        f"capability_corroborated_same_source:{capability}:{','.join(candidate_ids)}"
        for capability, candidate_ids in sorted(capability_corroboration.items())
        if capability in matched_capabilities
    )
    reasons.extend(
        "relationship_corroborated_canonical_target:"
        f"{relationship.type}:{source_ref}"
        for relationship, source_ref, _ in relationship_corroboration
    )
    supporting_evidence_refs: set[str] = set()
    if rejection_reason is None:
        local_capabilities, _ = _effective_candidate_capabilities(candidate)
        if requirement.capabilities and not set(requirement.capabilities).intersection(
            local_capabilities
        ):
            corroborated_witnesses = sorted(
                (capability, candidate_id)
                for capability in matched_capabilities
                for candidate_id in capability_corroboration.get(capability, ())
            )
            if corroborated_witnesses:
                supporting_evidence_refs.add(corroborated_witnesses[0][1])
        if strongest_relationship is not None:
            supporting_evidence_refs.add(strongest_relationship[2])
    return RequirementSatisfaction(
        satisfied=rejection_reason is None,
        candidate_id=candidate.id,
        source=candidate.source,
        source_ref=candidate.source_identity,
        knowledge_type=knowledge_type,
        query_alignment_score=candidate.query_alignment_score,
        alignment_score=alignment_score,
        alignment_source=alignment_source,
        relevance_eligible=need_relevance_eligible,
        grounded=grounded,
        grounding_sources=grounding_sources,
        grounding_reason=grounding_reason,
        authority_eligible=authority_eligible,
        trust_eligible=trust_eligible,
        evidence_compatible=evidence_compatible,
        capability_compatible=capability_compatible,
        matched_capabilities=matched_capabilities,
        matched_capability_sources=matched_sources,
        supporting_evidence_refs=tuple(sorted(supporting_evidence_refs)),
        match_basis=match_basis,
        reasons=tuple(reasons),
        rejection_reason=rejection_reason,
        query_support=query_support if query_support.applicable else None,
        proof_status=(
            "not_evaluated"
            if proof is None
            else "proven" if proof_matched else "not_proven"
        ),
        matched_proof_expectation_ids=(
            (proof.id,) if proof is not None and proof_matched else ()
        ),
    )


def _evaluate_query_intent_support(
    candidate: EvidenceCandidate,
    query: ContextQuery | None,
) -> QueryIntentSupport:
    if query is None:
        return QueryIntentSupport(False, True, False, 0, 0, 1.0)
    structural_anchors = tuple(
        signal
        for signal in query.signals
        if signal.protected
        and signal.classification in {"exact_identifier", "path", "direct_reference"}
    )
    identifiers = tuple(
        signal
        for signal in structural_anchors
        if signal.classification == "exact_identifier"
    )
    paths = tuple(
        signal for signal in structural_anchors if signal.classification == "path"
    )
    identifier_keys = {signal.value.casefold() for signal in identifiers}
    concepts = tuple(
        signal
        for signal in query.signals
        if signal.protected
        and signal.source == "identifier_derived"
        and signal.derived_from
        and signal.derived_from.casefold() in identifier_keys
    )
    if not structural_anchors and not concepts:
        return QueryIntentSupport(False, True, False, 0, 0, 1.0)

    matched_values = _candidate_matched_values(candidate)
    identifier_support_values = _candidate_identifier_support_values(candidate)
    matched_identifiers = tuple(
        signal.value
        for signal in identifiers
        if signal.value.casefold() in identifier_support_values
    )
    candidate_paths = {
        _query_support_path(candidate.source),
        _query_support_path(candidate.source_identity),
        _query_support_path(candidate.identity),
    }
    matched_paths = tuple(
        signal.value
        for signal in paths
        if _query_support_path(signal.value) in candidate_paths
    )
    matched_anchors = (*matched_identifiers, *matched_paths)
    matched_anchor_keys = {item.casefold() for item in matched_anchors}
    missing_anchors = tuple(
        signal.value
        for signal in structural_anchors
        if signal.value.casefold() not in matched_anchor_keys
    )
    exact_identifier_match = bool(matched_identifiers)
    explicit_path_match = bool(matched_paths)
    exact_match = exact_identifier_match or explicit_path_match

    matched = tuple(
        signal.value for signal in concepts if signal.value.casefold() in matched_values
    )
    missing = tuple(
        signal.value for signal in concepts if signal.value.casefold() not in matched_values
    )
    total = len(concepts)
    coverage = len(matched) / total if total else 0.0
    telemetry_available = bool(
        candidate.query_terms or candidate.observations or candidate.query_matches
    )
    if not telemetry_available and not explicit_path_match:
        return QueryIntentSupport(
            applicable=True,
            sufficient=False,
            exact_structural_match=False,
            protected_signals_total=total,
            protected_signals_matched=0,
            coverage_ratio=0.0,
            structural_anchors_total=len(structural_anchors),
            structural_anchors_matched=0,
            missing_signals=tuple(signal.value for signal in concepts),
            missing_structural_anchors=tuple(
                signal.value for signal in structural_anchors
            ),
            reason="provider_match_telemetry_unavailable",
        )
    complete_concept_coverage = total >= 2 and len(matched) == total
    structural_co_location: bool | None = None
    if candidate.query_matches:
        concept_values = {signal.value.casefold() for signal in concepts}
        structurally_matched = {
            item.signal.value.casefold()
            for item in candidate.query_matches
            if any(
                channel.startswith(("identifier_", "path_"))
                or channel == "technical_role"
                for channel in item.channels
            )
        }
        structural_co_location = concept_values <= structurally_matched
    sufficient = exact_match or (
        complete_concept_coverage and structural_co_location is True
    )
    reason = (
        "exact_structural_match"
        if exact_identifier_match
        else "explicit_path_match"
        if explicit_path_match
        else "protected_concepts_structurally_co_located"
        if sufficient and structural_co_location is True
        else "protected_concepts_covered"
        if sufficient
        else "protected_structural_anchor_missing"
        if structural_anchors and not concepts
        else "single_concept_requires_exact_match"
        if total < 2
        else "protected_concepts_not_structurally_co_located"
        if complete_concept_coverage and structural_co_location is not True
        else "protected_concepts_missing"
    )
    return QueryIntentSupport(
        applicable=True,
        sufficient=sufficient,
        exact_structural_match=exact_match,
        protected_signals_total=total,
        protected_signals_matched=len(matched),
        coverage_ratio=round(coverage, 4),
        structural_anchors_total=len(structural_anchors),
        structural_anchors_matched=len(matched_anchors),
        matched_signals=matched,
        missing_signals=missing,
        matched_structural_anchors=matched_anchors,
        missing_structural_anchors=missing_anchors,
        reason=reason,
    )


def _query_support_path(value: str) -> str:
    return value.replace("\\", "/").split("#", 1)[0].lstrip("./").casefold()


def _requires_structural_query_support(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
) -> bool:
    return (
        requirement.required
        and requirement.knowledge_type in {"code", "tests"}
        and candidate.source_type in {"repository_file", "code", "test", "configuration"}
    )


def _candidate_source_snapshot_key(
    candidate: EvidenceCandidate,
) -> tuple[str, str, str, str, str] | None:
    """Identify one immutable provider view of a canonical repository source."""

    revision = (candidate.revision or str(candidate.metadata.get("document_revision", ""))).strip()
    source_checksum = str(candidate.metadata.get("source_checksum", "")).strip()
    if not revision or not source_checksum:
        return None
    return (
        candidate.provider,
        candidate.source_identity,
        revision,
        source_checksum,
        candidate.knowledge_type,
    )


def _corroborated_direct_requirement_relationships(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
    *,
    corroborating_candidates: tuple[EvidenceCandidate, ...],
) -> tuple[tuple[EvidenceRelationship, str, str], ...]:
    """Ground direct test relations only when another canonical source proves the target."""

    if candidate.knowledge_type != "tests" or requirement.knowledge_type != "tests":
        return ()
    coordinates = _candidate_repository_coordinates(
        candidate,
        current_repository=None,
    )
    if coordinates is None or candidate.revision is None:
        return ()
    repository, _ = coordinates
    if not str(candidate.metadata.get("source_checksum", "")).strip():
        return ()

    corroborated: list[tuple[EvidenceRelationship, str, str]] = []
    for relationship in candidate.relationships:
        if relationship.type != "tests":
            continue
        reference, reason = _resolve_repository_relationship_target(
            candidate,
            relationship.target,
            current_repository=repository,
            current_revision=candidate.revision,
        )
        if reference is None or reason != "canonical_repository_target":
            continue
        eligible_targets = tuple(
            item
            for item in corroborating_candidates
            if item.provider == candidate.provider
            and item.source_identity != candidate.source_identity
            and item.knowledge_type == "code"
            and item.revision == candidate.revision
            and str(item.metadata.get("source_checksum", "")).strip()
        )
        matches, ambiguous_count = _filter_repository_source_candidates(
            eligible_targets,
            reference,
        )
        if ambiguous_count or not matches:
            continue
        target = min(matches, key=lambda item: item.id)
        corroborated.append((relationship, target.source_identity, target.id))
    return tuple(corroborated)


def _effective_requirement_capabilities(
    candidate: EvidenceCandidate,
    *,
    corroborating_candidates: tuple[EvidenceCandidate, ...],
) -> tuple[
    tuple[str, ...],
    dict[str, CapabilitySource],
    dict[str, tuple[str, ...]],
]:
    """Add only strong sibling-chunk capability proof from the same source snapshot."""

    local_capabilities, local_sources = _effective_candidate_capabilities(candidate)
    capabilities = set(local_capabilities)
    sources = dict(local_sources)
    corroboration: dict[str, list[str]] = {}
    source_key = _candidate_source_snapshot_key(candidate)
    if source_key is None:
        return tuple(sorted(capabilities)), sources, {}

    strong_sources = {"provider_declared", "provider_classification"}
    source_precedence = {
        "provider_declared": 0,
        "provider_classification": 1,
    }
    for sibling in corroborating_candidates:
        if _candidate_composition_key(sibling) == _candidate_composition_key(candidate):
            continue
        if _candidate_source_snapshot_key(sibling) != source_key:
            continue
        sibling_capabilities, sibling_sources = _effective_candidate_capabilities(sibling)
        for capability in sibling_capabilities:
            source = sibling_sources.get(capability)
            if source not in strong_sources:
                continue
            capabilities.add(capability)
            current = sources.get(capability)
            if current is None or (
                current in source_precedence
                and source_precedence[source] < source_precedence[current]
            ):
                sources[capability] = source
            corroboration.setdefault(capability, []).append(sibling.id)

    return (
        tuple(sorted(capabilities)),
        sources,
        {
            capability: tuple(sorted(set(candidate_ids)))
            for capability, candidate_ids in sorted(corroboration.items())
            if capability not in local_capabilities
        },
    )


def _effective_candidate_capabilities(
    candidate: EvidenceCandidate,
) -> tuple[tuple[str, ...], dict[str, CapabilitySource]]:
    if candidate.capabilities:
        return candidate.capabilities, dict(candidate.capability_sources)
    legacy = tuple(_unique(_string_values(candidate.metadata.get("capabilities", []))))
    return legacy, {item: "legacy_metadata" for item in legacy}


def _effective_requirement_alignment(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
    *,
    query_plan: ContextQueryPlan | None = None,
    retrieved_for_need: bool | None = None,
    causally_associated: bool | None = None,
    governed_grounding_refs: tuple[str, ...] = (),
    native_need_evaluation: bool = False,
) -> tuple[float | None, str | None]:
    if governed_grounding_refs:
        return 1.0, "governed_grounding_evidence"
    if candidate.exact_reference and (
        not native_need_evaluation
        or bool(causally_associated)
        or query_plan is not None
        and _candidate_resolves_plan_reference(candidate, query_plan)
    ):
        return 1.0, "explicit_reference"
    compatible = tuple(
        relationship
        for relationship in candidate.resolved_via_relationships
        if _relationship_supports_requirement(relationship.type, requirement)
    )
    if compatible and (not native_need_evaluation or bool(causally_associated)):
        relationship = max(
            compatible,
            key=lambda item: (item.confidence, item.type, item.target),
        )
        return min(1.0, max(0.0, relationship.confidence)), f"relationship:{relationship.type}"
    if query_plan is not None and query_plan.schema_version >= 2:
        grouped_alignment = _grouped_query_alignment(candidate, query_plan)
        if grouped_alignment is not None:
            return grouped_alignment, "query_signal_groups"
    if query_plan is not None and not retrieved_for_need:
        overlap = _query_overlap_score(candidate, query_plan.query)
        if overlap > 0.0:
            return (
                min(candidate.query_alignment_score, overlap)
                if candidate.query_alignment_score is not None
                else overlap,
                "reusable_query_overlap",
            )
        return None, None
    if candidate.query_alignment_score is not None:
        return candidate.query_alignment_score, "query_alignment"
    return None, None


def _candidate_matched_values(candidate: EvidenceCandidate) -> set[str]:
    values = {item.casefold() for item in candidate.query_terms}
    values.update(item.value.casefold() for item in candidate.observations)
    values.update(item.signal.value.casefold() for item in candidate.query_matches)
    values.update(
        value.casefold()
        for item in candidate.query_matches
        for value in item.matched_values
    )
    return values


def _candidate_identifier_support_values(candidate: EvidenceCandidate) -> set[str]:
    values = {item.casefold() for item in candidate.query_terms}
    values.update(
        item.value.casefold()
        for item in candidate.observations
        if item.category == "identifier"
    )
    for query_match in candidate.query_matches:
        if not any(channel.startswith("identifier_") for channel in query_match.channels):
            continue
        values.add(query_match.signal.value.casefold())
        values.update(item.casefold() for item in query_match.matched_values)
    return values


def _candidate_signal_support_values(
    candidate: EvidenceCandidate,
    signal: QuerySignal,
) -> set[str]:
    if signal.classification == "exact_identifier":
        return _candidate_identifier_support_values(candidate)
    if signal.classification == "path":
        values = {
            item.value.casefold()
            for item in candidate.observations
            if item.category == "path"
        }
        values.update(
            item.casefold()
            for query_match in candidate.query_matches
            if any(channel.startswith("path_") for channel in query_match.channels)
            for item in (
                query_match.signal.value,
                *query_match.matched_values,
            )
        )
        return values
    if signal.classification == "direct_reference":
        values = {
            item.value.casefold()
            for item in candidate.observations
            if item.category == "reference"
        }
        values.update(
            item.casefold()
            for query_match in candidate.query_matches
            if any(channel.startswith("reference_") for channel in query_match.channels)
            for item in (
                query_match.signal.value,
                *query_match.matched_values,
            )
        )
        return values
    return _candidate_matched_values(candidate)


def _candidate_observed_identifier_values(candidate: EvidenceCandidate) -> set[str]:
    return {
        item.value.casefold()
        for item in candidate.observations
        if item.category == "identifier"
        and item.subtype
        in {"symbol", "lexical_identifier", "content_identifier"}
        and item.source_ref == candidate.source_identity
    }


def _query_signal_match_strength(
    candidate: EvidenceCandidate,
    signal: QuerySignal,
    *,
    require_match_evidence: bool = False,
) -> float:
    matches = tuple(
        item
        for item in candidate.query_matches
        if item.signal.type == signal.type
        and item.signal.value.casefold() == signal.value.casefold()
    )
    if matches:
        normalized = tuple(
            cast(
                float,
                item.normalized_contribution
                if item.normalized_contribution is not None
                else item.strength,
            )
            for item in matches
            if item.normalized_contribution is not None or item.strength is not None
        )
        if normalized:
            return max(normalized)
        if require_match_evidence:
            return 0.0
    elif require_match_evidence:
        return 0.0
    if signal.value.casefold() not in _candidate_signal_support_values(
        candidate, signal
    ):
        return 0.0
    if signal.type in {"exact", "reference"}:
        return 1.0
    if candidate.query_alignment_score is not None:
        return candidate.query_alignment_score
    return max(0.0, min(1.0, signal.weight))


def _grouped_query_alignment(
    candidate: EvidenceCandidate,
    plan: ContextQueryPlan,
) -> float | None:
    """Evaluate explicit Need branches without upgrading planner hints to authority.

    QuerySignal.protected is a retention/planning property, not an evidence
    authority grant. Planner-inferred semantic aliases may guide retrieval and
    ranking, including conjunctive identifier-derived groups, but once a
    follow-up plan contains grounded observed-repository pivots they cannot be
    combined with those pivots to fabricate Need satisfaction.

    Authority-bearing Need groups are lifecycle-owned requested identifiers and
    v3 ContextNeed-subject semantics (explicit references are handled before
    grouped alignment). The latter has stricter candidate-specific match
    evidence requirements and never contributes grounding. Relationship/governed
    evidence is also handled before this function. If a follow-up has observed
    pivots but no authority-bearing Need group, grouped alignment fails closed
    at 0.0 while the same signals remain available for retrieval, diagnostics,
    and subsequent relationship-aware refinement.
    """

    if not plan.signal_groups:
        return None
    authority_need_scores: list[float] = []
    planner_need_scores: list[float] = []
    observed_only_scores: list[float] = []
    for group in plan.signal_groups:
        provenance_kinds = {
            plan.signal_provenance[index].knowledge_kind
            for index in group.signal_indexes
        }
        need_semantic_group = provenance_kinds == {"context_need_semantic"}
        strengths = tuple(
            _query_signal_match_strength(
                candidate,
                plan.query.signals[index],
                require_match_evidence=need_semantic_group,
            )
            for index in group.signal_indexes
        )
        score = min(strengths) if group.operator == "all" else max(strengths)
        if provenance_kinds == {"observed_repository"}:
            observed_only_scores.append(score)
            continue
        if provenance_kinds.intersection(
            {"requested_identifier", "context_need_semantic"}
        ):
            authority_need_scores.append(score)
        else:
            planner_need_scores.append(score)
    if authority_need_scores:
        return max(authority_need_scores)
    if observed_only_scores:
        return 0.0
    if planner_need_scores:
        return max(planner_need_scores)
    return None


def _query_overlap_score(candidate: EvidenceCandidate, query: ContextQuery) -> float:
    expected = {
        signal.value.casefold()
        for signal in query.signals
        if signal.type in {"exact", "semantic"}
    }
    if not expected:
        expected = {
            item.casefold() for item in (*query.exact_terms, *query.semantic_terms)
        }
    if not expected:
        return 0.0
    return len(expected.intersection(_candidate_matched_values(candidate))) / len(expected)


def _relationship_navigation_priority(
    relationship: EvidenceRelationship,
    query: ContextQuery,
) -> tuple[int, float, str, str]:
    """Prefer Need-affine structural targets without granting them authority."""

    target = relationship.target.casefold()
    affinity = sum(
        1
        for signal in query.signals
        if signal.type in {"exact", "semantic"}
        and len(signal.value.strip()) >= 3
        and signal.value.casefold() in target
    )
    return (
        -affinity,
        -relationship.confidence,
        relationship.type,
        target,
    )


def _candidate_has_compatible_relationship(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
) -> bool:
    return any(
        _relationship_supports_requirement(item.type, requirement)
        for item in candidate.resolved_via_relationships
    )


def _candidate_resolves_plan_reference(
    candidate: EvidenceCandidate,
    plan: ContextQueryPlan,
) -> bool:
    return candidate.exact_reference and candidate.source_identity in {
        item.source_ref for item in plan.query.references
    }


def _evaluate_need_grounding(
    candidate: EvidenceCandidate,
    requirement: EvidenceRequirement,
    *,
    query_plan: ContextQueryPlan | None,
    causally_associated: bool | None,
    governed_grounding_refs: tuple[str, ...],
    native_need_evaluation: bool,
) -> tuple[bool, tuple[str, ...], str]:
    if governed_grounding_refs:
        return True, governed_grounding_refs, "governed_reusable_evidence"
    compatible_relationships = tuple(
        item
        for item in candidate.resolved_via_relationships
        if _relationship_supports_requirement(item.type, requirement)
    )
    if compatible_relationships and bool(causally_associated):
        return (
            True,
            tuple(
                _unique(
                    item.discovered_from or item.target
                    for item in compatible_relationships
                )
            ),
            "compatible_relationship",
        )
    if query_plan is None:
        if native_need_evaluation:
            return False, (), "no_need_specific_evidence_support"
        return True, (), "legacy_evaluation"
    if _candidate_resolves_plan_reference(candidate, query_plan):
        return True, (candidate.source_identity,), "explicit_reference_resolution"
    matched_values = _candidate_matched_values(candidate)
    observed_identifier_values = _candidate_observed_identifier_values(candidate)
    grounded_signal_sources: list[str] = []
    self_originated_repository_observation = False
    for signal, provenance in zip(
        query_plan.query.signals,
        query_plan.signal_provenance,
        strict=True,
    ):
        candidate_values = (
            observed_identifier_values
            if provenance.knowledge_kind == "observed_repository"
            else matched_values
        )
        if provenance.grounding != "grounded" or signal.value.casefold() not in candidate_values:
            continue
        grounding_source = (
            provenance.grounding_evidence_ref or provenance.source_ref
        )
        if (
            provenance.knowledge_kind == "observed_repository"
            and grounding_source == candidate.source_identity
        ):
            self_originated_repository_observation = True
            continue
        grounded_signal_sources.append(grounding_source)
    independent_grounding_sources = tuple(_unique(grounded_signal_sources))
    if independent_grounding_sources:
        return (
            True,
            independent_grounding_sources,
            "grounded_query_signal_observed",
        )
    requested_identifiers = tuple(
        signal.value
        for signal, provenance in zip(
            query_plan.query.signals,
            query_plan.signal_provenance,
            strict=True,
        )
        if provenance.knowledge_kind == "requested_identifier"
        and provenance.grounding == "ungrounded"
    )
    if requested_identifiers:
        observed = tuple(
            item
            for item in requested_identifiers
            if item.casefold() in observed_identifier_values
        )
        if observed:
            return True, (candidate.source_identity,), "requested_identifier_observed"
    if self_originated_repository_observation:
        return False, (), "observed_repository_self_grounding_rejected"
    return (
        False,
        (),
        "requested_identifier_not_observed"
        if requested_identifiers
        else "no_need_specific_evidence_support",
    )


def _relationship_supports_requirement(
    relationship_type: str,
    requirement: EvidenceRequirement,
) -> bool:
    if relationship_type == "implements":
        return "implementation" in requirement.capabilities
    if relationship_type in {"tests", "tested_by"}:
        return requirement.knowledge_type == "tests" or "tests" in requirement.capabilities
    return False


def _provider_supports_requirement(
    definition: ContextProviderDefinition,
    requirement: EvidenceRequirement,
) -> bool:
    capabilities = set(definition.capabilities)
    return (
        definition.supports("targeted")
        and requirement.knowledge_type in capabilities
        and (
            not requirement.capabilities
            or bool(set(requirement.capabilities).intersection(capabilities))
        )
    )


def _coverage_failure_reason(
    *,
    requirement: EvidenceRequirement,
    found: int,
    selected: int,
    provider_results: tuple[ContextProviderResult, ...],
    providers_attempted: tuple[str, ...],
) -> str:
    if not providers_attempted:
        return "provider_not_capable"
    relevant_results = [
        item for item in provider_results if item.provider in providers_attempted
    ]
    if relevant_results and all(
        item.status in {"unavailable", "blocked", "skipped"} for item in relevant_results
    ):
        return "provider_unavailable"
    artifact_statuses = [
        str(record.get("status"))
        for result in relevant_results
        for record in _mapping_values(result.metadata.get("artifacts_consulted", []))
    ]
    if artifact_statuses and all(item == "stale" for item in artifact_statuses):
        return "artifact_stale"
    if artifact_statuses and all(item == "missing" for item in artifact_statuses):
        return "artifact_missing"
    if found == 0:
        return "no_evidence_found"
    if selected < requirement.minimum_relevant and found >= requirement.minimum_relevant:
        return "discarded_globally"
    return "below_minimum_relevant"


def _source_ref(candidate: EvidenceCandidate) -> str:
    canonical = candidate.source_ref or candidate.source
    if candidate.line_start is None:
        return canonical
    if candidate.line_end is None or candidate.line_end == candidate.line_start:
        return f"{canonical}:{candidate.line_start}"
    return f"{canonical}:{candidate.line_start}-{candidate.line_end}"


def _merge_metadata(left: dict[str, object], right: dict[str, object]) -> dict[str, object]:
    merged = dict(left)
    for key, value in right.items():
        if key in {"symbols", "categories", "semantic_types", "relationships"}:
            existing = merged.get(key, [])
            values = [*_list_values(existing), *_list_values(value)]
            merged[key] = _dedupe_json_values(values)
        else:
            merged.setdefault(key, value)
    return merged


def _dedupe_json_values(values: list[object]) -> list[object]:
    seen: set[str] = set()
    result: list[object] = []
    for value in values:
        key = json.dumps(value, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _string_values(value: object) -> list[str]:
    return [str(item) for item in _list_values(value)]


def _mapping_values(value: object) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for item in _list_values(value):
        if isinstance(item, dict):
            result.append({str(key): nested for key, nested in item.items()})
    return result


def _list_values(value: object) -> list[object]:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _float_value(value: object) -> float:
    return float(str(value))


def _positive_int(data: dict[str, object], key: str, default: int) -> int:
    value = int(str(data.get(key, default)))
    if value < 1:
        raise ValueError(f"{key} must be positive")
    return value


def _non_negative_int(data: dict[str, object], key: str, default: int) -> int:
    value = int(str(data.get(key, default)))
    if value < 0:
        raise ValueError(f"{key} must be non-negative")
    return value


def _bounded_float(value: object, name: str) -> float:
    parsed = _float_value(value)
    if not 0.0 <= parsed <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return parsed


def _setting_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes", "on"}
    return bool(value)


def _unique(values: Iterable[object] | str) -> list[str]:
    iterable: Iterable[object] = [values] if isinstance(values, str) else values
    return list(dict.fromkeys(str(item) for item in iterable if str(item).strip()))


def _count_by(
    values: Iterable[EvidenceCandidate], key: Callable[[EvidenceCandidate], str]
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in values:
        rendered = key(item)
        counts[rendered] = counts.get(rendered, 0) + 1
    return counts


def _sum_by(
    values: Iterable[EvidenceCandidate],
    *,
    key: Callable[[EvidenceCandidate], str],
    value: Callable[[EvidenceCandidate], int],
) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in values:
        rendered = key(item)
        totals[rendered] = totals.get(rendered, 0) + value(item)
    return totals


def _detect_conflicts(
    candidates: Iterable[EvidenceCandidate],
) -> tuple[dict[str, object], ...]:
    grouped: dict[tuple[str, str], list[EvidenceCandidate]] = {}
    for item in candidates:
        canonical_key = str(item.metadata.get("canonical_key") or item.source_identity)
        representation_key = _conflict_representation_key(item, canonical_key)
        grouped.setdefault((canonical_key, representation_key), []).append(item)
    conflicts: list[dict[str, object]] = []
    for (canonical_key, representation_key), items in grouped.items():
        variants = {item.checksum or content_checksum(item.content) for item in items}
        if len(variants) < 2:
            continue
        conflicts.append(
            {
                "type": "potential_conflict",
                "canonical_key": canonical_key,
                "representation_key": representation_key,
                "source_refs": [item.identity for item in items],
                "variants": [
                    {
                        "provider": item.provider,
                        "source_ref": item.identity,
                        "revision": item.revision,
                        "checksum": item.checksum or content_checksum(item.content),
                    }
                    for item in items
                ],
            }
        )
    return tuple(conflicts)


def _conflict_representation_key(
    candidate: EvidenceCandidate,
    canonical_key: str,
) -> str:
    claim_key = str(candidate.metadata.get("claim_key", "")).strip()
    if claim_key:
        return f"claim:{claim_key}"
    slice_ref = str(candidate.metadata.get("slice_ref", "")).strip()
    if slice_ref:
        return f"slice:{slice_ref}"
    if candidate.line_start is not None or candidate.line_end is not None:
        return f"lines:{candidate.line_start or 0}-{candidate.line_end or 0}"
    section = str(candidate.metadata.get("section", "")).strip()
    if section:
        return f"section:{section}"
    return f"document:{canonical_key}"


def _ensure_builtin_adapters() -> None:
    from agentsorch.context.providers.github_issues import GitHubIssuesProvider
    from agentsorch.knowledge.search import (
        KnowledgeSearchProvider,
        LegacyLocalSemanticCodeProvider,
    )
    from agentsorch.knowledge.repository.knowledge_provider import RepositoryKnowledgeProvider

    if "local-semantic-code" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(LegacyLocalSemanticCodeProvider())
    if "knowledge-search" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(KnowledgeSearchProvider())
    if "github-issues" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(GitHubIssuesProvider())
    if "repository-knowledge" not in _PROVIDER_ADAPTERS:
        register_context_provider_adapter(RepositoryKnowledgeProvider())


def _utc_now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


_STOP_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "be",
    "by",
    "do",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "with",
    "without",
    "should",
    "de",
    "da",
    "das",
    "dos",
    "e",
    "em",
    "na",
    "nas",
    "no",
    "nos",
    "o",
    "os",
    "para",
    "por",
    "que",
    "com",
    "sem",
    "uma",
    "um",
    "este",
    "esta",
    "existente",
    "projeto",
    "repository",
    "repositório",
    "implemente",
    "implement",
    "respeite",
}

_GENERIC_QUERY_TERMS = {
    "consultar",
    "consulta",
    "deve",
    "deverá",
    "get",
    "implemente",
    "implement",
    "only",
    "permitir",
    "permite",
    "read",
    "readonly",
    "should",
}

_GITHUB_ISSUE_URL_RE = re.compile(
    r"https?://github\.com/(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/(?P<number>\d+)",
    re.IGNORECASE,
)
_GITHUB_ISSUE_CANONICAL_RE = re.compile(
    r"github://(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/(?P<number>\d+)",
    re.IGNORECASE,
)
_GITHUB_ISSUE_QUALIFIED_RE = re.compile(
    r"(?<![\w/])(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>\d+)"
)
_GITHUB_ISSUE_SHORT_RE = re.compile(r"(?<![\w/])#(?P<number>\d+)\b")
_JIRA_REFERENCE_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,15}-\d+\b")
_ADR_REFERENCE_RE = re.compile(r"\bADR[- :]?(?P<number>\d+)\b", re.IGNORECASE)
_CONFLUENCE_REFERENCE_RE = re.compile(r"\bCONFLUENCE:(?P<number>\d+)\b", re.IGNORECASE)
_GITHUB_REMOTE_RE = re.compile(
    r"(?:github\.com[:/])(?P<repository>[^/\s]+/[^/\s]+?)(?:\.git)?$",
    re.IGNORECASE,
)
