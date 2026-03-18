"""Backward-compat shim — ConfigStore moved to agent.config.store."""
from agent.config.store import ConfigStore  # noqa: F401

__all__ = ["ConfigStore"]
