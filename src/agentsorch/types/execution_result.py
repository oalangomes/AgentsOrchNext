"""
Types and common data classes for AgentsOrchNext core contracts.

This module contains frozen dataclass definitions for runtime primitives used across
execution, lifecycle, context resolution and gating artifacts. They follow the 
canonical vocabulary from docs/index.md (ADR 010).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, TypedDict, Optional


@dataclass(frozen=True)
class ExecutionContextEnvelope:
    """
    Immutable execution context for a single governed operation.
    
    The envelope remains unchanged throughout execution and is used as audit boundary 
    before invocation (ADR 016).
    
    Attributes:
        demand_reference: Reference to the originating demand that initiated this execution
        role_profile_id: ID of RoleProfile governing permissions for this execution        
        capability_binding_id: Organization-controlled CapabilityBinding selected for permission projection
        input_artifacts: List of SourceArtifact inputs admitted to this execution (provenance)
        context_projection: ContextView projected into this execution
        may_read, may_write, may_access_network: Gate-defined capabilities for this envelope
        
    This class is NOT a run/transition. It becomes immutable from creation and cannot be 
    mutated during or after execution begins.
    """

    demand_reference: str = field(default="", repr=False)
    role_profile_id: Optional[str] = field(default=None, repr=False)
    capability_binding_id: Optional[str] = field(default=None, repr=False)
     
    input_artifacts: list[str] = field(default_factory=list, repr=False)
    
    context_projection: dict[Any, Any] | None = field(default=None, repr=False) 
    
    may_read: bool = field(default=True, repr=False)
    may_write: bool = field(default=False, repr=False)
    may_access_network: bool = field(default=False, repr=False)
    created_at: Optional[str] = field(default=None)

    def __post_init__(self) -> None:
        """Compute envelope_id automatically if not provided."""
        content_json = json.dumps(dict(type="Envelope", **{k:v for k,v in self.__dict__.items() 
            if v != self.envelope_id}), sort_keys=True, separators=(",", ":"))
        self._hash_value = hashlib.sha256(content_json.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class ExecutionResult:
    """
    Normalized result from executor invocation (canonical contract).
    
    Contains status, message and outputs without leaking internal model reasoning 
    or sensitive material. Does not approve artifacts or trigger gate evaluation.

    Attributes:
        status: One of SUCCEEDED|FAILED|BLOCKED
        message: Executor-visible summary (truncated for audit)
        message
        outputs: Key-value data emitted by executor
        events: Structured output events when adapter supports machine-readable format
        _envelope_checksum: SHA-256 reference to envelope that produced this result (for audit)

    Does NOT contain or imply artifact approval. Artifacts proceed through validation/gate evaluation.
    """

    status: str = field(default="succeeded")
    message: str = field(default="Execution completed")
    outputs: dict[Any, Any] = field(default_factory=dict, repr=False)
    events: tuple[str, ...] = ()
    _envelope_checksum: Optional[str] = field(default=None, repr=False, metadata={"internal": True})
