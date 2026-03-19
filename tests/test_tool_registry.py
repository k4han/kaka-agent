"""Tests for ToolRegistry lazy-loading toolkit management."""

from unittest.mock import MagicMock

import pytest

from agent.tools.registry import BaseToolkit, ToolRegistry


class MockToolkit:
    def __init__(self, prefix="mock", **kwargs):
        self.prefix = prefix
        self.instantiated = True

    def get_tools(self):
        tool = MagicMock()
        tool.name = f"{self.prefix}_tool"
        return [tool]


class AnotherMockToolkit:
    def __init__(self, **kwargs):
        self.instantiated = True

    def get_tools(self):
        tool = MagicMock()
        tool.name = "another_tool"
        return [tool]


class FailingToolkit:
    """Toolkit that raises on instantiation."""

    def __init__(self, **kwargs):
        raise RuntimeError("Intentional failure")

    def get_tools(self):
        return []


class GetToolsFailingToolkit:
    """Toolkit that instantiates fine but fails on get_tools()."""

    def __init__(self, **kwargs):
        pass

    def get_tools(self):
        raise RuntimeError("get_tools failed")


@pytest.fixture
def registry():
    return ToolRegistry()


# ── Register & lazy loading ────────────────────────────────────────────────

def test_register_and_lazy_load(registry):
    """Toolkit should not be instantiated until get_tools is called."""
    registry.register("mock", MockToolkit)
    # Not yet instantiated
    assert "mock" not in registry._instances

    tools = registry.get_tools(["mock"])
    # Now instantiated
    assert "mock" in registry._instances
    assert len(tools) == 1
    assert tools[0].name == "mock_tool"


def test_get_tools_with_name_filter(registry):
    """get_tools with names list should only return tools from those toolkits."""
    registry.register("mock", MockToolkit)
    registry.register("another", AnotherMockToolkit)

    tools = registry.get_tools(["mock"])
    names = [t.name for t in tools]
    assert "mock_tool" in names
    assert "another_tool" not in names


def test_get_tools_no_filter_returns_all(registry):
    """get_tools with no names arg should return tools from all registered toolkits."""
    registry.register("mock", MockToolkit)
    registry.register("another", AnotherMockToolkit)

    tools = registry.get_tools()
    names = [t.name for t in tools]
    assert "mock_tool" in names
    assert "another_tool" in names
    assert len(tools) == 2


# ── get_instance ───────────────────────────────────────────────────────────

def test_get_instance_unregistered_raises_key_error(registry):
    """get_instance for unknown toolkit should raise KeyError."""
    with pytest.raises(KeyError, match="not registered"):
        registry.get_instance("nonexistent")


def test_get_instance_returns_same_instance(registry):
    """Subsequent calls to get_instance should return the same instance."""
    registry.register("mock", MockToolkit)
    inst1 = registry.get_instance("mock")
    inst2 = registry.get_instance("mock")
    assert inst1 is inst2


def test_get_instance_with_override_kwargs(registry):
    """Override kwargs should be passed to toolkit constructor."""
    registry.register("mock", MockToolkit, prefix="default")
    inst = registry.get_instance("mock", prefix="custom")
    assert inst.prefix == "custom"


# ── Unregistered toolkit in get_tools ─────────────────────────────────────

def test_get_tools_skips_unregistered(registry, caplog):
    """get_tools should skip unregistered toolkit names with a warning."""
    registry.register("mock", MockToolkit)

    import logging
    with caplog.at_level(logging.WARNING, logger="agent.tools.registry"):
        tools = registry.get_tools(["mock", "unknown"])

    assert len(tools) == 1
    assert tools[0].name == "mock_tool"
    assert any("unknown" in record.message for record in caplog.records)


# ── Failing toolkit ────────────────────────────────────────────────────────

def test_get_tools_skips_failing_instantiation(registry, caplog):
    """get_tools should return None from get_instance and skip gracefully."""
    registry.register("failing", FailingToolkit)

    import logging
    with caplog.at_level(logging.WARNING, logger="agent.tools.registry"):
        tools = registry.get_tools(["failing"])

    assert tools == []


def test_get_tools_skips_failing_get_tools(registry, caplog):
    """get_tools should skip toolkits whose get_tools() raises."""
    registry.register("bad_get", GetToolsFailingToolkit)

    import logging
    with caplog.at_level(logging.WARNING, logger="agent.tools.registry"):
        tools = registry.get_tools(["bad_get"])

    assert tools == []


# ── reset() ───────────────────────────────────────────────────────────────

def test_reset_clears_instances_keeps_registrations(registry):
    """reset() should clear cached instances but keep class registrations."""
    registry.register("mock", MockToolkit)
    registry.get_tools(["mock"])  # force instantiation
    assert "mock" in registry._instances

    registry.reset()

    assert "mock" not in registry._instances
    assert "mock" in registry._toolkit_classes  # still registered


def test_reset_allows_re_instantiation(registry):
    """After reset(), get_tools should create a fresh instance."""
    registry.register("mock", MockToolkit)
    inst1 = registry.get_instance("mock")

    registry.reset()
    inst2 = registry.get_instance("mock")

    assert inst1 is not inst2


# ── clear() ───────────────────────────────────────────────────────────────

def test_clear_removes_everything(registry):
    """clear() should remove all registrations and instances."""
    registry.register("mock", MockToolkit)
    registry.get_tools(["mock"])

    registry.clear()

    assert registry._toolkit_classes == {}
    assert registry._toolkit_kwargs == {}
    assert registry._instances == {}


def test_clear_then_register_works(registry):
    """After clear(), new registrations should work normally."""
    registry.register("mock", MockToolkit)
    registry.clear()
    registry.register("another", AnotherMockToolkit)

    tools = registry.get_tools()
    assert len(tools) == 1
    assert tools[0].name == "another_tool"


# ── get_tool_names() ──────────────────────────────────────────────────────

def test_get_tool_names(registry):
    """get_tool_names should return list of tool name strings."""
    registry.register("mock", MockToolkit, prefix="alpha")
    names = registry.get_tool_names(["mock"])
    assert names == ["alpha_tool"]


def test_get_tool_names_all(registry):
    """get_tool_names with no filter should return names from all toolkits."""
    registry.register("mock", MockToolkit)
    registry.register("another", AnotherMockToolkit)

    names = registry.get_tool_names()
    assert set(names) == {"mock_tool", "another_tool"}


# ── registered_toolkits property ──────────────────────────────────────────

def test_registered_toolkits_property(registry):
    """registered_toolkits should list all registered names."""
    assert registry.registered_toolkits == []

    registry.register("mock", MockToolkit)
    registry.register("another", AnotherMockToolkit)

    assert set(registry.registered_toolkits) == {"mock", "another"}


def test_registered_toolkits_after_clear(registry):
    """registered_toolkits should be empty after clear()."""
    registry.register("mock", MockToolkit)
    registry.clear()
    assert registry.registered_toolkits == []


# ── BaseToolkit abstract base ──────────────────────────────────────────────

def test_base_toolkit_raises_not_implemented():
    """BaseToolkit.get_tools() should raise NotImplementedError."""
    base = BaseToolkit()
    with pytest.raises(NotImplementedError):
        base.get_tools()
