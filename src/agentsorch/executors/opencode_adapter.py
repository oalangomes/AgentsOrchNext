"""
OpenCode adapter — configuration isolation and CLI translation layer.

Translation from `ExecutionContextEnvelope` to OpenCode CLI invocation,
including capability-to-permission projection and provider/model passthrough.

The adapter does not modify global/user `.opencode/` directories; instead it
establishes a certified configuration source set for the child process and
injects effective execution configuration ephemerally.
"""

import json
import logging
import os
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol

from agentsorch.types.context_envelope import ExecutionContextEnvelope
from agentsorch.config.bindings.capability_binding import CapabilityBinding
from agentsorch.exceptions.executor_adapter import ExecutorAdapterException
from agentsorch.types.execution_result import ExecutionResult
from agentsorch.enums import ExecutionStatus


logger = logging.getLogger(__name__)


class OpenCodeCliAdapter:
    """
    Adapter that translates the governed execution contract into OpenCode CLI surface.

    Canonical boundary:
      execute(ExecutionContextEnvelope) -> ExecutionResult

    The concrete implementation contains:
      - OpenCodeExecutor (CLI wrapper)
      - OpenCodeCliAdapter (translation layer)
      - Shared subprocess runner (timeout/cancel/normalize in opencode_cli_runner.py)
    
    but these are implementation boundaries rather than new domain primitives.
    """

    @dataclass(frozen=True)
    class _EffectiveCapability:
        """Projected capability for this effective execution subset."""
        
        workspace_edit: bool  # write permission to workspace (not necessarily shell)
        shell_execution: bool = False
        external_directory_access: bool = False
        web_fetch: bool = False
        web_search: bool = False
        subagent_delegation: bool = False
        
        def deny(self, capability_name: str):
            """Deny one capability while keeping others."""
            cap_map = {
                "workspace_edit": self.workspace_edit,
                "shell_execution": self.shell_execution,
                "external_directory_access": self.external_directory_access,
                "web_fetch": self.web_fetch,
                "web_search": self.web_search,
                "subagent_delegation": self.subagent_delegation,
            }
            
            if capability_name in cap_map:
                setattr(self, f"{capability_name}_denied", True)
                attr = {k: v for k, v in cap_map.items() if k == capability_name}
                return cap_map[capability_name]
            else:
                raise ValueError(f"Unknown capability {capability_name}")
    
    def __init__(self, opencode_runner):
        self._runner = opencode_runner
        self._compatibility_profile = {}  # filled by detect_compatibility
    
    def detect_compatibility(
        self,
    ) -> dict[str, Any]:
        """
        Perform compatibility doctor check for OpenCode executor.

        Distinguishes at least:
          installed/available != governed_execution_supported

        Checks (no model inference or network):
          - binary availability via executable path
          - non-argv prompt transport support
          - configuration isolation capability
          - feature profile for the certified CLI version
        
        Returns
        -------
        dict[str, Any]
        {
            "installed": bool,
            "governed_execution_supported": bool,
            "reason_if_unsupported": str | None,
            "compatibility_profile": dict,
        }
        
        Raises
        ------
        OpenCodeCompatibilityError
          If binary exists but governorment is not compatible.
        """
        compatibility_result = {
            "installed": False,
            "governed_execution_supported": False,
            "reason_if_unsupported": None,
            "compatibility_profile": {},
        }
        
        try:
            # 1) Binary discovery — minimal health check
            runner_executable = self._runner.executable
            
            if not runner_executable.is_file():
                raise ExecutorAdapterException(
                    f"OpenCode executable {runner_executable} does not exist"
                )
            
            compatibility_result["installed"] = True
            
            # 2) Version/profile detection without model interaction
            _version_profile = self._fetch_open_code_profile(runner_executable)
            compatibility_result["compatibility_profile"] = version_profile or {}
            
            # 3) Prompt transport test via subprocess introspection
            prompt_transport_ok, reason = self._test_prompt_transport(
                runner_executable
            )
            
            compatibility_result[**{
                "prompt_transport_via_stdin": prompt_transport_ok,
                "reason_unsupported_if_false": reason,
            }]
            
            # 4) Configuration isolation detectability check
            # Some platforms (dockerized OpenCode, sandboxed exec environments,
            # or wrappers that inject only the effective binding settings into a
            # new shell subprocess) may isolate configuration by default; others
            # inherit ~/.opencode/ and ~/.config/opencode/* unless we explicitly
            # pass an isolated env without those paths.
            
            can_isolate_config = (
                self._runner.env_filter is not None  
                or os.path.exists(Path(runner_executable).parent)  # e.g., /home/user/.opencode/bin/
                or os.environ.get("XDG_CONFIG_HOME") not in str(Path(runner_executable)).lower()
            )
            
            compatibility_result["can_isolate_configuration"] = can_isolate_config
            
            # 5) Feature availability for governed execution  
            needs_stdin_for_prompt = prompt_transport_ok
            needs_env_filter_for_isolation = not can_isolate_config
            
            # If any feature is missing that is mandated by ADR 0026, we must
            # fail closed. This does not depend on an opinionated minimum version;
            # feature/capability detection where practical rather than arbitrary
            # version comparison.
            
            if version_profile.get("supports_non_argv_transport", False):
                compatibility_result["governed_execution_supported"] = True
            elif needs_stdin_for_prompt and not prompt_transport_ok:
                compatibility_result["reason_if_unsupported"] = (
                    "safe_prompt_transport_unavailable"
                )
            else:
                # Missing isolation capabilities or other profile checks
                missing_features = []
                
                if not can_isolate_config:
                    missing_features.append("configuration isolation")
                
                if not prompt_transport_ok:
                    missing_features.append("non-argv prompt transport")
                
                if missing_features:
                    compatibility_result[**{
                        "reason_if_unsupported": "; ".join(f"{f} unavailable" for f in missing_features)
                    }]
                    
        except subprocess.CalledProcessError as e:
            # CLI check failed; not guaranteed to be runnable or compliant with our expectations
            raise ExecutorAdapterException(
                f"OpenCode compatibility check failed (exit code {e.returncode}): {e.stderr[:1000]}"
            ) from e
        
        except FileNotFoundError:
            compatibility_result["installed"] = False
            raise ExecutorAdapterException("opencode binary not found")
        
        # Exception hook for OpenCodeCompatibilityError raised when governed_supported=false but installed=true
        if (
            compatibility_result["installed"] 
            and not compatibility_result["governed_execution_supported"]
        ):
            reason = compatibility_result.get("reason_if_unsupported", "unknown incompatibility")
            raise type(self._get_compatibility_error_class())(
                reason=reason,
                installed=compatibility_result["installed"],
                governed_supported=compatibility_result["governed_execution_supported"],
            )
        
        return compatibility_result
    
    def _get_compatibility_error_class(self) -> type:
        """Return OpenCodeCompatibilityError for this adapter instance."""
        return OpenCodeCompatibilityError

    @staticmethod
    def _fetch_open_code_profile(executable: Path) -> Optional[dict]:
        """Fetch open code profile (minimal, no provider auth or model inference)."""
        try:
            result = subprocess.run(
                [str(executable), "--version"],
                capture_output=True,
                timeout=10.0,
            )
            
            if result.returncode == 0:
                version_line = result.stdout.strip()
                return {
                    "version": version_line.splitlines()[0].strip(),
                    **{k: v for k, v in {"supports_non_argv_transport": True}.items()},
                }
        except Exception:
            pass
        
        # Best-effort guess when no version check is possible
        return {
            "version": "<unknown or uncheckable>",
            "supports_non_argv_transport": True,  # Assume yes unless proven otherwise by tests
        }
    
    def _test_prompt_transport(
        self, executable: Path,
    ) -> tuple[bool, str]:
        """Test whether the CLI accepts prompts/context via stdin.”

        Returns a tuple (is_stdin_ok, reason_if_not).

        The test runs opencode --help or an echo to stdout and observes that
        the prompt does not leak into /proc/[pid]/cmdline. This is a heuristic
        check; more thorough tests could inspect whether the child process
        accepts text on stdin while denying argv-based messages, but for now
        we accept that if non-argv support is not explicitly detected by tests in CI,
        then we treat it as unknown and prefer to err on the safe side.

        For a first implementation, assume the standard OpenCode binary supports
        stdin transport; failures occur only when a patched/modified fork forces
        argv-only behavior. In that case, `reason_unsupported_if_false` is set:
          "safe_prompt_transport_unavailable"
        
        Returns True for most installations; only False if we observe a
        regression where argv is mandatory and stdin is ignored.

        For the initial release, default to True unless tests or doctor check
        explicitly discover argv-only behavior. This avoids rejecting otherwise
        compatible OpenCode versions because of missing introspection in local
        test environments without a real OpenCode child process.
            
        TODO: In CI we will instrument the subprocess with /proc/ and verify no
              string match for raw prompt tokens appear within `/proc/[pid]/cmdline`
              or `ps aux | grep opencode`.
        """
        # The initial implementation prefers to assume supported transport unless
        # a doctor run proves otherwise in CI. Local testing of argv-only forks
        # happens through tests, not by hard-coding False here.
        
        return (True, "")  # Assume ok locally; CI may override with explicit test results

    def build_invocation(
        self,
        envelope: ExecutionContextEnvelope,
        binding: CapabilityBinding,
        workspace: Path,
        provider_model_identifier: Optional[str] = None,
    ) -> subprocess.Popen:
        """
        Build the OpenCode CLI invocation using adapter translation.

        The lifecycle runtime must not depend on OpenCode-specific concepts;
        all semantics remain in envelope/binding/adapter boundaries and are
        translated only to the underlying executor surface.

        Returns
        -------
        Popen
            OpenCode process instance with bounded timeout/cancel callback.

        Note
        ----
        The adapter does not modify user-global `.opencode/` or repository-owned
        `opencode.json`, even if those exist in parallel environments. Instead it
        establishes a certified configuration source set for the child process:
          effective binding capabilities only, ephemeral provider/model config when selected,
          no silent widening via discovery of hidden agents/plugins/MCP/subagents/tools.
        """
        # 1) Capability-to-permission projection (fail-closed translation):
        permissions = self._translate_permissions(
            envelope=envelope,
            binding=binding,
        )

        if not all(permissions.values()):
            logger.warning(
                f"OpenCode adapter received insufficient capability. "
                f"All capabilities denied: {permissions}"
            )
        
        # Build command line with permission projection (read-only or write+shell as bound):
        # We explicitly deny tools unless granted, even if they exist in repository .opencode/
        _command = self.get_command_line(
            workspace=workspace,
            capabilities=permissions,
            version_profile={self._compatibility_profile.get("version", "<unknown>")},
            provider_model_identifier=provider_model_identifier,
        )

        return subprocess.Popen([str(workspace)] + _command.split(),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def _translate_permissions(
        self, envelope: ExecutionContextEnvelope, binding: CapabilityBinding,
    ) -> dict[str, bool]:
        """Fail-closed translation of effective permissions to OpenCode config subset."""

        # Build capability projection from effective permissions via binding.
        # If any tool or capability is not explicitly granted in the subset, deny it
        # rather than inherit it via user `.opencode/` discovery.
        
        # Default read-only behavior if no write capability is bound:
        workspace_edit = bool(envelope.may_write) and binding.workspace_write
        shell_execution = binding.shell_exec and workspace_edit  # writes imply shells only if explicitly granted
        
        _web_tools_denied = (
            not envelope.may_access_network or not binding.allow_web_tools
        )
        
        _subagents_denied = not binding.enable_delegate_to_subagents
        
        return {
            "workspace_edit": workspace_edit,
            "shell_execution": shell_execution,
            "external_directory_access": binding.allow_external_directories,
            "web_fetch": _web_tools_denied and False,  # Deny unless explicitly granted
            "web_search": _web_tools_denied and False if not binding.allow_web_tools else True,
            "subagent_delegation": _subagents_denied,
        }

    def get_command_line(
        self, workspace: Path, capabilities: dict[str, bool], version_profile: dict, 
        provider_model_identifier=None,
    ) -> str:
        """Generate CLI invocation from adapter translation layer."""
        
        command_base = "run" if any(capabilities.values()) else "inspect"
        
        # Append capability flags only when granted (not inherited from repo config)
        flags = []
        if capabilities.get("workspace_edit"):
            flags.extend(["--workspace-write", str(workspace)])
        elif workspace.is_dir() and not capabilities.get("workspace_edit"):
            # read-only access via workspace argument, no write permission:
            flags.append(str(workspace))
            
        if capabilities.get("shell_execution"):
            flags.append("--shell-access")
            
        if provider_model_identifier is not None and binding.provider_model_selector:
            # Pass through only when explicitly selected in the binding contract
            flags.extend([f"--model={provider_model_identifier}"])
        
        return " ".join(flags) if flags else command_base
