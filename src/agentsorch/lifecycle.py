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

from jsonschema import Draft202012Validator

from agentsorch.contracts import Demand, content_checksum, stable_id, utc_now


GATE_OUTCOMES = frozenset({"PASS", "FAIL", "NEEDS_REVISION", "BLOCKED"})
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
    path = (Path(__file__).resolve().parents[2] / payload_schema).resolve()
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
    root = Path(__file__).resolve().parents[2]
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
        return asdict(self if self.checksum else self.with_checksum())


@dataclass(frozen=True)
class EntryRequirement:
    """A configured lifecycle admission prerequisite, never a Stage input."""

    contract_ref: str
    required: bool = True
    allowed_media_types: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> EntryRequirement:
        return cls(
            contract_ref=str(data["contract_ref"]),
            required=bool(data.get("required", True)),
            allowed_media_types=_string_tuple(data.get("allowed_media_types", [])),
        )

    def to_mapping(self) -> dict[str, object]:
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
        return cls(contract_ref=str(data["contract_ref"]), cardinality=str(data["cardinality"]))

    def to_mapping(self) -> dict[str, object]:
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
        return capability in self.capabilities

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> CapabilityBinding:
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
        return asdict(self)


@dataclass(frozen=True)
class GateDefinition:
    """Declarative gate configuration; evaluations are represented separately."""

    id: str
    kind: str = "validation"
    aggregation: str = "all"
    input_refs: tuple[str, ...] = ("artifact", "validation-report")
    threshold: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in {
            "artifact",
            "context",
            "validation",
            "approval",
            "publication",
            "composite",
        }:
            raise ValueError("gate kind is invalid")
        if self.aggregation not in {"all", "any", "at_least"}:
            raise ValueError("gate aggregation is invalid")
        if not self.input_refs:
            raise ValueError("a gate must declare its governed input refs")
        if self.aggregation == "at_least" and (
            self.threshold is None or self.threshold < 1
        ):
            raise ValueError("an at_least gate requires a positive threshold")
        if self.aggregation != "at_least" and self.threshold is not None:
            raise ValueError("only an at_least gate may declare a threshold")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateDefinition:
        threshold = data.get("threshold")
        return cls(
            id=str(data["id"]),
            kind=str(data.get("kind", "validation")),
            aggregation=str(data.get("aggregation", "all")),
            input_refs=_string_tuple(data.get("input_refs", ["artifact", "validation-report"])),
            threshold=int(str(threshold)) if threshold is not None else None,
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "id": self.id,
            "kind": self.kind,
            "aggregation": self.aggregation,
            "input_refs": list(self.input_refs),
        }
        if self.threshold is not None:
            mapping["threshold"] = self.threshold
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

    def __post_init__(self) -> None:
        if not self.role_profile_ref or not self.execution_policy_ref:
            raise ValueError("canonical StageDefinition requires role and policy refs")
        if not self.outputs:
            raise ValueError("canonical StageDefinition requires at least one output")
        if not self.completion_gate_refs:
            raise ValueError("canonical StageDefinition requires at least one completion gate")
        if not self.allowed_outcomes:
            raise ValueError("canonical StageDefinition requires at least one allowed outcome")
        if self.schema_version not in {1, 2, 3}:
            raise ValueError("unsupported StageDefinition schema version")
        if self.schema_version in {2, 3}:
            refs = tuple(item.contract_ref for item in self.output_contracts)
            if refs != self.outputs:
                raise ValueError("v2 stage output contracts must exactly describe outputs")
            if len(refs) != len(set(refs)):
                raise ValueError("v2 stage output contracts must be unique")
            if self.max_correction_attempts is None or self.max_correction_attempts < 0:
                raise ValueError("v2 stage requires a non-negative correction limit")
            if self.schema_version == 2 and self.context_need_kinds:
                raise ValueError("v2 stage cannot carry v3 context requirements")
        elif self.output_contracts or self.max_correction_attempts is not None or self.context_need_kinds:
            raise ValueError("v1 stage cannot carry v2 output cardinality or correction policy")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageDefinition:
        schema_version = int(str(data.get("schema_version", 1)))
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
        )

    def to_mapping(self) -> dict[str, object]:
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
        if self.schema_version in {2, 3}:
            mapping["schema_version"] = self.schema_version
            mapping["output_contracts"] = [item.to_mapping() for item in self.output_contracts]
            mapping["max_correction_attempts"] = self.max_correction_attempts
        if self.schema_version == 3:
            mapping["context_need_kinds"] = list(self.context_need_kinds)
        return mapping

    def output_contract(self, contract_ref: str) -> OutputContract:
        if self.schema_version not in {2, 3}:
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
        stage_refs = [item.stage_ref for item in resolutions]
        if len(stage_refs) != len(set(stage_refs)):
            raise ValueError("stage resolutions must have unique stage_ref values")
        self._resolutions = {item.stage_ref: item for item in resolutions}

    def resolve(self, stage: StageDefinition) -> ResolvedStageExecutionContract:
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
    """One explicitly allowed routing rule for a stage outcome."""

    from_stage_id: str
    outcome: str
    target_stage_id: str | None = None
    terminal_status: str | None = None

    def __post_init__(self) -> None:
        if (self.target_stage_id is None) == (self.terminal_status is None):
            raise ValueError("a transition must have exactly one target or terminal status")
        if self.terminal_status is not None and self.terminal_status not in TERMINAL_DEMAND_STATUSES:
            raise ValueError("transition terminal status is invalid")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> TransitionDefinition:
        target = data.get("target_stage_id")
        terminal = data.get("terminal_status")
        return cls(
            from_stage_id=str(data["from_stage_id"]),
            outcome=str(data["outcome"]),
            target_stage_id=str(target) if target is not None else None,
            terminal_status=str(terminal) if terminal is not None else None,
        )

    def to_mapping(self) -> dict[str, object]:
        data: dict[str, object] = {
            "from_stage_id": self.from_stage_id,
            "outcome": self.outcome,
        }
        if self.target_stage_id is not None:
            data["target_stage_id"] = self.target_stage_id
        if self.terminal_status is not None:
            data["terminal_status"] = self.terminal_status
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
        if self.schema_version not in {1, 2}:
            raise ValueError("unsupported LifecycleDefinition schema version")
        if self.schema_version == 2 and not self.entry_requirements:
            raise ValueError("v2 lifecycle requires explicit entry requirements")
        if self.schema_version == 1 and self.entry_requirements:
            raise ValueError("v1 lifecycle cannot carry entry requirements")
        refs = [item.contract_ref for item in self.entry_requirements]
        if len(refs) != len(set(refs)):
            raise ValueError("entry requirements must be unique per artifact contract")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LifecycleDefinition:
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
        mapping: dict[str, object] = {
            "id": self.id,
            "version": self.version,
            "entry_stage": self.entry_stage,
            "stages": [stage.to_mapping() for stage in self.stages],
            "transitions": [transition.to_mapping() for transition in self.transitions],
        }
        if self.schema_version == 2:
            mapping["schema_version"] = 2
            mapping["entry"] = {
                "required_source_artifacts": [
                    item.to_mapping() for item in self.entry_requirements
                ]
            }
        return mapping

    @property
    def checksum(self) -> str:
        return content_checksum(self.to_mapping())

    def stage(self, stage_id: str) -> StageDefinition:
        for stage in self.stages:
            if stage.id == stage_id:
                return stage
        raise ValueError(f"unknown lifecycle stage: {stage_id}")

    def transition_for(self, stage_id: str, outcome: str) -> TransitionDefinition:
        for transition in self.transitions:
            if transition.from_stage_id == stage_id and transition.outcome == outcome:
                return transition
        raise ValueError(f"no transition configured for {stage_id!r} with outcome {outcome!r}")


@dataclass(frozen=True)
class LifecycleInstance:
    id: str
    demand_id: str
    definition_id: str
    definition_version: int
    definition_checksum: str
    status: str = "planned"
    created_at: str = field(default_factory=utc_now)

    @classmethod
    def create(cls, demand: Demand, definition: LifecycleDefinition) -> LifecycleInstance:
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
        return asdict(self)


@dataclass(frozen=True)
class StageInstance:
    id: str
    lifecycle_instance_id: str
    stage_id: str
    visit: int
    status: str = "ready"
    created_at: str = field(default_factory=utc_now)

    @classmethod
    def create(
        cls, lifecycle_instance: LifecycleInstance, stage_id: str, *, visit: int
    ) -> StageInstance:
        return cls(
            id=stable_id(
                "stage",
                {
                    "lifecycle_instance_id": lifecycle_instance.id,
                    "stage_id": stage_id,
                    "visit": visit,
                },
            ),
            lifecycle_instance_id=lifecycle_instance.id,
            stage_id=stage_id,
            visit=visit,
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageInstance:
        return cls(
            id=str(data["id"]),
            lifecycle_instance_id=str(data["lifecycle_instance_id"]),
            stage_id=str(data["stage_id"]),
            visit=int(str(data["visit"])),
            status=str(data.get("status", "ready")),
            created_at=str(data.get("created_at", "")),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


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
    ) -> ExecutionContextEnvelope:
        if not execution_id:
            raise ValueError("an execution context envelope requires an execution id")
        contracts = expected_artifact_contracts or (
            (expected_artifact_contract,) if expected_artifact_contract is not None else ()
        )
        if not contracts:
            raise ValueError("an execution context envelope requires expected artifact contracts")
        is_v4 = bool(required_input_contract_refs)
        is_v3 = bool(
            len(contracts) != 1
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
            schema_version=4 if is_v4 else (3 if is_v3 else 2),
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
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ExecutionContextEnvelope:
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
        )

    def to_mapping(self) -> dict[str, object]:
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
        if self.schema_version == 4:
            mapping["required_input_contract_refs"] = list(self.required_input_contract_refs)
        return mapping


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
    id: str
    execution_id: str
    contract_id: str
    contract_version: int
    payload: dict[str, object]
    provenance: dict[str, object] = field(default_factory=dict)
    relations: tuple[dict[str, object], ...] = ()
    checksum: str = ""

    @classmethod
    def create(
        cls,
        *,
        execution_id: str,
        contract: ArtifactContract,
        payload: Mapping[str, object],
        provenance: Mapping[str, object] | None = None,
        relations: tuple[Mapping[str, object], ...] = (),
    ) -> ArtifactCandidate:
        canonical = {
            "execution_id": execution_id,
            "contract_id": contract.id,
            "contract_version": contract.version,
            "payload": _mapping(payload),
            "provenance": _mapping(provenance or {}),
            "relations": [_mapping(item) for item in relations],
        }
        return cls(
            id=stable_id("artifact", canonical),
            execution_id=execution_id,
            contract_id=contract.id,
            contract_version=contract.version,
            payload=_mapping(payload),
            provenance=_mapping(provenance or {}),
            relations=tuple(_mapping(item) for item in relations),
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ArtifactCandidate:
        return cls(
            id=str(data["id"]),
            execution_id=str(data["execution_id"]),
            contract_id=str(data["contract_id"]),
            contract_version=int(str(data["contract_version"])),
            payload=_mapping(data.get("payload", {})),
            provenance=_mapping(data.get("provenance", {})),
            relations=_mapping_tuple(data.get("relations", [])),
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "id": self.id,
            "execution_id": self.execution_id,
            "contract_id": self.contract_id,
            "contract_version": self.contract_version,
            "payload": self.payload,
            "provenance": self.provenance,
            "relations": list(self.relations),
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class ValidationReport:
    id: str
    artifact_id: str
    contract_id: str
    valid: bool
    violations: tuple[str, ...] = ()
    violation_details: tuple[dict[str, object], ...] = ()
    checksum: str = ""

    @classmethod
    def for_candidate(cls, candidate: ArtifactCandidate, contract: ArtifactContract) -> ValidationReport:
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
class GateEvaluation:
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
    id: str
    stage_instance_id: str
    outcome: str
    status: str = "completed"

    @classmethod
    def create(cls, stage_instance_id: str, outcome: str) -> StageOutcome:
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
        return cls(
            id=str(data["id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            outcome=str(data["outcome"]),
            status=str(data.get("status", "completed")),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Transition:
    id: str
    stage_instance_id: str
    outcome_id: str
    target_stage_id: str | None = None
    terminal_status: str | None = None

    @classmethod
    def from_definition(
        cls, stage_instance: StageInstance, outcome: StageOutcome, definition: TransitionDefinition
    ) -> Transition:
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

    def resolve(
        self,
        *,
        lifecycle: LifecycleDefinition,
        stage_instance: StageInstance,
        stage_outcome: StageOutcome,
        gate_evaluations: tuple[GateEvaluation, ...],
    ) -> Transition:
        if stage_outcome.stage_instance_id != stage_instance.id:
            raise ValueError("stage outcome does not belong to the stage instance")
        if not gate_evaluations or any(item.outcome != "PASS" for item in gate_evaluations):
            raise ValueError("a transition requires passing gate evaluations")
        definition = lifecycle.transition_for(stage_instance.stage_id, stage_outcome.outcome)
        return Transition.from_definition(stage_instance, stage_outcome, definition)
