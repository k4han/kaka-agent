"""Bot Manager - Manages lifecycle of messenger bots"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, Optional

from agent.services.config_store import get_config_store
from agent.services.event_bus import Event, get_event_bus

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

    def __init__(self, config_store=None, event_bus=None):
        """Initialize BotManager."""
        self._bots: Dict[str, BotInfo] = {}
        self._bot_instances: Dict[str, Any] = {}
        self._bot_factories: Dict[str, Callable] = {}
        self._bot_configs: Dict[str, Dict] = {}
        self._tasks: Dict[str, asyncio.Task] = {}
        self._config_store = config_store or get_config_store()
        self._event_bus = event_bus

    def register(
        self,
        name: str,
        bot_factory: Callable,
        **config
    ) -> None:
        """Register a bot factory.
        
        Args:
            name: Bot name (e.g., 'telegram', 'discord')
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
            # Fallback for backward compatibility
            bus = get_event_bus()
            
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
            # Create bot instance
            factory = self._bot_factories[name]
            config = self._bot_configs[name]
            bot = factory(**config)

            self._bot_instances[name] = bot

            # Start bot in background task
            task = asyncio.create_task(self._run_bot(name, bot))
            self._tasks[name] = task

            info.status = BotStatus.RUNNING
            info.started_at = datetime.now()
            await self._publish_bot_event(name, "started")

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error")

        return info

    async def _run_bot(self, name: str, bot: Any) -> None:
        """Run bot in background.
        
        Args:
            name: Bot name
            bot: Bot instance
        """
        try:
            await bot.start()
        except asyncio.CancelledError:
            pass
        except Exception as e:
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
            # Stop bot instance FIRST — signal graceful shutdown
            # (e.g. aiogram's stop_polling) trước khi cancel task
            if name in self._bot_instances:
                bot = self._bot_instances[name]
                if hasattr(bot, "stop"):
                    await bot.stop()
                del self._bot_instances[name]

            # Cancel the running task sau khi bot đã signal stop
            if name in self._tasks:
                self._tasks[name].cancel()
                try:
                    await asyncio.wait_for(self._tasks[name], timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass
                del self._tasks[name]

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
            logger.warning("Timeout stopping bots, force cancelling tasks...")
            # Force cancel tất cả task còn lại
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


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_bot_manager() -> BotManager:
    """Get the singleton BotManager instance.
    
    Returns:
        BotManager instance
    """
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(BotManager)
