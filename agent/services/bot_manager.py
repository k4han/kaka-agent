"""Bot Manager - Manages lifecycle of messenger bots"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from agent.services.event_bus import Event

logger = logging.getLogger(__name__)


class BotStatus(str, Enum):
    """Bot status enumeration."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


@dataclass
class BotInfo:
    """Information about a bot instance."""
    name: str
    status: BotStatus = BotStatus.STOPPED
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    message_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "name": self.name,
            "status": self.status.value,
            "error": self.error,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "message_count": self.message_count,
        }


class BotManager:
    """Manages lifecycle of multiple messenger bots.
    
    Usage:
        manager = BotManager()
        manager.register("telegram", TelegramBot, token="...")
        await manager.start("telegram")
        await manager.stop("telegram")
    """

    def __init__(self, config_store=None, event_bus=None, interface_registry=None):
        """Initialize BotManager."""
        self._bots: Dict[str, BotInfo] = {}
        self._bot_instances: Dict[str, Any] = {}
        self._bot_factories: Dict[str, Callable] = {}
        self._bot_configs: Dict[str, Dict] = {}
        self._tasks: Dict[str, asyncio.Task] = {}
        self._config_store = config_store
        self._event_bus = event_bus
        self._interface_registry = interface_registry
        
        # Subscribe to EventBus immediately if available
        if self._event_bus:
            self._setup_event_listeners()

    def _setup_event_listeners(self) -> None:
        """Kích hoạt listeners trên EventBus."""
        if not self._event_bus:
            return
            
        async def event_loop():
            queue = await self._event_bus.subscribe()
            try:
                while True:
                    event = await queue.get()
                    if event.type == "bot_message_processed":
                        data = event.data or {}
                        bot_name = data.get("bot_name")
                        if bot_name:
                            self.increment_message_count(bot_name)
                    elif event.type == "send-notification":
                        data = event.data or {}
                        bot_name = data.get("interface_type")
                        chat_id = data.get("chat_id")
                        message = data.get("message")
                        if bot_name and chat_id and message:
                            bot = self._bot_instances.get(bot_name)
                            if bot and bot.is_running:
                                try:
                                    # Create a task to avoid blocking the event loop
                                    asyncio.create_task(bot.send_notification(chat_id, message))
                                except Exception as e:
                                    logger.error(f"Failed to send notification via {bot_name}: {e}")
                    queue.task_done()
            except asyncio.CancelledError:
                await self._event_bus.unsubscribe(queue)
                
        # Start listener task
        task = asyncio.create_task(event_loop())
        # Store to prevent garbage collection and allow cleanup if needed
        self._listener_task = task

    # Known bot factories mapping
    _KNOWN_FACTORIES = {
        "telegram": "agent.interfaces.messenger.telegram",
        "discord": "agent.interfaces.messenger.discord",
    }

    def register(self, name: str, **extra_config) -> None:
        """Register a bot by name. Auto-resolves token and factory.
        
        Token resolution order:
            1. secret_store (SQL) 
            2. config_store (YAML fallback)
        
        Args:
            name: Bot name (e.g., 'telegram', 'discord')
            **extra_config: Extra config (provider, model, working_dir)
            
        Raises:
            ValueError: If bot type is unknown or token is missing
        """
        if name in self._bot_factories:
            return  # Already registered
            
        if name not in self._KNOWN_FACTORIES:
            raise ValueError(f"Unknown bot type: {name}")
            
        # Resolve token: secret_store (SQL) → config_store (YAML) 
        token = ""
        if self._config_store:
            from agent.services.secret_store import get_secret_store
            try:
                secret_store = get_secret_store()
                token = secret_store.get(f"bots.{name}.token", "")
            except Exception:
                pass
            if not token:
                token = self._config_store.get(f"bots.{name}.token", "")
                
        if not token:
            raise ValueError(f"No token configured for bot '{name}'")
        
        # Import factory dynamically
        import importlib
        module = importlib.import_module(self._KNOWN_FACTORIES[name])
        factory_name = f"create_{name}_bot"
        bot_factory = getattr(module, factory_name)
        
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
        """Low-level registration with explicit factory and config.
        
        Used internally by register() and for testing.
        
        Args:
            name: Bot name
            bot_factory: Callable that creates bot instance
            **config: Configuration for the bot
        """
        self._bot_factories[name] = bot_factory
        self._bot_configs[name] = config
        self._bots[name] = BotInfo(name=name)
        logger.info("Registered bot: %s", name)

    async def _publish_bot_event(self, name: str, action: str) -> None:
        """Publish bot status event to EventBus."""
        info = self._bots.get(name)
        if not info:
            return

        bus = self._event_bus
        if bus is None:
            return

        try:
            await bus.publish(
                Event(
                    type="bot-status",
                    data={
                        "name": name,
                        "action": action,
                        "status": info.status.value,
                        "error": info.error,
                        "message_count": info.message_count,
                        "started_at": info.started_at.isoformat()
                        if info.started_at
                        else None,
                    },
                )
            )
        except Exception:
            pass  # EventBus failure should not break bot lifecycle

    async def start(self, name: str) -> BotInfo:
        """Start a registered bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
            
        Raises:
            ValueError: If bot not registered
        """
        if name not in self._bot_factories:
            raise ValueError(f"Bot '{name}' is not registered")

        info = self._bots[name]

        if info.status == BotStatus.RUNNING:
            return info

        info.status = BotStatus.STARTING
        info.error = None

        try:
            # Create bot instance if not exists
            if name not in self._bot_instances:
                factory = self._bot_factories[name]
                config = self._bot_configs[name]
                bot = factory(**config)
                self._bot_instances[name] = bot
            else:
                bot = self._bot_instances[name]

            # Không sử dụng InterfaceRegistry tự động trong BotManager.
            # Delegated cho caller (__main__) lo phần đăng ký task Event Loop, 
            # BotManager chỉ khởi tạo instance và update metadata.
            logger.info(f"Bot '{name}' instantiated, ready for task delegation")

            # Fallback local start (if caller does not use InterfaceRegistry)
            # Khách chỉ nên dùng InterfaceRegistry bên ngoài để scale. 
            ready_event = asyncio.Event()
            startup_error = [None]
            task = asyncio.create_task(self._run_bot(name, bot, ready_event, startup_error))
            self._tasks[name] = task
            try:
                await asyncio.wait_for(ready_event.wait(), timeout=30.0)
            except asyncio.TimeoutError:
                startup_error[0] = "Bot startup timeout (30s)"
            if startup_error[0]:
                raise RuntimeError(startup_error[0])

            info.status = BotStatus.RUNNING
            info.started_at = datetime.now()
            await self._publish_bot_event(name, "started")

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error")

        return info

    async def _run_bot(
        self,
        name: str,
        bot: Any,
        ready_event: Optional[asyncio.Event] = None,
        startup_error: Optional[list] = None
    ) -> None:
        """Run bot in background.
        
        Args:
            name: Bot name
            bot: Bot instance
            ready_event: Event to signal when bot is ready
            startup_error: Mutable list to store startup error string
        """
        try:
            if ready_event:
                # Tạo task chạy bot.start() riêng, set ready sau 2s nếu không crash
                bot_task = asyncio.create_task(bot.start())
                try:
                    # Nếu bot crash trong 2s đầu → báo lỗi
                    done, _ = await asyncio.wait({bot_task}, timeout=2.0)
                    if done:
                        # Task hoàn thành trong 2s = có thể crash
                        exc = bot_task.exception() if not bot_task.cancelled() else None
                        if exc:
                            if startup_error is not None:
                                startup_error[0] = str(exc)
                            ready_event.set()
                            return
                    # Bot vẫn chạy sau 2s = coi như ready
                    ready_event.set()
                    await bot_task  # Chờ cho đến khi process stop
                except asyncio.CancelledError:
                    bot_task.cancel()
                    raise
            else:
                await bot.start()
        except asyncio.CancelledError:
            if ready_event and not ready_event.is_set():
                ready_event.set()
            pass
        except Exception as e:
            if ready_event and not ready_event.is_set():
                if startup_error is not None:
                    startup_error[0] = str(e)
                ready_event.set()
                return
            
            info = self._bots.get(name)
            if info:
                info.status = BotStatus.ERROR
                info.error = str(e)
                await self._publish_bot_event(name, "error")

    async def stop(self, name: str) -> BotInfo:
        """Stop a running bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
        """
        if name not in self._bots:
            raise ValueError(f"Bot '{name}' is not registered")

        info = self._bots[name]

        if info.status != BotStatus.RUNNING:
            return info

        info.status = BotStatus.STOPPING

        try:
            # Không delegate stop() cho InterfaceRegistry ở đây nữa để tránh coupling
            if name in self._bot_instances:
                bot = self._bot_instances[name]
                if hasattr(bot, "stop"):
                    await bot.stop()

            if name in self._tasks:
                self._tasks[name].cancel()
                try:
                    await asyncio.wait_for(self._tasks[name], timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass
                del self._tasks[name]

            # Cleanup instance if desired, or keep it for restart
            # if name in self._bot_instances:
            #    del self._bot_instances[name]
               
            info.status = BotStatus.STOPPED
            info.started_at = None
            await self._publish_bot_event(name, "stopped")

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error")

        return info

    async def restart(self, name: str) -> BotInfo:
        """Restart a bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
        """
        await self.stop(name)
        return await self.start(name)

    def _update_bot_status(self, name: str, status: BotStatus, started_at: Optional[datetime] = None) -> None:
        """Update bot status without starting bot (internal use)."""
        if name in self._bots:
            self._bots[name].status = status
            self._bots[name].started_at = started_at

    def get_bot(self, name: str) -> Optional[Any]:
        """Get bot instance. If registered but not instantiated, create it."""
        if name in self._bot_instances:
            return self._bot_instances[name]
        if name in self._bot_factories:
            factory = self._bot_factories[name]
            config = self._bot_configs[name]
            bot = factory(**config)
            self._bot_instances[name] = bot
            return bot
        return None

    def get_status(self, name: str) -> Optional[BotInfo]:
        """Get status of a bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo or None if not found
        """
        return self._bots.get(name)

    def get_all_status(self) -> Dict[str, BotInfo]:
        """Get status of all registered bots.
        
        Returns:
            Dictionary of bot name to BotInfo
        """
        return self._bots.copy()

    def list_bots(self) -> list:
        """List all registered bot names.
        
        Returns:
            List of bot names
        """
        return list(self._bots.keys())

    async def stop_all(self) -> None:
        """Stop all running bots với timeout để tránh treo."""
        try:
            await asyncio.wait_for(self._stop_all_inner(), timeout=10.0)
        except asyncio.TimeoutError:
            logger.warning("Timeout stopping bots, force cancelling local tasks...")
            # Fallback local tasks
            for name, task in list(self._tasks.items()):
                task.cancel()
            self._tasks.clear()
            self._bot_instances.clear()

    async def _stop_all_inner(self) -> None:
        """Inner method — stop từng bot."""
        for name in list(self._bots.keys()):
            if self._bots[name].status == BotStatus.RUNNING:
                await self.stop(name)

    def increment_message_count(self, name: str) -> None:
        """Increment message count for a bot.
        
        Args:
            name: Bot name
        """
        if name in self._bots:
            self._bots[name].message_count += 1

    def get_all_checkpoints(self) -> List[Any]:
        """Get all checkpointers from running bot instances.
        
        Returns:
            List of checkpointer objects that have aclose method
        """
        checkpointers = []
        for bot in self._bot_instances.values():
            # Support both bot.facade.agent and bot._agent
            agent = getattr(bot, "facade", bot)
            agent = getattr(agent, "agent", getattr(bot, "_agent", None))
            cp = getattr(agent, "checkpointer", None)
            if cp and hasattr(cp, "aclose"):
                checkpointers.append(cp)
        return checkpointers


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_bot_manager() -> BotManager:
    """Get the singleton BotManager instance.
    
    Returns:
        BotManager instance
    """
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(BotManager)
