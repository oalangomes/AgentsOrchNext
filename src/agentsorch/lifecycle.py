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

    def with_checksum(self) -> SourceArtifact:
        return replace(
            self,
            checksum=content_checksum(
                {
                    "id": self.id,
                    "type": self.type,
                    "content": self.content,
                    "source": self.source,
                    "revision": self.revision,
                    "provenance": self.provenance,
                }
            ),
        )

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
        )
        return artifact.with_checksum() if not artifact.checksum else artifact

    def to_mapping(self) -> dict[str, object]:
        return asdict(self.with_checksum())


@dataclass(frozen=True)
class ArtifactContract:
    """A declarative Slice 0 contract with a resolvable payload schema."""

    id: str
    version: int
    required_fields: tuple[str, ...] = ()
    payload_schema: str = ""
    provenance_required: bool = True
    relation_kinds: tuple[str, ...] = ()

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
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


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
    """One declared lifecycle stage.

    The public projection is the v1 collection-shaped contract.  Slice 0 keeps
    its resolved capability, artifact contract and gate as an explicit local
    resolution so the runtime can execute without pretending that RoleProfile
    or ExecutionPolicy are implemented yet.
    """

    id: str
    purpose: str = ""
    role_profile_ref: str = ""
    execution_policy_ref: str = ""
    required_inputs: tuple[str, ...] = ()
    optional_inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    completion_gate_refs: tuple[str, ...] = ()
    allowed_outcomes: tuple[str, ...] = ()
    required_capability: str | None = None
    artifact_contract: ArtifactContract | None = None
    gate: GateDefinition | None = None
    successful_outcome: str | None = None

    def __post_init__(self) -> None:
        outcome = self.successful_outcome
        if not self.allowed_outcomes:
            outcome = outcome or "completed"
            object.__setattr__(self, "allowed_outcomes", (outcome,))
        elif outcome is None:
            object.__setattr__(self, "successful_outcome", self.allowed_outcomes[0])
        elif outcome not in self.allowed_outcomes:
            raise ValueError("successful outcome must be one of the allowed outcomes")

        if self.artifact_contract is not None and not self.outputs:
            object.__setattr__(
                self,
                "outputs",
                (f"{self.artifact_contract.id}@{self.artifact_contract.version}",),
            )
        if self.gate is not None and not self.completion_gate_refs:
            object.__setattr__(self, "completion_gate_refs", (self.gate.id,))
        if not self.role_profile_ref:
            object.__setattr__(
                self,
                "role_profile_ref",
                f"slice0://role-profile/not-materialized/{self.id}",
            )
        if not self.execution_policy_ref:
            object.__setattr__(
                self,
                "execution_policy_ref",
                f"slice0://execution-policy/not-materialized/{self.id}",
            )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> StageDefinition:
        resolution = _mapping(data.get("slice0_resolution", {}))
        contract_data = _mapping(resolution.get("artifact_contract"))
        gate_data = _mapping(resolution.get("gate"))
        # Read the pre-AC-01 harness-shaped projection as a compatibility input
        # only; writers and canonical adapters use the collection-shaped v1 form.
        if not contract_data:
            contract_data = _mapping(data.get("artifact_contract", {}))
        if not gate_data:
            gate_data = _mapping(data.get("gate", {}))
        required_capability = resolution.get("required_capability", data.get("required_capability"))
        successful_outcome = data.get("successful_outcome")
        return cls(
            id=str(data["id"]),
            purpose=str(data.get("purpose", "")),
            role_profile_ref=str(data.get("role_profile_ref", "")),
            execution_policy_ref=str(data.get("execution_policy_ref", "")),
            required_inputs=_string_tuple(data.get("required_inputs", [])),
            optional_inputs=_string_tuple(data.get("optional_inputs", [])),
            outputs=_string_tuple(data.get("outputs", [])),
            completion_gate_refs=_string_tuple(data.get("completion_gate_refs", [])),
            allowed_outcomes=_string_tuple(data.get("allowed_outcomes", [])),
            required_capability=str(required_capability) if required_capability is not None else None,
            artifact_contract=ArtifactContract.from_mapping(contract_data) if contract_data else None,
            gate=GateDefinition.from_mapping(gate_data) if gate_data else None,
            successful_outcome=str(successful_outcome) if successful_outcome is not None else None,
        )

    def to_mapping(self) -> dict[str, object]:
        mapping: dict[str, object] = {
            "id": self.id,
            "purpose": self.purpose,
            "role_profile_ref": self.role_profile_ref,
            "execution_policy_ref": self.execution_policy_ref,
            "required_inputs": list(self.required_inputs),
            "optional_inputs": list(self.optional_inputs),
            "outputs": list(self.outputs),
            "completion_gate_refs": list(self.completion_gate_refs),
            "allowed_outcomes": list(self.allowed_outcomes),
        }
        if self.required_capability is not None and self.artifact_contract is not None and self.gate is not None:
            mapping["slice0_resolution"] = {
                "required_capability": self.required_capability,
                "artifact_contract": self.artifact_contract.to_mapping(),
                "gate": self.gate.to_mapping(),
            }
        return mapping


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
    entry_stage: str | None = None

    def __post_init__(self) -> None:
        if not self.stages:
            raise ValueError("a lifecycle must define at least one stage")
        stage_ids = [stage.id for stage in self.stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("lifecycle stage ids must be unique")
        known = set(stage_ids)
        if self.entry_stage is None:
            object.__setattr__(self, "entry_stage", stage_ids[0])
        elif self.entry_stage not in known:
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
            matching = sum(
                (item.from_stage_id, item.outcome)
                == (stage.id, stage.successful_outcome)
                for item in self.transitions
            )
            if matching != 1:
                raise ValueError(
                    "lifecycle stage successful outcome must have exactly one transition"
                )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LifecycleDefinition:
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
            entry_stage=str(data.get("entry_stage")) if data.get("entry_stage") is not None else None,
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "id": self.id,
            "version": self.version,
            "entry_stage": self.entry_stage,
            "stages": [stage.to_mapping() for stage in self.stages],
            "transitions": [transition.to_mapping() for transition in self.transitions],
        }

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
    expected_artifact_contract: ArtifactContract
    source_artifact_refs: tuple[str, ...] = ()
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
        expected_artifact_contract: ArtifactContract,
        source_artifact_refs: tuple[str, ...] = (),
    ) -> ExecutionContextEnvelope:
        if not execution_id:
            raise ValueError("an execution context envelope requires an execution id")
        semantic_content = {
            "demand_id": demand_id,
            "lifecycle_instance_id": lifecycle_instance_id,
            "stage_instance_id": stage_instance_id,
            "base_state_checksum": base_state_checksum,
            "objective": objective,
            "capability_grants": list(capability_grants),
            "expected_artifact_contract": expected_artifact_contract.to_mapping(),
            "source_artifact_refs": list(source_artifact_refs),
        }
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
            expected_artifact_contract=expected_artifact_contract,
            source_artifact_refs=source_artifact_refs,
            checksum=content_checksum(semantic_content),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> ExecutionContextEnvelope:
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
            expected_artifact_contract=ArtifactContract.from_mapping(
                _mapping(data.get("expected_artifact_contract", {}))
            ),
            source_artifact_refs=_string_tuple(data.get("source_artifact_refs", [])),
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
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
            "expected_artifact_contract": self.expected_artifact_contract.to_mapping(),
            "source_artifact_refs": list(self.source_artifact_refs),
            "checksum": self.checksum,
        }


@dataclass(frozen=True)
class ArtifactCandidate:
    id: str
    execution_id: str
    contract_id: str
    contract_version: int
    payload: dict[str, object]
    checksum: str = ""

    @classmethod
    def create(
        cls, *, execution_id: str, contract: ArtifactContract, payload: Mapping[str, object]
    ) -> ArtifactCandidate:
        canonical = {
            "execution_id": execution_id,
            "contract_id": contract.id,
            "contract_version": contract.version,
            "payload": _mapping(payload),
        }
        return cls(
            id=stable_id("artifact", canonical),
            execution_id=execution_id,
            contract_id=contract.id,
            contract_version=contract.version,
            payload=_mapping(payload),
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
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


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
    artifact_id: str
    validation_report_id: str
    outcome: str
    reasons: tuple[str, ...] = ()
    checksum: str = ""

    @classmethod
    def create(
        cls,
        *,
        gate: GateDefinition,
        stage_instance_id: str,
        artifact_id: str,
        validation: ValidationReport,
        outcome: str,
        reasons: tuple[str, ...] = (),
    ) -> GateEvaluation:
        if outcome not in GATE_OUTCOMES:
            raise ValueError(f"invalid gate outcome: {outcome}")
        canonical = {
            "gate_id": gate.id,
            "stage_instance_id": stage_instance_id,
            "artifact_id": artifact_id,
            "validation_report_id": validation.id,
            "outcome": outcome,
            "reasons": list(reasons),
        }
        return cls(
            id=stable_id("gate-evaluation", canonical),
            gate_id=gate.id,
            stage_instance_id=stage_instance_id,
            artifact_id=artifact_id,
            validation_report_id=validation.id,
            outcome=outcome,
            reasons=reasons,
            checksum=content_checksum(canonical),
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> GateEvaluation:
        return cls(
            id=str(data["id"]),
            gate_id=str(data["gate_id"]),
            stage_instance_id=str(data["stage_instance_id"]),
            artifact_id=str(data["artifact_id"]),
            validation_report_id=str(data["validation_report_id"]),
            outcome=str(data["outcome"]),
            reasons=_string_tuple(data.get("reasons", [])),
            checksum=str(data["checksum"]),
        )

    def to_mapping(self) -> dict[str, object]:
        return {
            "id": self.id,
            "gate_id": self.gate_id,
            "stage_instance_id": self.stage_instance_id,
            "artifact_id": self.artifact_id,
            "validation_report_id": self.validation_report_id,
            "outcome": self.outcome,
            "reasons": list(self.reasons),
            "checksum": self.checksum,
        }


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
