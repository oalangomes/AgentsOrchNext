from exceptions import ExecutorException, ExecutionImpossible


class OpenCodeCompatibilityError(ExecutorException):
    """Raised when OpenCode is installed but not governed-execution compatible."""

    def __init__(
        self,
        reason: str = "safe_prompt_transport_unavailable",
        installed: bool = True,
        governed_supported: bool = False,
    ):
        super().__init__(f"OpenCode compatibility check failed. {reason}")
        self.reason = reason
        self.installed = installed
        self.governed_supported = governed_supported


class OpenCodeConfigWideningDetected(ExecutionImpossible):
    """Raised when project/user config would widen effective permissions beyond binding."""

    def __init__(self, source_path: str, widened_capabilities: list[str]):
        super().__init__(
            f"Configuration widening detected from {source_path}: {widened_capabilities}"
        )
        self.source_path = source_path
        self.widened_capabilities = widened_capabilities


class OpenCodeIsolationUnprovable(RuntimeError):
    """Raised when environment cannot certify configuration isolation."""

    def __init__(self, reason: str):
        super().__init__(f"OpenCode isolation not provable. {reason}")
        self.reason = reason
