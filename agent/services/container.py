"""Service Container — Điểm khởi tạo tập trung cho toàn bộ system services."""

import logging
from typing import Optional, Callable, Any

from agent.services.auth import AuthService
from agent.services.bot_manager import BotManager
from agent.services.config_store import ConfigStore
from agent.services.event_bus import EventBus
from agent.services.pairing import PairingService
from agent.services.registry import ServiceRegistry
from agent.services.scheduler import SchedulerService
from agent.services.secret_store import SecretStore
from agent.services.user_store import UserStore
from agent.runtime.interface_registry import InterfaceRegistry
from agent.tools.bash_tools.manager import TerminalSessionManager

logger = logging.getLogger(__name__)


def init_services(db_path: Optional[str] = None, agent_factory: Optional[Callable[[], Any]] = None) -> None:
    """Khởi tạo toàn bộ dependencies theo đúng thứ tự.
    
    Args:
        db_path: Đường dẫn tuỳ chọn ghi đè db_path cho SchedulerStorage / SecretStore
        agent_factory: Dependency inject agent framework callback
    """
    if ServiceRegistry.has(EventBus):
        logger.debug("Services already initialized. Skipping.")
        return

    logger.info("Initializing service container...")

    # Layer 0: Core Services
    event_bus = EventBus()
    config_store = ConfigStore()
    secret_store = SecretStore(db_path=db_path)

    # Wire ConfigStore ↔ SecretStore (late-binding to break circular dependency)
    config_store.set_secret_store(secret_store)

    # Khởi chạy migration cho secret_store từ config_store (nếu cần)
    secret_store.start(migrate_data=config_store.get_all(), config_saver=config_store.save)

    # Reload config with secrets merged
    config_store.load()

    user_store = UserStore(db_path=db_path)
    user_store.ensure_admin(secret_store=secret_store)

    # Layer 1: Services phụ thuộc Core
    auth_service = AuthService(secret_store=secret_store, user_store=user_store)
    pairing_service = PairingService(secret_store=secret_store)
    
    # InterfaceRegistry (created before BotManager for injection)
    interface_registry = InterfaceRegistry()
    
    # BotManager gets InterfaceRegistry for unified lifecycle management
    bot_manager = BotManager(config_store=config_store, event_bus=event_bus, interface_registry=interface_registry)

    # Scheduler lazily tạo storage của nó dựa trên settings
    scheduler = SchedulerService(db_path=db_path, agent_factory=agent_factory, event_bus=event_bus)

    # Đăng ký instance vào Registry để dashboard/tools lấy qua get_xxx() wrapper
    ServiceRegistry.register(EventBus, event_bus)
    ServiceRegistry.register(ConfigStore, config_store)
    ServiceRegistry.register(SecretStore, secret_store)
    ServiceRegistry.register(UserStore, user_store)
    ServiceRegistry.register(AuthService, auth_service)
    ServiceRegistry.register(PairingService, pairing_service)
    ServiceRegistry.register(BotManager, bot_manager)
    ServiceRegistry.register(SchedulerService, scheduler)
    ServiceRegistry.register(InterfaceRegistry, interface_registry)
    
    # Session manager dùng chung cho các BashToolkits
    terminal_session_manager = TerminalSessionManager()
    ServiceRegistry.register(TerminalSessionManager, terminal_session_manager)

    logger.info("Service container initialized successfully.")
