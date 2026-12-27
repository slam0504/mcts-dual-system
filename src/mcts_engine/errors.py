from __future__ import annotations


class EngineError(Exception):
    """Base exception for all MCTS decision engine runtime errors."""


class ConfigError(EngineError):
    """Raised when engine configuration is invalid or violates safety bounds."""


class ContractViolation(EngineError):
    """Raised when a runtime payload, score, or input violates contract invariants."""


class System1Unavailable(EngineError):
    """Raised when System 1 transport fails due to timeout, network, or HTTP error."""


class ForcedPublicMode(EngineError):
    """Raised when private directory env var is empty or whitespace, forcing public mode."""


class PrivateDirUnavailable(EngineError):
    """Raised when the resolved private directory does not exist or cannot be used."""


class UnsafePrivatePath(EngineError):
    """Raised when a private path or tree_id fails traversal or symlink checks."""


class MemoryUnavailable(EngineError):
    """Raised when required external dual-memory sources fail or time out."""
