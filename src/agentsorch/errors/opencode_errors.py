from agentsorch.errors import ExecutorError


class OpenCodeCompatibilityError(ExecutorError):
    """Raised when Opencode is installed but not governed-execution compatible."""

    def __init__(self, reason: str = "safe_prompt_transport_unavailable",
                 installed: bool = True, governed_supported: bool = False):
        super().__init__()
        self.reason: str = reason
        self.installed: bool = installed
        self.governed_supported: bool = governed_supported


class OpenCodeConfigWideningDetected(ExecutorError):
    """Raised when repository/user config would widen effective permissions beyond binding."""

    def __init__(self, source_path: str, widened_capabilities: list[str]):
        super().__init__()
        self.source_path: str = source_path
        self.widened_capabilities: list[str] = widened_capabilities


class OpenCodeIsolationUnprovable(ExecutorError):
    """Raised when environment cannot certify configuration isolation."""

    def __init__(self, reason: str):
        super().__init__()
        self.reason: str = reason
