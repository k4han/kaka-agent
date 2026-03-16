"""Predefined InterfaceProfile instances for each platform."""

from agent.core.runtime_context import InterfaceProfile

ACP_PROFILE = InterfaceProfile(
    interface_type="acp",
    active_tools=[],  # All tools available for IDE
    system_prompt_override=None,  # Use default coding prompt
)

TELEGRAM_PROFILE = InterfaceProfile(
    interface_type="telegram",
    active_tools=[
        "web_search",
        "web_fetch",
        "schedule_add",
        "schedule_list",
        "schedule_remove",
        "gmail_read",
        "gmail_send",
    ],
    system_prompt_override=None,  # Will be set per deployment
)

DISCORD_PROFILE = InterfaceProfile(
    interface_type="discord",
    active_tools=[
        "web_search",
        "web_fetch",
        "code_execute",
    ],
    system_prompt_override=None,
)

DASHBOARD_PROFILE = InterfaceProfile(
    interface_type="dashboard",
    active_tools=[],  # All tools available
    system_prompt_override=None,
)

DEFAULT_PROFILE = InterfaceProfile(
    interface_type="default",
    active_tools=[],
    system_prompt_override=None,
)
