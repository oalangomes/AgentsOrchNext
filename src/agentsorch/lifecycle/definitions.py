"""Generic, deterministic contracts for the governed lifecycle Slice 0.

The module deliberately contains no organization or executor specific concepts.
It models only the minimal lifecycle vertical needed to turn a governed
ExecutionResult into validated artifact, gate, outcome and transition facts.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from collections.abc import Mapping
from pathlib import Path
from typing import Never

from jsonschema import Draft202012Validator

from agentsorch.contracts import Demand, content_checksum, stable_id, utc_now


GATE_OUTCOMES = frozenset({"PASS", "FAIL", "NEEDS_REVISION", "BLOCKED"})
CONFIGURED_VALIDATION_OUTCOMES = frozenset(
    {"PASS", "FAIL", "UNAVAILABLE", "NOT_APPLICABLE"}
)
RESULT_COMPATIBILITY_OUTCOMES = frozenset(
    {"compatible", "requires_revalidation", "stale"}
)
TERMINAL_DEMAND_STATUSES = frozenset({"completed", "failed", "cancelled"})


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value)


def _mapping_tuple(value: object) -> tuple[dict[str, object], ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(_mapping(item) for item in value)


def _schema_required_fields(payload_schema: str) -> tuple[str, ...]:
    """Read the local declared payload schema when rehydrating a canonical contract."""

    if not payload_schema:
        return ()
    path = (Path(__file__).resolve().parents[3] / payload_schema).resolve()
    if not path.is_file():
        return ()
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ()
    if not isinstance(schema, Mapping):
        return ()
    return _string_tuple(schema.get("required", []))


def _payload_schema_path(payload_schema: str) -> Path:
    if not payload_schema:
        raise ValueError("Slice 0 artifact contracts require a resolvable payload schema")
    root = Path(__file__).resolve().parents[3]
    candidate = (root / payload_schema).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise ValueError(f"artifact payload schema is not resolvable: {payload_schema!r}")
    return candidate


@dataclass(frozen=True)
class SourceArtifact:
    """An authoritative input preserved separately from derived artifacts."""

    id: str
    type: str
    content: dict[str, object]
    source: str
    revision: str = ""
    provenance: dict[str, object] = field(default_factory=dict)
    checksum: str = ""
    contract_version: int = 1
    media_type: str = ""
    content_ref: str = ""
    checksum_version: int = 2

    def with_checksum(self) -> SourceArtifact:
        """Return a copy with a recomputed checksum."""
        return replace(
            self, checksum=content_checksum(self._checksum_payload()), checksum_version=2
        )

    def checksum_is_valid(self) -> bool:
        """Accept the historical checksum shape only for a legacy source shape."""

        if not self.checksum:
            return False
        if self.checksum_version == 2:
            return self.checksum == content_checksum(self._checksum_payload())
        if self.checksum_version != 1 or not self._is_legacy_shape():
            return False
        return self.checksum == content_checksum(
            self._checksum_payload(legacy=True)
        )

    def content_identity(self) -> dict[str, object]:
        """Identity used to prevent source-id reuse without rewriting its checksum."""

        return self._checksum_payload()

    def _is_legacy_shape(self) -> bool:
        return self.contract_version == 1 and not self.media_type and not self.content_ref

    def _checksum_payload(self, *, legacy: bool = False) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": self.id,
            "type": self.type,
            "content": self.content,
            "source": self.source,
            "revision": self.revision,
            "provenance": self.provenance,
        }
        if not legacy:
            payload.update(
                {
                    "contract_version": self.contract_version,
                    "media_type": self.media_type,
                    "content_ref": self.content_ref,
                }
            )
        return payload

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> SourceArtifact:
        """Create an instance from a mapping."""
        artifact = cls(
            id=str(data["id"]),
            type=str(data["type"]),
            content=_mapping(data.get("content", {})),
            source=str(data.get("source", "")),
            revision=str(data.get("revision", "")),
            provenance=_mapping(data.get("provenance", {})),
            checksum=str(data.get("checksum", "")),
            contract_version=int(str(data.get("contract_version", 1))),
            media_type=str(data.get("media_type", "")),
            content_ref=str(data.get("content_ref", "")),
            checksum_version=int(
                str(
                    data.get(
                        "checksum_version",
                        2 if any(key in data for key in ("contract_version", "media_type", "content_ref")) else 1,
                    )
                )
            ),
        )
        return artifact.with_checksum() if not artifact.checksum else artifact

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self if self.checksum else self.with_checksum())


@dataclass(frozen=True)
class EntryRequirement:
    """A configured lifecycle admission prerequisite, never a Stage input."""

    contract_ref: str
    required: bool = True
    allowed_media_types: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> EntryRequirement:
        """Create an instance from a mapping."""
        return cls(
            contract_ref=str(data["contract_ref"]),
            required=bool(data.get("required", True)),
            allowed_media_types=_string_tuple(data.get("allowed_media_types", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {
            "contract_ref": self.contract_ref,
            "required": self.required,
            "allowed_media_types": list(self.allowed_media_types),
        }


@dataclass(frozen=True)
class OutputContract:
    """Configured output cardinality; v2 never infers singleton from a ref."""

    contract_ref: str
    cardinality: str

    def __post_init__(self) -> None:
        if self.cardinality not in {"singleton", "multiple"}:
            raise ValueError("output cardinality must be singleton or multiple")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> OutputContract:
        """Create an instance from a mapping."""
        return cls(contract_ref=str(data["contract_ref"]), cardinality=str(data["cardinality"]))

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {"contract_ref": self.contract_ref, "cardinality": self.cardinality}


@dataclass(frozen=True)
class ArtifactContract:
    """A declarative Slice 0 contract with a resolvable payload schema."""

    id: str
    version: int
    required_fields: tuple[str, ...] = ()
    payload_schema: str = ""
    provenance_required: bool = True
    relation_kinds: tuple[str, ...] = ()
    schema_version: int = 1
    traceability: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.schema_version not in {1, 2}:
            raise ValueError("unsupported ArtifactContract schema version")
        if self.schema_version == 1 and self.traceability:
            raise ValueError("v1 ArtifactContract cannot carry traceability rules")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ArtifactContract:
        """Create an instance from a mapping."""
        payload_schema = str(data.get("payload_schema", ""))
        required_fields = _string_tuple(data.get("required_fields", []))
        return cls(
            id=str(data["id"]),
            version=int(str(data["version"])),
            required_fields=required_fields or _schema_required_fields(payload_schema),
            payload_schema=payload_schema,
            provenance_required=bool(data.get("provenance_required", True)),
            relation_kinds=_string_tuple(data.get("relation_kinds", [])),
            schema_version=int(str(data.get("schema_version", 1))),
            traceability=_mapping(data.get("traceability", {})),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "version": self.version,
            "required_fields": list(self.required_fields),
            "payload_schema": self.payload_schema,
            "provenance_required": self.provenance_required,
            "relation_kinds": list(self.relation_kinds),
            "schema_version": self.schema_version,
            "traceability": self.traceability,
        }
        if self.schema_version == 1:
            mapping.pop("schema_version", None)
            mapping.pop("traceability", None)
        return mapping


@dataclass(frozen=True)
class CapabilityBinding:
    """Resolution of a semantic capability without coupling it to an executor."""

    id: str
    capabilities: tuple[str, ...]
    implementation_kind: str
    availability_probe: str
    allowed_scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.capabilities:
            raise ValueError("a capability binding must declare at least one capability")
        if self.implementation_kind not in {
            "fake_executor",
            "executor",
            "script",
            "skill",
            "agent",
            "service",
        }:
            raise ValueError("capability binding implementation kind is invalid")
        if not self.availability_probe:
            raise ValueError("a capability binding must declare an availability probe")

    def supports(self, capability: str) -> bool:
        """Return whether this definition supports the requested capability."""
        return capability in self.capabilities

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> CapabilityBinding:
        """Create an instance from a mapping."""
        legacy_capability = data.get("capability")
        capabilities = _string_tuple(data.get("capabilities", []))
        if not capabilities and legacy_capability is not None:
            capabilities = (str(legacy_capability),)
        return cls(
            id=str(data["id"]),
            capabilities=capabilities,
            implementation_kind=str(data.get("implementation_kind", "fake_executor")),
            availability_probe=str(
                data.get("availability_probe", "slice0-deterministic-fake-executor")
            ),
            allowed_scopes=_string_tuple(data.get("allowed_scopes", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self)


@dataclass(frozen=True)
class GateDefinition:
    """Declarative gate configuration; evaluations are represented separately."""

    id: str
    kind: str = "validation"
    aggregation: str = "all"
    input_refs: tuple[str, ...] = ("artifact", "validation-report")
    threshold: int | None = None
    schema_version: int = 1
    gap_type: str = ""
    evidence_need_kinds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in {
            "artifact", "context", "validation", "approval", "publication", "composite", "gap",
        }:
            raise ValueError("gate kind is invalid")
        if self.aggregation not in {"all", "any", "at_least"}:
            raise ValueError("gate aggregation is invalid")
        if not self.input_refs:
            raise ValueError("a gate must declare its governed input refs")
        if self.aggregation == "at_least" and (self.threshold is None or self.threshold < 1):
            raise ValueError("an at_least gate requires a positive threshold")
        if self.aggregation != "at_least" and self.threshold is not None:
            raise ValueError("only an at_least gate may declare a threshold")
        if self.schema_version not in {1, 2, 3}:
            raise ValueError("unsupported GateDefinition schema version")
        if self.schema_version == 1 and (
            self.kind == "gap" or self.gap_type or self.evidence_need_kinds
        ):
            raise ValueError("v1 GateDefinition cannot carry Gap semantics")
        if self.schema_version == 2 and self.evidence_need_kinds:
            raise ValueError("v2 GateDefinition cannot carry Gap evidence sufficiency semantics")
        if self.kind == "gap":
            if self.schema_version not in {2, 3} or not self.gap_type:
                raise ValueError("a Gap gate requires v2+ and an expected gap type")
            if self.schema_version == 3 and not self.evidence_need_kinds:
                raise ValueError("a v3 Gap gate requires governed evidence need kinds")
        elif self.gap_type or self.evidence_need_kinds:
            raise ValueError("only a Gap gate may declare Gap evidence semantics")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateDefinition:
        """Create an instance from a mapping."""
        threshold = data.get("threshold")
        return cls(
            id=str(data["id"]),
            kind=str(data.get("kind", "validation")),
            aggregation=str(data.get("aggregation", "all")),
            input_refs=_string_tuple(data.get("input_refs", ["artifact", "validation-report"])),
            threshold=int(str(threshold)) if threshold is not None else None,
            schema_version=int(str(data.get("schema_version", 1))),
            gap_type=str(data.get("gap_type", "")),
            evidence_need_kinds=_string_tuple(data.get("evidence_need_kinds", [])),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "kind": self.kind,
            "aggregation": self.aggregation,
            "input_refs": list(self.input_refs),
        }
        if self.threshold is not None:
            mapping["threshold"] = self.threshold
        if self.schema_version in {2, 3}:
            mapping["schema_version"] = self.schema_version
            mapping["gap_type"] = self.gap_type
        if self.schema_version == 3:
            mapping["evidence_need_kinds"] = list(self.evidence_need_kinds)
        return mapping


@dataclass(frozen=True)
class StageDefinition:
    """The canonical v1 lifecycle stage primitive, and nothing else."""

    id: str
    role_profile_ref: str = ""
    execution_policy_ref: str = ""
    required_inputs: tuple[str, ...] = ()
    optional_inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    completion_gate_refs: tuple[str, ...] = ()
    allowed_outcomes: tuple[str, ...] = ()
    schema_version: int = 1
    output_contracts: tuple[OutputContract, ...] = ()
    max_correction_attempts: int | None = None
    context_need_kinds: tuple[str, ...] = ()
    outcome_gate_refs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    fan_out_by: str | None = None
    join: str | None = None

    def __post_init__(self) -> None:
        if not self.role_profile_ref or not self.execution_policy_ref:
            raise ValueError("canonical StageDefinition requires role and policy refs")
        if not self.outputs:
            raise ValueError("canonical StageDefinition requires at least one output")
        if not self.completion_gate_refs:
            raise ValueError("canonical StageDefinition requires at least one completion gate")
        if not self.allowed_outcomes:
            raise ValueError("canonical StageDefinition requires at least one allowed outcome")
        if self.schema_version not in {1, 2, 3, 4, 5}:
            raise ValueError("unsupported StageDefinition schema version")
        if self.schema_version == 1:
            if self.fan_out_by not in {None, "implementation_units"}:
                raise ValueError("unsupported v1 StageDefinition fan_out_by")
            if self.join not in {None, "all"}:
                raise ValueError("unsupported v1 StageDefinition join")
        elif self.schema_version in {2, 3, 4} and (
            self.fan_out_by is not None or self.join is not None
        ):
            raise ValueError("v2-v4 StageDefinition cannot carry v1 fan-out declarations")
        elif self.schema_version == 5:
            if self.fan_out_by not in {None, "implementation_units"}:
                raise ValueError("unsupported v5 StageDefinition fan_out_by")
            if self.join not in {None, "all"}:
                raise ValueError("unsupported v5 StageDefinition join")
            identifier, separator, version = self.role_profile_ref.rpartition("@")
            if not separator or not identifier or not version.isdecimal() or int(version) < 1:
                raise ValueError("v5 StageDefinition requires a versioned role_profile_ref")
        if self.schema_version in {2, 3, 4, 5}:
            refs = tuple(item.contract_ref for item in self.output_contracts)
            if refs != self.outputs:
                raise ValueError("v2 stage output contracts must exactly describe outputs")
            if len(refs) != len(set(refs)):
                raise ValueError("v2 stage output contracts must be unique")
            if self.max_correction_attempts is None or self.max_correction_attempts < 0:
                raise ValueError("v2 stage requires a non-negative correction limit")
            if self.schema_version == 2 and self.context_need_kinds:
                raise ValueError("v2 stage cannot carry v3 context requirements")
        elif self.output_contracts or self.max_correction_attempts is not None or self.context_need_kinds or self.outcome_gate_refs:
            raise ValueError("v1 stage cannot carry v2 output cardinality or correction policy")
        if self.schema_version < 4 and self.outcome_gate_refs:
            raise ValueError("v1-v3 StageDefinition cannot carry outcome gate refs")
        if self.schema_version in {4, 5}:
            for outcome, refs in self.outcome_gate_refs.items():
                if outcome not in self.allowed_outcomes:
                    raise ValueError("outcome gate refs require an allowed semantic outcome")
                if outcome == "completed":
                    raise ValueError("completed must be governed by completion gates")
                if not refs:
                    raise ValueError("outcome gate refs must not be empty")
        if any(outcome in {"needs_revision", "blocked"} for outcome in self.allowed_outcomes):
            raise ValueError("needs_revision and blocked are not StageOutcomes")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageDefinition:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 1)))
        allowed_fields = {
            "schema_version", "id", "role_profile_ref", "execution_policy_ref",
            "required_inputs", "optional_inputs", "outputs", "output_contracts",
            "completion_gate_refs", "allowed_outcomes", "max_correction_attempts",
            "context_need_kinds",
        }
        if schema_version in {1, 5}:
            allowed_fields.update({"fan_out_by", "join"})
        if schema_version in {4, 5}:
            allowed_fields.add("outcome_gate_refs")
        unknown = set(data) - allowed_fields
        if unknown:
            raise ValueError(f"unknown StageDefinition fields for v{schema_version}: {sorted(unknown)}")
        raw_outcome_gates = _mapping(data.get("outcome_gate_refs", {}))
        return cls(
            id=str(data["id"]),
            role_profile_ref=str(data.get("role_profile_ref", "")),
            execution_policy_ref=str(data.get("execution_policy_ref", "")),
            required_inputs=_string_tuple(data.get("required_inputs", [])),
            optional_inputs=_string_tuple(data.get("optional_inputs", [])),
            outputs=_string_tuple(data.get("outputs", [])),
            completion_gate_refs=_string_tuple(data.get("completion_gate_refs", [])),
            allowed_outcomes=_string_tuple(data.get("allowed_outcomes", [])),
            schema_version=schema_version,
            fan_out_by=(
                str(data["fan_out_by"]) if "fan_out_by" in data else None
            ),
            join=str(data["join"]) if "join" in data else None,
            output_contracts=tuple(
                OutputContract.from_mapping(item)
                for item in _mapping_tuple(data.get("output_contracts", []))
            ),
            max_correction_attempts=(
                int(str(data["max_correction_attempts"]))
                if data.get("max_correction_attempts") is not None
                else None
            ),
            context_need_kinds=_string_tuple(data.get("context_need_kinds", [])),
            outcome_gate_refs={str(outcome): _string_tuple(refs) for outcome, refs in raw_outcome_gates.items()},
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "role_profile_ref": self.role_profile_ref,
            "execution_policy_ref": self.execution_policy_ref,
            "required_inputs": list(self.required_inputs),
            "optional_inputs": list(self.optional_inputs),
            "outputs": list(self.outputs),
            "completion_gate_refs": list(self.completion_gate_refs),
            "allowed_outcomes": list(self.allowed_outcomes),
        }
        if self.schema_version in {1, 5}:
            if self.fan_out_by is not None:
                mapping["fan_out_by"] = self.fan_out_by
            if self.join is not None:
                mapping["join"] = self.join
        if self.schema_version in {2, 3, 4, 5}:
            mapping["schema_version"] = self.schema_version
            mapping["output_contracts"] = [item.to_mapping() for item in self.output_contracts]
            mapping["max_correction_attempts"] = self.max_correction_attempts
        if self.schema_version in {3, 4, 5}:
            mapping["context_need_kinds"] = list(self.context_need_kinds)
        if self.schema_version in {4, 5}:
            mapping["outcome_gate_refs"] = {outcome: list(refs) for outcome, refs in self.outcome_gate_refs.items()}
        return mapping

    def output_contract(self, contract_ref: str) -> OutputContract:
        """Return the declared output contract."""
        if self.schema_version not in {2, 3, 4, 5}:
            raise ValueError("output cardinality is not expressed by a v1 StageDefinition")
        for output in self.output_contracts:
            if output.contract_ref == contract_ref:
                return output
        raise ValueError(f"output contract is not declared by stage: {contract_ref!r}")


@dataclass(frozen=True)
class ResolvedStageExecutionContract:
    """Internal Slice 0 resolution; never serialized as StageDefinition."""

    stage_ref: str
    objective: str
    required_capability: str
    artifact_contract: ArtifactContract
    gate: GateDefinition
    successful_outcome: str


class StageResolutionRegistry:
    """Explicit Harness/runtime configuration for resolving canonical stages."""

    def __init__(self, resolutions: tuple[ResolvedStageExecutionContract, ...]) -> None:
        """Initialize the StageResolutionRegistry."""
        stage_refs = [item.stage_ref for item in resolutions]
        if len(stage_refs) != len(set(stage_refs)):
            raise ValueError("stage resolutions must have unique stage_ref values")
        self._resolutions = {item.stage_ref: item for item in resolutions}

    def resolve(self, stage: StageDefinition) -> ResolvedStageExecutionContract:
        """Resolve the requested value."""
        try:
            resolved = self._resolutions[stage.id]
        except KeyError as exc:
            raise ValueError(f"no Slice 0 resolution configured for stage: {stage.id}") from exc
        if resolved.successful_outcome not in stage.allowed_outcomes:
            raise ValueError("resolved outcome is not allowed by canonical StageDefinition")
        if resolved.gate.id not in stage.completion_gate_refs:
            raise ValueError("resolved gate is not declared by canonical StageDefinition")
        artifact_ref = f"{resolved.artifact_contract.id}@{resolved.artifact_contract.version}"
        if artifact_ref not in stage.outputs:
            raise ValueError(
                "resolved ArtifactContract is not declared by canonical StageDefinition.outputs"
            )
        return resolved


@dataclass(frozen=True)
class TransitionDefinition:
    """One explicitly allowed routing rule, including explicit bounded-loop policy."""

    from_stage_id: str
    outcome: str
    target_stage_id: str | None = None
    terminal_status: str | None = None
    schema_version: int = 1
    max_uses: int | None = None
    scope_strategy: str = ""
    preserve_scope: bool | None = None

    def __post_init__(self) -> None:
        if (self.target_stage_id is None) == (self.terminal_status is None):
            raise ValueError("a transition must have exactly one target or terminal status")
        if self.terminal_status is not None and self.terminal_status not in TERMINAL_DEMAND_STATUSES:
            raise ValueError("transition terminal status is invalid")
        if self.schema_version not in {1, 2, 3, 4}:
            raise ValueError("unsupported TransitionDefinition schema version")
        if self.schema_version == 1 and (self.max_uses is not None or self.scope_strategy):
            raise ValueError("v1 TransitionDefinition cannot carry v2 loop policy")
        if self.schema_version in {2, 3, 4}:
            if self.preserve_scope is not None:
                raise ValueError("v2+ TransitionDefinition uses scope_strategy, not preserve_scope")
            if not self.scope_strategy:
                raise ValueError("v2 TransitionDefinition requires a scope strategy")
            allowed_strategies = {"unscoped"} if self.schema_version == 2 else {
                "unscoped", "preserve_origin"
            }
            if self.schema_version == 4:
                allowed_strategies.add("affected_scopes")
            if self.scope_strategy not in allowed_strategies:
                raise ValueError("unsupported v2 transition scope strategy")
            if self.max_uses is not None and self.max_uses < 1:
                raise ValueError("transition max_uses must be positive")

    @property
    def identity(self) -> str:
        """Return the stable identity tuple."""
        return stable_id("transition-definition", self.to_mapping())

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> TransitionDefinition:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 1)))
        allowed = {"from_stage_id", "outcome", "target_stage_id", "terminal_status", "schema_version", "preserve_scope"}
        if schema_version in {2, 3, 4}:
            allowed.update({"max_uses", "scope_strategy"})
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(f"unknown TransitionDefinition fields for v{schema_version}: {sorted(unknown)}")
        target = data.get("target_stage_id")
        terminal = data.get("terminal_status")
        return cls(
            from_stage_id=str(data["from_stage_id"]), outcome=str(data["outcome"]),
            target_stage_id=str(target) if target is not None else None,
            terminal_status=str(terminal) if terminal is not None else None,
            schema_version=schema_version,
            max_uses=int(str(data["max_uses"])) if data.get("max_uses") is not None else None,
            scope_strategy=str(data.get("scope_strategy", "")),
            preserve_scope=(
                bool(data["preserve_scope"]) if data.get("preserve_scope") is not None else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        data: dict[str, object] = {"from_stage_id": self.from_stage_id, "outcome": self.outcome}
        if self.target_stage_id is not None:
            data["target_stage_id"] = self.target_stage_id
        if self.terminal_status is not None:
            data["terminal_status"] = self.terminal_status
        if self.preserve_scope is not None:
            data["preserve_scope"] = self.preserve_scope
        if self.schema_version in {2, 3, 4}:
            data.update({"schema_version": self.schema_version, "scope_strategy": self.scope_strategy})
            if self.max_uses is not None:
                data["max_uses"] = self.max_uses
        return data


@dataclass(frozen=True)
class LifecycleDefinition:
    """Versioned declarative lifecycle configuration."""

    id: str
    version: int
    stages: tuple[StageDefinition, ...]
    transitions: tuple[TransitionDefinition, ...]
    entry_stage: str
    schema_version: int = 1
    entry_requirements: tuple[EntryRequirement, ...] = ()

    def __post_init__(self) -> None:
        if not self.stages:
            raise ValueError("a lifecycle must define at least one stage")
        stage_ids = [stage.id for stage in self.stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("lifecycle stage ids must be unique")
        known = set(stage_ids)
        if not self.entry_stage:
            raise ValueError("lifecycle entry_stage is required")
        if self.entry_stage not in known:
            raise ValueError(f"unknown lifecycle entry stage: {self.entry_stage}")
        transition_keys = [(item.from_stage_id, item.outcome) for item in self.transitions]
        if len(transition_keys) != len(set(transition_keys)):
            raise ValueError("lifecycle transitions must be unique per stage and outcome")
        for transition in self.transitions:
            if transition.from_stage_id not in known:
                raise ValueError(f"unknown transition source stage: {transition.from_stage_id}")
            if (
                transition.target_stage_id is not None
                and transition.target_stage_id not in known
            ):
                raise ValueError(
                    f"unknown transition target stage: {transition.target_stage_id}"
                )
        for transition in self.transitions:
            if transition.scope_strategy == "affected_scopes" and (
                transition.target_stage_id is None
                or self.stage(transition.target_stage_id).fan_out_by != "implementation_units"
            ):
                raise ValueError("affected_scopes requires a canonical unit fan-out target")
        for stage in self.stages:
            for outcome in stage.allowed_outcomes:
                matching = sum(
                    (item.from_stage_id, item.outcome) == (stage.id, outcome)
                    for item in self.transitions
                )
                if matching != 1:
                    raise ValueError(
                        "lifecycle stage allowed outcome must have exactly one transition"
                    )
        if self.schema_version not in {1, 2, 3, 4, 5}:
            raise ValueError("unsupported LifecycleDefinition schema version")
        if self.schema_version in {2, 3, 4, 5} and not self.entry_requirements:
            raise ValueError("v2+ lifecycle requires explicit entry requirements")
        if self.schema_version == 1 and self.entry_requirements:
            raise ValueError("v1 lifecycle cannot carry entry requirements")
        refs = [item.contract_ref for item in self.entry_requirements]
        if len(refs) != len(set(refs)):
            raise ValueError("entry requirements must be unique per artifact contract")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LifecycleDefinition:
        """Create an instance from a mapping."""
        entry_stage = data.get("entry_stage")
        if not isinstance(entry_stage, str) or not entry_stage:
            raise ValueError("lifecycle entry_stage is required")
        schema_version = int(str(data.get("schema_version", 1)))
        entry = _mapping(data.get("entry", {}))
        return cls(
            id=str(data["id"]),
            version=int(str(data["version"])),
            stages=tuple(
                StageDefinition.from_mapping(item)
                for item in _mapping_tuple(data.get("stages", []))
            ),
            transitions=tuple(
                TransitionDefinition.from_mapping(item)
                for item in _mapping_tuple(data.get("transitions", []))
            ),
            entry_stage=entry_stage,
            schema_version=schema_version,
            entry_requirements=tuple(
                EntryRequirement.from_mapping(item)
                for item in _mapping_tuple(entry.get("required_source_artifacts", []))
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "version": self.version,
            "entry_stage": self.entry_stage,
            "stages": [stage.to_mapping() for stage in self.stages],
            "transitions": [transition.to_mapping() for transition in self.transitions],
        }
        if self.schema_version in {2, 3, 4, 5}:
            mapping["schema_version"] = self.schema_version
            mapping["entry"] = {
                "required_source_artifacts": [
                    item.to_mapping() for item in self.entry_requirements
                ]
            }
        return mapping

    @property
    def checksum(self) -> str:
        """Return the canonical checksum."""
        return content_checksum(self.to_mapping())

    def stage(self, stage_id: str) -> StageDefinition:
        """Return the addressed Stage value."""
        for stage in self.stages:
            if stage.id == stage_id:
                return stage
        raise ValueError(f"unknown lifecycle stage: {stage_id}")

    def transition_for(self, stage_id: str, outcome: str) -> TransitionDefinition:
        """Return the transition matching the requested outcome."""
        for transition in self.transitions:
            if transition.from_stage_id == stage_id and transition.outcome == outcome:
                return transition
        raise ValueError(f"no transition configured for {stage_id!r} with outcome {outcome!r}")


@dataclass(frozen=True)
class LifecycleInstance:
    """Represent one lifecycle instance for a Demand."""
    id: str
    demand_id: str
    definition_id: str
    definition_version: int
    definition_checksum: str
    status: str = "planned"
    created_at: str = field(default_factory=utc_now)

    @classmethod
    def create(cls, demand: Demand, definition: LifecycleDefinition) -> LifecycleInstance:
        """Create a validated instance."""
        return cls(
            id=stable_id(
                "lifecycle",
                {
                    "demand_id": demand.id,
                    "definition_id": definition.id,
                    "definition_version": definition.version,
                    "definition_checksum": definition.checksum,
                },
            ),
            demand_id=demand.id,
            definition_id=definition.id,
            definition_version=definition.version,
            definition_checksum=definition.checksum,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LifecycleInstance:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            demand_id=str(data["demand_id"]),
            definition_id=str(data["definition_id"]),
            definition_version=int(str(data["definition_version"])),
            definition_checksum=str(data.get("definition_checksum", "")),
            status=str(data.get("status", "planned")),
            created_at=str(data.get("created_at", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self)


@dataclass(frozen=True)
class StageInstance:
    """Represent one scoped lifecycle stage occurrence."""
    id: str
    lifecycle_instance_id: str
    stage_id: str
    visit: int
    status: str = "ready"
    created_at: str = field(default_factory=utc_now)
    schema_version: int = 1
    scope_ref: str = ""
    supersedes_stage_instance_ref: str | None = None

    @classmethod
    def create(
        cls, lifecycle_instance: LifecycleInstance, stage_id: str, *, visit: int,
        scope_ref: str = "", supersedes_stage_instance_ref: str | None = None,
        schema_version: int | None = None,
    ) -> StageInstance:
        """Create a validated instance."""
        if schema_version not in {None, 1, 2}:
            raise ValueError("unsupported StageInstance schema version")
        if schema_version == 1 and (scope_ref or supersedes_stage_instance_ref):
            raise ValueError("v1 StageInstance cannot carry lineage fields")
        is_v2 = schema_version == 2 or bool(scope_ref or supersedes_stage_instance_ref)
        canonical: dict[str, object] = {
            "lifecycle_instance_id": lifecycle_instance.id, "stage_id": stage_id, "visit": visit,
        }
        if is_v2:
            canonical.update({"scope_ref": scope_ref,
                              "supersedes_stage_instance_ref": supersedes_stage_instance_ref})
        return cls(
            id=stable_id("stage", canonical), lifecycle_instance_id=lifecycle_instance.id,
            stage_id=stage_id, visit=visit, schema_version=2 if is_v2 else 1,
            scope_ref=scope_ref, supersedes_stage_instance_ref=supersedes_stage_instance_ref,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageInstance:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 1)))
        if schema_version not in {1, 2}:
            raise ValueError("unsupported StageInstance schema version")
        if schema_version == 1 and ({"scope_ref", "supersedes_stage_instance_ref"} & set(data)):
            raise ValueError("v1 StageInstance cannot carry lineage fields")
        return cls(
            id=str(data["id"]), lifecycle_instance_id=str(data["lifecycle_instance_id"]),
            stage_id=str(data["stage_id"]), visit=int(str(data["visit"])),
            status=str(data.get("status", "ready")), created_at=str(data.get("created_at", "")),
            schema_version=schema_version, scope_ref=str(data.get("scope_ref", "")),
            supersedes_stage_instance_ref=(str(data["supersedes_stage_instance_ref"])
                if data.get("supersedes_stage_instance_ref") is not None else None),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping = {
            "id": self.id, "lifecycle_instance_id": self.lifecycle_instance_id,
            "stage_id": self.stage_id, "visit": self.visit, "status": self.status,
            "created_at": self.created_at,
        }
        if self.schema_version == 2:
            mapping.update({"schema_version": 2, "scope_ref": self.scope_ref,
                            "supersedes_stage_instance_ref": self.supersedes_stage_instance_ref})
        return mapping


@dataclass(frozen=True)
class ImplementationUnit:
    """Demand-owned canonical implementation boundary identified by governed work."""

    id: str
    demand_ref: str
    scope: str
    depends_on: tuple[str, ...]
    technical_discovery_ref: str
    set_ref: str
    provenance: dict[str, object]
    repository_ref: str | None = None
    checksum: str = ""

    def __post_init__(self) -> None:
        if not self.id or not self.demand_ref or not self.scope:
            raise ValueError("ImplementationUnit requires identity, Demand, and scope")
        if not self.technical_discovery_ref or not self.set_ref:
            raise ValueError("ImplementationUnit requires discovery and set provenance")
        if len(self.depends_on) != len(set(self.depends_on)):
            raise ValueError("ImplementationUnit dependencies must be unique")
        if self.id in self.depends_on:
            raise ValueError("ImplementationUnit cannot depend on itself")
        if not self.provenance:
            raise ValueError("ImplementationUnit requires structured provenance")

    @classmethod
    def create(
        cls,
        *,
        id: str,
        demand_ref: str,
        scope: str,
        depends_on: tuple[str, ...],
        technical_discovery_ref: str,
        set_ref: str,
        provenance: Mapping[str, object],
        repository_ref: str | None = None,
    ) -> ImplementationUnit:
        """Create a validated instance."""
        canonical: dict[str, object] = {
            "id": id,
            "demand_ref": demand_ref,
            "scope": scope,
            "depends_on": list(depends_on),
            "technical_discovery_ref": technical_discovery_ref,
            "set_ref": set_ref,
            "provenance": _mapping(provenance),
        }
        if repository_ref is not None:
            canonical["repository_ref"] = repository_ref
        return cls(
            id=id,
            demand_ref=demand_ref,
            scope=scope,
            depends_on=depends_on,
            technical_discovery_ref=technical_discovery_ref,
            set_ref=set_ref,
            provenance=_mapping(provenance),
            repository_ref=repository_ref,
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ImplementationUnit:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            demand_ref=str(data["demand_ref"]),
            scope=str(data["scope"]),
            depends_on=_string_tuple(data.get("depends_on", [])),
            technical_discovery_ref=str(data["technical_discovery_ref"]),
            set_ref=str(data["set_ref"]),
            provenance=_mapping(data.get("provenance", {})),
            repository_ref=(
                str(data["repository_ref"])
                if data.get("repository_ref") is not None
                else None
            ),
            checksum=str(data["checksum"]),
        )

    def checksum_is_valid(self) -> bool:
        """Return whether the stored checksum is valid."""
        mapping = self.to_mapping()
        checksum = str(mapping.pop("checksum"))
        return checksum == content_checksum(mapping)

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "demand_ref": self.demand_ref,
            "scope": self.scope,
            "depends_on": list(self.depends_on),
            "technical_discovery_ref": self.technical_discovery_ref,
            "set_ref": self.set_ref,
            "provenance": self.provenance,
            "checksum": self.checksum,
        }
        if self.repository_ref is not None:
            mapping["repository_ref"] = self.repository_ref
        return mapping


class _FrozenEnvelopeMap(dict[str, object]):
    """Deeply immutable JSON object for new envelope records only."""

    def _deny(self, *args: object, **kwargs: object) -> Never:
        raise TypeError("ExecutionContextEnvelope is immutable")

    __setitem__ = _deny
    __delitem__ = _deny
    clear = _deny
    pop = _deny  # type: ignore[assignment, unused-ignore]
    popitem = _deny
    setdefault = _deny  # type: ignore[assignment, unused-ignore]
    update = _deny  # type: ignore[assignment, unused-ignore]
    __ior__ = _deny  # type: ignore[assignment, unused-ignore]

    def __deepcopy__(self, memo: dict[int, object]) -> _FrozenEnvelopeMap:
        return self


def _freeze_envelope_value(value: object) -> object:
    if isinstance(value, Mapping):
        return _FrozenEnvelopeMap({str(key): _freeze_envelope_value(item)
                                   for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_envelope_value(item) for item in value)
    return value


def _thaw_envelope_value(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _thaw_envelope_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_thaw_envelope_value(item) for item in value]
    return value


@dataclass(frozen=True)
class ExecutionContextEnvelope:
    """Immutable executor-independent contract for exactly one execution."""

    id: str
    execution_id: str
    demand_id: str
    lifecycle_instance_id: str
    stage_instance_id: str
    run_id: str
    base_state_version: int
    base_state_checksum: str
    objective: str
    capability_grants: tuple[str, ...]
    expected_artifact_contract: ArtifactContract | None = None
    source_artifact_refs: tuple[str, ...] = ()
    schema_version: int = 2
    role_profile_ref: str = ""
    role_profile_version: int | None = None
    input_artifact_refs: tuple[str, ...] = ()
    required_input_contract_refs: tuple[str, ...] = ()
    context_view_ref: str = ""
    context_view_checksum: str = ""
    effective_discovery: str = ""
    effective_permissions: dict[str, object] = field(default_factory=dict)
    effective_constraints: tuple[str, ...] = ()
    expected_artifact_contracts: tuple[ArtifactContract, ...] = ()
    completion_criteria: tuple[str, ...] = ()
    provenance: dict[str, object] = field(default_factory=dict)
    checksum: str = ""
    scope_ref: str = ""
    source_ref: str = ""
    workspace_ref: str = ""
    base_revision: str = ""
    read_scope: tuple[str, ...] = ()
    write_scope: tuple[str, ...] = ()
    isolation_ref: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version == 5:
            if not all((self.scope_ref, self.source_ref, self.workspace_ref,
                        self.base_revision, self.read_scope, self.write_scope)):
                raise ValueError("mutable envelope requires complete source and scope coordinates")
            for name in ("effective_permissions", "provenance"):
                object.__setattr__(self, name, _freeze_envelope_value(getattr(self, name)))
        elif any((self.scope_ref, self.source_ref, self.workspace_ref, self.base_revision,
                  self.read_scope, self.write_scope, self.isolation_ref)):
            raise ValueError("mutable source coordinates require Envelope v5")

    @classmethod
    def create(
        cls,
        *,
        execution_id: str,
        demand_id: str,
        lifecycle_instance_id: str,
        stage_instance_id: str,
        run_id: str,
        base_state_version: int,
        base_state_checksum: str,
        objective: str,
        capability_grants: tuple[str, ...],
        expected_artifact_contract: ArtifactContract | None = None,
        source_artifact_refs: tuple[str, ...] = (),
        role_profile_ref: str = "",
        role_profile_version: int | None = None,
        input_artifact_refs: tuple[str, ...] = (),
        required_input_contract_refs: tuple[str, ...] = (),
        context_view_ref: str = "",
        context_view_checksum: str = "",
        effective_discovery: str = "",
        effective_permissions: Mapping[str, object] | None = None,
        effective_constraints: tuple[str, ...] = (),
        expected_artifact_contracts: tuple[ArtifactContract, ...] = (),
        completion_criteria: tuple[str, ...] = (),
        provenance: Mapping[str, object] | None = None,
        scope_ref: str = "",
        source_ref: str = "",
        workspace_ref: str = "",
        base_revision: str = "",
        read_scope: tuple[str, ...] = (),
        write_scope: tuple[str, ...] = (),
        isolation_ref: str | None = None,
    ) -> ExecutionContextEnvelope:
        """Create a validated instance."""
        if not execution_id:
            raise ValueError("an execution context envelope requires an execution id")
        contracts = expected_artifact_contracts or (
            (expected_artifact_contract,) if expected_artifact_contract is not None else ()
        )
        if not contracts:
            raise ValueError("an execution context envelope requires expected artifact contracts")
        is_v5 = bool(scope_ref or source_ref or workspace_ref or base_revision or read_scope or write_scope or isolation_ref)
        if is_v5 and not all((scope_ref, source_ref, workspace_ref, base_revision,
                              read_scope, write_scope)):
            raise ValueError("mutable envelope requires complete source and scope coordinates")
        is_v4 = bool(required_input_contract_refs)
        is_v3 = bool(
            is_v5 or len(contracts) != 1
            or role_profile_ref
            or input_artifact_refs
            or context_view_ref
            or context_view_checksum
            or effective_discovery
            or effective_permissions
            or effective_constraints
            or completion_criteria
            or provenance
        )
        if is_v3 and (not role_profile_ref or role_profile_version is None):
            raise ValueError("a v3 envelope requires an exact RoleProfile reference and version")
        if is_v3 and (not context_view_ref or not context_view_checksum):
            raise ValueError("a v3 envelope requires a governed ContextView reference and checksum")
        semantic_content = {
            "demand_id": demand_id,
            "lifecycle_instance_id": lifecycle_instance_id,
            "stage_instance_id": stage_instance_id,
            "base_state_checksum": base_state_checksum,
            "objective": objective,
            "capability_grants": list(capability_grants),
            "expected_artifact_contracts": [item.to_mapping() for item in contracts],
            "source_artifact_refs": list(source_artifact_refs),
            "role_profile_ref": role_profile_ref,
            "role_profile_version": role_profile_version,
            "input_artifact_refs": list(input_artifact_refs),
            "required_input_contract_refs": list(required_input_contract_refs),
            "context_view_ref": context_view_ref,
            "context_view_checksum": context_view_checksum,
            "effective_discovery": effective_discovery,
            "effective_permissions": _mapping(effective_permissions or {}),
            "effective_constraints": list(effective_constraints),
            "completion_criteria": list(completion_criteria),
            "provenance": _mapping(provenance or {}),
        }
        if not is_v3:
            semantic_content = {
                key: value
                for key, value in semantic_content.items()
                if key
                in {
                    "demand_id", "lifecycle_instance_id", "stage_instance_id",
                    "base_state_checksum", "objective", "capability_grants",
                    "source_artifact_refs",
                }
            }
            semantic_content["expected_artifact_contract"] = contracts[0].to_mapping()
        if is_v5:
            # v2-v4 hash rules are historical. v5 hashes governed work, not the
            # aggregate audit snapshot or arbitrary correlation provenance.
            semantic_content.pop("base_state_checksum")
            semantic_content.pop("context_view_ref")
            semantic_content["provenance"] = {
                key: value for key, value in (provenance or {}).items()
                if key in {"role_profile_ref", "policy_ref", "decision_refs",
                           "effective_policy_checksum"}
            }
            semantic_content.update({
                "schema_version": 5, "scope_ref": scope_ref,
                "source_ref": source_ref, "workspace_ref": workspace_ref,
                "base_revision": base_revision, "read_scope": list(read_scope),
                "write_scope": list(write_scope), "isolation_ref": isolation_ref,
            })
            for name in ("capability_grants", "source_artifact_refs", "required_input_contract_refs",
                         "read_scope", "write_scope"):
                semantic_content[name] = sorted(_string_tuple(semantic_content[name]))
        operational_identity = {
            **semantic_content,
            "execution_id": execution_id,
            "run_id": run_id,
        }
        return cls(
            id=stable_id("envelope", operational_identity),
            execution_id=execution_id,
            demand_id=demand_id,
            lifecycle_instance_id=lifecycle_instance_id,
            stage_instance_id=stage_instance_id,
            run_id=run_id,
            base_state_version=base_state_version,
            base_state_checksum=base_state_checksum,
            objective=objective,
            capability_grants=capability_grants,
            expected_artifact_contract=contracts[0] if not is_v3 else None,
            source_artifact_refs=source_artifact_refs,
            schema_version=5 if is_v5 else (4 if is_v4 else (3 if is_v3 else 2)),
            role_profile_ref=role_profile_ref,
            role_profile_version=role_profile_version,
            input_artifact_refs=input_artifact_refs,
            required_input_contract_refs=required_input_contract_refs,
            context_view_ref=context_view_ref,
            context_view_checksum=context_view_checksum,
            effective_discovery=effective_discovery,
            effective_permissions=_mapping(effective_permissions or {}),
            effective_constraints=effective_constraints,
            expected_artifact_contracts=contracts,
            completion_criteria=completion_criteria,
            provenance=_mapping(provenance or {}),
            checksum=content_checksum(semantic_content),
            scope_ref=scope_ref, source_ref=source_ref, workspace_ref=workspace_ref,
            base_revision=base_revision, read_scope=read_scope, write_scope=write_scope,
            isolation_ref=isolation_ref,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ExecutionContextEnvelope:
        """Create an instance from a mapping."""
        schema_version = int(str(data.get("schema_version", 2)))
        contracts = tuple(
            ArtifactContract.from_mapping(item)
            for item in _mapping_tuple(data.get("expected_artifact_contracts", []))
        )
        legacy = data.get("expected_artifact_contract")
        if not contracts and legacy is not None:
            contracts = (ArtifactContract.from_mapping(_mapping(legacy)),)
        return cls(
            id=str(data["id"]),
            execution_id=str(data["execution_id"]),
            demand_id=str(data["demand_id"]),
            lifecycle_instance_id=str(data["lifecycle_instance_id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            run_id=str(data["run_id"]),
            base_state_version=int(str(data["base_state_version"])),
            base_state_checksum=str(data["base_state_checksum"]),
            objective=str(data["objective"]),
            capability_grants=_string_tuple(data.get("capability_grants", [])),
            expected_artifact_contract=contracts[0] if schema_version == 2 else None,
            source_artifact_refs=_string_tuple(data.get("source_artifact_refs", [])),
            schema_version=schema_version,
            role_profile_ref=str(data.get("role_profile_ref", "")),
            role_profile_version=(
                int(str(data["role_profile_version"]))
                if data.get("role_profile_version") is not None
                else None
            ),
            input_artifact_refs=_string_tuple(data.get("input_artifact_refs", [])),
            required_input_contract_refs=_string_tuple(data.get("required_input_contract_refs", [])),
            context_view_ref=str(data.get("context_view_ref", "")),
            context_view_checksum=str(data.get("context_view_checksum", "")),
            effective_discovery=str(data.get("effective_discovery", "")),
            effective_permissions=_mapping(data.get("effective_permissions", {})),
            effective_constraints=_string_tuple(data.get("effective_constraints", [])),
            expected_artifact_contracts=contracts,
            completion_criteria=_string_tuple(data.get("completion_criteria", [])),
            provenance=_mapping(data.get("provenance", {})),
            checksum=str(data["checksum"]),
            scope_ref=str(data.get("scope_ref", "")),
            source_ref=str(data.get("source_ref", "")),
            workspace_ref=str(data.get("workspace_ref", "")),
            base_revision=str(data.get("base_revision", "")),
            read_scope=_string_tuple(data.get("read_scope", [])),
            write_scope=_string_tuple(data.get("write_scope", [])),
            isolation_ref=str(data["isolation_ref"]) if data.get("isolation_ref") else None,
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "execution_id": self.execution_id,
            "demand_id": self.demand_id,
            "lifecycle_instance_id": self.lifecycle_instance_id,
            "stage_instance_id": self.stage_instance_id,
            "run_id": self.run_id,
            "base_state_version": self.base_state_version,
            "base_state_checksum": self.base_state_checksum,
            "objective": self.objective,
            "capability_grants": list(self.capability_grants),
            "source_artifact_refs": list(self.source_artifact_refs),
            "checksum": self.checksum,
        }
        if self.schema_version == 2:
            if self.expected_artifact_contract is None:
                raise ValueError("v2 envelope requires one expected artifact contract")
            mapping["expected_artifact_contract"] = self.expected_artifact_contract.to_mapping()
            return mapping
        mapping.update(
            {
                "schema_version": self.schema_version,
                "role_profile_ref": self.role_profile_ref,
                "role_profile_version": self.role_profile_version,
                "input_artifact_refs": list(self.input_artifact_refs),
                "context_view_ref": self.context_view_ref,
                "context_view_checksum": self.context_view_checksum,
                "effective_discovery": self.effective_discovery,
                "effective_permissions": self.effective_permissions,
                "effective_constraints": list(self.effective_constraints),
                "expected_artifact_contracts": [
                    _envelope_contract_mapping(item) for item in self.expected_artifact_contracts
                ],
                "completion_criteria": list(self.completion_criteria),
                "provenance": self.provenance,
            }
        )
        if self.schema_version >= 4:
            mapping["required_input_contract_refs"] = list(self.required_input_contract_refs)
        if self.schema_version == 5:
            mapping.update({
                "scope_ref": self.scope_ref, "source_ref": self.source_ref,
                "workspace_ref": self.workspace_ref, "base_revision": self.base_revision,
                "read_scope": list(self.read_scope), "write_scope": list(self.write_scope),
                "isolation_ref": self.isolation_ref,
            })
            mapping = _mapping(_thaw_envelope_value(mapping))
        return mapping

    def semantic_checksum_is_valid(self) -> bool:
        """Return whether the semantic checksum is valid."""
        if self.schema_version != 5:
            raise ValueError("semantic verification uses the v5 projection only")
        content = self.to_mapping()
        for key in ("id", "execution_id", "run_id", "base_state_version",
                    "base_state_checksum", "context_view_ref", "checksum"):
            content.pop(key)
        content["expected_artifact_contracts"] = [item.to_mapping() for item in self.expected_artifact_contracts]
        content["provenance"] = {key: value for key, value in _mapping(content["provenance"]).items()
                                 if key in {"role_profile_ref", "policy_ref", "decision_refs",
                                            "effective_policy_checksum"}}
        for name in ("capability_grants", "source_artifact_refs", "required_input_contract_refs",
                     "read_scope", "write_scope"):
            content[name] = sorted(_string_tuple(content[name]))
        return self.checksum == content_checksum(content)


def _envelope_contract_mapping(contract: ArtifactContract) -> dict[str, object]:
    mapping: dict[str, object] = {
        "id": contract.id,
        "version": contract.version,
        "payload_schema": contract.payload_schema,
        "provenance_required": contract.provenance_required,
        "relation_kinds": list(contract.relation_kinds),
    }
    if contract.schema_version == 2:
        mapping["schema_version"] = 2
        mapping["traceability"] = contract.traceability
    return mapping


@dataclass(frozen=True)
class ArtifactCandidate:
    """Generic immutable artifact envelope; revisions never overwrite prior facts."""

    id: str
    execution_id: str
    contract_id: str
    contract_version: int
    payload: dict[str, object]
    provenance: dict[str, object] = field(default_factory=dict)
    relations: tuple[dict[str, object], ...] = ()
    checksum: str = ""
    stage_instance_id: str = ""
    artifact_revision: int = 1
    supersedes_artifact_ref: str | None = None

    @classmethod
    def create(
        cls,
        *,
        execution_id: str,
        contract: ArtifactContract,
        payload: Mapping[str, object],
        provenance: Mapping[str, object] | None = None,
        relations: tuple[Mapping[str, object], ...] = (),
        stage_instance_id: str = "",
        artifact_revision: int = 1,
        supersedes_artifact_ref: str | None = None,
    ) -> ArtifactCandidate:
        """Create a validated instance."""
        if artifact_revision < 1:
            raise ValueError("artifact revision must be positive")
        canonical: dict[str, object] = {
            "execution_id": execution_id,
            "contract_id": contract.id,
            "contract_version": contract.version,
            "payload": _mapping(payload),
            "provenance": _mapping(provenance or {}),
            "relations": [_mapping(item) for item in relations],
        }
        if stage_instance_id or artifact_revision != 1 or supersedes_artifact_ref:
            canonical.update(
                {
                    "stage_instance_id": stage_instance_id,
                    "artifact_revision": artifact_revision,
                    "supersedes_artifact_ref": supersedes_artifact_ref,
                }
            )
        return cls(
            id=stable_id("artifact", canonical),
            execution_id=execution_id,
            contract_id=contract.id,
            contract_version=contract.version,
            payload=_mapping(payload),
            provenance=_mapping(provenance or {}),
            relations=tuple(_mapping(item) for item in relations),
            checksum=content_checksum(canonical),
            stage_instance_id=stage_instance_id,
            artifact_revision=artifact_revision,
            supersedes_artifact_ref=supersedes_artifact_ref,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ArtifactCandidate:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            execution_id=str(data["execution_id"]),
            contract_id=str(data["contract_id"]),
            contract_version=int(str(data["contract_version"])),
            payload=_mapping(data.get("payload", {})),
            provenance=_mapping(data.get("provenance", {})),
            relations=_mapping_tuple(data.get("relations", [])),
            checksum=str(data["checksum"]),
            stage_instance_id=str(data.get("stage_instance_id", "")),
            artifact_revision=int(str(data.get("artifact_revision", 1))),
            supersedes_artifact_ref=(
                str(data["supersedes_artifact_ref"])
                if data.get("supersedes_artifact_ref") is not None
                else None
            ),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "execution_id": self.execution_id,
            "contract_id": self.contract_id,
            "contract_version": self.contract_version,
            "payload": self.payload,
            "provenance": self.provenance,
            "relations": list(self.relations),
            "checksum": self.checksum,
        }
        if self.stage_instance_id or self.artifact_revision != 1 or self.supersedes_artifact_ref:
            mapping.update(
                {
                    "stage_instance_id": self.stage_instance_id,
                    "artifact_revision": self.artifact_revision,
                    "supersedes_artifact_ref": self.supersedes_artifact_ref,
                }
            )
        return mapping


@dataclass(frozen=True)
class Gap:
    """First-class canonical gap, distinct from Artifacts and operational blockers."""

    id: str
    type: str
    origin_stage_instance_ref: str
    affected_scope_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    status: str
    provenance: dict[str, object]
    causation_ref: str
    schema_version: int = 1
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported Gap schema version")
        if self.status not in {"open", "resolved"}:
            raise ValueError("Gap status must be open or resolved")
        if not self.type or not self.origin_stage_instance_ref or not self.evidence_refs or not self.causation_ref:
            raise ValueError("Gap requires type, origin, evidence, and causation")
        if len(self.evidence_refs) != len(set(self.evidence_refs)):
            raise ValueError("Gap evidence refs must be unique")
        if len(self.affected_scope_refs) != len(set(self.affected_scope_refs)):
            raise ValueError("Gap affected scope refs must be unique")

    @classmethod
    def create(
        cls,
        *,
        type: str,
        origin_stage_instance_ref: str,
        affected_scope_refs: tuple[str, ...] = (),
        evidence_refs: tuple[str, ...],
        provenance: Mapping[str, object],
        causation_ref: str,
    ) -> Gap:
        """Create a validated instance."""
        canonical = {
            "type": type,
            "origin_stage_instance_ref": origin_stage_instance_ref,
            "affected_scope_refs": list(affected_scope_refs),
            "evidence_refs": list(evidence_refs),
            "status": "open",
            "provenance": _mapping(provenance),
            "causation_ref": causation_ref,
        }
        return cls(
            id=stable_id("gap", canonical),
            type=type,
            origin_stage_instance_ref=origin_stage_instance_ref,
            affected_scope_refs=affected_scope_refs,
            evidence_refs=evidence_refs,
            status="open",
            provenance=_mapping(provenance),
            causation_ref=causation_ref,
            checksum=content_checksum(canonical),
        )

    def _canonical_payload(self, *, status: str | None = None) -> dict[str, object]:
        effective_status = self.status if status is None else status
        if effective_status not in {"open", "resolved"}:
            raise ValueError("Gap status must be open or resolved")
        return {
            "type": self.type,
            "origin_stage_instance_ref": self.origin_stage_instance_ref,
            "affected_scope_refs": list(self.affected_scope_refs),
            "evidence_refs": list(self.evidence_refs),
            "status": effective_status,
            "provenance": self.provenance,
            "causation_ref": self.causation_ref,
        }

    def with_status(self, status: str) -> Gap:
        """Perform the with status operation."""
        canonical = self._canonical_payload(status=status)
        return replace(self, status=status, checksum=content_checksum(canonical))

    def checksum_is_valid(self) -> bool:
        """Return whether the stored checksum is valid."""
        return self.checksum == content_checksum(self._canonical_payload())

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> Gap:
        """Create an instance from a mapping."""
        gap = cls(
            id=str(data["id"]),
            type=str(data["type"]),
            origin_stage_instance_ref=str(data["origin_stage_instance_ref"]),
            affected_scope_refs=_string_tuple(data.get("affected_scope_refs", [])),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            status=str(data["status"]),
            provenance=_mapping(data.get("provenance", {})),
            causation_ref=str(data["causation_ref"]),
            schema_version=int(str(data.get("schema_version", 1))),
            checksum=str(data["checksum"]),
        )
        if not gap.checksum_is_valid():
            raise ValueError("Gap checksum mismatch")
        return gap

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {
            "schema_version": 1,
            "id": self.id,
            "type": self.type,
            "origin_stage_instance_ref": self.origin_stage_instance_ref,
            "affected_scope_refs": list(self.affected_scope_refs),
            "evidence_refs": list(self.evidence_refs),
            "status": self.status,
            "provenance": self.provenance,
            "causation_ref": self.causation_ref,
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class ValidationReport:
    """Represent artifact-contract validation evidence."""
    id: str
    artifact_id: str
    contract_id: str
    valid: bool
    violations: tuple[str, ...] = ()
    violation_details: tuple[dict[str, object], ...] = ()
    checksum: str = ""

    @classmethod
    def for_candidate(cls, candidate: ArtifactCandidate, contract: ArtifactContract) -> ValidationReport:
        """Validate an artifact candidate against its contract."""
        schema_path = _payload_schema_path(contract.payload_schema)
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        if not isinstance(schema, dict):
            raise ValueError("artifact payload schema must be a JSON object")
        Draft202012Validator.check_schema(schema)
        required = _string_tuple(schema.get("required", []))
        if set(required) != set(contract.required_fields):
            raise ValueError("artifact payload schema must describe the contract required fields")
        errors = sorted(
            Draft202012Validator(schema).iter_errors(candidate.payload),
            key=lambda error: (tuple(str(item) for item in error.path), error.message),
        )
        violation_details = tuple(
            {
                "code": "jsonschema",
                "path": [str(item) for item in error.path],
                "message": error.message,
            }
            for error in errors
        )
        violations = tuple(str(detail["message"]) for detail in violation_details)
        canonical = {
            "artifact_id": candidate.id,
            "contract_id": contract.id,
            "valid": not violations,
            "violations": list(violations),
            "violation_details": list(violation_details),
        }
        return cls(
            id=stable_id("validation", canonical),
            artifact_id=candidate.id,
            contract_id=contract.id,
            valid=not violations,
            violations=violations,
            violation_details=violation_details,
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ValidationReport:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            artifact_id=str(data["artifact_id"]),
            contract_id=str(data["contract_id"]),
            valid=bool(data["valid"]),
            violations=_string_tuple(data.get("violations", [])),
            violation_details=_mapping_tuple(data.get("violation_details", [])),
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return {
            "id": self.id,
            "artifact_id": self.artifact_id,
            "contract_id": self.contract_id,
            "valid": self.valid,
            "violations": list(self.violations),
            "violation_details": list(self.violation_details),
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class ConfiguredValidationResult:
    """One governed policy validation result with explicit applicability and availability."""

    id: str
    stage_instance_id: str
    artifact_id: str
    policy_ref: str
    capability: str
    requirement: str
    applicability: str
    availability: str
    eligible_binding_refs: tuple[str, ...]
    available_binding_refs: tuple[str, ...]
    availability_evidence: tuple[dict[str, object], ...]
    outcome: str
    selected_binding_ref: str = ""
    execution_ref: str = ""
    execution_result_checksum: str = ""
    evidence_refs: tuple[str, ...] = ()
    limitation: str = ""
    reason: str = ""
    schema_version: int = 1
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported ConfiguredValidationResult schema version")
        if self.requirement not in {"required", "required_when_available"}:
            raise ValueError("configured validation requirement is invalid")
        if self.applicability not in {"applicable", "not_applicable"}:
            raise ValueError("configured validation applicability is invalid")
        if self.availability not in {"available", "unavailable", "not_evaluated"}:
            raise ValueError("configured validation availability is invalid")
        if self.outcome not in CONFIGURED_VALIDATION_OUTCOMES:
            raise ValueError("configured validation outcome is invalid")
        if len(self.eligible_binding_refs) != len(set(self.eligible_binding_refs)):
            raise ValueError("eligible configured validation bindings must be unique")
        if len(self.available_binding_refs) != len(set(self.available_binding_refs)):
            raise ValueError("available configured validation bindings must be unique")
        if not set(self.available_binding_refs).issubset(self.eligible_binding_refs):
            raise ValueError("available bindings must be eligible")
        assessed = tuple(str(item.get("binding_ref", "")) for item in self.availability_evidence)
        if assessed != self.eligible_binding_refs:
            raise ValueError("availability evidence must cover every eligible binding in order")
        evidence_availability = tuple(
            str(item.get("availability", "")) for item in self.availability_evidence
        )
        if any(
            item not in {"available", "unavailable", "not_evaluated"}
            for item in evidence_availability
        ):
            raise ValueError("binding availability evidence is invalid")
        if self.applicability == "not_applicable" and any(
            item != "not_evaluated" for item in evidence_availability
        ):
            raise ValueError("non-applicable validation cannot evaluate binding availability")
        evidenced_available = tuple(
            str(item["binding_ref"])
            for item in self.availability_evidence
            if item.get("availability") == "available"
        )
        if evidenced_available != self.available_binding_refs:
            raise ValueError("available bindings must match their availability evidence")
        if self.outcome == "NOT_APPLICABLE":
            if self.applicability != "not_applicable" or self.availability != "not_evaluated":
                raise ValueError("NOT_APPLICABLE must precede availability evaluation")
            if (
                self.selected_binding_ref
                or self.execution_ref
                or self.execution_result_checksum
                or self.evidence_refs
            ):
                raise ValueError("NOT_APPLICABLE cannot claim execution evidence")
        elif self.outcome == "UNAVAILABLE":
            if self.applicability != "applicable" or self.availability != "unavailable":
                raise ValueError("UNAVAILABLE requires applicable but unavailable capability")
            if (
                self.available_binding_refs
                or self.selected_binding_ref
                or self.execution_ref
                or self.execution_result_checksum
            ):
                raise ValueError("UNAVAILABLE cannot claim an available execution")
        else:
            if self.applicability != "applicable" or self.availability != "available":
                raise ValueError("executed validation requires applicable and available capability")
            if self.selected_binding_ref not in self.available_binding_refs:
                raise ValueError("selected validation binding must be available")
            if (
                not self.execution_ref
                or not self.execution_result_checksum
                or not self.evidence_refs
            ):
                raise ValueError(
                    "executed validation requires correlated execution and evidence refs"
                )

    @classmethod
    def create(
        cls,
        *,
        stage_instance_id: str,
        artifact_id: str,
        policy_ref: str,
        capability: str,
        requirement: str,
        applicability: str,
        availability: str,
        eligible_binding_refs: tuple[str, ...],
        available_binding_refs: tuple[str, ...],
        availability_evidence: tuple[Mapping[str, object], ...],
        outcome: str,
        selected_binding_ref: str = "",
        execution_ref: str = "",
        execution_result_checksum: str = "",
        evidence_refs: tuple[str, ...] = (),
        limitation: str = "",
        reason: str = "",
    ) -> ConfiguredValidationResult:
        """Create a content-addressed configured validation result."""
        canonical: dict[str, object] = {
            "stage_instance_id": stage_instance_id,
            "artifact_id": artifact_id,
            "policy_ref": policy_ref,
            "capability": capability,
            "requirement": requirement,
            "applicability": applicability,
            "availability": availability,
            "eligible_binding_refs": list(eligible_binding_refs),
            "available_binding_refs": list(available_binding_refs),
            "availability_evidence": [_mapping(item) for item in availability_evidence],
            "outcome": outcome,
            "selected_binding_ref": selected_binding_ref,
            "execution_ref": execution_ref,
            "execution_result_checksum": execution_result_checksum,
            "evidence_refs": list(evidence_refs),
            "limitation": limitation,
            "reason": reason,
        }
        return cls(
            id=stable_id("configured-validation", canonical),
            stage_instance_id=stage_instance_id,
            artifact_id=artifact_id,
            policy_ref=policy_ref,
            capability=capability,
            requirement=requirement,
            applicability=applicability,
            availability=availability,
            eligible_binding_refs=eligible_binding_refs,
            available_binding_refs=available_binding_refs,
            availability_evidence=tuple(_mapping(item) for item in availability_evidence),
            outcome=outcome,
            selected_binding_ref=selected_binding_ref,
            execution_ref=execution_ref,
            execution_result_checksum=execution_result_checksum,
            evidence_refs=evidence_refs,
            limitation=limitation,
            reason=reason,
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ConfiguredValidationResult:
        """Reconstruct and checksum-validate a configured validation result."""
        result = cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            artifact_id=str(data["artifact_id"]),
            policy_ref=str(data["policy_ref"]),
            capability=str(data["capability"]),
            requirement=str(data["requirement"]),
            applicability=str(data["applicability"]),
            availability=str(data["availability"]),
            eligible_binding_refs=_string_tuple(data.get("eligible_binding_refs", [])),
            available_binding_refs=_string_tuple(data.get("available_binding_refs", [])),
            availability_evidence=_mapping_tuple(
                data.get("availability_evidence", [])
            ),
            outcome=str(data["outcome"]),
            selected_binding_ref=str(data.get("selected_binding_ref", "")),
            execution_ref=str(data.get("execution_ref", "")),
            execution_result_checksum=str(
                data.get("execution_result_checksum", "")
            ),
            evidence_refs=_string_tuple(data.get("evidence_refs", [])),
            limitation=str(data.get("limitation", "")),
            reason=str(data.get("reason", "")),
            schema_version=int(str(data.get("schema_version", 1))),
            checksum=str(data["checksum"]),
        )
        if result.checksum != content_checksum(result._canonical_payload()):
            raise ValueError("ConfiguredValidationResult checksum mismatch")
        return result

    def _canonical_payload(self) -> dict[str, object]:
        return {
            key: value
            for key, value in self.to_mapping().items()
            if key not in {"schema_version", "id", "checksum"}
        }

    def to_mapping(self) -> dict[str, object]:
        """Serialize this configured validation result losslessly."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "stage_instance_id": self.stage_instance_id,
            "artifact_id": self.artifact_id,
            "policy_ref": self.policy_ref,
            "capability": self.capability,
            "requirement": self.requirement,
            "applicability": self.applicability,
            "availability": self.availability,
            "eligible_binding_refs": list(self.eligible_binding_refs),
            "available_binding_refs": list(self.available_binding_refs),
            "availability_evidence": list(self.availability_evidence),
            "outcome": self.outcome,
            "selected_binding_ref": self.selected_binding_ref,
            "execution_ref": self.execution_ref,
            "execution_result_checksum": self.execution_result_checksum,
            "evidence_refs": list(self.evidence_refs),
            "limitation": self.limitation,
            "reason": self.reason,
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class ResultCompatibility:
    """Relevant-input compatibility decision for one proposed implementation result."""

    id: str
    stage_instance_id: str
    artifact_id: str
    outcome: str
    relevant_inputs: dict[str, object]
    reason_codes: tuple[str, ...] = ()
    schema_version: int = 1
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported ResultCompatibility schema version")
        if self.outcome not in RESULT_COMPATIBILITY_OUTCOMES:
            raise ValueError("result compatibility outcome is invalid")
        if not self.stage_instance_id or not self.artifact_id or not self.relevant_inputs:
            raise ValueError("result compatibility requires stage, artifact, and relevant inputs")

    @classmethod
    def create(
        cls,
        *,
        stage_instance_id: str,
        artifact_id: str,
        outcome: str,
        relevant_inputs: Mapping[str, object],
        reason_codes: tuple[str, ...] = (),
    ) -> ResultCompatibility:
        """Create a content-addressed relevant-input compatibility decision."""
        canonical = {
            "stage_instance_id": stage_instance_id,
            "artifact_id": artifact_id,
            "outcome": outcome,
            "relevant_inputs": _mapping(relevant_inputs),
            "reason_codes": list(reason_codes),
        }
        return cls(
            id=stable_id("result-compatibility", canonical),
            stage_instance_id=stage_instance_id,
            artifact_id=artifact_id,
            outcome=outcome,
            relevant_inputs=_mapping(relevant_inputs),
            reason_codes=reason_codes,
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ResultCompatibility:
        """Reconstruct and checksum-validate a result compatibility decision."""
        result = cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            artifact_id=str(data["artifact_id"]),
            outcome=str(data["outcome"]),
            relevant_inputs=_mapping(data.get("relevant_inputs", {})),
            reason_codes=_string_tuple(data.get("reason_codes", [])),
            schema_version=int(str(data.get("schema_version", 1))),
            checksum=str(data["checksum"]),
        )
        canonical = {
            "stage_instance_id": result.stage_instance_id,
            "artifact_id": result.artifact_id,
            "outcome": result.outcome,
            "relevant_inputs": result.relevant_inputs,
            "reason_codes": list(result.reason_codes),
        }
        if result.checksum != content_checksum(canonical):
            raise ValueError("ResultCompatibility checksum mismatch")
        return result

    def to_mapping(self) -> dict[str, object]:
        """Serialize this compatibility decision losslessly."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "stage_instance_id": self.stage_instance_id,
            "artifact_id": self.artifact_id,
            "outcome": self.outcome,
            "relevant_inputs": self.relevant_inputs,
            "reason_codes": list(self.reason_codes),
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class GateEvaluation:
    """Represent the result of evaluating a lifecycle Gate."""
    id: str
    gate_id: str
    stage_instance_id: str
    outcome: str
    artifact_id: str | None = None
    validation_report_id: str | None = None
    reasons: tuple[str, ...] = ()
    child_evaluation_ids: tuple[str, ...] = ()
    evaluated_input_refs: tuple[str, ...] = ()
    diagnostics: tuple[dict[str, object], ...] = ()
    schema_version: int = 1
    checksum: str = ""

    @classmethod
    def create(
        cls,
        *,
        gate: GateDefinition,
        stage_instance_id: str,
        artifact_id: str | None = None,
        validation: ValidationReport | None = None,
        outcome: str,
        reasons: tuple[str, ...] = (),
        child_evaluation_ids: tuple[str, ...] = (),
        evaluated_input_refs: tuple[str, ...] = (),
        diagnostics: tuple[Mapping[str, object], ...] = (),
    ) -> GateEvaluation:
        """Create a validated instance."""
        if outcome not in GATE_OUTCOMES:
            raise ValueError(f"invalid gate outcome: {outcome}")
        is_v2 = bool(child_evaluation_ids or evaluated_input_refs or diagnostics or artifact_id is None)
        if not is_v2 and validation is None:
            raise ValueError("a v1 gate evaluation requires a validation report")
        canonical = {
            "gate_id": gate.id,
            "stage_instance_id": stage_instance_id,
            "outcome": outcome,
            "reasons": list(reasons),
            "child_evaluation_ids": list(child_evaluation_ids),
            "evaluated_input_refs": list(evaluated_input_refs),
            "diagnostics": [_mapping(item) for item in diagnostics],
        }
        if artifact_id is not None:
            canonical["artifact_id"] = artifact_id
        if validation is not None:
            canonical["validation_report_id"] = validation.id
        return cls(
            id=stable_id("gate-evaluation", canonical),
            gate_id=gate.id,
            stage_instance_id=stage_instance_id,
            outcome=outcome,
            artifact_id=artifact_id,
            validation_report_id=validation.id if validation is not None else None,
            reasons=reasons,
            child_evaluation_ids=child_evaluation_ids,
            evaluated_input_refs=evaluated_input_refs,
            diagnostics=tuple(_mapping(item) for item in diagnostics),
            schema_version=3 if is_v2 and artifact_id is None else (2 if is_v2 else 1),
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateEvaluation:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            gate_id=str(data["gate_id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            outcome=str(data["outcome"]),
            artifact_id=str(data["artifact_id"]) if data.get("artifact_id") is not None else None,
            validation_report_id=str(data["validation_report_id"]) if data.get("validation_report_id") is not None else None,
            reasons=_string_tuple(data.get("reasons", [])),
            child_evaluation_ids=_string_tuple(data.get("child_evaluation_ids", [])),
            evaluated_input_refs=_string_tuple(data.get("evaluated_input_refs", [])),
            diagnostics=_mapping_tuple(data.get("diagnostics", [])),
            schema_version=int(str(data.get("schema_version", 1))),
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        mapping: dict[str, object] = {
            "id": self.id,
            "gate_id": self.gate_id,
            "stage_instance_id": self.stage_instance_id,
            "outcome": self.outcome,
            "reasons": list(self.reasons),
            "checksum": self.checksum,
        }
        if self.schema_version == 1:
            mapping["artifact_id"] = self.artifact_id
            mapping["validation_report_id"] = self.validation_report_id
        elif self.schema_version == 2:
            mapping["artifact_id"] = self.artifact_id
            mapping["validation_report_id"] = self.validation_report_id
            mapping.update(
                {
                    "schema_version": 2,
                    "child_evaluation_ids": list(self.child_evaluation_ids),
                    "evaluated_input_refs": list(self.evaluated_input_refs),
                    "diagnostics": list(self.diagnostics),
                }
            )
        elif self.schema_version == 3:
            mapping.update(
                {
                    "schema_version": 3,
                    "child_evaluation_ids": list(self.child_evaluation_ids),
                    "evaluated_input_refs": list(self.evaluated_input_refs),
                    "diagnostics": list(self.diagnostics),
                }
            )
        return mapping


@dataclass(frozen=True)
class StageOutcome:
    """Represent the governed outcome of a StageInstance."""
    id: str
    stage_instance_id: str
    outcome: str
    status: str = "completed"

    @classmethod
    def create(cls, stage_instance_id: str, outcome: str) -> StageOutcome:
        """Create a validated instance."""
        return cls(
            id=stable_id(
                "stage-outcome",
                {"stage_instance_id": stage_instance_id, "outcome": outcome, "status": "completed"},
            ),
            stage_instance_id=stage_instance_id,
            outcome=outcome,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageOutcome:
        """Create an instance from a mapping."""
        return cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            outcome=str(data["outcome"]),
            status=str(data.get("status", "completed")),
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        return asdict(self)


@dataclass(frozen=True)
class Transition:
    """Represent a resolved lifecycle transition."""
    id: str
    stage_instance_id: str
    outcome_id: str
    target_stage_id: str | None = None
    terminal_status: str | None = None

    @classmethod
    def from_definition(
        cls, stage_instance: StageInstance, outcome: StageOutcome, definition: TransitionDefinition
    ) -> Transition:
        """Create a transition from its definition."""
        canonical = {
            "stage_instance_id": stage_instance.id,
            "outcome_id": outcome.id,
            "target_stage_id": definition.target_stage_id,
            "terminal_status": definition.terminal_status,
        }
        return cls(
            id=stable_id("transition", canonical),
            stage_instance_id=stage_instance.id,
            outcome_id=outcome.id,
            target_stage_id=definition.target_stage_id,
            terminal_status=definition.terminal_status,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> Transition:
        """Create an instance from a mapping."""
        target = data.get("target_stage_id")
        terminal = data.get("terminal_status")
        return cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            outcome_id=str(data["outcome_id"]),
            target_stage_id=str(target) if target is not None else None,
            terminal_status=str(terminal) if terminal is not None else None,
        )

    def to_mapping(self) -> dict[str, object]:
        """Serialize this value to a mapping."""
        data: dict[str, object] = {
            "id": self.id,
            "stage_instance_id": self.stage_instance_id,
            "outcome_id": self.outcome_id,
        }
        if self.target_stage_id is not None:
            data["target_stage_id"] = self.target_stage_id
        if self.terminal_status is not None:
            data["terminal_status"] = self.terminal_status
        return data


class TransitionResolver:
    """Resolves configured routing from a semantic outcome, never from a gate."""

    def resolve_scopes(
        self, *, definition: TransitionDefinition, origin: StageInstance,
        gaps: tuple[Gap, ...], canonical_scopes: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Resolve a configured affected-scope route from governed Gap facts."""
        if definition.scope_strategy != "affected_scopes":
            raise ValueError("affected scope resolution requires affected_scopes")
        matching = tuple(gap for gap in gaps if gap.status == "open"
                         and gap.origin_stage_instance_ref == origin.id)
        scopes = tuple(sorted({ref for gap in matching for ref in gap.affected_scope_refs}))
        if not scopes or not set(scopes).issubset(canonical_scopes):
            raise ValueError("invalid_affected_scopes")
        return scopes

    def resolve(
        self,
        *,
        lifecycle: LifecycleDefinition,
        stage_instance: StageInstance,
        stage_outcome: StageOutcome,
        gate_evaluations: tuple[GateEvaluation, ...],
    ) -> Transition:
        """Resolve the requested value."""
        if stage_outcome.stage_instance_id != stage_instance.id:
            raise ValueError("stage outcome does not belong to the stage instance")
        if not gate_evaluations or any(item.outcome != "PASS" for item in gate_evaluations):
            raise ValueError("a transition requires passing gate evaluations")
        definition = lifecycle.transition_for(stage_instance.stage_id, stage_outcome.outcome)
        return Transition.from_definition(stage_instance, stage_outcome, definition)
