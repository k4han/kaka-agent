# Agent Services - Background services for bot management

# Re-export from submodules for backward compatibility
# Import from specific modules to avoid circular imports
from agent.services.auth.auth import AuthService
from agent.services.bots.bot_event_subscriber import BotEventSubscriber
from agent.services.bots.bot_lifecycle import BotLifecycleManager
from agent.services.bots.bot_manager import BotInfo, BotManager, BotStatus
from agent.services.bots.bot_metrics import BotMetrics
from agent.services.bots.bot_registry import BotRegistry, KNOWN_FACTORIES
from agent.services.core.config_store import ConfigStore
from agent.services.core.event_bus import Event, EventBus
from agent.services.pairing import PairingService
from agent.services.core.provider import ServiceProvider, services
from agent.services.scheduler.scheduler import SchedulerService

__all__ = [
    "ServiceProvider",
    "services",
    "AuthService",
    "PairingService",
    "ConfigStore",
    "BotManager",
    "BotLifecycleManager",
    "BotEventSubscriber",
    "BotMetrics",
    "BotRegistry",
    "KNOWN_FACTORIES",
    "BotStatus",
    "BotInfo",
    "Event",
    "EventBus",
    "SchedulerService",
]
