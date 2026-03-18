"""Bot Manager - Facade quản lý bots thông qua các component chuyên biệt."""

import logging
from typing import Any, Callable, Dict, List, Optional

from agent.services.bots.bot_event_subscriber import BotEventSubscriber
from agent.services.bots.bot_lifecycle import BotLifecycleManager
from agent.services.bots.bot_metrics import BotMetrics
from agent.services.bots.bot_registry import KNOWN_FACTORIES, BotRegistry
from agent.services.bots.bot_types import BotInfo, BotStatus

# Re-export cho backward compatibility
__all__ = ["BotManager", "BotInfo", "BotStatus"]

logger = logging.getLogger(__name__)


class BotManager:
    """Facade quản lý lifecycle của multiple messenger bots.

    Delegated responsibilities:
    - BotLifecycleManager: start/stop/restart/shutdown
    - BotEventSubscriber: Event listening
    - BotMetrics: Message counting, status tracking

    Usage:
        manager = BotManager()
        manager.register("telegram", TelegramBot, token="...")
        await manager.start("telegram")
        await manager.stop("telegram")
    """

    # Class attribute trỏ tới module-level KNOWN_FACTORIES dict cho backward compat
    _KNOWN_FACTORIES = KNOWN_FACTORIES

    def __init__(self, config_store: Any, event_bus: Any, interface_registry: Any, pairing_service: Any = None):
        """Khởi tạo BotManager với các component con.

        Args:
            config_store: ConfigStore để lấy tokens
            event_bus: EventBus để publish/subscribe events
            interface_registry: InterfaceRegistry để delegate lifecycle
            pairing_service: PairingService (optional)
        """
        self._bots: Dict[str, BotInfo] = {}
        self._registry = BotRegistry()
        self._config_store = config_store
        self._pairing_service = pairing_service

        # Khởi tạo các component chuyên biệt
        self._metrics = BotMetrics()
        self._lifecycle = BotLifecycleManager(interface_registry, event_bus)
        self._event_subscriber = BotEventSubscriber(
            event_bus,
            self._on_message_processed_callback,
        )

        # Setup event listeners ngay nếu có thể
        if event_bus:
            self._setup_event_listeners()

    def _on_message_processed_callback(self, bot_name: str) -> None:
        """Callback khi có bot_message_processed event."""
        self._metrics.increment_message_count(bot_name, self._bots)

    def _setup_event_listeners(self) -> None:
        """Thiết lập event listeners thông qua BotEventSubscriber."""
        self._event_subscriber.setup_event_listeners(self._registry)

    @property
    def _listener_task(self) -> Optional[Any]:
        """Trả về listener task từ BotEventSubscriber (backward compatibility)."""
        return self._event_subscriber.listener_task

    @_listener_task.setter
    def _listener_task(self, value: Optional[Any]) -> None:
        """Đặt listener task vào BotEventSubscriber (backward compatibility)."""
        self._event_subscriber.listener_task = value

    def _instantiate_bot(self, name: str) -> Any:
        """Helper để instantiate bot (backward compatibility cho tests)."""
        return self._registry.get_instance(
            name,
            pairing_service=self._pairing_service,
            event_bus=getattr(self._event_subscriber, "_event_bus", None),
        )

    async def shutdown(self) -> None:
        """Stop tất cả bots và cleanup background event listeners."""
        await self._lifecycle.shutdown(self._bots, self._registry)
        await self._event_subscriber.shutdown()

    def register(self, name: str, factory: Optional[Callable] = None, **extra_config) -> None:
        """Register một bot by name. Auto-resolves token và factory.

        Token resolution order:
            1. config_store (unified SQLite)

        Args:
            name: Bot name (e.g., 'telegram', 'discord')
            factory: Optional class/function that creates the bot instance
            **extra_config: Extra config (provider, model, working_dir)

        Raises:
            ValueError: Nếu bot type là unknown hoặc token là missing
        """
        if self._registry.is_registered(name):
            return  # Already registered

        # Resolve token từ ConfigStore
        token = ""
        if self._config_store:
            token = self._config_store.get(f"bots.{name}.token", "")

        if not token:
            raise ValueError(f"No token configured for bot '{name}'")

        from agent.services.bots.bot_registry import BotRegistry as BR
        bot_factory = BR.resolve_factory(name, factory)

        self._register_raw(
            name, bot_factory,
            token=token,
            config_store=self._config_store,
            **extra_config,
        )

    def _register_raw(
        self,
        name: str,
        bot_factory: Callable,
        **config
    ) -> None:
        """Low-level registration với explicit factory và config.

        Used internally bởi register() và cho testing.

        Args:
            name: Bot name
            bot_factory: Callable that creates bot instance
            **config: Configuration cho bot
        """
        self._registry.register(name, bot_factory, **config)
        self._bots[name] = BotInfo(name=name)

    def register_factory_path(self, name: str, module_path: str) -> None:
        """Register một factory module path mới dynamically (e.g. cho plugins).

        Args:
            name: Bot name
            module_path: Python module path (e.g. 'plugins.slack_bot')
        """
        BotRegistry.register_factory_path(name, module_path)

    async def start(self, name: str) -> BotInfo:
        """Start một registered bot.

        Args:
            name: Bot name

        Returns:
            BotInfo với current status

        Raises:
            ValueError: Nếu bot chưa registered
        """
        return await self._lifecycle.start(name, self._bots, self._registry)

    async def stop(self, name: str) -> BotInfo:
        """Stop một running bot.

        Args:
            name: Bot name

        Returns:
            BotInfo với current status
        """
        return await self._lifecycle.stop(name, self._bots)

    async def restart(self, name: str) -> BotInfo:
        """Restart một bot.

        Args:
            name: Bot name

        Returns:
            BotInfo với current status
        """
        return await self._lifecycle.restart(name, self._bots, self._registry)

    def _update_bot_status(
        self,
        name: str,
        status: BotStatus,
        started_at: Optional[Any] = None,
    ) -> None:
        """Update bot status mà không cần start bot (internal use)."""
        self._metrics.update_status(name, self._bots, status, started_at)

    def get_bot(self, name: str) -> Optional[Any]:
        """Get bot instance. Nếu registered nhưng chưa instantiated, tạo mới."""
        if name in self._registry.instances:
            return self._registry.instances[name]
        if self._registry.is_registered(name):
            return self._registry.get_instance(
                name,
                pairing_service=self._pairing_service,
                event_bus=getattr(self, "_event_bus", None),
            )
        return None

    def get_status(self, name: str) -> Optional[BotInfo]:
        """Get status của một bot.

        Args:
            name: Bot name

        Returns:
            BotInfo hoặc None nếu không tìm thấy
        """
        return self._metrics.get_status(name, self._bots)

    def get_all_status(self) -> Dict[str, BotInfo]:
        """Get status của tất cả registered bots.

        Returns:
            Dictionary của bot name -> BotInfo
        """
        return self._metrics.get_all_status(self._bots)

    def list_bots(self) -> list:
        """List tất cả registered bot names.

        Returns:
            List của bot names
        """
        return list(self._bots.keys())

    async def stop_all(self) -> None:
        """Stop tất cả running bots với timeout để avoid hanging."""
        await self._lifecycle.stop_all(self._bots)

    def increment_message_count(self, name: str) -> None:
        """Increment message count cho một bot.

        Args:
            name: Bot name
        """
        self._metrics.increment_message_count(name, self._bots)

    def get_all_checkpoints(self) -> List[Any]:
        """Get tất cả checkpointers từ running bot instances.

        Returns:
            List của checkpointer objects có aclose method
        """
        return self._metrics.get_all_checkpoints(self._registry)
