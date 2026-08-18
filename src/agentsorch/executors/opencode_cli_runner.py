"""
Subprocess runner abstraction for OpenCode CLI invocations.

Provides timeout/cancellation normalization and result parsing shared across
all executor adapters in the registry.
"""

import contextlib
import json
import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from agentsorch.enums import ExecutionStatus
from agentsorch.types.execution_result import ExecutionResult
from agentsorch.exceptions.executor_adapter import ExecutorAdapterException


logger = logging.getLogger(__name__)


@dataclass
class OpenCodeSubprocessRunner:
    """
    Shared subprocess runner for adapter invocations.

    Provides:
    - bounded timeout with cancellation propagation
    - normalized exit-code/stderr/stdout into ExecutionResult
    - process existence checks for replay safety
    """

    executable: Path = field(
        default_factory=lambda: _locate_opencode(),
    )
    env_filter: dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        self.executable = Path(self.executable)

    def _locate_opencode(self) -> Path:
        """Locate the opencode CLI executable."""
        possible_paths = [
            Path("/home/alangomes/.opencode/bin/opencode"),
            Path("opencode"),
            Path("~/bin/opencode"),
        ]
        
        for p in possible_paths:
            path = Path(p).expanduser()
            if path.is_file():
                return path
        
        # Fallback to PATH
        import shutil
        opencode_exec = shutil.which("opencode")
        if opencode_exec:
            return Path(opencode_exec)
        
        raise ExecutorAdapterException("opencode executable not found in PATH or known locations")

    @contextlib.contextmanager
    def invoke(
        self,
        command: str,
        *,
        timeout_seconds: float = 300.0,
        workspace: Optional[Path] = None,
        env: Optional[dict[str, Any]] = None,
        stdin_transport: bool = True,
    ) -> subprocess.Popen:
        """
        Spawn the OpenCode CLI with the given command and bounded timeout.

        Parameters
        ----------
        command : str
            The full CLI invocation including arguments, e.g.:
              "run --workspace <ws>"
        timeout_seconds : float
            Max duration before killing the child (adapter default or bind override).
        workspace : Path | None
            Explicit working directory. If omitted, subprocess uses shell cwd
            passed via adapter build_invocation rather than a parent path guess.
        env : dict[str, Any] | None
            Runtime environment subset. The adapter will still not load user
            `.opencode/` unless that is an explicit part of the effective binding.
        stdin_transport : bool
            Whether to use stdin for prompt/context (non-argv) or argv fallback.

        Yields
        ------
        subprocess.Popen
            OpenCode process instance.

        Raises
        ------
        ExecutorAdapterException
            If timeout or cancellation occurs, or when the executable fails to start.
        """
        env_subset = self.env_filter or {}
        if env:
            env_subset.update(env)

        # Build CLI invocation with explicit options as provided by adapter layer
        cli_invocation = f"{self.executable} {command}"
        
        logger.debug(f"OpenCode invocation: {cli_invocation[:200]}...")
        
        try:
            proc = subprocess.Popen(
                cli_invocation.split(),  # split so flags don't appear as argv tokens
                cwd=workspace or "." if workspace is None else str(workspace),
                env={**os.environ, **env_subset},
                stdin=subprocess.PIPE if stdin_transport else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except Exception as e:
            raise ExecutorAdapterException(
                f"Failed to spawn opencode process for invocatation {cli_invocation[:50]}..."
            ) from e
        
        try:
            stdout, stderr = proc.communicate(timeout=int(timeout_seconds))
            
            if proc.returncode != 0:
                logger.warning(
                    f"OpenCode execution failed with exit code {proc.returncode}: "
                    f"{stderr[:1000] if len(stderr) > 1000 else stderr}"
                )
                
                self._normalize_failure_result(proc.returncode, stderr)
            else:
                logger.info(f"OpenCode execution succeeded (exit code {proc.returncode})")
                self._normalize_success_result(stdout + "\n")
            
            return proc
        except subprocess.TimeoutExpired as e:
            proc.kill()
            proc.communicate()
            raise ExecutorAdapterException(
                f"OpenCode execution timed out after {int(timeout_seconds)} seconds "
                "(canceled by adapter timeout mechanism)"
            )

    def _normalize_success_result(self, output: str) -> None:
        """Parse successful OpenCode events and normalize into ExecutionResult."""
        try:
            parsed = self._parse_events(output)
            result = ExecutionResult(
                status=ExecutionStatus.SUCCEEDED,
                message=parsed.get("message", "OpenCode execution succeeded"),
                data={
                    "output": output,
                    "events": parsed.get("events", []),
                },
            )
        except Exception:
            # If parser fails, treat entire stdout as a potential error text
            logger.debug("Event parsing failed; falling back to raw output")
            result = ExecutionResult(
                status=ExecutionStatus.SUCCEEDED,
                message=output[:1000],  # truncate very long outputs
                output=output,
            )

        return result

    def _normalize_failure_result(self, exit_code: int, stderr: str) -> None:
        """Parse failed OpenCode events and normalize into ExecutionResult."""
        try:
            parsed = self._parse_events(stderr + "\n")
            status = ExecutionStatus.FAILED if "error" in stdout.lower() else \
                     ExecutionStatus.SUCCEEDED  # some failures are non-fatal warnings
            
            result = ExecutionResult(
                status=status,
                message=f"OpenCode exit code {exit_code}. {parsed.get('message', 'Execution issue')}",
                data={
                    "stderr": stderr[:2000],
                    "events": parsed.get("events", []),
                },
            )
        except (ValueError, json.JSONDecodeError):
            # Not JSON-wire-formatted; use raw text as message
            result = ExecutionResult(
                status=ExecutionStatus.FAILED if exit_code != 0 else ExecutionStatus.SUCCEEDED,
                message=f"OpenCode execution exited with code {exit_code}: "
                        f"{stderr[:1000].strip()}",
                output=stderr,
            )

        return result

    def _parse_events(self, events_text: str) -> Any:
        """Parse OpenCode machine-readable output into structured events."""
        # Some versions emit JSON-wire-formatted lines; others emit raw log text.
        try:
            lines = events_text.strip().splitlines()
            parsed_lines = []
            
            for line in lines:
                if not line.strip():  # empty line
                    continue
                    
                parsed_line = self._parse_event(json.loads(line))
                if parsed_line is not None:
                    parsed_lines.append(parsed_line)

            return {
                "events": parsed_lines,
                "raw_count": len(lines),
            }
        except (json.JSONDecodeError, UnicodeDecodeError):
            # Not JSON; treat as raw text result
            return {"message": events_text[:1000].strip()}

    def _parse_event(self, event: dict[str, Any]) -> Optional[dict]:
        """Extract normalized fields from a single OpenCode event line."""
        required_fields = {"type", "status"}
        
        # Extract known provider/model identifiers only when policy permits persistence
        metadata_fields = ["provider", "model"]
        extra_metadata = {k: v for k, v in event.items() if k in metadata_fields}
        
        if all(f in event for f in required_fields):
            result_event = {
                "type": event["type"],
                "status": event.get("status", "completed"),  # default to completed if unknown
                "**message**": event.get("message", ""),
                **extra_metadata,
            }
            return result_event
        
        return None  # ignore unknown event shapes
