"""Bot services - bot lifecycle management.

This module contains bot-related services:
- BotManager: Facade quản lý lifecycle của messenger bots
- BotLifecycleManager: Quản lý start/stop/restart/shutdown
- BotEventSubscriber: Event listening và EventBus integration
- BotMetrics: Message counting, status tracking
- BotRegistry: Bot factory registry
- BotInfo, BotStatus: Bot status types
"""

__all__ = [
    "BotManager",
    "BotLifecycleManager",
    "BotEventSubscriber",
    "BotMetrics",
    "BotRegistry",
    "KNOWN_FACTORIES",
    "BotInfo",
    "BotStatus",
]

# Lazy imports to avoid circular dependencies
def __getattr__(name):
    if name == "BotManager":
        from agent.services.bots.bot_manager import BotManager
        return BotManager
    if name == "BotLifecycleManager":
        from agent.services.bots.bot_lifecycle import BotLifecycleManager
        return BotLifecycleManager
    if name == "BotEventSubscriber":
        from agent.services.bots.bot_event_subscriber import BotEventSubscriber
        return BotEventSubscriber
    if name == "BotMetrics":
        from agent.services.bots.bot_metrics import BotMetrics
        return BotMetrics
    if name == "BotRegistry":
        from agent.services.bots.bot_registry import BotRegistry
        return BotRegistry
    if name == "KNOWN_FACTORIES":
        from agent.services.bots.bot_registry import KNOWN_FACTORIES
        return KNOWN_FACTORIES
    if name == "BotInfo":
        from agent.services.bots.bot_types import BotInfo
        return BotInfo
    if name == "BotStatus":
        from agent.services.bots.bot_types import BotStatus
        return BotStatus
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
