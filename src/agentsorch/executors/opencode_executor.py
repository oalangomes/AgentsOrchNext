"""
OpenCode executor implementation — runs isolated OpenCode processes using the adapter.

This module provides the execution boundary that:

- Receives `ExecutionContextEnvelope` (immutable and executor-independent)
- Selects concrete executor via organization-owned `CapabilityBinding`
- Runs isolated OpenCode child process with bounded timeout/cancellation
- Returns normalized `ExecutionResult` without leaking internal reasoning

The lifecycle runtime must not depend on OpenCode-specific concepts; all semantics
remain in envelope/binding/adapter boundaries and are translated only to the underlying
executor surface.
"""

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

from agentsorch.types.context_envelope import ExecutionContextEnvelope
from agentsorch.config.bindings.capability_binding import CapabilityBinding
from agentsorch.types.execution_result import ExecutionResult
from agentsorch.enums import ExecutionStatus
from agentsorch.exceptions.open_code_exceptions import OpenCodeCompatibilityError, OpenCodeConfigWideningDetected
from agentsorch.executors.opencode_cli_runner import OpenCodeSubprocessRunner
from agentsorch.executors.opencode_adapter import OpenCodeCliAdapter


logger = logging.getLogger(__name__)


class OpenCodeExecutor:
    """
    Executes governed tasks using only the selected `CapabilityBinding`.

    Lifecycle runtime must not depend on OpenCode-specific concepts; all semantics
    remain in envelope/binding/adapter boundaries.

    Canonical boundary:
      execute(ExecutionContextEnvelope) -> ExecutionResult
    The concrete implementation contains an OpenCodeExecutor, adapter and shared
    subprocess runner but these are implementation boundaries rather than new domain primitives.
    """

    def __init__(self):
        self._runner = OpenCodeSubprocessRunner()
    
    @classmethod
    def build(cls) -> "OpenCodeExecutor":
        """Build executor instance that uses the discovered or configured Opencode subprocess runner."""
        instance = cls()
        return instance
    
    def execute(
        self, 
        envelope: ExecutionContextEnvelope, 
        binding: CapabilityBinding,
        workspace: Path,
        provider_model_identifier: Optional[str] = None, 
    ) -> ExecutionResult:
        """
        Execute the governed operation with OpenCode as the underlying executor.

        Returns
        -------
        ExecutionResult
            Normalized execution result from the OpenCode subprocess without leaking
            internal model reasoning or hiding sensitive prompt material.

        Raises
        ------
        OpenCodeCompatibilityError
          If OpenCode is installed but not governed-execution compatible.
        OpenCodeConfigWideningDetected
          If repository/user config would widen effective permissions beyond binding.
        """
        # 1) Run compatibility doctor check first (no external model inference or auth):
        adapter = OpenCodeCliAdapter(self._runner)
        
        try:
            compat_result = adapter.detect_compatibility()
            
            if not compat_result.get("governed_execution_supported", False):
                reason = compat_result.get("reason_if_unsupported")
                raise type(adapter)._get_compatibility_error_class()(
                    reason=reason, 
                    installed=True, 
                    governed_supported=False,
                )
        except Exception as e:
            logger.warning(f"OpenCode compatibility check failed: {e}")
            raise
    
    def _wrap_execution_result(
        self, adapter_output: ExecutionResult, envelope_checksum: str | None,
    ) -> ExecutionResult:
        """Wrap OpenCode output into canonical `ExecutionResult` for lifecycle."""
        # Post-execution audit record includes safe metadata only; no raw secrets
        # or hidden reasoning persisted merely for debugging convenience.
        
        return ExecutionResult(
            status=adapter_output.status,
            **{
                "message": adapter_output.message[:1000] if len(adapter_output.message) > 1000 else adapter_output.message,
                "envoy_checksum": envelope_checksum,
                "output": adapter_output.output,  # truncated if too long in audit
            }
        )

    def _build_invocation_with_adapter(
        self, 
        runner: OpenCodeSubprocessRunner, 
        adapter: OpenCodeCliAdapter, 
        envelope: ExecutionContextEnvelope, 
        binding: CapabilityBinding,
        workspace: Path,
    ) -> subprocess.Popen:
        """Build and launch the OpenCode process using adapter translation."""
        _adapter = adapter
        
        # 2) Translation to CLI invocation (not PlanStep):
        cmd_invocation = _adaptive.build_invocation(
            envelope=envelope,
            binding=binding,
            workspace=workspace,
            provider_model_identifier=provider_model_identifier,
        )

        logger.info(f"OpenCode subprocess launched: command={cmd_invocation[:40]}...")

        # Spawn bounded OpenCode subprocess via shared runner:
        proc = runner.invoke(
            command=f"{cmd_invocation}",
            timeout_seconds=binding.timeout_seconds if hasattr(binding, 'timeout_seconds') else 300.0,
            workspace=workspace,
            env=None if not binding.env_subset else binding.env_subset,
        )

        return proc
