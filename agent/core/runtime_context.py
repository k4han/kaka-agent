"""Runtime context helpers shared across agent execution pipeline."""

from contextvars import ContextVar, Token
from typing import Optional


_current_working_dir: ContextVar[Optional[str]] = ContextVar(
    "current_working_dir",
    default=None,
)


def set_current_working_dir(working_dir: Optional[str]) -> Token:
    """Set request-scoped working_dir for the current async context."""
    return _current_working_dir.set(working_dir)


def get_current_working_dir() -> Optional[str]:
    """Return request-scoped working_dir for the current async context."""
    return _current_working_dir.get()


def reset_current_working_dir(token: Token) -> None:
    """Reset request-scoped working_dir back to previous value."""
    _current_working_dir.reset(token)
