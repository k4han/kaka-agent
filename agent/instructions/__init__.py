"""Backward-compat shim — instructions moved to agent.prompts."""
from agent.prompts.prompts import AgentType, get_system_instruction  # noqa: F401
from agent.prompts.skill_loader import load_skill_detail  # noqa: F401

__all__ = ["AgentType", "get_system_instruction", "load_skill_detail"]
