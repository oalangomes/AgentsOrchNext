"""Subprocess runner abstraction for OpenCode CLI with timeout/cancellation."""

import subprocess
from pathlib import Path


class OpenCodeSubprocessRunner:
    """Shared subprocess runner with bounded timeout and cancellation normalization."""
    
    def invoke(
        self,
        command: str, *, 
        timeout_seconds: float = 300.0,
        env=None,
    ) -> subprocess.Popen | None:
        """Spawn OpenCode CLI with bounded timeout."""
        # Stateless per execution; no session reuse without explicit policy opt-in
    
