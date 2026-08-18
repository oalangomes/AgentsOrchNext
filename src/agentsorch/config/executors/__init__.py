"""
OpenCode capability binding for organization-controlled selection.

This binding provides the organization-own policy reference and default projection
for CapabilityBinding @agentsorch.open-code-governed-executor-capability-binder.

See ADR 0026 for the canonical execution boundary:
  execute(ExecutionContextEnvelope) -> ExecutionResult

The binding denies tools unless explicitly granted via lifecycle/policy/binding path.
"""

class OpenCodeCapabilityBindingDefinition:
    """Organization-controlled policy for Opencode executor capability selection."""
    
    def __init__(self, execution_policy_reference: str):
        self.execution_policy_reference = execution_policy_reference
        self.capability_projection: dict | None = None


# Default projection for a read-only binding (denies tools by default)
READ_ONLY_BINDING = OpenCodeCapabilityBindingDefinition(
    execution_policy_reference="org/policy/executor-read-only-binding"
)
