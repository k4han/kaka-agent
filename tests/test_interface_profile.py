"""Tests for InterfaceProfile and related runtime context helpers."""

from types import SimpleNamespace

from agent.core.runtime_context import (
    InterfaceProfile,
    get_active_tools_from_runtime,
    get_interface_type_from_runtime,
    get_system_prompt_override_from_runtime,
)
from agent.interfaces.profiles import (
    ACP_PROFILE,
    DASHBOARD_PROFILE,
    DEFAULT_PROFILE,
    DISCORD_PROFILE,
    TELEGRAM_PROFILE,
)

# ---------------------------------------------------------------------------
# InterfaceProfile TypedDict tests
# ---------------------------------------------------------------------------


def test_interface_profile_all_fields():
    profile = InterfaceProfile(
        interface_type="acp",
        active_tools=["web_search", "code_execute"],
        system_prompt_override="You are a helpful assistant.",
    )
    assert profile["interface_type"] == "acp"
    assert profile["active_tools"] == ["web_search", "code_execute"]
    assert profile["system_prompt_override"] == "You are a helpful assistant."


def test_interface_profile_partial_fields_total_false():
    """InterfaceProfile has total=False so partial creation must succeed."""
    profile = InterfaceProfile(interface_type="telegram")
    assert profile["interface_type"] == "telegram"
    # Keys not provided must not exist in the dict
    assert "active_tools" not in profile
    assert "system_prompt_override" not in profile


def test_interface_profile_empty():
    """Empty InterfaceProfile is valid because total=False."""
    profile = InterfaceProfile()
    assert isinstance(profile, dict)
    assert len(profile) == 0


# ---------------------------------------------------------------------------
# Predefined profile tests
# ---------------------------------------------------------------------------


def test_acp_profile():
    assert ACP_PROFILE["interface_type"] == "acp"
    assert ACP_PROFILE["active_tools"] == []
    assert ACP_PROFILE["system_prompt_override"] is None


def test_telegram_profile():
    assert TELEGRAM_PROFILE["interface_type"] == "telegram"
    expected_tools = [
        "web_search",
        "web_fetch",
        "schedule_add",
        "schedule_list",
        "schedule_remove",
        "gmail_read",
        "gmail_send",
    ]
    assert TELEGRAM_PROFILE["active_tools"] == expected_tools
    assert TELEGRAM_PROFILE["system_prompt_override"] is None


def test_discord_profile():
    assert DISCORD_PROFILE["interface_type"] == "discord"
    assert "web_search" in DISCORD_PROFILE["active_tools"]
    assert "code_execute" in DISCORD_PROFILE["active_tools"]
    assert DISCORD_PROFILE["system_prompt_override"] is None


def test_dashboard_profile():
    assert DASHBOARD_PROFILE["interface_type"] == "dashboard"
    assert DASHBOARD_PROFILE["active_tools"] == []
    assert DASHBOARD_PROFILE["system_prompt_override"] is None


def test_default_profile():
    assert DEFAULT_PROFILE["interface_type"] == "default"
    assert DEFAULT_PROFILE["active_tools"] == []
    assert DEFAULT_PROFILE["system_prompt_override"] is None


def test_all_profiles_have_interface_type():
    profiles = [ACP_PROFILE, TELEGRAM_PROFILE, DISCORD_PROFILE, DASHBOARD_PROFILE, DEFAULT_PROFILE]
    for profile in profiles:
        assert "interface_type" in profile
        assert isinstance(profile["interface_type"], str)
        assert len(profile["interface_type"]) > 0


# ---------------------------------------------------------------------------
# Runtime context helper function tests
# ---------------------------------------------------------------------------


def _make_runtime(context: dict):
    """Helper: build a mock runtime object with .context attribute."""
    return SimpleNamespace(context=context)


def test_get_interface_type_from_runtime_returns_value():
    runtime = _make_runtime({"interface_type": "telegram"})
    assert get_interface_type_from_runtime(runtime) == "telegram"


def test_get_interface_type_from_runtime_none_when_missing():
    runtime = _make_runtime({})
    assert get_interface_type_from_runtime(runtime) is None


def test_get_interface_type_from_runtime_none_when_no_context():
    runtime = SimpleNamespace()  # no .context attribute
    assert get_interface_type_from_runtime(runtime) is None


def test_get_interface_type_from_runtime_none_arg():
    assert get_interface_type_from_runtime(None) is None


def test_get_active_tools_from_runtime_returns_list():
    tools = ["web_search", "code_execute"]
    runtime = _make_runtime({"active_tools": tools})
    assert get_active_tools_from_runtime(runtime) == tools


def test_get_active_tools_from_runtime_empty_when_not_set():
    runtime = _make_runtime({})
    assert get_active_tools_from_runtime(runtime) == []


def test_get_active_tools_from_runtime_empty_when_none_arg():
    assert get_active_tools_from_runtime(None) == []


def test_get_active_tools_from_runtime_empty_when_no_context():
    runtime = SimpleNamespace()
    assert get_active_tools_from_runtime(runtime) == []


def test_get_active_tools_from_runtime_ignores_non_list():
    """If active_tools is not a list, return empty list."""
    runtime = _make_runtime({"active_tools": "web_search"})
    assert get_active_tools_from_runtime(runtime) == []


def test_get_system_prompt_override_from_runtime_returns_value():
    runtime = _make_runtime({"system_prompt_override": "Custom prompt"})
    assert get_system_prompt_override_from_runtime(runtime) == "Custom prompt"


def test_get_system_prompt_override_from_runtime_none_when_missing():
    runtime = _make_runtime({})
    assert get_system_prompt_override_from_runtime(runtime) is None


def test_get_system_prompt_override_from_runtime_none_arg():
    assert get_system_prompt_override_from_runtime(None) is None
