# types/context_envelope.py

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, TypedDict


@dataclass(frozen=True)
class ExecutionContextEnvelope:
    """
    ImmutableExecutionContextEnvelope independent execution context for a single governed operation.
    
    The envelope remains unchanged throughout execution and is used as audit boundary before invocation.
    
    Attributes:
        envelope_id: Unique identifier for this ExecutionContextEnvelope
        demand_reference: Reference to the originating demand/PlanStep that initiated this execution (non-nullable, but may be empty string)
        lifecycle_definition_ref: Reference to LifecycleDefinition owning this execution instance
        stage_definition_ref: Reference to StageDefinition containing this execution step
        role_profile_id: ID of RoleProfile governing permissions for this execution  
        capability_binding_id: Organization-controlled CapabilityBinding used for permission projection
        policy_reference: ExecutionPolicy governing timeout/cancel behavior and confirmation requirements        
        input_artifacts: List of SourceArtifact inputs admitted to this execution (provenance, checksum)
        context_projection: ContextView projected into this execution (prioritized include/exclude)
        effective_permissions: Effective permissions for this execution (may be subset of envelope.may_*)
        envelope_checksum: SHA-256 hash of canonical JSON representation of envelope contents
                            Used for audit replay without running executors
        
    This class is NOT a transition. It becomes immutable from creation and cannot be mutated
    during or after execution begins.
    """

    envelope_id: str | None = field(
        default=None,
        repr=False,
    )
    
    demand_reference: str = field(
        default="",
        # required by ADR 015 ContextNeed; must have a Demand lineage trace  
        repr=False,
    )

    lifecycle_definition_ref: str | None = field(
        default=None,
        repr=False,
    )
    
    stage_definition_ref: str | None = field(
        default=None,
        repr=False,
    )
    
    role_profile_id: str | None = field(
        default=None,
        repr=False,
    )

    capability_binding_id: str | None = field(
        default=None,
        repr=False,
    )
    
    policy_reference: str | None = field(
        default=None,
        repr=False,
    )
    
    input_artifacts: list[str] = field(
        default_factory=list,
        repr=False,  # artifact IDs, not full paths (provenance)  
    )

    context_projection: dict[str, Any] | None = field(
        default=None,
        repr=False,  # ContextView JSON without agent hints
    )
    
    may_read: bool = field(
        default=True,
        repr=False,
    )
    
    may_write: bool = field(
        default=False,
        repr=False,
    )
    
    may_access_network: bool = field(
        default=False,
        repr=False,
    )

    may_interact_humanly: bool = field(
        default=False, 
        repr=False,
    )

    envelope_checksum: str = field(
        default="",
        # computed by hashing contents; immutable once set
        repr=False,
    )

    created_at: str | None = field(
        default=None,  # ISO format timestamp of creation
        repr=False,
    )

    def __post_init__(self) -> None:
        """Set envelope_id automatically if not provided."""
        if self.envelope_id is None:
            obj_dict = dict(self.__dict__)
            # Remove default values for hashing
            for k in ("envelope_checksum", "created_at"):
                obj_dict.pop(k, None)
            
            content_json = json.dumps(obj_dict, sort_keys=True, separators=(",", ":"))
            self.envelope_id = hashlib.sha256(content_json.encode("utf-8")).hexdigest()[:16]

    @classmethod  ###############################
    def create(cls, *, policy_id: str | None = None, profile_id: str | None = None) -> "ExecutionContextEnvelope":
        """Create envelope from lifecycle execution selection and RoleProfile."""
        
        return cls(
            demand_reference="",
            role_profile_id=profile_id,
            capability_binding_id=policy_id if policy_id is not None else None,
            policy_reference=policy_id,
        )

    
    @classmethod
    def from_mapping(cls, mapping: dict[str, Any]) -> "ExecutionContextEnvelope":
        """Deserialize envelope from canonical JSON payload."""
        
        return cls(
            demand_reference=str(mapping.get("demand_reference", "")),
            lifecycle_definition_ref=str(mapping.get("lifecycle_definition_ref") or ""),
            stage_definition_ref=str(mapping.get("stage_definition_ref") or ""),
            role_profile_id=str(mapping.get("role_profile_id") or None),
            capability_binding_id=str(mapping.get("capability_binding_id") or None),
            policy_reference=str(mapping.get("policy_reference") or None),
            input_artifacts=mapping.get("input_artifacts", []),
            context_projection=mapping.get("context_projection") or {},
            may_read=cast(bool, mapping.get("may_read", True)),
            may_write=cast(bool, mapping.get("may_write", False)),
            may_access_network=cast(bool, mapping.get("may_access_network", False)),
            may_interact_humanly=cast(bool, mapping.get("may_interact_humanly", False)),
                    created_at=str(mapping.get("created_at") or None),
        )


def _redact_value(value: object) -> object:
    """Strip secrets/redaction patterns from value (receipts/audit)."""

    if isinstance(value, str):
