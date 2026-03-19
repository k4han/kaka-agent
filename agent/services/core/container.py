"""Service Container — Central initialization point for all system services."""

import logging
from typing import Any, Callable, Optional

from agent.core.agent_runtime import AgentRuntimeProvider
from agent.interfaces.registry import InterfaceRegistry
from agent.services.auth.auth import AuthService
from agent.services.auth.user_store import UserStore
from agent.services.bots.bot_manager import BotManager
from agent.services.core.config_store import ConfigStore
from agent.services.core.event_bus import EventBus
from agent.services.core.provider import services
from agent.services.pairing import PairingService
from agent.services.scheduler.scheduler import SchedulerService
from agent.tools.bash_tools.manager import TerminalSessionManager

logger = logging.getLogger(__name__)


def init_services(db_path: Optional[str] = None, agent_factory: Optional[Callable[[], Any]] = None) -> None:
    """Initialize all dependencies in correct order.

    Args:
        db_path: Optional db_path override for SchedulerStorage / UserStore
        agent_factory: Dependency inject agent framework callback
    """
    if services.has(EventBus):
        logger.debug("Services already initialized. Skipping.")
        return

    logger.info("Initializing service container...")

    # Layer 0: Core Services
    event_bus = EventBus()
    config_store = ConfigStore(event_bus=event_bus)

    # Migrate from legacy YAML + secrets.db if first run
    config_store.migrate_from_legacy()
    config_store.bootstrap_defaults()

    user_store = UserStore(db_path=db_path)
    user_store.ensure_admin(config_store=config_store)

    # Layer 1: Services depending on Core
    auth_service = AuthService(config_store=config_store, user_store=user_store)
    pairing_service = PairingService(config_store=config_store)

    # InterfaceRegistry (created before BotManager for injection)
    interface_registry = InterfaceRegistry()
    runtime_provider = AgentRuntimeProvider(config_store=config_store)

    # BotManager gets InterfaceRegistry + PairingService for unified lifecycle management.
    bot_manager = BotManager(
        config_store=config_store,
        event_bus=event_bus,
        interface_registry=interface_registry,
        pairing_service=pairing_service,
    )

    # Scheduler lazily creates its storage based on settings
    resolved_agent_factory = agent_factory or runtime_provider.get_default_facade
    scheduler = SchedulerService(
        db_path=db_path,
        agent_factory=resolved_agent_factory,
        event_bus=event_bus,
    )

    # Register instances into Provider for dashboard/tools access
    services.register(EventBus, event_bus)
    services.register(ConfigStore, config_store)
    services.register(UserStore, user_store)
    services.register(AuthService, auth_service)
    services.register(PairingService, pairing_service)
    services.register(AgentRuntimeProvider, runtime_provider)
    services.register(BotManager, bot_manager)
    services.register(SchedulerService, scheduler)
    services.register(InterfaceRegistry, interface_registry)

    # Session manager shared across BashToolkits
    terminal_session_manager = TerminalSessionManager()
    services.register(TerminalSessionManager, terminal_session_manager)

    logger.info("Service container initialized successfully.")
