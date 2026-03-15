"""Runtime context helpers shared across agent execution pipeline."""

from contextvars import ContextVar, Token
from typing import Any, Optional

from langchain_core.runnables import RunnableConfig
from typing_extensions import TypedDict


class AgentRuntimeContext(TypedDict, total=False):
    """Request-scoped runtime context passed to LangGraph."""

    working_dir: str
    provider: str | None
    model: str | None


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


def get_working_dir_from_config(config: Optional[RunnableConfig]) -> Optional[str]:
    """Extract working_dir from RunnableConfig configurable payload."""
    configurable = (config or {}).get("configurable", {})
    working_dir = configurable.get("working_dir")
    return str(working_dir) if working_dir else None


def get_working_dir_from_runtime(runtime: Any = None) -> Optional[str]:
    """Extract working_dir from LangGraph runtime context."""
    if runtime is None:
        return None

    context = getattr(runtime, "context", None)
    if not context:
        return None

    working_dir = context.get("working_dir")
    return str(working_dir) if working_dir else None


def get_provider_from_runtime(runtime: Any = None) -> Optional[str]:
    """Extract provider from LangGraph runtime context."""
    if runtime is None:
        return None

    context = getattr(runtime, "context", None)
    if not context:
        return None

    provider = context.get("provider")
    return str(provider) if provider else None


def get_model_from_runtime(runtime: Any = None) -> Optional[str]:
    """Extract model from LangGraph runtime context."""
    if runtime is None:
        return None

    context = getattr(runtime, "context", None)
    if not context:
        return None

    model = context.get("model")
    return str(model) if model else None


def resolve_working_dir(
    *,
    runtime: Any = None,
    state: Optional[dict[str, Any]] = None,
    config: Optional[RunnableConfig] = None,
    fallback: Optional[str] = None,
) -> str:
    """Resolve working_dir from runtime context, then state/config, then fallback."""
    for candidate in (
        get_working_dir_from_runtime(runtime),
        str(state.get("working_dir")) if isinstance(state, dict) and state.get("working_dir") else None,
        get_working_dir_from_config(config),
        get_current_working_dir(),
        fallback,
    ):
        if candidate:
            return str(candidate)

    return "."


def reset_current_working_dir(token: Token) -> None:
    """Reset request-scoped working_dir back to previous value."""
    _current_working_dir.reset(token)
