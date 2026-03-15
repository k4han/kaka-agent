"""Tests for agent graph"""
import pytest

from agent.core.facade import AgentFacade
from agent.config import settings


def test_settings_loaded():
    """Test that settings are loaded"""
    assert settings is not None
    assert settings.recursion_limit == 100


from unittest.mock import MagicMock, patch

def test_create_agent():
    """Test that agent can be created"""
    with patch("agent.core.facade.get_llm", return_value=MagicMock()):
        facade = AgentFacade(
            provider="local",
            working_dir=".",
        )
        agent = facade.agent
        assert agent is not None


def test_create_agent_with_custom_tools():
    """Test agent with custom tools"""
    from langchain.tools import tool

    @tool
    def hello_tool(name: str) -> str:
        """Say hello"""
        return f"Hello, {name}!"

    with patch("agent.core.facade.get_llm", return_value=MagicMock()):
        facade = AgentFacade(
            provider="local",
            working_dir="."
        )

        from agent.core.graph import create_agent

        agent = create_agent(
            llm=facade.llm,
            tools=[hello_tool],
        )
        assert agent is not None
