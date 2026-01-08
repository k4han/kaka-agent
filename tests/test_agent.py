"""Tests for agent graph"""
import pytest

from agent import create_agent
from agent.config import settings


def test_settings_loaded():
    """Test that settings are loaded"""
    assert settings is not None
    assert settings.recursion_limit == 100


def test_create_agent():
    """Test that agent can be created"""
    # Skip if no API key
    if not settings.zai_api_key:
        pytest.skip("No ZAI API key configured")

    agent = create_agent(
        provider="zai",
        root_dir="."
    )
    assert agent is not None


def test_create_agent_with_custom_tools():
    """Test agent with custom tools"""
    from langchain.tools import tool

    @tool
    def hello_tool(name: str) -> str:
        """Say hello"""
        return f"Hello, {name}!"

    # Skip if no API key
    if not settings.zai_api_key:
        pytest.skip("No ZAI API key configured")

    agent = create_agent(
        provider="zai",
        tools=[hello_tool],
        root_dir="."
    )
    assert agent is not None
