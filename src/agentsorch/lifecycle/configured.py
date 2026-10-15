"""Generic configured runtime for lifecycle Slice 01.

This module deliberately knows only contract references and configuration.  It
does not contain organization/lifecycle/stage/artifact vocabulary.  Slice 0's
small ``StageResolutionRegistry`` remains supported in its own compatibility
path; this is the production-shaped configuration path for the first slice.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import yaml

from agentsorch.context import (
    ContextItem,
    ContextProjectionPolicy,
    ContextProjector,
    ProjectionRetentionDependency,
)
from agentsorch.context.resolution import (
    ContextFollowUpPlanner,
    ContextFollowUpPolicy,
    ContextNeedScope,
    ContextNeedSemantics,
    ContextNeedSatisfactionRequirements,
    ContextQueryPlan,
    ContextResolutionInput,
    ContextResolutionReport,
    ContextResolutionRequirement,
    ContextResolver,
    EvidenceCandidate,
    QueryPlanningInput,
    ReusableEvidenceNeedAssociation,
)
from agentsorch.context.query.durability import (
    PersistedContextQueryPlan,
    persist_context_query_plan,
)
from agentsorch.execution.mutable import MutableSourceRequest, MutablePolicyViolation
from agentsorch.lifecycle.mutable_execution import (
    execute_mutable_proposal,
    handoff_evidence,
    handoff_inputs,
    recover_staged_mutable_execution,
    restricted_resolver,
)
from agentsorch.lifecycle.unit_input_compatibility import equivalent_unit_inputs
from agentsorch.lifecycle.assessment_evidence import input_evidence, evaluate_assessment_predicate

from agentsorch.lifecycle.implementation_validation import (
    run_configured_validations,
    ConfiguredValidationRunner,
    accept_mutable_proposal,
)
from agentsorch.context.query.strategies import (
    DeterministicQueryPlanningStrategy,
    QueryPlanningStrategyProtocol,
)
from agentsorch.contracts import Decision, Demand, ExecutionResult, content_checksum, stable_id
from agentsorch.execution.governed import GovernedExecutionRuntime, allocate_execution
from agentsorch.lifecycle import (
    ArtifactCandidate,
    ArtifactContract,
    CapabilityBinding,
    EntryRequirement,
    ExecutionContextEnvelope,
    GateDefinition,
    Gap,
    GateEvaluation,
    ImplementationUnit,
    LifecycleDefinition,
    SourceArtifact,
    StageDefinition,
    StageInstance,
    StageOutcome,
    TransitionDefinition,
    TransitionResolver,
    ValidationReport,
)
from agentsorch.lifecycle.execution_attempts import (
    ExecutionAttempt,
    ExecutionAttemptPolicy,
    ExecutionAttemptStore,
    execute_with_heartbeat,
)
from agentsorch.lifecycle.runtime import LifecycleExecutor
from agentsorch.lifecycle.canonical import validate_canonical_contract
from agentsorch.lifecycle.recovery import ConfiguredLifecycleRecoveryMixin
from agentsorch.lifecycle.state import (
    CanonicalDemandState,
    CurrentApplicabilityConflictError,
    DemandMutationLock,
    DemandRepository,
)
from agentsorch.state import StateConflictError


CONTEXT_NEED_STATUSES = frozenset(
    {"pending", "satisfied", "partially_satisfied", "unresolved", "waived"}
)


def _mapping(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _strings(value: object) -> tuple[str, ...]:
    return tuple(str(item) for item in value) if isinstance(value, (list, tuple)) else ()


def _non_mutable_effective_permissions(policy: ExecutionPolicy) -> dict[str, bool]:
    """Compile non-mutable policy capabilities into explicit executor permissions."""

    required = set(policy.required_capabilities)
    return {
        "workspace_read": "source-inspection" in required
        or "inspect-targeted-source" in required,
        "workspace_write": False,
        "shell": False,
        "network": False,
        "direct_web_tools": False,
        "external_directories": False,
        "plugins": False,
        "mcp": False,
        "persistent_sessions": False,
        "subagents": False,
    }


def _explicit_context_need_refs(provenance: Mapping[str, object]) -> tuple[str, ...]:
    """Read only explicit governed Need refs; never infer them from evidence facts."""

    refs: list[str] = []
    singular = provenance.get("context_need_ref")
    if isinstance(singular, str) and singular.strip():
        refs.append(singular)
    plural = provenance.get("context_need_refs")
    if isinstance(plural, (list, tuple)):
        refs.extend(
            item for item in plural if isinstance(item, str) and item.strip()
        )
    return tuple(dict.fromkeys(refs))


def _mappings(value: object) -> tuple[dict[str, object], ...]:
    return tuple(_mapping(item) for item in value) if isinstance(value, (list, tuple)) else ()


def _schema_version(mapping: Mapping[str, object]) -> int:
    raw = mapping.get("schema_version", 1)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise ValueError("schema_version must be a positive integer")
    return raw


def _validated_yaml_list(path: Path, schema_name: str) -> tuple[dict[str, object], ...]:
    values = _yaml_list(path)
    for item in values:
        validate_canonical_contract(
            schema_name,
            item,
            version=_schema_version(item),
        )
    return values


def _contract_parts(reference: str) -> tuple[str, int]:
    identifier, separator, version = reference.rpartition("@")
    if not separator or not identifier or not version.isdecimal() or int(version) < 1:
        raise ValueError(f"contract reference must be id@positive-version: {reference!r}")
    return identifier, int(version)


@dataclass(frozen=True)
class RoleProfile:
    """Versioned organization function used for context/projection defaults."""

    id: str
    version: int
    purpose: str
    context_need_kinds: tuple[str, ...]
    default_discovery: str = "guided"
    default_budget: int = 8_000

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError("RoleProfile version must be positive")
        if self.default_budget < 1:
            raise ValueError("RoleProfile default budget must be positive")
        if self.default_discovery not in {"none", "restricted", "guided", "exploratory"}:
            raise ValueError("RoleProfile default discovery is invalid")

    @property
    def ref(self) -> str:
        """Return the versioned reference."""
        return f"{self.id}@{self.version}"

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> RoleProfile:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            version=int(str(data.get("version", 1))),
            purpose=str(data["purpose"]),
            context_need_kinds=_strings(data.get("context_need_kinds", [])),
            default_discovery=str(data.get("default_discovery", "guided")),
            default_budget=int(str(data.get("default_budget", 8_000))),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {
            "schema_version": 2,
            "id": self.id,
            "version": self.version,
            "purpose": self.purpose,
            "context_need_kinds": list(self.context_need_kinds),
            "default_discovery": self.default_discovery,
            "default_budget": self.default_budget,
        }


@dataclass(frozen=True)
class MutableExecutionPolicy:
    """Organization-owned field mapping and explicit isolated parallel permission."""

    handoff_contract_ref: str
    scope_field: str
    change_targets_field: str
    change_refs_field: str
    allow_isolated_parallel: bool
    result_boundary: str = "proposal"

    def __post_init__(self) -> None:
        if not all((self.handoff_contract_ref, self.scope_field,
                    self.change_targets_field, self.change_refs_field)):
            raise ValueError("mutable policy requires explicit artifact field mapping")
        if self.result_boundary != "proposal":
            raise ValueError("mutable execution currently stops at proposal")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> MutableExecutionPolicy:
        """Create an instance from a mapping."""
        parallel = data.get("allow_isolated_parallel")
        if not isinstance(parallel, bool):
            raise ValueError("mutable parallel permission must be explicit")
        return cls(
            handoff_contract_ref=str(data["handoff_contract_ref"]),
            scope_field=str(data["scope_field"]),
            change_targets_field=str(data["change_targets_field"]),
            change_refs_field=str(data["change_refs_field"]),
            allow_isolated_parallel=parallel,
            result_boundary=str(data["result_boundary"]),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self)


@dataclass(frozen=True)
class ExecutionPolicy:
    """Organization-owned binding selection and external-attempt policy."""

    id: str
    selection: str
    eligible_binding_refs: tuple[str, ...]
    required_capabilities: tuple[str, ...] = ()
    preferred_binding_refs: tuple[str, ...] = ()
    validations: tuple[dict[str, object], ...] = ()
    schema_version: int = 1
    attempt_policy: ExecutionAttemptPolicy | None = None
    mutable_execution: MutableExecutionPolicy | None = None

    def __post_init__(self) -> None:
        if self.selection not in {"required", "preferred_with_fallback", "capability_based"}:
            raise ValueError("ExecutionPolicy selection is invalid")
        if not self.eligible_binding_refs:
            raise ValueError("ExecutionPolicy requires eligible bindings")
        if self.selection == "required" and len(self.eligible_binding_refs) != 1:
            raise ValueError("required ExecutionPolicy must name exactly one binding")
        if not set(self.preferred_binding_refs).issubset(self.eligible_binding_refs):
            raise ValueError("preferred bindings must be eligible")
        if self.schema_version not in {1, 2, 3}:
            raise ValueError("unsupported ExecutionPolicy schema version")
        if self.schema_version == 1 and self.attempt_policy is not None:
            raise ValueError("v1 ExecutionPolicy cannot carry attempt policy")
        if self.schema_version >= 2 and self.attempt_policy is None:
            raise ValueError("v2 ExecutionPolicy requires attempt policy")
        if (self.schema_version == 3) != (self.mutable_execution is not None):
            raise ValueError("mutable execution requires explicit ExecutionPolicy v3")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ExecutionPolicy:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 1)))
        raw_attempt = data.get("attempt_policy")
        return cls(
            id=str(data["id"]),
            selection=str(data["selection"]),
            eligible_binding_refs=_strings(data.get("eligible_binding_refs", [])),
            preferred_binding_refs=_strings(data.get("preferred_binding_refs", [])),
            required_capabilities=_strings(data.get("required_capabilities", [])),
            validations=_mappings(data.get("validations", [])),
            schema_version=schema_version,
            attempt_policy=(
                ExecutionAttemptPolicy.from_mapping(raw_attempt)
                if raw_attempt is not None
                else None
            ),
            mutable_execution=(MutableExecutionPolicy.from_mapping(_mapping(data["mutable_execution"]))
                               if data.get("mutable_execution") is not None else None),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        result: dict[str, object] = {
            "schema_version": self.schema_version,
            "id": self.id,
            "selection": self.selection,
            "eligible_binding_refs": list(self.eligible_binding_refs),
            "preferred_binding_refs": list(self.preferred_binding_refs),
            "required_capabilities": list(self.required_capabilities),
            "validations": list(self.validations),
        }
        if self.attempt_policy is not None:
            result["attempt_policy"] = self.attempt_policy.to_mapping()
        if self.mutable_execution is not None:
            result["mutable_execution"] = self.mutable_execution.to_mapping()
        return result


@dataclass(frozen=True)
class ContextNeed:
    """Lossless canonical knowledge delta backed by EvidenceRequirement semantics."""

    id: str
    demand_id: str
    lifecycle_instance_id: str
    stage_instance_id: str
    kind: str
    requirement: str
    status: str = "pending"
    evidence_refs: tuple[str, ...] = ()
    derivation: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)
    schema_version: int = 2
    semantics: ContextNeedSemantics | None = None

    def __post_init__(self) -> None:
        if self.schema_version not in {2, 3, 4}:
            raise ValueError("ContextNeed schema_version must be 2, 3 or 4")
        if self.requirement not in {"required", "optional"}:
            raise ValueError("ContextNeed requirement must be required or optional")
        if self.status not in CONTEXT_NEED_STATUSES:
            raise ValueError("ContextNeed status is not canonical")
        if self.schema_version == 2 and self.semantics is not None:
            raise ValueError("ContextNeed v2 cannot carry typed semantics")
        if self.schema_version in {3, 4} and self.semantics is None:
            raise ValueError("ContextNeed v3/v4 requires typed semantics")
        if (
            self.schema_version in {2, 3}
            and self.semantics is not None
            and self.semantics.satisfaction.proof_expectation is not None
        ):
            raise ValueError("ContextNeed v2/v3 cannot carry v4 proof expectations")
        if (
            self.schema_version == 4
            and self.semantics is not None
            and self.semantics.satisfaction.proof_expectation is None
        ):
            raise ValueError("ContextNeed v4 requires a governed proof expectation")

    def resolution_requirement(self, *, scope_ref: str = "") -> ContextResolutionRequirement:
        """Return the governed context-resolution requirement."""
        explicit = (
            self.semantics.satisfaction.evidence_requirement(
                requirement_id=self.id,
                knowledge_type=self.kind,
                required=self.requirement == "required",
            )
            if self.semantics is not None
            else None
        )
        return ContextResolutionRequirement(
            id=self.id,
            knowledge_type=self.kind,
            required=self.requirement == "required",
            stage_instance_ref=self.stage_instance_id,
            scope_ref=(
                self.semantics.scope.scope_ref
                if self.semantics is not None
                and self.semantics.scope.scope_ref
                else scope_ref
            ),
            derivation=self.derivation,
            provenance=self.provenance,
            need_semantics=self.semantics,
            resolution_requirement=explicit,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ContextNeed:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 2)))
        raw_semantics = data.get("semantics")
        return cls(
            id=str(data["id"]),
            demand_id=str(data["demand_id"]),
            lifecycle_instance_id=str(data["lifecycle_instance_id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            kind=str(data["kind"]),
            requirement=str(data["requirement"]),
            status=str(data.get("status", "pending")),
            evidence_refs=_strings(data.get("evidence_refs", [])),
            derivation=_mapping(data.get("derivation", {})),
            provenance=_mapping(data.get("provenance", {})),
            schema_version=schema_version,
            semantics=(
                ContextNeedSemantics.from_mapping(raw_semantics)
                if raw_semantics is not None
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "schema_version": self.schema_version,
            "id": self.id,
            "demand_id": self.demand_id,
            "lifecycle_instance_id": self.lifecycle_instance_id,
            "stage_instance_id": self.stage_instance_id,
            "kind": self.kind,
            "requirement": self.requirement,
            "status": self.status,
            "evidence_refs": list(self.evidence_refs),
            "derivation": self.derivation,
            "provenance": self.provenance,
        }
        if self.schema_version in {3, 4}:
            assert self.semantics is not None
            mapping["semantics"] = self.semantics.to_mapping()
        return mapping


@dataclass(frozen=True)
class ImplementationUnitCandidate:
    """Runtime-owned proposal derived from a validated discovery Artifact."""

    id: str
    scope: str
    depends_on: tuple[str, ...] = ()
    repository_ref: str | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ImplementationUnitCandidate:
        """Create an instance from a mapping."""
        repository_ref = data.get("repository_ref")
        return cls(
            id=str(data.get("id", "")).strip(),
            scope=str(data.get("scope", "")).strip(),
            depends_on=_strings(data.get("depends_on", [])),
            repository_ref=(
                str(repository_ref).strip() if repository_ref is not None else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        result: dict[str, object] = {
            "id": self.id,
            "scope": self.scope,
            "depends_on": list(self.depends_on),
        }
        if self.repository_ref:
            result["repository_ref"] = self.repository_ref
        return result

@dataclass(frozen=True)
class HumanInput:
    """Represent governed human-provided context."""
    id: str
    context_need_id: str
    source_ref: str
    checksum: str
    provenance: dict[str, object]
    content_ref: str = ""

    @classmethod
    def create(
        cls, *, context_need_id: str, source_ref: str, content: str, provenance: Mapping[str, object]
    ) -> HumanInput:
        """Create a validated instance."""
        canonical = {
            "context_need_id": context_need_id,
            "source_ref": source_ref,
            "content": content,
            "provenance": _mapping(provenance),
        }
        return cls(
            id=stable_id("human-input", canonical),
            context_need_id=context_need_id,
            source_ref=source_ref,
            checksum=content_checksum(canonical),
            provenance=_mapping(provenance),
            content_ref=f"human-inputs/{stable_id('human-input', canonical)}.json",
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self)


@dataclass(frozen=True)
class AdmissionEvaluation:
    """Represent the result of lifecycle admission."""
    id: str
    demand_id: str
    lifecycle_id: str
    lifecycle_version: int
    lifecycle_checksum: str
    source_refs: tuple[dict[str, object], ...]
    outcome: str
    reason_codes: tuple[str, ...]
    provenance: dict[str, object]
    checksum: str

    @classmethod
    def create(
        cls,
        *,
        demand: Demand,
        lifecycle: LifecycleDefinition,
        sources: tuple[SourceArtifact, ...],
        outcome: str,
        reason_codes: tuple[str, ...],
    ) -> AdmissionEvaluation:
        """Create a validated instance."""
        source_refs = tuple(
            {
                "id": source.id,
                "type": source.type,
                "contract_version": source.contract_version,
                "source": source.source,
                "revision": source.revision,
                "checksum": source.checksum,
                "media_type": source.media_type,
                "content_ref": source.content_ref,
                "provenance": source.provenance,
            }
            for source in sources
        )
        canonical = {
            "demand_id": demand.id,
            "lifecycle_id": lifecycle.id,
            "lifecycle_version": lifecycle.version,
            "lifecycle_checksum": lifecycle.checksum,
            "source_refs": source_refs,
            "outcome": outcome,
            "reason_codes": reason_codes,
        }
        return cls(
            id=stable_id("entry-evaluation", canonical),
            demand_id=demand.id,
            lifecycle_id=lifecycle.id,
            lifecycle_version=lifecycle.version,
            lifecycle_checksum=lifecycle.checksum,
            source_refs=source_refs,
            outcome=outcome,
            reason_codes=reason_codes,
            provenance={"causation": "lifecycle-admission"},
            checksum=content_checksum(canonical),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {**asdict(self), "source_refs": list(self.source_refs), "reason_codes": list(self.reason_codes)}


class AdmissionStore:
    """Minimal pre-aggregate audit record; it never creates lifecycle state."""

    def __init__(self, workspace: Path, demand_id: str) -> None:
        """Initialize the AdmissionStore."""
        self.directory = workspace.resolve() / ".agentsorch" / "demands" / demand_id
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "admission.jsonl"

    def record(self, evaluation: AdmissionEvaluation) -> AdmissionEvaluation:
        """Record the supplied governed value."""
        with DemandMutationLock(self.directory):
            existing = self.read_all()
            if any(item.id == evaluation.id for item in existing):
                return evaluation
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(evaluation.to_mapping(), sort_keys=True) + "\n")
        return evaluation

    def read_all(self) -> tuple[AdmissionEvaluation, ...]:
        """Return all persisted records in deterministic order."""
        if not self.path.is_file():
            return ()
        values: list[AdmissionEvaluation] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            raw = json.loads(line)
            values.append(
                AdmissionEvaluation(
                    id=str(raw["id"]), demand_id=str(raw["demand_id"]),
                    lifecycle_id=str(raw["lifecycle_id"]), lifecycle_version=int(raw["lifecycle_version"]),
                    lifecycle_checksum=str(raw["lifecycle_checksum"]), source_refs=_mappings(raw.get("source_refs", [])),
                    outcome=str(raw["outcome"]), reason_codes=_strings(raw.get("reason_codes", [])),
                    provenance=_mapping(raw.get("provenance", {})), checksum=str(raw["checksum"]),
                )
            )
        return tuple(values)


@dataclass(frozen=True)
class LifecycleContextView:
    """Persisted lifecycle/scoped projection, deliberately distinct from ContextNeed."""

    id: str
    checksum: str
    evidence_refs: tuple[str, ...]
    coverage_lost: tuple[str, ...] = ()
    schema_version: int = 1
    demand_ref: str = ""
    lifecycle_instance_ref: str = ""
    stage_instance_ref: str = ""
    stage_ref: str = ""
    scope_ref: str = ""
    context_need_refs: tuple[str, ...] = ()
    requirement_refs: tuple[str, ...] = ()
    reusable_evidence_refs: tuple[str, ...] = ()
    projection: dict[str, object] = field(default_factory=dict)
    budget_usage: dict[str, int] = field(default_factory=dict)
    limits: dict[str, int] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        demand_ref: str,
        lifecycle_instance_ref: str,
        stage_instance_ref: str,
        stage_ref: str,
        scope_ref: str,
        context_need_refs: tuple[str, ...],
        requirement_refs: tuple[str, ...],
        items: tuple[ContextItem, ...],
        reusable_evidence_refs: tuple[str, ...],
        coverage_lost: tuple[str, ...],
        projection: Mapping[str, object],
        budget_usage: Mapping[str, int],
        limits: Mapping[str, int],
        provenance: Mapping[str, object],
    ) -> LifecycleContextView:
        """Create a validated instance."""
        evidence_refs = tuple(item.id for item in items)
        canonical = {
            "schema_version": 2,
            "demand_ref": demand_ref,
            "lifecycle_instance_ref": lifecycle_instance_ref,
            "stage_instance_ref": stage_instance_ref,
            "stage_ref": stage_ref,
            "scope_ref": scope_ref,
            "context_need_refs": list(context_need_refs),
            "requirement_refs": list(requirement_refs),
            "evidence_refs": list(evidence_refs),
            "reusable_evidence_refs": list(reusable_evidence_refs),
            "projection": dict(projection),
            "coverage_lost": list(coverage_lost),
            "budget_usage": dict(budget_usage),
            "limits": dict(limits),
            "provenance": dict(provenance),
        }
        return cls(
            id=stable_id("context-view", canonical),
            checksum=content_checksum(canonical),
            evidence_refs=evidence_refs,
            coverage_lost=coverage_lost,
            schema_version=2,
            demand_ref=demand_ref,
            lifecycle_instance_ref=lifecycle_instance_ref,
            stage_instance_ref=stage_instance_ref,
            stage_ref=stage_ref,
            scope_ref=scope_ref,
            context_need_refs=context_need_refs,
            requirement_refs=requirement_refs,
            reusable_evidence_refs=reusable_evidence_refs,
            projection=dict(projection),
            budget_usage=dict(budget_usage),
            limits=dict(limits),
            provenance=dict(provenance),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        if self.schema_version == 1:
            return {"id": self.id, "checksum": self.checksum, "evidence_refs": list(self.evidence_refs), "coverage_lost": list(self.coverage_lost)}
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "checksum": self.checksum,
            "demand_ref": self.demand_ref,
            "lifecycle_instance_ref": self.lifecycle_instance_ref,
            "stage_instance_ref": self.stage_instance_ref,
            "stage_ref": self.stage_ref,
            "scope_ref": self.scope_ref,
            "context_need_refs": list(self.context_need_refs),
            "requirement_refs": list(self.requirement_refs),
            "evidence_refs": list(self.evidence_refs),
            "reusable_evidence_refs": list(self.reusable_evidence_refs),
            "projection": self.projection,
            "coverage_lost": list(self.coverage_lost),
            "budget_usage": self.budget_usage,
            "limits": self.limits,
            "provenance": self.provenance,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LifecycleContextView:
        """Read historical schema-less refs without recomputing their checksum."""

        schema_version = int(str(data.get("schema_version", 1)))
        if schema_version not in {1, 2}:
            raise ValueError("unsupported lifecycle ContextView schema version")
        return cls(
            id=str(data["id"]),
            checksum=str(data["checksum"]),
            evidence_refs=_strings(data.get("evidence_refs", [])),
            coverage_lost=_strings(data.get("coverage_lost", [])),
            schema_version=schema_version,
            demand_ref=str(data.get("demand_ref", "")),
            lifecycle_instance_ref=str(data.get("lifecycle_instance_ref", "")),
            stage_instance_ref=str(data.get("stage_instance_ref", "")),
            stage_ref=str(data.get("stage_ref", "")),
            scope_ref=str(data.get("scope_ref", "")),
            context_need_refs=_strings(data.get("context_need_refs", [])),
            requirement_refs=_strings(data.get("requirement_refs", [])),
            reusable_evidence_refs=_strings(data.get("reusable_evidence_refs", [])),
            projection=_mapping(data.get("projection", {})),
            budget_usage={
                str(key): int(str(value))
                for key, value in _mapping(data.get("budget_usage", {})).items()
            },
            limits={
                str(key): int(str(value))
                for key, value in _mapping(data.get("limits", {})).items()
            },
            provenance=_mapping(data.get("provenance", {})),
        )


ResolvedContextView = LifecycleContextView


@dataclass(frozen=True)
class BindingSelection:
    """Represent a governed capability-binding selection."""
    binding: CapabilityBinding | None
    reason: str


@dataclass(frozen=True)
class LifecycleConfigurationCatalog:
    """One typed generic resolution path for configuration and reference packs."""

    lifecycle: LifecycleDefinition
    roles: tuple[RoleProfile, ...]
    policies: tuple[ExecutionPolicy, ...]
    contracts: tuple[ArtifactContract, ...]
    gates: tuple[GateDefinition, ...]
    bindings: tuple[CapabilityBinding, ...]
    executable_stage_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        self._unique("RoleProfile", tuple(item.ref for item in self.roles))
        self._unique("ExecutionPolicy", tuple(item.id for item in self.policies))
        self._unique("ArtifactContract", tuple(f"{item.id}@{item.version}" for item in self.contracts))
        self._unique("GateDefinition", tuple(item.id for item in self.gates))
        self._unique("CapabilityBinding", tuple(item.id for item in self.bindings))
        executable = self.executable_stage_refs or (self.lifecycle.entry_stage,)
        for stage_ref in executable:
            stage = self.lifecycle.stage(stage_ref)
            self.role(stage.role_profile_ref)
            self.policy(stage.execution_policy_ref)
            for output in stage.outputs:
                self.contract(output)
            for gate in (*stage.completion_gate_refs, *(ref for refs in stage.outcome_gate_refs.values() for ref in refs)):
                self.gate(gate)
            for input_ref in stage.required_inputs:
                self.contract(input_ref)
        for requirement in self.lifecycle.entry_requirements:
            self.contract(requirement.contract_ref)
        self._validate_composites()

    @staticmethod
    def _unique(kind: str, identifiers: tuple[str, ...]) -> None:
        if len(identifiers) != len(set(identifiers)):
            raise ValueError(f"{kind} configuration ids must be unique")

    def role(self, ref: str) -> RoleProfile:
        """Return the configured role profile."""
        for item in self.roles:
            if item.ref == ref:
                return item
        raise ValueError(f"unknown RoleProfile ref: {ref}")

    def policy(self, identifier: str) -> ExecutionPolicy:
        """Return the configured execution policy."""
        for item in self.policies:
            if item.id == identifier:
                return item
        raise ValueError(f"unknown ExecutionPolicy: {identifier}")

    def contract(self, ref: str) -> ArtifactContract:
        """Return the configured artifact contract."""
        identifier, version = _contract_parts(ref)
        for item in self.contracts:
            if item.id == identifier and item.version == version:
                return item
        raise ValueError(f"unknown ArtifactContract ref: {ref}")

    def gate(self, identifier: str) -> GateDefinition:
        """Return the configured Gate definition."""
        for item in self.gates:
            if item.id == identifier:
                return item
        raise ValueError(f"unknown GateDefinition: {identifier}")

    def binding(self, identifier: str) -> CapabilityBinding:
        """Return the configured capability binding."""
        for item in self.bindings:
            if item.id == identifier:
                return item
        raise ValueError(f"unknown CapabilityBinding: {identifier}")

    def select_binding(self, policy: ExecutionPolicy, availability: Mapping[str, bool]) -> BindingSelection:
        """Select an eligible capability binding."""
        eligible = tuple(
            self.binding(identifier)
            for identifier in policy.eligible_binding_refs
            if availability.get(identifier, False)
        )
        capable = tuple(
            item for item in eligible
            if set(policy.required_capabilities).issubset(item.capabilities)
        )
        if policy.selection == "required":
            required = policy.eligible_binding_refs[0]
            binding = next((item for item in capable if item.id == required), None)
            return BindingSelection(binding, "selected" if binding else "required_binding_unavailable")
        if policy.selection == "preferred_with_fallback":
            for identifier in policy.preferred_binding_refs:
                binding = next((item for item in capable if item.id == identifier), None)
                if binding is not None:
                    return BindingSelection(binding, "preferred_selected")
        return BindingSelection(capable[0] if capable else None, "fallback_selected" if capable else "no_eligible_binding_available")

    def _validate_composites(self) -> None:
        graph: dict[str, tuple[str, ...]] = {}
        known_gates = {item.id for item in self.gates}
        reachable = {reference for stage_ref in (self.executable_stage_refs or (self.lifecycle.entry_stage,)) for reference in (*self.lifecycle.stage(stage_ref).completion_gate_refs, *(ref for refs in self.lifecycle.stage(stage_ref).outcome_gate_refs.values() for ref in refs))}
        pending = list(reachable)
        while pending:
            current = pending.pop()
            gate = self.gate(current)
            if gate.kind != "composite":
                continue
            for reference in gate.input_refs:
                if reference in known_gates and reference not in reachable:
                    reachable.add(reference)
                    pending.append(reference)
        for gate in self.gates:
            if gate.kind != "composite" or gate.id not in reachable:
                continue
            children = tuple(item for item in gate.input_refs if item in known_gates)
            if children and len(children) != len(gate.input_refs):
                raise ValueError(f"composite gate has missing or invalid child ref: {gate.id}")
            if not children:
                for reference in gate.input_refs:
                    try:
                        self.contract(reference)
                    except ValueError as exc:
                        raise ValueError(f"composite gate has missing or invalid child ref: {gate.id}") from exc
            graph[gate.id] = children
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(identifier: str) -> None:
            if identifier in visiting:
                raise ValueError("composite gate cycle")
            if identifier in visited:
                return
            visiting.add(identifier)
            for child in graph.get(identifier, ()):
                visit(child)
            visiting.remove(identifier)
            visited.add(identifier)

        for identifier in graph:
            visit(identifier)

    @classmethod
    def from_reference_pack(
        cls, root: Path, *, executable_stage_refs: tuple[str, ...] = ()
    ) -> LifecycleConfigurationCatalog:
        """Load lifecycle configuration from a reference pack."""
        root = root.resolve()
        lifecycle_raw = _yaml_mapping(root / "lifecycle.yaml")
        lifecycle_schema_version = _schema_version(lifecycle_raw)
        validate_canonical_contract(
            "lifecycle-definition.schema.json",
            lifecycle_raw,
            version=lifecycle_schema_version,
        )
        stage_items = _validated_yaml_list(
            root / "stages" / "stages.yaml",
            "stage-definition.schema.json",
        )
        role_items = _validated_yaml_list(
            root / "roles" / "roles.yaml",
            "role-profile.schema.json",
        )
        policy_items = _validated_yaml_list(
            root / "execution-policies" / "policies.yaml",
            "execution-policy.schema.json",
        )
        gate_items = _validated_yaml_list(
            root / "gates" / "gates.yaml",
            "gate-definition.schema.json",
        )
        binding_items = _validated_yaml_list(
            root / "capability-bindings" / "bindings.yaml",
            "capability-binding.schema.json",
        )
        stages = tuple(StageDefinition.from_mapping(item) for item in stage_items)
        transitions = tuple(
            TransitionDefinition.from_mapping(
                {
                    "from_stage_id": str(item["from"]),
                    "outcome": str(item["outcome"]),
                    **(
                        {"target_stage_id": str(item["to"])}
                        if str(item["to"]) not in {"completed", "failed", "cancelled"}
                        else {"terminal_status": str(item["to"])}
                    ),
                    **({"schema_version": int(str(item.get("schema_version", 2))), "scope_strategy": str(item["scope_strategy"])}
                       if item.get("schema_version") in {2, 3, 4} or item.get("scope_strategy") is not None
                       else {}),
                    **({"max_uses": int(str(item["max_uses"]))}
                       if item.get("max_uses") is not None else {}),
                    **({"preserve_scope": bool(item["preserve_scope"])}
                       if item.get("preserve_scope") is not None else {}),
                }
            )
            for item in _yaml_list_value(lifecycle_raw.get("transitions", []))
        )
        lifecycle = LifecycleDefinition(
            id=str(lifecycle_raw["id"]), version=int(str(lifecycle_raw["version"])), stages=stages,
            transitions=transitions, entry_stage=str(lifecycle_raw["entry_stage"]),
            schema_version=lifecycle_schema_version,
            entry_requirements=tuple(
                EntryRequirement.from_mapping(item)
                for item in _mappings(_mapping(lifecycle_raw.get("entry", {})).get("required_source_artifacts", []))
            ),
        )
        return cls(
            lifecycle=lifecycle,
            roles=tuple(RoleProfile.from_mapping(item) for item in role_items),
            policies=tuple(ExecutionPolicy.from_mapping(item) for item in policy_items),
            contracts=tuple(_load_contract(path) for path in sorted((root / "artifact-contracts").glob("*.yaml"))),
            gates=tuple(GateDefinition.from_mapping(item) for item in gate_items),
            bindings=tuple(CapabilityBinding.from_mapping(item) for item in binding_items),
            executable_stage_refs=executable_stage_refs,
        )


def _yaml_mapping(path: Path) -> dict[str, object]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"expected YAML mapping: {path}")
    return _mapping(raw)


def _load_contract(path: Path) -> ArtifactContract:
    raw = _yaml_mapping(path)
    validate_canonical_contract(
        "artifact-contract.schema.json",
        raw,
        version=_schema_version(raw),
    )
    payload_schema = str(raw.get("payload_schema", ""))
    if payload_schema:
        resolved = (path.parent / payload_schema).resolve()
        project = Path(__file__).resolve().parents[3]
        if not resolved.is_relative_to(project):
            raise ValueError(f"artifact payload schema escapes project root: {payload_schema!r}")
        raw["payload_schema"] = str(resolved.relative_to(project)).replace("\\", "/")
    return ArtifactContract.from_mapping(raw)


def _yaml_list(path: Path) -> tuple[dict[str, object], ...]:
    return _yaml_list_value(yaml.safe_load(path.read_text(encoding="utf-8")))


def _yaml_list_value(value: object) -> tuple[dict[str, object], ...]:
    if not isinstance(value, list):
        raise ValueError("expected YAML list")
    return _mappings(value)


@dataclass(frozen=True)
class Slice01AdvanceResult:
    """Represent the result of a configured lifecycle advance."""
    admission: AdmissionEvaluation
    state: CanonicalDemandState | None


@dataclass(frozen=True)
class _ResolvedLifecycleContext:
    """Verified lifecycle-owned resolution output; never a canonical aggregate."""

    state: CanonicalDemandState
    needs: tuple[ContextNeed, ...]
    evidence: tuple[EvidenceCandidate, ...]
    query_plans: tuple[ContextQueryPlan, ...] = ()
    evidence_associations: tuple[ReusableEvidenceNeedAssociation, ...] = ()
    retention_dependencies: tuple[ProjectionRetentionDependency, ...] = ()
    resolution_ref: str = ""
    resolution_checksum: str = ""


@dataclass(frozen=True)
class _ProjectedLifecycleContext:
    view: LifecycleContextView
    needs: tuple[ContextNeed, ...]
    required_lost: tuple[str, ...]
    optional_lost: tuple[str, ...]


class _ContextResolutionBoundaryFailure(RuntimeError):
    pass


class ConfiguredLifecycleRuntime(ConfiguredLifecycleRecoveryMixin):
    """Admission-first runtime for a configured lifecycle's first executable Stage."""

    def __init__(
        self,
        workspace: Path,
        catalog: LifecycleConfigurationCatalog,
        *,
        projector: ContextProjector | None = None,
        query_planning_strategy: QueryPlanningStrategyProtocol | None = None,
        follow_up_policy: ContextFollowUpPolicy | None = None,
        follow_up_planner: ContextFollowUpPlanner | None = None,
    ) -> None:
        """Initialize the ConfiguredLifecycleRuntime."""
        self.workspace = workspace.resolve()
        self.catalog = catalog
        self.projector = projector or ContextProjector()
        self.query_planning_strategy = (
            query_planning_strategy or DeterministicQueryPlanningStrategy()
        )
        self.follow_up_policy = follow_up_policy or ContextFollowUpPolicy()
        self.follow_up_planner = follow_up_planner
        self.execution_runtime = GovernedExecutionRuntime(self.workspace)
        self.transition_resolver = TransitionResolver()

    def admit(self, *, demand: Demand, sources: tuple[SourceArtifact, ...]) -> AdmissionEvaluation:
        """Evaluate whether a Demand may enter the lifecycle."""
        reasons: list[str] = []
        for requirement in self.catalog.lifecycle.entry_requirements:
            expected_id, expected_version = _contract_parts(requirement.contract_ref)
            matching = [item for item in sources if item.type == expected_id and item.contract_version == expected_version]
            if requirement.required and not matching:
                reasons.append(f"required_source_missing:{requirement.contract_ref}")
            for source in matching:
                if not source.id or not source.source:
                    reasons.append(f"source_identity_or_ref_missing:{source.id}")
                if not source.checksum:
                    reasons.append(f"source_checksum_missing:{source.id}")
                elif not source.checksum_is_valid():
                    reasons.append(f"source_checksum_mismatch:{source.id}")
                if not source.provenance:
                    reasons.append(f"source_provenance_missing:{source.id}")
                if requirement.allowed_media_types and source.media_type not in requirement.allowed_media_types:
                    reasons.append(f"source_media_type_not_allowed:{source.id}")
        outcome = "PASS" if not reasons else "BLOCKED"
        evaluation = AdmissionEvaluation.create(
            demand=demand, lifecycle=self.catalog.lifecycle, sources=sources,
            outcome=outcome, reason_codes=tuple(sorted(set(reasons))),
        )
        return AdmissionStore(self.workspace, demand.id).record(evaluation)

    def _reconcile_execution_attempts(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        store: ExecutionAttemptStore,
        run_id: str,
    ) -> CanonicalDemandState:
        """Reconcile wall-clock lease state before canonical routing/scheduling."""

        for stage in self.current_applicable_stage_instances_for_execution(
            repository, state
        ):
            policy = self.catalog.policy(
                self.catalog.lifecycle.stage(stage.stage_id).execution_policy_ref
            )
            if policy.attempt_policy is None:
                continue
            latest = store.latest(stage.id)
            if latest is None:
                if stage.status != "running":
                    continue
                # A v2 runtime persists its attempt before stage.started. A
                # running stage with no attempt can therefore only be legacy or
                # corrupted operational history. If execution was recorded, the
                # normal post-execution recovery remains authoritative; otherwise
                # fail closed instead of guessing whether an executor ran.
                if any(
                    item.get("stage_instance_id") == stage.id
                    for item in state.execution_refs
                ):
                    continue
                state = repository.append(
                    event_type="stage.blocked",
                    payload={
                        "stage_instance_id": stage.id,
                        "reason": "execution_attempt_untracked",
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=stage.id,
                )
                continue
            state, _ = store.abandon_if_expired(
                repository=repository,
                stage=stage,
                run_id=run_id,
            )
        return state

    @staticmethod
    def _is_execution_attempt_retry(
        store: ExecutionAttemptStore, stage_instance_id: str
    ) -> bool:
        latest = store.latest(stage_instance_id)
        return bool(
            latest is not None
            and latest.status == "abandoned"
            and latest.abandoned_disposition == "retry"
        )

    def advance(
        self,
        *,
        demand: Demand,
        sources: tuple[SourceArtifact, ...],
        run_id: str,
        executor: LifecycleExecutor,
        binding_availability: Mapping[str, bool],
        context_resolver: ContextResolver,
        stage_instance_id: str | None = None,
        mutable_source: MutableSourceRequest | None = None,
        validation_runners: Mapping[str, ConfiguredValidationRunner] | None = None,
        validation_applicability: Mapping[str, bool] | None = None,
    ) -> Slice01AdvanceResult:
        """Advance one current StageInstance through configured lifecycle semantics."""
        admission = self.admit(demand=demand, sources=sources)
        if admission.outcome != "PASS":
            return Slice01AdvanceResult(admission=admission, state=None)
        repository = DemandRepository(self.workspace, demand.id)
        if (
            not self.catalog.executable_stage_refs
            and repository.exists()
        ):
            existing = repository.current()
            try:
                entry = existing.current_applicable_stage_instance(
                    self.catalog.lifecycle.entry_stage, ""
                )
            except ValueError:
                entry = None
            if entry is not None and entry.status == "completed":
                return Slice01AdvanceResult(admission=admission, state=existing)
        executable_refs = self.catalog.executable_stage_refs
        target_state_schema_version = (
            7
            if executable_refs
            and any(
                self.catalog.policy(
                    self.catalog.lifecycle.stage(stage_ref).execution_policy_ref
                ).validations
                or self.catalog.policy(self.catalog.lifecycle.stage(stage_ref).execution_policy_ref).mutable_execution is not None
                for stage_ref in executable_refs
            )
            else 6
            if executable_refs
            and any(
                self.catalog.lifecycle.stage(stage_ref).fan_out_by is not None
                or any(
                    transition.from_stage_id == stage_ref
                    and transition.target_stage_id is not None
                    and self.catalog.lifecycle.stage(
                        transition.target_stage_id
                    ).fan_out_by
                    is not None
                    for transition in self.catalog.lifecycle.transitions
                )
                for stage_ref in executable_refs
            )
            else 5 if executable_refs else 4
        )
        if self.catalog.executable_stage_refs and repository.exists():
            repository.migrate_lifecycle_definition(
                lifecycle=self.catalog.lifecycle,
                run_id=run_id,
                target_state_schema_version=target_state_schema_version,
            )
        state = repository.ensure(
            demand=demand,
            lifecycle=self.catalog.lifecycle,
            run_id=run_id,
            state_schema_version=target_state_schema_version,
        )
        for source in sources:
            state = repository.record_source(source, run_id=run_id)
        if not state.stage_instances:
            initial = StageInstance.create(
                state.lifecycle_instance,
                self.catalog.lifecycle.entry_stage,
                visit=1,
                scope_ref="",
                schema_version=2 if state.state_schema_version >= 5 else None,
            )
            state = repository.append(
                event_type="stage.created", payload={"stage_instance": initial.to_mapping()},
                run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=initial.id, expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )
        attempt_store = ExecutionAttemptStore(repository.directory)
        if mutable_source is not None:
            state = recover_staged_mutable_execution(
                self,
                repository=repository,
                state=state,
                store=attempt_store,
                run_id=run_id,
                request=mutable_source,
            )
        state = self._reconcile_execution_attempts(
            repository=repository,
            state=state,
            store=attempt_store,
            run_id=run_id,
        )
        state = self._reconcile_recorded_outcome_transition(
            repository=repository,
            state=state,
            run_id=run_id,
        )
        state = self._reconcile_current_fan_out_release(
            repository=repository,
            state=state,
            run_id=run_id,
        )
        validation_stage = next(
            (
                candidate
                for candidate in self.current_applicable_stage_instances_for_execution(
                    repository, state
                )
                if candidate.status == "running"
                and self.catalog.policy(
                    self.catalog.lifecycle.stage(candidate.stage_id).execution_policy_ref
                ).mutable_execution
                is not None
                and (stage_instance_id is None or candidate.id == stage_instance_id)
            ),
            None,
        )
        if (
            validation_stage is not None
            and validation_runners is not None
            and mutable_source is not None
        ):
            state = accept_mutable_proposal(
                self,
                repository=repository,
                state=state,
                demand=demand,
                sources=sources,
                context_resolver=context_resolver,
                stage=validation_stage,
                run_id=run_id,
                source_request=mutable_source,
                binding_availability=binding_availability,
                validation_runners=validation_runners,
                validation_applicability=validation_applicability or {},
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        for validation_pending_stage in self.current_applicable_stage_instances_for_execution(repository, state):
            validation_pending_stage_definition = self.catalog.lifecycle.stage(validation_pending_stage.stage_id)
            validation_pending_stage_policy = self.catalog.policy(validation_pending_stage_definition.execution_policy_ref)
            if (validation_pending_stage.status != "running" or validation_pending_stage_policy.mutable_execution is not None
                    or not validation_pending_stage_policy.validations
                    or (stage_instance_id is not None and stage_instance_id != validation_pending_stage.id)):
                continue
            for candidate in self._current_stage_candidates(repository, state, validation_pending_stage.id, validation_pending_stage_definition):
                if candidate.stage_instance_id == validation_pending_stage.id:
                    state, _ = run_configured_validations(
                        self, repository=repository, state=state, stage=validation_pending_stage, candidate=candidate,
                        run_id=run_id, binding_availability=binding_availability,
                        validation_runners=validation_runners or {},
                        validation_applicability=validation_applicability or {},
                    )
            state = self._reconcile_recorded_outcome_transition(repository=repository, state=state, run_id=run_id)
            return Slice01AdvanceResult(admission=admission, state=state)
        configured_order = self.catalog.executable_stage_refs or (
            self.catalog.lifecycle.entry_stage,
        )
        order = {stage_ref: index for index, stage_ref in enumerate(configured_order)}
        leased_stage_ids = attempt_store.active_stage_ids()
        runnable = sorted(
            (
                stage_candidate
                for stage_candidate in self.current_applicable_stage_instances_for_execution(
                    repository, state
                )
                if stage_candidate.stage_id in order
                and stage_candidate.status in {"ready", "blocked"}
                and stage_candidate.id not in leased_stage_ids
                and (stage_instance_id is None or stage_candidate.id == stage_instance_id)
            ),
            key=lambda item: (order[item.stage_id], item.scope_ref, item.id),
        )
        if not runnable:
            return Slice01AdvanceResult(admission=admission, state=state)
        stage = runnable[0]
        definition = self.catalog.lifecycle.stage(stage.stage_id)
        mutable_policy = self.catalog.policy(definition.execution_policy_ref).mutable_execution
        if mutable_policy is None and any(
            producer.join == "all"
            and set(producer.outputs).intersection(definition.required_inputs)
            and not self._current_join_satisfied(repository, state, producer)
            for producer in self.catalog.lifecycle.stages
        ):
            return Slice01AdvanceResult(admission=admission, state=state)
        role = self.catalog.role(definition.role_profile_ref)
        mutable_inputs: tuple[ArtifactCandidate, ...] = ()
        if mutable_policy is not None:
            if mutable_source is None:
                raise MutablePolicyViolation("mutable_execution_requires_source")
            mutable_inputs = handoff_inputs(self, repository, state, stage, definition)
            context_resolver = restricted_resolver(context_resolver)
            if self._correction_needed(state, stage.id):
                count = self._correction_count(state, stage.id)
                if definition.max_correction_attempts is None:
                    raise ValueError("configured stage requires correction policy")
                if count >= definition.max_correction_attempts:
                    state = repository.append(
                        event_type="stage.blocked",
                        payload={
                            "stage_instance_id": stage.id,
                            "reason": "correction_limit_exceeded",
                        },
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                    )
                    return Slice01AdvanceResult(admission=admission, state=state)
                state = repository.append(
                    event_type="stage.correction.recorded",
                    payload={
                        "correction": {
                            "stage_instance_id": stage.id,
                            "count": count + 1,
                        }
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                )
        blocked_with_pending_action = False
        if stage.status == "blocked":
            if self._blocked_is_terminal(state, stage.id):
                return Slice01AdvanceResult(admission=admission, state=state)
            active = [
                item
                for item in state.pending_actions
                if item.get("stage_instance_id") == stage.id and item.get("status") != "resolved"
            ]
            non_human = [item for item in active if item.get("type") != "human_input"]
            if non_human:
                return Slice01AdvanceResult(admission=admission, state=state)
            human_by_need = {
                str(item.get("context_need_id")): item for item in state.human_input_refs
            }
            evaluated_need_ids = {
                str(item.get("id"))
                for item in state.context_need_refs
                if any(
                    str(item.get("id")) == need_id
                    and str(human.get("id")) in _strings(item.get("evidence_refs", []))
                    for need_id, human in human_by_need.items()
                )
            }
            if active:
                blocked_with_pending_action = True
                if all(str(item.get("context_need_id")) in evaluated_need_ids for item in active):
                    return Slice01AdvanceResult(admission=admission, state=state)
            else:
                state = repository.append(
                    event_type="stage.ready",
                    payload={"stage_instance_id": stage.id, "reason": "block_recheck"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                )
                stage = state.stage(stage.id)
        try:
            resolved_context = self._resolve_context(
                repository=repository,
                state=state,
                demand=demand,
                stage=stage,
                definition=definition,
                role=role,
                sources=sources,
                run_id=run_id,
                context_resolver=context_resolver,
            )
        except _ContextResolutionBoundaryFailure:
            state = repository.current()
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "context_resolution_boundary_failed",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        state = resolved_context.state
        needs = resolved_context.needs
        evidence = resolved_context.evidence
        if mutable_policy is not None:
            evidence += handoff_evidence(mutable_inputs)
        required_unresolved = tuple(
            item
            for item in needs
            if item.requirement == "required" and item.status not in {"satisfied", "waived"}
        )
        if required_unresolved:
            for need in required_unresolved:
                if not any(
                    item.get("context_need_id") == need.id and item.get("status") != "resolved"
                    for item in state.pending_actions
                ):
                    pending: dict[str, object] = {
                        "id": stable_id("pending-action", {"need": need.id, "stage": stage.id}),
                        "type": "human_input",
                        "status": "open",
                        "context_need_id": need.id,
                        "stage_instance_id": stage.id,
                    }
                    state = repository.append(
                        event_type="pending.action.created",
                        payload={"pending_action": pending},
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        causation_id=need.id,
                    )
            if state.stage(stage.id).status != "blocked":
                state = repository.append(
                    event_type="stage.blocked",
                    payload={"stage_instance_id": stage.id, "reason": "unresolved_context"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                )
            return Slice01AdvanceResult(admission=admission, state=state)
        satisfied_by_need = {
            need.id: need.evidence_refs[0]
            for need in needs
            if need.status == "satisfied" and need.evidence_refs
        }
        for pending_action in state.pending_actions:
            need_id = str(pending_action.get("context_need_id", ""))
            if (
                pending_action.get("stage_instance_id") == stage.id
                and pending_action.get("status") != "resolved"
                and need_id in satisfied_by_need
            ):
                state = repository.append(
                    event_type="pending.action.resolved",
                    payload={
                        "pending_action_id": pending_action["id"],
                        "resolved_by": satisfied_by_need[need_id],
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=satisfied_by_need[need_id],
                )
        if blocked_with_pending_action:
            resolved_by = next(
                (
                    str(item.get("resolved_by"))
                    for item in state.pending_actions
                    if item.get("stage_instance_id") == stage.id
                    and item.get("status") == "resolved"
                    and item.get("resolved_by")
                ),
                stage.id,
            )
            state = repository.append(
                event_type="stage.ready",
                payload={"stage_instance_id": stage.id, "reason": "block_resolved"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=resolved_by,
            )
            stage = state.stage(stage.id)
        projected_context = self._project_context(
            state=state,
            stage=stage,
            role=role,
            needs=needs,
            evidence=evidence,
            context_resolver=context_resolver,
            query_plans=resolved_context.query_plans,
            evidence_associations=resolved_context.evidence_associations,
            retention_dependencies=resolved_context.retention_dependencies,
            resolution_ref=resolved_context.resolution_ref,
            resolution_checksum=resolved_context.resolution_checksum,
        )
        if isinstance(projected_context, LifecycleContextView):
            projected_context = _ProjectedLifecycleContext(
                view=projected_context,
                needs=needs,
                required_lost=projected_context.coverage_lost,
                optional_lost=(),
            )
        for prior_need, projected_need in zip(
            needs, projected_context.needs, strict=True
        ):
            state = self._record_context_need_status(
                repository=repository,
                state=state,
                stage=stage,
                run_id=run_id,
                need=prior_need,
                status=projected_need.status,
                evidence_refs=projected_need.evidence_refs,
                causation_id=resolved_context.resolution_ref or stage.id,
            )
        needs = projected_context.needs
        context_view = projected_context.view
        if mutable_policy is not None and not {item.id for item in mutable_inputs}.issubset(
            context_view.evidence_refs
        ):
            raise MutablePolicyViolation("required_handoff_projection_lost")
        if projected_context.required_lost:
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": "projection_coverage_lost",
                    "context_need_refs": list(projected_context.required_lost),
                    "context_resolution_ref": resolved_context.resolution_ref,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        state = repository.append(event_type="context.view.recorded", payload={"context_view": context_view.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
        if mutable_policy is not None:
            if mutable_source is None:
                raise MutablePolicyViolation("mutable_execution_requires_source")
            state = execute_mutable_proposal(
                self, repository=repository, stage=stage, definition=definition, run_id=run_id,
                context_view=context_view, request=mutable_source, executor=executor,
                binding_availability=binding_availability,
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        policy = self.catalog.policy(definition.execution_policy_ref)
        selection = self.catalog.select_binding(policy, binding_availability)
        if selection.binding is None:
            state = repository.append(event_type="stage.blocked", payload={"stage_instance_id": stage.id, "reason": selection.reason}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
            return Slice01AdvanceResult(admission=admission, state=state)
        contracts = self._contracts_for_execution(state, stage, definition)
        execution_attempt_retry = self._is_execution_attempt_retry(
            attempt_store, stage.id
        )
        if self._correction_needed(state, stage.id) and not execution_attempt_retry:
            count = self._correction_count(state, stage.id)
            if definition.max_correction_attempts is None:
                raise ValueError("configured stage requires correction policy")
            if count >= definition.max_correction_attempts:
                state = repository.append(event_type="stage.blocked", payload={"stage_instance_id": stage.id, "reason": "correction_limit_exceeded"}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
                return Slice01AdvanceResult(admission=admission, state=state)
            state = repository.append(event_type="stage.correction.recorded", payload={"correction": {"stage_instance_id": stage.id, "count": count + 1}}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
        attempt: ExecutionAttempt | None = None
        if policy.attempt_policy is not None:
            attempt = attempt_store.start(
                stage_instance_id=stage.id,
                cycle_number=self._correction_count(state, stage.id),
                owner_run_id=run_id,
                policy=policy.attempt_policy,
            )
        state = repository.claim_ready_stage(stage_instance_id=stage.id, run_id=run_id, expected_state_version=state.state_version, expected_event_sequence=state.event_sequence, lifecycle_instance_id=state.lifecycle_instance.id)
        execution = self._allocate_execution(state=state, stage=stage, run_id=run_id, binding=selection.binding)
        governed_decisions = self._governed_decisions_for_stage(state, stage.id)
        decision_constraints = tuple(
            f"governed-decision:{item['id']}:{str(item['statement']).strip()}"
            for item in governed_decisions
        )
        envelope_provenance: dict[str, object] = {
            "role_profile_ref": role.ref,
            "policy_ref": policy.id,
            "decision_refs": [str(item["id"]) for item in governed_decisions],
        }
        if attempt is not None:
            envelope_provenance["execution_attempt_ref"] = attempt.id
            envelope_provenance["execution_attempt_number"] = attempt.attempt_number
        envelope = ExecutionContextEnvelope.create(
            execution_id=str(execution["id"]), demand_id=demand.id, lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id, run_id=run_id, base_state_version=state.state_version,
            base_state_checksum=state.semantic_checksum, objective=f"Perform configured stage {definition.id}",
            capability_grants=policy.required_capabilities, source_artifact_refs=tuple(str(item["id"]) for item in state.source_artifact_refs),
            role_profile_ref=role.id, role_profile_version=role.version,
            input_artifact_refs=self._governed_input_artifact_refs(repository, state, definition, stage), required_input_contract_refs=definition.required_inputs,
            context_view_ref=context_view.id, context_view_checksum=context_view.checksum, effective_discovery=role.default_discovery,
            effective_permissions=_non_mutable_effective_permissions(policy),
            effective_constraints=decision_constraints,
            expected_artifact_contracts=contracts, completion_criteria=("configured outputs proposed",), provenance=envelope_provenance,
        )
        execution.update({"envelope_id": envelope.id, "envelope_checksum": envelope.checksum, "role_profile_ref": role.ref, "selection_reason": selection.reason})
        repository.write_execution_envelope_audit(run_id=run_id, envelope=envelope.to_mapping(), execution=execution)
        result = (
            execute_with_heartbeat(
                store=attempt_store,
                attempt=attempt,
                invoke=lambda: self.execution_runtime.execute_lifecycle(
                    execution=execution,
                    envelope=envelope,
                    executor=executor,
                ),
            )
            if attempt is not None
            else self.execution_runtime.execute_lifecycle(
                execution=execution,
                envelope=envelope,
                executor=executor,
            )
        )
        execution.update({"status": result.status, "result_checksum": content_checksum(result.to_mapping())})
        repository.write_execution_result_audit(run_id=run_id, envelope=envelope.to_mapping(), execution=execution, result=result.to_mapping())
        if attempt is not None:
            state = attempt_store.record_result_if_active(
                repository=repository,
                attempt=attempt,
                execution=execution,
                expected_semantic_checksum=envelope.base_state_checksum,
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=context_view.id,
            )
        else:
            state = repository.append_if_semantic_checksum(expected_semantic_checksum=envelope.base_state_checksum, event_type="execution.recorded", payload={"execution": execution}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=str(execution["id"]), causation_id=context_view.id)
        if result.status != "succeeded":
            state = repository.append(event_type="stage.blocked", payload={"stage_instance_id": stage.id, "reason": "execution_unsuccessful"}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=str(execution["id"]))
            return Slice01AdvanceResult(admission=admission, state=state)
        state, decision_pending = self._record_decision_candidates(
            repository, state, stage, result, run_id
        )
        if decision_pending:
            if state.stage(stage.id).status != "blocked":
                state = repository.append(
                    event_type="stage.blocked",
                    payload={"stage_instance_id": stage.id, "reason": "human_decision_required"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    execution_id=str(execution["id"]),
                )
            return Slice01AdvanceResult(admission=admission, state=state)
        state, _, _, proposal_errors = self._record_proposals(
            repository, state, stage, definition, contracts, result, run_id
        )
        state, gaps = self._record_gap_candidates(
            repository,
            state,
            stage,
            definition,
            result,
            run_id,
            execution_id=str(execution["id"]),
        )
        candidates = self._current_stage_candidates(repository, state, stage.id, definition)
        for candidate in candidates:
            if candidate.stage_instance_id == stage.id and policy.validations:
                state, _ = run_configured_validations(
                    self, repository=repository, state=state, stage=stage, candidate=candidate,
                    run_id=run_id, binding_availability=binding_availability,
                    validation_runners=validation_runners or {},
                    validation_applicability=validation_applicability or {},
                )
        validations = self._validation_reports(state)
        unit_candidates, unit_candidate_errors, unit_relationship_errors = (
            self._derive_implementation_unit_candidates(stage, definition, candidates)
        )
        state, completion_gates = self._evaluate_stage_gates(
            repository,
            state,
            stage,
            definition,
            candidates,
            validations,
            needs,
            sources,
            proposal_errors,
            run_id,
            gate_refs=definition.completion_gate_refs,
            gaps=gaps,
            unit_candidates=unit_candidates,
            unit_candidate_errors=unit_candidate_errors,
            unit_relationship_errors=unit_relationship_errors,
        )
        completion_result = _aggregate_all(tuple(item.outcome for item in completion_gates))
        outcome_gate_results: dict[str, tuple[GateEvaluation, ...]] = {}
        valid_outcomes: list[str] = []
        if completion_result == "PASS":
            valid_outcomes.append("completed")
        for outcome_name, gate_refs in definition.outcome_gate_refs.items():
            state, evaluations = self._evaluate_stage_gates(
                repository,
                state,
                stage,
                definition,
                candidates,
                validations,
                needs,
                sources,
                (),
                run_id,
                gate_refs=gate_refs,
                gaps=gaps,
                unit_candidates=unit_candidates,
                unit_candidate_errors=unit_candidate_errors,
                unit_relationship_errors=unit_relationship_errors,
            )
            outcome_gate_results[outcome_name] = evaluations
            if evaluations and all(item.outcome == "PASS" for item in evaluations):
                valid_outcomes.append(outcome_name)
        if len(valid_outcomes) > 1:
            state = repository.append(
                event_type="stage.blocked",
                payload={"stage_instance_id": stage.id, "reason": "ambiguous_stage_outcome"},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)
        if valid_outcomes:
            selected_outcome = valid_outcomes[0]
            governing_gates = (
                completion_gates
                if selected_outcome == "completed"
                else outcome_gate_results[selected_outcome]
            )
        else:
            selected_outcome = None
            if completion_result == "NEEDS_REVISION":
                failing = next(
                    item for item in completion_gates if item.outcome != "PASS"
                )
                exhausted = (definition.max_correction_attempts is not None
                             and self._correction_count(state, stage.id) >= definition.max_correction_attempts)
                state = repository.append(
                    event_type="stage.blocked" if exhausted else "stage.ready",
                    payload={"stage_instance_id": stage.id, "reason": "correction_limit_exceeded" if exhausted else "gate_needs_revision"},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=failing.id,
                )
                return Slice01AdvanceResult(admission=admission, state=state)
            failing = next(
                (item for item in completion_gates if item.outcome != "PASS"),
                completion_gates[0],
            )
            state = repository.append(
                event_type="stage.blocked",
                payload={
                    "stage_instance_id": stage.id,
                    "reason": f"gate_{completion_result.lower()}",
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=failing.id,
            )
            return Slice01AdvanceResult(admission=admission, state=state)

        if selected_outcome == "completed":
            for candidate in candidates:
                validation = validations.get(candidate.id)
                if (
                    (state.state_schema_version < 5 or candidate.stage_instance_id == stage.id)
                    and validation is not None
                    and validation.valid
                ):
                    state = repository.append(
                        event_type="artifact.approved",
                        payload={"artifact_id": candidate.id},
                        run_id=run_id,
                        lifecycle_instance_id=state.lifecycle_instance.id,
                        stage_instance_id=stage.id,
                        execution_id=str(execution["id"]),
                        causation_id=governing_gates[0].id,
                    )
            state = self._canonicalize_implementation_units(
                repository=repository,
                state=state,
                stage=stage,
                definition=definition,
                artifacts=candidates,
                candidates=unit_candidates,
                candidate_errors=unit_candidate_errors,
                relationship_errors=unit_relationship_errors,
                run_id=run_id,
                execution_id=str(execution["id"]),
            )
        if selected_outcome is None:
            raise RuntimeError("stage outcome resolution invariant violated")
        transition_definition = self.catalog.lifecycle.transition_for(stage.stage_id, selected_outcome)
        used = self._transition_use_count(state, transition_definition.identity)
        if transition_definition.max_uses is not None and used >= transition_definition.max_uses:
            state = repository.append(event_type="stage.blocked", payload={"stage_instance_id": stage.id, "reason": "lifecycle_loop_limit_exceeded"}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id)
            return Slice01AdvanceResult(admission=admission, state=state)
        outcome = StageOutcome.create(stage.id, selected_outcome)
        state = repository.append(event_type="stage.outcome.recorded", payload={"stage_outcome": outcome.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=str(execution["id"]), causation_id=governing_gates[0].id)
        if (
            selected_outcome == "completed"
            and definition.join == "all"
            and not self._current_join_satisfied(repository, state, definition)
        ):
            return Slice01AdvanceResult(admission=admission, state=state)
        state = self._apply_recorded_outcome_transition(
            repository=repository,
            state=state,
            stage=state.stage(stage.id),
            outcome=outcome,
            governing_gates=governing_gates,
            run_id=run_id,
            execution_id=str(execution["id"]),
        )
        return Slice01AdvanceResult(admission=admission, state=state)

    @staticmethod
    def _stage_fan_out_set_ref(
        repository: DemandRepository, stage_instance_id: str
    ) -> str:
        event = next(
            (
                item
                for item in repository.events.read_all()
                if item.type == "stage.created"
                and item.stage_instance_id == stage_instance_id
            ),
            None,
        )
        return str(event.payload.get("fan_out_set_ref", "")) if event else ""

    @staticmethod
    def _stage_creation_causation(
        repository: DemandRepository, stage_instance_id: str
    ) -> str:
        event = next(
            (
                item
                for item in repository.events.read_all()
                if item.type == "stage.created"
                and item.stage_instance_id == stage_instance_id
            ),
            None,
        )
        return str(event.causation_id or "") if event else ""

    def is_stage_instance_applicable(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition | None = None,
    ) -> bool:
        """Separate lineage currentness from current fan-out causality."""

        try:
            lineage_head = state.current_applicable_stage_instance(
                stage.stage_id, stage.scope_ref
            )
        except ValueError:
            return False
        if lineage_head.id != stage.id:
            return False
        resolved_definition = definition or self.catalog.lifecycle.stage(stage.stage_id)
        if resolved_definition.fan_out_by != "implementation_units":
            return True
        current_unit_ids = {
            unit.id for unit in state.current_applicable_implementation_units()
        }
        return (
            bool(state.implementation_unit_set_ref)
            and stage.scope_ref in current_unit_ids
            and (self._stage_fan_out_set_ref(repository, stage.id) == state.implementation_unit_set_ref
                 or equivalent_unit_inputs(self, repository, state, stage))
        )

    def current_applicable_stage_instances_for_execution(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_ref: str | None = None,
    ) -> tuple[StageInstance, ...]:
        """Return lineage heads that belong to the current causal fan-out set."""

        return tuple(
            stage
            for stage in state.current_applicable_stage_instances(stage_ref)
            if self.is_stage_instance_applicable(repository, state, stage)
        )

    def _reconcile_current_fan_out_release(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        run_id: str,
    ) -> CanonicalDemandState:
        """Complete an interrupted release for the activated causal unit set."""

        current_set_ref = state.implementation_unit_set_ref
        if not current_set_ref:
            return state
        expected_scopes = {
            unit.id for unit in state.current_applicable_implementation_units()
        }
        events = repository.events.read_all()
        for event in reversed(events):
            if event.type != "transition.applied":
                continue
            transition = _mapping(event.payload.get("transition", {}))
            target_value = transition.get("target_stage_id")
            transition_value = transition.get("id")
            producer_value = transition.get("stage_instance_id")
            if (
                not isinstance(target_value, str)
                or not target_value
                or not isinstance(transition_value, str)
                or not transition_value
                or not isinstance(producer_value, str)
                or not producer_value
            ):
                continue
            target_ref = target_value
            transition_id = transition_value
            producer_stage_id = producer_value
            try:
                target = self.catalog.lifecycle.stage(target_ref)
                producer = state.stage(producer_stage_id)
            except ValueError:
                continue
            if target.fan_out_by != "implementation_units":
                continue
            producer_definition = self.catalog.lifecycle.stage(producer.stage_id)
            if producer_definition.fan_out_by == "implementation_units":
                producer_set_ref = self._stage_fan_out_set_ref(
                    repository, producer.id
                )
            else:
                activation = next(
                    (
                        candidate
                        for candidate in reversed(events)
                        if candidate.sequence < event.sequence
                        and candidate.type == "implementation-unit-set.activated"
                        and candidate.stage_instance_id == producer.id
                    ),
                    None,
                )
                producer_set_ref = (
                    str(activation.payload.get("set_ref", ""))
                    if activation is not None
                    else ""
                )
            if producer_set_ref != current_set_ref:
                continue
            released_scopes = {
                candidate.scope_ref
                for candidate in state.stage_instances
                if candidate.stage_id == target_ref
                and self._stage_fan_out_set_ref(repository, candidate.id)
                == current_set_ref
            }
            if released_scopes == expected_scopes:
                return state
            return self._release_target_stages(
                repository=repository,
                state=state,
                target_ref=target_ref,
                run_id=run_id,
                causation_id=transition_id,
            )
        return state

    def _current_join_satisfied(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        definition: StageDefinition,
    ) -> bool:
        if definition.join != "all" or definition.fan_out_by != "implementation_units":
            raise ValueError("unsupported configured join semantics")
        units = state.current_applicable_implementation_units()
        current = {
            item.scope_ref: item
            for item in self.current_applicable_stage_instances_for_execution(
                repository, state, definition.id
            )
            if item.scope_ref
        }
        if not units or set(current) != {unit.id for unit in units}:
            return False
        return all(
            item.status == "completed"
            and any(
                evaluation.stage_instance_id == item.id
                and evaluation.gate_id in definition.completion_gate_refs
                and evaluation.outcome == "PASS"
                for evaluation in state.gate_evaluations
            )
            for item in current.values()
        )

    def _release_target_stages(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        target_ref: str,
        run_id: str,
        causation_id: str,
        origin_scope_ref: str = "",
        scope_strategy: str = "",
        affected_scope_refs: tuple[str, ...] = (),
    ) -> CanonicalDemandState:
        target = self.catalog.lifecycle.stage(target_ref)
        scopes: tuple[str, ...]
        if target.fan_out_by is None:
            scopes = ("",)
            set_ref = ""
        elif target.fan_out_by == "implementation_units":
            if scope_strategy == "affected_scopes":
                canonical = {unit.id for unit in state.current_applicable_implementation_units()}
                if not affected_scope_refs or not set(affected_scope_refs).issubset(canonical):
                    raise ValueError("invalid_affected_scopes")
                scopes = tuple(sorted(set(affected_scope_refs)))
            elif scope_strategy == "preserve_origin":
                if not origin_scope_ref:
                    raise ValueError("preserve_origin requires an origin scope")
                scopes = (origin_scope_ref,)
            else:
                scopes = tuple(
                    unit.id for unit in state.current_applicable_implementation_units()
                )
            set_ref = state.implementation_unit_set_ref
        else:
            raise ValueError(f"unsupported configured fan-out: {target.fan_out_by!r}")
        for scope_ref in scopes:
            try:
                prior = state.current_applicable_stage_instance(target_ref, scope_ref)
            except ValueError:
                prior = None
            same_release = prior is not None and (
                (
                    bool(set_ref)
                    and scope_strategy not in {"preserve_origin", "affected_scopes"}
                    and (self._stage_fan_out_set_ref(repository, prior.id) == set_ref
                         or equivalent_unit_inputs(self, repository, state, prior))
                )
                or (
                    (not set_ref or scope_strategy in {"preserve_origin", "affected_scopes"})
                    and self._stage_creation_causation(repository, prior.id)
                    == causation_id
                )
            )
            if same_release:
                continue
            visit = max(
                (
                    item.visit
                    for item in state.stage_instances
                    if item.stage_id == target_ref and item.scope_ref == scope_ref
                ),
                default=0,
            ) + 1
            next_stage = StageInstance.create(
                state.lifecycle_instance,
                target_ref,
                visit=visit,
                scope_ref=scope_ref,
                supersedes_stage_instance_ref=prior.id if prior is not None else None,
                schema_version=2 if state.state_schema_version >= 5 else None,
            )
            payload: dict[str, object] = {
                "stage_instance": next_stage.to_mapping()
            }
            if set_ref:
                payload["fan_out_set_ref"] = set_ref
            state = repository.append(
                event_type="stage.created",
                payload=payload,
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=next_stage.id,
                causation_id=causation_id,
                correlation_id=set_ref or None,
                expected_state_version=state.state_version,
                expected_event_sequence=state.event_sequence,
            )
        return state

    def _canonicalize_implementation_units(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
        candidates: tuple[ImplementationUnitCandidate, ...],
        candidate_errors: tuple[str, ...],
        relationship_errors: tuple[str, ...],
        run_id: str,
        execution_id: str,
    ) -> CanonicalDemandState:
        if not candidates or candidate_errors or relationship_errors:
            return state
        transition = self.catalog.lifecycle.transition_for(definition.id, "completed")
        if transition.target_stage_id is None:
            return state
        target = self.catalog.lifecycle.stage(transition.target_stage_id)
        if target.fan_out_by != "implementation_units":
            return state
        approved_discovery = next(
            (
                item
                for item in artifacts
                if item.stage_instance_id == stage.id
                and item.id in state.approved_artifact_ids
                and isinstance(item.payload.get("implementation_units"), list)
            ),
            None,
        )
        if approved_discovery is None:
            return state
        candidate_set_ids = tuple(sorted(item.id for item in candidates))
        set_ref = stable_id(
            "implementation-unit-set",
            {
                "demand_ref": state.demand_id,
                "technical_discovery_ref": approved_discovery.id,
                "candidates": [item.to_mapping() for item in candidates],
            },
        )
        existing = {
            (str(item.get("set_ref", "")), str(item.get("id", ""))):
            ImplementationUnit.from_mapping(item)
            for item in state.implementation_units
        }
        for candidate in sorted(candidates, key=lambda item: item.id):
            unit = ImplementationUnit.create(
                id=candidate.id,
                demand_ref=state.demand_id,
                scope=candidate.scope,
                depends_on=candidate.depends_on,
                technical_discovery_ref=approved_discovery.id,
                set_ref=set_ref,
                repository_ref=candidate.repository_ref,
                provenance={
                    "derived_from_artifact_ref": approved_discovery.id,
                    "producer_stage_instance_ref": stage.id,
                    "governed_candidate_checksum": content_checksum(
                        candidate.to_mapping()
                    ),
                },
            )
            prior = existing.get((set_ref, unit.id))
            if prior is not None and prior.checksum == unit.checksum:
                continue
            state = repository.append(
                event_type="implementation-unit.identified",
                payload={"implementation_unit": unit.to_mapping()},
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=approved_discovery.id,
                correlation_id=set_ref,
            )
        return repository.activate_implementation_unit_set(
            set_ref=set_ref,
            members=candidate_set_ids,
            technical_discovery_ref=approved_discovery.id,
            producer_stage_instance_ref=stage.id,
            run_id=run_id,
            execution_id=execution_id,
        )

    def _record_decision_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        result: ExecutionResult,
        run_id: str,
    ) -> tuple[CanonicalDemandState, bool]:
        raw = result.outputs.get("decision_candidates", result.outputs.get("decision_candidate", []))
        proposals = _mappings(raw) if isinstance(raw, (list, tuple)) else (_mapping(raw),)
        execution_id = str(state.execution_refs[-1]["id"])
        pending = False
        for proposal in proposals:
            if not proposal:
                continue
            statement = str(proposal.get("statement", "")).strip()
            if not statement:
                state = repository.append(
                    event_type="execution.output.rejected",
                    payload={
                        "execution_id": execution_id,
                        "diagnostic": "decision_candidate_statement_missing",
                        "output_checksum": content_checksum(proposal),
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    execution_id=execution_id,
                    causation_id=execution_id,
                )
                continue
            evidence_refs = _strings(proposal.get("evidence_refs", []))
            if len(evidence_refs) != len(set(evidence_refs)):
                state = repository.append(
                    event_type="execution.output.rejected",
                    payload={
                        "execution_id": execution_id,
                        "diagnostic": "decision_candidate_evidence_duplicate",
                        "output_checksum": content_checksum(proposal),
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    execution_id=execution_id,
                    causation_id=execution_id,
                )
                continue
            action_id = stable_id(
                "pending-action",
                {"stage": stage.id, "type": "human_decision", "statement": statement},
            )
            if any(
                item.get("id") == action_id and item.get("status") == "resolved"
                for item in state.pending_actions
            ):
                continue
            action = {
                "id": action_id,
                "type": "human_decision",
                "status": "open",
                "stage_instance_id": stage.id,
                "candidate_statement": statement,
                "evidence_refs": list(evidence_refs),
            }
            if not any(
                item.get("id") == action_id and item.get("status") != "resolved"
                for item in state.pending_actions
            ):
                state = repository.append(
                    event_type="pending.action.created",
                    payload={"pending_action": action},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    execution_id=execution_id,
                    causation_id=execution_id,
                )
            pending = True
        return state, pending

    def record_decision(
        self,
        *,
        demand_id: str,
        run_id: str,
        pending_action_id: str,
        statement: str,
        made_by: str,
        evidence_refs: tuple[str, ...] = (),
    ) -> CanonicalDemandState:
        """Record a governed human decision."""
        repository = DemandRepository(self.workspace, demand_id)
        state = repository.current()
        action = next(
            (
                item
                for item in state.pending_actions
                if item.get("id") == pending_action_id
                and item.get("type") == "human_decision"
                and item.get("status") == "open"
            ),
            None,
        )
        if action is None:
            raise ValueError("unknown open human_decision PendingAction")
        statement = statement.strip()
        made_by = made_by.strip()
        if not statement or not made_by:
            raise ValueError("Decision requires non-empty statement and made_by")
        if len(evidence_refs) != len(set(evidence_refs)):
            raise ValueError("Decision evidence refs must be unique")
        unknown = tuple(ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state))
        if unknown:
            raise ValueError(f"Decision evidence is not governed: {unknown!r}")
        decision = Decision(
            id=stable_id(
                "decision",
                {
                    "pending_action_id": pending_action_id,
                    "statement": statement,
                    "made_by": made_by,
                    "evidence_refs": list(evidence_refs),
                },
            ),
            statement=statement,
            made_by=made_by,
            evidence_refs=evidence_refs,
        )
        stage_instance_id = str(action["stage_instance_id"])
        return repository.append(
            event_type="pending.decision.resolved",
            payload={"pending_action_id": pending_action_id, "decision": decision.to_mapping()},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage_instance_id,
            causation_id=pending_action_id,
            expected_state_version=state.state_version,
            expected_event_sequence=state.event_sequence,
        )

    def resolve_gap(
        self, *, demand_id: str, run_id: str, gap_id: str, resolved_by_ref: str
    ) -> CanonicalDemandState:
        """Resolve an open lifecycle gap."""
        repository = DemandRepository(self.workspace, demand_id)
        state = repository.current()
        gap = next(
            (item for item in state.gap_refs if item.get("id") == gap_id and item.get("status") == "open"),
            None,
        )
        if gap is None:
            raise ValueError("unknown open Gap")
        resolved_by_ref = resolved_by_ref.strip()
        if resolved_by_ref not in self._governed_evidence_refs(state):
            raise ValueError("Gap resolution causation is not governed")
        return repository.append(
            event_type="gap.resolved",
            payload={"gap_id": gap_id},
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=str(gap["origin_stage_instance_ref"]),
            causation_id=resolved_by_ref,
        )

    def record_human_input(self, *, demand_id: str, run_id: str, context_need_id: str, content: str, source_ref: str, provenance: Mapping[str, object]) -> CanonicalDemandState:
        """Record governed human-provided context."""
        repository = DemandRepository(self.workspace, demand_id)
        state = repository.current()
        need = next((item for item in state.context_need_refs if item.get("id") == context_need_id), None)
        if need is None:
            raise ValueError("unknown ContextNeed for HumanInput")
        input_value = HumanInput.create(context_need_id=context_need_id, source_ref=source_ref, content=content, provenance=provenance)
        path = repository.directory / "human-inputs" / f"{input_value.id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(json.dumps({"id": input_value.id, "content": content, "source_ref": source_ref, "provenance": dict(provenance)}, sort_keys=True), encoding="utf-8")
        state = repository.append(event_type="human.input.recorded", payload={"human_input": input_value.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=str(need["stage_instance_id"]), causation_id=context_need_id)
        return state

    @staticmethod
    def _human_evidence(repository: DemandRepository, record: Mapping[str, object], kind: str) -> EvidenceCandidate:
        content_ref = str(record.get("content_ref", ""))
        path = repository.directory / content_ref
        if not content_ref or not path.is_file():
            raise ValueError("governed HumanInput content is unavailable")
        stored = json.loads(path.read_text(encoding="utf-8"))
        content = str(stored.get("content", ""))
        semantics = _mapping(stored.get("provenance", record.get("provenance", {})))
        knowledge_type = str(semantics.get("knowledge_type", "human-input"))
        try:
            score = float(str(semantics.get("relevance_score", 0.0)))
            alignment = float(str(semantics.get("alignment_score", 0.0)))
        except ValueError as exc:
            raise ValueError("HumanInput evidence semantics must use numeric scores") from exc
        if not 0.0 <= score <= 1.0 or not 0.0 <= alignment <= 1.0:
            raise ValueError("HumanInput evidence semantics must be between zero and one")
        return EvidenceCandidate(
            id=str(record["id"]), provider="governed-human-input",
            source=str(record["source_ref"]), source_ref=str(record["source_ref"]),
            knowledge_type=knowledge_type if content.strip() else "missing-human-input",
            content=content, score=score, query_alignment_score=alignment,
            trust_level=str(semantics.get("trust_level", "untrusted")),
            authority_hints=_strings(semantics.get("authority_hints", [])),
            source_type="human_input",
            metadata={
                "human_input_semantics": "declared",
                "reused_governed_evidence": True,
            },
        )

    @staticmethod
    def _implementation_unit_for_stage(
        state: CanonicalDemandState, stage: StageInstance
    ) -> ImplementationUnit | None:
        if not stage.scope_ref:
            return None
        return next(
            (
                unit
                for unit in state.current_applicable_implementation_units()
                if unit.id == stage.scope_ref
            ),
            None,
        )

    @staticmethod
    def _scope_query_inputs(unit: ImplementationUnit | None) -> tuple[str, ...]:
        if unit is None:
            return ()
        values = [unit.scope]
        if unit.repository_ref:
            values.append(unit.repository_ref)
        return tuple(dict.fromkeys(value for value in values if value.strip()))

    @staticmethod
    def _candidate_applies_to_scope(
        candidate: EvidenceCandidate, scope_ref: str
    ) -> bool:
        """Use declared candidate scope only to reject cross-scope leakage."""

        if not scope_ref:
            return True
        declared = list(_strings(candidate.metadata.get("scope_refs", [])))
        singular = candidate.metadata.get("scope_ref")
        if isinstance(singular, str) and singular.strip():
            declared.append(singular)
        return not declared or scope_ref in declared

    def _resolve_context(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        demand: Demand,
        stage: StageInstance,
        definition: StageDefinition,
        role: RoleProfile,
        sources: tuple[SourceArtifact, ...],
        run_id: str,
        context_resolver: ContextResolver,
    ) -> _ResolvedLifecycleContext:
        need_records = [
            item
            for item in state.context_need_refs
            if item.get("stage_instance_id") == stage.id
        ]
        unit = self._implementation_unit_for_stage(state, stage)
        if not need_records and unit is not None:
            for kind in definition.context_need_kinds:
                need = ContextNeed(
                    id=stable_id(
                        "context-need", {"stage": stage.id, "kind": kind}
                    ),
                    demand_id=state.demand_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    kind=kind,
                    requirement="required",
                    derivation={
                        "stage_definition": definition.id,
                        "role_profile_ref": role.ref,
                        "configured_context_requirement": kind,
                        "implementation_unit_ref": unit.id,
                        "implementation_unit_set_ref": unit.set_ref,
                    },
                    provenance={
                        "derived_from": "configured-scoped-implementation-unit",
                        "technical_discovery_ref": unit.technical_discovery_ref,
                    },
                    schema_version=3,
                    semantics=ContextNeedSemantics(
                        subject=f"{kind} for {unit.scope}",
                        objective=(
                            f"Resolve {kind} context for implementation unit "
                            f"{unit.scope}"
                        ),
                        scope=ContextNeedScope(
                            scope_ref=stage.scope_ref,
                            repository_refs=(
                                (unit.repository_ref,)
                                if unit.repository_ref is not None
                                else ()
                            ),
                        ),
                        satisfaction=ContextNeedSatisfactionRequirements(
                            minimum_relevant=1,
                            target=1,
                            priority=100,
                            min_alignment_score=0.45,
                        ),
                    ),
                )
                state = repository.append(
                    event_type="context.need.recorded",
                    payload={"context_need": need.to_mapping()},
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=unit.set_ref,
                )
                need_records.append(need.to_mapping())
        need_schema_versions = {
            int(str(item.get("schema_version", 2))) for item in need_records
        }
        if not need_records or need_schema_versions == {2}:
            return self._resolve_context_v2_compatibility(
                repository=repository,
                state=state,
                demand=demand,
                stage=stage,
                definition=definition,
                role=role,
                sources=sources,
                run_id=run_id,
                context_resolver=context_resolver,
            )
        if need_schema_versions == {2, 3}:
            raise _ContextResolutionBoundaryFailure(
                "mixed ContextNeed v2/v3 state cannot enter either resolution path"
            )
        native_need_kinds = tuple(
            dict.fromkeys(str(item["kind"]) for item in need_records)
        )
        source_evidence_by_kind: dict[str, tuple[EvidenceCandidate, ...]] = {}
        source_need_refs_by_candidate: dict[str, tuple[str, ...]] = {}
        for kind in native_need_kinds:
            candidates: list[EvidenceCandidate] = []
            for source in sources:
                if kind not in _strings(
                    source.provenance.get("knowledge_types", [])
                ):
                    continue
                declared_scopes = _strings(source.provenance.get("scope_refs", []))
                if (
                    stage.scope_ref
                    and declared_scopes
                    and stage.scope_ref not in declared_scopes
                ):
                    continue
                explicit_need_refs = _explicit_context_need_refs(
                    source.provenance
                )
                candidate = EvidenceCandidate(
                    id=stable_id(
                        "source-evidence", {"source_id": source.id, "kind": kind}
                    ),
                    content=json.dumps(source.content, sort_keys=True),
                    provider="governed-source",
                    source=source.content_ref or source.source,
                    source_ref=source.content_ref or source.source,
                    knowledge_type=kind,
                    score=1.0,
                    query_alignment_score=1.0,
                    revision=source.revision,
                    checksum=source.checksum,
                    trust_level="trusted",
                    source_type="source_artifact",
                    exact_reference=True,
                    metadata={
                        "source_artifact_ref": source.id,
                        "reused_governed_evidence": True,
                        "scope_refs": list(declared_scopes),
                        **(
                            {"context_need_refs": list(explicit_need_refs)}
                            if explicit_need_refs
                            else {}
                        ),
                    },
                )
                candidates.append(candidate)
                source_need_refs_by_candidate[candidate.id] = explicit_need_refs
            source_evidence_by_kind[kind] = tuple(candidates)

        needs = tuple(
            ContextNeed.from_mapping(
                {
                    **record,
                    "demand_id": state.demand_id,
                    "lifecycle_instance_id": state.lifecycle_instance.id,
                    "stage_instance_id": stage.id,
                }
            )
            for record in need_records
        )
        human_by_need = {
            str(item.get("context_need_id")): item for item in state.human_input_refs
        }
        native_needs = tuple(
            sorted(
                (
                    item
                    for item in needs
                    if item.schema_version == 3 and item.status != "waived"
                ),
                key=lambda item: (
                    -item.semantics.satisfaction.priority,
                    item.id,
                )
                if item.semantics is not None
                else (0, item.id),
            )
        )
        resolved_by_id: dict[str, ContextNeed] = {
            item.id: item for item in needs if item.status == "waived"
        }
        selected_evidence: list[EvidenceCandidate] = []
        query_plans: tuple[ContextQueryPlan, ...] = ()
        associations: tuple[ReusableEvidenceNeedAssociation, ...] = ()
        retention_dependencies: tuple[ProjectionRetentionDependency, ...] = ()
        resolution_ref = ""
        resolution_checksum = ""

        if native_needs:
            reusable_by_id: dict[str, EvidenceCandidate] = {}
            native_associations: list[ReusableEvidenceNeedAssociation] = []
            candidate_priorities: dict[str, int] = {}
            if unit is not None:
                unit_candidate = EvidenceCandidate(
                    id=stable_id(
                        "implementation-unit-evidence",
                        {"unit_checksum": unit.checksum},
                    ),
                    content=json.dumps(unit.to_mapping(), sort_keys=True),
                    provider="governed-implementation-unit",
                    source=unit.technical_discovery_ref,
                    source_ref=unit.technical_discovery_ref,
                    knowledge_type="implementation-unit",
                    score=1.0,
                    query_alignment_score=1.0,
                    trust_level="trusted",
                    source_type="implementation_unit",
                    metadata={
                        "reused_governed_evidence": True,
                        "scope_ref": unit.id,
                        "implementation_unit_set_ref": unit.set_ref,
                    },
                )
                reusable_by_id[unit_candidate.id] = unit_candidate
                candidate_priorities[unit_candidate.id] = 0
            for need in native_needs:
                source_candidates = source_evidence_by_kind.get(need.kind, ())
                candidates = list(source_candidates)
                human = human_by_need.get(need.id)
                human_candidate: EvidenceCandidate | None = None
                if human is not None:
                    human_candidate = self._human_evidence(
                        repository, human, need.kind
                    )
                    candidates.append(human_candidate)
                for candidate in candidates:
                    prior = reusable_by_id.setdefault(candidate.id, candidate)
                    if prior != candidate:
                        raise ValueError(
                            "governed reusable evidence id refers to different candidates"
                        )
                    candidate_priorities[candidate.id] = max(
                        candidate_priorities.get(candidate.id, 0),
                        need.semantics.satisfaction.priority
                        if need.semantics is not None
                        else 0,
                    )
                    explicitly_associated = (
                        human_candidate is not None
                        and candidate.id == human_candidate.id
                        or need.id
                        in source_need_refs_by_candidate.get(candidate.id, ())
                    )
                    if explicitly_associated:
                        native_associations.append(
                            ReusableEvidenceNeedAssociation(
                                candidate_id=candidate.id,
                                context_need_ref=need.id,
                                grounding_evidence_refs=(candidate.source_identity,),
                            )
                        )
            reusable = tuple(
                sorted(
                    reusable_by_id.values(),
                    key=lambda item: (-candidate_priorities[item.id], item.id),
                )
            )
            planning_inputs = tuple(
                QueryPlanningInput(
                    context_need_ref=need.id,
                    need_semantics=need.semantics,
                    allowed_governed_context_refs=tuple(
                        candidate.source_identity
                        for candidate in reusable
                        if any(
                            association.candidate_id == candidate.id
                            and association.context_need_ref == need.id
                            for association in native_associations
                        )
                    ),
                    requested_identifiers=(unit.scope,) if unit is not None else (),
                    explicit_references=need.semantics.scope.path_refs,
                )
                for need in native_needs
                if need.semantics is not None
            )
            query_plans = self.query_planning_strategy.plan_many(planning_inputs)
            try:
                persisted_plans: tuple[PersistedContextQueryPlan, ...] = tuple(
                    persist_context_query_plan(
                        audit_store=repository,
                        run_id=run_id,
                        plan=plan,
                    )
                    for plan in query_plans
                )
            except (KeyError, OSError, TypeError, ValueError) as exc:
                raise _ContextResolutionBoundaryFailure(
                    "initial ContextQueryPlan persistence failed"
                ) from exc
            report = context_resolver.resolve_input(
                ContextResolutionInput(
                    demand=demand,
                    request_ref=f"context-{stage.id}",
                    workspace=self.workspace,
                    revision=None,
                    # No lifecycle override: the Resolver applies its governed policy.
                    provider_ids=(),
                    knowledge_types=tuple(
                        dict.fromkeys(need.kind for need in native_needs)
                    ),
                    requirements=tuple(
                        need.resolution_requirement(scope_ref=stage.scope_ref)
                        for need in native_needs
                    ),
                    lifecycle_instance_ref=state.lifecycle_instance.id,
                    stage_instance_ref=stage.id,
                    stage_ref=stage.stage_id,
                    scope_ref=stage.scope_ref,
                    query_plans=query_plans,
                    query_planning_inputs=planning_inputs,
                    persisted_query_plans=persisted_plans,
                    query_plan_audit_store=repository,
                    query_plan_run_id=run_id,
                    reusable_evidence=reusable,
                    reusable_evidence_associations=tuple(native_associations),
                    follow_up_policy=self.follow_up_policy,
                    follow_up_planner=self.follow_up_planner,
                    max_input_tokens=role.default_budget,
                    provenance={
                        "run_ref": run_id,
                        "role_profile_ref": role.ref,
                        "context_need_refs": [need.id for need in native_needs],
                    },
                )
            )
            try:
                resolution_ref = repository.write_context_resolution_audit(
                    run_id=run_id,
                    lifecycle_instance_ref=state.lifecycle_instance.id,
                    stage_instance_ref=stage.id,
                    stage_ref=stage.stage_id,
                    scope_ref=stage.scope_ref,
                    report=report.to_mapping(),
                )
                committed = repository.read_context_resolution_audit(
                    run_id=run_id,
                    resolution_ref=resolution_ref,
                )
            except (KeyError, OSError, TypeError, ValueError) as exc:
                raise _ContextResolutionBoundaryFailure(
                    "ContextResolution persistence or verification failed"
                ) from exc
            receipt = _mapping(committed.get("receipt", {}))
            resolution_checksum = str(receipt.get("report_checksum", ""))
            committed_report = _mapping(committed.get("report", {}))
            selected_evidence = [
                candidate
                for candidate in (
                    EvidenceCandidate.from_mapping(item)
                    for item in _mappings(committed.get("selected_evidence", []))
                )
                if self._candidate_applies_to_scope(candidate, stage.scope_ref)
            ]
            need_resolution = _mapping(committed_report.get("need_resolution", {}))
            query_plans = tuple(
                ContextQueryPlan.from_mapping(item)
                for item in _mappings(need_resolution.get("query_plans", []))
            )
            associations = tuple(
                ReusableEvidenceNeedAssociation(
                    candidate_id=str(item["candidate_id"]),
                    context_need_ref=str(item["context_need_ref"]),
                    grounding_evidence_refs=_strings(
                        item.get("grounding_evidence_refs", [])
                    ),
                )
                for item in _mappings(
                    need_resolution.get("candidate_need_associations", [])
                )
            )
            selected_ids = {item.id for item in selected_evidence}
            coverage_rows = {
                str(item.get("requirement_id")): item
                for item in _mappings(
                    _mapping(committed_report.get("coverage", {})).get(
                        "requirements", []
                    )
                )
            }
            retention_by_anchor: dict[str, set[str]] = {}
            for coverage_row in coverage_rows.values():
                for satisfaction in _mappings(coverage_row.get("satisfied_by", [])):
                    anchor_id = str(satisfaction.get("candidate_id", "")).strip()
                    raw_refs = satisfaction.get("supporting_evidence_refs", [])
                    if not isinstance(raw_refs, list) or any(
                        not isinstance(ref, str) or not ref.strip()
                        for ref in raw_refs
                    ):
                        raise _ContextResolutionBoundaryFailure(
                            "verified satisfaction has invalid evidence dependencies"
                        )
                    supporting_refs = tuple(ref.strip() for ref in raw_refs)
                    if (
                        len(set(supporting_refs)) != len(supporting_refs)
                        or anchor_id in supporting_refs
                        or anchor_id not in selected_ids
                        or any(ref not in selected_ids for ref in supporting_refs)
                    ):
                        raise _ContextResolutionBoundaryFailure(
                            "verified satisfaction dependency is unavailable"
                        )
                    if supporting_refs:
                        retention_by_anchor.setdefault(anchor_id, set()).update(
                            supporting_refs
                        )
            retention_dependencies = tuple(
                ProjectionRetentionDependency(
                    anchor_item_id=anchor_id,
                    required_item_ids=tuple(sorted(required_ids)),
                )
                for anchor_id, required_ids in sorted(retention_by_anchor.items())
            )
            for need in native_needs:
                coverage_fact = coverage_rows.get(need.id)
                if coverage_fact is None:
                    raise _ContextResolutionBoundaryFailure(
                        "verified resolution lacks one ContextNeed coverage fact"
                    )
                satisfying_refs = tuple(
                    dict.fromkeys(
                        str(item.get("candidate_id", ""))
                        for item in _mappings(
                            coverage_fact.get("satisfied_by", [])
                        )
                        if str(item.get("candidate_id", "")) in selected_ids
                    )
                )
                required_count = (
                    need.semantics.satisfaction.minimum_relevant
                    if need.semantics is not None
                    else 1
                )
                satisfied = (
                    int(str(coverage_fact.get("missing", 1))) == 0
                    and len(satisfying_refs) >= required_count
                )
                status = "satisfied" if satisfied else "unresolved"
                evidence_refs = satisfying_refs if satisfied else ()
                state = self._record_context_need_status(
                    repository=repository,
                    state=state,
                    stage=stage,
                    run_id=run_id,
                    need=need,
                    status=status,
                    evidence_refs=evidence_refs,
                    causation_id=resolution_ref,
                )
                resolved_by_id[need.id] = replace(
                    need, status=status, evidence_refs=evidence_refs
                )

        for need in (item for item in needs if item.schema_version == 2):
            resolved: tuple[EvidenceCandidate, ...]
            human = human_by_need.get(need.id)
            if human is not None:
                resolved = (self._human_evidence(repository, human, need.kind),)
                satisfied = self._satisfies(context_resolver, need, resolved)
            elif need.status in {"satisfied", "waived"}:
                resolved = source_evidence_by_kind.get(need.kind, ())
                satisfied = need.status == "satisfied"
            else:
                resolved = source_evidence_by_kind.get(need.kind, ())
                if resolved:
                    satisfied = self._satisfies(context_resolver, need, resolved)
                else:
                    report = self._resolve_need_with_context_resolver(
                        context_resolver=context_resolver,
                        demand=demand,
                        stage=stage,
                        role=role,
                        run_id=run_id,
                        need=need,
                        unit=unit,
                    )
                    resolved = report.selected
                    legacy_coverage = next(
                        (
                            item
                            for item in report.coverage.requirements
                            if item.requirement_id == need.id
                        ),
                        None,
                    )
                    satisfied = (
                        legacy_coverage is not None and legacy_coverage.missing == 0
                    )
            if need.status == "waived":
                resolved_by_id[need.id] = need
                selected_evidence.extend(resolved)
                continue
            supporting = tuple(
                item
                for item in resolved
                if item.knowledge_type == need.kind
                and self._satisfies(context_resolver, need, (item,))
            )
            status = "satisfied" if satisfied else "unresolved"
            evidence_refs = tuple(item.id for item in supporting) if satisfied else ()
            if satisfied and not evidence_refs:
                raise RuntimeError(
                    "satisfied ContextNeed lacks qualifying governed evidence"
                )
            state = self._record_context_need_status(
                repository=repository,
                state=state,
                stage=stage,
                run_id=run_id,
                need=need,
                status=status,
                evidence_refs=evidence_refs,
                causation_id=evidence_refs[0] if evidence_refs else stage.id,
            )
            resolved_by_id[need.id] = replace(
                need, status=status, evidence_refs=evidence_refs
            )
            selected_evidence.extend(resolved)

        evidence_by_id: dict[str, EvidenceCandidate] = {}
        for candidate in selected_evidence:
            prior = evidence_by_id.setdefault(candidate.id, candidate)
            if prior != candidate:
                raise ValueError("selected evidence id refers to different candidates")
        return _ResolvedLifecycleContext(
            state=state,
            needs=tuple(resolved_by_id[item.id] for item in needs),
            evidence=tuple(evidence_by_id.values()),
            query_plans=query_plans,
            evidence_associations=associations,
            retention_dependencies=retention_dependencies,
            resolution_ref=resolution_ref,
            resolution_checksum=resolution_checksum,
        )

    def _resolve_context_v2_compatibility(
        self,
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        demand: Demand,
        stage: StageInstance,
        definition: StageDefinition,
        role: RoleProfile,
        sources: tuple[SourceArtifact, ...],
        run_id: str,
        context_resolver: ContextResolver,
    ) -> _ResolvedLifecycleContext:
        """Preserve the Slice01/02 v2 behavior without inventing typed semantics."""

        need_records = [
            item
            for item in state.context_need_refs
            if item.get("stage_instance_id") == stage.id
        ]
        unit = self._implementation_unit_for_stage(state, stage)
        source_evidence_by_kind: dict[str, tuple[EvidenceCandidate, ...]] = {}
        for kind in definition.context_need_kinds:
            reusable = [
                EvidenceCandidate(
                    id=stable_id(
                        "source-evidence",
                        {"source_id": source.id, "kind": kind},
                    ),
                    content=json.dumps(source.content, sort_keys=True),
                    provider="governed-source", source=source.content_ref or source.source,
                    source_ref=source.content_ref or source.source, knowledge_type=kind,
                    score=1.0, query_alignment_score=1.0, trust_level="trusted",
                    metadata={
                        "reused_governed_evidence": True,
                        "scope_refs": list(
                            _strings(source.provenance.get("scope_refs", []))
                        ),
                    },
                )
                for source in sources
                if kind in _strings(source.provenance.get("knowledge_types", []))
                and (
                    not stage.scope_ref
                    or not _strings(source.provenance.get("scope_refs", []))
                    or stage.scope_ref in _strings(source.provenance.get("scope_refs", []))
                )
            ]
            if unit is not None and (
                kind == "dependencies" or (kind == "source" and unit.repository_ref)
            ):
                reusable.append(
                    EvidenceCandidate(
                        id=stable_id(
                            "implementation-unit-evidence",
                            {"unit_checksum": unit.checksum, "kind": kind},
                        ),
                        content=json.dumps(unit.to_mapping(), sort_keys=True),
                        provider="governed-implementation-unit",
                        source=unit.technical_discovery_ref,
                        source_ref=unit.technical_discovery_ref,
                        knowledge_type=kind,
                        score=1.0,
                        query_alignment_score=1.0,
                        trust_level="trusted",
                        metadata={
                            "reused_governed_evidence": True,
                            "scope_ref": unit.id,
                            "implementation_unit_set_ref": unit.set_ref,
                        },
                    )
                )
            if kind == "governed-inputs":
                reusable.extend(input_evidence(self, repository, state, stage, definition))
            source_evidence_by_kind[kind] = tuple(reusable)
            if (
                (stage.scope_ref or not reusable or kind == "governed-inputs")
                and not any(item.get("kind") == kind for item in need_records)
            ):
                derivation: dict[str, object] = {
                    "stage_definition": definition.id,
                    "role_profile_ref": role.ref,
                    "configured_context_requirement": kind,
                    "scope_ref": stage.scope_ref,
                }
                provenance: dict[str, object] = {
                    "derived_from": "configured-stage-knowledge-delta"
                }
                if unit is not None:
                    derivation["implementation_unit"] = unit.to_mapping()
                    provenance["implementation_unit_set_ref"] = unit.set_ref
                need = ContextNeed(id=stable_id("context-need", {"stage": stage.id, "kind": kind}), demand_id=state.demand_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, kind=kind, requirement="required", derivation=derivation, provenance=provenance)
                state = repository.append(event_type="context.need.recorded", payload={"context_need": need.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, causation_id=stage.id)
                need_records.append(need.to_mapping())
        evidence: list[EvidenceCandidate] = []
        needs: list[ContextNeed] = []
        human_by_need = {
            str(item.get("context_need_id")): item for item in state.human_input_refs
        }
        for record in need_records:
            resolved: tuple[EvidenceCandidate, ...]
            need = ContextNeed.from_mapping(
                {
                    **record,
                    "demand_id": state.demand_id,
                    "lifecycle_instance_id": state.lifecycle_instance.id,
                    "stage_instance_id": stage.id,
                }
            )
            if need.id in human_by_need:
                resolved = (
                    self._human_evidence(
                        repository, human_by_need[need.id], need.kind
                    ),
                )
                satisfied = self._satisfies(context_resolver, need, resolved)
                status = "satisfied" if satisfied else "unresolved"
                evidence_refs = tuple(item.id for item in resolved)
                state = repository.append(
                    event_type="context.need.status.updated",
                    payload={
                        "context_need_id": need.id,
                        "status": status,
                        "evidence_refs": list(evidence_refs),
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    causation_id=evidence_refs[0],
                )
                if satisfied:
                    for pending in state.pending_actions:
                        if (
                            pending.get("context_need_id") == need.id
                            and pending.get("status") != "resolved"
                        ):
                            state = repository.append(
                                event_type="pending.action.resolved",
                                payload={
                                    "pending_action_id": pending["id"],
                                    "resolved_by": resolved[0].id,
                                },
                                run_id=run_id,
                                lifecycle_instance_id=state.lifecycle_instance.id,
                                stage_instance_id=stage.id,
                                causation_id=resolved[0].id,
                            )
                needs.append(
                    replace(need, status=status, evidence_refs=evidence_refs)
                )
                evidence.extend(resolved)
                continue
            if need.status in {"satisfied", "waived"}:
                if need.status == "satisfied":
                    evidence.extend(source_evidence_by_kind.get(need.kind, ()))
                needs.append(need)
                continue
            resolved = source_evidence_by_kind.get(need.kind, ())
            if resolved:
                satisfied = self._satisfies(context_resolver, need, resolved)
            else:
                report = self._resolve_need_with_context_resolver(
                    context_resolver=context_resolver,
                    demand=demand,
                    stage=stage,
                    role=role,
                    run_id=run_id,
                    need=need,
                    unit=unit,
                )
                resolved = tuple(
                    item
                    for item in report.selected
                    if not stage.scope_ref
                    or not item.metadata.get("scope_ref")
                    or item.metadata.get("scope_ref") == stage.scope_ref
                )
                coverage = next(
                    (
                        item
                        for item in report.coverage.requirements
                        if item.requirement_id == need.id
                    ),
                    None,
                )
                satisfied = (
                    coverage is not None
                    and coverage.missing == 0
                    and self._satisfies(context_resolver, need, resolved)
                )
            status = "satisfied" if satisfied else "unresolved"
            supporting = tuple(
                item
                for item in resolved
                if item.knowledge_type == need.kind
                and self._satisfies(context_resolver, need, (item,))
            )
            evidence_refs = tuple(
                item.id for item in (supporting if satisfied else resolved)
            )
            if satisfied and not evidence_refs:
                raise RuntimeError(
                    "satisfied ContextNeed lacks qualifying governed evidence"
                )
            state = repository.append(
                event_type="context.need.status.updated",
                payload={
                    "context_need_id": need.id,
                    "status": status,
                    "evidence_refs": list(evidence_refs),
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                causation_id=evidence_refs[0] if evidence_refs else stage.id,
            )
            needs.append(replace(need, status=status, evidence_refs=evidence_refs))
            evidence.extend(resolved)
        return _ResolvedLifecycleContext(
            state=state,
            needs=tuple(needs),
            evidence=tuple(evidence),
        )

    @staticmethod
    def _record_context_need_status(
        *,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        run_id: str,
        need: ContextNeed,
        status: str,
        evidence_refs: tuple[str, ...],
        causation_id: str,
    ) -> CanonicalDemandState:
        if need.status == status and need.evidence_refs == evidence_refs:
            return state
        return repository.append(
            event_type="context.need.status.updated",
            payload={
                "context_need_id": need.id,
                "status": status,
                "evidence_refs": list(evidence_refs),
            },
            run_id=run_id,
            lifecycle_instance_id=state.lifecycle_instance.id,
            stage_instance_id=stage.id,
            causation_id=causation_id,
        )

    @staticmethod
    def _satisfies(
        context_resolver: ContextResolver,
        need: ContextNeed,
        evidence: tuple[EvidenceCandidate, ...],
    ) -> bool:
        satisfactions = context_resolver.evaluate_existing_evidence(
            candidates=evidence,
            requirements=(
                context_resolver.evidence_requirement(need.resolution_requirement()),
            ),
        )
        return any(item.satisfied for item in satisfactions.values())

    def _resolve_need_with_context_resolver(
        self,
        *,
        context_resolver: ContextResolver,
        demand: Demand,
        stage: StageInstance,
        role: RoleProfile,
        run_id: str,
        need: ContextNeed,
        unit: ImplementationUnit | None,
    ) -> ContextResolutionReport:
        """Resolve one governed need without manufacturing bootstrap contracts."""

        return context_resolver.resolve_input(
            ContextResolutionInput(
                demand=demand,
                request_ref=f"context-{stage.id}",
                workspace=self.workspace,
                revision=None,
                # No lifecycle override: the Resolver applies its governed policy.
                provider_ids=(),
                knowledge_types=(need.kind,),
                requirements=(
                    need.resolution_requirement(scope_ref=stage.scope_ref),
                ),
                lifecycle_instance_ref=need.lifecycle_instance_id,
                stage_instance_ref=stage.id,
                stage_ref=stage.stage_id,
                scope_ref=stage.scope_ref,
                scope_query_inputs=self._scope_query_inputs(unit),
                max_input_tokens=role.default_budget,
                provenance={
                    "run_ref": run_id,
                    "role_profile_ref": role.ref,
                    "context_need_ref": need.id,
                    "implementation_unit_set_ref": unit.set_ref if unit is not None else "",
                },
            )
        )

    def _project_context(
        self,
        *,
        state: CanonicalDemandState,
        stage: StageInstance,
        role: RoleProfile,
        needs: tuple[ContextNeed, ...],
        evidence: tuple[EvidenceCandidate, ...],
        context_resolver: ContextResolver,
        query_plans: tuple[ContextQueryPlan, ...] = (),
        evidence_associations: tuple[ReusableEvidenceNeedAssociation, ...] = (),
        retention_dependencies: tuple[ProjectionRetentionDependency, ...] = (),
        resolution_ref: str = "",
        resolution_checksum: str = "",
    ) -> _ProjectedLifecycleContext:
        requirements = tuple(
            context_resolver.evidence_requirement(
                need.resolution_requirement(scope_ref=stage.scope_ref)
            )
            for need in needs
            if need.status == "satisfied"
        )
        policy = ContextProjectionPolicy(
            max_items=100,
            max_input_tokens=role.default_budget,
            evidence_requirements=requirements,
            priorities={need.kind: 100 for need in needs},
        )
        items = [
            ContextItem(
                id=item.id,
                knowledge_type=item.knowledge_type,
                source=item.source_identity,
                content=item.content,
                metadata={
                    "knowledge_identity": f"{item.source_identity}:{item.knowledge_type}",
                    "satisfied_requirements": [
                        need.id
                        for need in needs
                        if need.status == "satisfied" and item.id in need.evidence_refs
                    ],
                    "reused_governed_evidence": bool(
                        item.metadata.get("reused_governed_evidence", False)
                    ),
                },
            )
            for item in evidence
        ]
        projection = self.projector.compose(
            items=items,
            profile=policy,
            max_tokens=role.default_budget,
            retention_dependencies=retention_dependencies,
        )
        native_context = bool(needs) and all(
            need.schema_version == 3 for need in needs
        )
        if not native_context:
            legacy_lost = _strings(
                projection.telemetry.get("coverage_requirements_lost", [])
            )
            legacy_reusable = tuple(
                item.id
                for item in projection.items
                if item.metadata.get("reused_governed_evidence") is True
            )
            legacy_view = LifecycleContextView.create(
                demand_ref=state.demand_id,
                lifecycle_instance_ref=state.lifecycle_instance.id,
                stage_instance_ref=stage.id,
                stage_ref=stage.stage_id,
                scope_ref=stage.scope_ref,
                context_need_refs=tuple(need.id for need in needs),
                requirement_refs=tuple(
                    requirement.id for requirement in requirements
                ),
                items=projection.items,
                reusable_evidence_refs=legacy_reusable,
                coverage_lost=legacy_lost,
                projection=projection.telemetry,
                budget_usage=projection.budget_usage,
                limits={
                    "max_items": policy.max_items,
                    "max_input_tokens": role.default_budget,
                },
                provenance={
                    "role_profile_ref": role.ref,
                    "projection_owner": "configured-lifecycle",
                    "context_needs": [
                        {
                            "id": need.id,
                            "derivation": need.derivation,
                            "provenance": need.provenance,
                        }
                        for need in needs
                    ],
                    "selected_evidence_sources": [
                        {"id": item.id, "source": item.source}
                        for item in projection.items
                    ],
                },
            )
            return _ProjectedLifecycleContext(
                view=legacy_view,
                needs=needs,
                required_lost=legacy_lost,
                optional_lost=(),
            )
        truncated_ids = {
            str(item.get("item_id", ""))
            for item in _mappings(projection.telemetry.get("actions", []))
            if item.get("action") == "truncated"
        }
        retained_ids = {
            item.id for item in projection.items if item.id not in truncated_ids
        }
        retained_evidence = tuple(
            item for item in evidence if item.id in retained_ids
        )
        native_needs = tuple(
            need
            for need in needs
            if need.schema_version == 3 and need.status == "satisfied"
        )
        native_need_ids = {need.id for need in native_needs}
        retained_associations = tuple(
            item
            for item in evidence_associations
            if item.candidate_id in retained_ids
            and item.context_need_ref in native_need_ids
        )
        native_plan_by_need = {
            item.context_need_ref: item
            for item in query_plans
            if item.context_need_ref in native_need_ids
        }
        native_satisfactions = (
            context_resolver.evaluate_need_evidence(
                candidates=retained_evidence,
                requirements=tuple(
                    need.resolution_requirement(scope_ref=stage.scope_ref)
                    for need in native_needs
                ),
                query_plans=tuple(native_plan_by_need.values()),
                associations=retained_associations,
            )
            if native_needs
            else {}
        )
        projected_needs: list[ContextNeed] = []
        required_lost: list[str] = []
        optional_lost: list[str] = []
        post_projection_facts: list[dict[str, object]] = []
        for need in needs:
            if need.status != "satisfied":
                projected_needs.append(need)
                if need.status == "unresolved":
                    target = required_lost if need.requirement == "required" else optional_lost
                    target.append(need.id)
                post_projection_facts.append(
                    {
                        "context_need_ref": need.id,
                        "required": need.requirement == "required",
                        "status": need.status,
                        "evidence_refs": list(need.evidence_refs),
                    }
                )
                continue
            if need.schema_version == 3:
                requirement = context_resolver.evidence_requirement(
                    need.resolution_requirement(scope_ref=stage.scope_ref)
                )
                qualifying = tuple(
                    candidate.id
                    for candidate in retained_evidence
                    if (
                        satisfaction := native_satisfactions.get(
                            (candidate.id, need.id)
                        )
                    )
                    is not None
                    and satisfaction.satisfied
                )
                satisfied = len(qualifying) >= requirement.minimum_relevant
            else:
                qualifying_candidates = tuple(
                    item
                    for item in retained_evidence
                    if item.knowledge_type == need.kind
                    and self._satisfies(context_resolver, need, (item,))
                )
                qualifying = tuple(item.id for item in qualifying_candidates)
                satisfied = self._satisfies(
                    context_resolver, need, qualifying_candidates
                )
            status = "satisfied" if satisfied else "unresolved"
            evidence_refs = qualifying if satisfied else ()
            projected_need = replace(
                need, status=status, evidence_refs=evidence_refs
            )
            projected_needs.append(projected_need)
            if not satisfied:
                target = required_lost if need.requirement == "required" else optional_lost
                target.append(need.id)
            post_projection_facts.append(
                {
                    "context_need_ref": need.id,
                    "required": need.requirement == "required",
                    "status": status,
                    "evidence_refs": list(evidence_refs),
                }
            )
        authoritative_lost = tuple(dict.fromkeys(required_lost))
        optional_limitations = tuple(dict.fromkeys(optional_lost))
        projection_facts = {
            **projection.telemetry,
            "post_projection_satisfaction": post_projection_facts,
            "post_projection_required_lost": list(authoritative_lost),
            "post_projection_optional_unresolved": list(optional_limitations),
        }
        reusable = tuple(
            item.id
            for item in projection.items
            if item.metadata.get("reused_governed_evidence") is True
        )
        view = LifecycleContextView.create(
            demand_ref=state.demand_id,
            lifecycle_instance_ref=state.lifecycle_instance.id,
            stage_instance_ref=stage.id,
            stage_ref=stage.stage_id,
            scope_ref=stage.scope_ref,
            context_need_refs=tuple(need.id for need in projected_needs),
            requirement_refs=tuple(
                need.id for need in projected_needs if need.status == "satisfied"
            ),
            items=projection.items,
            reusable_evidence_refs=reusable,
            coverage_lost=authoritative_lost,
            projection=projection_facts,
            budget_usage=projection.budget_usage,
            limits={"max_items": policy.max_items, "max_input_tokens": role.default_budget},
            provenance={
                "role_profile_ref": role.ref,
                "projection_owner": "configured-lifecycle",
                "context_resolution_ref": resolution_ref,
                "context_resolution_checksum": resolution_checksum,
                "optional_context_limitations": list(optional_limitations),
                "context_needs": [
                    {
                        "id": need.id,
                        "status": need.status,
                        "evidence_refs": list(need.evidence_refs),
                        "derivation": need.derivation,
                        "provenance": need.provenance,
                    }
                    for need in projected_needs
                ],
                "selected_evidence_sources": [
                    {"id": item.id, "source": item.source}
                    for item in projection.items
                ],
            },
        )
        return _ProjectedLifecycleContext(
            view=view,
            needs=tuple(projected_needs),
            required_lost=authoritative_lost,
            optional_lost=optional_limitations,
        )

    @staticmethod
    def _allocate_execution(*, state: CanonicalDemandState, stage: StageInstance, run_id: str, binding: CapabilityBinding) -> dict[str, object]:
        return allocate_execution(
            scope={"demand_id": state.demand_id, "run_id": run_id, "lifecycle_instance_id": state.lifecycle_instance.id, "stage_instance_id": stage.id, "base_state_version": state.state_version, "base_state_checksum": state.semantic_checksum},
            binding=binding,
        )

    @staticmethod
    def _correction_count(state: CanonicalDemandState, stage_id: str) -> int:
        item = next((item for item in state.correction_attempts if item.get("stage_instance_id") == stage_id), None)
        return int(str(item.get("count", 0))) if item else 0

    def _correction_needed(self, state: CanonicalDemandState, stage_id: str) -> bool:
        completion_refs = self.catalog.lifecycle.stage(state.stage(stage_id).stage_id).completion_gate_refs
        latest = {ref: next((item for item in reversed(state.gate_evaluations)
                            if item.stage_instance_id == stage_id and item.gate_id == ref), None)
                  for ref in completion_refs}
        return any(item is not None and item.outcome == "NEEDS_REVISION" for item in latest.values())

    def _blocked_is_terminal(self, state: CanonicalDemandState, stage_id: str) -> bool:
        repository = DemandRepository(self.workspace, state.demand_id)
        reasons = [
            str(event.payload.get("reason", ""))
            for event in repository.events.read_all()
            if event.type == "stage.blocked" and event.stage_instance_id == stage_id
        ]
        terminal_reasons = {
            "mutable_policy_violation",
            "mutable_execution_unsuccessful",
            "correction_limit_exceeded",
            "lifecycle_loop_limit_exceeded",
            "execution_attempt_abandoned",
            "execution_attempt_limit_exceeded",
            "execution_attempt_untracked",
            "invalid_gap_candidate",
        }
        return bool(reasons and reasons[-1] in terminal_reasons)

    def _contracts_for_execution(
        self, state: CanonicalDemandState, stage: StageInstance, definition: StageDefinition
    ) -> tuple[ArtifactContract, ...]:
        if not self._correction_needed(state, stage.id):
            return tuple(self.catalog.contract(ref) for ref in definition.outputs)
        validations = self._validation_reports(state)
        required: list[ArtifactContract] = []
        for output in definition.output_contracts:
            current = state.current_applicable_artifact_refs(stage.id, output.contract_ref)
            valid = (
                len(current) == 1
                and (report := validations.get(str(current[0].get("id")))) is not None
                and report.valid
            )
            if not valid:
                required.append(self.catalog.contract(output.contract_ref))
        if required:
            return tuple(required)

        implicated: list[ArtifactContract] = []
        for gate in reversed(state.gate_evaluations):
            if gate.stage_instance_id != stage.id or gate.outcome != "NEEDS_REVISION":
                continue
            rendered = " ".join(gate.reasons)
            for output in definition.output_contracts:
                if output.contract_ref in rendered and all(
                    item.id != self.catalog.contract(output.contract_ref).id for item in implicated
                ):
                    implicated.append(self.catalog.contract(output.contract_ref))
        if implicated:
            return tuple(implicated)
        return tuple(self.catalog.contract(ref) for ref in definition.outputs)

    def _governed_input_artifact_refs(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        definition: StageDefinition,
        consumer_stage: StageInstance | None = None,
    ) -> tuple[str, ...]:
        result: list[str] = []
        for source in state.source_artifact_refs:
            ref = f"{source.get('type')}@{source.get('contract_version')}"
            if ref in definition.required_inputs:
                result.append(str(source["id"]))
        for required_ref in definition.required_inputs:
            for producer in self.catalog.lifecycle.stages:
                if required_ref not in producer.outputs:
                    continue
                for producer_stage in self.current_applicable_stage_instances_for_execution(
                    repository, state, producer.id
                ):
                    if (consumer_stage is not None and consumer_stage.scope_ref
                            and producer.fan_out_by is not None
                            and producer_stage.scope_ref != consumer_stage.scope_ref):
                        continue
                    current = state.current_applicable_artifact_refs(producer_stage.id, required_ref)
                    approved = tuple(item for item in current if item.get("status") == "approved")
                    if len(approved) > 1:
                        raise ValueError(f"multiple current approved artifacts for {required_ref}")
                    result.extend(str(item["id"]) for item in approved)
        return tuple(sorted(set(result)))

    @staticmethod
    def _predecessor_artifact_ref(
        state: CanonicalDemandState, stage: StageInstance, contract_ref: str
    ) -> dict[str, object] | None:
        current = state.current_applicable_artifact_refs(stage.id, contract_ref)
        if len(current) > 1:
            raise CurrentApplicabilityConflictError(
                f"multiple current singleton artifacts for {stage.id!r}/{contract_ref!r}"
            )
        if current:
            return current[0]
        prior_id = stage.supersedes_stage_instance_ref
        while prior_id is not None:
            prior_stage = state.stage(prior_id)
            prior = state.current_applicable_artifact_refs(prior_stage.id, contract_ref)
            if len(prior) > 1:
                raise CurrentApplicabilityConflictError(
                    f"multiple historical singleton artifacts for {prior_stage.id!r}/{contract_ref!r}"
                )
            if prior:
                return prior[0]
            prior_id = prior_stage.supersedes_stage_instance_ref
        return None

    @staticmethod
    def _validation_reports(state: CanonicalDemandState) -> dict[str, ValidationReport]:
        reports = (ValidationReport.from_mapping(item) for item in state.validation_refs)
        return {report.artifact_id: report for report in reports}

    @staticmethod
    def _transition_use_count(state: CanonicalDemandState, definition_id: str) -> int:
        item = next((item for item in state.transition_uses if item.get("transition_definition_id") == definition_id), None)
        return int(str(item.get("count", 0))) if item is not None else 0

    def _current_stage_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage_instance_id: str,
        definition: StageDefinition,
    ) -> tuple[ArtifactCandidate, ...]:
        if state.state_schema_version < 5:
            wanted = {
                str(item["id"])
                for item in state.artifact_refs
                if item.get("status") != "superseded"
                and f"{item.get('contract_id')}@{item.get('contract_version')}" in definition.outputs
            }
            wanted.update(
                str(item["id"])
                for item in state.artifact_refs
                if item.get("status") == "approved"
                and f"{item.get('contract_id')}@{item.get('contract_version')}" in definition.required_inputs
            )
        else:
            wanted = set(
                self._governed_input_artifact_refs(
                    repository, state, definition, state.stage(stage_instance_id)
                )
            )
            for output in definition.outputs:
                wanted.update(
                    str(item["id"])
                    for item in state.current_applicable_artifact_refs(stage_instance_id, output)
                )
        candidates: dict[str, ArtifactCandidate] = {}
        for event in repository.events.read_all():
            if event.type == "artifact.proposed":
                candidate = ArtifactCandidate.from_mapping(
                    _mapping(event.payload.get("artifact", {}))
                )
                if candidate.id in wanted:
                    candidates[candidate.id] = candidate
        return tuple(candidates[identifier] for identifier in sorted(candidates))

    @staticmethod
    def _governed_decisions_for_stage(
        state: CanonicalDemandState, stage_id: str
    ) -> tuple[dict[str, object], ...]:
        decisions = {
            str(item.get("id")): item
            for item in state.decision_refs
            if item.get("id")
        }
        selected: list[dict[str, object]] = []
        for action in state.pending_actions:
            if (
                action.get("stage_instance_id") != stage_id
                or action.get("type") != "human_decision"
                or action.get("status") != "resolved"
            ):
                continue
            decision_id = str(action.get("resolved_by", ""))
            decision = decisions.get(decision_id)
            if decision is None:
                raise ValueError(
                    "resolved human_decision PendingAction references unknown Decision"
                )
            if str(decision.get("status", "accepted")) != "accepted":
                continue
            if not str(decision.get("statement", "")).strip():
                raise ValueError("governed Decision statement is empty")
            selected.append(decision)
        return tuple(sorted(selected, key=lambda item: str(item.get("id", ""))))

    @staticmethod
    def _governed_evidence_refs(state: CanonicalDemandState) -> frozenset[str]:
        refs = {str(item["id"]) for item in state.source_artifact_refs if item.get("id")}
        refs.update(state.approved_artifact_ids)
        refs.update(str(item["id"]) for item in state.human_input_refs if item.get("id"))
        refs.update(str(item["id"]) for item in state.decision_refs if item.get("id"))
        for view in state.context_view_refs:
            refs.update(_strings(view.get("evidence_refs", [])))
        for execution in state.execution_refs:
            if execution.get("validation_capability"):
                refs.update(
                    _strings(execution.get("validation_evidence_refs", []))
                )
        return frozenset(refs)

    def _configured_gap_outcome_for_type(
        self, definition: StageDefinition, gap_type: str
    ) -> str | None:
        matches = tuple(
            outcome
            for outcome, gate_refs in definition.outcome_gate_refs.items()
            if any(
                self.catalog.gate(ref).kind == "gap"
                and self.catalog.gate(ref).gap_type == gap_type
                for ref in gate_refs
            )
        )
        if len(matches) > 1:
            raise ValueError(f"Gap type maps to multiple outcomes: {gap_type!r}")
        return matches[0] if matches else None

    def _prepare_governed_gap_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        result: ExecutionResult,
        run_id: str,
        *,
        execution_id: str,
        max_candidates: int | None = None,
        required_provenance: Mapping[str, str] | None = None,
    ) -> tuple[CanonicalDemandState, tuple[Gap, ...], bool]:
        """Validate gap proposals without persisting a first-class Gap."""
        if not any(
            item.get("id") == execution_id
            and item.get("stage_instance_id") == stage.id
            for item in state.execution_refs
        ):
            raise StateConflictError(
                "gap candidate requires an explicit governed same-stage execution"
            )
        raw = result.outputs.get("gap_candidates", result.outputs.get("gap_candidate", []))
        proposals = _mappings(raw) if isinstance(raw, (list, tuple)) else (_mapping(raw),)
        rejected = False

        def reject(diagnostic: str, output: object) -> None:
            nonlocal rejected, state
            rejected = True
            output_checksum = content_checksum(output)
            if any(
                event.type == "execution.output.rejected"
                and event.execution_id == execution_id
                and event.stage_instance_id == stage.id
                and event.payload.get("diagnostic") == diagnostic
                and event.payload.get("output_checksum") == output_checksum
                for event in repository.events.read_all()
            ):
                return
            state = repository.append(
                event_type="execution.output.rejected",
                payload={
                    "execution_id": execution_id,
                    "diagnostic": diagnostic,
                    "output_checksum": output_checksum,
                },
                run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id,
                stage_instance_id=stage.id,
                execution_id=execution_id,
                causation_id=execution_id,
            )

        if max_candidates is not None and len(proposals) > max_candidates:
            reject("gap_candidate_cardinality_exceeded", raw)
            return state, (), True
        prepared: list[Gap] = []
        for proposal in proposals:
            if not proposal:
                reject("gap_candidate_invalid:empty", proposal)
                continue
            evidence_refs = _strings(proposal.get("evidence_refs", []))
            gap_type = str(proposal.get("type", "")).strip()
            affected_scope_refs = _strings(proposal.get("affected_scope_refs", []))
            if stage.scope_ref:
                if not affected_scope_refs:
                    affected_scope_refs = (stage.scope_ref,)
                elif affected_scope_refs != (stage.scope_ref,):
                    reject("gap_scope_mismatch", proposal)
                    continue
            elif affected_scope_refs:
                canonical_scopes = {unit.id for unit in state.current_applicable_implementation_units()}
                if not set(affected_scope_refs).issubset(canonical_scopes):
                    reject("invalid_affected_scopes", proposal)
                    continue
                affected_scope_refs = tuple(sorted(set(affected_scope_refs)))
            configured_outcome = self._configured_gap_outcome_for_type(definition, gap_type)
            if configured_outcome is None:
                reject(f"gap_type_not_configured:{gap_type}", proposal)
                continue
            transition = self.catalog.lifecycle.transition_for(definition.id, configured_outcome)
            if transition.scope_strategy == "affected_scopes" and not affected_scope_refs:
                reject("invalid_affected_scopes", proposal)
                continue
            unknown_evidence = tuple(
                ref for ref in evidence_refs if ref not in self._governed_evidence_refs(state)
            )
            if unknown_evidence:
                reject(
                    "gap_evidence_not_governed:" + ",".join(unknown_evidence),
                    proposal,
                )
                continue
            provenance = _mapping(proposal.get("provenance", {}))
            if required_provenance is not None and any(
                provenance.get(key) != value
                for key, value in required_provenance.items()
            ):
                reject("gap_provenance_mismatch", proposal)
                continue
            try:
                gap = Gap.create(
                    type=gap_type,
                    origin_stage_instance_ref=stage.id,
                    affected_scope_refs=affected_scope_refs,
                    evidence_refs=evidence_refs,
                    provenance=provenance,
                    causation_ref=execution_id,
                )
            except ValueError as exc:
                reject(f"gap_candidate_invalid:{exc}", proposal)
                continue
            prepared.append(gap)
        return state, tuple(prepared), rejected

    @staticmethod
    def _persist_governed_gap_candidates(
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        gaps: tuple[Gap, ...],
        run_id: str,
    ) -> CanonicalDemandState:
        """Persist already validated first-class Gap candidates idempotently."""
        existing_ids = {str(item.get("id", "")) for item in state.gap_refs}
        for gap in gaps:
            if gap.id in existing_ids:
                continue
            state = repository.append(
                event_type="gap.recorded", payload={"gap": gap.to_mapping()}, run_id=run_id,
                lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id,
                execution_id=gap.causation_ref, causation_id=gap.causation_ref,
            )
            existing_ids.add(gap.id)
        return state

    def _record_gap_candidates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        result: ExecutionResult,
        run_id: str,
        *,
        execution_id: str,
    ) -> tuple[CanonicalDemandState, tuple[Gap, ...]]:
        """Validate and persist executor-proposed gaps through one governed path."""
        state, candidates, _ = self._prepare_governed_gap_candidates(
            repository,
            state,
            stage,
            definition,
            result,
            run_id,
            execution_id=execution_id,
        )
        state = self._persist_governed_gap_candidates(
            repository, state, stage, candidates, run_id
        )
        return state, tuple(Gap.from_mapping(item) for item in state.gap_refs if item.get("status") == "open")

    def _configured_gap_outcome(
        self, definition: StageDefinition, gaps: tuple[Gap, ...]
    ) -> str | None:
        for outcome, gate_refs in definition.outcome_gate_refs.items():
            expected_types = {
                self.catalog.gate(ref).gap_type
                for ref in gate_refs
                if self.catalog.gate(ref).kind == "gap"
            }
            if any(gap.type in expected_types for gap in gaps):
                return outcome
        return None

    def _record_proposals(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        contracts: tuple[ArtifactContract, ...],
        result: ExecutionResult,
        run_id: str,
        *,
        validate_proposals: bool = True,
    ) -> tuple[
        CanonicalDemandState,
        tuple[ArtifactCandidate, ...],
        dict[str, ValidationReport],
        tuple[str, ...],
    ]:
        raw = result.outputs.get("artifacts", [])
        raw_proposals = _mappings(raw)
        expected = {f"{item.id}@{item.version}": item for item in contracts}
        execution_id = str(state.execution_refs[-1]["id"])
        errors: list[str] = []
        candidates: list[ArtifactCandidate] = []
        counts: dict[str, int] = {}
        for proposal in raw_proposals:
            identifier = str(proposal.get("contract_id", ""))
            version = proposal.get("contract_version")
            if not identifier or version is None:
                errors.append("proposal_contract_identity_missing")
                continue
            version_text = str(version)
            if not version_text.isdecimal() or int(version_text) < 1:
                errors.append(f"undeclared_or_wrong_contract:{identifier}@{version_text}")
                continue
            proposal_version = int(version_text)
            ref = f"{identifier}@{proposal_version}"
            contract = expected.get(ref)
            if contract is None:
                errors.append(f"undeclared_or_wrong_contract:{ref}")
                state = repository.append(
                    event_type="execution.output.rejected",
                    payload={"execution_id": execution_id, "diagnostic": f"undeclared_or_wrong_contract:{ref}", "output_checksum": content_checksum(proposal)},
                    run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id, execution_id=execution_id,
                    causation_id=execution_id,
                )
                continue
            output = definition.output_contract(ref)
            if output.cardinality == "singleton" and counts.get(ref, 0) >= 1:
                diagnostic = f"duplicate_singleton_output:{ref}"
                errors.append(diagnostic)
                state = repository.append(
                    event_type="execution.output.rejected",
                    payload={
                        "execution_id": execution_id,
                        "diagnostic": diagnostic,
                        "output_checksum": content_checksum(proposal),
                    },
                    run_id=run_id,
                    lifecycle_instance_id=state.lifecycle_instance.id,
                    stage_instance_id=stage.id,
                    execution_id=execution_id,
                    causation_id=execution_id,
                )
                continue
            prior = (
                self._predecessor_artifact_ref(state, stage, ref)
                if state.state_schema_version >= 5 and output.cardinality == "singleton"
                else None
            )
            revision = (
                int(str(prior.get("artifact_revision", 1))) + 1
                if prior is not None
                else 1
            )
            candidate = ArtifactCandidate.create(
                execution_id=execution_id, contract=contract, payload=_mapping(proposal.get("payload", {})),
                provenance=_mapping(proposal.get("provenance", {})), relations=_mappings(proposal.get("relations", [])),
                stage_instance_id=stage.id if state.state_schema_version >= 5 else "",
                artifact_revision=revision, supersedes_artifact_ref=str(prior["id"]) if prior is not None else None,
            )
            counts[ref] = counts.get(ref, 0) + 1
            if contract.provenance_required and not candidate.provenance:
                errors.append(f"provenance_missing:{ref}")
            invalid_relation_types = sorted(
                {
                    str(relation.get("type", ""))
                    for relation in candidate.relations
                    if str(relation.get("type", "")) not in contract.relation_kinds
                }
            )
            errors.extend(
                f"relation_type_not_allowed:{ref}:{relation_type}"
                for relation_type in invalid_relation_types
            )
            candidates.append(candidate)
            state = repository.append(event_type="artifact.proposed", payload={"artifact": candidate.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=execution_id, causation_id=execution_id)
            if candidate.supersedes_artifact_ref is not None:
                state = repository.append(event_type="artifact.superseded", payload={"artifact_id": candidate.supersedes_artifact_ref}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=execution_id, causation_id=candidate.id)
        for contract in contracts:
            ref = f"{contract.id}@{contract.version}"
            count = counts.get(ref, 0)
            if count == 0:
                errors.append(f"required_output_missing:{ref}")
        validations: dict[str, ValidationReport] = {}
        if not validate_proposals:
            return state, tuple(candidates), validations, tuple(sorted(set(errors)))
        for candidate in candidates:
            contract = expected.get(f"{candidate.contract_id}@{candidate.contract_version}")
            if contract is None:
                continue
            validation = ValidationReport.for_candidate(candidate, contract)
            validations[candidate.id] = validation
            state = repository.append(event_type="artifact.validated", payload={"validation": validation.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, execution_id=execution_id, causation_id=candidate.id)
        return state, tuple(candidates), validations, tuple(sorted(set(errors)))

    def _derive_implementation_unit_candidates(
        self,
        stage: StageInstance,
        definition: StageDefinition,
        artifacts: tuple[ArtifactCandidate, ...],
    ) -> tuple[
        tuple[ImplementationUnitCandidate, ...], tuple[str, ...], tuple[str, ...]
    ]:
        """Derive non-canonical candidates only when configured fan-out consumes them."""

        try:
            transition = self.catalog.lifecycle.transition_for(definition.id, "completed")
        except ValueError:
            return (), (), ()
        if transition.target_stage_id is None:
            return (), (), ()
        target = self.catalog.lifecycle.stage(transition.target_stage_id)
        if target.fan_out_by != "implementation_units":
            return (), (), ()
        raw_candidates: list[ImplementationUnitCandidate] = []
        errors: list[str] = []
        for artifact in artifacts:
            if artifact.stage_instance_id != stage.id:
                continue
            raw = artifact.payload.get("implementation_units", [])
            if not isinstance(raw, list):
                errors.append("implementation_unit_candidates_not_array")
                continue
            for item in raw:
                if not isinstance(item, Mapping):
                    errors.append("implementation_unit_candidate_not_object")
                    continue
                candidate = ImplementationUnitCandidate.from_mapping(item)
                raw_candidates.append(candidate)
                if not candidate.id:
                    errors.append("implementation_unit_id_missing")
                if not candidate.scope:
                    errors.append(f"implementation_unit_scope_missing:{candidate.id}")
                if len(candidate.depends_on) != len(set(candidate.depends_on)):
                    errors.append(f"implementation_unit_dependencies_duplicate:{candidate.id}")
                if candidate.id in candidate.depends_on:
                    errors.append(f"implementation_unit_self_dependency:{candidate.id}")
        identifiers = tuple(item.id for item in raw_candidates if item.id)
        duplicates = {item for item in identifiers if identifiers.count(item) > 1}
        errors.extend(f"implementation_unit_id_duplicate:{item}" for item in sorted(duplicates))
        known = set(identifiers)
        relationship_errors = tuple(
            sorted(
                {
                    f"implementation_unit_dependency_unknown:{candidate.id}:{dependency}"
                    for candidate in raw_candidates
                    for dependency in candidate.depends_on
                    if dependency not in known
                }
            )
        )
        return tuple(raw_candidates), tuple(sorted(set(errors))), relationship_errors

    def _evaluate_stage_gates(
        self,
        repository: DemandRepository,
        state: CanonicalDemandState,
        stage: StageInstance,
        definition: StageDefinition,
        candidates: tuple[ArtifactCandidate, ...],
        validations: Mapping[str, ValidationReport],
        needs: tuple[ContextNeed, ...],
        sources: tuple[SourceArtifact, ...],
        proposal_errors: tuple[str, ...],
        run_id: str,
        *,
        gate_refs: tuple[str, ...],
        gaps: tuple[Gap, ...] = (),
        unit_candidates: tuple[ImplementationUnitCandidate, ...] = (),
        unit_candidate_errors: tuple[str, ...] = (),
        unit_relationship_errors: tuple[str, ...] = (),
    ) -> tuple[CanonicalDemandState, tuple[GateEvaluation, ...]]:
        evaluated: dict[str, GateEvaluation] = {}

        def evaluate(identifier: str) -> GateEvaluation:
            if identifier in evaluated:
                return evaluated[identifier]
            gate = self.catalog.gate(identifier)
            if gate.kind == "composite":
                children = tuple(evaluate(child) for child in gate.input_refs)
                reasons = tuple(reason for child in children for reason in child.reasons)
                applies_completion_errors = identifier in gate_refs and identifier in definition.completion_gate_refs
                if applies_completion_errors:
                    reasons = tuple(sorted(set(reasons + proposal_errors)))
                child_outcomes = tuple(item.outcome for item in children)
                outcome = "NEEDS_REVISION" if proposal_errors and applies_completion_errors else _aggregate_gate(gate, child_outcomes)
                diagnostics: tuple[dict[str, object], ...] = tuple(
                    {"child_id": item.id, "outcome": item.outcome} for item in children
                )
                if gate.aggregation == "at_least":
                    threshold = gate.threshold or 1
                    reachable = sum(item != "FAIL" for item in child_outcomes)
                    if reachable < threshold:
                        reasons = tuple(sorted({*reasons, "composite_unsatisfiable"}))
                        diagnostics = (*diagnostics, {
                            "code": "composite_unsatisfiable",
                            "threshold": threshold,
                            "reachable": reachable,
                            "child_count": len(children),
                        })
                value = GateEvaluation.create(
                    gate=gate, stage_instance_id=stage.id, outcome=outcome, reasons=reasons,
                    child_evaluation_ids=tuple(item.id for item in children), evaluated_input_refs=gate.input_refs,
                    diagnostics=diagnostics,
                )
            elif gate.kind == "context":
                unresolved = tuple(item.id for item in needs if item.requirement == "required" and item.status not in {"satisfied", "waived"})
                value = GateEvaluation.create(gate=gate, stage_instance_id=stage.id, outcome="BLOCKED" if unresolved else "PASS", reasons=unresolved, evaluated_input_refs=gate.input_refs)
            elif gate.kind == "gap":
                supporting_refs = {
                    evidence_ref
                    for need in needs
                    if need.status == "satisfied"
                    and need.kind in gate.evidence_need_kinds
                    for evidence_ref in need.evidence_refs
                }
                supporting_refs.update(
                    evidence_ref
                    for view in state.context_view_refs
                    if view.get("stage_instance_ref") == stage.id
                    for evidence_ref in _strings(view.get("evidence_refs", []))
                )
                matching = tuple(
                    gap for gap in gaps
                    if gap.type == gate.gap_type
                    and gap.origin_stage_instance_ref == stage.id
                    and gap.status == "open"
                    and gap.evidence_refs
                    and set(gap.evidence_refs).issubset(supporting_refs)
                )
                value = GateEvaluation.create(
                    gate=gate,
                    stage_instance_id=stage.id,
                    outcome="PASS" if matching else "NEEDS_REVISION",
                    reasons=() if matching else (f"gap_missing_or_insufficient_evidence:{gate.gap_type}",),
                    evaluated_input_refs=tuple(gap.id for gap in matching),
                    diagnostics=tuple(
                        {
                            "gap_id": gap.id,
                            "type": gap.type,
                            "evidence_need_kinds": list(gate.evidence_need_kinds),
                        }
                        for gap in matching
                    ),
                )
            else:
                assessment = evaluate_assessment_predicate(
                    self, repository, state, stage, definition, candidates, sources, gate,
                )
                if assessment is not None:
                    evaluated[identifier] = assessment
                    return assessment
                symbolic = set(gate.input_refs)
                if "implementation-unit-candidates" in symbolic:
                    reasons = unit_candidate_errors
                    if not unit_candidates:
                        reasons = (*reasons, "implementation_unit_candidates_missing")
                    value = GateEvaluation.create(
                        gate=gate,
                        stage_instance_id=stage.id,
                        outcome="NEEDS_REVISION" if reasons else "PASS",
                        reasons=tuple(sorted(set(reasons))),
                        evaluated_input_refs=tuple(
                            stable_id("implementation-unit-candidate", item.to_mapping())
                            for item in unit_candidates
                        ),
                        diagnostics=tuple(item.to_mapping() for item in unit_candidates),
                    )
                    evaluated[identifier] = value
                    return value
                if "implementation-unit-relationships" in symbolic:
                    value = GateEvaluation.create(
                        gate=gate,
                        stage_instance_id=stage.id,
                        outcome=(
                            "NEEDS_REVISION" if unit_relationship_errors else "PASS"
                        ),
                        reasons=unit_relationship_errors,
                        evaluated_input_refs=tuple(
                            stable_id("implementation-unit-candidate", item.to_mapping())
                            for item in unit_candidates
                        ),
                    )
                    evaluated[identifier] = value
                    return value
                if "artifact-scope-match" in symbolic:
                    payload_scoped = tuple(
                        candidate
                        for candidate in candidates
                        if str(candidate.payload.get("unit_ref", "")) == stage.scope_ref
                    )
                    relation_scoped = tuple(
                        candidate
                        for candidate in payload_scoped
                        if any(
                            relation.get("type") == "scoped-to"
                            and relation.get("target_ref") == stage.scope_ref
                            for relation in candidate.relations
                        )
                    )
                    reasons = ()
                    if not stage.scope_ref or len(payload_scoped) != 1:
                        reasons = ("artifact_scope_mismatch",)
                    elif len(relation_scoped) != 1:
                        reasons = ("artifact_scope_relation_missing",)
                    value = GateEvaluation.create(
                        gate=gate,
                        stage_instance_id=stage.id,
                        outcome="NEEDS_REVISION" if reasons else "PASS",
                        reasons=reasons,
                        evaluated_input_refs=tuple(item.id for item in relation_scoped),
                        diagnostics=(
                            {
                                "scope_ref": stage.scope_ref,
                                "candidate_unit_refs": [
                                    str(item.payload.get("unit_ref", ""))
                                    for item in candidates
                                ],
                            },
                        ),
                    )
                    evaluated[identifier] = value
                    return value
                referenced = tuple(self.catalog.contract(ref) for ref in gate.input_refs)
                traceable = tuple(item for item in referenced if item.traceability)
                if gate.kind == "validation" and traceable:
                    reasons = self._traceability_errors(traceable, candidates, sources)
                else:
                    reasons = tuple(error for error in proposal_errors if any(ref in error for ref in gate.input_refs)) + tuple(
                        f"artifact_invalid:{candidate.id}" for candidate in candidates
                        if f"{candidate.contract_id}@{candidate.contract_version}" in gate.input_refs
                        and (candidate.id not in validations or not validations[candidate.id].valid)
                    )
                present_refs = {f"{item.contract_id}@{item.contract_version}" for item in candidates}
                reasons += tuple(f"artifact_missing:{ref}" for ref in gate.input_refs if ref not in present_refs)
                value = GateEvaluation.create(gate=gate, stage_instance_id=stage.id, outcome="NEEDS_REVISION" if reasons else "PASS", reasons=reasons, evaluated_input_refs=gate.input_refs)
            evaluated[identifier] = value
            return value

        values = tuple(evaluate(identifier) for identifier in gate_refs)
        for value in tuple(evaluated.values()):
            predecessors = value.child_evaluation_ids or tuple(candidate.id for candidate in candidates if f"{candidate.contract_id}@{candidate.contract_version}" in value.evaluated_input_refs)
            state = repository.append(event_type="gate.evaluated", payload={"gate_evaluation": value.to_mapping()}, run_id=run_id, lifecycle_instance_id=state.lifecycle_instance.id, stage_instance_id=stage.id, causation_id=predecessors[0] if predecessors else stage.id)
        return state, values

    @staticmethod
    def _traceability_errors(contracts: tuple[ArtifactContract, ...], candidates: tuple[ArtifactCandidate, ...], sources: tuple[SourceArtifact, ...]) -> tuple[str, ...]:
        errors: list[str] = []
        by_ref = {f"{item.contract_id}@{item.contract_version}": item for item in candidates}
        sources_by_ref = {f"{item.type}@{item.contract_version}": item for item in sources}
        for contract in contracts:
            candidate = by_ref.get(f"{contract.id}@{contract.version}")
            if candidate is None:
                errors.append(f"traceability_artifact_missing:{contract.id}@{contract.version}")
                continue
            rule = contract.traceability
            for path in _strings(rule.get("payload_reference_paths", [])):
                source_ref = str(rule.get("source_contract_ref", ""))
                source = sources_by_ref.get(source_ref)
                upstream = by_ref.get(source_ref)
                governed_payload = source.content if source is not None else (upstream.payload if upstream is not None else {})
                known = set(_path_values(governed_payload, str(rule.get("source_identifier_path", ""))))
                values = set(_path_values(candidate.payload, path))
                if not values or not values.issubset(known):
                    errors.append(f"traceability_payload_invalid:{contract.id}@{contract.version}")
            relation_kinds = set(_strings(rule.get("relation_kinds", [])))
            target_refs = set(_strings(rule.get("relation_target_contract_refs", [])))
            matching_relations = tuple(item for item in candidate.relations if str(item.get("type", "")) in relation_kinds)
            if relation_kinds and not matching_relations:
                errors.append(f"traceability_relation_missing:{contract.id}@{contract.version}")
            for relation in matching_relations:
                target_ref = str(relation.get("target_ref", ""))
                try:
                    _contract_parts(target_ref)
                except ValueError:
                    errors.append(f"traceability_relation_target_invalid:{contract.id}@{contract.version}")
                    continue
                governed_targets = set(by_ref).union(sources_by_ref)
                if target_ref not in governed_targets or (target_refs and target_ref not in target_refs):
                    errors.append(f"traceability_relation_target_not_governed:{contract.id}@{contract.version}")
        return tuple(sorted(set(errors)))


def _path_values(value: object, path: str) -> tuple[str, ...]:
    current: list[object] = [value]
    for raw_part in path.split("."):
        array = raw_part.endswith("[]")
        part = raw_part[:-2] if array else raw_part
        next_values: list[object] = []
        for item in current:
            if isinstance(item, Mapping) and part in item:
                selected = item[part]
                if array and isinstance(selected, list):
                    next_values.extend(selected)
                elif not array:
                    next_values.append(selected)
        current = next_values
    flattened: list[object] = []
    for item in current:
        flattened.extend(item if isinstance(item, list) else [item])
    return tuple(str(item) for item in flattened if isinstance(item, (str, int)))


def _aggregate_gate(gate: GateDefinition, outcomes: tuple[str, ...]) -> str:
    if gate.aggregation == "all":
        return _aggregate_all(outcomes)
    passes = sum(item == "PASS" for item in outcomes)
    if gate.aggregation == "any":
        if passes:
            return "PASS"
        if any(item == "NEEDS_REVISION" for item in outcomes):
            return "NEEDS_REVISION"
        if any(item == "BLOCKED" for item in outcomes):
            return "BLOCKED"
        return "FAIL"
    threshold = gate.threshold or 1
    if passes >= threshold:
        return "PASS"
    revisions = sum(item == "NEEDS_REVISION" for item in outcomes)
    blocked = sum(item == "BLOCKED" for item in outcomes)
    if passes + revisions >= threshold:
        return "NEEDS_REVISION"
    if passes + revisions + blocked >= threshold:
        return "BLOCKED"
    return "FAIL"


def _aggregate_all(outcomes: tuple[str, ...]) -> str:
    if any(item == "FAIL" for item in outcomes):
        return "FAIL"
    if any(item == "BLOCKED" for item in outcomes):
        return "BLOCKED"
    if any(item == "NEEDS_REVISION" for item in outcomes):
        return "NEEDS_REVISION"
    return "PASS"
