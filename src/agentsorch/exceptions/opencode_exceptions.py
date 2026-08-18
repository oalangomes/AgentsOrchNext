# exceptions/opencode_exceptions.py

"""Exception classes for OpenCode executor adapter operations."""

from __future__ import annotations


class ExecutorAdapterException(Exception):
    """Base exception for executor adapter errors."""
    
    def __init__(self, message: str | None = None):
        super().__init__(message or "Executor adapter error")


class OpenCodeCompatibilityError(ExecutorAdapterException):
    """OpenCode is installed but not governed-execution compatible.
    
    This exception proves ADR 026 criterion that binary availability 
    (installed=true) != governed_execution_supported.
    
    Attributes:
        reason: Why supported=false (e.g., "safe_prompt_transport_unavailable")
        installed: bool — whether opencode binary exists
        governed_supported: bool — does the install meet ADR 026 requirements
    """
    
    _installed: bool = True
    _governed_supported: bool = False
    _reason_if_unsupported: str | None = None
    
    def __init__(
        self, 
        message: str | None = None,
        reason: str | None = "unknown incompatibility",
        installed: bool = True,
        governed_supported: bool = False,
    ):
        _reason = reason or "configuration isolation capability missing"
        super().__init__(message or f"OpenCode not governed-execution compatible")
        
        self._installed = installed
        self._governed_supported = governed_supported  
        self._reason_if_unsupported = _reason
    
    @property
    def installed(self) -> bool:
        return self._installed
    
    @property
    def governed_supported(self) -> bool:
        return self._governed_supported
    
    @property
    def reason_if_unsupported(self) -> str | None:
        return self._reason_if_unsupported


class OpenCodeConfigWideningDetected(ExecutorAdapterException):
    """Repository/user config would widen effective permissions beyond binding.
    
    Raised when adaptation must prevent widening via env filtering or workspace
    scope confinement. This distinguishes from blocked/failed states.
    """
    
    _detected: dict | None = None
    
    def __init__(
        self, 
        message: str | None = None,
        detected: dict[str, object] | None = None,
    ):
        super().__init__(message or "OpenCode config widening detected")
        self._detected = detected
    
    @property
    def detected(self) -> dict[str, object] | None:
        return self._detected


class OpenCodeTimeoutError(ExecutorAdapterException):
    """Execution exceeded binding timeout before completion."""
    
    _elapsed_seconds: float = 0.0
    
    def __init__(self, message: str | None = None, elapsed_seconds: float = 0.0):
        super().__init__(message or f"OpenCode execution timed out after {elapsed_seconds:.0f}s")
        self._elapsed_seconds = elapsed_seconds


class OpenCodeInputValidationError(ExecutorAdapterException):
    """Invalid input for governed OpenCode CLI invocation."""
    
    def __init__(self, message: str | None = None):
        super().__init__(message or "Invalid input for governed OpenCode execution")


class OpenCodeEnvironmentMismatchError(ExecutorAdapterException):
    """Environment variables would widen execution scope beyond binding."""
    
    _env_vars: list[str] = []
    
    def __init__(self, message: str | None = None, env_vars: list[str] | None = None):
        super().__init__(message or f"OpenCode environment would widen scope: {env_vars}")
        self._env_vars = env_vars or []


# Export for programmatic import
__all__ = [
    "ExecutorAdapterException",
    "OpenCodeCompatibilityError",
    "OpenCodeConfigWideningDetected",
    "OpenCodeTimeoutError",
    "OpenCodeInputValidationError",
    "OpenCodeEnvironmentMismatchError",
]
