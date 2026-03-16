"""Bot Manager - Manages lifecycle of messenger bots"""

import asyncio
import inspect
import logging
from contextlib import suppress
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

    def __init__(self, config_store: Any, event_bus: Any, interface_registry: Any, pairing_service: Any = None):
        """Initialize BotManager."""
        self._bots: Dict[str, BotInfo] = {}
        self._bot_instances: Dict[str, Any] = {}
        self._bot_factories: Dict[str, Callable] = {}
        self._bot_configs: Dict[str, Dict] = {}
        self._config_store = config_store
        self._event_bus = event_bus
        self._interface_registry = interface_registry
        self._pairing_service = pairing_service
        self._listener_task: Optional[asyncio.Task] = None
        self._pending_listener = None

        # Subscribe to EventBus immediately if available
        if self._event_bus:
            self._setup_event_listeners()

    def _setup_event_listeners(self) -> None:
        """Register listeners on EventBus."""
        if not self._event_bus:
            return

        async def event_loop():
            subscribe_result = self._event_bus.subscribe()
            queue = await subscribe_result if inspect.isawaitable(subscribe_result) else subscribe_result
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
                unsubscribe_result = self._event_bus.unsubscribe(queue)
                if inspect.isawaitable(unsubscribe_result):
                    await unsubscribe_result

        # Start listener task — only works if there is a running event loop
        try:
            task = asyncio.get_running_loop().create_task(event_loop())
            task.add_done_callback(self._on_listener_task_done)
            # Store to prevent garbage collection and allow cleanup if needed
            self._listener_task = task
        except RuntimeError:
            # No running event loop (e.g. during unit tests) — listeners will be set up on first start
            self._pending_listener = event_loop

    @staticmethod
    def _on_listener_task_done(task: asyncio.Task) -> None:
        """Consume listener task exceptions to avoid unhandled task warnings."""
        try:
            task.result()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("BotManager event listener stopped unexpectedly")

    async def shutdown(self) -> None:
        """Stop all bots and cleanup background event listeners."""
        await self.stop_all()

        task = self._listener_task
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
        self._listener_task = None

    # Known bot factories mapping
    _KNOWN_FACTORIES = {
        "telegram": "agent.interfaces.messenger.telegram",
        "discord": "agent.interfaces.messenger.discord",
    }

    def register(self, name: str, factory: Optional[Callable] = None, **extra_config) -> None:
        """Register a bot by name. Auto-resolves token and factory.

        Token resolution order:
            1. secret_store (SQL)
            2. config_store (YAML fallback)

        Args:
            name: Bot name (e.g., 'telegram', 'discord')
            factory: Optional class/function that creates the bot instance. If passed, overrides dynamic module loading.
            **extra_config: Extra config (provider, model, working_dir)

        Raises:
            ValueError: If bot type is unknown or token is missing
        """
        if name in self._bot_factories:
            return  # Already registered

        # Resolve token: secret_store (SQL) → config_store (YAML)
        token = ""
        if self._config_store:
            from agent.services.registry import ServiceRegistry
            from agent.services.secret_store import SecretStore
            try:
                secret_store = ServiceRegistry.get(SecretStore)
                token = secret_store.get(f"bots.{name}.token", "")
            except Exception:
                pass
            if not token:
                token = self._config_store.get(f"bots.{name}.token", "")

        if not token:
            raise ValueError(f"No token configured for bot '{name}'")

        bot_factory = factory
        if bot_factory is None:
            if name not in self._KNOWN_FACTORIES:
                raise ValueError(f"Unknown bot type: {name}")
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

    def register_factory_path(self, name: str, module_path: str) -> None:
        """Register a new factory module path dynamically (e.g. for plugins).

        Args:
            name: Bot name
            module_path: Python module path (e.g. 'plugins.slack_bot')
        """
        self._KNOWN_FACTORIES[name] = module_path
        logger.info(f"Dynamically registered module path for {name}: {module_path}")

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

    def _instantiate_bot(self, name: str) -> Any:
        """Helper to instantiate the bot if not already created."""
        if name not in self._bot_instances:
            factory = self._bot_factories[name]
            config = self._bot_configs[name]
            
            # Inject pairing_service & event_bus if the factory supports it
            sig = inspect.signature(factory)
            kwargs = dict(config)
            
            if "pairing_service" in sig.parameters and self._pairing_service:
                kwargs["pairing_service"] = self._pairing_service
            if "event_bus" in sig.parameters and self._event_bus:
                kwargs["event_bus"] = self._event_bus
                
            bot = factory(**kwargs)
            self._bot_instances[name] = bot
            logger.info(f"Bot '{name}' instantiated, ready for task delegation")
        return self._bot_instances.get(name)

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
            bot = self._instantiate_bot(name)

            # Delegate completely to InterfaceRegistry
            await self._interface_registry.register(name, bot, auto_start=True)

            # Detect immediate startup failures from interface task before reporting RUNNING.
            tasks = getattr(self._interface_registry, "_tasks", {})
            task = tasks.get(name) if isinstance(tasks, dict) else None
            if isinstance(task, asyncio.Task):
                await asyncio.sleep(0)
                if task.done():
                    exc = task.exception()
                    if exc:
                        raise exc

            info.status = BotStatus.RUNNING
            info.started_at = datetime.now()
            await self._publish_bot_event(name, "started")

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error")

        return info

    # _run_bot removed completely - lifecycle is delegated to InterfaceRegistry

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
            # Delegate stopping completely to InterfaceRegistry
            await self._interface_registry.stop(name)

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
            return self._instantiate_bot(name)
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
        """Stop all running bots with timeout to avoid hanging."""
        try:
            await asyncio.wait_for(self._stop_all_inner(), timeout=10.0)
        except asyncio.TimeoutError:
            logger.warning("Timeout stopping bots, force cancelling local tasks...")
            # Fallback local tasks removed
            self._bot_instances.clear()

    async def _stop_all_inner(self) -> None:
        """Inner method — stop each bot."""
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


