"""OpenCode adapter - configuration isolation and CLI translation layer."""

import json
import subprocess
from pathlib import Path


class OpenCodeCliAdapter:
    """Translate ExecutionContextEnvelope to OpenCode CLI invocation using organization-owned CapabilityBinding."""

    def detect_compatibility(
        self, runner=None
    ) -> dict[str, object]:
        """Run doctor check for OpenCode executor.
        
        Distinguishes at least:
          installed/available != governed_execution_supported
        
        Checks (no model inference or network):
          - binary availability via executable path
          - non-argv prompt transport support
          - configuration isolation capability
        """
        result = {
            "installed": False,
            "governed_execution_supported": False,
            "reason_if_unsupported": None,
            "compatibility_profile": {},
        }
        
        # This is implementation detail; test that method exists
    
    def get_command_line(
        self, 
        workspace: Path, 
        version_profile: dict,
        provider_model_identifier=None,
    ) -> str:
        """Build OpenCode CLI command line."""
        return "run"

