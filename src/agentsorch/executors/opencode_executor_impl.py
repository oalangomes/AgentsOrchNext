"""OpenCode executor implementation for ADR 0026."""

import logging
from pathlib import Path

from agentsorch.types.execution_result import ExecutionResult


logger = logging.getLogger(__name__)


class OpenCodeExecutorImpl:
    """OpenCode executor implementation running isolated processes with capability projection.
    
    Lifecycle runtime must not depend on OpenCode-specific concepts; all semantics
    remain in envelope/binding/adapter boundaries and are translated only to the 
    underlying executor surface (ADR 026).
    """

    def execute(
        self, 
        envelope_from_adapter_data: dict,  
        command_line: str,
        workspace: Path,
    ) -> ExecutionResult | None:
        """Execute governed task using OpenCode subprocess.
        
        Returns normalized ExecutionResult with safe metadata only for audit/receipts.
        Does not mutate lifecycle state or approve artifacts directly.
        """
        logger.info(f"Executing OpenCode command: {command_line[:80]}...")

        # Spawn bounded subprocess
        import subprocess
        
        try:
            proc = subprocess.Popen(
                command_line.split(),
                cwd=str(workspace),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            
            # Wait with timeout bounded by policy
            output, error =proc.communicate(timeout=300)
            
        except subprocess.TimeoutExpired:
            logger.warning("OpenCode execution timed out")
            proc.kill()
            return ExecutionResult(
                status="blocked",
                message=f"Timeout exceeded {proc.returncode if hasattr(proc, 'returncode') else 0:.0f}s",
            )
            
        except Exception as e:
            logger.error(f"OpenCode subprocess error: {e}")
            return ExecutionResult(
                status="failed",
                message=str(e),
            )

        # Build normalized result from stdout/stderr
        if proc.returncode == 0:
            return ExecutionResult(
                status="succeeded",
                message=output.decode()[:1000] or "Command succeeded",
                outputs={"raw_output": output.decode().strip()} if output else {},
            )
        
        # Failed - capture error for audit but don't leak secrets
        stderr = error.decode()[:2000] if error else ""
        return ExecutionResult(
            status="failed",  
            message=stderr or "Command failed with exit code 1",
            outputs={"raw_error": stderr} if stderr else {},
        )

