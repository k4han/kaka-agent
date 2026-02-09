"""Agent package - LangGraph based AI agent"""

from agent.config import settings
from agent.core.graph import create_agent
from agent.instructions import AgentType
from agent.presets import assistant_agent, docs_agent, kaka_agent

__version__ = "0.1.0"
__all__ = [
    "create_agent",
    "settings",
    "AgentType",
    "kaka_agent",
    "assistant_agent",
    "docs_agent",
]
