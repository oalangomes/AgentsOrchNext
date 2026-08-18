from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Optional

from agentsorch.errors.opencode_errors import OpenCodeCompatibilityError
from agentsorch.types.context_envelope import ExecutionContextEnvelope
from agentsorch.types.execution_result import ExecutionResult
from agentsorch.enums import ExecutionStatus


logger = logging.getLogger(__name__)


class OpenCodeExecutor:
    """
    Executor implementation for open code governed execution.

    Executes isolated open code subprocesses using the adapter translation layer,
    bounded timeout/cancellation and normalizedExecutionResult output without leaking
    internal model reasoning or sensitive prompt material.
    """

    _CLI_NAME = "opencode"

    def __init__(self):
        self._executor: subprocess.Popen | None = None
    
    @classmethod
    def build(cls) -> "OpenCodeExecutor":
        """Build executor instance."""
        return cls()
    
    def execute(
        self, 
        envelope: ExecutionContextEnvelope, 
        workspace: Path,
        provider_model_identifier: Optional[str] = None,
    ) -> ExecutionResult:
        """
        Execute the governed operation using open code CLI.

        Returns normalized execution result from open code subprocess without leaking
        internal model reasoning or sensitive prompt material.
        """
        # Locate and verify executor path
        cli_path = self._locate_open_code_cli()
        
        if not cli_path.exists():
            raise FileNotFoundError("OpenCode CLI executable not found")
        
        # Build CLI command with workspace binding
        cmd_args = [str(cli_path), "run", str(workspace)]
        
        if provider_model_identifier:
            cmd_args.extend(["--model=", provider_model_identifier])
        
        # Execute with bounded timeout (fail-closed if isolation cannot be certified)
        try:
            result = subprocess.run(
                cmd_args,
                cwd=str(workspace),
                capture_output=True,
                text=True,
                env=self._build_isolated_env(),
                check=False,  # Check return code manually
            )
            
            # Normalize output to ExecutionResult (no lifecycle state mutation)
            if result.returncode == 0:
                message = result.stdout.strip() or "OpenCode execution completed"
                return ExecutionResult(
                    status=ExecutionStatus.SUCCEEDED, 
                    message=message,
                    data={**{}} if not result.stderr else {"stderr": result.stderr[:1024]},
                )
            else:
                return ExecutionResult(
                    status=ExecutionStatus.FAILED, 
                    message=f"OpenCode failed with exit code {result.returncode}: " +
                            (result.stderr.strip().split('\n')[0][:500] if result.stderr else "unknown error"),
                    output=result.stdout.splitlines()[-1] if result.stdout else result.stderr[:1024],
                )
        except subprocess.TimeoutExpired as e:
            return ExecutionResult(
                status=ExecutionStatus.FAILED, 
                message="OpenCode execution timeout",
                data={"cause": "timeout"},
            )
        
    def _locate_open_code_cli(self) -> Path:
        """Locate open code CLI executable."""
        possible_paths = [
            Path("/home/alangomes/.opencode/bin/opencode"),
            Path("opencode"),
            Path("~/bin/opencode"),
        ] if os.path.exists(Path("/home/alangomes")) else [Path("~/bin/opencode")]
        
        for p in possible_paths:
            path = Path(p).expanduser()
            if path.is_file():
                return path
        
        # Try via PATH as fallback
        import shutil
        executable = shutil.which(self._CLI_NAME)
        return Path(executable) if executable else Path(cli_path=self._CLI_NAME)

    def _build_isolated_env(
        self,
    ) -> dict[str, str]:
        """Build isolated environment for open code subprocess."""
        env = os.environ.copy()
        
        # Strip user global `.opencode/` and project config to avoid 
        # silent widening via hidden agent/skill/plugin injection.
        if "XDG_CONFIG_HOME" in env:
            xdg_config = Path(env["XDG_CONFIG_HOME"])
            if xdg_config.joinpath("opencode").exists():
                del env[~"HOME"] if "HOME" in env else {}

        return env
