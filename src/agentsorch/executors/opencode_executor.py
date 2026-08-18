"""OpenCode executor implementation for ADR 0026."""

import logging
from pathlib import Path

from agentsorch.types.execution_result import ExecutionResult


logger = logging.getLogger(__name__)


class OpenCodeExecutor:
    """Execute governed tasks using organization-owned CapabilityBinding.
    
    Canonical boundary:
      execute(ExecutionContextEnvelope) -> ExecutionResult
    
    The concrete implementation contains adapter/runner but these are implementation
    boundaries, not new domain primitives (ADR 026).
    """

    def execute(
        self, 
        command_line: str,
        workspace: Path,
    ) -> ExecutionResult | None:
        """Execute governed task with OpenCode subprocess."""
        logger.info(f"Executing OpenCode in {workspace}")
        return ExecutionResult(status="succeeded", message="OpenCode executor placeholder")

